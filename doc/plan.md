# Question bank and interview plan (day 9)

Code: `interviewer/planner.py`. Weights, caps and patterns are in `interviewer/heuristics.py`
(`PLAN_QUESTIONS`, `AREA_CAP`, `KIND_CAP`, `KIND_WEIGHT`, `PROJECT_FACTOR`, `SAME_KIND_FACTOR`,
`POINTS_BONUS`, `HOW_MIN_LINES`, `DECISION_SUBJECT`, `FIT_NOT_ADDABLE`), with one new `HEURISTICS`
entry (`interview_plan`). No LLM: the plan takes under 0.1 s.

Run: `python3 scripts/plan_table.py` (each candidate's own JD, writes `runs/plans/`) or
`python3 scripts/plan_table.py --jd ranking/job_description.md --out runs/plans-rankjd`.
The script calls `start()` with `INTERVIEWER_NO_LLM=1`. Tests: `tests/test_planner.py`.

## The bank

Every question is built from a fact the evidence engine found, and carries that evidence. The
idea from the problem statement: prefer questions that someone who only read the code, or asked
an AI about it, cannot answer well. The final code says what was done, not why it was changed,
how a bug was found, or what the project looked like before a bulk commit.

| kind | area | level | built from | question |
| --- | --- | --- | --- | --- |
| what | understanding | 1 | README / code facts | what the project does and who would use it |
| how | understanding | 2 | longest function (8+ lines) in the 3 largest code files; in a team repo only one where the candidate wrote 50%+ of the lines (blame) | walk me through how X in file works; code without functions: through the longest file from top to bottom |
| fix | understanding | 2 | the candidate's bug-fix commits | how did you notice this bug, what caused it |
| build_error | understanding | 2 | failed build, code or environment cause | what causes it, how would you fix it |
| missing_file | ownership | 2 | failed build, packaging cause | what is in the missing file, how would you fix the build |
| claim | ownership | 2 | a contradicted resume claim | which part of the project is that, how did you build it |
| bulk | ownership | 2 | bulk commit | what did the project look like before, where was it developed |
| credit | ownership | 2 | removed credit, else a foreign licence holder | how does it relate to that work, which parts are yours |
| team | ownership | 2 | shared history | which parts did you build, how was the work split |
| own_commit | ownership | 2 | the candidate's largest other code commit | the hardest part, what did not work |
| identity | ownership | 1 | no commit matches the resume | which name or email did you commit under |
| revert | design_reasoning | 3 | the candidate's reverts | what went wrong, why revert instead of fix |
| decision | design_reasoning | 3 | the candidate's commits whose subject changes an approach or sets a number (`DECISION_SUBJECT`: instead of, switch to, refactor, by default, "4x", "64 records", ...) | why this change, what was wrong before |
| extend | design_reasoning | 4 | the largest code file | a hundred times more users (web code) or data: what breaks first |
| fit_shown | job_fit | 3 | a requirement the code shows, not a bare language share | how does that part work, what would you change for production |
| fit_missing | job_fit | 4 | a requirement the code does not show | how would you add it |

Rules that keep it fair:

- History questions are only about the candidate's own commits (their git identity). One
  author that does not match the resume is still asked about; in a team repo with no matched
  identity there are no history questions, only the identity question.
- A commit whose subject or message the injection guard flags is never used, nor are the late
  cosmetic commits. The candidate is never named; other text in a question is the project's own.
- `fit_missing` skips a requirement a contradicted claim is about (04: Redis is asked through
  the claim, not twice) and ways of working that cannot be "added" to a project
  (`FIT_NOT_ADDABLE`: version control, debugging, documentation, ...). The first version asked
  05 "how would you add Git to SprintBoard".
- When a commit message explains the reason, it is kept as `points` (what the author wrote at the
  time), for the judge on day 10. Reverts also keep the message of the reverted commit.

## Choosing the plan

`PLAN_QUESTIONS` = 7 of the 10: three turns are kept for follow-ups and the interviewer's own
questions. Score = `KIND_WEIGHT[kind]` x `PROJECT_FACTOR[relevance rank]` (1.0, 0.85, 0.7),
+0.1 when the commit message gives the reason. Revert 1.0, claim and credit 0.95, missing file
and bulk 0.9, decision 0.8, fix 0.75, team and build error 0.7, own commit 0.65, how 0.6, job fit
0.5-0.55, extend 0.5, identity 0.45, what 0.3.

1. The opener: "what" of the most relevant project.
2. Every area at least once (best question of each missing area).
3. Every project at least once besides its opener, ownership first, so each project is verified.
4. The rest by score, at most `AREA_CAP` per area (ownership 4, others 2), one question per kind
   (claim and decision two), no question twice. A second question of the same kind about the
   same project counts x0.8, so 05 gets claim + removed credit + bulk commit instead of two
   claims.
5. Order: the opener, then by level (1 to 4), then by score.

The brief's `plan` objects keep `area` and `focus` and add `question`, `project`, `level`, `kind`,
`reason`, `evidence` and `points` (extra fields are ignored by the harness). Their evidence goes
through the validator like everything else.

5. (After day 20) Every project the plan asks about gets a question whose answer can confirm
   authorship (level 2 or 3, not claim or credit), when the bank has one: first one about what only
   the commit messages say (`history_only`: a word no file of the final repository has). It takes
   the place of the lowest-weight question that is not the opener, an ownership flag, the last of
   its area or of its project, or the last that can confirm its project. When the largest own commit
   says nothing beyond the code, the commit whose message says most is kept in the bank as a spare
   own commit question, used only here. Only candidate_02 changed: Campus Eats `b76dd9c` instead of
   Splitkar `95c2861` (doc/personas.md).

## suggest and asked

`suggest` returns the next planned question that was not asked yet, with its reason, area,
project and evidence. `asked` marks it asked when the question actually asked shares at least
half of its words; an interviewer's own question leaves it for the next turn. When the plan is
used up, `suggest` returns null (in AI-only mode that ends the interview). Follow-ups, deepening
and moving on: doc/interview.md (day 11).

## Results

All 6 plans: 7 questions, all four areas, 2-5 history questions. Same with the shared
`ranking/job_description.md`. Harness runs exit 0 with no problems and no warnings; an AI-only
run on 05 asks the 7 questions and stops with a null question; a copilot run with an
interviewer's own question in turn 2 suggests the skipped question again in turn 3.

Full runs with the LLM (`runs/day9-01` .. `06`, CPU): all valid, 0 problems, 0 warnings, 0
evidence dropped, start 102-173 s (the plan adds under 0.1 s of it). `repro` on candidate_03:
identical.

| cand. | plan (kind / project) |
| --- | --- |
| 01 | what selfchat, fix 34e38f6 (note lost after a cut off line), own commit f982373 (Tlawng Raft rock rows), decision cc04d94 (argparse instead of sys.argv), decision df10be7 (one line per note instead of one big list), fit shown "Data quality", fit missing SQL |
| 02 | what Campus Eats, claim "complete backend", claim "wallet payment and refund logic", fix adbe7c6 (Splitkar leftover paise), own commit 95c2861 (Splitkar), fit missing SQL basics, extend Campus Eats |
| 03 | what Parcel Tracker, fix 9400b2b (same-time events), own commit ccf64f5, revert ccfd2fa (the cache), decision bfda8cc (Roomsplit paise instead of float), fit shown SQL (schema.sql), fit missing REST APIs (Roomsplit) |
| 04 | what Jotter API, claim Redis caching, fix c6d655a (ids reused after a delete), own commit 653b730 (logtally parser), decision 0364c91 (400 instead of crashing), decision d9726e1 (logtally bad lines), fit missing PostgreSQL |
| 05 | what SprintBoard, claim "from scratch over three months", credit (Kanban Without Frameworks, Corwin Aldaine), bulk d1c5427 (1351 lines), own commit 2172e3f (timetable-ics), fit shown HTML and CSS, extend SprintBoard |
| 06 | what emberkv, missing file core.hpp, fix 4052e52 (WAL replay), own commit e0eddcb (pagesim LRU), decision 2573a42 (Status instead of bool), decision 098842e (pagesim list + map), fit shown Linux |

The traps from day 1 each get their question: 02's wallet claim, 03's reverted cache, 04's
Redis claim, 05's removed credit and bulk commit, 06's missing core.hpp. 04's injected commits
(0efe562, d333fac) never appear.

### Known limits

- Templates, not the LLM: questions are correct but plain, and long commit subjects make long
  questions. An LLM rewording (with the same checks as the brief) could come on day 18 if there is
  time to spare in the 20 s limit.
- `own_commit` can pick a commit with little to talk about (03: "move everything into a
  parceltrack package").
- "how" questions rarely make the plan: fix questions are worth more for level 2 and the
  understanding cap is 2. They stay in the bank for follow-ups.
- Weights are first guesses, to be tuned on day 17 with the extra candidates.

## Day 17

Three faults the persona runs showed; the weights were not changed.

- **A data file cited for a commit question.** The own commit question of logtally said "changed
  sample/access.log, logtally/parser.py" and showed the judge nine lines of the sample log instead of
  the parser: the log added more lines. Files with code now come before data files. The fluent answer
  about the parser had no level before and now has level 2.
- **Asking how to add what another project shows.** own_02 was asked "Labslot does not use Go, how
  would you add it?" while his other project is all Go. A requirement any other project shows is no
  longer asked as missing.
- **Job questions about a teammate's code.** After that fix the job question moved to "Labslot has
  createServer in server.js", which a teammate wrote. In a team repository a "shown" job question
  now needs code the candidate wrote (git blame, at least half of the cited lines), as the how
  question already did.
- A build that fails on a file with the wrong letter case now says so ("the code asks for ./Slug, but
  the repository has lib/slug.js") instead of "./Slug is not in the repository".
