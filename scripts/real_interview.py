"""One interview with a real person, in a terminal or a notebook cell: only the questions are shown until the end.

    python3 scripts/real_interview.py real_01 --who author
    python3 scripts/real_interview.py real_02 --who with_ai

The harness's own typed interview shows the plan before the first question, and after each answer what the commit
message says. Both would help the person, so they are left out here; the calls, checks and files are the harness's.
Enter ends an answer. The run is written to runs/real/, with who.json:
    author   someone answering about their own project
    with_ai  someone answering about another person's project with the code and an AI tool open
    guess    someone making answers up without having seen the code
Folders are made with scripts/make_candidate.py.

It stops when the model cannot run on a GPU here, because word matching would judge the answers (--without-model
allows that).
"""

import argparse
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from harness import console, interview, runner  # noqa: E402
from harness.errors import UsageError  # noqa: E402
from interviewer import llm  # noqa: E402
from web.live import system_maker  # noqa: E402


def read_answer(read=input):
    """(answer, True when there is no more input). "skip" gives no answer; an empty line asks again."""
    while True:
        try:
            line = " ".join(read("Your answer > ").split())
        except EOFError:
            return "", True
        if line.lower().strip(".") == "skip":
            return "", False
        if line:
            return line, False
        print('Type your answer in one line, or "skip" if you have none.', flush=True)


class Person(interview.AiOnlyInteractive):

    def choose(self, session, turn, suggestion, question):
        return question

    def answer(self, turn):
        text, self.input_lost = read_answer()
        print("(saved, please wait)", flush=True)
        return text


def show_question(turn, most, suggestion, question):
    print("\nQuestion %d\n%s\n" % (turn, question) if question else "\nThat was the last question.", flush=True)


def show_result(report):
    print("\nVerdict: %s\n%s" % (report.get("verdict"), report.get("summary")), flush=True)


def judges(log):
    """(answers judged by the model, answers judged by word matching) from the system's log."""
    return tuple(len(re.findall(r"^judge turn \d+: %s," % m, log, re.MULTILINE)) for m in ("llm", "keywords"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("id")
    ap.add_argument("--who", required=True, choices=("author", "with_ai", "guess"))
    ap.add_argument("--candidates", default=os.path.join(ROOT, "..", "real_candidates"))
    ap.add_argument("--without-model", action="store_true")
    args = ap.parse_args()
    if not args.without_model and not (os.path.isfile(llm.MODEL_PATH) and llm.LLM().on_gpu()):
        sys.exit("The model cannot run on a GPU here (model file: %s). Nothing was started." % (
            "found" if os.path.isfile(llm.MODEL_PATH) else "missing"))
    console.show_brief = lambda brief: None
    console.show_suggestion = show_question
    console.show_feedback = lambda feedback: None
    console.show_report = show_result
    runner.AiOnlyInteractive = Person
    out = os.path.join(ROOT, "runs", "real", "%s-%s-%s" % (args.id, args.who, time.strftime("%Y%m%d-%H%M%S")))
    print("Preparing the questions, this can take a minute. Answer in one line and press Enter.", flush=True)
    make, mode, _ = system_maker()
    code = 3
    try:
        code = runner.run_interview(make, mode, candidate=os.path.join(args.candidates, args.id),
                                    interview_mode="ai_only", out_dir=out, lenient=True).exit_code
    except UsageError as exc:
        sys.exit("Not started: %s" % exc)
    except KeyboardInterrupt:
        print("\nStopped before the end.")
        code = 130
    if os.path.isdir(out):
        with open(os.path.join(out, "who.json"), "w") as f:
            json.dump({"candidate": args.id, "who": args.who}, f)
        log = os.path.join(out, "stderr.log")
        if os.path.isfile(log):
            with open(log, encoding="utf-8", errors="replace") as f:
                print("Judged by the model: %d answers, by word matching: %d" % judges(f.read()))
    return code


if __name__ == "__main__":
    sys.exit(main())
