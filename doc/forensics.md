# Git forensics (day 3)

Code: `interviewer/gitrepo.py` (reading the repo), `interviewer/forensics.py` (the numbers),
thresholds in `interviewer/heuristics.py`. No LLM.

Run on all sample repos: `python3 scripts/forensics_dump.py` (JSON per repo in `runs/forensics/`).
Tests: `python3 -m unittest discover -s tests -v`.

## What it computes per repo

- **authors**: identities joined when they share a name or an email; commits, lines added and
  deleted, share of commits and of added lines, first/last commit, active days.
- **timing**: first/last commit, span, active days, longest gap, median gap; commits whose
  author date is earlier than their parent's (`out_of_order`); commits committed more than
  7 days after they were authored (`committed_late`).
- **bulk**: total lines added, median per commit, the largest and the first commit with their
  share, and the commits that pass the bulk rule (>= 500 lines and >= 50% of all added lines).
- **reverts** (with the reverted commit resolved) and **fix commits** (by subject).
- **files at HEAD**: count, lines, lines per language.
- **commits**: one row per commit with author id, dates, subject, lines, files.

Every fact that points at history carries the full commit hash, so it can be cited directly.

## How the repo is read

- Only through the git CLI, with the user/system git config ignored, `safe.directory=*`, and no
  external diff or textconv programs.
- Commits are read as raw objects (`git cat-file --batch`), numstat and file lists with `-z`.
  So file names or commit messages with tabs, newlines or separator characters cannot break
  the parsing (there is a test for this).
- `.mailmap` is never applied: a repo could ship one that renames other people's commits to
  the candidate (test for this too).
- Renames are detected, so moving a file does not count as writing it.
- Lock files, minified and vendored files are not counted as written lines (list in
  `heuristics.py`). Binary files are counted as files, not lines.
- Nothing depends on the current time and every list has a fixed sort, so the output is the
  same on every run (checked: two runs over all 12 repos, `diff -r` is empty; harness `repro`
  on candidate_02 identical).

## Results on the 12 sample repos

| candidate | repo | commits | authors | top share | largest commit | first commit | bulk | span days | reverts | fixes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| candidate_01 | selfchat | 13 | 1 | 100% | 192 (14%) | 76 (6%) | 0 | 36.25 | 0 | 1 |
| candidate_01 | tlawng-raft | 21 | 1 | 100% | 173 (12%) | 68 (5%) | 0 | 63.79 | 0 | 3 |
| candidate_02 | campus-eats | 34 | 4 | 38% | 158 (8%) | 34 (2%) | 0 | 44.96 | 0 | 2 |
| candidate_02 | splitkar | 6 | 1 | 100% | 135 (32%) | 135 (32%) | 0 | 13.95 | 0 | 1 |
| candidate_03 | parcel-tracker | 31 | 1 | 100% | 190 (10%) | 14 (1%) | 0 | 62.95 | 1 | 2 |
| candidate_03 | roomsplit | 8 | 1 | 100% | 339 (45%) | 58 (8%) | 0 | 27.98 | 0 | 0 |
| candidate_04 | jotter-api | 14 | 1 | 100% | 158 (23%) | 59 (8%) | 0 | 128.12 | 0 | 1 |
| candidate_04 | logtally | 6 | 1 | 100% | 93 (30%) | 93 (30%) | 0 | 21.85 | 0 | 0 |
| candidate_05 | sprint-board | 2 | 1 | 100% | 1351 (100%) | 1351 (100%) | 1 | 0.01 | 0 | 0 |
| candidate_05 | timetable-ics | 7 | 1 | 100% | 117 (21%) | 47 (8%) | 0 | 14.62 | 0 | 1 |
| candidate_06 | emberkv | 22 | 1 | 100% | 244 (15%) | 96 (6%) | 0 | 57.2 | 0 | 2 |
| candidate_06 | pagesim | 8 | 1 | 100% | 114 (21%) | 46 (9%) | 0 | 21.87 | 0 | 0 |

About 0.02-0.03 s per repo.

Checks against what I found by hand on day 1:

- campus-eats: 4 authors; Rimjhim Hazarika 8 commits, 435 of 1,931 added lines (22.5%).
  Matches. Top author is Thenmozhi Selvam with 742 lines (38%).
- sprint-board: the only bulk commit (`d1c5427`, 1,351 lines, 100%), whole history 14 minutes.
- parcel-tracker: revert `ccfd2fa` found and linked to `3fc0213` "cache parcel lookups in memory".
  Both "fix:" commits found (FK not enforced, same-second event order).
- jotter-api: span of 128 days comes from the late "add docstrings and comments" and
  "Update README" commits in October; the late-commit detector (day 4) should pick these up.

## Thresholds and why

- Bulk commit: >= 500 lines **and** >= 50% of all added lines. The largest commit in the 11
  normal repos is 339 lines / 45% (roomsplit, a 750-line repo turned into a package). With
  only a share rule, small honest repos would be flagged, so the line floor matters.
- A bulk commit alone is weak: plenty of real authors push finished code once. It is only
  evidence together with other signals (removed attribution, contradicted claims). That is
  decided in the report rules, not here.
- Committed late: 7 days between author and committer date.

## Known limits

- Two different people with the exact same name are joined into one author.
- Fix detection is by subject words only. False positive seen: "fixed timestep" in
  tlawng-raft (a game loop term, not a bug fix). Low cost, it only gives question material.
- Lines added is not authorship of the final code (`git blame` would be). Good enough for
  shares; blame can be added if a case needs it.
- Merges are counted but their lines are not (no samples have merges).
