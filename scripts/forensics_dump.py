"""Run git forensics and the build analyser on every sample repo, one JSON each.

    python scripts/forensics_dump.py [candidates_dir] [--out runs/forensics]

Each bundle is cloned into a temp folder first (the harness does the same).
Output: <out>/<candidate>/<repo>.json and <repo>.build.json, plus a summary
table on stdout.
Run it twice and diff the folders to check the output is reproducible.
"""

import argparse
import glob
import json
import os
import subprocess
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from interviewer import build, forensics  # noqa: E402


def clone(bundle, dest):
    subprocess.run(["git", "clone", "-q", bundle, dest], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def candidate_dir(bundle):
    return os.path.dirname(os.path.dirname(bundle))


def build_result(folder, name):
    """The build_results entry for a repo, with the paths start() would get."""
    with open(os.path.join(folder, "candidate.json")) as f:
        entries = json.load(f)["build_results"]
    entry = dict(next(e for e in entries if e["repo"] == name))
    entry["build_log_path"] = os.path.join(folder, entry.pop("build_log"))
    out = entry.pop("run_output")
    entry["run_output_path"] = os.path.join(folder, out) if out else None
    return entry


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("candidates", nargs="?", default=os.path.join(ROOT, "candidates"))
    ap.add_argument("--out", default=os.path.join(ROOT, "runs", "forensics"))
    args = ap.parse_args()

    bundles = sorted(glob.glob(os.path.join(args.candidates, "*", "repos", "*.bundle")))
    if not bundles:
        sys.exit("no bundles found under %s" % args.candidates)

    header = ("candidate", "repo", "commits", "authors", "top share", "largest commit",
              "first commit", "bulk", "span days", "reverts", "fixes",
              "attribution removed", "foreign licence", "late tail", "injection",
              "build", "tests", "secs")
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for bundle in bundles:
            candidate = os.path.basename(os.path.dirname(os.path.dirname(bundle)))
            name = os.path.basename(bundle)[:-len(".bundle")]
            repo = os.path.join(tmp, candidate, name)
            clone(bundle, repo)

            t0 = time.time()
            facts = forensics.analyse(repo, name)
            built = build.analyse(build_result(candidate_dir(bundle), name), repo)
            secs = time.time() - t0

            os.makedirs(os.path.join(args.out, candidate), exist_ok=True)
            with open(os.path.join(args.out, candidate, name + ".json"), "w") as f:
                json.dump(facts, f, indent=1, sort_keys=True, ensure_ascii=False)
                f.write("\n")
            with open(os.path.join(args.out, candidate, name + ".build.json"), "w") as f:
                json.dump(built, f, indent=1, sort_keys=True, ensure_ascii=False)
                f.write("\n")

            top = facts["authors"][0] if facts["authors"] else {"share_added": 0}
            b = facts["bulk"]
            rows.append((
                candidate, name, facts["commit_count"], facts["author_count"],
                "%.0f%%" % (100 * top["share_added"]),
                "%d (%.0f%%)" % (b["largest_commit"]["added"], 100 * b["largest_commit"]["share"]),
                "%d (%.0f%%)" % (b["first_commit"]["added"], 100 * b["first_commit"]["share"]),
                len(b["bulk_commits"]), facts["timing"]["span_days"],
                len(facts["reverts"]), len(facts["fixes"]),
                len(facts["attribution"]["removed"]), len(facts["attribution"]["license_holders"]),
                "%d%s" % (len(facts["late"]["tail"]), " cosmetic" if facts["late"]["tail_cosmetic"] else ""),
                len(facts["injection"]),
                built["status"] + (" (%s, %s)" % (built["cause"]["kind"], built["cause"]["fault"])
                                   if built["cause"] else ""),
                sum(t["total"] for t in built["tests"]) if built["tests"] else "-",
                "%.2f" % secs,
            ))

    print("| " + " | ".join(header) + " |")
    print("|" + " --- |" * len(header))
    for r in rows:
        print("| " + " | ".join(str(x) for x in r) + " |")
    print("\nwrote %d repos to %s" % (len(rows), args.out), file=sys.stderr)


if __name__ == "__main__":
    main()
