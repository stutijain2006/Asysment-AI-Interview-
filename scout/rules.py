"""Every threshold of the candidate search (the bonus), with why it is what it is. doc/scout.md has the tests.

Nothing here is used by the interviews: the scout is a separate program (python3 -m scout) and the only part of
the project that goes on the internet.
"""

import re

# ---- vague job description ----

# A requirement is concrete when code can show it: it names a language or tool of interviewer TECH, or a skill of
# interviewer CONCEPTS (testing, SQL, an HTTP API ...). The rest is asked of people, not of code.
SOFT = re.compile(
    r"\b(?:passion\w*|passionate|motivated|self.starter|team player|rock ?star|ninja|guru|hustle|go.getter|"
    r"fast learner|quick learner|eager|enthusias\w*|attitude|culture fit|communicat\w*|interpersonal|"
    r"detail.oriented|hard.working|positive|proactive|ownership|leadership|can.do|growth mindset|love[sd]? (?:to )?"
    r"cod\w+|smart|talented|curious|creative|energetic|dynamic|flexible|work under pressure|multitask\w*)\b",
    re.IGNORECASE)
# refuse when fewer requirements than this are concrete: one skill cannot tell candidates apart
MIN_CONCRETE = 2
# and when no must-have is concrete (the search would be for the nice-to-haves only)
MIN_CONCRETE_MUST = 1

# What a refused JD could ask for instead (advice.py). A trait code cannot show becomes the nearest thing it can,
# written so that the interviews' detectors read it (each line is checked in tests/test_scout.py). Only detectors
# whose links were right when read by hand are used (doc/scout.md, "Checking the checks"): documentation and
# testing. "Team player" -> "Git in a team" and "problem solver" -> "a bug fixed" were left out on purpose: those
# links were mostly weak (commit counts in one-person repositories, one-line fixes). Every other trait
# ("passionate", "rockstar", "fast learner") is left to the interview.
TRAIT_TO_CODE = [
    (r"communicat\w*|explain\w*|written|documentation",
     "Documentation: a README that says how to run the project, and commit messages that say why"),
    (r"detail.oriented|attention to detail|careful|quality",
     "Testing: writes tests for their own code"),
]
# "you love to code" says nothing about which code: the advice asks for the language. The line names no language
# itself, or the draft could be searched with as it is, for the example language.
LANGUAGE_PLACEHOLDER = "[language]: the main language of the work"
# phrases that stand in for a list of tools
VAGUE_TECH = re.compile(r"modern (?:technolog\w+|tools|stack|frameworks?)|latest (?:tech\w*|tools)|various "
                        r"(?:technolog\w+|languages)|any (?:programming )?language|(?:the|our|a) tech stack|"
                        r"cutting.edge \w+|new technolog\w+", re.IGNORECASE)

# ---- search (GitHub REST API) ----

API = "https://api.github.com"
SEARCH_QUERIES = 3            # repository searches per run (unauthenticated: 10 a minute)
SEARCH_PER_PAGE = 50
ACTIVE_DAYS = 365             # a repository pushed in the last year
REPO_MIN_KB, REPO_MAX_KB = 20, 50_000     # not empty, small enough to clone and read in seconds
MAX_STARS = 500               # popular projects are rarely one person's work
MAX_CANDIDATES = 16           # accounts checked at most (2 API requests each without a token)
SHORTLIST = 5                 # checking stops once this many are verified
REPOS_PER_CANDIDATE = 2
# GitHub search terms for interviewer CONCEPTS a JD names; the others (Testing, Version control, Design reasoning
# ...) are not words a repository's name or description holds, so they are only checked in the code
CONCEPT_TERMS = {"HTTP API": "api", "SQL": "sql", "Caching": "cache", "Data pipelines": "etl",
                 "Web front end": "frontend", "Asynchronous code": "async", "Benchmarking": "benchmark",
                 "Scheduling jobs": "scheduler", "CSV and JSON files": "csv", "Data validation": "validation"}
# seconds between requests: search 10 a minute without a token (30 with), others 60 an hour (5000 with)
PACE = {"search": (10.0, 3.0), "core": (1.0, 0.2)}
# a "secondary" limit (403 without retry-after): GitHub asks to wait at least a minute, then back off
SECONDARY_WAIT = 65
STOP_AT_REMAINING = 2         # never use the last requests of the hour: a rate-limited client must stop

# ---- verification ----

OWN_SHARE = 0.5               # the account wrote at least half of the lines ever added
BULK_SHARE = 0.8              # one commit of the account brought this share of all lines: not shown as work
CLONE_SECONDS = 120
# a removed-credit finding counts against the account only when one of these lines loses a name (verify.py)
CREDIT_LINE = re.compile(
    r"copyright|\(c\)|\u00a9|all rights reserved|based on|adapted from|forked from|derived from|copied from|"
    r"taken from|ported from|original(?:ly)? (?:written |created |made )?by|credits? (?:to|goes)|tutorial|course|"
    r"udemy|coursera|youtube|freecodecamp|bootcamp|\b(?:book|chapter|series)\b.*\bby\b", re.IGNORECASE)
# files that show no skill of the account: other people's code kept in the repository, generated files, lock
# files, and tool settings (a path part that starts with a dot: .github/, .vscode/, .gitignore)
# a "copyright holder" that is the licence's own text, not a name (Apache, CC0)
LICENCE_WORDING = re.compile(r"\b(?:licen[cs]e[ds]?|rights?|works?|reproduce|grant(?:ed|s)?|derivative|permission)\b",
                             re.IGNORECASE)
NOT_OWN_CODE = re.compile(
    r"(?:^|/)(?:vendor|vendors|third[_-]?party|external|extern|deps|node_modules|bower_components|dist|build)/"
    r"|(?:^|/)\.[^/]+"
    r"|(?:^|/)(?:package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|Pipfile\.lock|Cargo\.lock|go\.sum|"
    r"composer\.lock|Gemfile\.lock)$"
    r"|\.min\.(?:js|css)$|_pb2\.py$|\.pb\.go$|\.generated\."
    # data and output files: measurements, logs, tables
    r"|\.(?:csv|tsv|log|hgrm|dat|out)$", re.IGNORECASE)
COMMIT_PAGES = 3              # commits of the account, 100 a page

RULES = [
    {"name": "vague_jd", "value": {"min_concrete": MIN_CONCRETE, "min_concrete_must": MIN_CONCRETE_MUST},
     "why": "A requirement is concrete when code can show it (a language, a tool, or a skill such as testing or "
            "SQL, by the interviews' own detectors). The JD is refused, with the reasons, when fewer than %d "
            "requirements or no must-have are concrete: the search could not tell one candidate from another."
            % MIN_CONCRETE},
    {"name": "search",
     "value": {"queries": SEARCH_QUERIES, "active_days": ACTIVE_DAYS, "size_kb": [REPO_MIN_KB, REPO_MAX_KB],
               "max_stars": MAX_STARS, "candidates": MAX_CANDIDATES, "shortlist": SHORTLIST,
               "repos_each": REPOS_PER_CANDIDATE},
     "why": "Public repositories (not forks, not archived, owned by a person, pushed in the last year, small "
            "enough to read) in the JD's main language with its named tools, then the language alone. An account "
            "found by more searches, or by a more specific one, is checked first; checking stops at %d verified "
            "or %d checked. Nothing but public repository data is read; no e-mail address is kept or shown." % (SHORTLIST, MAX_CANDIDATES)},
    {"name": "verification",
     "value": {"own_share": OWN_SHARE, "bulk_share": BULK_SHARE},
     "why": "Each repository is cloned and read by the interviews' evidence engine. The account's commits come "
            "from the GitHub API (by login, not by e-mail). A repository counts for the account when it wrote at "
            "least %d%% of the lines, no single commit of it brought %d%% or more, and no commit removed credit to "
            "another author (strong signs, as in the interviews' report). Text addressed to automated readers is "
            "shown as a note: on real repositories it is mostly instructions for AI coding tools. A requirement "
            "is shown when the same detectors as in the interviews find it there, with file and line."
            % (OWN_SHARE * 100, BULK_SHARE * 100)},
    {"name": "own_code_and_credit",
     "value": {"credit_line": CREDIT_LINE.pattern, "not_own_code": NOT_OWN_CODE.pattern},
     "why": "From reading the evidence of the first two live runs by hand (doc/scout.md): every removed-credit "
            "finding that dropped an account was a rewritten README or the account's own licence, so only a credit "
            "line that loses someone else's name counts; and links into vendored code, lock files and tool settings "
            "showed nothing about the account, so they are left out, and a requirement only they showed is not "
            "counted as shown."},
    {"name": "vague_jd_advice",
     "value": {"trait_to_code": [line.split(":")[0] for _, line in TRAIT_TO_CODE]},
     "why": "A refused JD gets a draft of requirements code can show, each from something the ad says: its "
            "concrete requirements, the tools it names elsewhere, and traits with a near neighbour in code "
            "(only documentation and testing, whose links were right when read by hand). A missing language is "
            "asked for, never guessed. The draft is never searched with by itself: the ad is changed by a person "
            "and checked again."},
    {"name": "interview_plan",
     "value": {"licence_wording": LICENCE_WORDING.pattern},
     "why": "A verified account gets the questions the interviews' planner would ask, made from the same "
            "repositories at the same commits, before anyone contacts the person. Credit is read as above, so a "
            "rewritten README is not asked about as removed credit, and a licence holder from vendored code or "
            "from the licence's own wording is not asked about. E-mail addresses, commit trailers and git author "
            "names are taken out of every text; only links to public code and commits are kept."},
]
