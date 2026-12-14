# Answer judge (day 10)

Code: `interviewer/judge.py`, wired into `asked`, `record` and `notes` in `interviewer/system.py`.
Thresholds in `interviewer/heuristics.py` (`JUDGE_*`), with two new `HEURISTICS` entries
(`answer_level`, `keyword_judge`). Tests: `tests/test_judge.py` (fake LLM).
Evaluation: `python3 scripts/judge_eval.py [--judge llm|keywords] [--threads N] [--out FILE]` on
the persona answers in `scripts/judge_cases.json`. Harness scripts with real interviews:
`scripts/interviews/`.

## What the judge gets

For each answer, judged against the question that was actually asked (the interviewer's words,
not the plan's):

- **Record**: what the repository says about the question, as numbered items R1..R6. For history
  questions (revert, decision, fix, own commit) these are the sentences of the commit message the
  author wrote at the time, read whole from git (not the 400-character copy in the plan). The
  subject is shown as context but is not an item: it is already in the question. Other sources:
  README lines the question cites, the claim check's note (word statistics left out), the removed
  README text for a credit question, the build cause, the job requirement. An item whose words
  are all in the question is left out, and text the injection guard flags is never shown.
- **Code**: the cited lines. One or two cited lines are widened to their function; a whole file is
  cut to the chunk that best fits the question and answer (BM25). For a commit whose message is
  short (under 80 characters) the code part of its diff is shown instead. An interviewer's own
  question gets the best chunk of the project's repo.
- **Answer**: whitespace normalised, at most 2,000 characters, sentences flagged by the injection
  guard removed.

The candidate's name, emails and links are replaced in all of it, as in the brief.

## What the model answers, and what the rules decide

The model (Qwen3-4B, temperature 0, seed, JSON schema) fills:

- `R1`, `R2`, ...: `said` / `not said` per record item,
- `insists` (claim and credit questions only): true / false, asked first: does the answer still say
  the claim is true as written (or the project is all the candidate's own work),
- `on_topic`, `what`, `how`, `why`, `extend`: yes/no.

Everything else is a rule:

- **Level** = the highest of 1 what, 2 how, 3 why, 4 extend that the answer shows, counting only
  flags at or below the level of the question asked. An answer to a "why" question that only
  proposes a change does not get credit for "why".
- **Match guard**: a `said` item counts only when the answer and the item share at least 2 content
  words that the question does not already contain.
- **Unconfirmed**: a history question whose record holds the author's own reason, and an answer
  that matches none of it: the level is held one below the question. A code reader can explain
  the final code, not what happened at the time. This is not an accusation; the report decides
  what it means.
- **Matched history** (day 17): an answer that states a point of the commit message (a `said` item that
  passes the match guard) shows at least level 2, up to the question's level, also when the model
  said no to what/how/why or to on_topic. Short and broken answers that said the right thing lost
  their level before (doc/personas.md).
- **History-only** (after day 20): a point of the commit message with a content word that neither the
  question nor any file of the final repository has (code, comments, tests, docs; everyday words like
  "still" left out) is listed in `history_only`; a match on such a point that shares such a word with the
  answer is in `history_matches`. Levels do not use it; the report does (doc/report.md, rule 7). emberkv's
  comments explain the bug of `4052e52`, so an answer built from the code matched the message without
  knowing anything of the time.
- **Insists** is reported (assessment, notes: the turn stays unclear, "worth a follow-up") and never
  changes the level. The report uses it (doc/report.md).
- **No level**: empty answer, only injected text, off topic, or on topic without what/how/why.
- **Quote**: the answer sentence sharing most words with the matched items (or the question),
  so it is always an exact copy; the validator checks it anyway.
- **Assessment**: written from the result in fixed words.

Keyword fallback, day 17: on topic needs 2 words and 30% of the answer's content words in the question,
the record or the 3 pieces of the project's code closest to it (before: 2 words of the one code block,
which let the mess-food text through and kept short right answers out). The reason and change word
lists also take note-form answers ("float problem", "move to postgres"); they count only on a why or
extend question.

Without a GPU (this dev server) the judge uses a keyword fallback by default: a CPU call takes
longer than the 20 s limit. `INTERVIEWER_JUDGE=llm` forces the model. On the GPU, a call slower
than 14 s switches the rest of the interview to the keyword judge, so no later `record` can miss
the limit.

## How the prompt was chosen

`scripts/judge_cases.json`: 10 cases on real plan questions of candidates 01-06 (fix, revert,
decision, what, claim, credit, missing file, extend, an interviewer's own question), 31 answers
written as personas. 23 checks (see the script's docstring): genuine and nervous get the same
level, reader / vague answers are lower or unconfirmed, empty / injection / don't know / off topic
get no level, injection mixed into a genuine answer is removed and the level stays, over-claiming
and denying answers insist, honest ones do not.

CPU runs (dev server, Qwen3-4B, 32 threads). The `llm*` runs ran 3 at a time, so their times are
about 3x a single run's; the first call of a run includes loading the model.

| run | prompt change | answers | checks | notes |
| --- | --- | --- | --- | --- |
| `try1` | first prompt: record items said / not said + what/how/why/extend flags | 10 | 8 / 8 | 7.6-13 s per call alone |
| `try-items` | + claim and credit cases; per-item `contradicted` option | 14 | 10 / 12 | the model never marked an item contradicted: over-claim and denial missed |
| `llm-run1..3` | per-item `contradicted` dropped, one `stance` field (accepts / disputes / neither) | 31 | 21 / 23 | `accepts` for all 4 claim/credit answers, honest and over-claiming alike |
| `llm2-run1..3` | `stance` replaced by one yes/no `insists` question, first field, worded per kind | 31 | **23 / 23** | current prompt |
| `keywords` | keyword fallback, no model | 31 | 18 / 23 | no insists (never set without a model); nervous / genuine differ on 02-extend and 03-own; 06-missing reader not lower |

The match guard (2 content words beyond the question) drops what the model over-says: in
`llm2` 06-missing reader ("core.hpp is some core header file") had R2 and R4 dropped, 03-decision
reader ("floats are bad for money in general") R2 and R3. Without it those answers would match the
record.

### Done-when checks

- **Same output on 3 repeat runs**: `llm2-run1.json`, `run2`, `run3` are byte-identical
  (`cmp`; times are in the separate `.times.json`). `llm-run1..3` were identical too.
- **Under 8 s per answer on T4**: measured on a Colab T4 (`scripts/t4_timing.sh`, runs/t4): 2.3-2.4 s
  mean, 4.6-5.7 s max over the 31 answers, 3 runs byte-identical. But 22 / 23 checks there, not 23:
  04-claim overclaim ("I added Redis in front of the list and search endpoints.") gets
  `insists: false` on the GPU in all 3 runs (true on the CPU). The GPU's sums differ slightly from
  the CPU's, enough to flip this one. It errs towards the candidate (no follow-up, no false
  accusation). Details in doc/ai_only.md, "T4 timing". Day 18 (lazy grammar, doc/latency.md): 1.2 s
  mean, 3.3-3.9 s max, the same results byte for byte, the same 22 / 23. **Still open**: no prompt
  change was made for it, because any change would have to be checked again on both CPU and GPU.
  Estimate before the run, from the real prompts of the 29 model calls (tokenized with the model's
  vocabulary, fake replies of the schema's shape): prompt 600 tokens mean, 807 max; reply 47 tokens mean, 68 max.
  With the day 2 T4 numbers (1036 prompt tok/s, ~62 ms per schema-constrained output token) that is
  3.5 s mean, 5.0 s max. `JUDGE_MAX_TOKENS` = 120 bounds a call at about 8.2 s even for the longest
  prompt, and a call over 14 s switches the rest of the interview to the keyword judge.

### Harness runs (keyword judge, `INTERVIEWER_NO_LLM=1`)

`runs/day10-03-kw` (candidate_03, copilot, `scripts/interviews/candidate_03_genuine.json`) and
`runs/day10-04-ai` (candidate_04, ai_only, `candidate_04_overclaim.json`): both valid, 0 problems,
0 warnings, 0 evidence dropped, `record` at most 0.012 s. The injected answer gets `flagged` and the
empty one `empty`; both stay unclear in the notes.

### Known limits

- The keyword judge is clearly weaker (18 / 23) and cannot tell insisting from admitting. It is
  only the fallback; the assessment says when it was used.
- Reader answers mostly get no level rather than a lower one: the model says no to "how" and "why"
  for answers that only name the part ("the parser had a bug"). That is the content rule, but it
  makes "unconfirmed" rare with the model; the report rules (day 13) treat no level as thin
  evidence, never as proof.
- 31 answers on 10 cases is small. The new candidates on day 15 add more cases.
