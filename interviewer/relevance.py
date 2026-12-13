"""How each project relates to the job's requirements, and the project order. No LLM.

For every (requirement, project) pair a score in 0..1 with evidence:
- detectors ("probes") for what the requirement asks: the languages and tools
  it names (TECH) and the concepts in its text (CONCEPTS), checked against the
  code, the build and the history;
- BM25 similarity between the requirement text and the project's code.

The project's relevance is the weighted mean over the requirements. Resume
claims and the README are not used, so a contradicted claim cannot make a
project look relevant. The same per-requirement scores feed job fit later.
"""

import fnmatch
import re

from . import claims, late
from .forensics import language
from .heuristics import (BM25_ONLY_CAP, CONCEPTS, GOOD_COMMITS, LABEL_WEIGHT, LANGUAGE_FULL_SHARE,
                         PROBE_WEIGHT, RELEVANCE_LEVELS, REQUIREMENT_WEIGHT, TECH)

NOT_CODE = ("Markdown", "JSON", "YAML", "TOML", "Other", "Dockerfile", "Makefile", "CMake")
LANGS = {"Python": ("Python",), "Java": ("Java",), "JavaScript": ("JavaScript",),
         "TypeScript": ("TypeScript",), "C++": ("C++", "C/C++ header"), "Rust": ("Rust",), "Go": ("Go",)}
MAX_LINES = 40         # longest code citation


# ---- which probes a requirement gets ----

def probes_for(req):
    """(primary, secondary): [(concept name, [probe, ...])]. Primary come from the label."""
    label = req.get("label")
    primary, secondary = [], []

    def place(name, pattern, probes):
        # a label that is just the name counts even when the word alone is too common to search for ("Go")
        if label and (re.search(pattern, label, re.IGNORECASE) or label.strip().lower() == name.lower()):
            primary.append((name, probes))
        elif re.search(pattern, req["text"], re.IGNORECASE):
            (secondary if label else primary).append((name, probes))

    for name, pattern, probes in CONCEPTS:
        place(name, pattern, probes)
    for name, mention, code_pat, globs, _ in TECH:
        probe = {"lang": name} if name in LANGS else {"tech": name}
        place(name, mention, [probe])
    if not primary:
        primary, secondary = secondary, []
    return primary, secondary


# ---- one probe on one project ----

def _cite(repo, path, a=1, b=None):
    n = len(repo.text.get(path) or [])
    if not n:
        return claims.ev_commit(repo.name, repo.facts["head"])
    a = max(1, min(a, n))
    b = min(n, b or a, a + MAX_LINES - 1)
    return claims.ev_code(repo.name, path, a, max(a, b))


def _glob(repo, globs):
    return [p for p in repo.all_paths if any(fnmatch.fnmatchcase(p, g) or
                                             fnmatch.fnmatchcase(p.rsplit("/", 1)[-1], g) for g in globs)]


def _symbol_at(index, repo, path, line):
    """The innermost symbol around a line, for a readable phrase."""
    best = None
    for s in index.symbols.get((repo.name, path), []):
        if s["start"] <= line <= s["end"] and (best is None or s["start"] >= best["start"]):
            best = s
    return best


def _commits_of(repo, cand):
    rows = [r for r in repo.facts["commits"] if not r["merge"]]
    mine = [r for r in rows if r["author"] in cand]
    return mine if cand else rows


def run_probe(probe, ctx):
    """-> (score 0..1, evidence list, short phrase)."""
    repo, facts, index = ctx["repo"], ctx["repo"].facts, ctx["index"]
    w = probe.get("w", 1.0)

    if "code" in probe:
        rx = re.compile(probe["code"], 0 if probe.get("case") else re.IGNORECASE)
        hits = [(p, i, line) for p, i, line in repo.lines(docs=False, todo=False) if rx.search(line)]
        if not hits:
            return 0.0, [], None
        # cite the symbol (or file) with the most hits, not the first in path order
        groups = {}
        for p, i, _ in hits:
            sym = _symbol_at(index, repo, p, i)
            key = (p, sym["name"] if sym else None)
            groups.setdefault(key, []).append(i)
        (p, name), lines = min(groups.items(), key=lambda kv: (-len(kv[1]), kv[0][0], kv[0][1] or ""))
        where = "%s in %s" % (name, p) if name else "%s line %d" % (p, lines[0])
        ev = [claims.ev_code(repo.name, p, i) for i in lines[:2]]
        return w * (1.0 if len(hits) >= 3 else 0.6), ev, where

    if "files" in probe:
        # globs in their order: "package.json" before "*.js"
        found = [p for g in probe["files"] for p in _glob(repo, (g,))]
        if not found:
            return 0.0, [], None
        cited = next((p for p in found if repo.text.get(p)), found[0])
        return w, [_cite(repo, cited, 1, 10)], cited

    if "tech" in probe:
        entry = next(t for t in TECH if t[0] == probe["tech"])
        _, _, code_pat, globs, _ = entry
        if code_pat:
            score, ev, where = run_probe({"code": code_pat, "w": w}, ctx)
            if score:
                return w, ev, where
        if globs:
            score, ev, where = run_probe({"files": globs, "w": w}, ctx)
            if score:
                return w, ev, where
        return 0.0, [], None

    if "lang" in probe:
        langs = facts["files"]["languages"]
        code = sum(n for lang, n in langs.items() if lang not in NOT_CODE)
        mine = sum(langs.get(x, 0) for x in LANGS[probe["lang"]])
        if not code or not mine:
            return 0.0, [], None
        share = mine / code
        exts = {e for e, lang in _EXT.items() if lang in LANGS[probe["lang"]]}
        files = sorted((f for f in facts["files"]["list"] if f["lines"] and
                        any(f["path"].endswith(e) for e in exts)), key=lambda f: (-f["lines"], f["path"]))
        ev = []
        if files:
            p = files[0]["path"]
            syms = [s for s in index.symbols.get((repo.name, p), []) if s["kind"] in ("function", "method")]
            ev = [_cite(repo, p, syms[0]["start"], syms[0]["end"])] if syms else [_cite(repo, p, 1, 20)]
        return min(1.0, share / LANGUAGE_FULL_SHARE), ev, "%d%% of the code" % round(100 * share)

    if "tests" in probe:
        tests = (ctx["built"] or {}).get("tests") or []
        total = sum(t["total"] for t in tests)
        if total:
            ev = [claims.ev_build(repo.name, t["quote"]) for t in tests[:1] if t.get("quote")]
            return (1.0 if total >= 5 else 0.6), ev or [claims.ev_build(repo.name)], "%d tests ran in the build" % total
        n, first = claims.static_test_count(repo)
        if n:
            return (0.8 if n >= 5 else 0.5), [claims.ev_code(repo.name, first[0], first[1])], "%d tests in the code" % n
        tests_files = [p for p in repo.text if claims._is_test_path(p) and not repo.doc[p]]
        if tests_files:
            return 0.4, [_cite(repo, sorted(tests_files)[0], 1, 10)], "test files, no count"
        return 0.0, [], None

    if "commits" in probe:
        rows = _commits_of(repo, ctx["cand"])
        if not rows:
            return 0.0, [], None
        added = sum(r["added"] for r in rows) or 1
        bulk = max(r["added"] for r in rows) / added > 0.5 and len(rows) < GOOD_COMMITS
        score = min(1.0, len(rows) / GOOD_COMMITS) * (0.3 if bulk else 1.0)
        ev = [claims.ev_commit(repo.name, rows[0]["commit"])]
        if len(rows) > 1:
            ev.append(claims.ev_commit(repo.name, rows[-1]["commit"]))
        phrase = "%d commit%s%s" % (len(rows), "" if len(rows) == 1 else "s", ", mostly one big commit" if bulk else "")
        return score, ev, phrase

    if "fixes" in probe:
        mine = {r["commit"] for r in _commits_of(repo, ctx["cand"])}
        fixes = [f for f in facts.get("fixes", []) if f["commit"] in mine]
        if not fixes:
            return 0.0, [], None
        return min(1.0, len(fixes) / 2), [claims.ev_commit(repo.name, f["commit"]) for f in fixes[:2]], \
            "%d bug-fix commit%s" % (len(fixes), "" if len(fixes) == 1 else "s")

    if "classes" in probe:
        classes = [(p, s) for (r, p), syms in sorted(index.symbols.items()) if r == repo.name
                   for s in syms if s["kind"] == "class" and "." not in s["name"]]
        if not classes:
            return 0.0, [], None
        n = len(classes)
        ev = [_cite(repo, p, s["start"], s["end"]) for p, s in classes[:2]]
        return (1.0 if n >= 5 else 0.6 if n >= 2 else 0.3), ev, "%d classes" % n

    if "files_count" in probe:
        code = sorted(f["path"] for f in facts["files"]["list"] if f["lines"] and
                      not late.is_doc(f["path"]) and language(f["path"]) not in NOT_CODE
                      and not claims._is_test_path(f["path"]))
        if not code:
            return 0.0, [], None
        n = len(code)
        return (1.0 if n >= 4 else 0.6 if n >= 2 else 0.2), [_cite(repo, p, 1, 10) for p in code[:2]], \
            "%d code files" % n

    if "design" in probe:
        score, ev, bits = 0.0, [], []
        for p in sorted(repo.text):
            if repo.doc[p] and p.lower().endswith(".md"):
                for i, line in enumerate(repo.text[p], 1):
                    if re.match(r"^\s*#{1,6}\s+.*\b(design|why|trade.?offs?|decisions?|how it works|architecture)\b",
                                line, re.IGNORECASE) and (p, i) not in repo.masked:
                        score += 0.3
                        ev.append(claims.ev_code(repo.name, p, i))
                        bits.append("design notes in %s" % p)
                        break
            if score:
                break
        if facts.get("reverts"):
            score += 0.3
            ev.append(claims.ev_commit(repo.name, facts["reverts"][0]["commit"]))
            bits.append("a reverted change")
        # design reasoning is shown in the interview; the repo can only hint at it
        return min(0.6, score), ev, ", ".join(bits) or None

    if "docs" in probe:
        score, ev, bits = 0.0, [], []
        readme = next((p for p in sorted(repo.text) if re.match(r"(?i)readme", p.rsplit("/", 1)[-1])), None)
        if readme and len(repo.text[readme]) >= 30:
            score += 0.5
            ev.append(_cite(repo, readme, 1, 10))
            bits.append("a %d-line README" % len(repo.text[readme]))
        if any(p.startswith("docs/") and repo.text.get(p) for p in repo.all_paths):
            score += 0.3
            bits.append("a docs folder")
        rows = _commits_of(repo, ctx["cand"])
        if rows and sorted(len(r["subject"]) for r in rows)[len(rows) // 2] >= 20:
            score += 0.2
            bits.append("descriptive commit messages")
        return min(1.0, score), ev, ", ".join(bits) or None

    return 0.0, [], None


_EXT = {".py": "Python", ".java": "Java", ".js": "JavaScript", ".mjs": "JavaScript", ".jsx": "JavaScript",
        ".ts": "TypeScript", ".tsx": "TypeScript", ".cpp": "C++", ".cc": "C++", ".cxx": "C++", ".hpp": "C++",
        ".hh": "C++", ".h": "C/C++ header", ".rs": "Rust", ".go": "Go"}


# ---- scores ----

def _best(found, ctx):
    """The best probe among [(concept, probes)]: (score, evidence, phrase, concept)."""
    best = (0.0, [], None, None)
    for concept, probes in found:
        for probe in probes:
            score, ev, phrase = run_probe(probe, ctx)
            if score > best[0]:
                best = (score, ev, phrase, concept)
    return best


def score_requirement(req, ctx):
    primary, secondary = probes_for(req)
    p_score, p_ev, p_phrase, p_concept = _best(primary, ctx)
    s_score, s_ev, s_phrase, s_concept = _best(secondary, ctx)
    probe = LABEL_WEIGHT * p_score + (1 - LABEL_WEIGHT) * s_score if secondary else p_score

    query = claims.terms(req["text"])
    hits = ctx["index"].search(query, repo=ctx["repo"].name, k=1)
    ceiling = ctx["index"].ceiling(query)
    bm25 = min(1.0, hits[0][0] / ceiling) if hits and ceiling else 0.0

    if primary or secondary:
        score = PROBE_WEIGHT * probe + (1 - PROBE_WEIGHT) * bm25
    else:
        score = min(BM25_ONLY_CAP, bm25)
    evidence = list(p_ev) + [e for e in s_ev if e not in p_ev]
    if hits and len(evidence) < 3:
        c = hits[0][1]
        evidence.append(claims.ev_code(c["repo"], c["path"], c["start"], c["end"]))
    phrase = p_phrase or s_phrase
    if not phrase and hits and bm25 >= 0.3:
        c = hits[0][1]
        phrase = "similar code in %s" % (c["symbol"] or c["path"])
    return {
        "requirement": req["id"], "name": req["name"], "kind": req["kind"],
        "score": round(score, 3), "probe": round(probe, 3), "bm25": round(bm25, 3),
        # what the label asks for ("Python" in "Python: ...") was found, or there is no label probe
        "label_found": bool(p_score) or not primary,
        "concept": p_concept or s_concept, "phrase": phrase, "evidence": evidence[:3],
        "detectors": [c for c, _ in primary] + [c for c, _ in secondary],
    }


def status(row):
    """shown / partly / missing. A requirement whose main ask (its label) is not in the code is
    missing even when its side remarks match: a JavaScript project does not partly show Python."""
    if row["score"] >= 0.5 and row["label_found"]:
        return "shown"
    if row["score"] >= 0.25 and row["label_found"]:
        return "partly"
    return "missing"


def level(score):
    return next(word for limit, word in RELEVANCE_LEVELS if score >= limit)


def headline(result):
    """(level word, must-have requirements shown, must-have requirements) of a project."""
    must = [r for r in result["requirements"] if r["kind"] == "must"]
    return level(result["score"]), sum(status(r) == "shown" for r in must), len(must)


def score_project(reqs, ctx):
    rows = [score_requirement(r, ctx) for r in reqs]
    total = sum(REQUIREMENT_WEIGHT[r["kind"]] for r in rows)
    score = sum(REQUIREMENT_WEIGHT[r["kind"]] * r["score"] for r in rows) / total if total else 0.0
    return {"score": round(score, 3), "requirements": rows}


def text(result, title):
    """The plain relevance text for the brief."""
    rows = result["requirements"]
    if not rows:
        return "The job description lists no concrete requirements, so the projects keep the resume order."
    shown, partly, missing = [], [], []
    for r in rows:
        status(r) == "shown" and shown.append(r)
        status(r) == "partly" and partly.append(r)
        status(r) == "missing" and missing.append(r)

    def item(r):
        return "%s (%s)" % (r["name"], r["phrase"]) if r["phrase"] else r["name"]

    must = [r for r in rows if r["kind"] == "must"]
    must_shown = [r for r in must if status(r) == "shown"]
    out = "%s match for %s: the code shows %d of %d must-have requirements." % (
        level(result["score"]).capitalize(), title or "this job", len(must_shown), len(must))
    if shown:
        out += " Shown: %s." % "; ".join(item(r) for r in shown)
    if partly:
        out += " Partly: %s." % "; ".join(item(r) for r in partly)
    if missing:
        out += " Not seen in the code: %s." % ", ".join(r["name"] for r in missing)
    return out


def statement(result, reqs, repo_name):
    """A brief statement listing the requirements the code shows, with their evidence."""
    shown = [r for r in result["requirements"] if status(r) == "shown"]
    if not shown:
        return None
    by_id = {r["id"]: r for r in reqs}
    evidence = []
    for r in shown:
        for e in r["evidence"][:1]:
            if e not in evidence:
                evidence.append(e)
    evidence = evidence[:5]
    for r in shown[:2]:
        evidence.append({"type": "job_description", "quote": by_id[r["requirement"]]["quote"]})
    return {"text": "The code of %s shows these job requirements: %s." % (
        repo_name, ", ".join(r["name"] for r in shown)), "evidence": evidence}


def order(projects, results):
    """Project names, most relevant first; resume order breaks ties."""
    place = {p["name"]: i for i, p in enumerate(projects)}
    return sorted(place, key=lambda n: (-results[n]["score"] if n in results else 0.0, place[n]))
