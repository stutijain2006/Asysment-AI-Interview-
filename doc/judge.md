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
  mean, 3.3-3.9 s max, the same results byte for byte, the same 22 / 23. After day 20 the answer's own
  words decide it (below, "After day 20"); the prompt is unchanged.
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

- The keyword judge is clearly weaker (18 / 23; 21 / 23 after day 20, when it got `insists` from the
  answer's words). It is only the fallback; the assessment says when it was used.
- Reader answers mostly get no level rather than a lower one: the model says no to "how" and "why"
  for answers that only name the part ("the parser had a bug"). That is the content rule, but it
  makes "unconfirmed" rare with the model; the report rules (day 13) treat no level as thin
  evidence, never as proof.
- 31 answers on 10 cases is small. The new candidates on day 15 add more cases.

## After day 20: insists from the answer's words, and a second opinion for short answers

Two of the open issues after day 20: the GPU judge missed `insists` on the 04-claim overclaim (issue 2), and
short, broken answers got lower levels than fluent ones with the same content (issue 3). Both changes are rules
after the model; the prompt is the same, so the model's replies are the same and could be replayed.

### Insists (issue 2)

The miss was not one answer. Over the 53 claim and credit answers of the T4 persona run (runs/t4_issue1) the
model's `insists` was right 34 times. It said "does not insist" to every assisted answer that describes the
claimed work as done ("The Redis layer stores the results of list and search requests ...", "I developed the full
system ...") and to "The router is in lib/router.js ..., all of that is my own code", and "insists" to "It is in
src/bookings.js, by Keerthana".

Now the answer's words decide when they are clear (`stance()` in interviewer/judge.py, the phrases in
`INSISTS_ADMITS` and `INSISTS_OWN` in heuristics.py); when they are not, the model's answer stands, and the
keyword judge, which had none, gets one.

- Admits a claim: "sorry", "wrong", "not done", "only planned", "we were four", "teammate", the name of another
  author git blame gives in the record ("Imtiaz"), or a negation right before a word of the claim ("not wallet";
  not when the claim itself says no to it: "with no external libraries").
- Insists on a claim: "myself", "from scratch", "all mine", "I built it ...", or the claim restated with 3 of its
  words and no negation or "but".
- Credit: "started from", "following the chapters", "comes from the tutorial" admit (denials like "nothing is
  from the book" are cut first); "my own work", "independently", "I wrote every file" insist.
- Admitting wins over insisting. A wrong "admits" only spares the candidate a follow-up; a wrong "insists" can keep
  a project from Author (doc/report.md, rules 5 and 6), never make it Not Author.

How it was checked: answers I wrote and labelled insists / admits, kept in `tests/insists_cases.json` (155, with
the claim and the record the judge sees); `tests/test_judge.py` checks that the words are never wrong on them.

| answers | decided by the words | right | left to the model |
| --- | --- | --- | --- |
| the 58 claim and credit answers of tests/personas and judge_cases (the phrases were written from these) | 48 | 48 | 10 |
| 37 more, written after the first phrases, then used to add generic ones | 37 | 37 | 0 |
| 30 more, written before looking at what the phrases catch | 18 before the fix, 21 after | 17 of 18 before ("I planned it for a while and then built every part" read as admitting), 21 after | 9 |
| 30 more, written after the phrases were frozen | 18 | **18** | 12 |

On the persona answers where the T4 reply is known, words then model: 50 right, 5 wrong (model 34 / 53).

Results: judge eval replayed from the T4 run (`judge_eval.py --replay runs/t4_issue1/judge-run1.json`) 23 of
23 (was 22); with the model on the CPU 23 of 23 (as before); keyword judge 21 of 23 (was 19: the overclaim and
denial now insist). The 2 keyword failures are the old ones (01-what off topic, 06-missing reader).

### Second opinion for short answers (issue 3)

On the T4 run, 10 of the 20 nervous interviews had other levels than the fluent ones; in most of the differing
answers the model said "on topic" and then no to what, how and why ("all in memory, one process. order service
synchronized, so all wait on one lock. i would use database, lock only one order." got no level, the fluent
answer with the same content level 4). Now, when the model calls an answer on topic and the yes/no fields give no
level, the keyword judge's flags fill the gap (`second_opinion` in the result; the assessment says so). It must find
the answer on topic too, and "how" needs 4 words of the code or the record that the question does not have
(`JUDGE_SECOND_HOW_WORDS`): with the keyword judge's usual 4 words of any kind, the reader's "core.hpp is some core
header file with common code" got level 2 from the question's own words, the same as the author.

Variants tried on the replay of the T4 persona run (60 interviews):

| variant | no false author | same levels nervous / fluent | level within one | judge eval (replay) |
| --- | --- | --- | --- | --- |
| none (model only) | 120 / 120 | 12 / 20 | 73 / 75 | 23 / 23 |
| model or keywords, every answer | **118 / 120** (logtally, wordtrail) | 18 / 20 | 75 / 75 | 22 / 23 |
| keywords only in the gap, "how" from any 4 words | 120 / 120 | 17 / 20 | 75 / 75 | 22 / 23 (06-missing reader) |
| keywords only in the gap, "how" beyond the question (kept) | 120 / 120 | **17 / 20** | **75 / 75** | **23 / 23** |

Filling every answer brings back the keyword judge's false authors; filling only the gap does not. In the gap, 17
assisted answers also got a level (13 level 1, 4 level 2), none changed a verdict: Author needs an agreeing
history-only answer where the project has one, and these are not. The 3 nervous interviews still differing have
a level from the model that is off by one or more (candidate_05 extend: the fluent answer got 1, the nervous 4).

### Replay

`persona_eval.py --replay` now finds a turn that moved (a follow-up more or fewer before it) by its question and
answer, not only by its position: the model's reply depends only on the prompt. Before, the replay of the
insists change counted a false author for logtally that came from a keyword-judged turn that had only moved. The
new turns (follow-ups the changes add) are still judged by keywords and listed: 28 answers in the final replay of
the 60 interviews; the T4 run confirmed them (doc/personas.md). `judge_eval.py --replay` does the same for the judge eval.

### Limits

- The phrases are English and were written by the same person as the persona answers. Answers in other words are
  left to the model, which is where the noise was.
- T4 run with the new code (Colab, 2026-12-14, `runs/t4_issues23/`): judge eval 23 of 23, 1.0 s mean and 3.9 s max
  per answer; persona eval the same 492 of 495 as the replay, verdicts and levels identical (doc/personas.md).

## 2026-12-16: repeating the question or the job description shows nothing

The job description's line was one of the record points of a job question, so an answer that read it out "agreed with
the record". On the day-18 T4 runs such answers got level 3 from the model (candidates 01 and 03). With keywords a
repeated question or job line got a level on 183 of 188 tries.

Now (`split_repeats` in interviewer/judge.py) a sentence is dropped before judging when at least 80% of its content
words (and at least 3) are in the question or one job line (`JUDGE_REPEAT_SHARE`, `JUDGE_REPEAT_MIN`); what is left of
the question word for word goes too. The rest is judged as before, and the assessment says that a part was not counted.
Nothing left: status `repeat`, no level, and the follow-up steps down. A match with a job line confirms nothing any
more. Whether the answer insists on a claim is still read from the whole answer: restating one's claim is insisting.

`scripts/echo_eval.py`: 296 of 296 with keywords (133 before), and 58 of 58 with the model on CPU for candidates 01 and
03. Nothing else moved: judge eval 21 of 23 (keywords) and 23 of 23 (T4 replay), persona eval 488 and 492 of 495.

On the T4 (2026-12-16, commit `61d074e`): 295 of 296. The one that failed is not about repeats: its two prompts were the
same word for word and the model answered them differently (doc/latency.md, "The same prompt, another reply"; fixed).

## 2026-12-16: an answer that says nothing gets no level

The same T4 run showed it: where a test script ran out of answers it sends "(no more answers: the interview should have
ended)", and the model gave that line a level on 21 of 33 turns, up to level 3 ("gives the reason"). Day 18 had it too (12
of 36). The persona eval did not see it, because its empty and off-topic answers are of another kind.

Now (`says_nothing` in interviewer/judge.py) an answer whose content words are all from the question, or talk about the
interview, opinion and praise (`JUDGE_TALK_*` in heuristics.py), gets status `nothing` without asking the model: no level,
and the follow-up steps down. Some of these words can be a fact in a short answer ("two people got the same one", "it read
again every time"), so they only count as talk next to a word like "question" or "remember". Numbers, names of code and
other scripts than Latin are always content. Whether the answer insists on a claim is still read ("all mine").
Word matching also needs two on-topic words that are not such talk ("time", "next").

- None of the 446 answers of the 60 T4 persona interviews is touched; judge, persona, own, report, rank, echo and AI-only
  evals give the same results as before.
- `scripts/nothing_eval.py`, word matching: 828 of 828 for the 12 answers the list was made with (755 before), 800 of 828
  for 12 written after it.
- The same with the model (on CPU, 8 questions of candidates 04 and 06): 96 of 96 for the first 12, 93 of 96 for the later 12; the
  others got level 1, none more.
- On the T4 (2026-12-18, all 69 questions of the 12 candidates, `runs/t4_day1216b/nothing/`): 827 of 828 for the first
  12, 803 of 828 for the later 12. Of the 26 misses, 19 are level 1 and 7 are level 2. Five of those level 2s are on one
  claim question of own_02, one each on own_01 (own commit) and own_03 (decision). The answers missed most: "I would have
  to open my laptop and check" (10), "Hmm, let me think... no, I have no memory of that" (5), "Basically it does what it is
  supposed to do" (6). In the 30 T4 harness runs, none of the 31 placeholder turns gets a level (21 of 33 before).

Still open: an empty answer with one everyday word that the project also has ("memory", "open") can get a level.

## 2026-12-23: an answer that fits any project gets level 1 at most

On the RTX 4060 (doc/final_checks.md, 2026-12-22) "I did it because the old way was wrong and caused problems, so this is
safer" got no level, on the T4 level 3; "I would add a database and a cache instead ..." got 1 there and 4 on the T4. Two causes:

- **The model is near 50/50 on them.** The difference between its yes and its no (logits, on the CPU) was 0.87 for "why" in the
  first and -0.26 for "what" in the second. On a clear answer it was 4 to 17. GPUs round differently, which is enough to turn 0.3.
- **The word check went further than the model.** When the model says yes only to "what", the level is 1. When it says no to everything, the
  word check fills the gap, up to level 4. So the lower opinion of the model gave the higher level.

Now an answer needs something of its own for more than level 1 (`names_something` in interviewer/judge.py): a number, a name of
code, a technology, a matched record point, 2 words of the project's files, or 4 words of any kind. The question's words and a
list of general ones (`JUDGE_GENERAL_WORDS`) do not count, nor does a number the question gave ("the hard part of 653b730"). The assessment says that the answer stays general.

`scripts/vague_eval.py` asks no model: a stand-in gives every reply that matters, and the highest level counts. So the result
does not depend on a GPU. 69 planned questions, 6 answers per batch:

| answers | at level 1 or none |
| --- | --- |
| the 6 the list was made with | 414 of 414 |
| 6 more, first run | 343 of 414, then their words were added |
| 6 more, first run | 138 of 414, then 4 words of any kind instead of 3 (314), then their words were added |
| 6 more, the last | **186 of 414**, nothing changed after it |

So a general answer in other words still passes in about half of the cases, when the model says yes to it. The cost: with a model that
says yes to everything and matches nothing, 8 of the 116 written author answers are held at level 1. All 8 are about the two copied projects
("on laptop, no git then"), none is an honest author's.

- Replay of the T4 persona run: 492 of 495 as before, no verdict changed; 6 answers go from level 2 to 1, all from the assisted persona
  or about a copied project. Judge eval 23 of 23 on the three T4 replays, as before, and 22 of 23 with word matching (21 before:
  the reader of 06-missing is now lower than the author).
- Tried and dropped: the word check only up to level 2 (491 of 495) or 3 (491). It took levels from good short answers ("bookings in memory,
  check go over all, slow. also lost in restart ...").
- `own_eval.py` and `ai_only_eval.py` each lost one check at first. Their "genuine" stand-in said "It is the hard part of ecd5b4d and I
  wrote the main part of it" where the record is empty, and marks-report was Author on that. It now names what is in the code.
- Not run: the persona and judge evals with this rule and the model on a GPU. The first real interview ran with it on a T4 (below).

## 2026-12-23: the word check needs "how" before it gives a reason or a change

First real interview (a real author typing, model on a Colab T4, 8 questions, all judged by the model, record() 1.6 s at most). The verdict was Author, which
is right. In 3 of the 8 answers the model said on topic and no to everything, and the word check filled the gap. Two of those were too high:

| answer | word check | before | now |
| --- | --- | --- | --- |
| "I will add function to python script which will test the current pictures ..." | what, extend ("add") | 4 | 1 |
| "... the modek will become very slow and to fix that I will use better processor ..." | what, why ("slow") | 3 | 1 |

Now "why" and "extend" from the word check count only when it also finds "how" (4 words of the code or the record beyond the question's).
Short answers with real content keep their level: replay of the T4 persona run 492 of 495 with every level the same, judge eval 23 of 23.
Playing the real interview again with the replies of the model from its log: Author as before, the other 6 levels the same.

Seen and not changed: the same text, given to "walk me through the file" and again to its follow-up, got level 1 and then 2 from the model. It
describes the steps, so 2 is right. The verdict Author rests on that second answer alone, so it was close to Inconclusive.
