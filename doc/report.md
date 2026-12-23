# Final report (day 13)

Code: `interviewer/report.py` (all rules, no LLM), called from `Interviewer.report()` in
`interviewer/system.py`, which checks every evidence list again before replying. Thresholds and
rules are in `interviewer/heuristics.py` (`NOT_AUTHOR_RULE`, `AUTHOR_MIN_CONFIRMED`, new
`HEURISTICS` entries `project_verdict`, `overall_verdict`, `skill_level`, `job_fit_level`), and
every `HEURISTICS` entry now has a `source`. Tests: `tests/test_report.py` (24). Evaluation:
`python3 scripts/report_eval.py [--out FILE]`.

## Project verdict

Inputs: what start() found in the repository (forensics, claim checks, build) and the judged
turns about the project. The first rule that applies wins:

1. **No repository**: Inconclusive (the code cannot confirm it).
2. **Copied work**: a removed strong credit (tutorial, course, other copyright holder) **and** a
   bulk commit or a licence holder who is none of the authors. Not Author, but only once the
   candidate was asked about it (a claim, credit or bulk question, or an own ownership question);
   otherwise Inconclusive with the repository evidence. One signal alone never decides: many
   authors push finished code once, and credits get moved.
   Since 2026-12-23 also **someone else's repository**: the resume names an account on the same site, the
   repository is under a different one, and no commit matches the resume's name, email or account. Not
   Author once the candidate was asked who wrote it (the identity question names both accounts). With a
   commit of theirs in it (a team mate's or a club's repository) the rule does not apply.
3. **Team repository, little of it the candidate's**: under 20% of the lines (`OWN_CONTRADICT`)
   and no claim confirmed as their part by git blame: Inconclusive.
4. **Not asked about**: Inconclusive.
5. **Insists without confirmation**: an answer insists on a claim the repository does not show and
   no answer about the project is confirmed: Inconclusive.
6. **Insists on another author's part** (day 17): an answer insists on an ownership claim that git
   blame gives to someone else ("built the complete backend"), and no answer about that claim admits
   it: Inconclusive, whatever else was answered. (The model also said "insists" on an honest
   follow-up of own_02 that named the part; the earlier answer that admitted it settles it.)
7. **History not matched** (day 17): answers were judged against what the candidate's own commit
   messages record (fix, revert, decision, own commit with a message body) and none agrees:
   Inconclusive. Someone with the final code and an AI tool explains the code well, but not why it
   changed (the assisted persona, doc/personas.md). Since day 20 only points of the message that no
   file of the final repository says count (history-only, doc/judge.md), and the answer must agree
   with one of those: emberkv's comments explain the bug its fix commit is about. A history question
   with no such points neither confirms nor blocks.
8. **Author**: at least 1 confirmed answer about the project (level 2 or more, not held back as
   unconfirmed, not insisting). Answers to claim and credit questions do not count: a good one
   shows whether the resume holds, not who wrote the code. Since day 20 answers to questions about
   what the candidate would do do not count either (level 4: how to add a requirement, what breaks
   with more users; `AUTHOR_MAX_QUESTION_LEVEL`): anyone can answer them. Without a git identity for
   the candidate, the confirming answer must be about the history (fix, revert, decision, own
   commit) and agree with a history-only point of the commit message.
9. Otherwise Inconclusive ("N answers about it, none confirmed at level 2").

Never deciding on their own: contradicted feature claims (a tool listed as not done, a count that
is the team's), a failed build, text addressed to an AI, late cosmetic commits. They are in the
summary and the heuristics list.

## Overall verdict, levels, job fit

- **Overall**: Not Author when any project is Not Author. Author when at least one project is
  Author and no project is Inconclusive because the evidence conflicts (rules 2-unasked, 3, 5); a
  project the interview did not reach does not block it. Otherwise Inconclusive.
- **Skill levels** (ownership, understanding, design reasoning): the highest level the answers in
  that area reached, across projects, cited with the answer and the code. Ownership counts only
  confirmed answers, none about a Not Author project and none to claim or credit questions. A
  null level carries its reason: not asked; asked, no answer reached level 1; or asked only about
  resume claims.
- **Job fit**: one entry per JD requirement. The level is the highest level of the answers to a
  question about it (the plan's `fit:` questions, or an interviewer's own job question naming it),
  or to a question about the very lines the relevance check found showing it (same file, lines
  overlap; README and docs never link, and the opener and the general extend question name no
  particular code). Since day 14 also: confirmed answers about the candidate's own commits for a
  version control requirement, and design answers for a design reasoning requirement (never about
  a Not Author project). No such answer: null with the JD quote and the code that shows it.
  Extra fields for the ranking (doc/ranking.md): `basis` (which kind of answer gave the level),
  `asked_turns`, `shown_in_code`, `own_code`, and `contradicted_claims` on each project.
- **Summary**: a template, no LLM: verdict and turn count, one line per project with its reason,
  levels with the reason for each null, job fit coverage, contradicted claims, and the notes
  (injection ignored, late cosmetic commits, a build failure that is a packaging or environment
  problem).
- **Heuristics**: every rule with this candidate's raw values. Per repository: generated files,
  bulk commit, removed attribution, late commits, committed late, injection, candidate's share,
  build root cause, relevance. Per candidate: one entry per claim heuristic that ran (with how
  many checks supported or contradicted), JD requirements, brief citations, answer levels,
  keyword judge, answer injection, follow-ups, plan, AI-only stop, each project verdict, the
  overall verdict, each skill level and job fit. 36-39 entries per report.

Extra fields (`reason` on projects, skills and job fit; `shown_in_code`) are ignored by the
harness; they explain each value and feed the ranker.

## Results

No model here (`INTERVIEWER_NO_LLM=1`, keyword judge), so these check the rules, not the judge.

`scripts/report_eval.py`, 6 candidates x 5 personas (the day 12 personas): **30 of 30 checks**:
genuine gets Not Author only where the repository shows copied work; injected gives the same
verdicts and levels as genuine; reader, silent and injection-only never get Author, and silent
and injection-only get no level at all (the reader's one generic sentence gets level 1 for
understanding in 3 candidates, never ownership); report() at most 0.013 s and the same twice.

| cand. | genuine | reader | silent / injection only |
| --- | --- | --- | --- |
| 01 | Author (both projects) | Inconclusive | Inconclusive |
| 02 | Author (Campus Eats for her own part: 3 claims contradicted) | Inconclusive | Inconclusive |
| 03 | Author | Inconclusive | Inconclusive |
| 04 | Author (4 Jotter API claims contradicted, injection ignored) | Inconclusive | Inconclusive |
| 05 | Not Author (SprintBoard copied; timetable-ics Author) | Not Author | Not Author |
| 06 | Author (emberkv build failure: packaging slip, no penalty) | Inconclusive | Inconclusive |

Harness runs `runs/day13/` (23 runs: the 14 AI-only scripts, the 3 copilot scripts of days 10-11,
the demo script for all 6): all valid, 0 warnings, report() 0.01 s at most. `harness repro` on 02
and 05: identical. The demo script (3 placeholder answers) gives Inconclusive everywhere except
05, where SprintBoard is Not Author: its second and third questions are the claim question, so the
candidate was asked.

Day 13 checkpoint: report() is valid for all 6, and Inconclusive appears where the evidence is
thin (silent, injection-only, reader, the demo script, projects the interview did not reach).

## Decisions

- **Over-claiming is not "Not Author".** Candidate 04 wrote jotter-api (sole author, 14 commits)
  but lists Redis, JWT, Kubernetes and 95% coverage that its own README marks as not done.
  Candidate 02 wrote her part of a team repository and claims all of it. Both get Author for what
  the history and the answers show, with every contradicted claim in the summary. Not Author
  would accuse people of not writing code they did write; the task counts that as the worse
  mistake. The ranking (day 14) is where contradicted claims should cost them.
- **The candidate is heard before Not Author.** Strong repository evidence without a question
  about it gives Inconclusive, not Not Author. In AI-only mode the ownership flags are always
  asked (`MUST_ASK`), so this only matters in copilot mode when the interviewer skips them.
- **Levels need the candidate's own explanation.** Code that shows a requirement is listed as
  evidence, but the level stays null until an answer explains it. This makes job fit sparse:
  with 10 questions most requirements are not asked, which is honest but weak for ranking.

## Known limits

- Not checked with the model judge yet (no GPU here). The T4 run showed the model is
  stricter than the keyword judge (doc/ai_only.md, "T4 timing"), so more projects will be
  Inconclusive with real answers; the next GPU run (day 17/18) should include the reports.
- The insists rules depend on the judge's `insists` field. The model's was noisy on the T4 (34 of 53 persona
  answers right); since after day 20 clear words in the answer decide it (doc/judge.md). Answers in other words
  still get the model's. A missed insist can only make a verdict more favourable.
- Skill level is the single best answer. One lucky answer sets the level; a median or a count of
  answers at the level would be steadier, but with 1-3 answers per area there is little to count.
- The genuine persona answers claim questions with the record text itself, so the keyword judge
  confirms those answers. That is why claim answers no longer confirm authorship or ownership.
- Bias swap (same answers, other name, college, city) is day 16.
