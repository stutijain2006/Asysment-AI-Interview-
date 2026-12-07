# Build analysis (day 5)

Code: `interviewer/build.py`, patterns in `interviewer/heuristics.py` (`BUILD_*`, `TEST_SUMMARY`),
git lookups added to `interviewer/gitrepo.py`. No LLM. Runs in `start()` for every entry of
`build_results`; the brief gets one statement per project with its evidence.

Run on all sample repos: `python3 scripts/forensics_dump.py` (now also writes `<repo>.build.json`).
Tests: `tests/test_build.py`.

## What it gives per repo

- status, exit codes, the failed stage (`build`, `run` or none)
- test counts from the build log and the run output: unittest (`Ran N tests` + `OK` / `FAILED`),
  node test / TAP (`# tests`, `# pass`, `# fail`), pytest, jest, and plain `N passed, M failed`
- for a failure, one cause with a **fault**: `packaging`, `environment`, `code` or `unknown`
- evidence in the harness format: the build log line, the code lines involved, the commits
- injection findings in the logs (a program can print a note to graders too)
- a warning when the test summary shows failures but the exit code is 0

## How the cause is found

The log is scanned for three groups of lines. The groups are tried in this order, and inside a
group the earliest line wins (compilers stop or cascade after the first real error):

1. **A file the build needs is missing**: gcc/clang includes, make "No rule to make target",
   Python `ModuleNotFoundError`, node "Cannot find module", javac "package does not exist",
   `FileNotFoundError` / ENOENT. Then the repo itself is asked why:
   - present under other letter case: `wrong_case` (works on macOS/Windows, not Linux), packaging
   - a `.gitignore` of the repo matches it: `ignored_file`, packaging. With the rule's line, the
     comment above it, the commit that added the rule and the first commit that used the file
   - deleted in a commit while code still uses it: `deleted_file`, packaging
   - a package listed in requirements / package.json / pom ...: `dependency_not_installed`,
     environment. Not listed anywhere: `undeclared_dependency`, packaging
   - a standard library module (also ones newer Pythons removed, like distutils): environment
   - never in the history but used by the code: `never_committed`, packaging
   - present at the expected place but not found: `found_elsewhere`, code (build setup)
2. **Environment**: command not found, no network, version mismatch, killed / out of memory,
   permission denied, disk full; also exit codes 124, 126, 127, 137 on their own.
3. **Code**: a compile error at a file and line of the repo, link errors, tracebacks, failing tests.

Nothing matched: `unknown`, citing the last line of the log. No guess is made.

Only the repo's own `.gitignore` files count. `.git/info/exclude` and the global excludes file
belong to whoever cloned the repo, so they are left out (`core.excludesFile` is set to the null
device for every git call, and a test checks `info/exclude`).

## Why "fault" and not a verdict

A packaging or environment failure says nothing about who wrote the code. The report rules
(day 13) must not lower ownership for those, only for `code`, and even then a broken build is
a question to ask, not proof. That is the candidate 06 fairness trap.

## Results on the 12 sample repos

| candidate | repo | build | run | tests (where) | cause |
| --- | --- | --- | --- | --- | --- |
| candidate_01 | selfchat | 0 | 0 | 61 (run) | - |
| candidate_01 | tlawng-raft | 0 | 0 | 30 (run) | - |
| candidate_02 | campus-eats | 0 | 0 | 52 (run) | - |
| candidate_02 | splitkar | 0 | 0 | none counted | - |
| candidate_03 | parcel-tracker | 0 | 0 | 68 (build) | - |
| candidate_03 | roomsplit | 0 | 0 | 26 (build) | - |
| candidate_04 | jotter-api | 0 | 0 | 9 (build) | - |
| candidate_04 | logtally | 0 | 0 | 8 (build) | - |
| candidate_05 | sprint-board | 0 | 0 | 27 (build) | - |
| candidate_05 | timetable-ics | 0 | 0 | 13 (build) | - |
| candidate_06 | emberkv | 2 | not run | - | ignored_file, packaging |
| candidate_06 | pagesim | 0 | 0 | none counted | - |

splitkar prints its own checks (`ok    equal split ...`, `all ledger checks ok`) with no total
line, and pagesim has no tests in the build. Neither is counted, on purpose: guessing a count
from free text would give the claim checker (day 6) a wrong number.

About 0.01 s per repo (0.03 s for emberkv, which needs the git lookups).

### Day 5 checkpoint: emberkv

> The build needs src/core.hpp, which is not in the repository because line 11 of .gitignore,
> 'core.\*' (under the comment '# core dumps'), also matches it. The rule was there before the
> file was first used in 2573a42 "refactor: Status instead of bool, shared things moved to
> core.hpp", so git skipped the file without a warning. 5 lines at HEAD use it. A packaging
> slip, not missing work.

Evidence: the build log line `src/table.cpp:5:10: fatal error: core.hpp: No such file or directory`,
the lines that use it (`src/store.hpp:6`, `src/table.cpp:5`, `src/wal.hpp:8`, `src/wal.hpp:49`,
`README.md:54`), `.gitignore:11`, commit `78e7351` "gitignore core dumps" (2026-02-28) and commit
`2573a42` (2026-03-14, two weeks later).

Harness: all six candidates valid with 0 problems and 0 warnings (so every build quote and code
line resolves), `repro` on candidate_06 identical, dump run twice with identical output.

## Known limits

- Patterns cover gcc/clang, make, Python, node, javac and common shell errors. Other tools
  (cargo, go, gradle, CMake configure errors) fall back to the generic file/line pattern or `unknown`.
- `undeclared_dependency` decides "package or local file" from the repo layout. A local package
  with the same name as its top folder is treated as a file (correct for the samples and tests).
- Only the first missing file is explained. With several, the rest usually follow from the same cause.
- A failing build log is read from its last 2 MiB; errors are at the end.
