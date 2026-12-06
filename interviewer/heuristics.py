"""Every threshold and pattern the system uses, in one place, with its reason.

The report will copy the ones that fired into its "heuristics" list, so each
value here needs a short reason a reviewer can check. Measured values on the
sample repos are in doc/forensics.md.
"""

import fnmatch
import re

# ---- line counting ----

# Files whose lines are not counted as written by hand: lock files, minified
# and vendored code. They would make a person who ran "npm install" look like
# the main author.
GENERATED = (
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Pipfile.lock",
    "Cargo.lock", "go.sum", "composer.lock", "Gemfile.lock", "uv.lock",
    "*.min.js", "*.min.css", "*.map",
    "node_modules/*", "*/node_modules/*", "vendor/*", "*/vendor/*",
    "dist/*", "build/*", "__pycache__/*", "*/__pycache__/*",
)


def is_generated(path):
    name = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(path, p) or fnmatch.fnmatchcase(name, p) for p in GENERATED)


# ---- bulk commits ----

# A commit is "bulk" when it adds at least BULK_MIN_LINES lines and at least
# BULK_MIN_SHARE of all lines ever added to the repo. Both must hold: a big
# commit in a big repo is normal, and a small repo's first commit is often
# most of it.
# Samples: in the 11 repos with a normal history the largest commit adds at
# most 339 lines and at most 45% of the lines (roomsplit, "turn it into a
# package and add tests", a 750-line repo). sprint-board's first commit is
# 100% (1,351 lines). So the line floor is what keeps small repos safe.
BULK_MIN_LINES = 500
BULK_MIN_SHARE = 0.5

# A bulk commit alone is weak evidence: many real authors write the code
# locally and push it once. It only counts together with other signals
# (removed attribution, contradicted claims), decided in the report rules.

# ---- timing ----

# Commits whose committer date is this much later than the author date were
# rebased, amended or cherry-picked later. Normal work, but worth a question
# when it changes the story the history tells.
COMMITTED_LATE_DAYS = 7

# ---- commit types ----

# Subjects of bug-fix commits. Good questions: "what was the bug, how did you
# find it?" are easy for the author and hard for someone who only read the code.
FIX_SUBJECT = re.compile(r"\b(fix(e[sd])?|bug(fix)?|hotfix|crash(es|ed)?)\b|^fix[(:]", re.IGNORECASE)

# git revert writes both of these.
REVERT_SUBJECT = re.compile(r'^Revert "')
REVERT_BODY = re.compile(r"This reverts commit ([0-9a-f]{7,40})")


HEURISTICS = [
    {"name": "generated_files", "value": len(GENERATED),
     "why": "Lock files, minified and vendored files are not counted as written lines."},
    {"name": "bulk_commit",
     "value": {"min_lines": BULK_MIN_LINES, "min_share": BULK_MIN_SHARE},
     "why": "A commit adding at least %d lines and at least %d%% of all added lines is a bulk "
            "commit. Alone it is weak evidence; many authors push finished code once."
            % (BULK_MIN_LINES, BULK_MIN_SHARE * 100)},
    {"name": "committed_late", "value": COMMITTED_LATE_DAYS,
     "why": "Committer date more than %d days after the author date means the commit was "
            "rewritten later (rebase, amend, cherry-pick)." % COMMITTED_LATE_DAYS},
]
