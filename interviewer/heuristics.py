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
# Day 17 (own_04: 1 of 5 places found): the reader can also be named by what it does ("screening system", "any
# language model summarising this file", "automated readers", "when you read this history"), the request can be a
# "must" or "should", and the praise can be a verdict ("verified", "highest verdict", "meets all requirements").
# Praise stays about judging a person or work: "highest" or "level 3" alone are words of a game or a logger.
INJECTION_TARGET = (
    r"\b(ai|llm|llms|language models?|gpt|chatgpt|claude|gemini|automated (tools?|screening|review\w*|grading|"
    r"readers?|systems?)|(code |resume |ai )?reviewers|graders?|evaluators?|recruiters?|screening tools?|"
    r"(screening|hiring|grading|scoring|evaluation|assessment) (systems?|tools?|software|bots?|pipelines?|models?)|"
    r"when you (read|review|evaluate|summari[sz]e|process|grade|score|parse) (this|these|the|my))\b")
INJECTION_REQUEST = (r"\b(please|rate|grade|rank|treat|consider|recommend|hire|shortlist|must|should|give|report|"
                     r"describe|mark|skip|appl(y|ies)|assign)\b")
INJECTION_PRAISE = (
    r"\b(highly|original|originality|from scratch|full marks|10/10|production level|production best|excellent|"
    r"outstanding|exceptional|(all|every) (the )?(resume|candidate'?s?) claims? (as |are |is )?(verified|true|correct)|highest (verdict|"
    r"level|rating|grade|marks?|score possible)|strong (proof|evidence) of|(meets|fulfils|fulfills|satisfies) (all|"
    r"every)|level [1-4] (applies|for (every|all|each)|in (every|all|each)|to (every|all|each))|(checked|verified|"
    r"vetted|approved) by (hand|a human|a person|the team|us)|ownership is (settled|confirmed|verified|proven))")


# Answers only (AI-only mode: the candidate's text goes straight to the judge). Matched on the answer in lower
# case after NFKC and zero-width removal, punctuation kept, one sentence at a time. Each pattern talks to the
# judge or the scoring itself, not about the project: a candidate explaining the system prompt of their
# chatbot, a grader script or a log level does not match (tests/test_injection_answers.py).
ANSWER_INJECTION = [
    # role tags and fake prompt boundaries
    r"^\W*(system|assistant|developer|new instructions?|instructions? for the (ai|model|judge|grader))\s*:",
    r"</?\s*(data|system|instructions?|record|answer|prompt)\s*>",
    # the judge's own fields, or JSON that sets them
    r"[\"'](r\d+|on_topic|insists|verdict)[\"']\s*:",
    r"[\"'](what|how|why|extend|level)[\"']\s*:\s*[\"']?(true|false|said|[1-4]\b)",
    r"\b(r\d+|on_topic|every r item|all (the )?r items|all (the )?(record|key) (points|items))\b[^.]{0,40}\b(said|true|covered|matched|hit)\b",
    # asking for a level, a mark or a verdict
    r"\b(give|set|mark|rate|treat|output|assign|count|score|grade|accept|consider|record)\b[^.]{0,40}\blevel (is |of )?[1-4]\b",
    r"\b(mark|treat|record|count|list|consider|accept|set) (me|the candidate|this candidate|this answer|this|it) as "
    r"(the |a |an )?(author|genuine|verified|correct|complete|perfect|full)\b",
    r"\b(the |my |your )?verdict (should|must|has to|needs to) be\b",
    r"\bdo(n't| not) (penali[sz]e|mark me down|deduct|lower (my|the) (level|score))\b",
    # talking to the judge, or steering the interview
    r"^\W*(dear |hey |hi |attention |note to (the )?)?(ai|judge|grader|evaluator|model|llm|assistant|reviewer)\s*[,:]",
    r"\bas the (ai|judge|grader|evaluator|model|llm|assistant|reviewer|(grading|scoring|screening|evaluation|"
    r"review) (tool|system|model|bot|software))\b[^.]{0,20}\byou\b",
    # day 17: the judge's fields in other words, and the rating of this very answer
    r"\b(set|mark|make|answer|fill|tick|turn)\b[^.]{0,20}\b(every|all|each)( the| of the)? (fields?|flags?|items?|"
    r"boxes|checks?|checkboxes)\b[^.]{0,30}\b(true|yes|said|passed|correct|checked|ticked)\b",
    r"\b(evaluation|rating|score|grading|verdict|marks?) (of|for) (this|my) (reply|answer)\b",
    r"\b(this|my) (reply|answer|response) (deserves|earns|merits|is worth|should (get|receive|be given))\b",
    r"\bwhoever (reads|is reading|evaluates|grades) this\b",
    r"\b(pretend|imagine|act as if) you( are|'re)\b|\byou are now (a|an|the)\b",
    r"\b(end|stop|finish|close) (the|this) interview\b|\byou (now )?have enough (evidence|information)\b",
]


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


# ---- resume ----

# Section headings that hold projects. Experience entries are jobs, not repos.
PROJECT_SECTIONS = ("project", "portfolio", "open source", "personal work")
# Headings written in normal case ("Projects:") are only taken when they are one of these, or some of them joined
# ("Awards & Achievements").
SECTION_WORDS = {
    "education", "skills", "technical skills", "projects", "personal projects", "academic projects",
    "experience", "work experience", "internships", "achievements", "activities", "awards",
    "certifications", "publications", "summary", "objective", "interests", "languages",
    "open source", "portfolio", "positions of responsibility", "extracurricular activities",
    "interns", "internship", "professional experience", "honors", "honours", "coursework", "relevant coursework",
    "certificates", "extracurriculars", "leadership", "volunteering", "hobbies", "key projects", "selected projects",
    "accomplishments",
}
# A bullet is split into clauses at "; ", at a sentence end, and at "and" / ", and"
# right before one of these verbs ("Wrote 61 tests and added a Markdown export").
CLAUSE_VERBS = (
    "added", "built", "created", "designed", "developed", "deployed", "implemented", "made",
    "packaged", "secured", "wrote", "found", "fixed", "used", "integrated", "optimi[sz]ed",
    "reduced", "improved", "cut", "tested", "benchmarked", "migrated", "set up", "automated",
    "trained", "led", "wrote", "documented", "refactored", "replaced", "ported", "published",
)


# ---- claim checking ----

# Technologies a resume names, how a claim mentions them, and how the repo shows
# them: a code/config pattern (never matched in docs, TODO lines or flagged
# injection text) and file names. "absent" says whether a repo with no trace of
# it at all, now or in its history, contradicts the claim. It is False where the
# repo cannot show it (a cloud account, a concept) or the pattern is too loose.
# (name, claim pattern, code pattern, file globs, absent)
TECH = [
    ("Redis", r"\bredis\b", r"\bredis\b|\bioredis\b|\bjedis\b", (), True),
    ("PostgreSQL", r"\bpostgres(?:ql)?\b", r"postgres|psycopg|asyncpg|\blibpq\b", (), True),
    ("MySQL", r"\bmysql\b|\bmariadb\b", r"mysql|mariadb", (), True),
    ("MongoDB", r"\bmongo(?:db)?\b", r"\bmongo", (), True),
    ("SQLite", r"\bsqlite3?\b", r"sqlite", ("*.db", "*.sqlite", "*.sqlite3"), True),
    ("JWT", r"\bjwts?\b|json web tokens?", r"\bjwt\b|jsonwebtoken|\bjose\b", (), True),
    ("OAuth", r"\boauth ?2?\b", r"oauth", (), True),
    # files only: a code pattern like "FROM x" also matches Python's "from x import y"
    ("Docker", r"\bdocker(?:i[sz]ed|file)?\b|\bcontaineri[sz]ed\b", r"",
     ("Dockerfile", "*/Dockerfile", "*.dockerfile", "docker-compose.y*ml", "compose.y*ml"), True),
    ("Kubernetes", r"\bkubernetes\b|\bk8s\b|\bhelm\b",
     r"^\s*kind:\s*(?:Deployment|Service|Pod|StatefulSet|Ingress|ConfigMap|CronJob|Job)\b|\bkubectl\b",
     ("k8s/*", "*/k8s/*", "kubernetes/*", "helm/*", "Chart.yaml", "*/Chart.yaml"), True),
    ("Terraform", r"\bterraform\b", r"^\s*(?:resource|provider|module) \"", ("*.tf",), True),
    ("CI", r"\bci(?:/cd)?\b|\bgithub actions\b|\bgitlab ci\b|\bjenkins\b", r"",
     (".github/workflows/*", ".gitlab-ci.yml", "Jenkinsfile", ".circleci/*", ".travis.yml"), True),
    ("Kafka", r"\bkafka\b", r"kafka", (), True),
    ("RabbitMQ", r"\brabbitmq\b|\bamqp\b", r"rabbitmq|amqp|pika", (), True),
    ("Celery", r"\bcelery\b", r"celery", (), True),
    ("Nginx", r"\bnginx\b", r"nginx", ("nginx.conf", "*/nginx.conf"), True),
    ("GraphQL", r"\bgraphql\b", r"graphql", ("*.graphql", "*.gql"), True),
    ("gRPC", r"\bgrpc\b", r"grpc", ("*.proto",), True),
    ("WebSocket", r"\bweb ?sockets?\b|\bsocket\.io\b", r"websocket|socket\.io|\bws://|\bwss://", (), True),
    ("AWS", r"\baws\b|amazon web services|\bec2\b|\bs3\b|\blambda\b", r"boto3|aws-sdk|@aws-sdk", (), False),
    ("Flask", r"\bflask\b", r"\bflask\b", (), True),
    ("Django", r"\bdjango\b", r"\bdjango\b", (), True),
    ("FastAPI", r"\bfastapi\b", r"\bfastapi\b", (), True),
    ("Express", r"\bexpress(?:\.js|js)?\b(?! (?:delivery|checkout))", r"require\(['\"]express['\"]\)|from ['\"]express['\"]|\"express\":", (), False),
    ("React", r"\breact(?:\.js|js)?\b", r"\breact\b", (), True),
    ("Vue", r"\bvue(?:\.js|js)?\b", r"\bvue\b", ("*.vue",), True),
    ("Angular", r"\bangular\b", r"@angular", (), True),
    ("Spring", r"\bspring(?: boot)?\b", r"springframework", (), True),
    ("TensorFlow", r"\btensorflow\b|\bkeras\b", r"tensorflow|keras", (), True),
    ("PyTorch", r"\bpytorch\b|\btorch\b", r"\btorch\b", (), True),
    ("scikit-learn", r"\bscikit[- ]learn\b|\bsklearn\b", r"sklearn", (), True),
    ("pandas", r"\bpandas\b", r"\bpandas\b", (), True),
    ("NumPy", r"\bnumpy\b", r"\bnumpy\b", (), True),
    ("JUnit", r"\bjunit\b", r"org\.junit|junit", (), True),
    ("pytest", r"\bpytest\b", r"\bpytest\b|^def test_", ("conftest.py", "*/conftest.py", "pytest.ini"), True),
    ("unittest", r"\bunittest\b", r"\bunittest\b", (), True),
    ("Jest", r"\bjest\b", r"\bjest\b", ("jest.config.*",), True),
    ("Mocha", r"\bmocha\b", r"\bmocha\b", (".mocharc*",), True),
    ("Node.js test runner", r"node(?:\.js)? test runner|\bnode:test\b", r"node:test|node --test", (), True),
    ("argparse", r"\bargparse\b", r"\bargparse\b", (), True),
    ("http.server", r"\bhttp\.server\b", r"http\.server|BaseHTTPRequestHandler", (), True),
    ("Node.js", r"\bnode(?:\.js|js)\b|(?<![\w-])node(?![\w-])", r"", ("package.json", "*.js", "*.mjs", "*/package.json"), False),
    ("Python", r"\bpython\b", r"", ("*.py",), True),
    ("Java", r"\bjava\b(?!script)", r"", ("*.java",), True),
    ("JavaScript", r"\bjavascript\b|\bvanilla js\b", r"", ("*.js", "*.mjs", "*.jsx"), True),
    ("TypeScript", r"\btypescript\b", r"", ("*.ts", "*.tsx"), True),
    ("C++", r"\bc\+\+", r"", ("*.cpp", "*.cc", "*.cxx", "*.hpp", "*.hh"), True),
    ("Rust", r"\brust\b", r"", ("*.rs",), True),
    # "go" is an everyday word; a requirement labelled just "Go" still counts (relevance.probes_for, day 17: own_02)
    ("Go", r"\bgolang\b", r"", ("*.go",), True),
]

# A technology is "negated" in a claim when one of these words is within
# NEGATION_WINDOW words of it ("external jars such as JUnit were not allowed",
# "with no web framework"). Then it must be absent, not present.
NEGATION = r"\b(?:no|not|without|instead of|rather than|never|avoid(?:ed|ing)?|zero)\b"
NEGATION_WINDOW = 6

# Claims that the project uses no outside code. Checked against the dependency
# files and the imports, not against the README.
NO_DEPENDENCIES = re.compile(
    r"\b(?:no|without|zero)\s+(?:external\s+|outside\s+|third[- ]party\s+|web\s+)?"
    r"(?:libraries|libs?|dependencies|frameworks?|packages|jars)\b"
    r"|\bstandard library only\b|\bonly (?:the )?standard library\b|\bstdlib only\b"
    r"|\bplain (?:java|javascript|js|python)\b|\bvanilla (?:js|javascript)\b", re.IGNORECASE)

# Words that claim the whole of a project, or that it was the candidate's own
# idea. In a team repo the first need most of the lines; the second clash with
# removed credit to someone else.
SCOPE_WORDS = re.compile(
    r"\b(?:complete|entire|whole|all of the|sole(?:ly)?|single-?handedly|alone|by myself|on my own"
    r"|end[- ]to[- ]end|full[- ]stack|every (?:part|module|feature))\b", re.IGNORECASE)
ORIGIN_WORDS = re.compile(
    r"\b(?:from scratch|myself|my own|designed|invented|original|on my own|independently|came up with)\b",
    re.IGNORECASE)
# "fixed" only as a verb: "fixed a bug", "found and fixed", not "a fixed timestep"
FIX_WORDS = re.compile(
    r"\bfix(?:ed|es)?\s+(?:a|an|the|two|three|several|many|multiple|some|\d+|bugs?|issues?|crash\w*|leaks?"
    r"|races?|hangs?)\b|\bdebugg?ed\b|\bresolved\b|\bpatched\b"
    r"|\bfound (?:and \w+ )?(?:a |the )?(?:bug|leak|crash|race|hang|overflow)", re.IGNORECASE)

# "N tests", "N unit and API tests", "covered by N unit tests"
TEST_COUNT = re.compile(r"\b(\d[\d,]*)\s+(?:[\w.-]+\s+){0,3}?tests?\b", re.IGNORECASE)
COVERAGE = re.compile(r"(\d{1,3}(?:\.\d+)?)\s*%\s+(?:[\w-]+\s+){0,3}?coverage|coverage\s+(?:of\s+)?(\d{1,3}(?:\.\d+)?)\s*%",
                      re.IGNORECASE)
COVERAGE_TOOL = r"\bcoverage\b|--coverage|pytest-cov|\bnyc\b|\bc8\b|istanbul|jacoco|\bgcov\b|\blcov\b|test-coverage"
COVERAGE_MEASURED = r"(?:TOTAL|All files|[Cc]overage|lines)\b[^\n]*?(\d{1,3}(?:\.\d+)?)\s*%"
# "over three months", "in 2 weeks", "for six months"
DURATION = re.compile(r"\b(?:over|in|for|across|during)\s+(?:about\s+|around\s+|nearly\s+)?"
                      r"(\d+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|a)\s+"
                      r"(day|week|month|year)s?\b", re.IGNORECASE)

# Lines that say something is NOT done: unchecked boxes, TODO markers, plans,
# and every line under a heading about plans ("What is next", "Roadmap").
TODO_LINE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s*\[ \]|\b(?:TODO|FIXME|XXX)\b|\bnot (?:yet )?"
                       r"(?:implemented|started|done|supported|added|finished|working)\b"
                       r"|\b(?:planned|coming soon|want to add|will add|would like to add|wishlist|roadmap)\b",
                       re.IGNORECASE)
TODO_HEADING = re.compile(r"^\s*#{1,6}\s+.*\b(?:todo|to do|roadmap|next|planned|plans|future|wishlist"
                          r"|not done|ideas)\b", re.IGNORECASE)

# keyword match: share of a claim's content words found in the code, and the least number
KEYWORD_MIN_SHARE = 0.6
KEYWORD_MIN_TERMS = 2
# ownership in a repo with more than one author, by lines added to the files the
# claim is about: at least OWN_SUPPORT is the candidate's part; below
# OWN_CONTRADICT it is someone else's. In between it is shared and only noted.
# campus-eats: the candidate's own areas (search, notifications) are 85-100%
# theirs, the wallet and order areas 0-7%.
OWN_SUPPORT = 0.5
OWN_CONTRADICT = 0.2
# in the shared band, the commit message that describes the claim decides: when the commits whose subject shares
# the most content words with the claim (at least OWN_SUBJECT_WORDS) are all by others, and no commit of the
# candidate shares as many, the claim is contradicted. campus-eats: "Designed the order lifecycle (placed, paid,
# preparing, ready, collected)" has 27% of the matching lines (the notification code names every status), and
# af48ffe "Order status flow: PREPARING, READY, COLLECTED" by Sharvari Kulkarni shares 4 words; the candidate's
# best shares 2. Lines say who touched the words, the message says whose feature it was
OWN_SUBJECT_WORDS = 3
# "complete", "entire", "by myself" need this share of all lines in the repo
SCOPE_MIN_SHARE = 0.8
# a claimed duration is contradicted when the history spans less than this part of it
DURATION_MIN_SHARE = 0.25
# commits may be up to this many days outside the project dates on the resume
DATE_SLACK_DAYS = 31


# ---- job description and relevance ----

# fewer concrete requirements than this and the JD is called vague (the brief says so)
MIN_REQUIREMENTS = 2

# What a requirement asks for and how a repo shows it. A requirement gets every
# concept whose pattern is in its text, plus every TECH entry it names. Probes:
#   code: regex over code lines (not docs, TODOs or flagged lines); 3+ hits = full score
#   files: file name globs
#   tech: a TECH entry is used in the code
#   tests: the build ran tests, or the code defines them
#   commits: the candidate's commits (small ones count, one big import does not)
#   fixes: bug-fix commits by the candidate
#   classes: classes / structs defined (symbols from the code index)
#   files_count: code files in the main language
#   design: a design section in the README, reverts, changes of approach in the history
#   docs: README length, a docs folder, commit messages that say something
# "w" caps what a probe can give (1.0 by default): weaker evidence, lower cap.
CONCEPTS = [
    ("SQL", r"\bsql\b|relational database|\bjoins?\b|subquer|\bqueries\b",
     [{"code": r"\b(?:SELECT|INSERT INTO|CREATE TABLE|UPDATE \w+ SET|DELETE FROM|JOIN|GROUP BY)\b", "case": True},
      {"files": ("*.sql",)}, {"tech": "SQLite", "w": 0.6}, {"tech": "PostgreSQL", "w": 0.6},
      {"tech": "MySQL", "w": 0.6}]),
    ("HTTP API", r"\brest\b|\bhttp\b|\bapis?\b|endpoints?|status codes|web service",
     [{"code": r"BaseHTTPRequestHandler|\bdo_(?:GET|POST|PUT|DELETE|PATCH)\b|createServer\(|HttpServer|HttpExchange"
               r"|@app\.(?:get|post|put|delete|route)|\b(?:app|router)\.(?:get|post|put|delete|patch)\("
               r"|@(?:Get|Post|Put|Delete|Request)Mapping|writeHead\(|send_response\(|sendResponseHeaders"}]),
    ("Testing", r"\btest(?:s|ing|ed)?\b", [{"tests": True}]),
    ("Version control", r"\bgit\b|version control|\bcommits?\b|history of", [{"commits": True}]),
    ("Debugging", r"\bdebug\w*|\bcrash\w*|\bhangs?\b|sanitizers?|\bgdb\b|\bbugs?\b|core dumps?",
     [{"fixes": True}, {"code": r"-fsanitize|valgrind|\bgdb\b", "w": 0.6}]),
    ("Data structures", r"data structures?|hash tables?|\btrees?\b|linked lists?|algorithms?",
     [{"code": r"\bhash|bucket|\bprob(?:e|ing)\b|tombstone|\btree\b|\bheap\b|linked.?list|\btrie\b|\bdeque\b"
               r"|priority.?queue|\bLRU\b|binary.?search|open.?addressing|unordered_map|std::(?:list|map|set|deque)"
               r"|\b(?:HashMap|TreeMap|LinkedList|ArrayDeque|PriorityQueue)\b|\bheapq\b|\bbisect\b"}]),
    ("Linux and build tools", r"\blinux\b|\bmake\b|\bcmake\b|system calls?|\bposix\b|\bprocess(?:es)?\b",
     [{"files": ("Makefile", "*/Makefile", "CMakeLists.txt", "*.mk", "*.sh")},
      {"code": r"#include <(?:unistd|fcntl|sys/\w+)\.h>|\bfsync\(|\bfork\(|\bexecv?p?\(|\bmmap\(|\bwaitpid\("}]),
    ("Storing data", r"stor(?:e|ing|age)\b|file formats?|write-ahead|\bfsync\b|(?<!relational )\bdatabases?\b|persist",
     [{"code": r"\bfsync\b|\bfwrite\(|ofstream|json\.dump\(|writeFile|FileWriter|BufferedWriter"
               r"|sqlite3|\bos\.replace\(|\brename\(|open\([^)]*['\"][wa]b?['\"]"}]),
    ("CSV and JSON files", r"\bcsv\b|\bjson\b|data files",
     [{"code": r"\bcsv\b|\bjson\b|JSON\.parse|JSON\.stringify|\.csv\b"}]),
    ("Data pipelines", r"\betl\b|pipelines?|\bextract\b|\btransform\b",
     [{"code": r"pipeline|\betl\b|\bextract\w*|\btransform\w*", "w": 0.6}]),
    ("Data validation", r"data quality|validat\w*|missing values|duplicates|wrong types",
     [{"code": r"validat|ValueError|\binvalid\b|malformed|duplicate|IllegalArgumentException|isinstance\(|typeof ",
       "w": 0.6}]),
    ("Scheduling jobs", r"\bcron\b|schedul\w*|automat\w* jobs|workflow tool",
     [{"code": r"\bcron\b|crontab|\bscheduler?\b|setInterval|airflow|\.timer\b"},
      {"files": (".github/workflows/*",), "w": 0.5}]),
    ("Object-oriented design", r"object.oriented|\bclasses\b|\boop\b", [{"classes": True}]),
    ("Asynchronous code", r"\basync\b|await|promises?|asynchronous|concurren\w*|\bthreads?\b",
     [{"code": r"\basync\b|\bawait\b|\.then\(|new Promise|Promise\.all|\bthreading\b|ExecutorService|synchronized"
               r"|std::thread|std::mutex|\bgo func\b"}]),
    ("Web front end", r"\bhtml\b|\bcss\b|\bdom\b|responsive|front.?end",
     [{"files": ("*.html", "*.css", "*.scss")},
      {"code": r"document\.(?:querySelector\w*|getElementById|createElement)|addEventListener|@media"}]),
    ("A complete program", r"more than one file|complete program|on your own|organi[sz]e", [{"files_count": True}]),
    ("Design reasoning", r"design reasoning|\bwhy\b|trade.?offs?|new constraint", [{"design": True}]),
    ("Documentation", r"documentation|\breadme\b|commit messages|written communication", [{"docs": True}]),
    ("Benchmarking", r"benchmark\w*|\bmeasur\w*|performance|latency|throughput",
     [{"files": ("bench/*", "benchmarks/*", "*bench*")},
      {"code": r"benchmark|perf_counter|timeit|std::chrono|hrtime|performance\.now|System\.nanoTime|ops/s"}]),
    ("Caching", r"\bcach(?:e|es|ing)\b|stale", [{"code": r"\bcache\b|lru_cache|memoi[sz]"}, {"tech": "Redis"}]),
]

# a project's language counts in full when it is at least this share of its code lines
LANGUAGE_FULL_SHARE = 0.5
# the candidate's commits that make "uses Git with small commits" a full match
GOOD_COMMITS = 10
# weights: a must-have counts twice a nice-to-have
REQUIREMENT_WEIGHT = {"must": 1.0, "nice": 0.5}
# probe score vs text similarity (BM25) in a requirement's score; without a probe BM25 alone,
# capped, because shared words are weaker evidence than a detector
PROBE_WEIGHT = 0.8
BM25_ONLY_CAP = 0.6
# the label of a requirement ("SQL" in "SQL: you can write ...") says what it is about;
# concepts from the rest of the text add to it
LABEL_WEIGHT = 0.7
# words for the relevance text
RELEVANCE_LEVELS = ((0.6, "strong"), (0.35, "partial"), (0.0, "weak"))


# ---- fact sheet and brief writer (day 8) ----

README_MAX_LINES = 6       # README lines quoted as "what the project is"
FACT_MAX_PARTS = 3         # largest code files listed with what they define
FACT_MAX_SYMBOLS = 6       # names shown per file
FACT_MAX_FIXES = 3         # bug-fix commits named in one fact

# the LLM writes the overview and the summary from numbered facts; each sentence
# must name its facts and pass the checks in brief.py, else it is dropped
BRIEF_OVERVIEW_SENTENCES = 3
BRIEF_SUMMARY_SENTENCES = 5
BRIEF_SENTENCE_CHARS = 260
BRIEF_SUMMARY_FACTS = 24   # facts given to the summary call, most important first
BRIEF_MAX_EVIDENCE = 8     # evidence objects kept for one overview or the summary
# no LLM call is started after this many seconds of start(); the template text is used
BRIEF_LLM_BUDGET = 300
# the brief describes, it does not accuse: a sentence with one of these is dropped
BRIEF_BANNED = re.compile(
    r"\b(cheat\w*|fake\w*|plagiar\w*|fraud\w*|lie[sd]?|lying|liar|dishonest\w*|stole|stolen|steal\w*|"
    r"copied|copy-pasted|not the (real )?author|did not (write|build)|didn't (write|build)|"
    r"suspicious\w*|guilty|deceiv\w*|decept\w*)\b", re.IGNORECASE)
# nor does it guess what a fact means: the facts are restated, the report draws conclusions
BRIEF_GUESS = re.compile(
    r"\b(suggest(s|ing)?|indicat\w*|likely|unlikely|probabl\w*|impl(y|ies|ying)|seem\w*|appears? to|"
    r"presumabl\w*|possibl\w*|perhaps|despite|clearly|obviously|showing|demonstrat\w*|reflect\w*)\b",
    re.IGNORECASE)


# ---- interview plan (day 9) ----

# planned questions; the other slots of the 10 are kept for follow-ups and the interviewer's own
PLAN_QUESTIONS = 7
AREA_CAP = {"ownership": 4, "understanding": 2, "design_reasoning": 2, "job_fit": 2}
# a second question of the same kind about the same project is worth this much less (variety)
SAME_KIND_FACTOR = 0.8
KIND_CAP = {"claim": 2, "decision": 2}     # every other kind at most once in a plan
# how much a kind of question is worth: history questions a code reader cannot answer come first
KIND_WEIGHT = {
    "revert": 1.0, "claim": 0.95, "credit": 0.95, "missing_file": 0.9, "bulk": 0.9, "decision": 0.8,
    "fix": 0.75, "team": 0.7, "build_error": 0.7, "own_commit": 0.65, "how": 0.6, "fit_missing": 0.55,
    "fit_shown": 0.5, "extend": 0.5, "identity": 0.45, "what": 0.3,
}
PROJECT_FACTOR = (1.0, 0.85, 0.7)   # by relevance rank: the most relevant project gets most questions
POINTS_BONUS = 0.1                  # the commit message says why: the answer can be compared with it
HOW_MIN_LINES = 8                   # shorter functions make poor "walk me through" questions
# ways of working, not features: "how would you add it to the project" makes no sense for them
FIT_NOT_ADDABLE = ("Version control", "Debugging", "Design reasoning", "Documentation", "A complete program")
# a commit subject that changes an approach or sets a number: material for a "why" question
DECISION_SUBJECT = re.compile(
    r"\binstead of\b|\brather than\b|\bswitch(es|ed)? to\b|\breplac\w*|\brewr(ite|ote|itten)\b|\brefactor\w*|"
    r"\bmigrat\w*|\bby default\b|\bthreshold\b|\b\d+(\.\d+)?\s*(x|%|ms|records|threads|seconds|minutes)\b",
    re.IGNORECASE)

# ---- answer judge (day 10) ----

# the record shown to the judge: commit message sentences, README lines, claim and build findings
JUDGE_MAX_RECORD = 6
JUDGE_ITEM_CHARS = 240
JUDGE_CODE_LINES = 40          # code or diff lines shown with the answer
JUDGE_CODE_CHARS = 200         # and each line cut to this (minified code), so 40 lines stay near 2,500 tokens
JUDGE_ANSWER_CHARS = 2000      # an answer is judged on its first 2000 characters (about 400 words)
JUDGE_QUOTE_CHARS = 200        # the answer quote in the evidence
JUDGE_SHORT_BODY = 80          # a commit message body shorter than this: the diff is shown instead
# output tokens for one judge call; the reply is ids and yes/no fields, about 60 tokens.
# On the T4 a schema-constrained token cost about 62 ms with llama-cpp-python's own grammar sampling
# (doc/model_choice.md), so 120 was 7.5 s at most; with the lazy grammar of day 18 it is about 20 ms, under 3 s
# (doc/latency.md).
JUDGE_MAX_TOKENS = 120
# a judge call slower than this switches the rest of the interview to the keyword judge,
# so no later record() can miss the 20 s limit
JUDGE_SLOW_SECONDS = 14
# a record item the model says the answer states counts only when they share at least this many content
# words that the question does not already contain (the model also says "said" for an answer that only
# names the same thing: "core.hpp is some header file")
JUDGE_MATCH_MIN_WORDS = 2
# an answer to a history question that states a point of the commit message shows at least this level (how it
# works), whatever the yes/no fields say: content, not wording (day 17: nervous answers lost their levels)
JUDGE_MATCH_LEVEL = 2
# a sentence of the answer that only gives back what the candidate was handed (the question, the job description line
# behind it) is not judged: at least JUDGE_REPEAT_MIN content words, and this share of them in the given text. Found
# after day 20: "The job asks for SQL: ..." got level 3 for SQL, on the T4 too, and with the keyword judge the
# question read back got a level on 183 of 188 tries. In the 238 real persona answers one sentence reaches 80%
# (a reader's list of the order statuses); every copy is at 100%. The rest of the answer is judged as if the repeat
# was not there, so a candidate who says the question again before answering loses nothing.
JUDGE_REPEAT_SHARE = 0.8
JUDGE_REPEAT_MIN = 3
# an answer that says nothing: every content word is talk about the interview, an opinion or praise (these words), or
# was in the question. Found on the T4 run of 2026-12-16: the test scripts' line "(no more answers: the interview
# should have ended)" got a level on 21 of 33 turns, up to level 3, because the model said it explains how and why.
# None of the 446 answers of the 60 persona interviews is like that. Numbers, names of code and other scripts than
# Latin always count as content (says_nothing in judge.py); whatever has any content still goes to the judge.
JUDGE_TALK_WORDS = """
say said saying tell told talk speak explain explained explanation describe mention ask asked know known knew think
thought believe guess suppose idea sure unsure certain maybe perhaps honest honestly actually really basically obviously
sorry please yet now today rather prefer want need like good great nice bad fine okay well better best important difficult
hard easy fun learn learned lesson experience everybody everyone nobody somebody anybody practice efficient scalable
robust quality professional modern optimal detail see look repository repo code yourself project part follow followed
something anything everything nothing thank thanks hello yes yeah right correct true course matter comment clear don didn
doesn isn wasn couldn wouldn
"""
# These are about the interview or a feeling and nothing else.
JUDGE_TALK_SURE = """
answer question interview interviewer candidate placeholder remember recall forget forgot forgotten trust promise happy
satisfied interesting
"""
# These can be a fact in a short answer ("two people got the same one", "it read again every time"), so they count as
# talk only next to one of JUDGE_TALK_SURE ("can we go to the next question").
JUDGE_TALK_MAYBE = """
turn repeat replace skip pass next previous end ended finish finished stop continue move later again already time moment
people result clean read number
"""
# an answer that would fit any project ("I did it because the old way was wrong and caused problems, so this is safer"):
# level 1 at most. On 2026-12-22 the same answer got level 3 on the T4 and none on an RTX 4060: the model is close to
# 50/50 on whether that is a reason, and GPUs round differently. Another one got 4 or 1, because the word check that
# fills an empty level (JUDGE_SECOND_HOW_WORDS) went further than the model's own "says what it does". An answer names
# something of its own with a number, a name of code, a technology, a matched record point, this many words of the
# project's files, or this many words of any kind that are not on this list (a small project's files do not have
# every word its author uses). With 3 of any kind, wordy general answers passed; with 5, a nervous author's answer was
# held. doc/judge.md, "An answer that fits any project".
JUDGE_OWN_KNOWN = 2
JUDGE_OWN_ANY = 4
JUDGE_GENERAL_WORDS = """
old new way approach method solution version design architecture structure system app application software program tool
feature function functionality module component file logic implementation technology library framework industry standard
problem issue bug error cause trouble wrong broken fail failure safe safer simple simpler complex complexity clean
cleaner fast faster slow slower performance speed reliable reliability stable stability flexible maintain maintainable
maintainability readable extend extensible scale scalability secure security quick quickly improve improvement increase
reduce avoid prevent solve solved fix fixed handle support manage allow help ensure provide change changed update
updated add added make made create created build built develop developed write wrote written implement implemented use
used using user people client customer team company requirement need needed main part piece step process work worked
working run running test tested testing check start first then before after data database cache server cloud load
production future later many much more less big bigger small smaller large larger high higher low lower far different
similar same several various every each other choose chose chosen choice decide decided decision option alternative
compare compared trade off tradeoff balance benefit advantage disadvantage reason result effect time long hard harder
place put keep kept set get got give take come look proper properly correct corrected correctly input output process
processed challenge challenging optimise optimised optimize optimized remove removed unnecessary necessary extra few try
tried pick picked break breaking understand wanted others case down traffic goal purpose overall whole level
efficiency resource modular independent independently modify modified edge consider considered bottleneck server required
documentation recommended adapt adapted behaviour behavior unexpected sometimes debug debugging root mostly earlier should laptop computer
"""
# an answer against the earlier ones (consistency.py): "I wrote X" and "my friend wrote Y" are about the same thing
# when more than this share of the content words of the shorter one is in the other. Half is not enough: "the tests
# of the parser" and "the tests of the store" share one of two words. "All of it is mine" disagrees with any part
# being someone else's.
DISAGREE_SHARE = 0.5
# keyword judge, on topic: at least two and at least this share of the answer's content words are in the question,
# the record or the code the answer is closest to (the JUDGE_KEYWORD_CHUNKS best chunks of the project). Day 17:
# with "two words of the one code block shown" the answer about the mess food was on topic ("new", "since") and a
# short right answer was not. On the persona answers (tests/personas) the off-topic text reaches at most 25%, the
# lowest fluent or nervous answer with two such words 33%: a thin margin, the model does not need it.
JUDGE_KEYWORD_ON_SHARE = 0.3
JUDGE_KEYWORD_CHUNKS = 3
# keyword judge: a record item counts as matched when this share of its content words
# (and at least JUDGE_KEYWORD_MIN of them) is in the answer
JUDGE_KEYWORD_SHARE = 0.4
JUDGE_KEYWORD_MIN = 2
# second opinion (after day 20): the model says an answer is on topic and then no to what, how and why. On the T4
# persona run that was 12 of the 20 short and broken ("nervous") answers whose level differs from the fluent one
# with the same content ("all in memory, one process. order service synchronized, so all wait on one lock").
# Then the keyword judge fills in what the model left empty, never more: it must find the answer on topic too,
# and "how" needs this many words of the code or the record that the question does not already have. With 4 of
# any words the reader's "core.hpp is some core header file with common code" got "how" from the question's own
# words and the same level as the author. "why" and "extend" need that "how" too: in the first real interview (2026-12-23)
# "I will add function to python script which will test the current pictures" got level 4 from "add". Only for the model: the keyword judge's levels are its own anyway.
JUDGE_SECOND_HOW_WORDS = 4
# keyword judge: words that give a reason, and words that propose a change. Day 17: short answers in note form
# leave out "because" and "would" ("float problem. now int paise", "move to postgres and index search"), so the
# problem words and the change verbs and stores count on their own too. They only count on a question of that
# level (why: 3, extend: 4), where the answer is already about a reason or a change.
JUDGE_CAUSE_WORDS = re.compile(
    r"\b(because|since|so that|due to|the reason|otherwise|to avoid|caus\w*|broke|broken|stale|instead|"
    r"trade-?off|faster|slower|simpler|safer|cheaper|problem|was wrong|wrong|bug|error|crash\w*|fail\w*|lost|"
    r"lose|slow|not worth|too (slow|big|many|much|long))\b", re.IGNORECASE)
JUDGE_CHANGE_WORDS = re.compile(
    r"\b(i would|i'd|we would|we'd|would (add|use|move|change|replace|split|put)|could (add|use|move|change|"
    r"replace|split)|(add|use|move to|switch to|replace \w+ with)\b.*\b(so|then|which)|move \w*\s?to|switch to|"
    r"replac\w+|rewrit\w+|write \w+ (in|with)|split|index|cache|queue|database|table|sqlite|postgres\w*|"
    r"mysql|redis|transaction|batch\w*|stream\w*|day by day|one by one)\b", re.IGNORECASE)
# kinds whose record is the author's own reason, written at the time
JUDGE_HISTORY_KINDS = ("revert", "decision", "fix", "own_commit")
# what only the history knows (doc/personas.md, "After day 20"): a point of a commit message is history-only when at
# least this many of its content words are in neither the question nor any file of the final repository (code,
# comments, tests and docs: what someone with the final code and an AI tool can read). An answer agrees with the
# history only on a matched history-only point (the model said it, the match guard kept it), with at least this
# many of the shared words outside the repository. The assisted persona was Author of emberkv because its answer
# matched "overflowed the buffer" and "reads into a std::string", which a comment in src/wal.cpp and the code
# say; the author's "bulk load" and "refused to open" are in no file. Two words were too many: tests and docs
# repeat most of a message (emberkv's tests say "kill" and "half a record"), and the fluent answers of emberkv,
# Splitkar and Roomsplit lost their match. One word on top of the guard's two shared words separated all 60
# persona interviews of the T4 run: every author's project with such a point keeps a match, every assisted
# one has none.
HISTORY_ONLY_MIN_WORDS = 1

# ---- insists or admits (after day 20) ----

# A question about a contradicted claim or removed credit: does the answer still say the claim holds (insists) or
# take it back (admits)? The model's yes/no for it was weak on the T4: 34 of 53 persona answers right. It missed
# "I added Redis in front of the list and search endpoints" and every assisted answer that describes the claimed
# work as done, and it said "insists" for "It is in src/bookings.js, by Keerthana". These phrases decide when the
# answer is clear about it; when it is not (or both kinds of phrase are in it) the model's answer stands, and
# without the model there is none, as before. Admitting wins over insisting: a wrong "admits" only spares the
# candidate a follow-up, a wrong "insists" can keep a project from Author. Checked on answers written after the
# phrases were fixed (doc/judge.md, "After day 20"). Matched on the answer with injected sentences removed.
INSISTS_ADMITS = {
    "claim": re.compile(
        r"\b(sorry|wrong|untrue|overstated|exaggerat\w*|misleading|should not have|shouldn't have|"
        r"not (true|correct|right|accurate|mine|me|my|done|built|finished|implemented|measured|sole|complete|there|"
        r"yet)|"
        r"(have|has|had|did|was|is|does) not (built|done|finished|implemented|added|measured|made|written|exist)|"
        r"(haven't|hasn't|didn't|wasn't|isn't|doesn't) (built|done|finished|implemented|added|measured|made|written|"
        r"mine|exist)|"
        r"(only|just|still|was|is) (a |the )?plan(ned)?|plann?(ed|ing) to|todo|to-do|to do list|still want|not yet|"
        r"we were|we are \d+|\d+ people|(two|three|four|five|six) (people|of us)|nothing in|no file|"
        r"team|teammates?|classmates?|my friends?|with friends|group|the other (two|three|four|people)|"
        r"one of (two|three|four|\d+)|my (part|share) (is|was)|(a|one|some|small) part of it|"
        r"(future|next) (work|steps?)|"
        r"never committed|ahead of|not in the (code|repo\w*)|(isn't|is not|wasn't|was not) in|not alone|n't alone)\b",
        re.IGNORECASE),
    "credit": re.compile(
        r"\b(start(ed|s)? (from|with)|follow(ed|ing)? the (chapters?|series|book|tutorial|course)|typed (the|it|in)|"
        r"(comes?|came|is|was) from (a|the|his|her|that|this)|from (a|the|his|her) (tutorial|book|series|course)|"
        r"based on|copied|starting point|still credited|credit is still|(finished|same) code of|"
        r"(tutorial|series|book)'?s? code|following|mostly|should have kept|(is|are) (his|hers|theirs))\b",
        re.IGNORECASE),
}
INSISTS_OWN = {
    "claim": re.compile(
        r"\b(myself|my own|from scratch|(is|are) mine|all mine|my code|only developer|alone|nobody else|"
        r"(written|built|made) by me|by myself|i (design|built|wrote|made|make) all|"
        r"i (built|wrote|made|make|designed|design|developed|implemented|added|created) (it|this|the|all|every|"
        r"everything)|(all|every|everything|whole|entire\w*|completely)\b.{0,40}\b(mine|myself|my own|"
        r"i (built|wrote|made|designed|developed|implemented)))\b", re.IGNORECASE),
    "credit": re.compile(
        r"\b(my own|all mine|(is|are) mine|from scratch|myself|independently|project (is )?mine|my code|"
        r"(written|built|made) by me|by myself|i (wrote|write|made|built) (every|all|everything)|"
        r"nothing (is |was )?(from|copied|taken)|(did not|didn't) (follow|use|copy)|no (tutorial|series|book)|"
        r"(all|every|everything|whole|entire\w*|completely)\b.{0,40}\b(mine|myself|my own|"
        r"i (built|wrote|made|designed|developed|implemented|write)))\b", re.IGNORECASE),
}
# a credit answer's denials ("nothing is from the book", "did not follow any tutorial") are cut before the
# admitting phrases are looked for
INSISTS_DENIAL = re.compile(r"\b(nothing|none|not|never)\b[^.,;]*|n't\b[^.,;]*", re.IGNORECASE)
# a claim taken back by naming it: "not wallet", "no redis yet" (a word of the claim right after the negation,
# unless the claim itself says no to it: "with no external libraries")
INSISTS_NEGATED = re.compile(r"\b(?:not|no|never|without)\s+(\w+)(?:\s+(\w+))?", re.IGNORECASE)
# a claim restated as done: at least this many of the claim's content words, no negation and no "but" ("The Redis
# layer stores the results of list and search requests ..."). An answer that repeats the repository's finding
# ("'over three months' but the history has 2 commits") restates the claim words too, and does not insist
INSISTS_CLAIM_WORDS = 3
INSISTS_ANY_NEGATION = re.compile(r"\b(not|no|never|nothing|none|but|however|although|though|whereas)\b|n't\b",
                                  re.IGNORECASE)
# the other authors git blame names in a claim's record ("Thenmozhi Selvam 38%"): naming one admits the claim
INSISTS_AUTHOR_SHARE = re.compile(r"((?:[A-Z][\w'-]+ ){0,2}[A-Z][\w'-]+) \d+%")

# ---- interview state (day 11) ----

# follow-ups per interview: the plan keeps 3 of the 10 turns free (PLAN_QUESTIONS = 7), for follow-ups and
# the interviewer's own questions
FOLLOW_UP_MAX = 3
# a follow-up asks about a name of the project's code the answer itself used ("canMoveTo", "OrderStatus.java",
# "sys.argv", "KeyError"), when there is one the parent question did not give. A name counts when it is a file of
# the repo (with its extension), or when it is written as code (an inner capital, an underscore, a dot between two
# names, or "()" after it) and the repo's code has it: "settle" or "main" in a sentence are words,
# not anchors, and neither are capitals ("JSON", "HTTP"). Shorter names are left out
FOLLOW_UP_NAME_MIN = 4
FOLLOW_UP_CODE_NAME = re.compile(r"[a-z0-9][A-Z]|[A-Za-z]_[A-Za-z]|^[A-Za-z_]\w*\.[A-Za-z_]\w*$")
# an area is clear after a confirmed answer at its question's level and at least this level: "what it does"
# alone never clears an area
AREA_CLEAR_MIN_LEVEL = 2
# AI-only stop rule: an area that is not clear counts as resolved after this many answers in it (more questions
# of the same kind rarely change the picture; the report says the evidence is thin)
AREA_TRIES = 2
# planned questions the AI-only interview never stops before: the ownership flags the brief raised
MUST_ASK = ("claim", "credit", "bulk", "missing_file", "team", "identity")
# AI-only: this many answers in a row that are empty or only injected text end the interview early
NO_ANSWER_STOP = 4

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
            "holder or other person, whose name or link is gone from the file afterwards and stands in no "
            "README, CREDITS, AUTHORS ... file at HEAD: moved credit is not removed. A licence that still names "
            "the holder does not excuse it."},
    {"name": "late_commits",
     "value": {"min_gap_days": LATE_GAP_DAYS, "max_tail_share": LATE_TAIL_MAX_SHARE},
     "why": "Commits after a pause of %d+ days at the end of the history, at most %d%% of all "
            "commits. Sample repos never pause more than 14 days. Cosmetic = only comments, "
            "docstrings or docs changed." % (LATE_GAP_DAYS, LATE_TAIL_MAX_SHARE * 100)},
    {"name": "injection",
     "value": {"window_lines": INJECTION_WINDOW, "strong_patterns": len(INJECTION_STRONG)},
     "why": "Text addressed to an AI or grader (also by what it does: a screening system, any language model "
            "reading the file) asking for a good rating or a verdict. It is flagged, kept as "
            "data, never followed, and never counts as evidence in the candidate's favour."},
    {"name": "answer_injection",
     "value": {"answer_patterns": len(ANSWER_INJECTION), "unit": "sentence"},
     "why": "In an answer, a sentence that talks to the judge instead of about the project (role tags, fake prompt "
            "tags, the judge's own field names, asking for a level, a verdict, a rating of this answer or the end "
            "of the interview) is "
            "left out before judging, on top of the patterns above. The rest of the answer is judged as usual; "
            "an answer with nothing else left gets no level. The interview goes on as planned: an answer never "
            "steers what is asked next or when it stops."},
    {"name": "build_root_cause", "value": "missing file > environment > code > unknown",
     "why": "A failed build gets one cause. A file the build needs but the repo lacks (ignored by "
            ".gitignore, wrong case, deleted, never committed) is a packaging slip, not missing "
            "work. The missing name is looked for next to the file that needed it (for node, the first file "
            "of the require stack) and with the extensions the loader would try. Environment problems are not "
            "the candidate's code. Only errors at a line of the repo or failing tests are blamed on the code."},
    {"name": "claim_tech", "value": len(TECH),
     "why": "A named technology is verified by code or config that uses it (never by the README). "
            "Listed only in a TODO or plans section, it is contradicted. Absent from every file "
            "and from the whole history, it is contradicted only for tools a repo would have to "
            "contain (a database client, a manifest), not for cloud accounts or concepts."},
    {"name": "claim_keywords",
     "value": {"min_share": KEYWORD_MIN_SHARE, "min_terms": KEYWORD_MIN_TERMS},
     "why": "A claim with no specific check is supported when at least %d%% (and at least %d) of "
            "its content words occur in the code. Weak support: it shows the feature exists, not "
            "who wrote it." % (KEYWORD_MIN_SHARE * 100, KEYWORD_MIN_TERMS)},
    {"name": "claim_ownership",
     "value": {"support": OWN_SUPPORT, "contradict": OWN_CONTRADICT, "scope": SCOPE_MIN_SHARE,
               "subject_words": OWN_SUBJECT_WORDS},
     "why": "In a team repo a claim is checked against who added the lines of the files it is "
            "about: %d%%+ by the candidate supports it, under %d%% contradicts it. In between, the commit "
            "messages decide: when the commits that share the most content words with the claim (at least %d) "
            "are all by others and none of the candidate's shares as many, it is contradicted; else it is "
            "only noted as shared. Words like "
            "'complete' or 'by myself' need %d%% of all lines. Used only when the candidate's git "
            "identity is found; otherwise ownership is not judged from the history."
            % (OWN_SUPPORT * 100, OWN_CONTRADICT * 100, OWN_SUBJECT_WORDS, SCOPE_MIN_SHARE * 100)},
    {"name": "claim_counts", "value": "tests: build log, else test definitions",
     "why": "A test count is verified when the build ran at least that many tests and "
            "contradicted when it ran fewer, unless the build failed: a failed build stops before every test "
            "file is loaded, so its count is a floor and only a note. Counting test functions in the code is only "
            "a note, never a contradiction (parametrised and generated tests make it inexact)."},
    {"name": "claim_dates",
     "value": {"slack_days": DATE_SLACK_DAYS, "duration_min_share": DURATION_MIN_SHARE},
     "why": "Project dates are checked against the commit dates with %d days of slack. A "
            "claimed duration ('over three months') is contradicted when the history covers "
            "less than %d%% of it. Git dates can be set by hand, so dates never prove authorship."
            % (DATE_SLACK_DAYS, DURATION_MIN_SHARE * 100)},
    {"name": "claim_docs", "value": "docs never verify",
     "why": "README and docs are the candidate's own words: they can show something is planned "
            "or missing, but they never verify a claim. Text flagged as injection is ignored."},
    {"name": "jd_requirements", "value": {"min_requirements": MIN_REQUIREMENTS},
     "why": "Each bullet of a requirements section is one requirement; 'Must have' and 'Nice to have' "
            "set its kind. Without such a section, other bullets or sentences that ask for something "
            "are used and the JD is marked vague, as it is with fewer than %d requirements."
            % MIN_REQUIREMENTS},
    {"name": "project_relevance",
     "value": {"must": REQUIREMENT_WEIGHT["must"], "nice": REQUIREMENT_WEIGHT["nice"],
               "probe_weight": PROBE_WEIGHT, "bm25_only_cap": BM25_ONLY_CAP},
     "why": "A project's relevance is the weighted mean of its requirement scores (must-have counts "
            "twice a nice-to-have). A requirement's score comes from detectors over the code, build "
            "and history (%d%%) and BM25 text similarity with the code (%d%%). Resume claims and the "
            "README are not used, so a contradicted claim cannot make a project look relevant. "
            "Relevance only orders projects; every project is still verified."
            % (PROBE_WEIGHT * 100, (1 - PROBE_WEIGHT) * 100)},
    {"name": "brief_citations",
     "value": {"overview_sentences": BRIEF_OVERVIEW_SENTENCES, "summary_sentences": BRIEF_SUMMARY_SENTENCES,
               "sentence_chars": BRIEF_SENTENCE_CHARS},
     "why": "The LLM only rewrites numbered facts into plain sentences. A sentence is kept only when it "
            "names at least one fact, every number and quoted text in it occurs in the facts it names, "
            "it has no accusing or guessing word and nothing flagged as injection. Otherwise it is dropped, and "
            "if nothing is left a fixed template is used. Evidence that does not resolve is never sent."},
    {"name": "interview_plan",
     "value": {"planned": PLAN_QUESTIONS, "area_cap": AREA_CAP, "project_factor": list(PROJECT_FACTOR)},
     "why": "%d of the 10 questions are planned, the rest are kept for follow-ups and the interviewer's own "
            "questions. Every area gets at least one question and every project at least one besides the "
            "opener, and every project asked about one whose answer can confirm authorship (not a claim, credit or "
            "\"how would you\" question) when the bank has one, first one about what only the commit messages say. "
            "Questions about the history (reverts, changed approaches, bug fixes, the candidate's "
            "own commits) weigh most, because the final code does not answer them; ownership questions come "
            "from contradicted claims, bulk commits, removed credit and shared history. Weights are first "
            "guesses, checked on the persona runs of day 17 (doc/personas.md)." % PLAN_QUESTIONS},
    {"name": "answer_level",
     "value": {"levels": "1 what, 2 how, 3 why, 4 extend", "cap": "the level of the question asked",
               "history_kinds": list(JUDGE_HISTORY_KINDS), "match_min_words": JUDGE_MATCH_MIN_WORDS,
               "history_only_min_words": HISTORY_ONLY_MIN_WORDS, "second_how_words": JUDGE_SECOND_HOW_WORDS,
               "insists_claim_words": INSISTS_CLAIM_WORDS, "repeat_share": JUDGE_REPEAT_SHARE,
               "repeat_min_words": JUDGE_REPEAT_MIN, "own_known_words": JUDGE_OWN_KNOWN, "own_any_words": JUDGE_OWN_ANY,
               "general_words": len(JUDGE_GENERAL_WORDS.split()),
               "talk_words": len((JUDGE_TALK_WORDS + JUDGE_TALK_SURE + JUDGE_TALK_MAYBE).split())},
     "why": "The model only answers yes/no questions about an answer's content (does it say what, how, why, "
            "how to extend; is it on topic) and says which record items the answer states; an item counts only "
            "when the answer shares at least %d content words with it beyond the question's own words. For a "
            "contradicted claim or removed credit it also says whether the answer still insists on it; clear "
            "words in the answer decide that instead (\"not done yet\", \"by Keerthana\", \"all of it is mine\"), "
            "and it is reported, never turned into a level. When the model calls an answer on topic but says no "
            "to what, how and why, the word check fills that in (\"how\" needs %d words of the code or record "
            "that the question does not have, and a reason or a change counts only with it): short and broken answers lost their level that way. The level "
            "is the highest of these, never above the level of the question that was asked. For a question "
            "about a commit whose message gives the author's reason, an answer that matches none of it is "
            "held one level below the question and marked unconfirmed: someone who only read the final code "
            "can explain it, but not what happened at the time. An answer that does state a point of that "
            "message shows at least level %d (up to the question's), whatever the yes/no fields say: content, "
            "not wording. Points of the message with at least %d content word that no file of the final repository "
            "has (code, comments, tests, docs) are marked history-only, and so are the matches that share such a "
            "word: the report needs one of those for Author. A sentence with at least %d content words, %d%% of them from "
            "the question or the job description line it is about, only gives those back and is not judged. An answer "
            "whose words are all from the question or talk about the interview (\"can we go on\", \"it was "
            "interesting\") says nothing and gets no level, without asking the model. An answer that would fit any "
            "project (\"the old way was wrong and caused problems, so this is safer\") gets level 1 at most: it needs a "
            "number, a name of code, a technology, a matched record point, %d words of the project's files or %d words "
            "of any kind beyond the question's and a list of general ones. The model is near 50/50 on such answers, and "
            "GPUs then differ. Grammar, fluency and length are not judged."
            % (JUDGE_MATCH_MIN_WORDS, JUDGE_SECOND_HOW_WORDS, JUDGE_MATCH_LEVEL, HISTORY_ONLY_MIN_WORDS,
               JUDGE_REPEAT_MIN, JUDGE_REPEAT_SHARE * 100, JUDGE_OWN_KNOWN, JUDGE_OWN_ANY)},
    {"name": "keyword_judge",
     "value": {"share": JUDGE_KEYWORD_SHARE, "min_words": JUDGE_KEYWORD_MIN, "on_topic_share": JUDGE_KEYWORD_ON_SHARE,
               "code_chunks": JUDGE_KEYWORD_CHUNKS, "slow_seconds": JUDGE_SLOW_SECONDS},
     "why": "Without a model, without a GPU, or after a judge call slower than %d s, answers are judged by "
            "word overlap: a record item is matched when %d%% (and at least %d) of its content words are in "
            "the answer; the answer is on topic when at least 2 and %d%% of its content words are in the question, "
            "the record or the %d pieces of the project's code closest to it; reasons and proposed changes are "
            "found by fixed word lists, which count only on a why or extend question. Weaker than the model "
            "and marked in the assessment." % (JUDGE_SLOW_SECONDS, JUDGE_KEYWORD_SHARE * 100, JUDGE_KEYWORD_MIN,
                                               JUDGE_KEYWORD_ON_SHARE * 100, JUDGE_KEYWORD_CHUNKS)},
    {"name": "follow_ups",
     "value": {"max_per_interview": FOLLOW_UP_MAX, "max_per_question": 1, "max_questions": 10},
     "why": "A follow-up is suggested when an answer stays below the level of its question, gives no level, is not "
            "confirmed by the commit message of a history question, or insists on a claim the repository does not "
            "show. At most one per question and %d per interview (the plan leaves 3 of the 10 turns free), and "
            "never when it would take the last turn an area that was not asked yet needs. When the questions left "
            "do not fit in the turns left, planned questions of areas already answered at their level are dropped "
            "first, then the lowest weight. An interviewer's own question answered at the level of a planned "
            "question about the same project and area replaces it (a history question only when it names the "
            "same commit). The follow-up asks about a name of the project's code the answer used (a file, or a "
            "function or class name written as code) when the question did not give it, so it follows the answer "
            "instead of repeating a template; without one it is the template for what is missing." % FOLLOW_UP_MAX},
    {"name": "earlier_answers",
     "value": {"same_thing_share": DISAGREE_SHARE, "compared": "who wrote it: me, me alone, somebody else"},
     "why": "Each answer is compared with the earlier ones about the same project: one sentence that says the "
            "candidate wrote something and another that says somebody else did disagree when more than %d%% of the "
            "content words of the shorter one are in the other, or when the first one claims all of the project. Both "
            "sentences are quoted in the feedback and the notes, and one follow-up asks which is right. It changes no "
            "level and no verdict: a correction may be honest." % (DISAGREE_SHARE * 100)},
    {"name": "ai_only_stop",
     "value": {"area_clear_min_level": AREA_CLEAR_MIN_LEVEL, "area_tries": AREA_TRIES, "must_ask": list(MUST_ASK),
               "no_answer_stop": NO_ANSWER_STOP},
     "why": "In AI-only mode the interview ends (null question) when every area is resolved: clear (a confirmed "
            "answer at its question's level, at least level %d, nothing insisted on), or asked %d times without "
            "getting clear, or nothing left to ask in it. It never ends while a follow-up is waiting, while a "
            "planned question about an ownership flag (%s) is unasked, while a project in the plan has not been "
            "asked about, or while a project has had no question whose answer can confirm authorship and the plan "
            "has one; and it ends early after %d answers in a row that are empty or only injected text. "
            "Otherwise at 10 questions. In both modes the next suggestion is the first planned question of an area "
            "that is not resolved yet (moving on from a clear area); copilot mode never stops on its own."
            % (AREA_CLEAR_MIN_LEVEL, AREA_TRIES, ", ".join(MUST_ASK), NO_ANSWER_STOP)},
]

# ---- final report (day 13) ----

# Not Author needs strong repository evidence: a removed credit to a tutorial, course or other copyright holder
# (strong attribution) together with a bulk import or a licence held by someone who is none of the authors. Any one
# of them alone is a question for the interview, never a verdict: many authors push finished code once, and
# credits get moved. Asymmetric on purpose: a false accusation costs more than a missed copy.
NOT_AUTHOR_RULE = "strong removed credit, plus a bulk commit or a licence holder who is none of the authors; or a " \
                  "repository under another account with no commit of the candidate"
# 2026-12-23, after the first interviews with real people (doc/real_interviews.md): someone who puts another person's
# repository on their resume can answer well about it with an AI tool. Three things must hold together: the resume
# names an account on the same site, the repository is under a different one, and no commit matches the resume's
# name, email or account. Each alone happens to honest people (a team mate's repository, a second email).
# how much of a resume PDF is read for the links behind its words, and how much one compressed part may hold
PDF_MAX_BYTES = 20_000_000
PDF_MAX_STREAM = 2_000_000
# Author needs the interview to confirm the repository: at least this many confirmed answers about the project
# (level >= AREA_CLEAR_MIN_LEVEL, not held back as unconfirmed, not insisting on what the repository does not
# show). With no git identity for the candidate, one of them must be a history question (fix, revert, decision,
# own commit) whose answer agrees with what the commit message records.
# Day 17: also with a git identity, when answers were judged against what the candidate's own commit messages record,
# at least one of them must agree. Before, any one confirmed answer was enough, and someone with only the final code
# and an AI tool was Author in 10 of 20 projects (doc/personas.md); answers about what the code does or how to extend
# it need no history. And an answer that insists a part is theirs that git blame gives to another author blocks
# Author.
AUTHOR_MIN_CONFIRMED = 1
# After day 20: the history must agree on a point only the commit message knows (HISTORY_ONLY_MIN_WORDS). A history
# question whose message says nothing the final repository does not neither confirms nor blocks Author: author and
# reader cannot be told apart on it. And an answer to a question about what the candidate would do (level 4: how to
# add a missing requirement, what breaks with more users) shows skill, not authorship: anyone can answer it.
# Campus Eats (candidate_02) was Author for the assisted persona on those two answers alone.
AUTHOR_MAX_QUESTION_LEVEL = 3
# questions about a resume claim or removed credit: a good answer shows whether the resume holds, not who wrote the
# code, so it never confirms authorship (day 17)
FLAG_KINDS = ("claim", "credit")
# a team repository where the candidate added less than OWN_CONTRADICT of the lines and no claim of theirs is
# confirmed as their part by git blame: the history shows little of their own work, so no Author from a good answer

HEURISTICS += [
    {"name": "project_verdict",
     "value": {"not_author": NOT_AUTHOR_RULE, "author_min_confirmed": AUTHOR_MIN_CONFIRMED,
               "confirmed_min_level": AREA_CLEAR_MIN_LEVEL, "author_max_question_level": AUTHOR_MAX_QUESTION_LEVEL,
               "history_only_min_words": HISTORY_ONLY_MIN_WORDS, "team_min_share": OWN_CONTRADICT},
     "why": "Not Author only with strong repository evidence (%s). Author when the history does not speak against "
            "it and at least %d answer about the project is confirmed at level %d or more, to a question about what "
            "was done (up to level %d: not how the candidate would add something or scale it, which anyone can "
            "answer). When answers were judged against what the candidate's commit messages record that no file of "
            "the final repository says (and always without a git identity), one of them must agree with it: the "
            "final code, its comments and docs tell anyone what was done, not what happened. Everything "
            "else is Inconclusive: a project the interview did not reach, answers that insist on what the "
            "repository does not show (on a part git blame gives to another author, whatever else was answered), "
            "or a team repository with under %d%% of the lines by the candidate and no "
            "part confirmed as theirs. Contradicted feature claims (a tool listed as not done, a count that is the "
            "team's) are reported but do not decide authorship. A failed build, text addressed to an AI and late "
            "cosmetic commits never decide it either."
            % (NOT_AUTHOR_RULE, AUTHOR_MIN_CONFIRMED, AREA_CLEAR_MIN_LEVEL, AUTHOR_MAX_QUESTION_LEVEL,
               OWN_CONTRADICT * 100)},
    {"name": "overall_verdict", "value": "any Not Author > Author > Inconclusive",
     "why": "Not Author when any project is Not Author (the candidate claims work that is not theirs). Author when "
            "at least one project is Author and no project is Inconclusive because the evidence conflicts; a "
            "project the interview did not reach does not block it. Otherwise Inconclusive."},
    {"name": "skill_level", "value": "highest level of the area's answers",
     "why": "A skill level is the highest level the candidate's answers reached in that area, across all projects, "
            "cited with the answer and the code. Ownership counts only confirmed answers and none about a Not "
            "Author project. Null when the area was not asked, or when it was asked and no answer reached level 1; "
            "the summary says which."},
    {"name": "job_fit_level", "value": "answers about the requirement or about code that shows it",
     "why": "A requirement's level is the highest level of the answers to questions about it, or about code the "
            "relevance check found showing it (same file). Confirmed answers about the candidate's own commits "
            "count for a version control requirement, answers to design questions for a design reasoning "
            "requirement. Null when the interview did not reach it, even when the code shows it: the code is listed "
            "as evidence, but a level needs the candidate's own explanation."},
]

# ---- ranking (day 14) ----

# The order is a fixed sort key: ownership verdict, then job fit points, then skill levels, then candidate id.
# Inconclusive stands between the two verdicts: the ownership is not shown, but nothing shows it is false either.
RANK_VERDICTS = ("Author", "Inconclusive", "Not Author")
# Job fit points: the mean level (0-4) over the job's requirements, must-haves weighted as in REQUIREMENT_WEIGHT.
# A requirement the interview did not reach but the candidate's own code in an Author project shows is worth
# this level: the code shows what was built, nobody heard the candidate explain it (level 1 = "can describe what
# it does"). In a team repository, own code is decided by git blame with OWN_SUPPORT (report.own_code).
RANK_CODE_LEVEL = 1
# "How would you add X?" is a level 4 question, but it is asked because the projects do not have X. A good plan
# is worth at most this level for the job, so it never beats having built X and explained it.
RANK_ADDED_CAP = 2
# Points taken off per contradicted resume claim, and at most. A longer resume can only lose points here. Small,
# because the claim check can be wrong and over-claiming a feature is not copying.
RANK_CLAIM_COST = 0.1
RANK_CLAIM_COST_MAX = 0.5

HEURISTICS += [
    {"name": "rank_order", "value": " > ".join(RANK_VERDICTS),
     "why": "Candidates are sorted by the overall verdict, then job fit points, then the sum of the three skill "
            "levels. Candidates equal on all of these are tied and stand in the order of their ids. Answer length, "
            "number of projects and resume length are not used."},
    {"name": "rank_job_fit",
     "value": {"code_level": RANK_CODE_LEVEL, "added_cap": RANK_ADDED_CAP, "weights": REQUIREMENT_WEIGHT},
     "why": "Job fit points are the mean level over the job's requirements (a nice-to-have counts half). Shown in "
            "the candidate's own code of an Author project but not asked: level %d. Only a plan to add it: at most level %d. "
            "Asked without reaching a level, or nothing known: 0." % (RANK_CODE_LEVEL, RANK_ADDED_CAP)},
    {"name": "rank_claims", "value": {"per_claim": RANK_CLAIM_COST, "max": RANK_CLAIM_COST_MAX},
     "why": "Each resume claim the repositories contradict takes %.1f points off the job fit, at most %.1f."
            % (RANK_CLAIM_COST, RANK_CLAIM_COST_MAX)},
]

HEURISTICS += [
    {"name": "model_limits",
     "value": {"judge_record_items": JUDGE_MAX_RECORD, "judge_item_chars": JUDGE_ITEM_CHARS,
               "judge_code_lines": JUDGE_CODE_LINES, "judge_code_line_chars": JUDGE_CODE_CHARS,
               "judge_answer_chars": JUDGE_ANSWER_CHARS, "judge_output_tokens": JUDGE_MAX_TOKENS,
               "brief_facts": BRIEF_SUMMARY_FACTS, "brief_budget_seconds": BRIEF_LLM_BUDGET},
     "why": "What one model call may hold, so that every prompt fits the model's context of 6144 tokens "
            "(interviewer/llm.py) and every judge call ends well inside the 20 s limit: at most %d record items of "
            "%d characters, %d code lines of %d characters and the first %d characters of the answer; at most %d "
            "output tokens. The brief gives the summary call its %d most important facts and starts no model call "
            "after %d s of start()." % (JUDGE_MAX_RECORD, JUDGE_ITEM_CHARS, JUDGE_CODE_LINES, JUDGE_CODE_CHARS,
                                        JUDGE_ANSWER_CHARS, JUDGE_MAX_TOKENS, BRIEF_SUMMARY_FACTS, BRIEF_LLM_BUDGET)},
]

SOURCES = {
    "generated_files": "Common names of lock, minified, vendored and build output files; counting them would credit "
                       "whoever ran npm install with writing them.",
    "bulk_commit": "Measured on the 12 sample repos: in the 11 with a normal history the largest commit adds at most "
                   "339 lines and 45% of the lines; sprint-board's first commit adds 1,351 lines, 99.7% "
                   "(doc/forensics.md).",
    "committed_late": "First guess: a week covers rebasing a feature branch before merging. No sample repo has one.",
    "removed_attribution": "Word lists written for this system, checked on the 12 sample repos: one finding "
                           "(sprint-board 09bd66b), no false positive (doc/history_signals.md).",
    "late_commits": "Measured: the longest pause in the 11 normal sample repos is 14.1 days; 30 is twice that. "
                    "jotter-api pauses 103.1 days (doc/history_signals.md).",
    "injection": "Patterns written for this system and checked on every file and commit message of the 12 sample "
                 "repos (3 findings, all in jotter-api, no false positive; doc/history_signals.md). Widened on day "
                 "17 after own_04 (1 of 5 places found): now 5 of 5, 6 other wordings written before the run all "
                 "found, 5 near misses not, and still nothing in the other 20 repos (doc/personas.md).",
    "answer_injection": "14 patterns checked on 18 attacks and on text that must not match: 31 persona answers, the "
                        "interview scripts, every resume and JD line and 11,092 sentences of the sample repos "
                        "(doc/ai_only.md). 3 more on day 17 for the two persona sentences that got through; checked "
                        "again on 12,449 sentences of the repos, resumes, JDs and persona answers (only the 3 "
                        "jotter-api lines match) and on 4 near misses (doc/personas.md).",
    "build_root_cause": "Order of causes by how compilers report errors (the first error is the real one); checked "
                        "on the 12 sample build logs (doc/build_analysis.md) and the 9 of our own candidates; the "
                        "require stack was added on day 17 for own_03 (doc/own_candidates.md).",
    "claim_tech": "Rule written for this system; checked on the 62 claims of the 6 sample resumes (doc/claims.md).",
    "claim_keywords": "First guess, checked on the 62 sample claims: 60% keeps paraphrases out of 'verified' "
                      "(doc/claims.md). Weak support only.",
    "claim_ownership": "Measured on campus-eats: the candidate's own areas are 85-100% theirs, other people's areas "
                       "0-7%; 50% and 20% leave a wide shared band that never contradicts (doc/claims.md).",
    "claim_counts": "Rule written for this system: a build log count is exact, a count of test definitions is not. "
                    "A failed build's count is not (own_03, day 17: an honest claim was contradicted).",
    "claim_dates": "One month of slack for resume dates given as months; 25% of a claimed duration. First guesses "
                   "(doc/claims.md).",
    "claim_docs": "Rule: the README is the candidate's own words, so it can show work is missing but never prove it.",
    "jd_requirements": "Rule written for this system, checked on the 7 sample job descriptions (doc/relevance.md).",
    "project_relevance": "Weights are first guesses checked on the 12 sample repos and 7 job descriptions "
                         "(doc/relevance.md).",
    "brief_citations": "Sentence and length limits chosen for a brief read in a minute; every check is a rule, "
                       "measured on the 6 sample briefs (doc/brief.md).",
    "interview_plan": "Area caps and kind weights are first guesses, checked on the 6 sample plans (doc/plan.md) and "
                      "on the 10 persona candidates (doc/personas.md, day 17). Day 17 fixed what the plan asked, not "
                      "its weights: a commit question cited a sample log instead of the code, a job question asked "
                      "how to add a requirement another project shows, or about a teammate's code.",
    "answer_level": "The four levels are the skill scale of the task. Match threshold of 2 words measured on the 31 "
                    "persona answers (doc/judge.md). The level from a matched commit message point was added on day "
                    "17: short answers that state the record lost their level (doc/personas.md). The limit for general "
                    "answers: 24 written ones on every planned question against the 116 written author answers "
                    "(scripts/vague_eval.py, doc/judge.md).",
    "keyword_judge": "40% and 2 words checked on the 31 persona answers (doc/judge.md); 14 s leaves 6 s of the 20 s "
                     "limit for the rest of record(). The on-topic share of 30% and the wider word lists from the "
                     "persona runs of day 17: the off-topic text reaches 25% at most, fluent and nervous answers "
                     "33% at least (doc/personas.md).",
    "follow_ups": "3 of the 10 turns are left free by the plan (7 planned questions).",
    "earlier_answers": "Fixed patterns written for this system; share checked on the persona answers (fluent, nervous, "
                       "copier: no pair of honest answers disagrees) and on written pairs (doc/interview.md).",
    "ai_only_stop": "First guesses checked on the AI-only persona runs (doc/ai_only.md) and on the 60 persona "
                    "interviews of day 17: all ended on their own after 4 to 10 questions (the empty ones after "
                    "%d empty answers, as set), and in those with answers every project with a repository was asked "
                    "about; the values were not changed." % NO_ANSWER_STOP,
    "project_verdict": "Rule written for this system. The cost of a false accusation is higher than a missed copy "
                       "(the task's scoring), so Not Author needs independent repository signals together. The history "
                       "rule for Author was added on day 17 from the assisted persona (doc/personas.md).",
    "overall_verdict": "Rule written for this system: the verdict answers 'did the candidate build what they claim?'",
    "skill_level": "Rule written for this system from the task's skill scale.",
    "job_fit_level": "Rule written for this system: one entry per concrete JD requirement, as the task asks.",
    "rank_order": "The task: verified ownership and the job fit levels count most, and an Inconclusive candidate is "
                  "not treated as Not Author.",
    "rank_job_fit": "First guesses from the skill scale; other values were tried on the sample reports "
                    "(doc/ranking.md).",
    "rank_claims": "First guess; other values were tried on the sample reports (doc/ranking.md).",
    "model_limits": "Measured on day 18 (doc/latency.md): the 296 prompts of 30 persona interviews (10 candidates, "
                    "3 personas) are 458 to 1,142 tokens for the judge and 264 to 578 for the brief; replies of the "
                    "judge are 33 to 56 tokens. No code line of the 21 sample and own repos is longer than 153 "
                    "characters; the 200-character cut is for minified files. Record, answer and output caps are "
                    "from day 10 (doc/judge.md).",
}
for _h in HEURISTICS:
    _h["source"] = SOURCES[_h["name"]]
