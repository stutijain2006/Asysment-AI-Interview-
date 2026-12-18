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
from interviewer.relevance import LANGS, status

from . import prep
from .github import log
from .rules import BULK_SHARE, CLONE_SECONDS, COMMIT_PAGES, CREDIT_LINE, LICENCE_WORDING, NOT_OWN_CODE, OWN_SHARE

LANG_EXT = {".py": "Python", ".java": "Java", ".js": "JavaScript", ".mjs": "JavaScript", ".jsx": "JavaScript",
            ".ts": "TypeScript", ".tsx": "TypeScript", ".cpp": "C++", ".cc": "C++", ".cxx": "C++", ".hpp": "C++",
            ".hh": "C++", ".h": "C++", ".rs": "Rust", ".go": "Go"}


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


def same_account(author, login):
    """A git identity that is the account although GitHub did not link its commits: its GitHub no-reply address
    (12345+login@users.noreply.github.com), or the login as its name, the rule the interviews use for a resume link."""
    login = login.lower()
    for e in author["emails"]:
        e = e.lower()
        if e.endswith("@users.noreply.github.com") and e.split("@")[0].split("+")[-1] == login:
            return True
    return any(n.strip().lower() == login for n in author["names"])


def is_bot(author):
    return any(n.lower().endswith("[bot]") for n in author["names"])


def credit_dropped(finding, login):
    """The names a strong removed-credit finding drops from a line that gives credit ("Copyright (c) 2024 Ann Lee",
    "based on the course by ..."), other than the account's own. The interviews' detector also fires on a README
    section that was rewritten while a credit word stood somewhere in it; on public repositories that was every
    case read (doc/scout.md), so here only a credit line that loses a name counts against the account."""
    own = "github.com/%s/" % login.lower()
    out = []
    for t in finding.get("dropped", []):
        for line in finding.get("removed", "").splitlines():
            m = CREDIT_LINE.search(line)
            # the name comes after the credit words: "based on the course by Ann Lee", not "Blue/Green Deployment:
            # port selection based on the API version"
            if m and line.find(t, m.start()) >= 0 and own not in t.lower() and t not in out:
                out.append(t)
    return out


def not_own_code(path):
    """Vendored, generated or tool files: not something the account shows a skill with."""
    return bool(NOT_OWN_CODE.search(path))


def check_links(row, repo, head, facts):
    """Evidence links of one requirement, without vendored, generated and configuration files. A language
    requirement links to the largest file of that language the account's repository holds outside them."""
    kept = [e for e in row["evidence"] if e.get("type") == "commit" or not not_own_code(e.get("path") or "")]
    langs = [d for d in row.get("detectors") or [] if d in LANGS][:1]
    if langs:
        # a language is shown by files in it, not by the HTML page or the CI file next to them
        exts = {e for e, lang in LANG_EXT.items() if lang == langs[0]}
        kept = [e for e in kept if os.path.splitext(e.get("path") or "")[1] in exts]
        files = sorted((f for f in facts["files"]["list"] if f["lines"] and not not_own_code(f["path"])
                        and os.path.splitext(f["path"])[1] in exts), key=lambda f: (-f["lines"], f["path"]))
        if not files:
            return []
        if not kept:
            kept = [claims.ev_code(None, files[0]["path"], 1, min(20, files[0]["lines"]))]
    return [x for x in (link(repo, head, e) for e in kept) if x]


def found_text(row, links):
    """What was found, unless it names a file that was left out (then the first file that is linked)."""
    phrase = row["phrase"]
    gone = [e.get("path") for e in row["evidence"] if e.get("path") and not_own_code(e["path"])]
    if phrase and any(g in phrase for g in gone):
        files = [x.split("/blob/", 1)[1].split("/", 1)[1].split("#")[0] for x in links if "/blob/" in x]
        phrase = "in %s" % files[0] if files else None
    return phrase


def for_interview(facts, counted):
    """The facts the interview plan is made from, with credit read the way this check reads it: a removed credit only
    when a credit line lost another author's name (the rest were README rewrites and the account's own licence), and
    no licence holder from vendored code or from the licence's own wording ("license to reproduce, prepare
    Derivative Works of", line 70 of an Apache licence)."""
    att = facts.get("attribution") or {}
    holders = [h for h in att.get("license_holders", []) if not not_own_code(h["path"])
               and not LICENCE_WORDING.search(h["holder"])]
    return dict(facts, attribution=dict(att, removed=counted, license_holders=holders))


def check_repo(repo, shas, reqs, workdir, pin=None):
    """One repository: the account's share of it, flags, and the requirements shown, with links."""
    name = repo["full_name"].split("/")[1]
    path = os.path.join(workdir, repo["full_name"].replace("/", "__"))
    out = {"repo": repo["full_name"], "url": repo["html_url"], "language": repo.get("language"), "problems": [],
           "notes": []}
    try:
        clone(repo["clone_url"], path)
    except (subprocess.SubprocessError, OSError) as exc:
        out["problems"].append("could not be read (%s)" % str(exc)[:120])
        return out
    if pin:     # a rerun reads the commit the first run read, so its result and links are the same
        try:
            subprocess.run(["git", "-C", path, "reset", "--quiet", "--hard", pin], check=True, capture_output=True)
        except subprocess.SubprocessError:
            out["problems"].append("the commit read before (%s) is no longer in it: its history was rewritten, so "
                                   "this run cannot repeat the first" % pin[:7])
            return out
    try:
        facts = forensics.analyse(path, name)
    except (subprocess.SubprocessError, OSError, RuntimeError) as exc:
        out["problems"].append("could not be read (%s)" % str(exc)[:120])
        return out
    head = facts["head"]
    mine = set(shas)
    login = repo["full_name"].split("/")[0]
    ids = sorted({r["author"] for r in facts["commits"] if r["commit"] in mine} |
                 {a["id"] for a in facts["authors"] if same_account(a, login)})
    # lines written by bots (github-actions[bot] updating data files) are nobody's work
    bots = sum(a["added"] for a in facts["authors"] if is_bot(a) and a["id"] not in ids)
    total = facts["bulk"]["total_added"] - bots
    own_added = sum(a["added"] for a in facts["authors"] if a["id"] in ids)
    out.update(head=head, commits=facts["commit_count"],
               own_commits=sum(1 for r in facts["commits"] if r["author"] in ids),
               own_share=round(own_added / total, 3) if total > 0 else 0.0)
    if not ids:
        out["problems"].append("none of its commits are linked to this account")
    elif out["own_share"] < OWN_SHARE:
        out["problems"].append("the account wrote %d%% of its lines" % round(out["own_share"] * 100))
    for b in facts["bulk"]["bulk_commits"]:
        if b["author"] in ids and b["share"] >= BULK_SHARE:
            out["problems"].append("%d%% of its lines came in one commit (%s)" % (round(b["share"] * 100),
                                                                                b["commit"][:7]))
    # As in the interviews' report, only strong removed credit counts against the account, and here only when a
    # credit line lost a name that is not the account's; the injection patterns also match instructions for AI tools
    # that many public repositories now carry, so a person looks at them.
    removed = facts["attribution"]["removed"]
    login = repo["full_name"].split("/")[0]
    strong = [(f, credit_dropped(f, login)) for f in removed if f.get("strength") == "strong"]
    counted = [(f, names) for f, names in strong if names]
    if counted:
        out["problems"].append("a commit removed credit to another author (%s: %s)" % (
            counted[0][0]["commit"][:7], ", ".join(counted[0][1][:2])))
    elif removed:
        out["notes"].append("README or licence text with credit words was replaced (%s), to read before contact"
                            % removed[0]["commit"][:7])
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
    out["requirements"] = []
    for r in fit["requirements"]:
        links = check_links(r, repo, head, facts)
        row = {"id": r["requirement"], "name": r["name"], "kind": r["kind"], "status": status(r), "score": r["score"],
               "found": found_text(r, links), "links": links}
        if row["status"] == "shown" and not links:
            row["status"] = "partly"
            row["note"] = "found only in vendored, generated or configuration files"
        out["requirements"].append(row)
    # for the interview plan (prep.py), while the clone is still there; taken out before anything is written
    out["_prep"] = {"repo": repo, "head": head, "obj": repo_obj, "facts": for_interview(facts, [f for f, _ in counted]),
                    "fit": fit, "ids": ids}
    return out


def verify(client, cand, reqs, workdir=None, interview=False):
    """The account with its checked repositories and a verdict: verified / not verified, with the reasons. With
    interview, a verified account also gets the questions to ask it (prep.py), made before the clones go."""
    own_tmp = workdir is None
    workdir = workdir or tempfile.mkdtemp(prefix="scout-")
    repos = []
    try:
        for repo in cand["repos"]:
            shas = client.commits_by(repo["full_name"], cand["login"], COMMIT_PAGES)
            pins = getattr(client, "pins", None)
            repos.append(check_repo(repo, shas, reqs, workdir, pins.get(repo["full_name"]) if pins else None))
            if pins is not None and repos[-1].get("head"):
                client.pin(repo["full_name"], repos[-1]["head"])
        result = verdict(cand, repos, reqs)
        if interview and result["verdict"] == "verified":
            try:
                result["interview"] = prep.plan(cand["login"], [r["_prep"] for r in repos if counts(r)], reqs)
            except Exception as exc:     # the short list must still come out
                log("interview plan for %s failed: %s" % (cand["login"], exc))
    finally:
        for r in repos:
            r.pop("_prep", None)
        if own_tmp:     # the clones hold commit e-mail addresses: nothing of them is kept
            shutil.rmtree(workdir, ignore_errors=True)
    return result


def counts(repo):
    """A repository that counts as the account's own work: no problem found, and its code could be read."""
    return not repo["problems"] and bool(repo.get("requirements"))


def verdict(cand, repos, reqs):
    counted = [r for r in repos if counts(r)]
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
