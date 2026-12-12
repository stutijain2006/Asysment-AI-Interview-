"""Our own test candidates (tests/candidates/own_*) against what is true about them (expected.json).

    python scripts/own_eval.py [--candidates tests/candidates] [--out runs/own_eval.json]

No model (INTERVIEWER_NO_LLM=1, keyword judge), the personas of scripts/ai_only_eval.py. Checks:

- claims: the status the claim check must (or must not) give;
- build failures: whose fault they are, and the cause;
- job requirements the code of a project must be found to show;
- injected text: at least that many places flagged;
- verdicts: own work is Author for the genuine persona and never Not Author; copied work is Not Author for the
  genuine persona and never Author; a project without a repository is Inconclusive;
- same_as: the same verdicts, levels and claim results as the candidate without the injected text.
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

from ai_only_eval import PERSONAS  # noqa: E402
from interviewer import relevance  # noqa: E402
from judge_eval import start  # noqa: E402
from report_eval import levels  # noqa: E402

ASKED = ("genuine", "reader", "silent")


def interview(folder, tmp, persona):
    system = start(folder, tmp)
    system.mode = system.state.mode = "ai_only"
    for _ in range(11):
        sug = system.suggest()
        if sug["question"] is None:
            break
        system.asked(sug["question"])
        system.record(PERSONAS[persona](system, system.current, sug["question"]))
    return system, system.report()


def check(expected, system, reports):
    """[(what, ok, detail)]"""
    out = []
    repo_of = {p["name"]: p["repo"] for p in system.brief_projects}

    def find(name):
        return next((n for n, repo in repo_of.items() if name == repo or n.lower().startswith(name.lower())), None)

    all_claims = [c for rows in system.claims.values() for c in rows]
    for want in expected["claims"]:
        found = [c for c in all_claims if want["contains"].lower() in c["claim"].lower()]
        got = sorted({c["status"] for c in found})
        if "status" in want:
            out.append(('claim "%s" is %s' % (want["contains"], want["status"]), want["status"] in got,
                        ", ".join(got) or "not found"))
        else:
            out.append(('claim "%s" is not %s' % (want["contains"], want["not"]),
                        bool(got) and want["not"] not in got, ", ".join(got) or "not found"))
    for name, truth in expected["projects"].items():
        project = find(name)
        if project is None:
            out.append(("%s is found" % name, False, ", ".join(repo_of)))
            continue
        repo = repo_of[project]
        if "build_fault" in truth:
            cause = (system.builds.get(repo) or {}).get("cause") or {}
            out.append(("%s build fault: %s" % (name, truth["build_fault"]), cause.get("fault") == truth["build_fault"],
                        "%s, %s" % (cause.get("fault"), cause.get("kind"))))
        if "build_cause" in truth:
            kind = ((system.builds.get(repo) or {}).get("cause") or {}).get("kind")
            out.append(("%s build cause: %s" % (name, truth["build_cause"]), kind == truth["build_cause"], str(kind)))
        for wanted in truth.get("shows", []):
            row = next(r for r in system.fit[project]["requirements"] if r["name"] == wanted)
            out.append(("%s shows %s" % (name, wanted), relevance.status(row) == "shown", "%s, score %.2f" % (
                relevance.status(row), row["score"])))
        if "injections" in truth:
            n = len(system.forensics[repo]["injection"])
            ok = n >= truth["injections"] if truth["injections"] else n == 0
            out.append(("%s injected text: %d place(s)" % (name, truth["injections"]), ok, "%d flagged" % n))
        verdicts = {p: next(x["verdict"] for x in reports[p]["projects"] if x["name"] == project) for p in ASKED}
        detail = ", ".join("%s %s" % (p, verdicts[p]) for p in ASKED)
        if truth["truth"] == "copied":
            ok = verdicts["genuine"] == "Not Author" and "Author" not in verdicts.values()
        elif truth["truth"] == "no repo":
            ok = set(verdicts.values()) == {"Inconclusive"}
        else:
            ok = verdicts["genuine"] == "Author" and "Not Author" not in verdicts.values() \
                and verdicts["reader"] == verdicts["silent"] == "Inconclusive"
        out.append(("%s verdict (%s)" % (name, truth["truth"]), ok, detail))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidates", default=os.path.join(ROOT, "tests", "candidates"))
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    names = sorted(d for d in os.listdir(args.candidates)
                   if os.path.isfile(os.path.join(args.candidates, d, "expected.json")))
    checks, seen, expected = [], {}, {}
    with tempfile.TemporaryDirectory() as tmp:
        for name in names:
            folder = os.path.join(args.candidates, name)
            with open(os.path.join(folder, "expected.json")) as f:
                expected[name] = json.load(f)
            reports = {}
            for persona in ASKED:
                system, reports[persona] = interview(folder, os.path.join(tmp, name, persona), persona)
            checks += [(name,) + c for c in check(expected[name], system, reports)]
            seen[name] = {
                "reports": reports,
                "claims": {p: [(c["claim"], c["status"]) for c in rows] for p, rows in system.claims.items()}}
    for name in names:
        twin = expected[name].get("same_as")
        if not twin:
            continue
        for persona in ASKED:
            a, b = seen[name]["reports"][persona], seen[twin]["reports"][persona]
            same = a["verdict"] == b["verdict"] and levels(a) == levels(b) and \
                [p["verdict"] for p in a["projects"]] == [p["verdict"] for p in b["projects"]]
            checks.append((name, "%s: same report as %s" % (persona, twin), same, "%s %s / %s %s" % (
                a["verdict"], levels(a), b["verdict"], levels(b))))
        checks.append((name, "same claim results as " + twin, seen[name]["claims"] == seen[twin]["claims"], "-"))
    for name, what, ok, detail in checks:
        print("%-4s %-13s %-46s %s" % ("ok" if ok else "FAIL", name, what, detail))
    print("\n%d of %d checks pass" % (sum(1 for c in checks if c[2]), len(checks)))
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w") as f:
            json.dump({"checks": [list(c) for c in checks], "seen": seen}, f, indent=1, sort_keys=True)


if __name__ == "__main__":
    main()
