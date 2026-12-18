"""Checking the candidate search (the bonus) by hand: what it calls shown, and why it leaves people out.

    python3 scripts/scout_audit.py dump RUN_DIR [--clones DIR]       the code behind every link, to read and label
    python3 scripts/scout_audit.py score LABELS RUN_DIR [RUN_DIR ...] the table of doc/scout.md from the labels

dump clones each listed repository at the commit the run read (into --clones, default runs/scout_audit/clones) and
prints, for every verified account, each requirement called shown with the lines its links point to, and for every
account left out, the reasons. A person reads that and writes LABELS, a JSON file:

    {"shown":   {"login|requirement name": "right" | "elsewhere" | "weak" | "wrong"},
     "reasons": {"login|owner/repo|reason": "right" | "wrong" | "unknown"}}

    right      the first link shows what the job asks for, in the account's own code
    elsewhere  it is true, but only a later link shows it
    weak       the links show something near it, not what the job asks for
    wrong      nothing linked shows it
    reasons    right: what the reason says is true of the repository; wrong: it is not; unknown: cannot be told
               from the repository alone (commits made with an e-mail address that is not on the account)

The labels name real accounts, so they stay in runs/ with the runs (not committed); the counts go in the doc.
"""

import argparse
import json
import os
import re
import subprocess
import sys

LINK = re.compile(r"https://github\.com/([^/]+)/([^/]+)/(blob|commit)/([0-9a-f]+)(?:/(.*)#L(\d+)-L(\d+))?")


def reason_kind(why):
    """"96% of its lines came in one commit (76cbd47)" -> "N% of its lines came in one commit"."""
    return re.sub(r"\d+%", "N%", re.sub(r" \(.*", "", why)).strip()


def shortlist(run):
    with open(os.path.join(run, "shortlist.json"), encoding="utf-8") as f:
        return json.load(f)


def checkout(clones, repo):
    path = os.path.join(clones, repo["repo"].replace("/", "__"))
    if not os.path.isdir(path):
        subprocess.run(["git", "clone", "-q", "--no-tags", "--single-branch", repo["url"], path], check=False)
    if repo.get("head"):
        subprocess.run(["git", "-C", path, "checkout", "-q", repo["head"]], check=False, capture_output=True)
    return path


def show(clones, url):
    m = LINK.match(url)
    if not m:
        return ["   (not a link: %s)" % url]
    path = os.path.join(clones, "%s__%s" % (m.group(1), m.group(2)))
    if m.group(3) == "commit":
        out = subprocess.run(["git", "-C", path, "show", "--stat", "--format=%s%n%b", m.group(4)],
                             capture_output=True, text=True).stdout
        return ["   commit %s" % m.group(4)[:7]] + ["     " + x for x in out.splitlines()[:8]]
    a, b = int(m.group(6)), int(m.group(7))
    try:
        with open(os.path.join(path, m.group(5)), encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError as exc:
        return ["   %s: %s" % (m.group(5), exc)]
    out = ["   %s lines %d-%d" % (m.group(5), a, b)]
    for i in range(max(1, a - 2), min(len(lines), max(a, b) + 2) + 1)[:14]:
        out.append("   %5d %s" % (i, lines[i - 1][:150]))
    return out


def dump(run, clones):
    os.makedirs(clones, exist_ok=True)
    data = shortlist(run)
    for c in data["candidates"]:
        print("#" * 20, c["login"], c["verdict"])
        for repo in c["repos"]:
            if repo.get("head"):
                checkout(clones, repo)
            for why in repo["problems"]:
                print("reason %s|%s|%s: %s" % (c["login"], repo["repo"], reason_kind(why), why))
        for s in c["shown"]:
            print("shown %s|%s (%s): %s" % (c["login"], s["name"], s["kind"], s["found"]))
            for url in s["links"]:
                print("\n".join(show(clones, url)))


def score(labels_file, runs):
    with open(labels_file, encoding="utf-8") as f:
        labels = json.load(f)
    shown = {"must": {}, "nice": {}}
    reasons = {}
    missing = []
    verified = accounts = 0
    for run in runs:
        for c in shortlist(run)["candidates"]:
            accounts += 1
            verified += c["verdict"] == "verified"
            for s in c["shown"]:
                key = "%s|%s" % (c["login"], s["name"])
                label = labels["shown"].get(key)
                if label is None:
                    missing.append(key)
                    continue
                shown[s["kind"]][label] = shown[s["kind"]].get(label, 0) + 1
            if c["verdict"] != "verified":
                for repo in c["repos"]:
                    for why in repo["problems"]:
                        kind = reason_kind(why)
                        key = "%s|%s|%s" % (c["login"], repo["repo"], kind)
                        label = labels["reasons"].get(key)
                        if label is None:
                            missing.append(key)
                            continue
                        reasons.setdefault(kind, {})
                        reasons[kind][label] = reasons[kind].get(label, 0) + 1
    print("%d accounts checked, %d verified" % (accounts, verified))
    print()
    print("| shown | right | elsewhere | weak | wrong |")
    print("| --- | --- | --- | --- | --- |")
    for kind in ("must", "nice"):
        row = shown[kind]
        print("| %s-have (%d) | %d | %d | %d | %d |" % (kind, sum(row.values()), row.get("right", 0),
                                                       row.get("elsewhere", 0), row.get("weak", 0),
                                                       row.get("wrong", 0)))
    print()
    print("| reason left out | right | wrong | unknown |")
    print("| --- | --- | --- | --- |")
    for kind in sorted(reasons):
        row = reasons[kind]
        print("| %s | %d | %d | %d |" % (kind, row.get("right", 0), row.get("wrong", 0), row.get("unknown", 0)))
    if missing:
        print("\nnot labelled: " + ", ".join(missing))
    return 1 if missing else 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python3 scripts/scout_audit.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dump")
    d.add_argument("run")
    d.add_argument("--clones", default=os.path.join("runs", "scout_audit", "clones"))
    s = sub.add_parser("score")
    s.add_argument("labels")
    s.add_argument("runs", nargs="+")
    args = ap.parse_args(argv)
    if args.cmd == "dump":
        dump(args.run, args.clones)
        return 0
    return score(args.labels, args.runs)


if __name__ == "__main__":
    sys.exit(main())
