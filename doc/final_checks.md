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


## 2026-12-22: the image on a GPU

`scripts/gpu_docker_check.sh` on a friend's laptop: RTX 4060 Laptop (8 GB), driver 572.70, WSL2, Docker 29.10. Commit `4aa1b72`;
`interviewer/`, `main.py`, the Dockerfile and `requirements.txt` did not change between it and `50ceda0`. Results in `runs/gpu_docker/`.

- Built from nothing in 1,028 s, 12.8 GB. A container sees the GPU, and all 37 of 37 layers of the model go to it.
- 30 of 30 harness runs valid, no limit missed. The model wrote the brief and judged in all 30, except the end of one (below).
- `start` 37.5 to 52.7 s, `record` with the model 0.89 s on average and 1.55 s at most (the harness's times), peak VRAM 3,841 MiB,
  peak RAM about 1.4 GB (0.9 on the T4).
- `rank` twice, identical, and the same order as on the T4: 03, 01, 02, 04, 06, 05. Every project verdict of the 30 runs is the same as
  in the T4 run of 18 December.

**`start` is slower than on the T4 (at most 15.6 s).** The first model call of every container takes 39 to 50 s, the later ones about 1 to
4 s. The likely reason: the image has CUDA code for the T4 only (`CMAKE_CUDA_ARCHITECTURES=75`), so the driver has to compile
it for a newer card, and a new container starts without the compiled copy. A T4 should not need this. These times say nothing about the T4.

**"model used: 0 of 30" in `summary.txt` is wrong.** The script looked for "judge: llm" in the log, but the system writes "judge: model".
Fixed; on the same results it now says 29 of 30.

**The one run: a clock that jumped.** In `job-05` one judge call was logged as 19,800 s, exactly 5.5 hours, and the one before it as
-19,798 s. The harness measured 0.76 and 0.70 s. The laptop's clock was set back and forward by the difference between Indian time
and UTC (also in `ai-03-genuine`, without effect). The system measured with `time.time()`, believed the call was too slow for the 20 s
limit, and used word matching for the last 4 answers. The verdict and the ranking did not change. Now all times in `interviewer/` come from
`time.monotonic()`, which setting the clock does not move; the new test fails with the old code.

**Levels on another GPU.** 177 of 183 turns have the same level as on the T4 (6 differ). Two are answers in the injected and genuine scripts
of candidate_01, to the same question: no level here, 3 on the T4, which also makes these interviews one turn longer (the other 2 of the 6).
One is candidate_02's answer about more users: 1 here, 4 on the T4. The last is in `job-05`, after the switch to word matching. These answers are
vague ("the old way was wrong and caused problems, so this is safer"). The same machine repeats itself; another GPU can round differently.

**After the clock fix**, without a GPU: unit tests 315 (1 skipped), judge eval 23 of 23 with the model on the CPU, 21 with word matching as
before; own candidates 40 of 40, rank eval 14 of 14, report eval 30 of 30, AI-only eval 24 of 24, echo eval 296 of 296, bias swap 250 of 250,
persona eval 488 of 495 (T4 replay 492). The 30 runs through the image with the new code (no GPU, word matching): all valid, `start` at
most 2.3 s; ranking 03, 01, 06, 02, 04, 05 as before. Not run: the fix with a GPU, and the image on a T4.

## 2026-12-23: real resumes, and answers that fit any project

Changed: the resume reader (doc/claims.md, "Resume"), general answers get level 1 at most (doc/judge.md), a "how does it work" question for code
without functions (doc/plan.md). New: `scripts/vague_eval.py`, `scripts/make_candidate.py`.

- Without a GPU: unit tests 323 (1 skipped); own candidates 40 of 40, rank 14 of 14, report 30 of 30, AI-only 24 of 24, echo 296 of 296, nothing
  1,628 of 1,656 (word matching), bias swap 250 of 250, judge 22 of 23 (word matching) and 23 of 23 (T4 replays), personas 488 (word matching)
  and 492 (T4 replay) of 495. The plans of the 12 test candidates are the same as before.
- The image was built again, 30 runs through it without a GPU: all valid, `start` at most 1.6 s, every project verdict of the six ranking runs as before.
- The ranking of the samples changed: 03, 01, 06, **04, 02**, 05 (before, also with word matching: 02 above 04). The scripted answers of 02 to two job
  questions are the two general sentences; they gave 4 and 4, now 1 and 1. 02 goes from 1.4 to 0.5 points, 04 from 1.3 to 0.7.
- First real repository (a 59-line script and a notebook, 5 commits on one day): with the model on the CPU and answers written from the code, levels 1, 2,
  2, 2, 2 and 3 on six turns. Notebooks are not read as code, so claims about the training stay "unverifiable".
- First real interview on a Colab T4 (the author of that repository, typing): valid, `start` 7.2 s, record() at most 1.6 s, verdict Author. Two levels came out
  too high from the word check, fixed the same day (doc/judge.md); after the fix all checks above give the same numbers (328 unit tests, 1 skipped).
- Two more real interviews on the T4 (a friend in the author's place, once guessing and once with the code and an AI tool): both Author, which is
  wrong. Why, and what happens with the friend's own name on the resume: doc/real_interviews.md. New rule: a repository under another
  account than the resume's, with no commit of the candidate, is Not Author (doc/report.md, rule 2). All checks above give the same numbers with
  it (334 unit tests, 1 skipped). Not run: the new rule on a GPU; it does not use the model.
- Not run: the evals of this list with the model on a GPU. Levels in the T4 tables above are from before this change.
