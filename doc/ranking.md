# Ranking (day 14)

Code: `interviewer/ranker.py` (no LLM), called from `Interviewer.rank()`. Values are in
`interviewer/heuristics.py` (`RANK_*`, entries `rank_order`, `rank_job_fit`, `rank_claims`). Tests:
`tests/test_ranker.py` (24). Evaluation: `python3 scripts/rank_eval.py [--out FILE]`.

`rank()` gets only the job description and the finished reports, in a new process. It does not load
the model.

## The order

A fixed sort key, the first difference decides:

1. **Overall verdict**: Author, then Inconclusive, then Not Author.
2. **Job fit points**: the mean level (0-4) over the job's requirements, a nice-to-have counting
   half, minus 0.1 per resume claim the repositories contradict (at most 0.5).
3. **Skill levels**: the sum of ownership, understanding and design reasoning.
4. **Candidate id**, only to make a tie come out the same each time. The reason then says "tied".

What one requirement is worth:

| what the report says | points |
| --- | --- |
| a level from an answer | the level, 1-4 |
| a level from "how would you add it?" (nothing in the projects shows it) | the level, at most 2 |
| not asked, but the candidate's own code in an Author project shows it | 1 |
| asked, no level reached | 0 |
| only in an Inconclusive project, or only in team code that is not shown to be theirs | 0 |
| nothing | 0 |

Not used: the report's texts, answer length, number of projects, resume length. A second project
only matters if its code shows a requirement the first one does not. Contradicted claims are
counted, not taken as a share, so a longer resume can only lose points.

## Inconclusive

It stands between the two verdicts and the reason starts with "Inconclusive, not Not Author". The
ranking is computed a second time with that candidate's open projects taken as confirmed, and the
reason gives the result: "would move them to position 1" (a second interview about ownership is
worth it) or "would not change the position". The job fit levels stay as they are in that
calculation, so it is about ownership only; a second interview could also raise the levels.

## Changes to the report for this

On day 13 most requirements of the shared job description had no level, because seven planned
questions cannot cover six requirements and four areas. Three additions in `report.py`:

- A requirement about version control gets its level from confirmed answers about the candidate's
  own commits, and one about design reasoning from the design questions. Both were asked already,
  the report only did not connect them.
- `own_code`: in a team repository a requirement counts for the candidate only if the code that
  shows it is theirs by git blame (50%, the threshold of the claim checks), or the commit is. A
  build result belongs to the whole team. Example: candidate 02's HTTP API is a team mate's code.
- `basis`, `asked_turns` and `contradicted_claims`, so the ranker never has to read a sentence.

## Results without the model

`INTERVIEWER_NO_LLM=1`, keyword judge, the genuine persona for everybody, shared
`ranking/job_description.md`. This checks the rules; the persona answers from the record, so it says
little about how good these candidates are.

| position | candidate | verdict | job fit | claims | points |
| --- | --- | --- | --- | --- | --- |
| 1 | 03 | Author | 2.30 | 0 | 2.30 |
| 2 | 01 | Author | 2.10 | 0 | 2.10 |
| 3 | 06 | Author | 1.90 | 0 | 1.90 |
| 4 | 02 | Author | 1.80 | 3 contradicted | 1.50 |
| 5 | 04 | Author | 1.70 | 4 contradicted | 1.30 |
| 6 | 05 | Not Author | 1.50 | 2 contradicted | 1.30 |

- `scripts/rank_eval.py`: 14 of 14 checks. The ranking is the same in 3 runs and for every input
  order tried (9 rankings). With one candidate replaced by the reader or the silent persona, that
  candidate is Inconclusive and lands below every Author and above 05; 05 stays last.
- Harness (`runs/day14/`): 7 interviews, then `rank` 3 times and once with the runs shuffled: no
  problems found, the four `ranking.json` files are byte-identical, 0.1 s per call including the
  process start.

How much the values matter (same reports):

| values | order |
| --- | --- |
| as shipped | 03, 01, 06, 02, 04, 05 |
| own code not asked = 0 | same |
| own code not asked = 2 | same, 01 and 06 equal on points |
| "how would you add it" at most 1 | same |
| "how would you add it" not capped | same, 01 and 06 equal on points |
| claims cost nothing | same |
| claims cost double | same |
| nice-to-have counts 1.0 | same, 01 and 06 equal on points |
| nice-to-have counts 0.25 | same |

So the first guesses do not decide this order. It is one set of six reports; repeat it with the day
15 candidates.

## Results with the model judge (CPU)

`runs/day14-judge/`, Qwen3-4B, `INTERVIEWER_JUDGE=llm` (without it a machine with no GPU uses the
keyword judge). A judge call over 14 s switches the rest of the interview to keywords, and this CPU is
near that: only candidate 01 was judged by the model to the end, 16 of the 43 genuine answers in all.
One call (05, turn 2) took 22.0 s, over the 20 s limit. So this is a mix of both judges and no
timing result; the T4 run has to repeat it (judge calls there took at most 5.7 s).

- 01 (all 5 answers by the model): the same levels, verdicts and points as with the keyword judge.
- Order: 03, 01, 06, 02, 04, 05, the same positions as without the model. 4 rankings (3 runs, one
  shuffled) byte-identical.
- **04 is Inconclusive instead of Author**, and timetable-ics of 05 is Inconclusive. The cause is the
  test script: the persona answers the claim question in turn 2 with the text of our own claim
  check, the model gives that no level, a follow-up is asked, and from turn 3 on every scripted
  answer belongs to another question. The same thing happened to 05 on the T4 (doc/ai_only.md). It
  says nothing about the ranking; day 16's persona scripts need real answers to claim questions.

## After day 20

`scripts/rank_eval.py`, keyword judge: 03 (2.30), 01 (2.10), 06 (1.90), 02 (1.50), 04 (1.50), 05 (1.30); 14 of
14 checks. On day 20 04 stood above 02 with the same points. Now 02 wins the tie on skill levels (sum 8 to 7):
its plan asks about its own Campus Eats commit `b76dd9c` instead of the "how would you" questions alone, and that
answer gives ownership level 2 (doc/personas.md). The ranking rules did not change.

## Known limits

- The keyword judge gave level 1 to "(no more answers: the interview should have ended)" on a "how
  would you add it" question (04, turn 10). Worth 0.1 points here. Since day 17 the interview of 04
  ends after 6 questions, so the script never gets there; the case was not checked on its own.
- Contradicted claims also count when nothing else is known: with 03 silent, 03 (0.00) stands above
  04 (0.10 - 0.40 = -0.30), both Inconclusive.

- Job fit depends on which requirements were asked. Two equal candidates can get different points
  because the plan picked other questions. 01 and 06 are 0.2 points apart, which is one level on one
  must-have: treat such neighbours as close.
- Any Author is above any Inconclusive, also an Author with a poor job fit. That follows the task
  (verified ownership counts most); the "position" sentence is there to show when it matters.
- A Not Author candidate with one honest project (05) is still last.
- A wrong "contradicted" from the claim check costs an honest candidate 0.1 points.
- `own_code` looks at the first place that shows a requirement. If that is a team mate's code and
  the candidate wrote a second place, they get nothing for it.
