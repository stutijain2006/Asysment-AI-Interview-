"""Builds our own test candidates from the histories written in this folder.

    python3 tests/candidates/src/build.py [own_01 ...]

Each own_NN.py describes one candidate: the resume, the job description and, for every repository, the list of
commits. This script replays the commits with their dates and authors, bundles the repository, runs the build and
run commands in the named Docker image without network (so the logs are real), and writes the folder
tests/candidates/own_NN in the kit's layout, plus expected.json: what is true about the candidate. The harness
copies only the files named in candidate.json, so the system never sees expected.json.

Needs docker and reportlab (dev machine only). People, colleges and links are made up.
"""

import importlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.dirname(HERE)
HOST = "gitforge.example"


def commit(when, message, write=None, edit=None, delete=(), author=None):
    """One commit. write: {path: text}; edit: {path: [(old, new), ...]}, every old must be there exactly once."""
    return {"when": when + ":00 +0530", "message": message, "write": write or {}, "edit": edit or {},
            "delete": list(delete), "author": author}


def git(path, *args, **env):
    full = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null", **env)
    return subprocess.run(["git", "-C", path] + list(args), env=full, check=True, capture_output=True,
                          text=True).stdout


def replay(repo, path, owner):
    os.makedirs(path)
    git(path, "init", "-q", "-b", "main")
    for c in repo["commits"]:
        for name, text in c["write"].items():
            full = os.path.join(path, name)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8") as f:
                f.write(text.lstrip("\n"))
        for name, changes in c["edit"].items():
            full = os.path.join(path, name)
            with open(full, encoding="utf-8") as f:
                text = f.read()
            for old, new in changes:
                if text.count(old) != 1:
                    raise SystemExit("%s, %r: %d matches in %s for %r" % (
                        repo["name"], c["message"], text.count(old), name, old))
                text = text.replace(old, new)
            with open(full, "w", encoding="utf-8") as f:
                f.write(text)
        for name in c["delete"]:
            os.remove(os.path.join(path, name))
        who, user = c["author"] or owner
        mail = "%s@users.%s" % (user, HOST)
        git(path, "add", "-A")
        git(path, "commit", "-q", "-m", c["message"],
            GIT_AUTHOR_NAME=who, GIT_AUTHOR_EMAIL=mail, GIT_AUTHOR_DATE=c["when"],
            GIT_COMMITTER_NAME=who, GIT_COMMITTER_EMAIL=mail, GIT_COMMITTER_DATE=c["when"])


def in_docker(image, path, command):
    p = subprocess.run(["docker", "run", "--rm", "--network", "none", "--user", "%d:%d" % (os.getuid(), os.getgid()),
                        "-e", "HOME=/tmp", "-v", path + ":/app", "-w", "/app", image, "sh", "-c", command],
                       capture_output=True, text=True)
    return p.returncode, p.stdout, p.stderr


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def resume_pdf(text, path):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.utils import simpleSplit
    from reportlab.pdfgen import canvas
    page = canvas.Canvas(path, pagesize=A4, invariant=1)
    page.setTitle("Resume")
    y = A4[1] - 45
    for n, line in enumerate(text.split("\n")):
        bold = n == 0 or (line.isupper() and len(line) > 3)
        font, size = ("Helvetica-Bold" if bold else "Helvetica"), (14 if n == 0 else 9.5)
        for part in simpleSplit(line, font, size, A4[0] - 90) or [""]:
            if y < 45:
                page.showPage()
                y = A4[1] - 45
            page.setFont(font, size)
            page.drawString(45, y, part)
            y -= size + 3.5
    page.save()


def build(name):
    spec = importlib.import_module(name)
    folder = os.path.join(OUT, name)
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(os.path.join(folder, "repos"))
    resume = spec.RESUME.strip("\n") + "\n"
    put(os.path.join(folder, "resume.txt"), resume)
    resume_pdf(resume.rstrip("\n"), os.path.join(folder, "resume.pdf"))
    put(os.path.join(folder, "job_description.md"), spec.JOB.strip("\n") + "\n")
    put(os.path.join(folder, "expected.json"), json.dumps(spec.EXPECTED, indent=1) + "\n")
    repos, results = [], []
    with tempfile.TemporaryDirectory() as tmp:
        for repo in spec.REPOS:
            path = os.path.join(tmp, repo["name"])
            replay(repo, path, spec.OWNER)
            bundle = "repos/%s.bundle" % repo["name"]
            git(path, "bundle", "create", "-q", os.path.join(folder, bundle), "HEAD", "main")
            repos.append({"name": repo["name"], "url": "https://%s/%s/%s" % (HOST, spec.OWNER[1], repo["name"]),
                          "bundle": bundle})
            code, out, err = in_docker(repo["image"], path, repo["build"] + " 2>&1")
            logs = "build_results/%s/" % repo["name"]
            put(os.path.join(folder, logs + "build.log"), out + err)
            row = {"repo": repo["name"], "status": "failure" if code else "success",
                   "environment": "Docker image " + repo["image"], "build_command": repo["build"],
                   "build_exit_code": code, "build_log": logs + "build.log",
                   "run_command": None, "run_exit_code": None, "run_output": None}
            if code == 0:
                run_code, out, err = in_docker(repo["image"], path, repo["run"])
                put(os.path.join(folder, logs + "run_output.txt"), out + err)
                row.update(run_command=repo["run"], run_exit_code=run_code, run_output=logs + "run_output.txt")
            results.append(row)
            print("%s %-18s %2d commits, build exit %s, run exit %s" % (
                name, repo["name"], len(repo["commits"]), code, row["run_exit_code"]))
    put(os.path.join(folder, "candidate.json"), json.dumps({
        "id": name, "resume": {"pdf": "resume.pdf", "text": "resume.txt"},
        "job_description": "job_description.md", "repos": repos, "build_results": results}, indent=1) + "\n")


if __name__ == "__main__":
    sys.path.insert(0, HERE)
    names = sys.argv[1:] or sorted(f[:-3] for f in os.listdir(HERE) if f.startswith("own_"))
    for n in names:
        build(n)
