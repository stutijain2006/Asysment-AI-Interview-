"""Answers that give the question or the job description back, on every planned question.

    python scripts/echo_eval.py [--judge keywords|llm] [--threads N] [--only candidate_03,own_05] [--out FILE]

A repeated sentence shows nothing about the candidate, so it may not change a level, up or down:
- question, job: only the question, or only the line of the job description behind it: no level;
- question+, job+: the same with a reason and a change that fit any question: the level of those words alone;
- author: the written answers of the persona eval (fluent and nervous), with the question said again first: the
  level of the answer alone. A nervous candidate who does that may lose nothing.
The judge is called on each planned question on its own, outside an interview.
"""

import argparse
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.environ["INTERVIEWER_NO_LLM"] = "1"

from interviewer import brief, judge, llm  # noqa: E402
from judge_eval import start  # noqa: E402
from persona_eval import find, folder_of  # noqa: E402

FILLER = "I did it because the old way was wrong and caused problems, so this is safer. I would add a database " \
         "and a cache instead, so that it would handle far more users and data."


def cases(q, rows):
    """[(what, answer, the answer it must be judged like or None for no level)]"""
    given = [("question", q["question"])]
    given += [("job", "The job asks for: " + e["quote"]) for e in q["evidence"] if e["type"] == "job_description"][:1]
    out = []
    for what, text in given:
        out += [(what, text, None), (what + "+", text + " " + FILLER, FILLER)]
    row, exact = find(rows, q, q["question"])
    if row and exact:
        out += [("author", q["question"] + " " + row[who], row[who]) for who in ("fluent", "nervous")]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--judge", default="keywords", choices=("keywords", "llm"))
    ap.add_argument("--threads", type=int, default=None)
    ap.add_argument("--only", default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    names = sorted(f[:-5] for f in os.listdir(os.path.join(ROOT, "tests", "personas")) if f.endswith(".json"))
    names = [n for n in names if not args.only or n in args.only.split(",")]
    model = llm.LLM(threads=args.threads) if args.judge == "llm" else None
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        for name in names:
            with open(os.path.join(ROOT, "tests", "personas", name + ".json")) as f:
                rows = json.load(f)["answers"]
            system = start(folder_of(name), os.path.join(tmp, name))
            if model is not None:
                system.judge = judge.Judge(model, brief.redactor(system.resume), system.repos, system.index,
                                           mode="llm", slow=None, projects=system.projects)
            for q in system.plan:
                seen = {}

                def level(text):
                    if text not in seen:
                        seen[text] = system.judge.judge(1, q["question"], q, text)["level"]
                    return seen[text]
                for what, answer, like in cases(q, rows):
                    got, want = level(answer), level(like) if like else None
                    out.append({"candidate": name, "kind": q["kind"], "case": what, "level": got, "want": want,
                                "question": q["question"], "answer": answer})
                    if got != want:
                        print("FAIL %-13s %-12s %-10s level %s, expected %s: %s" % (
                            name, q["kind"], what, got, want, q["question"][:70]), flush=True)
    print()
    for what in ("question", "question+", "job", "job+", "author"):
        sel = [r for r in out if r["case"] == what]
        print("%-10s %d of %d as expected, levels given: %d" % (
            what, sum(r["level"] == r["want"] for r in sel), len(sel), sum(r["level"] is not None for r in sel)))
    print("%d of %d checks pass" % (sum(r["level"] == r["want"] for r in out), len(out)))
    if args.out:
        with open(args.out, "w") as f:
            json.dump(out, f, indent=1)


if __name__ == "__main__":
    main()
