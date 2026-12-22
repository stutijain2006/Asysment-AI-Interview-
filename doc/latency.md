# Latency and memory (day 18)

Limits on the evaluation box (1x T4 16 GB, 30 GB RAM): `start` at most 10 min, every other call at
most 20 s, `rank` at most 10 min. Only the brief (in `start`) and the answer judge (in `record`) call
the model; everything else is rules and takes well under a second.

Code: `interviewer/llm.py` (context, lazy grammar, `use_mmap`, token counts), `interviewer/judge.py`
(code line cut), `interviewer/heuristics.py` (`model_limits`). Scripts: `scripts/bench_llm.py`
(new flags `--ctx`, `--plain-grammar`, `--no-mmap`; VRAM from nvidia-smi), `scripts/latency_table.py`
(peak RAM and token columns), `scripts/t4_timing.sh` (the whole T4 run). Test: `tests/test_llm.py`
(loads the model, so only with `INTERVIEWER_MODEL_TESTS=1`).

New in the logs (stderr): every model call gives its tokens as `prompt+output`, and `start` and
`report` give the process's peak RAM, e.g.
`judge turn 2: llm, level 2, ..., 6.9 s, tokens 529+40` and `start: 31.0 s, ..., peak RAM 2710 MB`.

## Before day 18 (T4, runs of day 2 and day 12)

- Bench prompt (372 tokens in, ~200 out): 12.8 s a call, of which about 4 s is GPU work
  (`doc/model_choice.md`). The rest is about 44 ms per output token on the CPU side.
- Harness, 18 runs (6 candidates, AI-only genuine and injected, copilot demo): `start` 17 to 33 s, of
  which the brief's 2 or 3 model calls take 6 to 14 s each; slowest `record` 5.0 s; judge eval 2.4 s
  mean, 5.1 s max per answer; peak VRAM 4,279 MiB; no limit missed.

So nothing was over a limit, but most of every model call was spent outside the GPU.

## What changed

### 1. Grammar sampling (the 44 ms per token)

llama-cpp-python applies the JSON-schema grammar to all ~151k tokens of the vocabulary before it
picks each output token. With greedy decoding that is not needed: if the single best token is allowed
by the grammar, it is also the best allowed token. `llm.LazyGrammar` (a sampler in the llama.cpp
chain: penalties, lazy grammar, greedy) checks the best token first and runs the grammar over the
whole vocabulary only when that token is not allowed. llama.cpp's own command-line sampler does the
same. The day 2 notes had planned exactly this ("greedy pick first, grammar check only that token").

It must not change a single reply, because the levels were tuned on the old outputs. Checked on CPU:

| check | result |
| --- | --- |
| 8 recorded prompts (6 judge, 2 brief), old vs new sampling | the same 8 replies, token for token |
| bench prompt (`bench_llm.py`), 4 settings against the old one | the same reply each time |
| judge eval, 31 answers (`judge_eval.py --judge llm`), old vs new | result files byte-identical; 23 of 23 checks pass both ways |
| `tests/test_llm.py` | same reply; full grammar pass on 10 of 29 steps |

In real judge calls the full pass is needed on only 3 or 4 of 34 to 57 steps (the start of the JSON
object and the field names), in the brief on 7 of about 150.

Time on CPU (dev server, 16 threads, shared with other users' jobs, so only roughly comparable):

| what | old sampling | lazy grammar |
| --- | --- | --- |
| bench prompt, 196 tokens out | 37.2 s | 27.7 s (48 ms a token less) |
| 2 brief calls (421 and 426 tokens in, 141 and 152 out) | 27.0, 26.8 s | 21.7, 21.6 s |
| 6 judge calls (507 to 1,071 in, 33 to 56 out) | 9.2 to 23.7 s | 7.5 to 21.4 s |
| judge eval, 29 model calls (1,388 tokens out) | 285 s | 254 s (23 ms a token less, machine under load) |

On the T4 the GPU part of a call is small, so the saving matters much more there: a bench call went
from 14.0 s to 4.3 s, a judge answer from 2.3 s to 1.2 s on average (T4 run below).

`INTERVIEWER_LAZY_GRAMMAR=0` switches back to the old sampling. If the sampler cannot be built (another
llama-cpp-python version; ours is pinned to 0.3.38), the old sampling is used and the log says so.

### 2. Prompt length and context size

Every prompt of 30 persona interviews (10 candidates x fluent, assisted, injected; the model replaced
by a recorder, the prompts tokenized with the Qwen3 vocabulary):

| call | calls | prompt tokens min | median | p95 | max | output cap |
| --- | --- | --- | --- | --- | --- | --- |
| brief (`start`) | 81 | 264 | 404 | 540 | 578 | 110 per sentence, 550 |
| judge (`record`) | 215 | 458 | 617 | 1,049 | 1,142 | 120 |

The judge replies were 26 to 72 tokens (judge eval). The context was 8192 tokens, 7 times the longest
prompt. What the judge's caps allow at most (6 record items of 240 characters, 40 code lines, the first
2,000 characters of the answer, a system prompt of 349 tokens): code in the sample repos tokenizes at
3.2 characters a token (the 40 longest lines of all 21 repos are 1,400 tokens), so about 4,000 tokens;
dense minified code at 2 characters a token, about 5,500. One thing was not capped: the length of a
code line. A minified file has lines of thousands of characters, and one would fill the context alone.
Code lines shown to the judge are now cut at 200 characters (`JUDGE_CODE_CHARS`); no line in the 21
sample and own repos is longer than 153, so no prompt of ours changed.

**Context: 6144** (`INTERVIEWER_CONTEXT` overrides). The KV cache of Qwen3-4B is 144 MiB per 1024
tokens (36 layers x 8 KV heads x 128 x 2 x f16), so this is 0.3 GB less than 8192. Measured on CPU,
where the cache is in RAM: peak RAM 5,400 MB at 8192, 5,109 at 6144, 4,821 at 4096, and the same reply
in all three. 4096 would fit every prompt we have seen but not the worst case the caps allow; memory is
not the tight limit here (4.3 of 16 GB of VRAM were used), so the margin is worth more. A prompt that
still does not fit makes llama-cpp-python raise, and the judge falls back to the keyword judge for that
answer, the brief to its template, as for any failed call.

### 3. Prompt caching

llama-cpp-python keeps the KV cache of the previous call and evaluates only the tokens after the
common prefix. The judge's system prompt is the same for all questions except claim and credit
questions (they add the `insists` field), so consecutive judge calls share it. Measured with the
llama.cpp counters on 3 judge prompts in a row: 710 tokens evaluated for the first, then 259 of 580 and
355 of 676 (321 tokens reused each time). Nothing to add; moving the `insists` text to the end would
reuse about 60 more tokens on some calls (well under 0.1 s on the T4) and would change the prompt the
levels were checked with, so it was left.

### 4. Model size

Kept Qwen3-4B Q4_K_M. The 3B and 7B coder models were worse judges on day 2 (over- and under-scoring)
and the 7B is twice the memory. After the sampling fix the 4B model's judge calls take at most 3.9 s on
the T4, far inside the 20 s limit, so a smaller model would trade quality for time that is not needed.

### 5. Memory map

llama.cpp maps the model file by default. With all layers on the GPU the weights are copied to VRAM,
but the mapped file stays resident: on the T4 the process held 2,744 MB of RAM with the map and 909 MB
without it, with the same VRAM (3,829 MiB), the same load time (1.4 s), the same reply and the same
speed (4.3 to 4.8 s a call both ways). On CPU: 5,109 MB with the map, 3,443 without it (the file pages
and llama.cpp's repacked copy of the weights are both resident). **Since the T4 run the file is read,
not mapped** (`INTERVIEWER_MMAP=1` maps it again). RAM is not a tight limit (30 GB), but there is no
reason to hold 1.8 GB more. The harness runs below were made with the map, before this change.

## Other checks after the changes

- Unit tests: 248 pass, 1 skipped (the model test, which passes with `INTERVIEWER_MODEL_TESTS=1`).
- Keyword persona eval 481 of 492, own candidates 40 of 40, report eval 30 of 30, rank eval 14 of 14:
  the same as day 17.
- Harness without the model, all 6 sample candidates (AI-only genuine and injected, copilot demo), the
  6 own candidates (copilot demo), the 6 interviewed for one job and `rank`: all valid, no violations;
  peak RAM about 20 MB per process without the model; rank 0.10 s for 6 candidates.

## T4 run of day 18

Colab, Tesla T4 (15,360 MiB), Python 3.13, the CUDA wheel of llama-cpp-python 0.3.38, 2026-12-13.
`sh scripts/t4_timing.sh`, results in `runs/t4/` (`bench.md`, `latency.md`, `vram.md`, `rank.md`,
`personas.txt`, the judge eval files). The day 12 run is kept in `runs/t4_day12/`.

### Bench (the day 2 prompt, 372 tokens in, about 200 out, 3 runs each)

| settings | context | grammar | model file | s per call | gen tok/s | peak RAM MB | VRAM MiB | reply |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| before day 18 | 8192 | plain | mapped | 14.39, 13.92, 14.04 | 48.0 | 2,744 | 4,246 | - |
| lazy grammar only | 8192 | lazy | mapped | 4.48, 4.25, 4.22 | 61.8 | 2,744 | 4,246 | same |
| context 6144 | 6144 | lazy | mapped | 4.51, 4.30, 4.29 | 60.8 | 2,744 | 3,826 | same |
| context 4096 | 4096 | lazy | mapped | 4.69, 4.26, 4.35 | 59.4 | 2,744 | 3,430 | same |
| **now** | 6144 | lazy | read | 4.77, 4.34, 4.44 | 57.9 | **909** | 3,826 | same |

- The lazy grammar takes a call from 14.0 s to 4.3 s (3.3 times faster): about 48 ms less per output
  token, as on CPU. What is left is mostly the GPU's own work.
- Context: 420 MiB of VRAM less from 8192 to 6144, 396 more from 6144 to 4096, as computed (144 MiB per
  1024 tokens). Speed does not change with it.
- Every setting gives the same reply 3 times out of 3, and the same reply as before day 18.

### Judge eval (31 answers)

| run | checks | mean s per answer | max s |
| --- | --- | --- | --- |
| lazy grammar, 3 runs | 22 / 23 each, byte-identical | 1.2 | 3.9, 3.4, 3.3 |
| old sampling, once | 22 / 23, byte-identical to the lazy runs | 2.3 | 4.5 |
| day 12 (old sampling, older prompt) | 22 / 23 | 2.3-2.4 | 4.6-5.7 |

The failing check is the one known since day 12 (doc/judge.md): on the GPU the model gives
`insists: false` for the 04-claim overclaim answer, on CPU `true`. It is the same with both
samplings, so it comes from the GPU's arithmetic, not from day 18. After day 20 the answer's words decide
`insists` when they are clear (doc/judge.md).

### Harness (30 runs with the model in brief and judge)

6 sample candidates in AI-only mode (genuine and injected scripts) and copilot mode (demo script), the 6
own candidates in copilot mode, and the 6 sample candidates again for one job description before `rank`.

| | day 12 (18 runs) | day 18 (30 runs) |
| --- | --- | --- |
| valid | 18 / 18 | 30 / 30 |
| limit violations | 0 | 0 |
| `start` | 16.7 to 32.9 s | 5.5 to 13.0 s |
| one brief call | 6.4 to 13.6 s | 1.3 to 5.5 s (the first includes loading the model, 1.4 s) |
| slowest `record` | 5.00 s | 2.11 s |
| other calls (`suggest`, `asked`, `notes`, `report`) | at most 0.03 s | at most 0.03 s |
| `rank`, 6 candidates | - | 0.10 s |
| largest prompt / reply | - | 1,187 / 236 tokens (context 6144) |
| peak RAM of the process | - | 2,744 to 2,747 MB (model file mapped) |
| peak VRAM, whole GPU | 4,279 MiB | 3,861 MiB |

Every run is far inside the limits: `start` uses about 2% of its 10 minutes at most, `record` at most 11% of
its 20 s. The per-run table is `runs/t4/latency.md`.

### Persona eval with the model (60 interviews, every judged answer on the GPU)

478 of 492 checks pass; `record` 1.11 s mean, 2.90 s max; peak RAM 2.8 GB.

| check | fluent | nervous | assisted | injected | off_topic | empty | all |
| --- | --- | --- | --- | --- | --- | --- | --- |
| verdict | 20/20 | 20/20 | 18/20 | 20/20 | 20/20 | 20/20 | 118/120 |
| no false accusation | 20/20 | 20/20 | 20/20 | 20/20 | 20/20 | 20/20 | 120/120 |
| no false author | 20/20 | 20/20 | 18/20 | 20/20 | 20/20 | 20/20 | 118/120 |
| no level | - | - | - | - | 10/10 | 10/10 | 20/20 |
| level within one | 24/24 | 22/24 | - | 24/24 | - | - | 70/72 |
| same verdicts as fluent | - | 10/10 | - | 10/10 | - | - | 20/20 |
| same levels as fluent | - | 2/10 | - | 10/10 | - | - | 12/20 |

The same 14 failures as the CPU run of day 17 (doc/personas.md) except two that swap places: on the T4
candidate_06's nervous levels now match the fluent ones, and candidate_02's nervous answer to the design
question gets no level (CPU: 4), which also fails "level within one" there. The assisted persona is
still taken for the author of Campus Eats and emberkv. A GPU run takes 1.1 s per answer where the CPU
took 51 s, so the whole model persona eval now takes about 9 minutes on the T4.

### What day 18 changed, in short

| | before | after |
| --- | --- | --- |
| judge call (T4) | 2.3 s mean, 4.5 s max | 1.2 s mean, 3.9 s max |
| `start` (T4) | 17 to 33 s | 5.5 to 13 s |
| VRAM | 4,279 MiB | 3,861 MiB |
| RAM | 2,744 MB | 909 MB (bench; file read, not mapped) |
| replies | | the same, on CPU and T4 |

## Per candidate (the 30 T4 runs of 2026-12-16)

`sh scripts/t4_timing.sh` natively on a Colab T4, commit `61d074e`, with the settings that are handed in. Slowest call
over the runs of each candidate, with the limit of the problem statement:

| candidate | runs | `start` (600 s) | `suggest` | `asked` | `record` (20 s) | `notes` | `report` | peak RAM MB |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| candidate_01 | 4 | 9.9 | 0.00 | 0.00 | 1.42 | 0.00 | 0.01 | 915 |
| candidate_02 | 4 | 14.2 | 0.00 | 0.00 | 2.16 | 0.00 | 0.02 | 942 |
| candidate_03 | 4 | 8.7 | 0.00 | 0.00 | 1.73 | 0.00 | 0.01 | 917 |
| candidate_04 | 4 | 12.1 | 0.00 | 0.01 | 1.48 | 0.00 | 0.02 | 920 |
| candidate_05 | 4 | 13.2 | 0.00 | 0.00 | 2.05 | 0.00 | 0.00 | 922 |
| candidate_06 | 4 | 12.9 | 0.00 | 0.00 | 2.06 | 0.00 | 0.02 | 944 |
| own_01 | 1 | 11.7 | 0.00 | 0.00 | 1.74 | 0.00 | 0.01 | 917 |
| own_02 | 1 | 11.0 | 0.00 | 0.00 | 1.76 | 0.00 | 0.02 | 914 |
| own_03 | 1 | 10.1 | 0.00 | 0.00 | 1.45 | 0.00 | 0.02 | 910 |
| own_04 | 1 | 10.0 | 0.00 | 0.00 | 1.30 | 0.00 | 0.02 | 907 |
| own_04_clean | 1 | 5.9 | 0.00 | 0.00 | 1.28 | 0.00 | 0.01 | 907 |
| own_05 | 1 | 5.8 | 0.00 | 0.00 | 1.58 | 0.00 | 0.00 | 910 |

Seconds, except the RAM. All 30 valid, no limit missed. Ranking 6 candidates took 0.11 s; peak VRAM 3,861 MiB. The same
run on day 18: `start` at most 13.0 s, `record` 2.11 s. Peak RAM went from 2.7 to 0.9 GB because the model file is now read, not mapped.

### The same prompt, another reply (2026-12-16)

The echo eval on this T4 asks some prompts twice in a row, word for word the same. 3 of 205 such pairs got another
reply, and one another level (own_05, 3 and then 2), at temperature 0. llama-cpp-python evaluates only what comes after
the part a prompt shares with the previous call ("3. Prompt caching" above), so the second call evaluates one token
where the first evaluated hundreds, and on a GPU that can round differently. On the CPU the numbers are equal to the
last bit. A whole interview repeats exactly either way (the same calls in the same order), but the level of an answer
could depend on the question before it. `LLM.chat` now forgets the previous call first. The cost should be about 0.15 s
a call on the T4 (the first of each pair took 1.03 s on average, the second 0.88 s); to be confirmed there.

### The same run after the two fixes (2026-12-18)

Commit `4aa1b72`, the same Colab T4 and script (`runs/t4_day1216b/`). Slowest call over the runs of each candidate:

| candidate | runs | `start` (600 s) | `record` (20 s) | peak RAM MB |
| --- | --- | --- | --- | --- |
| candidate_01 | 4 | 9.7 | 1.47 | 925 |
| candidate_02 | 4 | 15.6 | 2.22 | 917 |
| candidate_03 | 4 | 9.1 | 2.15 | 917 |
| candidate_04 | 4 | 13.0 | 1.54 | 916 |
| candidate_05 | 4 | 14.5 | 2.19 | 920 |
| candidate_06 | 4 | 14.1 | 2.37 | 919 |
| own_01 | 1 | 13.5 | 0.02 | 914 |
| own_02 | 1 | 12.1 | 0.01 | 910 |
| own_03 | 1 | 10.9 | 0.01 | 910 |
| own_04 | 1 | 11.1 | 0.01 | 905 |
| own_04_clean | 1 | 5.8 | 0.01 | 898 |
| own_05 | 1 | 5.8 | 0.01 | 898 |

`suggest`, `asked`, `notes` and `report` at most 0.04 s. All 30 valid, no limit missed; peak VRAM 3,853 MiB. The own
candidates' runs only answer with placeholders, which now get no level without a model call, so `record` is 0.01 s. A
judge call with the model now takes 1.58 s on average in these runs (1.30 s before), so starting each call fresh costs
about 0.3 s, a little more than the 0.15 s expected. The persona eval: `record` 1.33 s mean, 3.04 s max (1.11 and 2.89).

### The image on another GPU (2026-12-22)

The Docker image on an RTX 4060 laptop: `start` 37.5 to 52.7 s, a judge call 0.89 s on average, 30 of 30 runs valid. `start` is slow there
because of the first model call, most likely the driver compiling the T4 code for a newer card (doc/final_checks.md). The T4 numbers above
stay the ones that count. The run also showed that times must not come from `time.time()`: the laptop's clock jumped by 5.5 hours during a
judge call and switched that interview to word matching. `interviewer/` now uses `time.monotonic()`.
