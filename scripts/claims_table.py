"""Parse every sample resume, match projects to repos and check every claim.

    python scripts/claims_table.py [candidates_dir] [--out runs/claims]

Writes <out>/<candidate>.json (projects, matches, claims with notes) and prints
a markdown table of all claims. Run it twice and diff to check it is reproducible.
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

from forensics_dump import build_result, clone  # noqa: E402
from interviewer import build, claims, forensics, resume  # noqa: E402

MARK = {"verified": "verified", "contradicted": "**contradicted**", "unverifiable": "unverifiable"}


def run_candidate(folder, tmp):
    with open(os.path.join(folder, "candidate.json")) as f:
        meta = json.load(f)
    with open(os.path.join(folder, "resume.txt"), encoding="utf-8") as f:
        parsed = resume.parse(f.read())

    repos = []
    for r in meta["repos"]:
        dest = os.path.join(tmp, meta["id"], r["name"])
        clone(os.path.join(folder, r["bundle"]), dest)
        repos.append({"name": r["name"], "url": r["url"], "path": dest})
    matched = resume.match(parsed["projects"], repos)

    out = {"candidate": meta["id"], "injection": parsed["injection"], "projects": []}
    for p in parsed["projects"]:
        name = matched[p["name"]]
        repo = built = None
        texts = []
        cand = []
        if name:
            path = next(r["path"] for r in repos if r["name"] == name)
            facts = forensics.analyse(path, name)
            result = build_result(folder, name)
            built = build.analyse(result, path)
            texts = [("build_log", build.read_text(result["build_log_path"])),
                     ("run_output", build.read_text(result["run_output_path"]))]
            cand = resume.candidate_authors(facts["authors"], parsed, parsed["projects"])
            repo = claims.Repo(path, name, facts)
        t0 = time.time()
        checked = claims.check_project(p, repo, built, texts, cand)
        out["projects"].append({
            "name": p["name"], "repo": name, "tagline": p["tagline"],
            "dates": p["dates"]["text"] if p["dates"] else None,
            "candidate_authors": cand, "claims": checked, "seconds": round(time.time() - t0, 2),
        })
    unmatched = sorted({r["name"] for r in repos} - set(matched.values()))
    out["unmatched_repos"] = unmatched
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("candidates", nargs="?", default=os.path.join(ROOT, "candidates"))
    ap.add_argument("--out", default=os.path.join(ROOT, "runs", "claims"))
    args = ap.parse_args()

    folders = sorted(d for d in glob.glob(os.path.join(args.candidates, "*")) if
                     os.path.isfile(os.path.join(d, "candidate.json")))
    os.makedirs(args.out, exist_ok=True)
    print("| candidate | project | repo | claim | status | why |")
    print("| --- | --- | --- | --- | --- | --- |")
    counts = {}
    with tempfile.TemporaryDirectory() as tmp:
        for folder in folders:
            out = run_candidate(folder, tmp)
            with open(os.path.join(args.out, out["candidate"] + ".json"), "w") as f:
                json.dump(out, f, indent=1, sort_keys=True, ensure_ascii=False)
                f.write("\n")
            for p in out["projects"]:
                for c in p["claims"]:
                    counts[c["status"]] = counts.get(c["status"], 0) + 1
                    print("| %s | %s | %s | %s | %s | %s |" % (
                        out["candidate"][-2:], p["name"], p["repo"] or "-",
                        c["claim"].replace("|", "/").replace("\n", " "), MARK[c["status"]],
                        (c.get("note") or "").replace("|", "/")[:220]))
    print("\n%s" % ", ".join("%s %d" % kv for kv in sorted(counts.items())), file=sys.stderr)


if __name__ == "__main__":
    main()
