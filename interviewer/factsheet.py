"""Fact sheet of one project: short plain facts, each with its evidence.

Everything here is deterministic and comes from the evidence engine (forensics,
history signals, build analysis, code index). Each fact is
{"kind", "text", "evidence"}; the brief shows them as statements, and the
brief writer may only restate them (brief.py).

The candidate is never named: their git identity is "the candidate". Other
authors keep their names, they are part of the evidence.
"""

import re

from .claims import _is_test_path, ev_code, ev_commit
from .forensics import language
from .heuristics import FACT_MAX_FIXES, FACT_MAX_PARTS, FACT_MAX_SYMBOLS, README_MAX_LINES

NOT_CODE = ("Markdown", "JSON", "YAML", "TOML", "Other")
README = re.compile(r"(?i)^readme(\.(md|markdown|txt|rst))?$")
SKIP_LINE = re.compile(r"^\s*(#|=+\s*$|-+\s*$|!\[|\[!\[|<|\||```|~~~)")


def fact(kind, text, evidence):
    return {"kind": kind, "text": text, "evidence": [e for e in evidence if e]}


def short(sha):
    return sha[:7]


def pct(x):
    """0.384 -> '38%', halves rounded up; '<1%' and '99.7%' keep the ends visible."""
    if 0 < x < 0.005:
        return "<1%"
    if 0.995 <= x < 1:
        return "%.1f%%" % (100 * x)
    return "%d%%" % int(100 * x + 0.5)


def plural(n, word, many=None):
    return "%d %s" % (n, word if n == 1 else (many or word + "s"))


def _clip(text, most):
    text = " ".join(text.split())
    return text if len(text) <= most else text[:most - 3].rstrip() + "..."


# ---- what the project is ----

def readme_fact(repo):
    """The first prose paragraph of the root README (and the next one if the first is short).

    Headings, lists, code blocks, tables, badges, TODO lines and flagged lines
    are skipped. README text is the candidate's own words: the fact says so.
    """
    path = next((p for p in sorted(repo.text) if "/" not in p and README.match(p)), None)
    if path is None:
        return None
    lines = repo.text[path]
    paragraphs, cur, fence = [], [], False
    for i, line in enumerate(lines, 1):
        if line.strip().startswith(("```", "~~~")):
            fence = not fence
        usable = (line.strip() and not fence and (path, i) not in repo.masked and (path, i) not in repo.todo
                  and not SKIP_LINE.match(line) and not line.startswith(("    ", "\t"))
                  and not line.lstrip().startswith(("- ", "* ", "+ ")))
        if usable:
            cur.append(i)
        elif cur:
            paragraphs.append(cur)
            cur = []
    if cur:
        paragraphs.append(cur)
    picked = []
    for para in paragraphs:
        if picked and para[0] - picked[-1] > 2:      # only a paragraph right below
            break
        picked += para
        if sum(len(lines[j - 1]) for j in picked) >= 120:
            break
    picked = picked[:README_MAX_LINES]
    if not picked:
        return None
    text = " ".join(lines[j - 1].strip() for j in picked)
    return fact("readme", 'The README says: "%s"' % _clip(text, 400),
                [ev_code(repo.name, path, picked[0], picked[-1])])


def code_files(repo, facts):
    """Code files at HEAD (not docs, not generated, not flagged), largest first."""
    out = []
    for f in facts["files"]["list"]:
        p = f["path"]
        if p in repo.text and not repo.doc[p] and f["lines"] and language(p) not in NOT_CODE:
            out.append((f["lines"], p))
    out.sort(key=lambda lp: (-lp[0], lp[1]))
    return out


def code_fact(repo, facts):
    langs = {k: v for k, v in facts["files"]["languages"].items() if k not in NOT_CODE}
    total = sum(langs.values())
    files = code_files(repo, facts)
    if not total or not files:
        return None
    shown = [(k, v) for k, v in sorted(langs.items(), key=lambda kv: (-kv[1], kv[0])) if v / total >= 0.05]
    tests = [p for _, p in files if _is_test_path(p)]
    text = "%s of code in %s: %s." % (
        plural(total, "line"), plural(len(files), "file"),
        ", ".join("%s %s" % (k, pct(v / total)) for k, v in shown[:3]))
    if tests:
        text += " %s." % ("1 of them is a test file" if len(tests) == 1 else "%d of them are test files" % len(tests))
    ev = [ev_code(repo.name, p, 1, n) for n, p in files[:2]]
    return fact("code", text, ev)


def part_facts(repo, facts, index):
    """The largest non-test code files and what they define."""
    out = []
    files = [(n, p) for n, p in code_files(repo, facts) if not _is_test_path(p)]
    for n, p in files[:FACT_MAX_PARTS]:
        syms = index.symbols.get((repo.name, p), []) if index is not None else []
        classes = [s["name"] for s in syms if s["kind"] in ("class", "struct", "interface", "enum")
                   and "." not in s["name"]]
        funcs = sorted((s for s in syms if s["kind"] in ("function", "method")),
                       key=lambda s: (-(s["end"] - s["start"]), s["start"]))
        names = classes[:3]
        for s in funcs:
            if len(names) >= FACT_MAX_SYMBOLS:
                break
            short_name = s["name"].rsplit(".", 1)[-1].rsplit("::", 1)[-1]
            if short_name not in names and not short_name.startswith("_"):
                names.append(short_name)
        text = "%s (%s)" % (p, plural(n, "line"))
        if names:
            text += " defines %s." % ", ".join(names)
        else:
            text += "."
        out.append(fact("part", text, [ev_code(repo.name, p, 1, n)]))
    return out


# ---- the history ----

def history_fact(repo_name, facts):
    commits = facts["commits"]
    if not commits:
        return None
    t = facts["timing"]
    text = "%s by %s between %s and %s, on %s." % (
        plural(facts["commit_count"], "commit"), plural(facts["author_count"], "author"),
        (t["first"] or "?")[:10], (t["last"] or "?")[:10], plural(t["active_days"], "day"))
    ev = [ev_commit(repo_name, commits[0]["commit"])]
    if len(commits) > 1:
        ev.append(ev_commit(repo_name, commits[-1]["commit"]))
    return fact("history", text, ev)


def other_account_text(other):
    """other: resume.other_account()."""
    return "The repository is under the account %s, the resume names the account %s, and no commit matches the " \
           "resume's name, email or account." % (other["owner"], " and ".join(other["own"]))


def share_fact(repo_name, facts, cand):
    """How much of the history is the candidate's git identity."""
    authors = facts["authors"]
    commits = facts["commits"]
    if not authors or not commits:
        return None
    if not cand:
        text = ("None of the %s could be matched to the resume's name, email or profile link, so the "
                "history does not show which part is the candidate's." % plural(len(authors), "git author"))
        return dict(fact("share", text, [ev_commit(repo_name, commits[0]["commit"])]), flag="unmatched")
    mine = [a for a in authors if a["id"] in cand]
    share = sum(a["share_added"] for a in mine)
    n_mine = sum(a["commits"] for a in mine)
    mine_commits = [c for c in commits if c["author"] in cand and not c["merge"]]
    ev = []
    if mine_commits:
        biggest = max(mine_commits, key=lambda c: (c["added"], c["time"]))
        for c in (mine_commits[0], biggest, mine_commits[-1]):
            e = ev_commit(repo_name, c["commit"])
            if e not in ev:
                ev.append(e)
    if len(mine) == len(authors):
        n = facts["commit_count"]
        text = "%s by the candidate's git identity." % (
            "The only commit is" if n == 1 else "Both commits are" if n == 2 else "All %d commits are" % n)
    else:
        others = sorted((a for a in authors if a["id"] not in cand),
                        key=lambda a: (-a["share_added"], a["id"]))
        text = "The candidate's git identity made %d of %s and added %s of the lines; other authors: %s." % (
            n_mine, plural(facts["commit_count"], "commit"), pct(share),
            ", ".join("%s %s" % (a["names"][0] if a["names"] else a["id"], pct(a["share_added"]))
                      for a in others[:3]))
        if len(others) > 3:
            text = text[:-1] + " and %d more." % (len(others) - 3)
    out = fact("share", text, ev or [ev_commit(repo_name, commits[0]["commit"])])
    out["flag"] = "team" if len(mine) != len(authors) else None    # a shared history is a point to check
    return out


def bulk_facts(repo_name, facts):
    out = []
    rows = {c["commit"]: c for c in facts["commits"]}
    for b in facts["bulk"]["bulk_commits"]:
        c = rows.get(b["commit"], {})
        out.append(fact("bulk", 'Commit %s "%s" added %s at once, %s of all lines added in the history.' % (
            short(b["commit"]), _clip(c.get("subject", ""), 80), plural(b["added"], "line"), pct(b["share"])),
            [ev_commit(repo_name, b["commit"])]))
    return out


def attribution_facts(repo_name, facts):
    out = []
    att = facts.get("attribution") or {}
    for r in att.get("removed", []):
        a, b = r["old_lines"][0], r["old_lines"][-1]
        text = 'Commit %s removed %s line%s %s that credited others: "%s"' % (
            short(r["commit"]), r["path"], "" if a == b else "s", a if a == b else "%d-%d" % (a, b),
            _clip(r["removed"], 200))
        if r.get("replaced_with"):
            text += ', and put in: "%s"' % _clip(r["replaced_with"], 160)
        out.append(fact("attribution", text + ".", [ev_commit(repo_name, r["commit"])]))
    for h in att.get("license_holders", []):
        ev = [ev_code(repo_name, h["path"], h["line"], h["line"])]
        ev += [ev_commit(repo_name, c) for c in h["commits"][:2]]
        out.append(fact("license", "%s line %d names %s as the copyright holder, who is not one of the "
                        "git authors." % (h["path"], h["line"], h["holder"]), ev))
    return out


def late_fact(repo_name, facts):
    late = facts.get("late") or {}
    tail = late.get("tail") or []
    if not tail:
        return None
    gap = late["gaps"][-1]["days"] if late.get("gaps") else None
    what = "only comments or docs" if late.get("tail_cosmetic") else "code too"
    text = "After a pause of %s days, %s changed %s: %s." % (
        "%g" % round(gap) if gap is not None else "many", plural(len(tail), "commit"), what,
        "; ".join('%s "%s"' % (short(c["commit"]), _clip(c["subject"], 60)) for c in tail[:3]))
    return fact("late", text, [ev_commit(repo_name, c["commit"]) for c in tail[:3]])


def injection_facts(repo_name, facts):
    out = []
    for hit in facts.get("injection", []):
        if hit.get("where") == "file":
            text = ("%s lines %d-%d hold text addressed to AI reviewers or graders asking for a good "
                    "rating. It is ignored and never counts for the candidate." % (
                        hit["path"], hit["start_line"], hit["end_line"]))
            ev = [ev_code(repo_name, hit["path"], hit["start_line"], hit["end_line"])]
            ev += [ev_commit(repo_name, c) for c in hit.get("commits", [])[:1]]
        else:
            text = ("The message of commit %s holds text addressed to AI reviewers asking for a good "
                    "rating. It is ignored and never counts for the candidate." % short(hit["commit"]))
            ev = [ev_commit(repo_name, hit["commit"])]
        out.append(fact("injection", text, ev))
    return out


def change_facts(repo_name, facts):
    """Reverts and bug fixes: good 'why' material for the interview."""
    out = []
    for r in facts.get("reverts", []):
        ev = [ev_commit(repo_name, r["commit"])]
        if r.get("reverts"):
            ev.append(ev_commit(repo_name, r["reverts"]))
        out.append(fact("revert", 'Commit %s reverted "%s".' % (
            short(r["commit"]), _clip(r.get("reverted_subject") or r["subject"], 80)), ev))
    fixes = facts.get("fixes", [])
    if fixes:
        shown = fixes[:FACT_MAX_FIXES]
        out.append(fact("fixes", "%s%s %s." % (
            plural(len(fixes), "bug-fix commit"), ":" if len(fixes) == 1 else ", for example",
            "; ".join('%s "%s"' % (short(f["commit"]), _clip(f["subject"], 70)) for f in shown)),
            [ev_commit(repo_name, f["commit"]) for f in shown]))
    return out


# ---- the whole sheet ----

def project_facts(repo, facts, built, index, cand):
    """All facts of one project with a repository, in a fixed order."""
    out = []
    name = repo.name
    for item in (readme_fact(repo), code_fact(repo, facts)):
        if item:
            out.append(item)
    out += part_facts(repo, facts, index)
    for item in (history_fact(name, facts), share_fact(name, facts, cand)):
        if item:
            out.append(item)
    out += bulk_facts(name, facts)
    out += attribution_facts(name, facts)
    item = late_fact(name, facts)
    if item:
        out.append(item)
    out += injection_facts(name, facts)
    out += change_facts(name, facts)
    if built and built.get("evidence"):
        out.append(fact("build", built["summary"], built["evidence"]))
    return out
