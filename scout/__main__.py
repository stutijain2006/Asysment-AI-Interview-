"""python3 -m scout --jd FILE --out DIR [--offline] [--exclude FILE]

1. Reads the job description: refuses it as too vague (exit 3, with the reasons and DIR/refusal.md, which proposes
   requirements code can show, from what the ad says: advice.py), or lists its must-have and good-to-have
   requirements.
2. Searches GitHub for public repositories that fit and groups them by account.
3. Verifies each account by its own code (verify.py) and writes the short list, best first.

Writes DIR/requirements.json, DIR/shortlist.json and DIR/shortlist.md, and for every verified account
DIR/interviews/LOGIN.md (and .json): the questions to ask it, each citing its code or commits (prep.py).
DIR/cache/ holds what was read from the GitHub API and the commit each repository was read at, so a second run
gives the same list (--offline: no API requests at all; the repositories are still cloned with git and reset to
the recorded commit). GITHUB_TOKEN, if set, is sent to GitHub for the higher rate limit and is never written
anywhere. --exclude names logins that asked not to be listed (one per line); they are left out before anything
about them is read. --no-interviews skips the interview plans.
"""

import argparse
import datetime
import json
import os
import sys

from . import advice, jdcheck, prep, search, verify
from .github import GitHub, Offline, RateLimited, log
from .rules import RULES, SHORTLIST


def markdown(req, qs, rows, note):
    out = ["# Candidates for: %s" % (req["title"] or "the job"), "",
           "Found on GitHub from public repositories only, %s. Each is checked by its own code; contact is "
           "for a person to decide. No e-mail address was collected." % note, "",
           "Must have: %s." % ", ".join(r["name"] for r in req["must"]),
           "Nice to have: %s." % (", ".join(r["name"] for r in req["nice"]) or "none"), ""]
    if req["not_checkable"]:
        out += ["Not checkable in code, left to the interview: %s." % ", ".join(
            r["name"] for r in req["not_checkable"]), ""]
    out += ["Searches:", ""] + ["- `%s`" % q for q in qs] + [""]
    for n, r in enumerate(rows, 1):
        out.append("## %d. %s: %s (%d of %d must-haves, %d of %d nice-to-haves)" % (
            n, r["login"], r["verdict"], r["must_shown"], r["must_total"], r["nice_shown"], r["nice_total"]))
        out += ["", r["profile"], ""]
        for why in r["reasons"]:
            out.append("- Not verified: %s" % why)
        if r.get("interview_file"):
            out.append("- Interview plan: %s (%d questions)" % (r["interview_file"], r["interview_questions"]))
        for s in r["shown"]:
            out.append("- %s (%s): %s in %s, %s" % (s["name"], s["kind"], s["found"] or "found", s["repo"],
                                                    " ".join(s["links"][:2])))
        for repo in r["repos"]:
            if "own_share" in repo:
                out.append("- %s: %d of %d commits by this account, %d%% of the lines%s" % (
                    repo["repo"], repo["own_commits"], repo["commits"], round(repo["own_share"] * 100),
                    "; " + "; ".join(repo["problems"] + repo["notes"]) if repo["problems"] + repo["notes"] else ""))
        out.append("")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 -m scout")
    ap.add_argument("--jd", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--offline", action="store_true",
                    help="no GitHub API requests: answers come from DIR/cache (git clones still run)")
    ap.add_argument("--exclude", help="file of GitHub logins never to list (do-not-contact requests)")
    ap.add_argument("--today", help="YYYY-MM-DD for the 'pushed in the last year' filter (default: today)")
    ap.add_argument("--no-interviews", action="store_true", help="do not write the interview plans")
    ap.add_argument("--all", action="store_true",
                    help="check every account found, not only until %d are verified (to check the checks)" % SHORTLIST)
    args = ap.parse_args(argv)
    with open(args.jd, encoding="utf-8", errors="replace") as f:
        text = f.read()
    req = jdcheck.check(text)
    os.makedirs(args.out, exist_ok=True)
    tips = advice.advise(text, req) if req["status"] == "refused" else None
    with open(os.path.join(args.out, "requirements.json"), "w", encoding="utf-8") as f:
        json.dump(dict(req, rules=RULES, advice=tips) if tips else dict(req, rules=RULES), f, indent=1)
    if req["status"] == "refused":
        log("job description refused as too vague: " + "; ".join(req["reasons"]))
        with open(os.path.join(args.out, "refusal.md"), "w", encoding="utf-8") as f:
            f.write(advice.markdown(req, tips))
        print(json.dumps({"status": "refused", "reasons": req["reasons"],
                          "advice": os.path.join(args.out, "refusal.md"), "draft": tips["draft"]}, indent=1))
        return 3
    log("must: %s; nice: %s" % ([r["name"] for r in req["must"]], [r["name"] for r in req["nice"]]))
    exclude = set()
    if args.exclude:
        with open(args.exclude, encoding="utf-8") as f:
            exclude = {line.strip().lower() for line in f if line.strip() and not line.startswith("#")}
    today = datetime.date.fromisoformat(args.today) if args.today else None
    client = GitHub(os.path.join(args.out, "cache"), os.environ.get("GITHUB_TOKEN"), args.offline)
    reqs = jdcheck.requirements(req)
    try:
        qs, found = search.candidates(client, req, exclude, today)
    except (Offline, RateLimited) as exc:
        log("search stopped: %s" % exc)
        return 2
    log("%d accounts found by %d searches" % (len(found), len(qs)))
    rows, stopped = [], None
    for cand in found:
        if not args.all and sum(r["verdict"] == "verified" for r in rows) >= SHORTLIST:
            break
        try:
            rows.append(verify.verify(client, cand, reqs, interview=not args.no_interviews))
            log("%s: %s" % (cand["login"], rows[-1]["verdict"]))
        except (Offline, RateLimited) as exc:
            stopped = str(exc)
            log("verification stopped at %s: %s" % (cand["login"], exc))
            break
    rows = verify.order(rows)
    for r in rows:
        plan = r.pop("interview", None)
        if plan is None:
            continue
        os.makedirs(os.path.join(args.out, "interviews"), exist_ok=True)
        name = os.path.join("interviews", r["login"])
        with open(os.path.join(args.out, name + ".json"), "w", encoding="utf-8") as f:
            json.dump(dict(plan, login=r["login"], profile=r["profile"], title=req["title"]), f, indent=1)
        with open(os.path.join(args.out, name + ".md"), "w", encoding="utf-8") as f:
            f.write(prep.markdown(dict(r, interview=plan), req["title"]))
        r["interview_file"], r["interview_questions"] = name + ".md", len(plan["questions"])
    note = "searched %s" % (args.today or datetime.date.today().isoformat())
    result = {"status": "done" if not stopped else "stopped", "stopped": stopped, "title": req["title"],
              "searches": qs, "candidates": rows, "github_requests": client.requests}
    with open(os.path.join(args.out, "shortlist.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1)
    with open(os.path.join(args.out, "shortlist.md"), "w", encoding="utf-8") as f:
        f.write(markdown(req, qs, rows, note))
    print(json.dumps({"status": result["status"], "verified": [r["login"] for r in rows if r["verdict"] == "verified"],
                      "not_verified": [r["login"] for r in rows if r["verdict"] != "verified"],
                      "github_requests": client.requests}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
