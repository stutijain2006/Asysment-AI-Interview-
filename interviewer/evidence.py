"""Evidence validator: every evidence object is checked before a reply leaves.

The same rules the harness uses (docs/REPORT_FORMAT.md, "Evidence"):

- code     the file is a regular file on main, 1 <= start_line <= end_line <= its line count
- commit   7-40 lowercase hex, names exactly one commit, and that commit is on main
- build    the repo has a build result; a quote occurs in its build log or run output
- answer   the turn was recorded and the quote occurs in that answer
- resume / job_description   the quote occurs in that text

Quotes are compared after every run of spaces, tabs and line breaks becomes one
space, as in the harness. Anything that fails is dropped (and logged), never
sent: a reply with fewer citations is better than one with a wrong citation.
"""

import re
import sys

from . import gitrepo

COMMIT_ID = re.compile(r"[0-9a-f]{7,40}")
SPACES = re.compile(r"[ \t\r\n]+")
TYPES = ("code", "commit", "build", "answer", "resume", "job_description")
REV = "main"   # the harness checks paths and commits against main


def normalize(text):
    return SPACES.sub(" ", text).strip(" ")


def path_problem(path):
    if not isinstance(path, str) or not path.strip():
        return "no path"
    if "\0" in path or path.startswith("/"):
        return "not a relative path"
    if any(seg in ("", ".", "..") for seg in path.split("/")):
        return "empty, . or .. segment"
    return None


def _text(value):
    return isinstance(value, str) and value.strip() != ""


def _int(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def key(item):
    """A hashable key for dropping duplicate evidence objects."""
    return tuple(sorted((k, str(v)) for k, v in item.items()))


class Checker:
    """Checks evidence against the material given to start, with caches."""

    def __init__(self, repos=None, resume_text="", job_text="", build_texts=None, log=None):
        self.repos = dict(repos or {})                      # name -> path
        self.resume = normalize(resume_text or "")
        self.job = normalize(job_text or "")
        self.builds = {name: [normalize(t) for t in texts if t]
                       for name, texts in (build_texts or {}).items()}   # name -> [log, run output]
        self.answers = {}                                   # turn -> normalized answer
        self._lines = {}
        self._commits = {}
        self._revs = {}
        self.dropped = []
        self.log = log or (lambda message: print(message, file=sys.stderr, flush=True))

    def add_answer(self, turn, answer):
        self.answers[turn] = normalize(answer or "")

    # ---- git lookups ----

    def _rev(self, path):
        if path not in self._revs:
            try:
                gitrepo.run(path, ["rev-parse", "--verify", "--quiet", REV + "^{commit}"])
                self._revs[path] = REV
            except gitrepo.GitError:
                self._revs[path] = "HEAD"
        return self._revs[path]

    def line_count(self, repo, path):
        k = (repo, path)
        if k not in self._lines:
            self._lines[k] = self._line_count(self.repos[repo], path)
        return self._lines[k]

    def _line_count(self, root, path):
        try:
            rev = self._rev(root)
            listed = gitrepo.run(root, ["--literal-pathspecs", "ls-tree", "-z", rev, "--", path])
        except gitrepo.GitError:
            return None
        mode = None
        for entry in listed.split(b"\0"):
            meta, _, name = entry.partition(b"\t")
            if name.decode("utf-8", "replace") == path:
                mode = meta.split(b" ")[0]
        if mode not in (b"100644", b"100755"):
            return None
        try:
            data = gitrepo.run(root, ["cat-file", "blob", "%s:%s" % (rev, path)])
        except gitrepo.GitError:
            return None
        lines = data.split(b"\n")
        if lines[-1] == b"":
            lines.pop()
        return len(lines)

    def commit_ok(self, repo, sha):
        k = (repo, sha)
        if k not in self._commits:
            root = self.repos[repo]
            try:
                full = gitrepo.run(root, ["rev-parse", "--verify", "--quiet", sha + "^{commit}"]
                                   ).decode("ascii", "replace").strip()
                gitrepo.run(root, ["merge-base", "--is-ancestor", full, self._rev(root)])
                self._commits[k] = bool(full)
            except gitrepo.GitError:
                self._commits[k] = False
        return self._commits[k]

    # ---- one object ----

    def problem(self, item):
        """None when the evidence object resolves, else a short reason."""
        if not isinstance(item, dict):
            return "not an object"
        kind = item.get("type")
        if kind not in TYPES:
            return "unknown type %r" % (kind,)
        if kind in ("code", "commit", "build"):
            if item.get("repo") not in self.repos:
                return "unknown repo %r" % (item.get("repo"),)
        if kind == "code":
            a, b = item.get("start_line"), item.get("end_line")
            if not (_int(a) and _int(b)):
                return "line numbers must be integers >= 1"
            if b < a:
                return "end_line before start_line"
            bad = path_problem(item.get("path"))
            if bad:
                return bad
            count = self.line_count(item["repo"], item["path"])
            if count is None:
                return "no such file on main: %s" % item["path"]
            if b > count:
                return "%s has %d lines, cited %d-%d" % (item["path"], count, a, b)
            return None
        if kind == "commit":
            sha = item.get("commit")
            if not isinstance(sha, str) or not COMMIT_ID.fullmatch(sha):
                return "bad commit id %r" % (sha,)
            return None if self.commit_ok(item["repo"], sha) else "commit %s not on main" % sha
        if kind == "build":
            if item["repo"] not in self.builds:
                return "no build result for %s" % item["repo"]
            if "quote" not in item:
                return None
            return self._quote(item.get("quote"), self.builds[item["repo"]], "build output")
        if kind == "answer":
            turn = item.get("turn")
            if not _int(turn) or turn not in self.answers or not self.answers[turn]:
                return "no recorded answer for turn %r" % (turn,)
            return self._quote(item.get("quote"), [self.answers[turn]], "the answer")
        source = self.resume if kind == "resume" else self.job
        return self._quote(item.get("quote"), [source], kind)

    @staticmethod
    def _quote(quote, sources, where):
        if not _text(quote):
            return "empty quote"
        q = normalize(quote)
        if any(q in s for s in sources):
            return None
        return "quote not found in %s: %r" % (where, quote[:60])

    # ---- lists and replies ----

    def clean(self, items, where=""):
        """The objects of an evidence list that resolve, duplicates removed, in order."""
        out, seen = [], set()
        for item in items or []:
            bad = self.problem(item)
            if bad:
                self.dropped.append({"where": where, "reason": bad})
                self.log("evidence dropped%s: %s" % (" in " + where if where else "", bad))
                continue
            k = key(item)
            if k not in seen:
                seen.add(k)
                out.append(item)
        return out

    def clean_brief(self, brief):
        """Clean every evidence list of a brief in place.

        A statement left with no evidence is removed. A verified or contradicted
        claim left with none becomes unverifiable: a status needs its evidence.
        """
        for extra in ("summary_evidence",):
            if extra in brief:
                brief[extra] = self.clean(brief[extra], extra)
        for p in brief.get("projects", []):
            name = p.get("name", "?")
            if "overview_evidence" in p:
                p["overview_evidence"] = self.clean(p["overview_evidence"], "%s overview" % name)
            for c in p.get("claims", []):
                c["evidence"] = self.clean(c.get("evidence"), "%s claim" % name)
                if not c["evidence"] and c.get("status") != "unverifiable":
                    self.log("claim of %s set to unverifiable: no evidence left" % name)
                    c["status"] = "unverifiable"
            kept = []
            for s in p.get("statements", []):
                s["evidence"] = self.clean(s.get("evidence"), "%s statement" % name)
                if s["evidence"]:
                    kept.append(s)
                else:
                    self.log("statement of %s removed: no evidence left" % name)
            p["statements"] = kept
        for item in brief.get("plan", []):
            if "evidence" in item:
                item["evidence"] = self.clean(item["evidence"], "plan")
        return brief
