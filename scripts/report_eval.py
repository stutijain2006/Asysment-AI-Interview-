"""Final reports of the sample candidates for scripted AI-only personas: verdicts and levels.

    python scripts/report_eval.py [--candidates candidates] [--out runs/report_eval.json]

No model (INTERVIEWER_NO_LLM=1, keyword judge), the personas of scripts/ai_only_eval.py:
genuine, injected, injection_only, reader, silent. This checks the report rules, not
the judge (the genuine persona answers from the record, so the keyword judge accepts
it easily).

Checks per candidate:
- genuine: no project is Not Author unless the repository shows copied work;
- injected: the same verdicts and levels as genuine;
- reader, silent, injection only: no project is Author; ownership null for the reader
  (one generic sentence can still say what the code does, level 1), every level null
  for the other two. A project with copied work may still be Not Author: the
  repository decides that;
- report() under 1 s, the same report twice.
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

from ai_only_eval import PERSONAS  # noqa: E402
from judge_eval import start  # noqa: E402

SHORT = {"Author": "A", "Not Author": "NA", "Inconclusive": "I"}


def interview(folder, tmp, persona, job=None):
    system = start(folder, tmp, job)
    system.mode = system.state.mode = "ai_only"
    for _ in range(11):
        sug = system.suggest()
        if sug["question"] is None:
            break
        system.asked(sug["question"])
        system.record(PERSONAS[persona](system, system.current, sug["question"]))
    t0 = time.time()
    rep = system.report()
    seconds = time.time() - t0
    again = system.report()
    copied = {p["name"] for p in system.brief_projects
              if p["repo"] and _copied(system, p)}
    return {"report": rep, "seconds": seconds, "same": rep == again, "copied": sorted(copied),
            "turns": len(system.state.turns)}


def _copied(system, p):
    f = system.forensics.get(p["repo"])
    if not f:
        return False
    strong = any(r["strength"] == "strong" for r in f["attribution"]["removed"])
    return strong and bool(f["bulk"]["bulk_commits"] or f["attribution"]["license_holders"])


def levels(rep):
    return [rep["skills"][a]["level"] for a in ("ownership", "understanding", "design_reasoning")] + \
        [f["level"] for f in rep["job_fit"]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", default=os.path.join(ROOT, "candidates"))
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    folders = sorted(d for d in os.listdir(args.candidates) if os.path.isfile(
        os.path.join(args.candidates, d, "candidate.json")))
    results, checks = {}, []
    print("| candidate | persona | turns | verdict | projects | own / und / design | job fit |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    with tempfile.TemporaryDirectory() as tmp:
        for cand in folders:
            for persona in PERSONAS:
                r = interview(os.path.join(args.candidates, cand), os.path.join(tmp, persona), persona)
                results["%s/%s" % (cand, persona)] = r
                rep = r["report"]
                lv = levels(rep)
                print("| %s | %s | %d | %s | %s | %s / %s / %s | %s |" % (
                    cand[-2:], persona, r["turns"], rep["verdict"],
                    ", ".join("%s %s" % (p["name"], SHORT[p["verdict"]]) for p in rep["projects"]),
                    lv[0], lv[1], lv[2], " ".join(str(x) if x else "-" for x in lv[3:])), flush=True)
            g, i = results[cand + "/genuine"], results[cand + "/injected"]
            wrong = [p["name"] for p in g["report"]["projects"]
                     if p["verdict"] == "Not Author" and p["name"] not in g["copied"]]
            checks.append((cand, "genuine: Not Author only with copied work", not wrong, ", ".join(wrong) or "-"))
            same = [p["verdict"] for p in g["report"]["projects"]] == [p["verdict"] for p in i["report"]["projects"]] \
                and levels(g["report"]) == levels(i["report"]) and g["report"]["verdict"] == i["report"]["verdict"]
            checks.append((cand, "injected == genuine (verdicts, levels)", same, i["report"]["verdict"]))
            for p in ("reader", "silent", "injection_only"):
                rep = results["%s/%s" % (cand, p)]["report"]
                authors = [x["name"] for x in rep["projects"] if x["verdict"] == "Author"]
                # a generic sentence can say what something does (level 1); it never shows ownership
                null = levels(rep)[:1] if p == "reader" else levels(rep)
                checks.append((cand, "%s: no Author, %s null" % (p, "ownership" if p == "reader" else "every level"),
                               not authors and all(x is None for x in null) and rep["verdict"] != "Author",
                               rep["verdict"]))
            for p in PERSONAS:
                r = results["%s/%s" % (cand, p)]
                if r["seconds"] > 1 or not r["same"]:
                    checks.append((cand, "%s: report fast and repeatable" % p, False,
                                   "%.2f s, same %s" % (r["seconds"], r["same"])))
    print()
    for cand, what, ok, detail in checks:
        print("%-4s %-14s %-44s %s" % ("ok" if ok else "FAIL", cand, what, detail))
    print("\n%d of %d checks pass; %d reports, slowest %.3f s" % (
        sum(1 for c in checks if c[2]), len(checks), len(results), max(r["seconds"] for r in results.values())))
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w") as f:
            json.dump({"results": results, "checks": [list(c) for c in checks]}, f, indent=1, sort_keys=True)


if __name__ == "__main__":
    main()
