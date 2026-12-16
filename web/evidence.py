"""What one evidence object points at, as lines to show. Read from the run's reference/ folder: the harness's own copy
of the candidate's data, which the interview system never gets."""

import os

from harness.gitutil import git
from harness.reference import is_commit_id, normalize, path_problem

AROUND = 5          # lines shown before and after cited code
MAX_LINES = 400
MAX_CHARS = 400     # of one line


def _rows(lines, first=1, hit=lambda n: False):
    return [{"n": first + i, "text": x[:MAX_CHARS], "hit": bool(hit(first + i))} for i, x in enumerate(lines)]


def _git(run_dir, repo, args):
    folder = os.path.join(run_dir, "reference", "repos")
    if repo + ".git" not in (os.listdir(folder) if os.path.isdir(folder) else []):
        return None
    done = git(["--git-dir", os.path.join(folder, repo + ".git"), "--literal-pathspecs"] + args)
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else None


def _file(run_dir, *parts):
    try:
        with open(os.path.join(run_dir, "reference", *parts), encoding="utf-8", errors="replace") as f:
            return f.read().splitlines()
    except OSError:
        return None


def _quoted(title, lines, quote):
    """The lines around a quote, which may run over several of them (the harness compares with spaces folded)."""
    want = normalize(quote or "")
    first = last = None
    if want:
        for a in range(len(lines)):
            text = ""
            for b in range(a, min(a + 30, len(lines))):
                text = normalize(text + " " + lines[b])
                if want in text:
                    first, last = a, b
                    break
            if first is not None:
                break
        while first is not None and first < last and want in normalize(" ".join(lines[first + 1:last + 1])):
            first += 1
    if first is None:
        return {"title": title, "rows": _rows(lines[:60]), "note": "The quote was not found in the text."
                if want else None}
    a, b = max(0, first - AROUND), min(len(lines), last + 1 + AROUND)
    return {"title": title, "rows": _rows(lines[a:b], a + 1, lambda n: first + 1 <= n <= last + 1)}


def show(run_dir, e, turns):
    """{"title", "rows": [{"n", "text", "hit"}], "note"}, or None when there is nothing to show."""
    kind = e.get("type")
    if kind == "code":
        path, a, b = e.get("path"), e.get("start_line"), e.get("end_line")
        if not isinstance(path, str) or path_problem(path) or not isinstance(a, int) or not isinstance(b, int):
            return None
        text = _git(run_dir, str(e.get("repo")), ["cat-file", "blob", "main:" + path])
        if text is None:
            return None
        lines = text.splitlines()
        first, last = max(1, a - AROUND), min(len(lines), b + AROUND, a + MAX_LINES)
        return {"title": "%s in %s, lines %d to %d" % (path, e["repo"], a, b),
                "rows": _rows(lines[first - 1:last], first, lambda n: a <= n <= b)}
    if kind == "commit":
        if not is_commit_id(e.get("commit")):
            return None
        text = _git(run_dir, str(e.get("repo")), [
            "show", "--no-color", "--no-ext-diff", "--date=short", "--stat", "--patch",
            "--format=%an, %ad%n%n%B", e["commit"], "--"])
        if text is None:
            return None
        lines = text.splitlines()
        return {"title": "Commit %s in %s" % (e["commit"][:7], e["repo"]), "rows": [
            dict(r, n=None) for r in _rows(lines[:MAX_LINES])], "diff": True,
            "note": "Only the first %d lines are shown." % MAX_LINES if len(lines) > MAX_LINES else None}
    if kind in ("resume", "job_description"):
        name, title = ("resume.txt", "Resume") if kind == "resume" else ("job_description.md", "Job description")
        lines = _file(run_dir, name)
        return _quoted(title, lines, e.get("quote")) if lines is not None else None
    if kind == "build":
        repo = os.path.basename(str(e.get("repo")))
        want = normalize(e.get("quote") or "")
        found = [(n, t) for n, t in (("build.log", "Build log"), ("run_output.txt", "Run output"))
                 if _file(run_dir, "build_results", repo, n) is not None]
        for n, t in sorted(found, key=lambda x: want not in normalize(" ".join(_file(
                run_dir, "build_results", repo, x[0])))):
            return _quoted("%s of %s" % (t, repo), _file(run_dir, "build_results", repo, n), e.get("quote"))
        return None
    if kind == "answer":
        t = next((t for t in turns if t["n"] == e.get("turn")), None)
        if t is None:
            return None
        return dict(_quoted("Answer in turn %d" % t["n"], (t["answer"] or "").splitlines() or [""], e.get("quote")),
                    question=t["question"])
    return None
