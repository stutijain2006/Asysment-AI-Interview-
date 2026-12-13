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

On the T4 the GPU part of a call is small, so the same saving should take a bench call from 12.8 s
to about 5 s and a brief call from 7 to 14 s to a few seconds. **To be measured** (below).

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
and the 7B is twice the memory. After the sampling fix the 4B model's calls are expected far inside the
20 s limit, so a smaller model would trade quality for time that is not needed.

### 5. Memory map

`INTERVIEWER_MMAP=0` reads the model file into memory instead of mapping it. On CPU this lowers peak RAM
from 5,109 to 3,443 MB (with mmap the file pages and llama.cpp's repacked CPU copy of the weights are
both resident) and changes nothing else. On the T4 the weights go to VRAM, so the effect has to be
measured there; the default stays mmap until then. RAM is not a tight limit either way (30 GB).

## Other checks after the changes

- Unit tests: 248 pass, 1 skipped (the model test, which passes with `INTERVIEWER_MODEL_TESTS=1`).
- Keyword persona eval 481 of 492, own candidates 40 of 40, report eval 30 of 30, rank eval 14 of 14:
  the same as day 17.
- Harness without the model, all 6 sample candidates (AI-only genuine and injected, copilot demo), the
  6 own candidates (copilot demo), the 6 interviewed for one job and `rank`: all valid, no violations;
  peak RAM about 20 MB per process without the model; rank 0.10 s for 6 candidates.

## T4 run of day 18

`sh scripts/t4_timing.sh` on Colab (1x T4) writes `runs/t4/`: `bench.md` (5 settings), the judge eval
3 times plus once with the old sampling, the harness table `latency.md` (start, slowest call of each
method, violations, peak RAM, largest prompt and reply in tokens), `rank.md`, `vram.md` (peak VRAM of
each step) and the persona eval with the model (`personas.txt`).

Not run yet. The numbers go here.
