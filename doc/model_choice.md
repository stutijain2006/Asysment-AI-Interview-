# Model choice (day 2)

Runtime: llama.cpp through llama-cpp-python 0.3.38, GGUF Q4_K_M, temperature 0, seed 1234,
JSON output constrained by a schema.

Benchmark: `scripts/bench_llm.py`, one judge-sized prompt (code + history + question + answer,
372 prompt tokens), 3 runs each, max 256 output tokens.

## CPU (dev server, Xeon E5-2630 v3, 16 threads, no GPU)

| Model (Q4_K_M) | File size | Load s | Prompt tok/s | Gen tok/s | s per call | Peak RAM | Same output x3 | Level given |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Qwen2.5-Coder-3B-Instruct | 2.1 GB | 2.9 | 96 | 11.5 | ~31 | 3.7 GB | yes | 4 (key points: "1","2","3","4") |
| Qwen3-4B (no_think) | 2.5 GB | 4.1 | 34 | 8.6 | ~43 | 5.4 GB | yes | 3, three real key points |
| Qwen2.5-Coder-7B-Instruct | 4.7 GB | 17.3 | 34 | 5.3 | ~37 | 8.1 GB | yes | 1, missed the OrderedDict/revert part |

The sample answer is a short, informal answer from someone who clearly wrote the code (explains
why the check moved, why OrderedDict was reverted, knows the O(n) cost). Expected level: 3.

- The 3B coder model over-scored and filled the key points with junk.
- The 7B coder model under-scored a genuine but informal answer. That is the costly mistake
  (false accusation of a real author), and it is also the biggest and slowest.
- Qwen3-4B got it right and is small enough to leave lots of VRAM free on the T4.

**Choice for now: Qwen3-4B Q4_K_M** (`Qwen/Qwen3-4B-GGUF`, revision
`bc640142c66e1fdd12af0bd68f40445458f3869b`, sha256 `7485fe6f...fdf5`).
Fallback: Qwen2.5-Coder-7B Q4_K_M. One prompt is not a real evaluation, so re-check on day 10
when the judge prompt and persona answers exist.

CPU is only for development. These times would break the 20 s limit, the T4 numbers are what matter.

## T4 (Google Colab, 1x T4, all layers on GPU)

Colab with a T4 runtime. llama-cpp-python built there with
`CMAKE_ARGS="-DGGML_CUDA=on -DCMAKE_CUDA_ARCHITECTURES=75"` (takes ~50 min on Colab's CPUs).
Then `sh scripts/get_model.sh` and
`CUDA_VISIBLE_DEVICES=0 python scripts/bench_llm.py MODEL --gpu-layers -1`, with
`nvidia-smi -lms 500` running alongside for peak VRAM.

| Model | Load s | Prompt tok/s | Gen tok/s | Output tokens | s per call | Peak VRAM | Peak RAM | Same x3 | Level |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Qwen3-4B | 2.2 | 1036 | 55.3 | ~200 | 12.8 | 4.2 GB | 2.7 GB | yes | 3 |
| Qwen2.5-Coder-7B | 21.7 | 806 | 45.1 | ~104 | 7.4 | 5.3 GB | 4.8 GB | yes | 1 |

- Both fit easily: 4-5 GB of the 16 GB VRAM.
- The levels and key points are the same as on CPU, so the quality result holds on the GPU.
- **Choice confirmed: Qwen3-4B.** The 7B is faster per call only because it wrote half as many
  tokens, and it again under-scored the genuine author.

### Problem found: time per call is mostly not the GPU

From the counters, the GPU work for Qwen3-4B is about 0.4 s (prompt) + 3.6 s (200 tokens) = ~4 s,
but a call takes 12.8 s. The 7B shows the same gap: ~2.8 s of GPU work, 7.4 s per call.
Both come out to about 44 ms extra per output token, so the cost is per token on the CPU side,
most likely the JSON-schema grammar being checked against the whole ~151k-token vocabulary
(both models share the Qwen vocabulary), plus llama-cpp-python's Python sampling loop.

12.8 s is inside the 20 s limit but too close (target for `record` is under 8 s, and real
prompts will be longer). To do when the judge is built (day 10) and in the efficiency pass (day 18):

- keep judge output short (short key point strings, one-sentence assessment, cap lengths in the schema)
- try a cheaper sampling path (greedy pick first, grammar check only that token) and measure
- re-run this benchmark after each change

Day 18: the cheaper sampling path is built (`llm.LazyGrammar`): the same replies, about 48 ms less per
output token. On the T4 the bench call went from 14.0 s to 4.3 s. Context 8192 -> 6144, model file read
instead of mapped (909 MB of RAM instead of 2,744). See `doc/latency.md`.
