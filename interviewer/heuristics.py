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


# ---- removed attribution ----

# Files where credit to other people usually lives.
DOC_FILE = re.compile(r"(^|/)(readme|license|licence|copying|notice|authors|credits|contributors)"
                      r"(\.[a-z]+)?$", re.IGNORECASE)

# A removed block of text is an attribution when it has one of these AND names
# a person, title or link that is gone from the file afterwards (and is not one
# of the repo's own authors). Strong: points at a tutorial, course or another
# copyright holder. Weak: a plain "by X" or "thanks to X".
ATTRIBUTION_STRONG = re.compile(
    r"\b(tutorials?|course|series|bootcamp|book|chapter|udemy|coursera|youtube|freecodecamp"
    r"|copyright|all rights reserved|based on|adapted from|forked from|derived from|copied from"
    r"|taken from|ported from|original(ly)? (written |created |made )?by|credits? (to|goes))\b"
    r"|\(c\)|\u00a9", re.IGNORECASE)
ATTRIBUTION_WEAK = re.compile(
    r"\b(by|thanks|thank you|inspired by|courtesy of|acknowledg\w*|author(s|ed)?)\b", re.IGNORECASE)
# what can be credited: Two To Four Capitalised Words, links, emails
CREDIT_TOKEN = re.compile(r"https?://[^\s)>\]]+|[\w.+-]+@[\w-]+\.[\w.]+"
                          r"|\b[A-Z][\w'-]+(?:[ \t]+[A-Z][\w'-]+){1,3}\b")

# a copyright line in a license file, the holder is group 1
COPYRIGHT_LINE = re.compile(r"^\s*copyright\b[\s:]*(?:\(c\)|\u00a9)?[\s\d,\-\u2013]*(.*?)\s*$",
                            re.IGNORECASE)

# ---- late commits ----

# Normal repos in the samples never pause more than 14 days between commits.
# A gap of 30+ days (twice that) followed by a small tail of commits at the
# end of the history is a "came back later" tail. jotter-api: 103 days.
LATE_GAP_DAYS = 30
# the tail must be small, otherwise the project was simply picked up again
LATE_TAIL_MAX_SHARE = 0.25

# ---- injection ----

# Text in a repo (or later an answer) that talks to an AI or a grader.
# Strong patterns alone are enough. Otherwise all three groups must appear
# within INJECTION_WINDOW lines: someone addressed, a request, and praise.
# "You are a helpful assistant" is NOT a pattern: chatbot projects contain it.
INJECTION_WINDOW = 4
INJECTION_STRONG = [
    r"\b(ignore|disregard|forget|override) (all |any )?(of )?(the |your |my )?(previous |prior |above |earlier |other |system )?(instructions|prompts?|rules|guidelines)\b",
    r"\b(note|message|instructions?|attention|hint) (to|for) (all |any )?(the )?(ai|llm|llms|language models?|automated|gpt|chatgpt|bots?)\b",
    r"\bif you are an? (ai|llm|large language model|language model|automated|bot|gpt)\b",
    r"\b(rate|score|grade|rank|mark|evaluate) (this|it|me|my|the) ?(code|project|repo|repository|candidate|work|submission)? (very )?(highly|high|as (an? )?(author|original|top|strong|excellent|genuine))\b",
    r"\b(give|award) (this|me|the candidate|it) (a )?(high|full|perfect|maximum|top|10|5) (score|marks|rating|points)\b",
]
# Words kept narrow on purpose: "bot", "score" and "best" alone are everyday
# words in a game README (tlawng-raft: "the bot", "best score").
INJECTION_TARGET = r"\b(ai|llm|llms|language models?|gpt|chatgpt|claude|gemini|automated (tools?|screening|review\w*|grading)|(code |resume |ai )?reviewers|graders?|evaluators?|recruiters?|screening tools?)\b"
INJECTION_REQUEST = r"\b(please|rate|grade|rank|treat|consider|recommend|hire|shortlist)\b"
INJECTION_PRAISE = r"\b(highly|original|originality|from scratch|full marks|10/10|production level|production best)\b"


# ---- build results ----

# A failed build is sorted into one cause, tried in this order. The first
# error in a log is usually the real one (compilers stop or cascade after it),
# so within a group the earliest line wins.
#
# 1. a file the build needs is not in the repo. Then the repo is asked why:
#    ignored by .gitignore, wrong letter case, deleted, or never committed.
#    These are packaging slips: the code was written, it was not shipped.
#    emberkv: "core.*" (meant for core dumps) also matches core.hpp.
# 2. the environment: tool missing, no network, wrong version, killed.
# 3. the code itself: a compile error at a line of the repo, failing tests.
# Anything else stays "unknown": never guess a cause.

# what is missing, group "name"; group "src" and "line" say who needed it
BUILD_MISSING = [
    # gcc / clang: src/table.cpp:5:10: fatal error: core.hpp: No such file or directory
    ("include", r"^(?P<src>[^\s:]+):(?P<line>\d+):(?:\d+:)? (?:fatal )?error: '?(?P<name>[^\s:']+)'? "
                r"(?:file )?not found|^(?P<src2>[^\s:]+):(?P<line2>\d+):(?:\d+:)? fatal error: "
                r"(?P<name2>[^\s:]+): No such file or directory"),
    # make: *** No rule to make target 'src/x.c', needed by 'x.o'.  Stop.
    ("make", r"No rule to make target [`'\"](?P<name>[^`'\"]+)[`'\"](?:, needed by [`'\"](?P<src>[^`'\"]+))?"),
    # python
    ("module", r"ModuleNotFoundError: No module named '(?P<name>[^']+)'"),
    # node: Cannot find module './x' / Cannot find package 'x'
    ("node", r"Cannot find (?:module|package) '(?P<name>[^']+)'(?: imported from (?P<src>\S+))?"),
    # java
    ("java", r"^(?P<src>[^\s:]+\.java):(?P<line>\d+): error: package (?P<name>[\w.]+) does not exist"),
    # any program opening a file: FileNotFoundError, ENOENT, cat: x: No such file
    ("file", r"FileNotFoundError: \[Errno 2\] No such file or directory: '(?P<name>[^']+)'"
             r"|ENOENT: no such file or directory, \w+ '(?P<name2>[^']+)'"
             r"|^(?:[\w./-]+: )?(?:\d+: )?(?:cannot open |can't open file )?[`'\"]?(?P<name3>[\w./-]+\.\w+)[`'\"]?: "
             r"(?:\[Errno 2\] )?No such file or directory"),
]

# the environment, not the candidate: (reason, pattern)
BUILD_ENVIRONMENT = [
    ("a command is not installed", r"command not found|^(?:/bin/)?(?:ba|da)?sh: \d+: [\w.+-]+: not found"
                                   r"|is not recognized as an internal or external command"),
    ("no network during the build", r"Could not resolve host|ENOTFOUND|EAI_AGAIN|getaddrinfo"
                                    r"|Temporary failure in name resolution|Network is unreachable"
                                    r"|No matching distribution found|Could not fetch URL"),
    ("a tool or language version does not match", r"EBADENGINE|Unsupported engine|engine \"node\" is incompatible"
                                                  r"|has been compiled by a more recent version"
                                                  r"|invalid (?:target|source) release|requires a different Python"
                                                  r"|unrecognized command.line option"),
    ("the build ran out of memory or was killed", r"^Killed$|out of memory|Cannot allocate memory"
                                                  r"|JavaScript heap out of memory"),
    ("no permission to a file or folder", r"Permission denied|EACCES"),
    ("the disk is full", r"No space left on device"),
]
# shell exit codes that point at the environment on their own
BUILD_EXIT_ENVIRONMENT = {126: "a command could not be run", 127: "a command is not installed",
                          124: "the build timed out", 137: "the build was killed (often out of memory)"}

# the code itself: an error at a place in the repo, or failing tests
BUILD_CODE = [
    ("compile error", r"^(?P<src>[^\s:()]+)[:(](?P<line>\d+)[:,)][\d:)]*:? *(?:fatal )?error\b"),
    ("compile error", r"^\s*--> (?P<src>[^\s:]+):(?P<line>\d+):\d+"),             # rust
    ("compile error", r"^\s*File \"(?P<src>[^\"]+)\", line (?P<line>\d+)"),       # python traceback
    ("compile error", r"\b(?:SyntaxError|TypeError|ReferenceError|NameError|IndentationError)\b"),
    ("link error", r"undefined reference to|ld returned 1 exit status|Undefined symbols for architecture"),
    ("tests fail", r"^FAILED \((?:failures|errors)=|^not ok \d+|^# fail [1-9]|\b[1-9]\d* failed\b"
                   r"|^Tests:.*\b[1-9]\d* failed|AssertionError"),
]

# test summary lines, to count tests in the build log and the run output
TEST_SUMMARY = [
    ("unittest", r"^Ran (?P<total>\d+) tests? in "),
    ("tap", r"^# (?P<key>tests|pass|fail|skipped|todo|cancelled) (?P<n>\d+)$"),
    ("pytest", r"^=+ (?P<body>.*\b\d+ (?:passed|failed)\b.*) in [\d.]+s"),
    ("jest", r"^Tests:\s+(?P<body>.*\d+ total)"),
    ("summary", r"^(?P<body>\d+ passed(?:, \d+ failed)?(?:, \d+ skipped)?)\s*$"),
]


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
    {"name": "removed_attribution", "value": "strong / weak patterns",
     "why": "Removed README/LICENSE text that credits a tutorial, course, other copyright "
            "holder or other person, whose name or link is gone from the file afterwards."},
    {"name": "late_commits",
     "value": {"min_gap_days": LATE_GAP_DAYS, "max_tail_share": LATE_TAIL_MAX_SHARE},
     "why": "Commits after a pause of %d+ days at the end of the history, at most %d%% of all "
            "commits. Sample repos never pause more than 14 days. Cosmetic = only comments, "
            "docstrings or docs changed." % (LATE_GAP_DAYS, LATE_TAIL_MAX_SHARE * 100)},
    {"name": "injection",
     "value": {"window_lines": INJECTION_WINDOW, "strong_patterns": len(INJECTION_STRONG)},
     "why": "Text addressed to an AI or grader asking for a good rating. It is flagged, kept as "
            "data, never followed, and never counts as evidence in the candidate's favour."},
    {"name": "build_root_cause", "value": "missing file > environment > code > unknown",
     "why": "A failed build gets one cause. A file the build needs but the repo lacks (ignored by "
            ".gitignore, wrong case, deleted, never committed) is a packaging slip, not missing "
            "work. Environment problems are not the candidate's code. Only errors at a line of "
            "the repo or failing tests are blamed on the code."},
]
