# Web page (2026-12-16)

Code: `web/` (standard library and plain JavaScript, nothing to install). Tests: `tests/test_web.py`.

```
.venv/bin/python -m web                                     # this computer, main.py
.venv/bin/python -m web --docker-image submission --gpus    # the image that is handed in, with the GPU
```

Then open http://localhost:8000. `--port` changes the port, `--candidates DIR` lists another folder of candidates.

It is a way to use and show the system, not a part of it: the judged interface stays `main.py` behind the harness, and
the Docker image does not hold `web/`.

## Pages

- **Interviews**: choose a candidate, the mode, the job description (the candidate's own, or the shared one for ranking)
  and who answers: you type, or the written persona answers of `tests/personas/` are used (fluent, nervous, or someone
  reading out the code). Below it the newest 20 finished interviews, also those of `python -m harness run`, and ranking.
- **One interview**: the suggested question with its reason, the answer, the level and the assessment as they come, the
  live notes next to them, the brief and the plan, then the report with its rules, checks and times. Every evidence
  label opens what it points at: the lines of the file, the commit, the resume or job line, the answer.
- **Find candidates**: the bonus (doc/scout.md). A job description that is too vague is refused with what it could ask
  for instead, and a button puts that draft in the box to edit. Only this page uses the internet, and only after
  "Search GitHub".

## How it works

- The calls go through the harness's own `Session` and the files are written by its `_write_outputs`, so limits, times,
  checks and files are the same as on the command line, and both kinds of run can be ranked together. Runs are in
  `runs/web/`. A missed time limit is shown and the interview goes on (the harness's `--lenient`).
- One thread per interview waits for the browser; the page asks for the state every 0.6 s. A reload loses nothing.
- It says which judge was used. Without a GPU that is word matching, not the model.
- Only this computer can reach it (127.0.0.1), and requests from another site's page are refused. Texts of candidates,
  repositories and GitHub are put on the page as text, never as HTML, and the page may load nothing from elsewhere.

## Checked

In a headless browser, on 2026-12-16: copilot with typed answers, an own question and an answer holding HTML;
AI-only with written answers for 01, 03, 05 on the shared job, then ranking; stop; reload during an interview; an unfit
ranking choice; a vague and a clear job description; a GitHub search (5 accounts, about 5 minutes without
`GITHUB_TOKEN`); a narrow screen in dark mode; the same interview with the model on CPU (`start` 51 s) and through the
Docker image without a GPU. Not checked: a computer with a GPU, and browsers other than Chromium.
