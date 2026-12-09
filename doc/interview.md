# Interview state machine (day 11)

Code: `interviewer/interview.py` (the state), wired into `suggest`, `asked`, `record` and
`notes` in `interviewer/system.py`. One new threshold in `interviewer/heuristics.py`
(`FOLLOW_UP_MAX` = 3) with a `HEURISTICS` entry (`follow_ups`). Tests: `tests/test_interview.py`.
Harness scripts: `scripts/interviews/`. No LLM in any of it; `suggest`, `asked` and `notes` take
under 1 ms.

## The queue

The plan from `start` (7 questions, doc/plan.md) is the queue. `suggest` returns its head: a
waiting follow-up first, else the next planned question that was not asked or skipped.

`asked`: the suggestion counts as asked when the question that was asked shares at least half of
its words (unchanged from day 9). Anything else is the interviewer's own question
(`judge.own_question`: area, level and project from its words). A follow-up that was not asked is
dropped; a planned question that was not asked stays in the queue and comes back next turn.

## After each answer (`record`)

The judge (doc/judge.md) gives a level, a status and the flags. Then:

| the answer | what happens | follow-up |
| --- | --- | --- |
| reached the question's level, confirmed | move on; the area counts as clear | none |
| history question (fix, revert, decision, own commit), matches nothing the commit message records | deepen | a detail of the time: "how did you first notice that bug: what did you see...", "what happened while that change was in...", "what went wrong with the old way in practice..." |
| a level below the question's | deepen | the missing piece: how (step by step, which file), why (what was wrong before, why this way), extend (which one change, what it fixes) |
| claim or credit: insists on what the repository does not show | deepen | "Can you point me to where that is: which file or commit has it?" / "Which parts did you write yourself, and which came from..." |
| empty, injection only, off topic, no level | step down | history: "what did that change do"; claim: same as insisting; others: "what does that part do (and how does it work)". A level 1 question gets none |

- The follow-up names its commit with the subject, the claim, or the requirement, so it reads on
  its own and shares the words of the question it follows ("About commit 653b730 "parse access log
  lines" in logtally: In your own words, what did that change do?"). It never quotes the record,
  so it does not hand over the answer.
- It goes into `record`'s `follow_up` and is the next suggestion, with the reason "Follow-up to
  turn N: ..." and evidence = the answer quote + the parent question's evidence.
- It is judged as the parent question: same kind, record items and code, and the parent's level
  as the cap, so a full answer to a simpler follow-up still gets its full level.
- Limits: one per question (never a follow-up of a follow-up), `FOLLOW_UP_MAX` = 3 per interview
  (the plan keeps 3 of the 10 turns free), none on turn 10, and none when it would take the last
  turn that an area with no question yet still needs.

## Budget and re-planning

- Before each suggestion, when the queue is longer than the turns left, planned questions are
  skipped: first those of clear areas, then the lowest weight, never the last one of an area that
  has not been asked. So every area is asked even with 3 follow-ups and own questions.
- An interviewer's own question answered at the level of a planned question about the same
  project and area replaces it (marked skipped, "covered by the interviewer's question in turn
  N"). A history question is replaced only when the own question names the same commit: a general
  answer does not say what happened in one commit.

## Live notes

- `verified`: a turn with a level, not unconfirmed, not insisting, with evidence.
- `unclear`: a turn without a level, an unconfirmed one, or one that insists; every area not asked
  yet ("Job fit: not asked yet."); a contradicted resume claim not discussed yet.
- `contradicted`: a resume claim the repository contradicts, once a turn has spoken to it, with
  the answer quote first and then the repository evidence ("In turn 2 the answer agrees it is not
  there as written." / "still says it is done." / "Asked in turn 2."). The harness warns on a
  contradicted note without conversation evidence, so before that the claim stays unclear. This
  is about the claim, not the person: the report decides what it means.
- Turns are labelled "follow-up to turn N" and "own question". Every note's evidence goes through
  the validator; a verified or contradicted note left with no evidence moves to unclear.

## Runs

All with `INTERVIEWER_NO_LLM=1` (keyword judge, template brief) unless said otherwise. Every run:
valid, exit 0, 0 problems, 0 warnings, `record` at most 0.018 s.

| run | candidate, mode, script | what it shows |
| --- | --- | --- |
| `runs/day11-demo-01..06` | each, copilot, `examples/scripts/demo_script.json` | placeholder answers: no level; turn 2 gets a step-down (01, 03, 06) or claim follow-up (02, 04, 05) that is suggested and asked in turn 3 |
| `runs/day11-llm-01..06` | same, with the LLM brief (CPU, one at a time) | valid, 0 warnings, start 55-91 s, no limit missed; same follow-ups as the keyword runs (the judge is the keyword fallback on CPU). Run all 6 at once, each start went past 600 s: 6 models sharing 32 cores, not a code problem |
| `runs/day11-03-fu` | 03, copilot, `candidate_03_followups.json` | vague fix answer -> unconfirmed -> follow-up answered with the record (level 2, 4 matches); own question in turn 4; vague own-commit answer -> follow-up level 2; empty revert answer -> step-down follow-up answered fully (level 3, 3 matches); 3 follow-ups + 1 own question: the decision question (design reasoning, clear after the own question) is skipped, both job-fit questions still asked |
| `runs/day11-03-repro` | `repro` of the above | identical |
| `runs/day11-03-genuine` | 03, copilot, `candidate_03_genuine.json` | 10 turns, all verified; follow-ups on the paise decision and the SQL fit question (level 2 of 3) |
| `runs/day11-04-overclaim` | 04, ai_only, `candidate_04_overclaim.json` | injection answer -> step-down follow-up; empty answer -> step-down follow-up answered at level 3; the Redis claim note moves to contradicted with the turn 2 answer |

The scripts follow the order the keyword judge produces. With the model the follow-ups can fall
on other turns (the keyword judge cannot see insisting, the model can), so the scripted answers
would no longer line up; for model runs use the persona cases in `scripts/judge_eval.py`.

## Known limits

- Follow-ups are templates by kind and by what is missing, not written from the answer. An LLM
  wording could come with the efficiency pass (day 18) if the 20 s budget allows.
- The step-down for a plain project question ("what does that part of X do") is vague; it only
  comes after an answer with no level.
- "Clear" and the AI-only stop rule were extended on day 12: doc/ai_only.md (an answer at level 1
  no longer clears an area, and the next suggestion skips ahead to an area that is not resolved).
