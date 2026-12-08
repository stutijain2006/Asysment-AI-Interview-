"""Run start() on every sample candidate (templates, no LLM) and print the interview plan.

    python scripts/plan_table.py [candidates_dir] [--jd path] [--out runs/plans]

Writes <out>/<candidate>.json (the plan and the whole question bank) and prints
each plan with its area, level, kind and question, then a check that every
plan covers the four areas within 10 questions and has history questions.
"""

import argparse
import glob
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
from interviewer import planner  # noqa: E402
from interviewer.system import Interviewer  # noqa: E402


def run_candidate(folder, tmp, jd_path):
    with open(os.path.join(folder, "candidate.json")) as f:
        meta = json.load(f)
    repos = []
    for r in meta["repos"]:
        dest = os.path.join(tmp, meta["id"], r["name"])
        clone(os.path.join(folder, r["bundle"]), dest)
        repos.append({"name": r["name"], "url": r["url"], "path": dest})
    system = Interviewer()
    t0 = time.time()
    brief = system.start(
        resume={"pdf_path": os.path.join(folder, "resume.pdf"), "text_path": os.path.join(folder, "resume.txt")},
        repos=repos,
        job_description={"path": jd_path or os.path.join(folder, "job_description.md")},
        build_results=[build_result(folder, r["name"]) for r in meta["repos"]],
        mode="copilot")
    return {"candidate": meta["id"], "seconds": round(time.time() - t0, 2), "plan": brief["plan"],
            "covers_all_areas": planner.coverage(system.plan),
            "history_questions": len(planner.history_based(system.plan))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("candidates", nargs="?", default=os.path.join(ROOT, "candidates"))
    ap.add_argument("--jd", default=None)
    ap.add_argument("--out", default=os.path.join(ROOT, "runs", "plans"))
    args = ap.parse_args()
    folders = sorted(d for d in glob.glob(os.path.join(args.candidates, "*"))
                     if os.path.isfile(os.path.join(d, "candidate.json")))
    os.makedirs(args.out, exist_ok=True)
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for folder in folders:
            out = run_candidate(folder, tmp, args.jd)
            rows.append(out)
            with open(os.path.join(args.out, out["candidate"] + ".json"), "w") as f:
                json.dump(out, f, indent=1, sort_keys=True, ensure_ascii=False)
                f.write("\n")
            print("\n### %s (%d questions)\n" % (out["candidate"], len(out["plan"])))
            print("| # | area | level | kind | project | question |")
            print("| --- | --- | --- | --- | --- | --- |")
            for k, q in enumerate(out["plan"], 1):
                print("| %d | %s | %d | %s | %s | %s |" % (k, q["area"], q["level"], q["kind"], q["project"],
                                                         q["question"].replace("|", "/")))
    print("\n| candidate | questions | all 4 areas | history questions | start s |")
    print("| --- | --- | --- | --- | --- |")
    for r in rows:
        print("| %s | %d | %s | %d | %.1f |" % (r["candidate"], len(r["plan"]), "yes" if r["covers_all_areas"] else
                                               "NO", r["history_questions"], r["seconds"]))


if __name__ == "__main__":
    main()
