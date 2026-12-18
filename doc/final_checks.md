# Final checks (day 20)

Everything below was run on commit `a5fb7ac`, from a fresh clone of the repository (not the working
folder), on 2026-12-13.

## What a clone contains

- 283 tracked files. No model files, wheels, run outputs or secrets; the only PDFs are the candidates'
  resumes. Neither the problem statement nor the working plan is in any commit (`git log --all`).
- Unit tests in the clone: 264, all pass (1 skipped: the model test, which needs
  `INTERVIEWER_MODEL_TESTS=1`). Own candidates 40 of 40, rank eval 14 of 14.

## Docker

`docker build -t submission .` in the clone: done in 16 minutes, most of it writing the 12.8 GB
image. The llama-cpp-python CUDA build stage came from the cache, because `requirements.txt` has not
changed since it was built. The image holds the model (checked by sha256 at build time), the pinned
packages, `interviewer/` and `main.py`, and nothing else (`.dockerignore`): no tests, no scout, no
candidates.

Runs through the image with the harness (`--docker-image submission`, so `--network none`):

| runs | result |
| --- | --- |
| 6 sample candidates, copilot mode, demo script | 6 valid |
| 6 sample candidates, AI-only, genuine and injected scripts | 12 valid, all ended on their own |
| 6 sample candidates, AI-only, one job description (`ranking/`) | 6 valid |
| 6 own candidates, copilot mode | 6 valid |
| `rank` over the 6 one-job runs, twice | identical rankings: 03, 01, 06, 04, 02, 05 |

0 time limit violations in 30 interviews; `start` at most 1.1 s, `rank` 0.001 s inside the system.

**What these runs do not show.** The dev server has no GPU, so the container ran without
`--gpus`: llama.cpp could not load (`libcuda.so.1` missing), and the brief fell back to its templates
and the judge to keywords, as designed. That fallback is what was tested here. The model in the
container on a T4 was not run: Colab and Kaggle cannot run Docker. The same code, model, llama-cpp-
python version and settings were run natively on a Colab T4 on day 18 (doc/latency.md: 30 harness
runs valid, `start` 5.5 to 13 s, `record` at most 2.1 s, 3.9 GB of VRAM). The image's CUDA 12.4
runtime needs an NVIDIA driver of the 525 series or newer on the host.

## Ranking on the same job

03 and 01 first (Author, highest job fit), 05 last (Not Author of SprintBoard), as on day 14. One
change since then (doc/ranking.md): 04 now stands above 02. The ranking rules did not change
(`ranker.py` is as on day 14). 04's job fit went from 1.70 to 1.90 because its interview now gives
Programming level 2; the plan and the judge changed on days 15 to 17. 02 is still at 1.80. The model
was not used in these runs, so the levels are the keyword judge's.

After these checks (doc/personas.md, "After day 20") 02 and 04 swapped back: both have 1.50 points, and 02
now wins the tie on skill levels (sum 8 to 7), because its new question about its own Campus Eats commit gives
ownership level 2. The runs above were not repeated through the Docker image for that change.

## After the post-day-20 fixes (issues 1-4)

Run again on commit `23e9f1d` (the issue 4 code), from a fresh clone, on 2026-12-14.

- 285 tracked files; neither the problem statement nor the working plan in any commit. Unit tests 286, all pass
  (1 skipped, the model test); own candidates 40 of 40, rank eval 14 of 14.
- `docker build -t submission .`: 4 s. Only the `interviewer/` and `main.py` layers were new; `requirements.txt` and
  the model are unchanged, so everything else came from the cache. Image 12.8 GB as before.
- Through the image (`--docker-image submission`, no GPU, so the keyword judge and the template brief, as on day 20):
  the same 30 runs (6 copilot, 12 AI-only, 6 for one job, 6 own candidates): all without problems, the 12 AI-only
  ones ended on their own; `start` at most 1.3 s, `record` 0.02 s. `rank` twice: identical, the same order as on
  day 20 (03, 01, 06, 04, 02, 05). candidate_02 now has 4 contradicted claims (the order lifecycle, issue 4), -0.40
  instead of -0.30; it stays fifth.
- With the model: the T4 runs of each fix (`runs/t4_issue1`, `runs/t4_issues23`, `runs/t4_issue4`: persona eval and
  judge eval, natively on Colab, doc/personas.md). The full `t4_timing.sh` was last run on day 18.

## 2026-12-16: after the web page, the repeat rule and the disagreeing answers

Run in the working folder, before a commit.

- Unit tests 297, all pass (1 skipped). Echo eval 296 of 296, judge eval 21 of 23 (T4 replay 23), own candidates 40 of
  40, rank eval 14 of 14, report eval 30 of 30, AI-only eval 24 of 24, persona eval 488 of 495 (T4 replay 492).
- The image was built again (only our code changed) and the same 30 runs went through it, without a GPU: all valid, no
  warnings; `start` at most 1.8 s, `record` 0.02 s; `rank` twice, identical: 03, 01, 06, 02, 04, 05.
- 02 and 04 changed places. The saved answer of 04 to the storing data question starts with the job description's own
  line, which gave level 4 before and no longer counts; its job fit is 1.80 instead of 1.90.
- Not run: the new rules with the model on a T4, and the image on any GPU.

## 2026-12-16, later: the T4 run and what it changed

- **T4 run** (Colab, commit `61d074e`, `runs/t4_day1216/`): the first full `t4_timing.sh` since day 18. 30 of 30 harness runs
  valid with the model, no limit missed (doc/latency.md); judge eval 23 of 23 four times, identical; persona eval 492 of
  495, no false author and no false accusation; echo eval 295 of 296. `rank`: 03, 01, 04, 02, 06, 05.
- Two findings, both fixed (doc/judge.md, doc/latency.md): a contentless line could get a level, and the same prompt could
  get another reply depending on the call before it.
- After the fixes, without a GPU: unit tests 300 (1 skipped), all evals as before, the image built again and the 30 runs
  through it valid; `rank` twice, identical. None of the 52 placeholder answers in them gets a level.
- Not run: the two fixes on a T4, and the image on any GPU.

## 2026-12-18: the two fixes on a T4

- **T4 run** (Colab, commit `4aa1b72`, `runs/t4_day1216b/`): 30 of 30 harness runs valid with the model, no limit missed
  (doc/latency.md); judge eval 23 of 23 four times, identical; persona eval 492 of 495 as before; echo eval 296 of 296
  (295 before). `rank`: 03, 01, 02, 04, 06, 05.
- None of the 31 "(no more answers ...)" turns in the 30 runs gets a level now (21 of 33 before). That is why 04 lost its
  Design reasoning 3 and fell below 02 (0.50 points, was 1.20).
- Answers that say nothing, with the model (`scripts/nothing_eval.py --judge llm`, 69 questions): 1630 of 1656. The 12
  answers the word list was made with: 827 of 828. The 12 written after it: 803 of 828. 19 of the 26 misses are level 1,
  7 are level 2, all from the model (doc/judge.md).
- Not run: the image on any GPU (sent to a machine with an NVIDIA GPU, `scripts/gpu_docker_check.sh`).

