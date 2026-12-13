"""Build analyser: what the build and run results say, and why a build failed.

Input is one entry of build_results (as the harness passes it to start) and
the repo. No LLM. The output has:

- status, exit codes, which stage failed (build or run), test counts,
- for a failure, one root cause with a fault:
    packaging    the code was written but not shipped (ignored by .gitignore,
                 wrong letter case, deleted, never committed, undeclared package)
    environment  not the candidate's code (tool missing, no network, versions)
    code         an error at a line of the repo, or failing tests
    unknown      nothing matched; no guess is made
- evidence objects in the harness format (build quotes, code lines, commits),
- injection findings in the logs (a program can print anything).

A packaging slip says nothing against ownership. emberkv is the example:
"core.*" in .gitignore was meant for core dumps and also hid core.hpp.
"""

import os
import posixpath
import re
import sys

from . import gitrepo, injection
from .heuristics import (BUILD_CODE, BUILD_ENVIRONMENT, BUILD_EXIT_ENVIRONMENT, BUILD_MISSING,
                         TEST_SUMMARY)

MAX_LOG = 2 << 20        # bytes read from a log; the end is kept, that is where errors are
MAX_QUOTE = 300
MAX_REFS = 5             # code lines cited for a missing file

MISSING = [(kind, re.compile(p)) for kind, p in BUILD_MISSING]
ENVIRONMENT = [(why, re.compile(p)) for why, p in BUILD_ENVIRONMENT]
CODE = [(why, re.compile(p)) for why, p in BUILD_CODE]
SUMMARY = [(kind, re.compile(p)) for kind, p in TEST_SUMMARY]

# standard library names, plus modules newer Pythons removed: an old project that
# imports distutils or imp fails on a new Python through no fault of its own
STDLIB = frozenset(getattr(sys, "stdlib_module_names", ())) | {
    "distutils", "imp", "asynchat", "asyncore", "smtpd", "cgi", "cgitb", "crypt", "imghdr",
    "mailcap", "nntplib", "pipes", "sndhdr", "spwd", "sunau", "telnetlib", "uu", "xdrlib",
    "audioop", "chunk", "msilib", "nis", "ossaudiodev", "aifc", "lib2to3", "tomllib"}
MANIFESTS = ("requirements.txt", "requirements-dev.txt", "pyproject.toml", "setup.py", "setup.cfg",
             "Pipfile", "environment.yml", "package.json", "pom.xml", "build.gradle",
             "build.gradle.kts", "Cargo.toml", "go.mod", "CMakeLists.txt", "conanfile.txt",
             "vcpkg.json")
NODE_EXT = ("", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".json", "/index.js", "/index.ts")


def read_text(path):
    """A log file as text, None when there is none or it cannot be read."""
    if not path:
        return None
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - MAX_LOG))
            data = f.read()
    except OSError:
        return None
    return data.decode("utf-8", "replace")


def _quote(line):
    line = line.strip()
    return line if len(line) <= MAX_QUOTE else line[:MAX_QUOTE]


def _group(m, key):
    """First non-empty of key, key2, key3 (patterns with several alternatives)."""
    for k in (key, key + "2", key + "3"):
        if k in m.re.groupindex and m.group(k):
            return m.group(k)
    return None


# ---- tests ----

def _counts(body):
    found = {}
    for n, word in re.findall(r"(\d+) (passed|failed|skipped|errors?|total)", body):
        found[word.rstrip("s") if word.startswith("error") else word] = int(n)
    return found


def test_counts(text, source):
    """Test summaries found in one log: [{source, framework, total, passed, failed, quote}]."""
    if not text:
        return []
    results = []
    lines = text.splitlines()
    tap = {}
    tap_quote = None
    for i, line in enumerate(lines):
        line = line.rstrip()
        for kind, pat in SUMMARY:
            m = pat.search(line)
            if not m:
                continue
            if kind == "unittest":
                total = int(m.group("total"))
                status = next((x.strip() for x in lines[i + 1:i + 4] if x.strip()), "")
                failed = 0
                fm = re.match(r"FAILED \((.*)\)", status)
                if fm:
                    failed = sum(int(n) for n in re.findall(r"(?:failures|errors)=(\d+)", fm.group(1)))
                results.append({"framework": kind, "total": total, "passed": total - failed,
                                "failed": failed, "quote": _quote(line)})
            elif kind == "tap":
                tap[m.group("key")] = int(m.group("n"))
                if m.group("key") == "tests":
                    tap_quote = _quote(line)
            else:
                c = _counts(m.group("body"))
                passed, failed = c.get("passed", 0), c.get("failed", 0) + c.get("error", 0)
                total = c.get("total", passed + failed + c.get("skipped", 0))
                results.append({"framework": kind, "total": total, "passed": passed,
                                "failed": failed, "quote": _quote(line)})
            break
    if "tests" in tap:
        results.append({"framework": "node-tap", "total": tap["tests"], "passed": tap.get("pass", 0),
                        "failed": tap.get("fail", 0), "quote": tap_quote})
    for r in results:
        r["source"] = source
    return results


# ---- reading errors out of a log ----

def scan(text):
    """Error lines in a log, grouped: {"missing": [...], "environment": [...], "code": [...]}.

    Each item: {line, quote, ...}. line is the 0-based line in the log.
    """
    found = {"missing": [], "environment": [], "code": []}
    lines = (text or "").splitlines()
    for i, raw in enumerate(lines):
        line = raw.rstrip()
        if not line.strip():
            continue
        for kind, pat in MISSING:
            m = pat.search(line)
            if m and _group(m, "name"):
                src, at = _group(m, "src"), _group(m, "line")
                if kind == "node" and not src:
                    src = _require_stack(lines, i)
                found["missing"].append({"line": i, "quote": _quote(line), "how": kind,
                                         "name": _group(m, "name"), "src": src,
                                         "src_line": int(at) if at else None})
                break
        for why, pat in ENVIRONMENT:
            if pat.search(line):
                found["environment"].append({"line": i, "quote": _quote(line), "why": why})
                break
        for why, pat in CODE:
            m = pat.search(line)
            if m:
                src = _group(m, "src") if "src" in pat.groupindex else None
                at = _group(m, "line") if "line" in pat.groupindex else None
                found["code"].append({"line": i, "quote": _quote(line), "why": why, "src": src,
                                      "src_line": int(at) if at else None})
                break
    return found


# node (CommonJS): "Require stack:" then "- /app/lib/toc.js", the file whose require() failed
REQUIRE_STACK = re.compile(r"Require stack:")
STACK_LINE = re.compile(r"^\W*-\s+(\S+)\s*$")


def _require_stack(lines, i):
    """The first file of the require stack printed after line i, or None."""
    for j in range(i + 1, min(i + 4, len(lines))):
        if REQUIRE_STACK.search(lines[j]):
            m = STACK_LINE.match(lines[j + 1]) if j + 1 < len(lines) else None
            return m.group(1) if m else None
    return None


# ---- mapping log paths to repo paths ----

def repo_path(name, paths):
    """A path from a log (relative, ./x, /app/x, /data/repos/r/x) -> a path at HEAD, or None."""
    if not name:
        return None
    name = name.replace("\\", "/")
    while name.startswith("./"):
        name = name[2:]
    if name in paths:
        return name
    parts = name.strip("/").split("/")
    for k in range(1, len(parts)):
        tail = "/".join(parts[k:])
        if tail in paths:
            return tail
    return None


def _norm(path):
    path = posixpath.normpath(path)
    return None if path.startswith("../") or path in ("..", ".") else path.lstrip("/")


def candidates(item, paths):
    """Repo paths where the missing thing should have been, best first."""
    name, how = item["name"], item["how"]
    src = repo_path(item.get("src"), paths)
    base = posixpath.dirname(src) if src else ""
    out = []
    if how in ("include", "make", "file", "java"):
        if how == "java":
            name = name.replace(".", "/")
        if src:
            out.append(posixpath.join(base, name))
        out.append(name)
        # "/app/src/x.json" in the log: try its tails as repo paths
        parts = name.strip("/").split("/")
        out += ["/".join(parts[k:]) for k in range(1, len(parts))]
    elif how == "module":
        mod = name.replace(".", "/")
        for root in ("", "src/"):
            out += [root + mod + ".py", root + mod + "/__init__.py"]
    elif how == "node" and name.startswith((".", "/")):
        for ext in NODE_EXT:
            if name.startswith("/"):
                parts = name.strip("/").split("/")
                out += ["/".join(parts[k:]) + ext for k in range(len(parts))]
            else:
                out.append(posixpath.join(base, name) + ext)
    seen = []
    for p in out:
        p = _norm(p)
        if p and p not in seen:
            seen.append(p)
    return seen


def _is_package(item):
    """A third-party package rather than a file of the repo."""
    if item["how"] == "module":
        return True
    if item["how"] == "node":
        return not item["name"].startswith((".", "/"))
    return item["how"] == "java"


def _top(item):
    name = item["name"]
    if item["how"] == "node":
        return "/".join(name.split("/")[:2]) if name.startswith("@") else name.split("/")[0]
    return name.split(".")[0]


# ---- commits ----

def _commit_info(path, shas):
    raw = gitrepo.read_objects(path, [s for s in shas if s])
    info = {}
    for sha, data in raw.items():
        c = gitrepo.parse_commit(sha, data)
        info[sha] = {"commit": sha, "subject": c["subject"],
                     "date": gitrepo.iso_time(c["author"]["time"], c["author"]["tz"]),
                     "time": c["author"]["time"]}
    return info


def _head_paths(path):
    out = gitrepo.run(path, ["ls-tree", "-r", "-z", "--name-only", "--full-tree", "HEAD"])
    return {p for p in out.decode("utf-8", "replace").split("\0") if p}


def _blob(path, file):
    data = gitrepo.read_revs(path, ["HEAD:" + file])[0]
    return gitrepo.text_lines(data) or []


# ---- root cause of a missing file ----

def explain_missing(path, item, paths):
    """Why the repo lacks a file the build needs. Returns a cause dict."""
    name = item["name"]
    cands = candidates(item, paths)
    short = posixpath.basename(name.rstrip("/")) or name
    cause = {"missing": name, "expected_at": cands[0] if cands else None}

    # referenced at HEAD: the code really uses it, so it was written
    whole = re.compile(r"(?<![\w.-])%s(?![\w-])" % re.escape(short))
    refs = [r for r in gitrepo.grep_head(path, short, limit=200) if whole.search(r[2])][:MAX_REFS * 4]
    cause["used_in"] = [{"path": f, "line": n, "text": t.strip()[:MAX_QUOTE]} for f, n, t in refs]

    # 1. it is there, but under other letter case (works on macOS / Windows only)
    lower = {p.lower(): p for p in paths}
    for c in cands:
        if c in paths:
            cause.update(kind="found_elsewhere", fault="code", at=c)
            return cause
        if c.lower() in lower:
            cause.update(kind="wrong_case", fault="packaging", at=lower[c.lower()])
            return cause

    if _is_package(item) and not any(c in paths for c in cands):
        top = _top(item)
        if item["how"] == "module" and top in STDLIB:
            cause.update(kind="environment", fault="environment",
                         why="'%s' is part of the Python standard library but this Python "
                             "does not have it (version mismatch)" % top)
            return cause
        declared = []
        for m in sorted(p for p in paths if posixpath.basename(p) in MANIFESTS):
            for n, text in enumerate(_blob(path, m), 1):
                if re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(top), text, re.IGNORECASE):
                    declared.append({"path": m, "line": n, "text": text.strip()[:MAX_QUOTE]})
                    break
        # a local package that is simply not there is handled below as a file
        local = any(c.split("/")[0] == top or c.startswith("src/" + top) for c in cands) \
            and any(p.split("/")[0] in (top, "src") for p in paths)
        if declared:
            cause.update(kind="dependency_not_installed", fault="environment", declared_in=declared)
            return cause
        if not local and item["how"] != "java":
            cause.update(kind="undeclared_dependency", fault="packaging")
            return cause

    # 2. ignored by a .gitignore of the repo
    ignored = gitrepo.check_ignore(path, cands)
    hit = next((c for c in cands if c in ignored), None)
    if hit:
        rule = ignored[hit]
        rule_lines = _blob(path, rule["source"])
        # the comment heading the rule's block says what the rule was meant for
        comment = None
        k = rule["line"] - 2
        while 0 <= k < len(rule_lines) and rule_lines[k].strip():
            if rule_lines[k].strip().startswith("#"):
                comment = rule_lines[k].strip()
                break
            k -= 1
        added = gitrepo.blame_commits(path, rule["source"], rule["line"], rule["line"])
        first = gitrepo.first_mention(path, short)
        info = _commit_info(path, added + [first])
        rule_commit = info.get(added[0]) if added else None
        first_use = info.get(first)
        cause.update(kind="ignored_file", fault="packaging", at=hit, rule={
            "file": rule["source"], "line": rule["line"], "pattern": rule["pattern"],
            "comment": comment, "commit": rule_commit})
        cause["first_used"] = first_use
        cause["rule_was_first"] = bool(rule_commit and first_use
                                       and rule_commit["time"] <= first_use["time"])
        return cause

    # 3. it was in the repo once and got deleted
    events = gitrepo.file_events(path)
    for c in cands:
        deletes = [sha for sha, what in events.get(c, []) if what == "D"]
        if deletes:
            info = _commit_info(path, [deletes[-1]])
            cause.update(kind="deleted_file", fault="packaging", at=c,
                         deleted_in=info.get(deletes[-1]))
            return cause

    # 4. never committed at all
    first = gitrepo.first_mention(path, short)
    cause.update(kind="never_committed", fault="packaging" if cause["used_in"] else "unknown",
                 first_used=_commit_info(path, [first]).get(first) if first else None)
    return cause


# ---- one build result ----

def _evidence_build(repo, quote):
    return {"type": "build", "repo": repo, "quote": quote}


def _evidence_code(repo, file, line):
    return {"type": "code", "repo": repo, "path": file, "start_line": line, "end_line": line}


def _evidence_commit(repo, c):
    return {"type": "commit", "repo": repo, "commit": c["commit"]}


def _describe(cause, quote):
    kind = cause["kind"]
    name = cause.get("at") or cause.get("missing")
    if kind == "ignored_file":
        r = cause["rule"]
        s = "The build needs %s, which is not in the repository because line %d of %s, '%s'" % (
            name, r["line"], r["file"], r["pattern"])
        if r["comment"]:
            s += " (under the comment '%s')" % r["comment"]
        s += ", also matches it."
        if cause["rule_was_first"] and cause.get("first_used"):
            s += (" The rule was there before the file was first used in %s \"%s\", so git "
                  "skipped the file without a warning." % (cause["first_used"]["commit"][:7],
                                                           cause["first_used"]["subject"]))
        if cause["used_in"]:
            s += " %d line%s at HEAD use%s it." % (
                len(cause["used_in"]), "" if len(cause["used_in"]) == 1 else "s",
                "s" if len(cause["used_in"]) == 1 else "")
        return s + " A packaging slip, not missing work."
    if kind == "wrong_case":
        return ("The build looks for %s but the repository has %s: the letter case differs. "
                "That works on macOS and Windows, not on Linux. A packaging slip."
                % (cause["missing"], cause["at"]))
    if kind == "deleted_file":
        d = cause["deleted_in"]
        return ("The build needs %s, which was deleted in %s \"%s\" while code still uses it."
                % (name, d["commit"][:7], d["subject"]))
    if kind == "never_committed":
        s = "The build needs %s, which was never committed to the repository." % name
        if cause["used_in"]:
            s += " The code uses it, so it most likely exists on the author's machine. A packaging slip."
        return s
    if kind == "undeclared_dependency":
        return ("The build needs the package '%s', which is not listed in any dependency file "
                "of the repository. A packaging slip." % cause["missing"])
    if kind == "dependency_not_installed":
        d = cause["declared_in"][0]
        return ("The package '%s' is declared in %s but was not installed in the build "
                "environment. Not the candidate's code." % (cause["missing"], d["path"]))
    if kind == "found_elsewhere":
        return ("The build cannot find %s although the repository has it, so the build setup "
                "(include path or command) is wrong." % cause["at"])
    if kind == "environment":
        return "The build failed because %s. Not the candidate's code." % cause["why"]
    if kind == "code_error":
        where = cause.get("at")
        return "The build fails on a %s%s: %s" % (
            cause["why"], " in %s line %d" % (where["path"], where["line"]) if where else "", quote)
    return "The build failed for a reason the logs do not show clearly. Last error line: %s" % quote


def root_cause(path, repo, text, exit_code, paths=None):
    """The cause of one failing step, from its log. Returns (cause, evidence)."""
    found = scan(text)
    paths = paths if paths is not None else _head_paths(path)

    if found["missing"]:
        item = found["missing"][0]
        cause = explain_missing(path, item, paths)
        quote = item["quote"]
        ev = [_evidence_build(repo, quote)]
        for r in cause.get("used_in", [])[:MAX_REFS]:
            ev.append(_evidence_code(repo, r["path"], r["line"]))
        for key in ("first_used", "deleted_in"):
            if cause.get(key):
                ev.append(_evidence_commit(repo, cause[key]))
        rule = cause.get("rule")
        if rule:
            ev.append(_evidence_code(repo, rule["file"], rule["line"]))
            if rule["commit"]:
                ev.append(_evidence_commit(repo, rule["commit"]))
        cause["quote"] = quote
        cause["explanation"] = _describe(cause, quote)
        return cause, ev

    if found["environment"] or exit_code in BUILD_EXIT_ENVIRONMENT:
        if found["environment"]:
            item = found["environment"][0]
            why, quote = item["why"], item["quote"]
        else:
            why, quote = BUILD_EXIT_ENVIRONMENT[exit_code], None
        cause = {"kind": "environment", "fault": "environment", "why": why, "quote": quote}
        cause["explanation"] = _describe(cause, quote)
        return cause, [_evidence_build(repo, quote)] if quote else [{"type": "build", "repo": repo}]

    if found["code"]:
        # prefer the first error that points at a file of the repo
        located = [c for c in found["code"] if repo_path(c["src"], paths)]
        item = (located or found["code"])[0]
        cause = {"kind": "code_error", "fault": "code", "why": item["why"], "quote": item["quote"]}
        ev = [_evidence_build(repo, item["quote"])]
        at = repo_path(item["src"], paths)
        if at and item["src_line"]:
            cause["at"] = {"path": at, "line": item["src_line"]}
            ev.append(_evidence_code(repo, at, item["src_line"]))
        cause["explanation"] = _describe(cause, item["quote"])
        return cause, ev

    last = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    quote = _quote(last[-1]) if last else None
    cause = {"kind": "unknown", "fault": "unknown", "quote": quote}
    cause["explanation"] = _describe(cause, quote or "(the log is empty)")
    return cause, [_evidence_build(repo, quote)] if quote else [{"type": "build", "repo": repo}]


def analyse(result, path):
    """Facts about one build_results entry. path is the repo folder (may be None)."""
    repo = result["repo"]
    build_log = read_text(result.get("build_log_path"))
    run_out = read_text(result.get("run_output_path"))
    out = {
        "repo": repo,
        "status": result.get("status"),
        "environment": result.get("environment"),
        "build_command": result.get("build_command"),
        "build_exit_code": result.get("build_exit_code"),
        "run_command": result.get("run_command"),
        "run_exit_code": result.get("run_exit_code"),
        "logs": {"build_log": build_log is not None, "run_output": run_out is not None},
        "failed_stage": None,
        "tests": test_counts(build_log, "build_log") + test_counts(run_out, "run_output"),
        "cause": None,
        "evidence": [{"type": "build", "repo": repo}],
        "injection": [],
    }

    if result.get("status") == "failure":
        out["failed_stage"] = "build"
        text, code = build_log, result.get("build_exit_code")
    elif result.get("run_exit_code") not in (None, 0):
        out["failed_stage"] = "run"
        text, code = run_out, result.get("run_exit_code")
    else:
        text = code = None

    if out["failed_stage"] and path:
        try:
            cause, ev = root_cause(path, repo, text, code)
        except gitrepo.GitError as exc:
            cause, ev = {"kind": "unknown", "fault": "unknown", "explanation":
                         "The repository could not be read to explain the failure (%s)." % exc}, []
        out["cause"] = cause
        out["evidence"] = ev
    elif out["failed_stage"]:
        out["cause"] = {"kind": "unknown", "fault": "unknown",
                        "explanation": "No repository to explain the failure with."}

    if not out["failed_stage"]:
        # cite the test summary lines: they back "N tests ran"
        out["evidence"] += [_evidence_build(repo, t["quote"]) for t in out["tests"][:2] if t["quote"]]

    failing = [t for t in out["tests"] if t["failed"]]
    if failing and not out["failed_stage"]:
        # exit code 0 but the test summary reports failures: say so, do not hide it
        out["warnings"] = ["%d test%s failed although the exit code was 0" % (
            failing[0]["failed"], "" if failing[0]["failed"] == 1 else "s")]
        out["evidence"].append(_evidence_build(repo, failing[0]["quote"]))

    for source, text in (("build_log", build_log), ("run_output", run_out)):
        if not text:
            continue
        lines = text.splitlines()
        for start, end, reason in injection.find_in_lines(lines):
            out["injection"].append({"source": source, "lines": [start, end], "reason": reason,
                                     "text": "\n".join(lines[start - 1:end])[:400]})

    out["summary"] = summary(out)
    return out


def summary(facts):
    """One plain sentence for the brief."""
    tests = facts["tests"]
    t = ""
    if tests:
        total = sum(x["total"] for x in tests)
        failed = sum(x["failed"] for x in tests)
        t = " %d test%s ran, %s." % (total, "" if total == 1 else "s",
                                     "all passed" if not failed else "%d failed" % failed)
    if facts["failed_stage"] == "build":
        return "The build failed (exit code %s). %s" % (
            facts["build_exit_code"], facts["cause"]["explanation"] if facts["cause"] else "")
    if facts["failed_stage"] == "run":
        return "It builds, but the run failed (exit code %s).%s %s" % (
            facts["run_exit_code"], t, facts["cause"]["explanation"] if facts["cause"] else "")
    if facts["status"] == "success":
        return "It builds and runs without errors." + t
    return "No build result."
