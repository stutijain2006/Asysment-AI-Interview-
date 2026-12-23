"""A candidate folder (the kit's layout) for a real person: their resume PDF and git repositories.

    python3 scripts/make_candidate.py real_01 --resume resume.pdf --out ../real_candidates
        --repo pothole-detection-yolo=https://github.com/user/pothole-detection-yolo
        [--job ranking/job_description.md] [--image python:3.12.7-slim-bookworm]
        [--build "python -m compileall ."] [--run "python -m unittest"]

--repo can be given more than once; the part after "=" is a link or a folder on this computer (its committed state is
taken, nothing in it is changed). The build and run commands are run for every repository in a container without
network, so the logs are real. Keep the folder outside this repository: it holds personal data. Needs pdftotext,
git and docker.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests", "candidates", "src"))

from build import in_docker, put  # noqa: E402
from harness.candidate import read_candidate  # noqa: E402
from interviewer import resume  # noqa: E402


def git(*args):
    subprocess.run(["git"] + list(args), check=True, stdout=subprocess.DEVNULL)


def add_repo(folder, tmp, name, source, args):
    """Bundles one repository and builds it. Returns its entries for repos and build_results."""
    path = os.path.join(tmp, name)
    git("clone", "-q", "--no-hardlinks", source, path)
    git("-C", path, "checkout", "-q", "-B", "main")         # the kit wants HEAD and main
    git("-C", path, "bundle", "create", "-q", os.path.join(folder, "repos", name + ".bundle"), "HEAD", "main")
    logs = "build_results/%s/" % name
    code, out, err = in_docker(args.image, path, args.build)
    put(os.path.join(folder, logs + "build.log"), "$ %s\n%s%s" % (args.build, out, err))
    row = {"repo": name, "status": "failure" if code else "success", "environment": "Docker image " + args.image,
           "build_command": args.build, "build_exit_code": code, "build_log": logs + "build.log",
           "run_command": None, "run_exit_code": None, "run_output": None}
    if code == 0:
        code, out, err = in_docker(args.image, path, args.run)
        put(os.path.join(folder, logs + "run_output.txt"), "$ %s\n%s%s" % (args.run, out, err))
        row.update(run_command=args.run, run_exit_code=code, run_output=logs + "run_output.txt")
    url = source if re.match(r"https?://", source) else "https://local.example/" + name
    return {"name": name, "url": re.sub(r"\.git$", "", url), "bundle": "repos/%s.bundle" % name}, row


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("id")
    ap.add_argument("--resume", required=True)
    ap.add_argument("--repo", action="append", default=[], metavar="NAME=LINK_OR_FOLDER")
    ap.add_argument("--job", default=os.path.join(ROOT, "ranking", "job_description.md"))
    ap.add_argument("--out", required=True)
    ap.add_argument("--image", default="python:3.12.7-slim-bookworm")
    ap.add_argument("--build", default="python -m compileall .")
    ap.add_argument("--run", default="python -m unittest")
    args = ap.parse_args()
    folder = os.path.abspath(os.path.join(args.out, args.id))
    if os.path.exists(folder):
        sys.exit("%s is already there" % folder)
    if (folder + os.sep).startswith(ROOT + os.sep):
        sys.exit("--out must be outside the repository, the folder holds personal data")
    os.makedirs(os.path.join(folder, "repos"))
    shutil.copy(args.resume, os.path.join(folder, "resume.pdf"))
    shutil.copy(args.job, os.path.join(folder, "job_description.md"))
    text = os.path.join(folder, "resume.txt")
    subprocess.run(["pdftotext", "-layout", os.path.join(folder, "resume.pdf"), text], check=True,
                   stderr=subprocess.DEVNULL)
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for item in args.repo:
            name, _, source = item.partition("=")
            rows.append(add_repo(folder, tmp, name, source, args))
    put(os.path.join(folder, "candidate.json"), json.dumps({
        "id": args.id, "resume": {"pdf": "resume.pdf", "text": "resume.txt"},
        "job_description": "job_description.md", "repos": [r for r, _ in rows],
        "build_results": [b for _, b in rows]}, indent=2) + "\n")
    with open(text, encoding="utf-8", errors="replace") as f:
        parsed = resume.parse(f.read())
    found = resume.match(parsed["projects"], [r for r, _ in rows])
    print("name on the resume: %s" % parsed["name"])
    for p in parsed["projects"]:
        print("project: %s, %d claims, repository: %s" % (p["name"], len(p["claims"]), found[p["name"]] or "none"))
    for _, b in rows:
        print("build of %s: %s, run: exit code %s" % (b["repo"], b["status"], b["run_exit_code"]))
    problems = read_candidate(folder)[1]
    print("\n".join("PROBLEM: " + p for p in problems) or "the folder is valid: %s" % folder)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
