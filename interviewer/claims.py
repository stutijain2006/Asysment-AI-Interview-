"""Check each resume claim against the repo, its history and its build. No LLM.

A claim (one clause of a resume bullet) goes through every check that applies
to it. Each check gives "support", "contradict" or "info", with evidence and a
short note. The claim is:
- contradicted when any check contradicts it,
- verified when at least one check supports it and none contradicts,
- unverifiable otherwise.

The rules that keep this fair:
- README and docs are the candidate's own words. They can show that something
  is only planned, but never verify a claim.
- Lines flagged as injection are not read at all.
- Who wrote what is judged from the history only when the candidate's git
  identity is found, and only in repos with more than one author.

All thresholds are in heuristics.py.
"""

import fnmatch
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from . import gitrepo, late, resume
from .heuristics import (
    COVERAGE, COVERAGE_MEASURED, COVERAGE_TOOL, DATE_SLACK_DAYS, DURATION, DURATION_MIN_SHARE,
    FIX_WORDS, KEYWORD_MIN_SHARE, KEYWORD_MIN_TERMS, NEGATION, NEGATION_WINDOW, NO_DEPENDENCIES,
    ORIGIN_WORDS, OWN_CONTRADICT, OWN_SUBJECT_WORDS, OWN_SUPPORT, SCOPE_MIN_SHARE, SCOPE_WORDS, TECH, TEST_COUNT,
    TODO_HEADING, TODO_LINE, is_generated,
)

DAY = 86400
MAX_WINDOW = 12        # lines in one code citation

# ---- words ----

STOP = set("""
a an the and or but nor so yet for of to in on at by with without from into onto over under up down
out off as than then that this these those which who whom whose what when where why how it its they
them their there here i me my mine myself we our you your he she his her is are was were be been
being am do does did done have has had having can cannot could would should will shall may might
must not no only also very just more most less least each every all any some such same other
another both either neither one two three four five six seven eight nine ten first second via
using use used uses built build wrote write written implemented implement added add made make
designed design created create developed develop work worked working project tool app application
system simple small own new real plain about after before so-that which while able like kept
keep keeps stays stay instead way ways because allowed allow such including
always thing things set lot lots much many get got gives give
""".split())

_IDENT_PARTS = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")


def stem(word):
    """A light stemmer: plural, -ing, -ed, then a final e. 'caching' and 'cache' -> 'cach'."""
    w = word.lower()
    if len(w) > 4 and w.endswith("ies"):
        w = w[:-3] + "y"
    elif len(w) > 4 and w.endswith("sses"):
        w = w[:-2]
    elif len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
        w = w[:-1]
    for suffix in ("ing", "ed"):
        if w.endswith(suffix) and len(w) - len(suffix) >= 3:
            w = w[:-len(suffix)]
            break
    if len(w) >= 5 and w.endswith("e"):
        w = w[:-1]
    return w


def words(text):
    """Identifier-aware words: bestScore, best_score and 'best score' give the same words."""
    out = []
    for token in re.findall(r"[A-Za-z0-9]+", text):
        out.extend(_IDENT_PARTS.findall(token))
    return [w.lower() for w in out]


def terms(text):
    """Content word stems of a claim, in order, no repeats."""
    seen = []
    for w in words(text):
        if len(w) < 3 or w in STOP or w.isdigit():
            continue
        s = stem(w)
        if s not in seen and s not in STOP:
            seen.append(s)
    return seen


# everyday words that STOP keeps but that say nothing about a project: a commit message point is not history-only
# because it says "still", "gave" or "during" and the code does not (Campus Eats 3e0e706 had only "still")
PLAIN = {stem(w) for w in """
now still through against during gave reason somebody someone something anything nothing everything everyone anyone
again already never ever even once today later earlier until since back around along across between among within
upon whether though although however therefore thus else rather quite really actually perhaps maybe almost enough
too went came took goes going gone
""".split()}


def beyond_code(text, question, vocabulary):
    """Content words of a text that neither the question nor the final repository contains (PLAIN words left out)."""
    return set(terms(text)) - set(terms(question)) - vocabulary - PLAIN


def line_terms(line):
    return {stem(w) for w in words(line) if len(w) >= 3}


# ---- evidence ----

def ev_code(repo, path, a, b=None):
    return {"type": "code", "repo": repo, "path": path, "start_line": a, "end_line": b or a}


def ev_commit(repo, sha):
    return {"type": "commit", "repo": repo, "commit": sha}


def ev_build(repo, quote=None):
    e = {"type": "build", "repo": repo}
    if quote:
        e["quote"] = quote
    return e


def finding(kind, outcome, note, evidence=(), strong=True):
    return {"check": kind, "outcome": outcome, "note": note, "evidence": list(evidence), "strong": strong}


def _short(sha):
    return sha[:7]


# ---- one repo, read once ----

class Repo:
    """The text of a repo at HEAD, what is TODO, what is flagged, and who wrote which lines."""

    def __init__(self, path, name, facts):
        self.path, self.name, self.facts = path, name, facts
        listed = [f for f in facts["files"]["list"] if f["lines"] is not None]
        blobs = gitrepo.read_revs(path, ["HEAD:" + f["path"] for f in listed])
        self.text = {}
        for f, data in zip(listed, blobs):
            if data is not None:
                self.text[f["path"]] = gitrepo.text_lines(data)
        self.all_paths = [f["path"] for f in facts["files"]["list"]]
        self.doc = {p: late.is_doc(p) for p in self.text}
        self.masked = set()
        for hit in facts.get("injection", []):
            if hit.get("where") == "file":
                for i in range(hit["start_line"], hit["end_line"] + 1):
                    self.masked.add((hit["path"], i))
        self.todo = self._todo()
        # stems per code file and how many files have each, for weighting
        self.file_terms = {}
        for p, lines in self.text.items():
            if not self.doc[p] and not is_generated(p):
                found = set()
                for i, line in enumerate(lines, 1):
                    if (p, i) not in self.masked and (p, i) not in self.todo:
                        found |= line_terms(line)
                self.file_terms[p] = found
        self.df = Counter(t for found in self.file_terms.values() for t in found)
        self.author_of = {r["commit"]: r["author"] for r in facts["commits"]}
        self.rows = {r["commit"]: r for r in facts["commits"]}
        self.author_name = {a["id"]: a["names"][0] if a["names"] else a["id"] for a in facts["authors"]}
        self._lines_by = None
        self._blame = {}
        self._vocabulary = None

    def vocabulary(self):
        """Content word stems of every text file at HEAD, code, comments and docs alike: what anyone who reads the
        final repository (or asks an AI tool about it) can say without knowing its history."""
        if self._vocabulary is None:
            found = set()
            for lines in self.text.values():
                for line in lines:
                    found.update(terms(line))
            self._vocabulary = found
        return self._vocabulary

    def _todo(self):
        todo = set()
        for p, lines in self.text.items():
            under = False
            for i, line in enumerate(lines, 1):
                if re.match(r"^\s*#{1,6}\s", line) and p.lower().endswith((".md", ".markdown", ".txt", ".rst")):
                    under = TODO_HEADING.match(line) is not None
                    if under:
                        todo.add((p, i))
                    continue
                if under and line.strip() or TODO_LINE.search(line):
                    todo.add((p, i))
        return todo

    def lines(self, docs=False, todo=False):
        """(path, line number, text) of usable lines: code files unless docs, never flagged."""
        for p in sorted(self.text):
            if self.doc[p] != docs and not (docs is None):
                continue
            for i, line in enumerate(self.text[p], 1):
                if (p, i) in self.masked:
                    continue
                if ((p, i) in self.todo) != todo and todo is not None:
                    continue
                yield p, i, line

    def lines_by(self):
        """{path: {author id: lines added}} over the history, generated files left out."""
        if self._lines_by is None:
            stats = gitrepo.numstat(self.path)
            out = defaultdict(Counter)
            for sha, rows in stats.items():
                who = self.author_of.get(sha)
                if who is None or self.rows[sha]["merge"]:
                    continue
                for added, _, p in rows:
                    if added and not is_generated(p):
                        out[p][who] += added
            self._lines_by = out
        return self._lines_by

    def blame(self, p):
        if p not in self._blame:
            self._blame[p] = gitrepo.blame_lines(self.path, p)
        return self._blame[p]

    def idf(self, t):
        n = max(len(self.file_terms), 1)
        return math.log((n + 1) / (self.df.get(t, 0) + 0.5))

    def best_window(self, path, wanted):
        """The window of at most MAX_WINDOW lines of a file with the most wanted stems."""
        lines = self.text[path]
        hits = []
        for i, line in enumerate(lines, 1):
            if (path, i) in self.masked or (path, i) in self.todo:
                continue
            found = line_terms(line) & wanted
            if found:
                hits.append((i, found))
        best, best_n = None, 0
        for k, (i, _) in enumerate(hits):
            seen = set()
            j = k
            while j < len(hits) and hits[j][0] - i < MAX_WINDOW:
                seen |= hits[j][1]
                j += 1
            if len(seen) > best_n:
                best, best_n = (i, hits[j - 1][0]), len(seen)
        return best, best_n


# ---- checks ----

def _negated(clause, m):
    """A negation word near the mention, in the same phrase (no , ; : ( ) in between)."""
    before = re.split(r"[,;:()]", clause[:m.start()])[-1].split()[-NEGATION_WINDOW:]
    after = re.split(r"[,;:()]", clause[m.end():])[0].split()[:NEGATION_WINDOW]
    return re.search(NEGATION, " ".join(before + after), re.IGNORECASE) is not None


def _glob_hits(repo, globs):
    return [p for p in repo.all_paths if any(fnmatch.fnmatchcase(p, g) or
                                             fnmatch.fnmatchcase(p.rsplit("/", 1)[-1], g) for g in globs)]


def check_tech(clause, repo):
    out = []
    for name, mention, code_pat, globs, absent in TECH:
        m = re.search(mention, clause, re.IGNORECASE)
        if not m:
            continue
        files = _glob_hits(repo, globs)
        code = []
        if code_pat:
            rx = re.compile(code_pat, re.IGNORECASE | re.MULTILINE)
            code = [(p, i) for p, i, line in repo.lines(docs=False, todo=False) if rx.search(line)][:2]
        mention_rx = re.compile(mention, re.IGNORECASE)
        todo = [(p, i) for p, i, line in repo.lines(docs=None, todo=True) if mention_rx.search(line)][:2]

        if _negated(clause, m):
            if code:
                p, i = code[0]
                out.append(finding("tech", "contradict", "the claim says no %s, but %s line %d uses it"
                                   % (name, p, i), [ev_code(repo.name, p, i)]))
            continue
        if code or files:
            ev = [ev_code(repo.name, p, i) for p, i in code]
            # cite a file that has lines (an empty __init__.py cannot be cited)
            cited = next((p for p in files if repo.text.get(p)), None)
            if not ev and cited:
                ev = [ev_code(repo.name, cited, 1, min(len(repo.text[cited]), 5))]
            elif not ev:
                ev = [ev_commit(repo.name, repo.facts["head"])]
            where = ("%s line %d" % code[0]) if code else (cited or files[0])
            out.append(finding("tech", "support", "%s is used (%s)" % (name, where), ev))
        elif todo:
            p, i = todo[0]
            out.append(finding("tech", "contradict", "%s is only listed as not done yet (%s line %d)"
                               % (name, p, i), [ev_code(repo.name, p, i) for p, i in todo]))
        else:
            seen = None
            for literal in sorted({name, name.lower(), name.upper()}):
                seen = gitrepo.first_mention(repo.path, literal)
                if seen:
                    break
            if seen:
                out.append(finding("tech", "info", "%s is not in the repo now; commit %s mentions it"
                                   % (name, _short(seen)), [ev_commit(repo.name, seen)]))
            elif absent:
                out.append(finding("tech", "contradict", "no file and no commit of the repo mentions %s"
                                   % name, [ev_commit(repo.name, repo.facts["head"])]))
            else:
                out.append(finding("tech", "info", "%s cannot be seen in a repo" % name))
    return out


# ---- outside code ----

NODE_BUILTINS = set("""assert async_hooks buffer child_process cluster console constants crypto dgram
diagnostics_channel dns domain events fs fs/promises http http2 https inspector module net os path
path/posix path/win32 perf_hooks process punycode querystring readline repl stream stream/promises
string_decoder sys test timers timers/promises tls trace_events tty url util util/types v8 vm wasi
worker_threads zlib""".split())

PY_IMPORT = re.compile(r"^\s*(?:from\s+([\w.]+)\s+import\b|import\s+([\w.]+(?:\s*,\s*[\w.]+)*))")
JS_IMPORT = re.compile(r"""require\(\s*['"]([^'"]+)['"]\s*\)|^\s*import\s+(?:[\w*{}\s,$]+\s+from\s+)?['"]([^'"]+)['"]"""
                       r"""|\bimport\(\s*['"]([^'"]+)['"]\s*\)|<script[^>]+src=['"](https?://[^'"]+)""")
JAVA_IMPORT = re.compile(r"^\s*import\s+(?:static\s+)?([\w.]+)")
JAVA_PACKAGE = re.compile(r"^\s*package\s+([\w.]+)\s*;")


def dependencies(repo):
    """Outside code the repo uses: {"third_party": [(path, line, name)], "dev": [...],
    "imports": {path: [lines]}, "manifest": (path, a, b) or None, "languages": set}."""
    out = {"third_party": [], "dev": [], "imports": defaultdict(list), "manifest": None, "languages": set()}
    paths = sorted(repo.text)
    stdlib = set(getattr(sys, "stdlib_module_names", ())) | {"__future__"}
    local = set()
    for p in repo.all_paths:
        for part in p.split("/"):
            local.add(part[:-3] if part.endswith(".py") else part)
    java_own = set()
    for p in paths:
        if p.endswith(".java"):
            for line in repo.text[p][:40]:
                m = JAVA_PACKAGE.match(line)
                if m:
                    java_own.add(m.group(1).split(".")[0])

    for p in paths:
        lines = repo.text[p]
        name = p.rsplit("/", 1)[-1]
        if p.endswith(".py"):
            out["languages"].add("python")
            for i, line in enumerate(lines, 1):
                m = PY_IMPORT.match(line)
                if not m:
                    continue
                out["imports"][p].append(i)
                mods = [m.group(1)] if m.group(1) else [x.strip() for x in m.group(2).split(",")]
                for mod in mods:
                    top = mod.split(".")[0]
                    if mod.startswith(".") or not top or top in stdlib or top in local:
                        continue
                    out["third_party"].append((p, i, top))
        elif re.search(r"\.(?:m?js|jsx|ts|tsx|html?)$", p):
            out["languages"].add("javascript")
            for i, line in enumerate(lines, 1):
                for m in JS_IMPORT.finditer(line):
                    spec = next(g for g in m.groups() if g)
                    out["imports"][p].append(i)
                    if spec.startswith((".", "/", "node:")) or spec.split("/")[0] in NODE_BUILTINS \
                            or spec in NODE_BUILTINS:
                        continue
                    out["third_party"].append((p, i, spec))
        elif p.endswith(".java"):
            out["languages"].add("java")
            for i, line in enumerate(lines, 1):
                m = JAVA_IMPORT.match(line)
                if not m:
                    continue
                out["imports"][p].append(i)
                mod = m.group(1)
                if mod.split(".")[0] in ("java", "javax", "jdk", "sun") or mod.startswith("com.sun.") \
                        or mod.split(".")[0] in java_own:
                    continue
                out["third_party"].append((p, i, mod))
        if name == "package.json":
            out["manifest"] = (p, 1, min(len(lines), 30))
            try:
                pkg = json.loads("\n".join(lines))
            except ValueError:
                pkg = {}
            for key, bucket in (("dependencies", "third_party"), ("devDependencies", "dev"),
                                ("peerDependencies", "third_party")):
                for dep in sorted(pkg.get(key) or {}):
                    i = next((k for k, line in enumerate(lines, 1) if '"%s"' % dep in line), 1)
                    out[bucket].append((p, i, dep))
        elif re.match(r"requirements.*\.txt$", name):
            out["manifest"] = (p, 1, max(1, min(len(lines), 30)))
            for i, line in enumerate(lines, 1):
                s = line.split("#")[0].strip()
                if s and not s.startswith("-"):
                    out["third_party"].append((p, i, re.split(r"[<>=!~\[; ]", s)[0]))
        elif name == "pyproject.toml":
            out["manifest"] = (p, 1, max(1, min(len(lines), 30)))
            inside = False
            for i, line in enumerate(lines, 1):
                if re.match(r"^\s*dependencies\s*=\s*\[", line):
                    inside = True
                if inside:
                    for dep in re.findall(r"['\"]([A-Za-z0-9_.-]+)", line):
                        out["third_party"].append((p, i, dep))
                    if "]" in line:
                        inside = False
        elif name in ("pom.xml", "build.gradle", "build.gradle.kts"):
            out["manifest"] = (p, 1, max(1, min(len(lines), 30)))
            for i, line in enumerate(lines, 1):
                if re.search(r"<artifactId>|\b(?:implementation|api|compile)\s*[\('\"]", line) and \
                        "<parent>" not in line:
                    out["third_party"].append((p, i, line.strip()[:60]))
        elif name.endswith(".jar"):
            out["third_party"].append((p, 1, name))
    for p in repo.all_paths:
        if p.endswith(".jar") and p not in repo.text:
            out["third_party"].append((p, None, p.rsplit("/", 1)[-1]))
    return out


def check_dependencies(clause, repo):
    if not NO_DEPENDENCIES.search(clause):
        return []
    deps = dependencies(repo)
    if deps["third_party"]:
        names = sorted({n for _, _, n in deps["third_party"]})
        ev = [ev_code(repo.name, p, i) for p, i, _ in deps["third_party"][:3] if i]
        if not ev:
            ev = [ev_commit(repo.name, repo.facts["head"])]
        return [finding("dependencies", "contradict", "the repo uses outside code: %s" % ", ".join(names[:5]), ev)]
    if not deps["languages"]:
        return [finding("dependencies", "info", "the languages of this repo are not scanned for imports")]
    ev = []
    if deps["manifest"]:
        p, a, b = deps["manifest"]
        ev.append(ev_code(repo.name, p, a, b))
    ranked = sorted(deps["imports"].items(), key=lambda kv: (-len(kv[1]), kv[0]))
    for p, idx in ranked[:2]:
        ev.append(ev_code(repo.name, p, idx[0], min(idx[-1], idx[0] + MAX_WINDOW - 1)))
    note = "no outside package in the imports or dependency files (%s)" % ", ".join(sorted(deps["languages"]))
    if deps["dev"]:
        note += "; development only: %s" % ", ".join(sorted({n for _, _, n in deps["dev"]}))
    return [finding("dependencies", "support", note, ev or [ev_commit(repo.name, repo.facts["head"])])]


# ---- numbers ----

TEST_DEF = [
    (r"\.py$", r"^\s*def test\w*\s*\("),
    (r"\.(?:m?js|ts)$", r"^\s*(?:test|it)\s*\(\s*['\"`]"),
    (r"\.java$", r"@Test\b"),
    (r"\.(?:cpp|cc|cxx)$", r"^\s*(?:TEST|TEST_F|TEST_CASE)\s*\("),
    # hand-made runners: "static void test_put_get()", check("equal split", ...), sh "check expected args"
    (r"\.(?:java|cpp|cc|cxx|c)$", r"^\s*(?:public\s+|private\s+)?(?:static\s+)?void\s+test\w*\s*\(\s*\)"),
    (r"\.(?:java|m?js|ts|cpp|cc|cxx|c|py)$", r"^\s*check\s*\(\s*[\"']"),
    (r"\.sh$", r"^\s*check\s+[^(\s]"),
    (r"\.go$", r"^func Test\w+\("),
    (r"\.rs$", r"#\[test\]"),
]


def _is_test_path(p):
    return re.search(r"(^|/)(tests?|spec|__tests__)(/|$)|(^|/)test_[^/]*$|_test\.\w+$|\.test\.\w+$|Test\w*\.java$",
                     p) is not None


def static_test_count(repo):
    n, first = 0, None
    for p in sorted(repo.text):
        if not _is_test_path(p):
            continue
        for ext, pat in TEST_DEF:
            if re.search(ext, p):
                rx = re.compile(pat)
                for i, line in enumerate(repo.text[p], 1):
                    if rx.search(line):
                        n += 1
                        first = first or (p, i)
    return n, first


def check_tests(clause, repo, built):
    out = []
    for m in TEST_COUNT.finditer(clause):
        claimed = int(m.group(1).replace(",", ""))
        tests = (built or {}).get("tests") or []
        if tests:
            total = sum(t["total"] for t in tests)
            failed = sum(t["failed"] for t in tests)
            ev = [ev_build(repo.name, t["quote"]) for t in tests[:2] if t.get("quote")] or [ev_build(repo.name)]
            extra = ", %d failed" % failed if failed else ""
            if total >= claimed:
                out.append(finding("tests", "support", "the build ran %d tests%s" % (total, extra), ev))
            elif (built or {}).get("failed_stage"):
                # a failed build stops before every test file is loaded (own_03: one file could not require a
                # module), so its count is a floor, not the number of tests
                n, first = static_test_count(repo)
                out.append(finding("tests", "info", "the build ran %d tests before it failed; the code defines %d, "
                                   "the resume says %d" % (total, n, claimed), ev))
            else:
                out.append(finding("tests", "contradict", "the build ran %d tests, not %d%s"
                                   % (total, claimed, extra), ev))
            continue
        n, first = static_test_count(repo)
        if n >= claimed and first:
            out.append(finding("tests", "support", "the build did not count tests; the code defines %d" % n,
                               [ev_code(repo.name, first[0], first[1])], strong=False))
        elif n:
            out.append(finding("tests", "info", "the build did not count tests; the code defines %d, the "
                               "resume says %d (a static count can miss tests)" % (n, claimed)))
        else:
            out.append(finding("tests", "info", "no test count in the build and none found in the code"))
    return out


def check_coverage(clause, repo, build_texts):
    m = COVERAGE.search(clause)
    if not m:
        return []
    claimed = float(m.group(1) or m.group(2))
    for source, text in build_texts:
        for line in (text or "").splitlines():
            mm = re.search(COVERAGE_MEASURED, line)
            if mm and re.search(r"cover|TOTAL|All files", line, re.IGNORECASE):
                got = float(mm.group(1))
                ev = [ev_build(repo.name, line.strip())]
                if got + 2 >= claimed:
                    return [finding("coverage", "support", "the build reports %g%% coverage" % got, ev)]
                return [finding("coverage", "contradict", "the build reports %g%% coverage, not %g%%"
                                % (got, claimed), ev)]
    todo = [(p, i) for p, i, line in repo.lines(docs=None, todo=True) if re.search(r"\btests?\b", line, re.I)]
    if todo:
        p, i = todo[0]
        return [finding("coverage", "contradict", "no coverage is measured, and %s line %d lists more tests "
                        "as not done yet" % (p, i), [ev_code(repo.name, p, i)])]
    tool = [(p, i) for p, i, line in repo.lines(docs=False, todo=False)
            if re.search(COVERAGE_TOOL, line, re.IGNORECASE)]
    if tool:
        p, i = tool[0]
        return [finding("coverage", "info", "a coverage tool is set up (%s line %d) but the build log has "
                        "no coverage number" % (p, i), [ev_code(repo.name, p, i)])]
    return [finding("coverage", "info", "no coverage tool is set up and the build log has no coverage number")]


NUMBER = re.compile(r"(?<![\w.+\-/])(\d+(?:[.,]\d+)*)(?:\s*/\s*(\d+(?:\.\d+)?))?"
                    r"(?:\s*(million|thousand|billion|k\b|m\b))?(\s*%)?(?![\w])", re.IGNORECASE)
MULT = {"million": 10 ** 6, "m": 10 ** 6, "thousand": 10 ** 3, "k": 10 ** 3, "billion": 10 ** 9}


def _variants(m):
    raw, denom, mult, pct = m.group(1), m.group(2), (m.group(3) or "").lower(), m.group(4)
    plain = raw.replace(",", "")
    out = {raw, plain}
    if denom:
        return [r"%s\s*/\s*%s(?:\.0+)?" % (re.escape(plain), re.escape(denom))]
    try:
        value = float(plain)
    except ValueError:
        return [re.escape(raw)]
    if mult:
        full = int(round(value * MULT[mult]))
        out |= {str(full), "{:,}".format(full), "{:_}".format(full)}
        out.add(plain + ("M" if MULT[mult] == 10 ** 6 else "k"))
    elif value >= 1000 and value == int(value):
        full = int(value)
        out |= {str(full), "{:,}".format(full), "{:_}".format(full)}
        if full % 1000 == 0:
            out.add("%dk" % (full // 1000))
    pats = [re.escape(v) for v in sorted(out)]
    if pct:
        return [r"%s\s*%%" % p for p in pats]
    return pats


def check_numbers(clause, repo, skip):
    out = []
    for m in NUMBER.finditer(clause):
        if any(a <= m.start() < b for a, b in skip):
            continue
        raw = m.group(0).strip()
        value = float(m.group(1).replace(",", "")) if re.match(r"^[\d.]+$", m.group(1).replace(",", "")) else 0
        if not (m.group(2) or m.group(3) or m.group(4) or "." in m.group(1) or "," in m.group(1) or value >= 10):
            continue
        if 1990 <= value <= 2039 and not (m.group(3) or m.group(4)):
            continue                                    # a year
        rx = re.compile(r"(?<![\d.])(?:%s)(?![\d])" % "|".join(_variants(m)), re.IGNORECASE)
        code = [(p, i) for p, i, line in repo.lines(docs=False, todo=None) if rx.search(line)]
        docs = [(p, i, line) for p, i, line in repo.lines(docs=True, todo=None) if rx.search(line)]
        if code:
            p, i = code[0]
            out.append(finding("number", "support", "%s is in the code (%s line %d)" % (raw, p, i),
                               [ev_code(repo.name, p, i)]))
        elif docs:
            p, i, line = docs[0]
            out.append(finding("number", "info", "%s is only in the candidate's own docs: %s line %d \"%s\""
                               % (raw, p, i, line.strip()[:80]), [ev_code(repo.name, p, i)]))
        else:
            out.append(finding("number", "info", "%s is not found in the repo" % raw))
    return out


# ---- time ----

def _commits_of(repo, cand):
    rows = [r for r in repo.facts["commits"] if not r["merge"]]
    mine = [r for r in rows if r["author"] in cand]
    return mine or rows


def _ts(iso):
    return datetime.fromisoformat(iso).timestamp()


WORD_NUM = {"a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
            "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
UNIT_DAYS = {"day": 1, "week": 7, "month": 30.4, "year": 365}


def check_duration(clause, repo, cand):
    m = DURATION.search(clause)
    if not m:
        return []
    n = int(m.group(1)) if m.group(1).isdigit() else WORD_NUM[m.group(1).lower()]
    claimed = n * UNIT_DAYS[m.group(2).lower()]
    rows = sorted(_commits_of(repo, cand), key=lambda r: _ts(r["time"]))
    if not rows:
        return []
    span = (_ts(rows[-1]["time"]) - _ts(rows[0]["time"])) / DAY
    ev = [ev_commit(repo.name, rows[0]["commit"])]
    if rows[-1]["commit"] != rows[0]["commit"]:
        ev.append(ev_commit(repo.name, rows[-1]["commit"]))
    note = "%d commit%s over %.1f days (%s to %s)" % (len(rows), "" if len(rows) == 1 else "s", span,
                                                    rows[0]["time"][:10], rows[-1]["time"][:10])
    if span < DURATION_MIN_SHARE * claimed:
        return [finding("duration", "contradict", "'%s' but the history has %s" % (m.group(0), note), ev)]
    if span >= 0.5 * claimed:
        return [finding("duration", "support", note, ev)]
    return [finding("duration", "info", note, ev)]


def check_dates(project, repo, cand):
    """The project dates on the resume against the commit dates. A claim of its own."""
    dates = project.get("dates")
    if not dates or repo is None:
        return None
    first, last = resume.month_bounds(dates)
    lo = datetime(first.year, first.month, first.day) - timedelta(days=DATE_SLACK_DAYS)
    hi = datetime(last.year, last.month, last.day) + timedelta(days=DATE_SLACK_DAYS)
    rows = sorted(_commits_of(repo, cand), key=lambda r: _ts(r["time"]))
    claim = {"claim": "Project dates: %s" % dates["text"], "kind": "dates"}
    quote = {"type": "resume", "quote": dates["text"]}
    if not rows:
        return dict(claim, status="unverifiable", evidence=[quote], note="no commits")
    inside = [r for r in rows if lo <= datetime.fromisoformat(r["time"][:19]) <= hi]
    ev = [ev_commit(repo.name, rows[0]["commit"])]
    if len(rows) > 1:
        ev.append(ev_commit(repo.name, rows[-1]["commit"]))
    note = "commits from %s to %s, %d of %d inside the dates" % (
        rows[0]["time"][:10], rows[-1]["time"][:10], len(inside), len(rows))
    if len(inside) * 2 >= len(rows):
        status = "verified"
    elif not inside:
        status = "contradicted"
    else:
        status = "unverifiable"
    return dict(claim, status=status, evidence=ev + [quote], note=note)


# ---- history ----

def check_fix(clause, repo, cand, multi):
    if not FIX_WORDS.search(clause):
        return []
    want = set(terms(FIX_WORDS.sub(" ", clause)))
    fixes = {f["commit"] for f in repo.facts.get("fixes", [])}
    scored = []
    for sha, row in repo.rows.items():
        if row["merge"]:
            continue
        got = line_terms(row["subject"]) & want
        if len(got) >= 2:
            scored.append((-(len(got) + (1 if sha in fixes else 0)), row["time"], sha, got))
    if not scored:
        # a fix commit sharing one word is worth showing, not enough to verify
        maybe = [(row["time"], sha) for sha, row in repo.rows.items()
                 if sha in fixes and line_terms(row["subject"] + " " + "fix") & want]
        if maybe:
            sha = sorted(maybe)[0][1]
            return [finding("fix", "info", "maybe commit %s \"%s\"" % (_short(sha), repo.rows[sha]["subject"][:70]),
                            [ev_commit(repo.name, sha)])]
        return [finding("fix", "info", "no commit message matches this fix")]
    scored.sort()
    best = [s for s in scored if s[0] == scored[0][0]][:2]
    ev = [ev_commit(repo.name, sha) for _, _, sha, _ in best]
    shas = [sha for _, _, sha, _ in best]
    names = "; ".join("%s \"%s\"" % (_short(s), repo.rows[s]["subject"][:70]) for s in shas)
    if multi and cand and all(repo.author_of[s] not in cand for s in shas):
        who = sorted({repo.author_name[repo.author_of[s]] for s in shas})
        return [finding("fix", "contradict", "the matching commit is by %s: %s" % (", ".join(who), names), ev)]
    return [finding("fix", "support", "matching commit %s" % names, ev)]


def _share(counter, cand):
    total = sum(counter.values())
    mine = sum(n for who, n in counter.items() if who in cand)
    return (mine / total if total else 0.0), total


def _top_others(repo, files, cand, k=3):
    """Largest commits by other authors that touched these files."""
    stats = gitrepo.numstat(repo.path)
    rows = []
    for sha, changes in stats.items():
        who = repo.author_of.get(sha)
        if who is None or who in cand:
            continue
        n = sum(a or 0 for a, _, p in changes if p in files)
        if n:
            rows.append((-n, sha))
    rows.sort()
    return [sha for _, sha in rows[:k]]


def _top_mine(repo, files, cand, k=2):
    stats = gitrepo.numstat(repo.path)
    rows = []
    for sha, changes in stats.items():
        if repo.author_of.get(sha) not in cand:
            continue
        n = sum(a or 0 for a, _, p in changes if p in files)
        if n:
            rows.append((-n, sha))
    rows.sort()
    return [sha for _, sha in rows[:k]]


def files_for(repo, want, tests_only=False):
    """Code files a claim is about: weighted stems in the path count double."""
    scores = []
    for p, found in repo.file_terms.items():
        if tests_only and not _is_test_path(p):
            continue
        path_terms = {stem(w) for w in words(p) if len(w) >= 3}
        score = sum(repo.idf(t) for t in want & found) + sum(2 * repo.idf(t) for t in want & path_terms)
        if tests_only or len(want & (found | path_terms)) >= 2 or want & path_terms:
            scores.append((score, p))
    if not scores:
        return []
    if tests_only:
        return sorted(p for _, p in scores)
    top = max(s for s, _ in scores)
    if top <= 0:
        return []
    return sorted(p for s, p in scores if s >= 0.6 * top)[:6]


def _people(counter, cand, author_name):
    total = sum(counter.values()) or 1
    parts = sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))
    return ", ".join("%s %d%%" % ("the candidate" if who in cand else author_name.get(who, who),
                                  round(100 * n / total)) for who, n in parts[:4])


def check_ownership(clause, repo, cand, multi):
    if not (multi and cand):
        return []
    out = []
    lines_by = repo.lines_by()
    if SCOPE_WORDS.search(clause):
        total = Counter()
        for p, c in lines_by.items():
            total.update(c)
        share, _ = _share(total, cand)
        word = SCOPE_WORDS.search(clause).group(0)
        note = "'%s', but the candidate added %d%% of the repo's lines (%s)" % (
            word, round(100 * share), _people(total, cand, repo.author_name))
        if share < SCOPE_MIN_SHARE:
            others = _top_others(repo, set(lines_by), cand)
            out.append(finding("scope", "contradict", note, [ev_commit(repo.name, s) for s in others]))
        else:
            out.append(finding("scope", "support", "the candidate added %d%% of the repo's lines"
                               % round(100 * share), [ev_commit(repo.name, s) for s in _top_mine(repo, set(lines_by), cand)]))

    if TEST_COUNT.search(clause):
        # "wrote 52 tests": who added the lines of all the test files
        files = files_for(repo, set(), tests_only=True)
        counter = Counter()
        for p in files:
            counter.update(lines_by.get(p, {}))
        share, total = _share(counter, cand)
        if total and share < OWN_SUPPORT:
            others = _top_others(repo, set(files), cand)
            out.append(finding("ownership", "contradict", "the count is the team's: lines of the test files "
                               "were added by %s" % _people(counter, cand, repo.author_name),
                               [ev_commit(repo.name, s) for s in others]))
        elif total:
            mine = _top_mine(repo, set(files), cand)
            out.append(finding("ownership", "support", "the candidate added %d%% of the test lines"
                               % round(100 * share), [ev_commit(repo.name, s) for s in mine]))
        return out

    files, counter, by_commit = feature_lines(repo, set(terms(clause)))
    share, total = _share(counter, cand)
    if not total:
        return out
    what = ", ".join(f.rsplit("/", 1)[-1] for f in files[:4])
    people = _people(counter, cand, repo.author_name)
    ranked = sorted(by_commit.items(), key=lambda kv: (-kv[1], kv[0]))
    if share >= OWN_SUPPORT:
        mine = [sha for sha, _ in ranked if repo.author_of[sha] in cand][:2]
        out.append(finding("ownership", "support", "the candidate wrote %d%% of the matching lines in %s"
                           % (round(100 * share), what), [ev_commit(repo.name, s) for s in mine]))
    elif share < OWN_CONTRADICT:
        others = [sha for sha, _ in ranked if repo.author_of[sha] not in cand][:3]
        out.append(finding("ownership", "contradict", "the matching lines in %s were written by %s"
                           % (what, people), [ev_commit(repo.name, s) for s in others]))
    else:
        described = described_by(repo, clause, cand)
        if described:
            names = "; ".join("%s \"%s\"" % (_short(sha), repo.rows[sha]["subject"][:70]) for sha in described)
            who = ", ".join(sorted({repo.author_name[repo.author_of[sha]] for sha in described}))
            out.append(finding("ownership", "contradict", "the commit that describes it is by %s: %s; the matching "
                               "lines in %s are shared (%s)" % (who, names, what, people),
                               [ev_commit(repo.name, sha) for sha in described]))
        else:
            out.append(finding("ownership", "info", "shared work: matching lines in %s by %s" % (what, people)))
    return out


def described_by(repo, clause, cand):
    """The commits whose subject shares the most content words with the claim (at least OWN_SUBJECT_WORDS), when
    all of them are by others: no commit of the candidate shares as many. Else []."""
    want = set(terms(clause))
    scored = []
    for sha, row in repo.rows.items():
        if row["merge"] or sha not in repo.author_of:
            continue
        n = len(line_terms(row["subject"]) & want)
        if n >= OWN_SUBJECT_WORDS:
            scored.append((-n, row["time"], sha))
    if not scored:
        return []
    scored.sort()
    best = [sha for n, _, sha in scored if n == scored[0][0]]
    if any(repo.author_of[sha] in cand for sha in best):
        return []
    return best[:2]


def feature_lines(repo, want):
    """Who wrote the code a claim is about.

    Lines of the matching non-test files that contain a claim word, weighted by
    how rare the words are, each owned by the commit git blame gives for it.
    Returns (files, {author: weight}, {commit: weight}).
    """
    files = files_for(repo, want)
    files = [p for p in files if not _is_test_path(p)] or files
    weight, by_commit = Counter(), Counter()
    for p in files:
        owners = repo.blame(p)
        for i, line in enumerate(repo.text[p], 1):
            if (p, i) in repo.masked or (p, i) in repo.todo or i > len(owners):
                continue
            w = sum(max(repo.idf(t), 0) for t in line_terms(line) & want)
            sha = owners[i - 1]
            if w > 0 and sha in repo.author_of:
                weight[repo.author_of[sha]] += w
                by_commit[sha] += w
    return files, weight, by_commit


def check_credit(clause, repo):
    """Origin words ('from scratch', 'myself') against credit that was removed from the repo."""
    if not (ORIGIN_WORDS.search(clause) or SCOPE_WORDS.search(clause)):
        return []
    removed = [r for r in repo.facts["attribution"]["removed"] if r.get("strength") == "strong"]
    if not removed:
        return []
    r = removed[0]
    credit = ", ".join(r["dropped"][:3])
    return [finding("credit", "contradict", "'%s', but commit %s removed credit to %s from %s"
                    % (ORIGIN_WORDS.search(clause).group(0) if ORIGIN_WORDS.search(clause)
                       else SCOPE_WORDS.search(clause).group(0), _short(r["commit"]), credit, r["path"]),
                    [ev_commit(repo.name, r["commit"])])]


def check_keywords(clause, repo):
    want = terms(clause)
    if not want:
        return []
    found = [t for t in want if repo.df.get(t)]
    need = max(KEYWORD_MIN_TERMS, math.ceil(KEYWORD_MIN_SHARE * len(want)))
    if len(found) < need:
        missing = [t for t in want if t not in found]
        return [finding("keywords", "info", "%d of %d words found in the code; not found: %s"
                        % (len(found), len(want), ", ".join(missing[:6])))]
    ranked = sorted(repo.file_terms, key=lambda p: (-sum(repo.idf(t) for t in set(found) & repo.file_terms[p]), p))
    ev = []
    for p in ranked[:2]:
        window, n = repo.best_window(p, set(found))
        if window and n >= 2:
            ev.append(ev_code(repo.name, p, window[0], window[1]))
    if not ev:
        return [finding("keywords", "info", "%d of %d words found, but spread over many files" % (len(found), len(want)))]
    return [finding("keywords", "support", "%d of %d words found in the code" % (len(found), len(want)), ev,
                    strong=False)]


# ---- one claim, one project ----

def _consumed(clause):
    spans = []
    for rx in (TEST_COUNT, COVERAGE, DURATION):
        spans += [m.span() for m in rx.finditer(clause)]
    return spans


def check_claim(clause, repo, built, build_texts, cand):
    multi = repo.facts["author_count"] > 1
    found = []
    found += check_tech(clause, repo)
    found += check_dependencies(clause, repo)
    found += check_tests(clause, repo, built)
    found += check_coverage(clause, repo, build_texts)
    found += check_numbers(clause, repo, _consumed(clause))
    found += check_duration(clause, repo, cand)
    found += check_fix(clause, repo, cand, multi)
    found += check_ownership(clause, repo, cand, multi)
    found += check_credit(clause, repo)
    found += check_keywords(clause, repo)
    return found


# checks whose "info" means a specific fact of the claim is still unchecked
OPEN_CHECKS = ("number", "coverage", "tests")


def combine(text, found):
    quote = {"type": "resume", "quote": text}
    bad = [f for f in found if f["outcome"] == "contradict"]
    good = [f for f in found if f["outcome"] == "support"]
    info = [f for f in found if f["outcome"] == "info"]
    # a measured number or coverage the repo cannot reproduce keeps the claim open
    open_ = [f for f in info if f["check"] in OPEN_CHECKS]
    if bad:
        status, main = "contradicted", bad
    elif open_:
        status, main = "unverifiable", open_ + good
    elif good:
        status, main = "verified", sorted(good, key=lambda f: not f["strong"])
    else:
        status, main = "unverifiable", info
    evidence = []
    for f in main:
        for e in f["evidence"]:
            if e not in evidence and len(evidence) < 5:
                evidence.append(e)
    notes = [f["note"] for f in main] + [f["note"] for f in found if f not in main and f["outcome"] != "support"]
    strength = "strong" if any(f["strong"] for f in main) else "weak"
    return {
        "claim": text,
        "status": status,
        "evidence": evidence + [quote],
        "note": "; ".join(notes)[:600],
        "strength": strength if status == "verified" else None,
        "checks": ["%s:%s" % (f["check"], f["outcome"]) for f in found],
    }


def check_project(project, repo, built, build_texts, cand):
    """Claim objects for one resume project. repo is a Repo or None (no repository)."""
    out = []
    if repo is None:
        for c in project["claims"]:
            out.append({"claim": c["text"], "status": "unverifiable",
                        "evidence": [{"type": "resume", "quote": c["text"]}],
                        "note": "no repository for this project", "strength": None, "checks": []})
        return out
    dates = check_dates(project, repo, cand)
    for c in project["claims"]:
        out.append(combine(c["text"], check_claim(c["text"], repo, built, build_texts, cand)))
    if dates:
        out.append(dates)
    return out
