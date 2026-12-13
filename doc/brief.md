# Brief writer and evidence validator (day 8)

Code: `interviewer/factsheet.py` (facts with evidence), `interviewer/brief.py` (LLM wording,
sentence checks, templates), `interviewer/evidence.py` (validator). Limits and word lists are in
`interviewer/heuristics.py` (`README_MAX_LINES`, `FACT_MAX_*`, `BRIEF_*`), with one new
`HEURISTICS` entry (`brief_citations`). Tests: `tests/test_evidence.py`, `tests/test_brief.py`
(fake LLM, no model needed).

`INTERVIEWER_NO_LLM=1` switches the model off; the brief then uses the templates only. The
same happens when the model file is missing, when a call fails, and when `start()` has already
used `BRIEF_LLM_BUDGET` (300 s).

## Flow in start()

1. Evidence engine as before (forensics, build, claims, code index, relevance).
2. **Fact sheet** per project. Every fact is one plain sentence with its evidence. Its evidence
   is validated right away, and a fact left with none is dropped, so nothing unbacked can be
   restated later.
3. The facts become the project's `statements` (each keeps a `kind` field; extra fields are
   ignored by the harness).
4. Claims and statements are validated, so the summary never cites a dropped item.
5. **Overview** per project and the **summary**: the LLM words the facts (below).
6. The whole brief is validated again, then returned.

## Facts

| kind | text from | evidence |
| --- | --- | --- |
| readme | first prose paragraph of the root README (and the next one if the first is under 120 chars); headings, badges, lists, code blocks, TODO and flagged lines skipped | README line range |
| code | lines of code, files, languages with 5%+ share, number of test files | the two largest code files |
| part | the 3 largest non-test code files and up to 6 names each defines (classes first, then the longest functions) | the file |
| history | commits, authors, first and last date, active days | first and last commit |
| share | the candidate's share of commits and lines and the other authors, or "identity not found" | the candidate's first, largest and last commit |
| bulk / attribution / license / late / injection | the day 3-4 signals | commits, licence line, flagged lines |
| revert / fixes | reverted commits, bug-fix commits ("why" material for day 9) | the commits |
| build | the build analyser's summary | build quotes, code, commits |
| relevance | requirements shown in the code (day 7) | code, build, job description |

The candidate is never named in a fact: their git identity is "the candidate". Other authors
keep their names because they are part of the evidence.

## LLM wording and the sentence checks

The model gets the numbered facts in a `<data>` block and a JSON schema whose fact ids are an
enum, so it can only cite ids that exist. Before the call the candidate's name (full name in any
case, single name words only capitalised, so "RAM" stays), emails and links are replaced.

A returned sentence is kept only when:

- it cites at least one given fact (ids written into the text count, and are taken out);
- every number in it, digits or a number word, occurs in the facts it cites;
- every quoted text in it occurs in the facts it cites;
- it has no accusing word (`BRIEF_BANNED`: copied, fake, cheat, ...) and no guessing word
  (`BRIEF_GUESS`: suggests, indicates, likely, showing, ...): the brief restates, the report
  decides;
- the injection guard finds nothing in it; it is at most 260 characters on one line;
- summary only: it names a project, and only projects whose facts it cites.

Overview: up to 3 sentences from the readme, code, part, history and build facts. Evidence =
the evidence of the facts the kept sentences cite. Nothing kept: template (README fact + code
fact).

Summary, in three parts:

1. **Opening, fixed wording**: the projects by relevance ("SprintBoard (strong match, the code
   shows 4 of 4 must-have requirements), ..."), the claim counts, and a note if the job
   description is vague. The first version let the LLM write this too. On clean candidates it
   invented problems to fill the sentences (candidate 01: "the most relevant project is Tlawng
   Raft", which is the weaker one, and "build issues in selfchat, such as the 1 bug-fix commit").
   Every number in those sentences was in the facts, so the checks could not catch it.
2. **Flags, worded by the LLM**: only the flagged facts go to the model (contradicted claims,
   removed credit, licence holder, bulk commit, shared history or unmatched git identity, late
   commits, injection, failed build), up to 5 sentences. A sentence about one project that
   does not name it gets "Project: " in front. With no flags there is no call: "Nothing in the
   claims, the history or the build is flagged."
3. **Coverage step**: every flag that no kept sentence cites is added in fixed words ("Also to
   check: Jotter API: text addressed to AI reviewers (ignored)"). The model can make the flags
   easier to read, but it cannot make one disappear by leaving it out.

`overview_evidence` and `summary_evidence` are extra fields with the citations of the two text
fields, which have no evidence field of their own in the format.

## Evidence validator

Same rules as the harness (`harness/validate.py`, `harness/reference.py`), against `main`:
code = regular file on main, 1 <= start <= end <= line count; commit = 7-40 lowercase hex,
resolves to one commit, ancestor of main; build = the repo has a result, a quote occurs in the
build log or run output; answer = the turn was recorded, the quote occurs in it; resume / job
description = the quote occurs. Quotes are compared with runs of whitespace made one space.
Results are cached per file and commit.

Anything that fails is dropped and logged. A statement left with no evidence is removed; a
verified or contradicted claim left with none becomes unverifiable. `Checker.add_answer()` is
there for record/notes/report (days 10-13).

## Results

Run: `python3 -m harness run --cmd ".venv/bin/python main.py" --candidate candidates/candidate_0N
--script examples/scripts/demo_script.json --out runs/day8-0N` (dev server, CPU, two at a time).

Day 8 checkpoint: **all 6 runs valid, 0 problems, 0 warnings, 0 evidence objects dropped by
the validator.** `repro` on candidate_05 with the LLM: brief identical in both runs, and identical
to the earlier day8-05 run.

| cand. | start (CPU) | LLM calls | sentences kept / dropped | why dropped |
| --- | --- | --- | --- | --- |
| 01 | 98 s | 2 (no flags, no summary call) | 5 / 1 | number "1100" not in the cited facts |
| 02 | 166 s | 3 | 8 / 1 | a "15" that is in no fact |
| 03 | 95 s | 2 (no flags) | 5 / 1 | "50%" test coverage, made up |
| 04 | 134 s | 3 | 11 / 0 | |
| 05 | 90 s | 3 | 11 / 0 | |
| 06 | 139 s | 3 | 11 / 0 | |

CPU only (16 threads, ~25-75 s per call). On the T4, `start` took 17 to 33 s on day 12 and 5.5 to
13 s after the sampling change of day 18 (doc/latency.md).

Earlier runs dropped, among others: "..., indicating shared authorship" (guessing word), "...
accurately reflected in the repository" (guessing), "It is structured into 17 files ..., test
files that cover 50%" (made-up number), "The candidate's git identity made 8 of 34 commits ...
and 77% by others" (77 is not in the facts, even though it is 100 - 23).

What the summaries say now (the flag part):

- **02**: complete backend contradicted (23% of the lines), wallet claim (14% of
  PaymentService.java and Wallet.java), test claim (30% of the test files).
- **04**: Redis, JWT, Kubernetes and 95% coverage contradicted (TODO / not measured), commits
  after 103 days that changed only comments or docs; the injection was added by the coverage
  step.
- **05**: "over three months" against 2 commits, the card ordering claim against the removed
  credit, the licence holder, the 1351-line commit (99.7%).
- **06**: the build failure, src/core.hpp excluded by `core.*` (comment "# core dumps"), a
  packaging slip, the rule older than the file (2573a42).
- **01, 03**: nothing flagged.

### Known limits

- The checks catch made-up numbers, quotes and accusations, not wrong words with right numbers:
  overviews still say "tests in bench/bench.cpp" (a benchmark), "tests in cli.js", "97% of code
  in 18 files" (97% is the JavaScript share). 05's summary says the README "credits Corwin
  Aldaine as the copyright holder" (that is the LICENSE). The statements under each project stay
  exact, and the evidence cited is always that of the facts, so a reader can check.
- Single-quoted text ('complete backend') is not checked as a quote, because apostrophes make
  it ambiguous. Double quotes are.
- The fact ids are an enum in the JSON grammar, so an id can be wrong but never unknown.
- Overview and summary evidence are capped at 8 objects.
