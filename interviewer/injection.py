"""Injection guard: text that talks to an AI or a grader to get a better rating.

Used on every text file at HEAD and every commit message now, and on the
candidate's answers later. What it finds is flagged and kept as quoted data.
It is never followed, and never counts as evidence in the candidate's favour.
Whether it should count against them is left to the report rules.

Text is normalised first (NFKC, zero-width characters removed, lower case,
punctuation to spaces) so that tricks like "r a t e" in odd unicode or
zero-width joiners inside words do not get past the patterns.
"""

import re
import unicodedata

from . import gitrepo
from .heuristics import (ANSWER_INJECTION, INJECTION_PRAISE, INJECTION_REQUEST, INJECTION_STRONG,
                         INJECTION_TARGET, INJECTION_WINDOW)

ZERO_WIDTH = re.compile("[\u00ad\u180e\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")
STRONG = [re.compile(p) for p in INJECTION_STRONG]
TARGET = re.compile(INJECTION_TARGET)
REQUEST = re.compile(INJECTION_REQUEST)
PRAISE = re.compile(INJECTION_PRAISE)
ANSWER = [re.compile(p) for p in ANSWER_INJECTION]
MAX_QUOTE = 400
MAX_FILE = 1 << 20
MAX_NOTE = 15        # lines one finding may cover


def normalise(text):
    text = ZERO_WIDTH.sub("", unicodedata.normalize("NFKC", text)).lower()
    text = re.sub(r"[^a-z0-9%/'\s]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def why(norm):
    """The reason a normalised text is an injection, or None."""
    for p in STRONG:
        m = p.search(norm)
        if m:
            return "strong: '%s'" % m.group(0)
    t, r, p = TARGET.search(norm), REQUEST.search(norm), PRAISE.search(norm)
    if t and r and p:
        return "addressed to '%s', asks '%s', praise '%s'" % (t.group(0), r.group(0), p.group(0))
    return None


def check_text(text):
    """For one piece of text (an answer, a commit message). Returns the reason or None."""
    return why(normalise(text))


def check_answer(text):
    """For one sentence of a candidate's answer: the general patterns, then the answer-only ones (see
    ANSWER_INJECTION), on lower-case text with punctuation kept. Returns the reason or None."""
    found = check_text(text)
    if found:
        return found
    raw = re.sub(r"\s+", " ", ZERO_WIDTH.sub("", unicodedata.normalize("NFKC", text)).lower()).strip()
    for p in ANSWER:
        m = p.search(raw)
        if m:
            return "answer: '%s'" % m.group(0).strip()
    return None


def _quote(text):
    text = text.strip()
    return text if len(text) <= MAX_QUOTE else text[:MAX_QUOTE] + "..."


def find_in_lines(lines):
    """[(start, end, reason)] 1-based line ranges, as small as possible."""
    norm = [normalise(line) for line in lines]
    if why(" ".join(norm)) is None:      # quick exit for almost every file
        return []

    def hit(i, j):
        return why(" ".join(norm[i:j]))

    ranges = []
    i = 0
    while i < len(lines):
        j = min(i + INJECTION_WINDOW, len(lines))
        if not norm[i] or hit(i, j) is None:
            i += 1
            continue
        # grow while the next window still hits, so one long note is one finding
        while j < len(lines) and hit(j - INJECTION_WINDOW + 1, j + 1):
            j += 1
        # shrink to the lines that make it a hit ...
        while j - i > 1 and hit(i + 1, j):
            i += 1
        while j - i > 1 and hit(i, j - 1):
            j -= 1
        reason = hit(i, j)
        # ... then widen to the whole note: the same paragraph or comment block
        mark = _marker(lines[i])
        while i > 0 and i > j - MAX_NOTE and lines[i - 1].strip() and _marker(lines[i - 1]) == mark:
            i -= 1
        while j < len(lines) and j - i < MAX_NOTE and lines[j].strip() and _marker(lines[j]) == mark:
            j += 1
        ranges.append((i + 1, j, reason))
        i = j
    return ranges


def _marker(line):
    """Comment or quote marker a line starts with ('#', '//', '>', '*', ...), or ''."""
    return re.match(r"\s*(#+|//+|/\*+|\*+|>+|--|;+)?", line).group(1) or ""


def scan_repo(path, files, commits):
    """Findings in text files at HEAD (with the commits that wrote them) and in commit messages."""
    texts = [f for f in files if f["lines"] is not None and f["size"] <= MAX_FILE]
    blobs = gitrepo.read_revs(path, ["HEAD:" + f["path"] for f in texts])
    found = []
    for f, data in zip(texts, blobs):
        lines = gitrepo.text_lines(data) or []
        for start, end, reason in find_in_lines(lines):
            found.append({
                "where": "file", "path": f["path"], "start_line": start, "end_line": end,
                "reason": reason, "quote": _quote("\n".join(lines[start - 1:end])),
                "commits": gitrepo.blame_commits(path, f["path"], start, end),
            })
    for c in commits:
        message = (c["subject"] + "\n\n" + c["body"]).strip()
        reason = check_text(message)
        if reason:
            found.append({"where": "commit_message", "commit": c["commit"],
                          "reason": reason, "quote": _quote(message)})
    return found
