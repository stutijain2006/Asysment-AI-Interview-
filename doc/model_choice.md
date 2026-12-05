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

## T4 (Kaggle) - to do

In a Kaggle notebook with a T4 and internet on:

```
!CMAKE_ARGS="-DGGML_CUDA=on -DCMAKE_CUDA_ARCHITECTURES=75" pip install llama-cpp-python==0.3.38
!git clone <this repo> ai && cd ai && sh scripts/get_model.sh
!cd ai && python scripts/bench_llm.py models/Qwen3-4B-Q4_K_M.gguf --gpu-layers -1
!cd ai && curl -fL -o models/q7.gguf https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/resolve/13fb94bfda8c8cf22497dc57b78f391a9acb426a/qwen2.5-coder-7b-instruct-q4_k_m.gguf
!cd ai && python scripts/bench_llm.py models/q7.gguf --gpu-layers -1
!nvidia-smi --query-gpu=memory.used --format=csv
```

| Model | Load s | Prompt tok/s | Gen tok/s | s per call | VRAM |
| --- | --- | --- | --- | --- | --- |
| Qwen3-4B | | | | | |
| Qwen2.5-Coder-7B | | | | | |
