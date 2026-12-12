"""Ranks the sample candidates for one job: order, reasons, repeatability, and how much the weights matter.

    python scripts/rank_eval.py [--job-description ranking/job_description.md] [--out runs/rank_eval.json]

No model (INTERVIEWER_NO_LLM=1, keyword judge). Every candidate is interviewed in AI-only mode with the
personas of scripts/ai_only_eval.py (genuine, reader, silent), all for the same job. Then:

- all genuine: the ranking three times, and with the reports in every rotation and reversed: the same each time;
- one candidate silent or reader, the rest genuine: below every Author, above every Not Author, and the reason
  says Inconclusive and gives the position with authorship confirmed;
- sensitivity: the genuine ranking with other values of the weights in heuristics.py.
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

from interviewer import jd, ranker  # noqa: E402
from report_eval import interview  # noqa: E402

VARIANTS = [("as shipped", {}),
            ("code shown = 0", {"RANK_CODE_LEVEL": 0}),
            ("code shown = 2", {"RANK_CODE_LEVEL": 2}),
            ("plan to add capped at 1", {"RANK_ADDED_CAP": 1}),
            ("plan to add not capped", {"RANK_ADDED_CAP": 4}),
            ("claims cost nothing", {"RANK_CLAIM_COST": 0.0}),
            ("claims cost double", {"RANK_CLAIM_COST": 0.2, "RANK_CLAIM_COST_MAX": 1.0}),
            ("nice-to-have = must-have", {"REQUIREMENT_WEIGHT": {"must": 1.0, "nice": 1.0}}),
            ("nice-to-have = 0.25", {"REQUIREMENT_WEIGHT": {"must": 1.0, "nice": 0.25}})]


def order(result):
    return [r["candidate"] for r in result["ranking"]]


def with_values(values, job, reports):
    old = {k: getattr(ranker, k) for k in values}
    try:
        for k, v in values.items():
            setattr(ranker, k, v)
        return ranker.rank(job, reports)
    finally:
        for k, v in old.items():
            setattr(ranker, k, v)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", default=os.path.join(ROOT, "candidates"))
    ap.add_argument("--job-description", default=os.path.join(ROOT, "ranking", "job_description.md"))
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    folders = sorted(d for d in os.listdir(args.candidates) if os.path.isfile(
        os.path.join(args.candidates, d, "candidate.json")))
    with open(args.job_description, encoding="utf-8") as f:
        job = jd.parse(f.read())

    reports = {}
    with tempfile.TemporaryDirectory() as tmp:
        for cand in folders:
            for persona in ("genuine", "reader", "silent"):
                r = interview(os.path.join(args.candidates, cand), os.path.join(tmp, persona), persona,
                              args.job_description)
                # through JSON, as the harness passes them
                reports[cand, persona] = json.loads(json.dumps(r["report"]))

    def entries(changed=None, persona="genuine"):
        return [{"candidate": c, "report": reports[c, persona if c == changed else "genuine"]} for c in folders]

    checks = []
    t0 = time.time()
    base = ranker.rank(job, entries())
    seconds = time.time() - t0
    print("All genuine:\n")
    for i, r in enumerate(base["ranking"], 1):
        print("%d. %s  %.2f  %s" % (i, r["candidate"], r["points"], r["reason"]))
    text = json.dumps(base, sort_keys=True)
    inputs = [entries()] * 3 + [entries()[i:] + entries()[:i] for i in range(1, len(folders))] + [entries()[::-1]]
    checks.append(("same ranking in 3 runs and any input order",
                   all(json.dumps(ranker.rank(job, e), sort_keys=True) == text for e in inputs),
                   "%d rankings" % len(inputs)))
    checks.append(("every candidate once", sorted(order(base)) == folders, "%d candidates" % len(folders)))

    changed = {}
    for cand in folders:
        for persona in ("reader", "silent"):
            out = ranker.rank(job, entries(cand, persona))
            changed["%s/%s" % (cand, persona)] = out
            rows = out["ranking"]
            at = order(out).index(cand)
            if rows[at]["verdict"] == "Not Author":
                ok = all(r["verdict"] != "Author" for r in rows[at:])
            else:
                ok = rows[at]["verdict"] == "Inconclusive" and "Inconclusive, not Not Author" in rows[at]["reason"] \
                    and all(r["verdict"] != "Not Author" for r in rows[:at]) \
                    and all(r["verdict"] != "Author" for r in rows[at:]) \
                    and rows[at]["position_if_author"] <= at + 1
            checks.append(("%s %s, the rest genuine" % (cand, persona), ok, "position %d, %s%s" % (
                at + 1, rows[at]["verdict"], ", %d if confirmed" % rows[at]["position_if_author"]
                if rows[at]["position_if_author"] else "")))

    print("\n| weights | order |\n| --- | --- |")
    table = []
    for name, values in VARIANTS:
        out = with_values(values, job, entries())
        table.append([name, [(r["candidate"], r["points"]) for r in out["ranking"]]])
        print("| %s | %s |" % (name, ", ".join("%s (%.2f)" % (r["candidate"][-2:], r["points"])
                                               for r in out["ranking"])))
    print()
    for what, ok, detail in checks:
        print("%-4s %-46s %s" % ("ok" if ok else "FAIL", what, detail))
    print("\n%d of %d checks pass; one ranking takes %.4f s" % (sum(c[1] for c in checks), len(checks), seconds))
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w") as f:
            json.dump({"genuine": base, "changed": changed, "sensitivity": table,
                       "checks": [list(c) for c in checks]}, f, indent=1, sort_keys=True)


if __name__ == "__main__":
    main()
