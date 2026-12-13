"""Check one found account the way the interviews check an applicant: clone its repositories and run the evidence
engine on them (interviewer/forensics, claims.Repo, codeindex, relevance).

What decides: which commits are the account's (from the GitHub API, by login), how much of the code those commits
wrote, whether it arrived in one commit, whether a commit removed credit to another author (strong signs only),
and which of the JD's requirements the detectors find in the code, with file and line. Text addressed to automated
readers is a note for the person who reads the list, not a reason to leave someone out.
"""

import os
import shutil
import subprocess
import tempfile

from interviewer import claims, codeindex, forensics, relevance
from interviewer.relevance import status

from .rules import BULK_SHARE, CLONE_SECONDS, COMMIT_PAGES, OWN_SHARE


def clone(url, dest):
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    subprocess.run(["git", "clone", "--quiet", "--no-tags", "--single-branch", url, dest], check=True,
                   env=env, timeout=CLONE_SECONDS, stdin=subprocess.DEVNULL, capture_output=True)


def link(repo, head, ev):
    """A GitHub link for a code evidence object, at the commit that was read."""
    if ev.get("type") == "code":
        return "%s/blob/%s/%s#L%d-L%d" % (repo["html_url"], head, ev["path"], ev["start_line"], ev["end_line"])
    if ev.get("type") == "commit":
        return "%s/commit/%s" % (repo["html_url"], ev["commit"])
    return None


def check_repo(repo, shas, reqs, workdir, pin=None):
    """One repository: the account's share of it, flags, and the requirements shown, with links."""
    name = repo["full_name"].split("/")[1]
    path = os.path.join(workdir, repo["full_name"].replace("/", "__"))
    out = {"repo": repo["full_name"], "url": repo["html_url"], "language": repo.get("language"), "problems": [],
           "notes": []}
    try:
        clone(repo["clone_url"], path)
        if pin:     # a rerun reads the commit the first run read, so its result and links are the same
            subprocess.run(["git", "-C", path, "reset", "--quiet", "--hard", pin], check=True, capture_output=True)
        facts = forensics.analyse(path, name)
    except (subprocess.SubprocessError, OSError, RuntimeError) as exc:
        out["problems"].append("could not be read (%s)" % str(exc)[:120])
        return out
    head = facts["head"]
    mine = set(shas)
    ids = sorted({r["author"] for r in facts["commits"] if r["commit"] in mine})
    total = facts["bulk"]["total_added"]
    own_added = sum(a["added"] for a in facts["authors"] if a["id"] in ids)
    out.update(head=head, commits=facts["commit_count"],
               own_commits=sum(1 for r in facts["commits"] if r["commit"] in mine),
               own_share=round(own_added / total, 3) if total else 0.0)
    if not ids:
        out["problems"].append("none of its commits are linked to this account")
    elif out["own_share"] < OWN_SHARE:
        out["problems"].append("the account wrote %d%% of its lines" % round(out["own_share"] * 100))
    for b in facts["bulk"]["bulk_commits"]:
        if b["author"] in ids and b["share"] >= BULK_SHARE:
            out["problems"].append("%d%% of its lines came in one commit (%s)" % (round(b["share"] * 100),
                                                                                b["commit"][:7]))
    # As in the interviews' report, only strong removed credit counts against the account; the injection patterns
    # also match instructions for AI tools that many public repositories now carry, so a person looks at them.
    strong = [f for f in facts["attribution"]["removed"] if f.get("strength") == "strong"]
    if strong:
        out["problems"].append("a commit removed credit to another author (%s)" % strong[0]["commit"][:7])
    elif facts["attribution"]["removed"]:
        out["notes"].append("README text was replaced (weak sign of removed credit, %s)"
                            % facts["attribution"]["removed"][0]["commit"][:7])
    if facts["injection"]:
        out["notes"].append("text addressed to automated readers in %s, to read before contact" % ", ".join(
            sorted({h.get("path") or "a commit message" for h in facts["injection"]})[:3]))
    try:
        repo_obj = claims.Repo(path, name, facts)
        index = codeindex.Index([repo_obj])
        fit = relevance.score_project(reqs, {"repo": repo_obj, "index": index, "built": None, "cand": ids})
    except Exception as exc:     # one odd repository must not stop the run
        out["problems"].append("its code could not be indexed (%s)" % str(exc)[:120])
        return out
    out["requirements"] = [{
        "id": r["requirement"], "name": r["name"], "kind": r["kind"], "status": status(r), "score": r["score"],
        "found": r["phrase"], "links": [x for x in (link(repo, head, e) for e in r["evidence"]) if x]}
        for r in fit["requirements"]]
    return out


def verify(client, cand, reqs, workdir=None):
    """The account with its checked repositories and a verdict: verified / not verified, with the reasons."""
    own_tmp = workdir is None
    workdir = workdir or tempfile.mkdtemp(prefix="scout-")
    try:
        repos = []
        for repo in cand["repos"]:
            shas = client.commits_by(repo["full_name"], cand["login"], COMMIT_PAGES)
            pins = getattr(client, "pins", None)
            repos.append(check_repo(repo, shas, reqs, workdir, pins.get(repo["full_name"]) if pins else None))
            if pins is not None and repos[-1].get("head"):
                client.pin(repo["full_name"], repos[-1]["head"])
    finally:
        if own_tmp:     # the clones hold commit e-mail addresses: nothing of them is kept
            shutil.rmtree(workdir, ignore_errors=True)
    counted = [r for r in repos if not r["problems"] and r.get("requirements")]
    shown = {}
    for r in counted:
        for q in r["requirements"]:
            if q["status"] == "shown" and q["id"] not in shown:
                shown[q["id"]] = dict(q, repo=r["repo"])
    must_ids = [q["id"] for q in reqs if q["kind"] == "must"]
    nice_ids = [q["id"] for q in reqs if q["kind"] == "nice"]
    must = [i for i in must_ids if i in shown]
    nice = [i for i in nice_ids if i in shown]
    reasons = []
    if not counted:
        reasons.append("no repository counts as the account's own work: " + "; ".join(
            "%s: %s" % (r["repo"], ", ".join(r["problems"]) or "no code") for r in repos))
    elif not must:
        reasons.append("its own code shows none of the must-have requirements")
    return {"login": cand["login"], "profile": cand["profile"], "found_by": cand["hits"],
            "verdict": "not verified" if reasons else "verified", "reasons": reasons,
            "must_shown": len(must), "must_total": len(must_ids), "nice_shown": len(nice), "nice_total": len(nice_ids),
            "shown": [shown[i] for i in must + nice], "repos": repos}


def order(results):
    """Verified first, then more must-haves shown, more nice-to-haves, found by more searches, then the login."""
    return sorted(results, key=lambda r: (r["verdict"] != "verified", -r["must_shown"], -r["nice_shown"],
                                          -r["found_by"], r["login"].lower()))
