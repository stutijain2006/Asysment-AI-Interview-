# AI Interviewer

An interviewer that has actually read the candidate's code before the interview starts.

You give it a resume, the git repositories of the projects on that resume, a job description and the
build results. It works out what the candidate really did in each project, asks them about it, judges
the answers against the code and the commit history, and writes a report with a verdict per project.
It can also rank several candidates for the same job.

It runs offline on a single T4 GPU with a small local model (Qwen3-4B). Nothing is sent to any API.

## The idea behind it

Most interviews about projects (human or AI) ask things like "explain this function" or "what does
this project do". Someone who copied the project, or pasted it into a chatbot the night before, can
answer those just fine. The final code tells you *what* was built. It doesn't tell you *why* it
changed, how a bug was noticed, or what the project looked like before a big commit. That part is
hard to fake if you didn't write it.

So most questions here come from the git history: the candidate's own bug fixes, reverts, design
decisions and commit messages. The answer is then checked against what the history says, not
against how confident it sounds.

The second idea is that the model never decides anything on its own. It reads an answer and suggests
a level and which points matched. The verdicts, skill levels and the ranking come from plain rules in
code, and every threshold is written down with the reason it has that value
(`interviewer/heuristics.py`). When the evidence is thin the answer is Inconclusive, because
calling a real author a cheater is a much worse mistake than missing one.

## What happens, step by step

Before the interview (`start`), for each project the system:
- reads the repository: who wrote which lines, commits that dump a finished project in one go,
  credits that were removed later, and text in the repo that tries to talk to an AI grader
- checks every resume claim ("built the whole backend", "95% test coverage", "used Redis") against
  the code and the history, and marks it verified, shared or contradicted
- reads the build log and says whether a failure is the code's fault, the environment's or a
  missing file
- scores how relevant the project is to each requirement of the job
- writes a short brief for the interviewer. The model writes it, but every sentence must point to a
  fact that was found, and sentences that don't are dropped
- plans about 7 questions, each with the evidence it came from

During the interview, in copilot mode, it suggests the next question and why, judges each answer (a
level from 1 to 4, or none), keeps live notes, and asks a follow-up when an answer is vague. If the
interviewer asks their own question instead, the answer is judged against that question. In AI-only
mode it asks the questions itself and decides when it has heard enough.

The report gives a verdict per project (Author, Inconclusive or Not Author), skill levels, and a
score for every requirement of the job. Each line points to a moment in the conversation and to the
code or commit behind it.

For ranking, Authors come first, then Inconclusive, then Not Author, and inside each group it goes by
job fit. Each position gets a one-line reason, and the same runs always give the same
ranking.

If there is no GPU, the model is skipped: the brief uses templates and the judge falls back to word
matching. It is weaker but everything still runs.

## Why Qwen3-4B

I tried three models on the same judging prompt. A 3B coder model scored an answer higher than it
deserved and made up the points it matched. A 7B coder model gave a low level to a good but informal
answer from the real author, which is exactly the false accusation I want to avoid, and it was also
the slowest. Qwen3-4B (Q4_K_M,
through llama.cpp) got it right and uses under 4 GB of the T4's 16 GB. It runs at temperature 0
with a fixed seed, and its output is forced into a JSON schema, so the same input gives the same
reply.

## Running it

Python 3.10 or newer. Set up once:

```sh
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
sh scripts/get_model.sh
```

The easiest way to try it is the web page, where you pick a candidate and either type the answers
yourself or replay the test answers:

```sh
.venv/bin/python -m web          # then open http://localhost:8000
```

With the organisers' harness, one interview:

```sh
python3 -m harness run --cmd ".venv/bin/python main.py" --candidate candidates/candidate_01
```

The submitted version is the Docker image. The model and all packages are baked in, and it needs
no network at run time. The first build takes a while because llama.cpp is compiled with CUDA.

```sh
docker build -t submission .
python3 -m harness run --docker-image submission --gpus all --candidate candidates/candidate_01
```

All the other commands (ranking, every test and evaluation script) are listed in
[doc/README.md](doc/README.md).

## How it was tested

The six sample candidates were not enough to break anything, so I made more test material:

- Six extra candidates (`tests/candidates/`), each built to trip a specific rule: a copied
  project with the credit removed, a group project where the resume says "sole developer", honest
  projects whose builds fail for odd reasons, a repo full of text aimed at AI graders, and an
  honest candidate who looks like a copier on purpose.
- Six kinds of answers for every project: fluent, nervous (same facts, broken
  English), assisted (has the code and an AI tool but not the history), injected (tries to
  instruct the grader), off-topic and empty.
- A bias swap: the same answers with a different name, college and city must give the same result.
- Answers that just repeat the question back, and answers that say nothing at all.

Results on a Colab T4 (18 December 2026):

| check | result |
| --- | --- |
| verdicts in 60 persona interviews | 120 of 120 right, no false accusation, no false author |
| judge test set | 23 of 23, four runs, identical |
| interview start (limit 600 s) | 15.6 s at most |
| judging one answer (limit 20 s) | 2.4 s at most |
| ranking 6 candidates | 0.12 s |
| memory | about 0.9 GB RAM, 3.9 GB VRAM |

The bias swap was run without the model (word matching): 250 of 250 the same.

Colab can't run Docker, so the image itself was tested on a laptop with an RTX 4060 (22 December): 30 of
30 interviews valid with the model on the GPU, and the same verdicts and ranking as on the T4. The
image is compiled for the T4, so on a newer card the first model call takes about 40 seconds.
The image has not been run on a T4 yet.

## Where it still falls short

- Nervous candidates sometimes get one level lower than the same facts said fluently (17 of 20 get
  the same levels).
- A vague dodge like "I would have to open my laptop and check" occasionally gets level 1, and
  rarely level 2 (26 times in 1656 tries).
- The injection and wording patterns are English only.
- A skill level is the best single answer in that area, so one lucky answer can set it.

The first one bothers me the most, since judging how someone talks instead of what they know is the
exact unfairness this project is meant to avoid. Everything I know is broken is written down in the
notes, with the numbers.

## Bonus: finding candidates

`scout/` is a separate program and the only part that uses the internet. Given a job description,
it first decides whether the description is too vague to search with. It refuses a "rockstar
developer, passionate team player" ad, says why, and drafts what the ad could ask for instead,
built from what it already says. Otherwise it pulls out the must-have and nice-to-have
requirements, searches public GitHub repositories, and checks each account with the same code
reading the interviews use: did this person really write the code, and does the code show
the skill? For every account that passes, it also writes the interview it would run: the same
question planner as the interviews, pointed at that person's own commits and code, with a link to
the code behind almost every question.

I didn't want to trust the "verified" label just because the code said so. So every link from the
first two live runs was opened and marked right, in the wrong file, a stretch, or wrong. That
reading turned up real mistakes: every "removed credit to another author" was a README rewrite
or the person's own licence, and some links pointed at `package-lock.json` or a vendored library.
After fixing those, 81% of the must-have links are right (69% before) and 6% are wrong (14%
before). Then I ran it on a job description I hadn't tuned anything on (the Java one): 23 of 30
must-have links right, none wrong.

It stores no names or e-mail addresses and contacts nobody. The details, the tables and what
GitHub's terms allow are in [doc/scout.md](doc/scout.md).

## What's where

| folder | what |
| --- | --- |
| `interviewer/` | the system itself |
| `main.py` | entry point for the harness and Docker |
| `web/` | the web page (not part of the image) |
| `scout/` | the bonus candidate search |
| `tests/`, `scripts/` | unit tests, test candidates and answers, evaluation scripts |
| `doc/` | notes on every part: how it works, how it was tested, the numbers |

`harness/`, `docs/`, `examples/`, `candidates/`, `ranking/` and `schemas/` come from the organisers'
starter kit.

RESEARCH.md and SOLUTION.md cover the research behind this and the reasoning for the design.
