# Notes

One file per part of the system, in the order it was built. Each says which code it is about, how
it was tested and what the measurements were. Every threshold named here is also in
`interviewer/heuristics.py` (`HEURISTICS`, with its source) or, for the bonus, `scout/rules.py`.

| file | what |
| --- | --- |
| [model_choice.md](model_choice.md) | the local model (Qwen3-4B Q4_K_M) and why; CPU and T4 benches (day 2) |
| [forensics.md](forensics.md) | reading a repository: identities, lines, timing, bulk commits (day 3) |
| [history_signals.md](history_signals.md) | removed credit, late commits, text aimed at automated readers (day 4) |
| [build_analysis.md](build_analysis.md) | why a build failed: code, environment or packaging (day 5) |
| [claims.md](claims.md) | the resume: projects, claims and how each is checked (day 6) |
| [relevance.md](relevance.md) | code index, the job's requirements, how relevant each project is (day 7) |
| [brief.md](brief.md) | the interviewer brief and the evidence validator (day 8) |
| [plan.md](plan.md) | the question bank and the interview plan (day 9, fixes of day 17) |
| [judge.md](judge.md) | judging an answer: levels, matches, the keyword fallback (day 10) |
| [interview.md](interview.md) | the interview state: follow-ups, moving on, ending (day 11) |
| [ai_only.md](ai_only.md) | AI-only mode, injected answers, the first T4 run (day 12) |
| [report.md](report.md) | the final report and its verdict rules (day 13) |
| [ranking.md](ranking.md) | ranking candidates for one job (day 14) |
| [own_candidates.md](own_candidates.md) | our own test candidates, built to break the thresholds (day 15) |
| [personas.md](personas.md) | persona answers, bias swap, the fixes of day 17 and after day 20 (days 16-17, then after day 20) |
| [latency.md](latency.md) | time and memory on CPU and T4; what day 18 changed (day 18) |
| [scout.md](scout.md) | the bonus: vague JD check and candidate search on GitHub (day 19) |
| [final_checks.md](final_checks.md) | a clean clone, the Docker build and full runs through the image (day 20), the image on a GPU (2026-12-22) |
| [real_interviews.md](real_interviews.md) | three interviews with real people: two false Authors, why, and the same answers under another name (2026-12-23) |
| [web.md](web.md) | the web page to run and watch interviews (2026-12-16) |

`docs/` (with an s) is the starter kit's protocol and format reference, not ours.

How to run it:

| what | command |
| --- | --- |
| install, once | `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && sh scripts/get_model.sh` |
| in a browser | `.venv/bin/python -m web`, then http://localhost:8000 (doc/web.md) |
| one interview | `python3 -m harness run --cmd ".venv/bin/python main.py" --candidate candidates/candidate_01` |
| the image | `docker build -t submission .`, then the same with `--docker-image submission --gpus all` |
| ranking | `python3 -m harness rank --docker-image submission --runs RUN1 RUN2 ...` (runs with the same job description) |

Without a GPU the judge uses word matching, not the model (doc/judge.md).

How to run the checks:

| check | command |
| --- | --- |
| unit tests | `.venv/bin/python -m unittest discover -s tests` (`INTERVIEWER_MODEL_TESTS=1` adds the model test) |
| judge | `python3 scripts/judge_eval.py --judge keywords` (or `llm`) |
| judge, saved GPU replies | `python3 scripts/judge_eval.py --replay runs/t4/judge-run1.json` |
| personas | `python3 scripts/persona_eval.py --judge keywords` (or `llm`, best on a GPU) |
| personas, saved GPU replies | `python3 scripts/persona_eval.py --replay runs/t4/personas.json` (rule changes without a GPU) |
| answers that repeat the question or the job | `python3 scripts/echo_eval.py --judge keywords` (or `llm`) |
| answers that say nothing | `python3 scripts/nothing_eval.py --judge keywords` (or `llm`) |
| answers that would fit any project | `python3 scripts/vague_eval.py` (no model needed) |
| a folder for a real person | `python3 scripts/make_candidate.py real_01 --resume R.pdf --repo NAME=LINK --out ../real_candidates` |
| own candidates | `python3 scripts/own_eval.py` |
| reports, ranking | `python3 scripts/report_eval.py`, `python3 scripts/rank_eval.py` |
| bias swap | `python3 scripts/bias_swap.py` |
| T4 timing | `sh scripts/t4_timing.sh` (on a T4, doc/latency.md) |
| candidate search | `python3 -m scout --jd JOB.md --out runs/scout/NAME` (doc/scout.md) |
