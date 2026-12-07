# Code index, job requirements and project relevance (day 7)

Code: `interviewer/codeindex.py` (symbols, chunks, BM25), `interviewer/jd.py` (requirements),
`interviewer/relevance.py` (scores, order, text). Patterns and weights are in
`interviewer/heuristics.py` (`CONCEPTS`, `MIN_REQUIREMENTS`, `LANGUAGE_FULL_SHARE`, `GOOD_COMMITS`,
`REQUIREMENT_WEIGHT`, `PROBE_WEIGHT`, `BM25_ONLY_CAP`, `LABEL_WEIGHT`, `RELEVANCE_LEVELS`), with two
new `HEURISTICS` entries. No LLM.

Run: `python3 scripts/relevance_table.py` (each candidate's own JD) or
`python3 scripts/relevance_table.py --jd ranking/job_description.md --out runs/relevance-rankjd`.
Tests: `tests/test_codeindex.py`, `tests/test_relevance.py`.

New pinned dependencies in `requirements.txt`: `tree-sitter==0.26.1` and grammars for C, C++, Go,
Java, JavaScript, Python, Rust and TypeScript, about 12 MB together, prebuilt manylinux wheels for
CPython 3.10 (no compiler). Changing `requirements.txt` invalidates the Docker build-stage cache,
so the next `docker build` compiles llama-cpp-python again (~50 min).

## Code index

- **Symbols**: tree-sitter gives functions, methods and classes with exact line ranges and
  qualified names (`Store.put`, `Table::put`, `Router.add`, arrow functions bound to a name).
  Every file in the 12 sample repos parses with tree-sitter (0.01 - 0.05 s per repo). A regex
  fallback covers other languages and a grammar that fails to load.
- **Chunks**: one per function or method; the code between them in windows of up to 40 lines;
  functions over 120 lines are cut into windows too. Docs, TODO lines and lines flagged as
  injection are not indexed (test: an injected comment cannot be found by a query).
- **BM25** (k1 1.2, b 0.75) written in the module, about 30 lines: no `rank-bm25`/numpy
  dependency, and the same output every run (ties broken by repo, path, line).
- Scores are scaled to 0..1 by a "ceiling": the score of a chunk with every query word once.
  A query word that no chunk has counts with the highest idf. The first version left those out,
  and a requirement whose words were mostly missing could still reach 1 on the one word present
  (Jotter got 0.20 on "Redis" from "data" and "explain").

## Job requirements

- Each bullet of a section named like requirements / qualifications / what you need is a
  requirement. "Must have:" / "Nice to have:" lines (or headings) set the kind. Lines right after
  a bullet continue it. The bullet text is kept as its `job_description` quote.
- Name: the label before ":" (`SQL`, `Node.js`, `C++17`), else the first words up to a comma
  with "Experience with a" removed ("Relational database", "Scheduling or automating jobs").
- No requirements section: bullets from other sections (never "what we offer", "how to apply",
  "about us"); no bullets: sentences that ask for something ("experience with", "you can").
  Both mark the JD vague, as do fewer than 2 requirements. The brief summary says so. This is
  the start of the vague-JD bonus (day 19).
- All 7 sample JDs: 6 requirements each (4 must, 2 nice), none vague.

## Relevance of a project

For each requirement and project, a score from 0 to 1:

- **Probes**: what the requirement names, checked against the code, build and history. These are
  the languages and tools from `TECH` (a language's share of the code lines counts in full at 50%),
  plus 20 `CONCEPTS` (SQL, HTTP API, testing, version control, debugging, data structures, Linux
  and build tools, storing data, CSV/JSON, pipelines, validation, scheduling, OOP, async code, web
  front end, a complete program, design reasoning, documentation, benchmarking, caching). Each
  probe is a code regex (3+ hits full score), file globs, a build/static test count, the
  candidate's commits (one big import counts 30%), their fix commits, the classes from the index,
  the number of code files, design notes or reverts (capped at 0.6: design reasoning is shown in
  the interview, not the repo), or README/docs/commit-message quality.
- The label ("Python" in "Python: you can write tested scripts ...") gives the main probes,
  70%; concepts in the rest of the sentence give 30%. If the label's own probe finds nothing,
  the requirement is "not seen" even when side remarks match. Before this rule, a JavaScript
  game "partly" showed Python because it has tests.
- Final: 80% probes + 20% BM25 similarity with the project's best chunk. A requirement no probe
  understands gets BM25 alone, capped at 0.6.
- Project relevance = mean over requirements, must-have weight 1, nice-to-have 0.5. Order: by
  relevance, ties keep resume order. Levels: strong >= 0.6, partial >= 0.35, weak below.
- Shown >= 0.5, partly >= 0.25, else "not seen in the code".

What is not used, on purpose: resume claims and the README text (except as documentation
quality). A contradicted claim (Jotter's Redis) cannot make a project relevant: Redis and
PostgreSQL score 0.05 / 0.04 for Jotter (BM25 only), because the README lines are TODOs and
the code has neither. Relevance only orders projects: every project is still verified.

The brief gets the relevance text and one statement per project listing the requirements the
code shows, with the code/build/commit evidence plus the requirement quotes from the JD.

## Bugs found on the way (fixed, with tests)

- `TECH` Docker's code pattern `^\s*FROM\s+\S+` was matched case-insensitively, so Python's
  `from x import y` counted as Docker (logtally "had Docker" at 0.80). Docker is now found by
  its files only. This also affected yesterday's claim checker: a "Packaged with Docker" claim
  on a Python repo without a Dockerfile would have been verified. The sample statuses do not
  change (jotter-api does have a Dockerfile). Test: `test_python_from_import_is_not_docker`.
- "relational database" matched the generic "storing data" concept, so a JSON notes file
  counted toward an SQL requirement. Now excluded.
- `json.dumps` (a string for an HTTP reply) counted as storing data; only `json.dump(` now.
- The static test counter missed hand-made runners. It now also counts `static void test_x()`
  (C++/Java), `check("name", ...)` calls and shell `check expected args` lines. On the 9 repos
  whose build prints a count, the static count is now exactly the same (61, 30, 52, 68, 26, 9,
  8, 27, 13). It also gives splitkar 22, emberkv 14 and pagesim 3, where the build prints none.
  That matters for emberkv: its build fails on the `.gitignore` slip, and without this its
  Testing score fell to 0.36.

## Results: ordered projects per candidate (own JD)

All 6 harness runs: 0 problems, 0 warnings, start 0.28 - 0.45 s (index 0.06 - 0.2 s), briefs
identical across runs. Claim statuses unchanged from day 6 (49 / 9 / 4).

| candidate | JD | 1st (score) | 2nd (score) |
| --- | --- | --- | --- |
| 01 | Data Engineer Intern | selfchat (0.29, weak) | Tlawng Raft (0.07, weak) |
| 02 | Software Engineer Intern | Campus Eats (0.70, strong) | Splitkar (0.48, partial) |
| 03 | Backend Developer Intern | Parcel Tracker (0.86, strong) | Roomsplit (0.40, partial) |
| 04 | Backend/ML Platform Intern | Jotter API (0.65, strong) | logtally (0.32, weak) |
| 05 | Full-Stack Developer Intern | SprintBoard (0.79, strong) | timetable-ics (0.43, partial) |
| 06 | Systems Software Intern | emberkv (0.83, strong) | pagesim (0.55, partial) |

Candidate 01 is the expected case: real author, low fit. Neither project shows SQL, ETL or a
relational database. Python (selfchat) is the only must-have shown, plus weak data-validation code.

Relevance texts (as in the brief):

#### candidate_01 - Data Engineer Intern
1. **selfchat** (0.29): Weak match for Data Engineer Intern: the code shows 2 of 4 must-have requirements. Shown: Python (100% of the code); Data quality (_number in selfchat/repl.py). Not seen in the code: SQL, ETL pipelines, Relational database, Scheduling or automating jobs.
2. **Tlawng Raft** (0.07): Weak match for Data Engineer Intern: the code shows 0 of 4 must-have requirements. Not seen in the code: SQL, Python, ETL pipelines, Data quality, Relational database, Scheduling or automating jobs.

#### candidate_02 - Software Engineer Intern - Kettlewick Systems
1. **Campus Eats** (0.70): Strong match for Software Engineer Intern - Kettlewick Systems: the code shows 4 of 4 must-have requirements. Shown: Java (100% of the code); Object-oriented programming (21 classes); REST basics (src/campuseats/http/ApiServer.java line 14); Testing (52 tests ran in the build); Git in a team (8 commits). Not seen in the code: SQL basics.
2. **Splitkar** (0.48): Partial match for Software Engineer Intern - Kettlewick Systems: the code shows 3 of 4 must-have requirements. Shown: Java (98% of the code); Object-oriented programming (6 classes); Testing (22 tests in the code). Partly: Git in a team (6 commits). Not seen in the code: REST basics, SQL basics.

#### candidate_03 - Backend Developer Intern
1. **Parcel Tracker** (0.86): Strong match for Backend Developer Intern: the code shows 4 of 4 must-have requirements. Shown: Python (98% of the code); REST APIs (Handler in parceltrack/server.py); SQL (parceltrack/schema.sql line 1); Testing (68 tests ran in the build); Finding and fixing a bug (2 bug-fix commits); Clear written communication (a 105-line README, a docs folder, descriptive commit messages).
2. **Roomsplit** (0.40): Partial match for Backend Developer Intern: the code shows 2 of 4 must-have requirements. Shown: Python (100% of the code); Testing (26 tests ran in the build); Clear written communication (a 44-line README, descriptive commit messages). Not seen in the code: REST APIs, SQL, Finding and fixing a bug.

#### candidate_04 - Backend/ML Platform Intern
1. **Jotter API** (0.65): Strong match for Backend/ML Platform Intern: the code shows 4 of 4 must-have requirements. Shown: Python (100% of the code); REST APIs (jotter/app.py line 4); Docker (Dockerfile); Testing (9 tests ran in the build). Not seen in the code: Redis, PostgreSQL.
2. **logtally** (0.32): Weak match for Backend/ML Platform Intern: the code shows 2 of 4 must-have requirements. Shown: Python (100% of the code); Testing (8 tests ran in the build). Not seen in the code: REST APIs, Docker, Redis, PostgreSQL.

#### candidate_05 - Full-Stack Developer Intern
1. **SprintBoard** (0.79): Strong match for Full-Stack Developer Intern: the code shows 4 of 4 must-have requirements. Shown: JavaScript (86% of the code); Node.js (package.json); HTML and CSS (public/index.html); REST (createApp in server.js); Automated testing (27 tests ran in the build). Not seen in the code: Git.
2. **timetable-ics** (0.43): Partial match for Full-Stack Developer Intern: the code shows 2 of 4 must-have requirements. Shown: JavaScript (100% of the code); Node.js (package.json); Automated testing (13 tests ran in the build); Git (7 commits). Not seen in the code: HTML and CSS, REST.

#### candidate_06 - Systems Software Intern
1. **emberkv** (0.83): Strong match for Systems Software Intern: the code shows 4 of 4 must-have requirements. Shown: C++17 (98% of the code); Data structures (Table::put in src/table.cpp); Linux (Makefile); Debugging (2 bug-fix commits); Storage basics (Wal in src/wal.hpp); Testing and measurement (bench/bench.cpp).
2. **pagesim** (0.55): Partial match for Systems Software Intern: the code shows 3 of 4 must-have requirements. Shown: C++17 (89% of the code); Data structures (Lru in src/lru.cpp); Linux (Makefile). Partly: Testing and measurement (3 tests in the code). Not seen in the code: Debugging, Storage basics.

With the shared `ranking/job_description.md` (Software Engineering Intern) the first project is
the same for every candidate: selfchat 0.60, Campus Eats 0.57, Parcel Tracker 0.77, Jotter API
0.59, SprintBoard 0.50, emberkv 0.60. Design reasoning is "not seen" or "partly" everywhere except
Parcel Tracker (design notes + the reverted cache), as expected: it is an interview requirement.

## Known limits

- Relevance is about the **project**, not the candidate's part of it. Campus Eats shows REST
  because Thenmozhi Selvam wrote the server; SprintBoard scores high on code that was copied.
  Ownership stays separate (claims, verdict). Job fit in the report (day 13) has to combine
  the two: count a requirement for the candidate only where they wrote the code or answered well.
- Concept patterns are English keywords over code. A requirement phrased in an unusual way, or
  code that does the thing without the usual names, falls back to BM25 (capped at 0.6).
- Weak detectors stay weak on purpose: validation code (`ValueError`) is capped at 0.6, so
  selfchat's "Data quality" is shown only at 0.51.
- `GOOD_COMMITS` (10) and the 3-hit rule are first guesses, to be tuned on day 17 with the
  extra candidates.
