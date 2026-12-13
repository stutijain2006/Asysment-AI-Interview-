"""Removed attribution: credit to other people that disappeared from README/LICENSE.

For every commit that changes a README, LICENSE, NOTICE, AUTHORS, ... file, the
file before and after is compared line by line. A removed block counts when it
looks like credit (heuristics.ATTRIBUTION_*) and a name, title or link in it is
gone from the file afterwards and is not one of the repo's own authors. Credit that
moved is not removed: a name still in a README, CREDITS, AUTHORS ... file at HEAD does
not count. A licence does not excuse it: a copy can keep the licence and drop the credit.

Also lists copyright holders in license files at HEAD who are none of the authors.
"""

import difflib
import re

from . import gitrepo
from .heuristics import (ATTRIBUTION_STRONG, ATTRIBUTION_WEAK, COPYRIGHT_LINE, CREDIT_TOKEN,
                         DOC_FILE)

MAX_QUOTE = 400
LICENCE_FILE = re.compile(r"licen[cs]e|copying", re.IGNORECASE)


def _words(text):
    """Words of 2+ letters in any script: a short name (Li Ng) or one in another alphabet is a name too."""
    return {w for w in re.split(r"[\W_]+", text.lower()) if len(w) >= 2}


def author_words(commits):
    """Lower-case words of every author name and email name (before the @)."""
    words = set()
    for c in commits:
        words |= _words(c["author"]["name"])
        words |= _words(c["author"]["email"].split("@")[0])
    return words


def _is_author(token, own):
    if token.startswith("http") or "@" in token:
        return False
    w = _words(token)
    return bool(w) and w <= own


def _quote(lines):
    text = "\n".join(lines).strip()
    return text if len(text) <= MAX_QUOTE else text[:MAX_QUOTE] + "..."


def _flat(text):
    return " ".join(text.lower().split())


def removed_credit(old, new, own, standing=""):
    """Removed blocks of old -> new that drop credit. Returns findings without commit info.

    standing: text of the files that credit people now; what they still name is not dropped."""
    new_text = "\n".join(new).lower()
    standing = _flat(standing)
    found = []
    sm = difflib.SequenceMatcher(None, old, new, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op not in ("delete", "replace"):
            continue
        block = old[i1:i2]
        # a blank line ends a name: "## Credits", "", "The reader ..." is not "Credits The"
        text = " ".join(line if line.strip() else "\n" for line in block)
        strong = ATTRIBUTION_STRONG.search(text)
        if not strong and not ATTRIBUTION_WEAK.search(text):
            continue
        dropped = []
        for m in CREDIT_TOKEN.finditer(text):
            tok = m.group(0).rstrip(".,;:*")
            if tok.lower() not in new_text and _flat(tok) not in standing and not _is_author(tok, own) \
                    and tok not in dropped:
                dropped.append(tok)
        if not dropped:
            continue
        found.append({
            "strength": "strong" if strong else "weak",
            "old_lines": [i1 + 1, i2],
            "removed": _quote(block),
            "replaced_with": _quote(new[j1:j2]) if op == "replace" else "",
            "dropped": dropped,
        })
    return found


def standing_credit(path):
    """The text at HEAD of the files that credit people, licences left out."""
    out = gitrepo.run(path, ["ls-tree", "-r", "-z", "--name-only", "--full-tree", "HEAD"])
    files = [p for p in out.decode("utf-8", "replace").split("\0")
             if DOC_FILE.search(p) and not LICENCE_FILE.search(p)]
    return "\n".join("\n".join(gitrepo.text_lines(b) or [])
                     for b in gitrepo.read_revs(path, ["HEAD:" + p for p in files]) if b is not None)


def scan_history(path, commits, stats, ids):
    own = author_words(commits)
    jobs = []
    for c in commits:
        if len(c["parents"]) != 1:      # root adds only, merges are skipped
            continue
        for added, deleted, file in stats.get(c["commit"], []):
            if DOC_FILE.search(file) and (deleted is None or deleted > 0):
                jobs.append((c, file))
    revs = []
    for c, file in jobs:
        revs += ["%s:%s" % (c["parents"][0], file), "%s:%s" % (c["commit"], file)]
    blobs = gitrepo.read_revs(path, revs)
    standing = standing_credit(path) if jobs else ""

    findings = []
    for n, (c, file) in enumerate(jobs):
        old = gitrepo.text_lines(blobs[2 * n])
        new = gitrepo.text_lines(blobs[2 * n + 1]) or []
        if old is None:
            continue
        for f in removed_credit(old, new, own, standing):
            a = c["author"]
            findings.append(dict(f, commit=c["commit"], path=file,
                                 author=ids[(a["name"], a["email"])]))
    return findings


def license_holders(path, files, commits):
    """Copyright holders in license files at HEAD who are not one of the authors."""
    own = author_words(commits)
    paths = [f["path"] for f in files if DOC_FILE.search(f["path"]) and f["lines"] is not None
             and re.search(r"licen[cs]e|copying|notice", f["path"], re.IGNORECASE)]
    out = []
    for file, data in zip(paths, gitrepo.read_revs(path, ["HEAD:" + p for p in paths])):
        for n, line in enumerate(gitrepo.text_lines(data) or [], 1):
            m = COPYRIGHT_LINE.match(line)
            if not m:
                continue
            holder = m.group(1).strip(" .")
            if not holder or re.search(r"[\[\]<>{}]|your name|full ?name|holders?\b|notice",
                                       holder, re.IGNORECASE):
                continue        # template placeholder or the licence's own wording
            if _words(holder) & own:
                continue
            out.append({
                "path": file, "line": n, "holder": holder,
                "commits": gitrepo.blame_commits(path, file, n, n),
            })
    return out
