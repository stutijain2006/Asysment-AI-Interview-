"""Order every sample candidate's projects by relevance to the job description.

    python scripts/relevance_table.py [candidates_dir] [--jd path] [--out runs/relevance]

--jd uses one job description for every candidate (for example
ranking/job_description.md) instead of each candidate's own.
Writes <out>/<candidate>.json and prints the ordered list with the relevance
text and a requirement x project score table.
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
from interviewer import build, claims, codeindex, forensics, jd, relevance, resume  # noqa: E402


def run_candidate(folder, tmp, jd_path):
    with open(os.path.join(folder, "candidate.json")) as f:
        meta = json.load(f)
    with open(os.path.join(folder, "resume.txt"), encoding="utf-8") as f:
        parsed = resume.parse(f.read())
    with open(jd_path or os.path.join(folder, "job_description.md"), encoding="utf-8") as f:
        job = jd.parse(f.read())

    t0 = time.time()
    repos, built = {}, {}
    for r in meta["repos"]:
        dest = os.path.join(tmp, meta["id"], r["name"])
        clone(os.path.join(folder, r["bundle"]), dest)
        facts = forensics.analyse(dest, r["name"])
        repos[r["name"]] = claims.Repo(dest, r["name"], facts)
        built[r["name"]] = build.analyse(build_result(folder, r["name"]), dest)
    t1 = time.time()
    index = codeindex.Index([repos[n] for n in sorted(repos)])
    matched = resume.match(parsed["projects"], [{"name": n, "url": r["url"]} for n, r in
                                                zip([r["name"] for r in meta["repos"]], meta["repos"])])
    results = {}
    for p in parsed["projects"]:
        name = matched[p["name"]]
        if not name:
            continue
        repo = repos[name]
        cand = resume.candidate_authors(repo.facts["authors"], parsed, parsed["projects"])
        ctx = {"repo": repo, "index": index, "built": built[name], "cand": cand}
        results[p["name"]] = relevance.score_project(job["requirements"], ctx)
    t2 = time.time()
    ordered = relevance.order(parsed["projects"], results)
    return {
        "candidate": meta["id"], "job": job["title"], "vague": job["vague_reasons"],
        "requirements": job["requirements"],
        "order": ordered,
        "projects": [{"name": n, "repo": matched[n], "score": results[n]["score"] if n in results else 0.0,
                      "relevance": relevance.text(results[n], job["title"]) if n in results else
                      "No repository.", "requirements": results.get(n, {}).get("requirements", [])}
                     for n in ordered],
        "seconds": {"index": round(t2 - t1, 2), "prepare": round(t1 - t0, 2)},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("candidates", nargs="?", default=os.path.join(ROOT, "candidates"))
    ap.add_argument("--jd", default=None)
    ap.add_argument("--out", default=os.path.join(ROOT, "runs", "relevance"))
    args = ap.parse_args()
    folders = sorted(d for d in glob.glob(os.path.join(args.candidates, "*"))
                     if os.path.isfile(os.path.join(d, "candidate.json")))
    os.makedirs(args.out, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        for folder in folders:
            out = run_candidate(folder, tmp, args.jd)
            with open(os.path.join(args.out, out["candidate"] + ".json"), "w") as f:
                json.dump(out, f, indent=1, sort_keys=True, ensure_ascii=False)
                f.write("\n")
            print("\n### %s - %s%s\n" % (out["candidate"], out["job"],
                                         " (vague: %s)" % "; ".join(out["vague"]) if out["vague"] else ""))
            for k, p in enumerate(out["projects"], 1):
                print("%d. **%s** (%.2f): %s\n" % (k, p["name"], p["score"], p["relevance"]))
            names = [p["name"] for p in out["projects"]]
            print("| requirement | kind | " + " | ".join(names) + " |")
            print("| --- | --- |" + " --- |" * len(names))
            for i, req in enumerate(out["requirements"]):
                cells = []
                for p in out["projects"]:
                    r = p["requirements"][i] if p["requirements"] else None
                    cells.append("%.2f" % r["score"] if r else "-")
                print("| %s | %s | %s |" % (req["name"], req["kind"], " | ".join(cells)))
            print("\n(index %.2f s)" % out["seconds"]["index"], file=sys.stderr)


if __name__ == "__main__":
    main()
