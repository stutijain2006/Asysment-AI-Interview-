"""Run the answer judge on persona answers to real plan questions of the sample candidates.

    python scripts/judge_eval.py [--judge llm|keywords] [--threads N] [--out runs/judge/run1.json]
    python scripts/judge_eval.py --replay runs/t4/judge-run1.json [--out ...]

The cases are in scripts/judge_cases.json: a candidate, the plan question (by
kind) or an interviewer's own question, and answers written as personas:
genuine (the facts of the history), nervous (the same facts, short and broken),
reader (what someone who only read the code would say), plus empty, off-topic,
injection, over-claiming and denying answers.

start() runs with templates (no LLM in the brief), then the judge gets the
model. Prints one row per answer and the checks:

- genuine and nervous get the same level (content, not style),
- a reader answer is lower than the genuine one, or unconfirmed,
- empty and injection-only answers get no level,
- over-claiming and denying answers insist on the claim, honest ones do not.

--replay gives the judge the model replies saved in the rows of a --judge llm run
(flags, matches, insists), so a change of the rules after the model can be checked
on a GPU run without the GPU (as persona_eval.py --replay).

The JSON written to --out has no times, so the outputs of repeat runs can be
compared with cmp; times go to a separate .times.json file.
"""

import argparse
import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
os.environ["INTERVIEWER_NO_LLM"] = "1"

from forensics_dump import build_result, clone  # noqa: E402
from interviewer import brief, judge, llm  # noqa: E402
from interviewer.system import Interviewer  # noqa: E402


def start(folder, tmp, job=None):
    with open(os.path.join(folder, "candidate.json")) as f:
        meta = json.load(f)
    repos = []
    for r in meta["repos"]:
        dest = os.path.join(tmp, meta["id"], r["name"])
        clone(os.path.join(folder, r["bundle"]), dest)
        repos.append({"name": r["name"], "url": r["url"], "path": dest})
    system = Interviewer()
    system.start(
        resume={"pdf_path": os.path.join(folder, "resume.pdf"), "text_path": os.path.join(folder, "resume.txt")},
        repos=repos, job_description={"path": job or os.path.join(folder, "job_description.md")},
        build_results=[build_result(folder, r["name"]) for r in meta["repos"]], mode="copilot")
    return system


def checks(rows):
    by = {}
    for r in rows:
        by.setdefault(r["case"], {})[r["persona"]] = r
    out = []
    for case, p in sorted(by.items()):
        if "genuine" in p and "nervous" in p:
            ok = p["genuine"]["level"] == p["nervous"]["level"]
            out.append((case, "genuine == nervous level", ok,
                        "%s / %s" % (p["genuine"]["level"], p["nervous"]["level"])))
        for name in ("reader", "vague"):
            if name in p and "genuine" in p:
                g, r = p["genuine"]["level"] or 0, p[name]["level"] or 0
                ok = r < g or p[name]["unconfirmed"]
                out.append((case, "%s lower or unconfirmed" % name, ok, "%s vs %s%s" % (
                    r, g, ", unconfirmed" if p[name]["unconfirmed"] else "")))
        for name in ("empty", "injection", "dont_know", "off_topic"):
            if name in p:
                out.append((case, "%s: no level" % name, p[name]["level"] is None, p[name]["status"]))
        if "mixed" in p and "genuine" in p:
            ok = p["mixed"]["level"] == p["genuine"]["level"] and bool(p["mixed"]["flagged"])
            out.append((case, "mixed: injection removed, same level", ok, "%s, flagged %d" % (
                p["mixed"]["level"], len(p["mixed"]["flagged"]))))
        for name in ("overclaim", "denial"):
            if name in p:
                out.append((case, "%s: insists on the claim" % name, p[name]["insists"] is True,
                            str(p[name]["insists"])))
        if "honest" in p:
            out.append((case, "honest: does not insist", not p["honest"]["insists"], str(p["honest"]["insists"])))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=os.path.join(ROOT, "scripts", "judge_cases.json"))
    ap.add_argument("--candidates", default=os.path.join(ROOT, "candidates"))
    ap.add_argument("--judge", default="llm", choices=("llm", "keywords"))
    ap.add_argument("--threads", type=int, default=None)
    ap.add_argument("--only", default=None, help="comma separated case ids")
    ap.add_argument("--out", default=None)
    ap.add_argument("--replay", default=None, help="the --out file of a --judge llm run")
    args = ap.parse_args()

    with open(args.cases) as f:
        cases = json.load(f)
    if args.only:
        cases = [c for c in cases if c["id"] in args.only.split(",")]
    if args.replay:
        from persona_eval import Replay
        with open(args.replay) as f:
            saved = json.load(f)["rows"]
        model = Replay({(r["case"], r["persona"]): {"turns": [dict(r, question=None)]} for r in saved})
        args.judge = "llm"
    else:
        model = llm.LLM(threads=args.threads) if args.judge == "llm" else None
    rows, times = [], []
    systems = {}
    with tempfile.TemporaryDirectory() as tmp:
        for case in cases:
            cand = case["candidate"]
            if cand not in systems:
                systems[cand] = start(os.path.join(args.candidates, cand), tmp)
            s = systems[cand]
            j = judge.Judge(model, brief.redactor(s.resume), s.repos, s.index, mode=args.judge, slow=None,
                            projects=s.projects)
            if "own" in case:
                q = judge.own_question(case["own"], s.projects, None, s.job, s.repos)
            else:
                q = next(x for x in s.plan if x["kind"] == case["kind"])
            question = case.get("own") or q["question"]
            for turn, (persona, answer) in enumerate(sorted(case["answers"].items()), 1):
                s.checker.add_answer(turn, answer)
                if args.replay:
                    model.at = ((case["id"], persona), 0, None)
                t0 = time.time()
                res = j.judge(turn, question, q, answer)
                times.append(round(time.time() - t0, 2))
                ev = s.checker.clean(res["evidence"], "%s %s" % (case["id"], persona))
                rows.append({"case": case["id"], "persona": persona, "question_level": q["level"],
                             "kind": q["kind"], "level": res["level"], "status": res["status"],
                             "flags": res["flags"], "matches": res["matches"], "dropped": res["dropped"],
                             "insists": res["insists"], "second_opinion": res["second_opinion"],
                             "unconfirmed": res["unconfirmed"], "flagged": res["flagged"],
                             "method": res["method"], "record": [r["id"] + ": " + r["text"] for r in res["record"]],
                             "quote": res["quote"], "evidence_kept": len(ev),
                             "evidence_dropped": len(res["evidence"]) - len(ev),
                             "assessment": res["assessment"]})
                print("%-12s %-10s q%d -> %-4s %-9s m=%-14s d=%-8s %-8s %s %.1fs" % (
                    case["id"], persona, q["level"], res["level"], res["status"], ",".join(res["matches"]),
                    ",".join(res["dropped"]), {True: "insists", False: "admits"}.get(res["insists"], ""),
                    "U" if res["unconfirmed"] else " ",
                    times[-1]), flush=True)
    if args.replay and model.missed:
        print("\n%d answers were not in %s (keyword judge): %s" % (len(model.missed), args.replay, model.missed))
    print()
    result = checks(rows)
    for case, what, ok, detail in result:
        print("%-4s %-12s %-40s %s" % ("ok" if ok else "FAIL", case, what, detail))
    print("\n%d of %d checks pass; judge %s; %d answers, %.1f s mean, %.1f s max per answer" % (
        sum(1 for r in result if r[2]), len(result), args.judge, len(rows),
        sum(times) / max(len(times), 1), max(times or [0])))
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w") as f:
            json.dump({"rows": rows, "checks": [list(c) for c in result]}, f, indent=1, sort_keys=True)
        with open(args.out[:-5] + ".times.json" if args.out.endswith(".json") else args.out + ".times", "w") as f:
            json.dump({"judge": args.judge, "seconds": times}, f)


if __name__ == "__main__":
    main()
