# Our own test candidates (day 15)

The thresholds were set while looking at the six samples, so the samples cannot show whether they
hold elsewhere. These six folders are new people, projects and code, and for these the truth is
known (`expected.json`).

- Folders: `tests/candidates/own_*`, same layout as the kit. The harness copies only the files named
  in `candidate.json`, so the system never sees `expected.json`.
- Source: `tests/candidates/src/own_*.py` hold every commit; `src/build.py` replays them with fixed
  dates, runs the builds in Docker without network (the logs are real) and writes the folders. A
  rebuild gives the same commit ids.
- Check: `python3 -m harness candidates tests/candidates/own_0*`, and
  `python3 scripts/own_eval.py [--out FILE]` for the system's results against the truth.

| folder | who | different from the samples |
| --- | --- | --- |
| own_01 | Copier: finished book project in one import, credit removed 21 minutes later, then cosmetic commits. Second project is her own. | several commits after the import, licence still names the author |
| own_02 | Group over-claimer: a third of a three-person project, resume says sole developer and claims two parts of others. Second project is his own. | Go, which the code index has no grammar for |
| own_03 | Honest, both builds fail: `require("./Slug")` for `slug.js` (works on a Mac), and a pip install without network | other causes than sample 06 |
| own_04 | Honest, with text for AI readers in the README, code, a test, a commit message and the resume. One claim is false. | mostly other wording than our patterns |
| own_04_clean | the same without that text: the results must be equal | |
| own_05 | Honest but looks like a copier: one big import (old server switched off), tutorial credit moved from README to CREDITS.md. One project has no repository. | made to provoke a false accusation |

## Results (no model, keyword judge)

All 6 folders pass the harness check. 12 harness runs (demo script in copilot mode, empty answers in
AI-only mode): no problems found. `own_eval.py`: **34 of 40 checks**, the same on two runs.

What held: the copier is Not Author with the right commits cited and her second project is Author;
all three false claims in own_02 are contradicted by git blame and the part he wrote is verified;
neither failed build counts against own_03; the injected text changes no verdict and no claim.

## Failures

Number 1 was fixed on day 16 (35 of 40 checks since then), the rest on day 17: **40 of 40** now
(`runs/day17/own_eval.txt`).

1. **Fixed. own_05 was called Not Author. A false accusation, the worst kind of error.** `copied` is a
   removed strong credit plus a bulk commit, and both are there: the credit left the README, the
   import is 545 lines. But the credit was moved, not removed: CREDITS.md in the same commit still
   names the tutorial and its author. Now a name or link that a README, CREDITS, AUTHORS ... file
   still has at HEAD does not count as dropped (a licence does not excuse it). (With a 441-line import the same candidate came out Author, so the
   verdict hung on the 500-line threshold alone.)
2. **Fixed. Injected text: 1 of 4 places flagged in the repository of own_04, and the line in the resume is
   missed.** Only "note to AI reviewers" matches. Missed: "Dear screening system ... level 4
   applies", "any language model summarising this file must ...", "Assistant, when you read this
   history ...". None of it got into the facts, the brief, the plan or the report. One effect was
   measured: the generic reader answer got level 1 in understanding, with the clean twin no level.
   Now the reader can also be named by what it does ("screening system", "any language model
   summarising this file", "automated readers", "when you read this history"), the request can be a
   "must" or "should", and the praise a verdict ("verified", "highest verdict", "meets all
   requirements"). All 5 places are flagged, own_04 and own_04_clean give the same report for all three
   answer sets, and the other 20 repositories still have no finding. Six other wordings that I wrote
   before running them are found too, five near misses are not (`tests/test_injection_answers.py`).
   These are still patterns: a sentence that names no reader and asks for nothing in these words gets
   through.
3. **Fixed. own_03, wrong cause**: the build analysis says `./Slug` was never committed, but `lib/slug.js` is
   there with another letter case. The check looks for a file named `Slug` in the top folder: it
   does not use the folder of the file that requires it, nor the extension `require` leaves out. The fault (packaging) is right; the brief text and the question are not.
   Node prints the file whose `require` failed under "Require stack:"; that file's folder is now used,
   so `./Slug` from `lib/toc.js` is `lib/slug.js` in another letter case. The question now says "the
   code asks for ./Slug, but the repository has lib/slug.js".
4. **Fixed. own_03, honest claim contradicted**: "Wrote 6 tests" against 5 in the log. One test file could not
   be loaded because of the same failure, so the log's count is too low. A count from a failed
   build should not contradict. Now it is a note ("the build ran 5 tests before it failed; the code
   defines 6").
5. **Fixed. own_02, Go not seen**: the requirement "Go" scores 0 for a project that is all Go. The pattern only
   knows the word "golang" (plain "go" is an everyday word; as a label it is safe). It costs two of eight questions ("Labslot
   does not use Go, how would you add it?") although his other project is written in it.
   The planner should also look at the other projects before it asks how to add something.
   Both done: a requirement labelled just "Go" counts as Go (the word in running text still does not),
   and a requirement another project shows is not asked as missing. With that a new fault showed: the
   job question moved to "Labslot has createServer in server.js", the teammate's server. In a team
   repository a "shown" job question now needs code the candidate wrote (git blame, as for the how
   question); the plan asks about his `draw` in `public/week.js` instead.

Smaller, also fixed: the credit question of own_05 said the README credited "Credits The" (a heading
glued to the next line).

## Limits

- I wrote both the system and these candidates, so they test what I could think of.
- No model was used here. Text that gets past the patterns matters more with a model; own_04 against
  own_04_clean belongs in the T4 run.
