"""One interview or ranking run from the browser, through the harness's own parts.

The harness's Session makes the calls (so the limits and times are the harness's), the run folder is prepared, checked
and written by the harness too: a web interview leaves the same files as `python -m harness run`, and the two can be
ranked together. Only the part that asks a person for input is different: the interview waits here for the browser.
"""

import argparse
import json
import os
import shlex
import sys
import threading
import time

from harness import limits
from harness.candidate import load_candidate, prepare_run_folder, start_params
from harness.cli import _system_maker
from harness.errors import UsageError
from harness.interview import Session, Stopped
from harness.runner import _write_outputs, rank_candidates
from harness.validate import usable_question

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNS = os.path.join(ROOT, "runs")
PERSONAS = os.path.join(ROOT, "tests", "personas")
AUTO_PAUSE = 1.5        # seconds between two written answers, so the run can be followed
MAX_ANSWER = 20000


class Refused(Exception):
    """A request that cannot be done now; the message is shown in the browser."""


def system_maker(docker_image=None, gpus=False, cmd=None):
    """(make_system, mode, label) as `python -m harness run` builds it."""
    args = argparse.Namespace(class_spec=None, cmd=None, docker_image=docker_image, gpus="all" if gpus else None)
    if not docker_image:
        args.cmd = cmd or "%s %s" % (shlex.quote(sys.executable), shlex.quote(os.path.join(ROOT, "main.py")))
    make, mode = _system_maker(args)
    label = "Docker image %s%s" % (docker_image, " with the GPU" if gpus else "") if docker_image else "this computer"
    return make, mode, label


def new_folder(name):
    """An unused folder below runs/web/, made here so that two requests cannot get the same one."""
    base = os.path.join(RUNS, "web", "%s-%s" % (name, time.strftime("%Y%m%d-%H%M%S")))
    n, path = 1, base
    while True:
        try:
            os.makedirs(path)
            return path
        except FileExistsError:
            n += 1
            path = "%s-%d" % (base, n)


# ---- written answers ----

def written(candidate_id):
    """The written answers of the persona eval for a candidate, or []."""
    path = os.path.join(PERSONAS, candidate_id + ".json")
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as f:
        return json.load(f)["answers"]


def example(rows, plan, turns, question, reason, who):
    """The written answer for a question, or None. A follow-up uses the planned question it belongs to."""
    parent = question
    follow = reason.startswith("Follow-up to turn ")
    if follow:
        n = int(reason[len("Follow-up to turn "):].split(":")[0])
        parent = turns[n - 1]["question"]
    q = next((p for p in plan if p.get("question") == parent), None)
    if q is None:
        return None
    row = next((r for r in rows if r["kind"] == q.get("kind") and r["project"] == q.get("project")
                and r.get("match", "") in parent), None)
    row = row or next((r for r in rows if r["kind"] == "fallback" and r["project"] == q.get("project")), None)
    if row is None:
        return None
    return (row.get("more") or {}).get(who, row[who]) if follow else row[who]


# ---- one interview ----

class Interview:

    def __init__(self, maker, folder, mode, job_file=None, auto=None):
        self.make_system, self.system_mode, self.label = maker
        self.chosen = load_candidate(folder)
        self.mode = mode
        self.job_file = job_file
        self.auto = auto                # None, or the persona whose written answers are used
        self.rows = written(self.chosen.id)
        if auto and not self.rows:
            raise Refused("There are no written answers for %s." % self.chosen.id)
        self.run_dir = new_folder(self.chosen.id)
        self.id = os.path.relpath(self.run_dir, RUNS).replace(os.sep, "/")
        self.lock = threading.Condition()
        self.system = None
        self.session = None
        self.input = None               # what the browser sent for the step the interview waits at
        self.closed = False
        self.state = {
            "id": self.id, "candidate": self.chosen.id, "mode": mode, "auto": auto, "system": self.label,
            "live": True, "step": "preparing", "since": time.time(), "version": 1, "brief": None, "suggestion": None,
            "asked": None, "turns": [], "notes": None, "report": None, "times": {}, "error": None, "check": None, "pending": None,
            "examples": bool(self.rows), "max_questions": limits.MAX_QUESTIONS,
        }
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()

    # -- the browser's side --

    def snapshot(self):
        with self.lock:
            out = json.loads(json.dumps(self.state))
        out["log"] = self.log_tail() if out["step"] == "preparing" else []
        out["seconds"] = round(time.time() - out["since"], 1)
        out["judge"] = self.judge_used()
        return out

    def give(self, step, value):
        with self.lock:
            if self.closed or self.state["step"] != step or self.input is not None:
                raise Refused("The interview is not waiting for that now.")
            self.input = value
            self.lock.notify_all()

    def ask(self, question):
        text = " ".join((question or "").split())
        if not text and usable_question(self.state["suggestion"] or {}) is None:
            raise Refused("There is no suggested question. Type your own, or end the interview.")
        if self.mode == "ai_only":
            raise Refused("In AI-only mode every question is asked as the system gives it.")
        self.give("ask", {"question": text[:MAX_ANSWER]})

    def answer(self, text):
        self.give("answer", {"answer": (text or "").replace("\r", "")[:MAX_ANSWER]})

    def end(self):
        with self.lock:
            step = self.state["step"]
        if step not in ("ask", "answer"):
            raise Refused("Wait for the current step, then end the interview.")
        self.give(step, {"end": True})

    def close(self):
        """Stop the system's process: the run is abandoned, or the server ends."""
        with self.lock:
            self.closed = True
            self.lock.notify_all()
        if self.system is not None:
            self.system.stop()

    def example(self, who):
        with self.lock:
            s = self.state
            if s["step"] != "answer" or not s["brief"]:
                return None
            own = s["asked"] != usable_question(s["suggestion"] or {})
            return None if own else example(self.rows, s["brief"]["plan"], s["turns"], s["asked"],
                                            s["suggestion"].get("reason") or "", who)

    def log_lines(self):
        try:
            with open(os.path.join(self.run_dir, "stderr.log"), encoding="utf-8", errors="replace") as f:
                return [x.strip() for x in f if x.strip()]
        except OSError:
            return []

    def log_tail(self):
        return self.log_lines()[-6:]

    def judge_used(self):
        return judge_used(self.log_lines())

    # -- the interview's side --

    def _set(self, **changes):
        with self.lock:
            if changes.get("step", self.state["step"]) != self.state["step"]:
                self.state["since"] = time.time()
                self.input = None
            self.state.update(changes)
            self.state["version"] += 1

    def _wait(self, step, **changes):
        self._set(step=step, **changes)
        with self.lock:
            while self.input is None and not self.closed:
                self.lock.wait(1)
            if self.closed:
                raise Stopped()
            value = self.input
            return value

    def _pause(self):
        end = time.time() + AUTO_PAUSE
        with self.lock:
            while time.time() < end and not self.closed:
                self.lock.wait(0.2)
            if self.closed:
                raise Stopped()

    def _call(self, method, params=None):
        out = self.session.call(method, params)
        seconds = self.session.calls[-1]["seconds"]
        with self.lock:
            t = self.state["times"].setdefault(method, {"count": 0, "max": 0, "total": 0})
            t["count"], t["max"], t["total"] = t["count"] + 1, max(t["max"], seconds), round(t["total"] + seconds, 3)
            self.state["version"] += 1
        return out, seconds

    def _choose(self, suggestion, question):
        """The question to ask, or None to end."""
        if self.mode == "ai_only" or self.auto:
            if question is not None:
                self._set(step="thinking", suggestion=suggestion)
                if self.auto:
                    self._pause()
            return question
        got = self._wait("ask", suggestion=suggestion)
        if got.get("end"):
            return None
        return got["question"] or question

    def _answer(self, question):
        self._set(step="answer" if not self.auto else "thinking", asked=question)
        if not self.auto:
            got = self._wait("answer")
            return None if got.get("end") else got["answer"]
        s = self.state
        text = example(self.rows, s["brief"]["plan"], s["turns"], question, s["suggestion"].get("reason") or "",
                       self.auto)
        self._pause()
        return text if text is not None else ""

    def _conduct(self):
        brief, _ = self._call("start", start_params(self.chosen, self.data_root, self.mode))
        self._set(brief=brief)
        turns = self.state["turns"]
        while len(turns) < limits.MAX_QUESTIONS:
            suggestion, _ = self._call("suggest")
            question = usable_question(suggestion)
            self._set(suggestion=suggestion)
            asked = self._choose(suggestion, question)
            if asked is None:
                break
            self._call("asked", {"question": asked})
            answer = self._answer(asked)
            if answer is None:      # ended instead of answered: nothing was said, so there is no turn to judge
                break
            self._set(step="judging", pending=answer)
            feedback, seconds = self._call("record", {"candidate_answer": answer})
            notes, _ = self._call("notes")
            turn = {"n": len(turns) + 1, "question": asked, "suggested": asked == question, "answer": answer,
                    "reason": (suggestion or {}).get("reason") if asked == question else None,
                    "area": (suggestion or {}).get("area") if asked == question else None,
                    "feedback": feedback, "seconds": round(seconds, 2)}
            with self.lock:
                turns.append(turn)
            self._set(notes=notes, pending=None, asked=None, suggestion=None, step="thinking")
        self._set(step="reporting", suggestion=suggestion if len(turns) < limits.MAX_QUESTIONS else None)
        report, _ = self._call("report")
        self._set(report=report)

    def _run(self):
        error = None
        try:
            data_dir, _ = prepare_run_folder(self.chosen, self.run_dir, self.job_file)
            self.system, self.data_root = self.make_system(data_dir, self.run_dir)
            # lenient: a missed time limit is recorded and shown, and the interview goes on (a computer without a GPU)
            self.session = Session(self.system, True)
            try:
                self._conduct()
                for message in self.system.finish()[0]:
                    self.session.warn("exit", message)
            except Stopped:
                if self.session.failure is None:
                    self.session.interrupted()
                error = self.session.failure["message"]
            finally:
                self.system.stop()
            result = _write_outputs(self.run_dir, self.chosen.id, self.system_mode, self.session, self.mode)
            check = {"problems": result.problems, "warnings": result.warnings,
                     "limits": result.limit_violations, "exit_code": result.exit_code}
        except Exception as exc:    # shown in the browser; the server goes on
            error, check = "%s: %s" % (type(exc).__name__, exc), None
        self._set(step="failed" if error else "done", live=False, error=error, check=check)


def judge_used(lines):
    """"model", "keywords" or "both", from the system's log; None before the judge is made."""
    used = {x.split(": ", 1)[1].split(",")[0] for x in lines if x.startswith("judge turn ")}
    if {"llm", "keywords"} <= used:
        return "both"
    if used & {"llm", "keywords"}:
        return "model" if "llm" in used else "keywords"
    made = [x.split(": ", 1)[1] for x in lines if x in ("judge: model", "judge: keywords")]
    return made[-1] if made else None


# ---- finished runs ----

def read_json(*parts):
    try:
        with open(os.path.join(*parts), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def finished(run_id, run_dir):
    """The state of a finished run folder, in the shape of a live one."""
    t = read_json(run_dir, "transcript.json")
    if not isinstance(t, dict) or not isinstance(t.get("calls"), list):
        return None
    turns, times, suggestion, asked, notes, brief, report = [], {}, {}, None, None, None, None
    for c in t["calls"]:
        m, r = c["method"], c.get("result")
        s = times.setdefault(m, {"count": 0, "max": 0, "total": 0})
        s["count"], s["max"], s["total"] = s["count"] + 1, max(s["max"], c["seconds"]), round(s["total"] + c["seconds"], 3)
        if m == "start":
            brief = r
        elif m == "suggest":
            suggestion = r or {}
        elif m == "asked":
            asked = c["params"]["question"]
        elif m == "record":
            same = asked == suggestion.get("question")
            turns.append({"n": len(turns) + 1, "question": asked, "suggested": same,
                          "answer": c["params"]["candidate_answer"], "reason": suggestion.get("reason") if same else None,
                          "area": suggestion.get("area") if same else None, "feedback": r,
                          "seconds": round(c["seconds"], 2)})
        elif m == "notes":
            notes = r
        elif m == "report":
            report = r
    v = read_json(run_dir, "validation.json") or {}
    lat = read_json(run_dir, "latency.json") or {}
    try:
        with open(os.path.join(run_dir, "stderr.log"), encoding="utf-8", errors="replace") as f:
            lines = [x.strip() for x in f]
    except OSError:
        lines = []
    failure = t.get("failure")
    return {"id": run_id, "candidate": t.get("candidate"), "mode": t.get("interview_mode"), "auto": None,
            "system": None, "live": False, "step": "failed" if failure else "done", "since": 0, "seconds": 0,
            "version": 1, "brief": brief, "suggestion": suggestion if len(turns) < limits.MAX_QUESTIONS else None,
            "asked": None, "turns": turns, "notes": notes, "report": report, "times": times,
            "error": failure["message"] if failure else None, "log": [], "examples": False,
            "judge": judge_used(lines), "max_questions": limits.MAX_QUESTIONS,
            "check": {"problems": v.get("problems") or [], "warnings": v.get("warnings") or [],
                      "limits": lat.get("violations") or [], "exit_code": v.get("exit_code")}}


def rank(maker, folders):
    """(id, ranking, seconds) of a ranking over finished run folders."""
    out = new_folder("ranking")
    try:
        result = rank_candidates(maker[0], maker[1], folders, out_dir=out, lenient=True)
    except UsageError as exc:
        try:
            os.rmdir(out)
        except OSError:
            pass
        raise Refused(str(exc))
    ranking = read_json(out, "ranking.json")
    if ranking is None:
        t = read_json(out, "transcript.json") or {}
        raise Refused((t.get("failure") or {}).get("message") or "The ranking failed, see %s." % out)
    calls = (read_json(out, "transcript.json") or {}).get("calls") or [{}]
    return {"id": os.path.relpath(out, RUNS).replace(os.sep, "/"), "ranking": ranking["ranking"],
            "seconds": calls[0].get("seconds"), "problems": result.problems,
            "runs": {(read_json(f, "transcript.json") or {}).get("candidate"): os.path.relpath(f, RUNS).replace(os.sep, "/")
                     for f in folders}}
