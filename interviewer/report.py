"""The final report: verdicts, skill levels, job fit and the heuristics list. No LLM.

Everything here is a rule over what start() found in the repositories and what
the judge found in the answers (interview.py keeps the turns):

- project verdict: Not Author only with strong repository evidence; Author when
  the history does not speak against it and the interview confirms it;
  Inconclusive otherwise (heuristics: project_verdict).
- overall verdict: any Not Author, else Author when one project is Author and
  nothing conflicts, else Inconclusive (overall_verdict).
- skill levels: the highest level the answers reached in each area
  (skill_level); job fit per JD requirement from the answers about it
  (job_fit_level).
- heuristics: every rule and threshold with the raw values of this candidate.

Every level and verdict cites the answer and the code it rests on; system.py
checks all evidence again before the report is returned.
"""

import re

from . import gitrepo, relevance
from .heuristics import (ANSWER_INJECTION, AREA_CLEAR_MIN_LEVEL, AUTHOR_MAX_QUESTION_LEVEL, AUTHOR_MIN_CONFIRMED,
                         BULK_MIN_LINES, FLAG_KINDS,
                         BULK_MIN_SHARE, COMMITTED_LATE_DAYS, FOLLOW_UP_MAX, HEURISTICS, JUDGE_HISTORY_KINDS,
                         JUDGE_SLOW_SECONDS, LATE_GAP_DAYS, LATE_TAIL_MAX_SHARE, NOT_AUTHOR_RULE, OWN_CONTRADICT,
                         OWN_SUPPORT, RELEVANCE_LEVELS)

SKILL_AREAS = ("ownership", "understanding", "design_reasoning")
LEVEL_WORDS = {1: "what it does", 2: "how it works", 3: "why it was done", 4: "how to extend it"}
# claim checks that are about who did the work; the others are about features, counts and dates
OWNERSHIP_CHECKS = ("ownership", "scope", "credit", "fix")
# questions about particular code or history: an answer to one can show a JD requirement that code shows. The
# opener ("what does it do") and the general extend question name no particular code.
CODE_KINDS = ("how", "fix", "decision", "revert", "own_commit", "missing_file", "build_error", "fit_shown", "own")
# how a job fit level was reached, in words (job_fit)
BASIS_WORDS = {"asked": "about it", "added": "how they would add it", "code": "about code that shows it",
               "history": "about the candidate's own commits", "design": "about a design decision"}
MAX_EVIDENCE = 8
BY_NAME = {h["name"]: h for h in HEURISTICS}


def _sha(sha):
    return sha[:7]


def _short(text, most):
    return text if len(text) <= most else text[:most].rstrip() + "..."


def _pct(x):
    """0.997 -> "99.7%", not "100%": a share that is not all of it is never shown as all of it."""
    v = 100 * x
    if round(v) in (0, 100) and v not in (0, 100):
        return "%.1f%%" % v
    return "%d%%" % round(v)


def _commit(repo, sha):
    return {"type": "commit", "repo": repo, "commit": sha}


def _code(repo, path, a, b=None):
    return {"type": "code", "repo": repo, "path": path, "start_line": a, "end_line": b or a}


def _add(out, items, most=MAX_EVIDENCE):
    """Append evidence objects not yet in out, up to most."""
    for e in items or []:
        if len(out) >= most:
            break
        if e not in out:
            out.append(e)
    return out


def plural(n, word, many=None):
    return "%d %s" % (n, word if n == 1 else many or word + "s")


# ---- the repository side ----

def repo_signals(repo, facts, cand, claims, built, other=None):
    """What the repository says about who wrote a project. facts: forensics.analyse(); cand: the candidate's
    author ids in it; claims: the brief's checked claims; built: build.analyse() or None."""
    sig = {"repo": repo, "share": None, "authors": 0, "copied": False, "copy_evidence": [], "flags": [],
           "own_contradicted": [], "other_contradicted": [], "own_supported": [], "identity": bool(cand),
           "other_account": None, "first_commit": None,
           "bulk": [], "strong_credit": [], "weak_credit": [], "holders": [], "late_tail": [], "injection": 0,
           "build": None}
    for c in claims:
        checks = c.get("checks") or []
        if c["status"] == "contradicted":
            own = any(k.split(":")[0] in OWNERSHIP_CHECKS and k.endswith(":contradict") for k in checks)
            (sig["own_contradicted"] if own else sig["other_contradicted"]).append(c)
        elif c["status"] == "verified" and any(k in ("ownership:support", "scope:support") for k in checks):
            sig["own_supported"].append(c)
    if built:
        sig["build"] = built
    if facts is None:
        return sig
    authors = facts["authors"]
    total = sum(a["added"] for a in authors)
    sig["authors"] = len(authors)
    if cand and total:
        sig["share"] = sum(a["added"] for a in authors if a["id"] in cand) / total
    sig["other_account"] = other
    sig["first_commit"] = facts["commits"][0]["commit"] if facts.get("commits") else None
    sig["bulk"] = facts["bulk"]["bulk_commits"]
    removed = facts["attribution"]["removed"]
    sig["strong_credit"] = [r for r in removed if r["strength"] == "strong"]
    sig["weak_credit"] = [r for r in removed if r["strength"] != "strong"]
    sig["holders"] = facts["attribution"]["license_holders"]
    sig["late_tail"] = facts["late"]["tail"] if facts["late"]["tail_cosmetic"] else []
    sig["injection"] = len(facts["injection"])

    ev = []
    for r in sig["strong_credit"]:
        _add(ev, [_commit(repo, r["commit"])])
    for b in sig["bulk"]:
        _add(ev, [_commit(repo, b["commit"])])
    for h in sig["holders"]:
        _add(ev, [_code(repo, h["path"], h["line"])])
    sig["copy_evidence"] = ev
    sig["copied"] = bool(sig["strong_credit"]) and bool(sig["bulk"] or sig["holders"])
    return sig


def copy_text(sig):
    parts = []
    for r in sig["strong_credit"]:
        parts.append('commit %s removed credit to %s from %s' % (
            _sha(r["commit"]), ", ".join(r["dropped"][:2]), r["path"]))
    for b in sig["bulk"]:
        parts.append("commit %s added %s, %s of all lines" % (_sha(b["commit"]), plural(b["added"], "line"),
                                                             _pct(b["share"])))
    for h in sig["holders"]:
        parts.append('%s line %d names "%s" as the copyright holder' % (h["path"], h["line"], h["holder"]))
    return "; ".join(parts)


# ---- the interview side ----

def confirmed(r):
    """An answer that shows the level it got: judged, at least AREA_CLEAR_MIN_LEVEL, not held back as
    unconfirmed, not insisting on what the repository does not show."""
    return (r["level"] is not None and r["level"] >= AREA_CLEAR_MIN_LEVEL and not r.get("unconfirmed")
            and not r.get("insists") and r["status"] == "judged")


def history_confirmed(r):
    """A confirmed answer to a history question that agrees with what the commit message records."""
    return confirmed(r) and r.get("kind") in JUDGE_HISTORY_KINDS and r.get("history") and bool(r.get("matches"))


def history_only_confirmed(r):
    """A confirmed answer that agrees with a point of the commit message no file of the final repository says:
    what only the author knows (judge.py, history_only)."""
    return history_confirmed(r) and bool(r.get("history_matches"))


def answer_evidence(r):
    """The answer quote first, then the code and commits it was judged against."""
    ev = r.get("evidence") or []
    return [e for e in ev if e["type"] == "answer"] + [e for e in ev if e["type"] != "answer"]


def project_turns(turns, name):
    return [t["judged"] for t in turns if t["judged"].get("project") == name]


# ---- verdicts ----

def project_verdict(project, sig, results):
    """{verdict, why, kind, evidence} for one project. kind: copied / other_account / confirmed / thin /
    conflict / no_repo."""
    # a claim or credit question asks whether the resume holds; a good answer to it is honesty, not authorship. A
    # question about what the candidate would do (how to add a requirement, what breaks with more users) can be
    # answered by anyone who read the code (AUTHOR_MAX_QUESTION_LEVEL)
    ok = [r for r in results if confirmed(r) and r.get("kind") not in FLAG_KINDS
          and (r.get("question_level") or 0) <= AUTHOR_MAX_QUESTION_LEVEL]
    insists = [r for r in results if r.get("insists")]
    admits = [r for r in results if r.get("insists") is False and r.get("kind") in ("claim", "credit")]
    asked = len(results)

    def out(verdict, kind, why, ev):
        return {"verdict": verdict, "kind": kind, "why": why, "evidence": ev[:MAX_EVIDENCE]}

    if sig is None or project.get("repo") is None:
        ev = []
        for r in ok:
            _add(ev, answer_evidence(r))
        return out("Inconclusive", "no_repo", "no repository was given, so the code cannot confirm it", ev)

    if sig["copied"]:
        # the candidate is heard first: no Not Author for a project the interview never asked about
        about = [r for r in results if r.get("kind") in ("claim", "credit", "bulk")
                 or (r.get("kind") == "own" and r["area"] == "ownership")]
        if not about:
            return out("Inconclusive", "conflict", "the repository shows copied work (%s), but the candidate was not "
                       "asked about it" % copy_text(sig), list(sig["copy_evidence"]))
        ev = []
        for r in (insists + admits + about)[:3]:
            _add(ev, [e for e in answer_evidence(r) if e["type"] == "answer"][:1])
        _add(ev, sig["copy_evidence"])
        why = "the repository shows copied work: %s" % copy_text(sig)
        if insists:
            why += "; in turn %d the answer still says it is the candidate's own" % insists[0]["turn"]
        elif admits:
            why += "; in turn %d the answer agrees it builds on that work" % admits[0]["turn"]
        return out("Not Author", "copied", why, ev)

    if sig["other_account"]:
        # someone else's account, and none of the commits is the candidate's: no answer about the code changes that
        other = sig["other_account"]
        why = "the repository is under the account %s, the resume names %s, and no commit matches the resume's name, " \
              "email or account" % (other["owner"], " and ".join(other["own"]))
        about = [r for r in results if r.get("kind") in ("identity", "claim", "credit", "bulk")
                 or (r.get("kind") == "own" and r["area"] == "ownership")]
        commits = [_commit(sig["repo"], sig["first_commit"])] if sig["first_commit"] else []
        if not about:
            return out("Inconclusive", "conflict", why + ", but the candidate was not asked about it", commits)
        ev = []
        for r in sorted(about, key=lambda r: r.get("kind") != "identity")[:2]:
            _add(ev, [e for e in answer_evidence(r) if e["type"] == "answer"][:1])
        _add(ev, commits)
        return out("Not Author", "other_account", why, ev)

    team_low = sig["authors"] > 1 and sig["share"] is not None and sig["share"] < OWN_CONTRADICT \
        and not sig["own_supported"]
    if team_low:
        ev = []
        for c in sig["own_contradicted"][:2]:
            _add(ev, c["evidence"])
        return out("Inconclusive", "conflict",
                   "the candidate added %s of the lines of a team repository and no claim is confirmed as "
                   "their part" % _pct(sig["share"]), ev)

    if not asked:
        return out("Inconclusive", "thin", "the interview did not reach this project", [])

    if insists and not ok:
        ev = []
        for r in insists:
            _add(ev, answer_evidence(r))
        return out("Inconclusive", "conflict",
                   "in turn %d the answer insists on a claim the repository does not show, and no answer about "
                   "the project is confirmed" % insists[0]["turn"], ev)

    # insisting that a part git blame gives to another author is the candidate's own: no Author from other answers
    # every answer about that claim must insist: the model also says "insists" on an honest follow-up answer that
    # names the part (own_02 with Qwen3-4B, day 17), and an answer that admits it settles the claim
    own_claims = {"claim:" + c["claim"] for c in sig["own_contradicted"]}
    admitted = {r.get("key") for r in results if r.get("insists") is False}
    insists_own = [r for r in insists if r.get("key") in own_claims and r.get("key") not in admitted]
    if insists_own:
        ev = []
        for r in insists_own:
            _add(ev, answer_evidence(r))
        return out("Inconclusive", "conflict",
                   "in turn %d the answer still says a part is the candidate's own work that git blame gives to "
                   "another author" % insists_own[0]["turn"], ev)

    strong = [r for r in ok if history_only_confirmed(r)]
    # answers judged against what the candidate's own commit messages record that no file of the final repository
    # says, and none agrees: whoever has the final code can explain it, but not what happened (the assisted persona,
    # doc/personas.md). A message that only says what the code says cannot tell author and reader apart.
    history = [r for r in results if r.get("history") and r.get("history_only")]
    if history and not strong:
        ev = []
        for r in history:
            _add(ev, [e for e in answer_evidence(r) if e["type"] == "answer"][:1])
        for r in history:
            _add(ev, [e for e in answer_evidence(r) if e["type"] == "commit"][:1])
        return out("Inconclusive", "thin",
                   "%s about the candidate's own commits (turn%s %s) agree%s with none of what only the commit "
                   "messages record, not the final code" % (
                       plural(len(history), "answer"), "" if len(history) == 1 else "s",
                       ", ".join(str(r["turn"]) for r in history), "s" if len(history) == 1 else ""), ev)
    enough = len(ok) >= AUTHOR_MIN_CONFIRMED and (sig["identity"] or strong)
    if enough:
        basis = strong or ok
        ev = []
        for r in basis[:2]:
            _add(ev, answer_evidence(r))
        for c in sig["own_supported"][:1]:
            _add(ev, c["evidence"])
        if sig["identity"] and sig["share"] is not None:
            why = "the candidate added %s of the lines, and %s confirm%s it (turn%s %s)" % (
                _pct(sig["share"]), plural(len(ok), "answer"), "s" if len(ok) == 1 else "",
                "" if len(ok) == 1 else "s", ", ".join(str(r["turn"]) for r in ok))
        else:
            why = "no git identity was found for the candidate, but %s about the history agree%s with the " \
                  "commit messages (turn%s %s)" % (plural(len(strong), "answer"), "s" if len(strong) == 1 else "",
                                                   "" if len(strong) == 1 else "s",
                                                   ", ".join(str(r["turn"]) for r in strong[:3]))
        if sig["own_contradicted"]:
            why += "; for the candidate's own part only: %s about the rest %s contradicted" % (
                plural(len(sig["own_contradicted"]), "claim"),
                "is" if len(sig["own_contradicted"]) == 1 else "are")
        return out("Author", "confirmed", why, ev)

    ev = []
    for r in results:
        _add(ev, [e for e in answer_evidence(r) if e["type"] == "answer"][:1])
    if not sig["identity"] and ok:
        why = "no git identity was found for the candidate, and no answer about the history agrees with the " \
              "commit messages"
    else:
        best = max((r["level"] or 0 for r in results), default=0)
        why = "%s about it, none confirmed at level %d or more%s" % (
            plural(asked, "answer"), AREA_CLEAR_MIN_LEVEL, " (best level %d)" % best if best else "")
    return out("Inconclusive", "thin", why, ev)


def overall_verdict(verdicts):
    """(verdict, evidence) from the project verdicts (list of (project, verdict dict))."""
    bad = [(p, v) for p, v in verdicts if v["verdict"] == "Not Author"]
    if bad:
        ev = []
        for _, v in bad:
            _add(ev, v["evidence"])
        return "Not Author", ev
    good = [(p, v) for p, v in verdicts if v["verdict"] == "Author"]
    conflict = [(p, v) for p, v in verdicts if v["kind"] == "conflict"]
    if good and not conflict:
        ev = []
        for _, v in good:
            _add(ev, v["evidence"][:4])
        return "Author", ev
    return "Inconclusive", []


# ---- levels ----

def skills(turns, verdicts):
    """{area: {level, evidence, why}}."""
    not_author = {p["name"] for p, v in verdicts if v["verdict"] == "Not Author"}
    out = {}
    for area in SKILL_AREAS:
        rs = [t["judged"] for t in turns if t["judged"]["area"] == area]
        counted = [r for r in rs if r["level"] is not None and r["status"] == "judged"]
        if area == "ownership":
            counted = [r for r in counted if confirmed(r) and r.get("project") not in not_author
                       and r.get("kind") not in FLAG_KINDS]
        counted = [r for r in counted if answer_evidence(r)]
        if counted:
            top = max(r["level"] for r in counted)
            best = [r for r in counted if r["level"] == top]
            ev = []
            for r in best[:2]:
                _add(ev, answer_evidence(r))
            out[area] = {"level": top, "evidence": ev,
                         "why": "level %d (%s) in turn%s %s" % (top, LEVEL_WORDS[top], "" if len(best) == 1 else "s",
                                                               ", ".join(str(r["turn"]) for r in best[:3]))}
        elif area == "ownership" and rs and all(r.get("kind") in FLAG_KINDS for r in rs):
            out[area] = {"level": None, "evidence": [],
                         "why": "asked only about resume claims (%s); those answers show whether the resume holds, "
                                "not ownership" % plural(len(rs), "turn")}
        elif rs:
            out[area] = {"level": None, "evidence": [],
                         "why": "asked in %s, no answer %s" % (
                             plural(len(rs), "turn"),
                             "was confirmed at level %d or more" % AREA_CLEAR_MIN_LEVEL if area == "ownership"
                             and any(r["level"] for r in rs) else "reached level 1")}
        else:
            out[area] = {"level": None, "evidence": [], "why": "not asked"}
    return out


DOC_PATH = re.compile(r"(^|/)(readme|changelog|license|licence|notice)(\.\w+)?$|\.(md|rst|txt)$", re.IGNORECASE)


def _spans(evidence):
    """Code ranges of an evidence list, docs left out: a README names everything, so it links nothing."""
    return [(e["repo"], e["path"], e["start_line"], e["end_line"]) for e in evidence or []
            if e["type"] == "code" and not DOC_PATH.search(e["path"])]


def _overlap(a, b):
    """True when two lists of code ranges share a line of the same file."""
    return any(x[0] == y[0] and x[1] == y[1] and x[2] <= y[3] and y[2] <= x[3] for x in a for y in b)


def _asks_for(req):
    """The concepts the requirement's label asks for ("Version control"), or its text when it has no label."""
    if not req.get("text"):
        return []
    return [name for name, _ in relevance.probes_for(req)[0]]


def own_code(repo, evidence, cand):
    """Did the candidate write what the first evidence item cites? Always in a repository with one author. In a
    team repository: a commit of theirs, or at least OWN_SUPPORT of the cited lines by git blame. A build result
    is the whole team's, so it counts for nobody."""
    if len(repo.facts["authors"]) <= 1:
        return True
    first = evidence[0] if evidence else {"type": None}
    if first["type"] == "commit":
        return repo.author_of.get(first["commit"]) in cand
    if first["type"] != "code":
        return False
    try:
        owners = repo.blame(first["path"])[first["start_line"] - 1:first["end_line"]]
    except gitrepo.GitError:
        return False
    return sum(repo.author_of.get(c) in cand for c in owners) >= OWN_SUPPORT * max(len(owners), 1)


def job_fit(job, turns, fit, projects, verdicts, mine=None):
    """One entry per JD requirement: {requirement, level, evidence, why, shown_in, own_in, basis, asked}.

    shown_in: the projects whose code shows it; own_in: those where the candidate wrote that code (mine(project
    name, evidence), see own_code; None: all of them).

    basis says which answers gave the level: "asked" (a question about the requirement), "added" (how the
    candidate would add it to a project that does not have it), "code" (a question about code that shows it),
    "history" (a question about the candidate's own commits, for a version control requirement) or "design" (a
    design question, for a design reasoning requirement). asked: the turns that were about the requirement."""
    not_author = {p["name"] for p, v in verdicts if v["verdict"] == "Not Author"}
    out = []
    for req in job["requirements"]:
        jd_quote = {"type": "job_description", "quote": req["quote"]}
        rows = {}
        for p in projects:
            for row in (fit.get(p["name"]) or {}).get("requirements", []):
                if row["requirement"] == req["id"]:
                    rows[p["name"]] = row
        shown = [n for n, row in rows.items() if relevance.status(row) != "missing" and n not in not_author]
        own_in = [n for n in shown if mine is None or mine(n, rows[n]["evidence"])]
        linked = []
        wants = _asks_for(req)
        for t in turns:
            r, q = t["judged"], t["plan"]
            direct = q.get("key") == "fit:" + req["id"] or (
                q.get("kind") == "own" and r["area"] == "job_fit" and
                re.search(r"(?i)\b%s\b" % re.escape(req["name"]), q["question"] or ""))
            row = rows.get(r.get("project"))
            # the question was about the very lines the relevance check found showing the requirement
            via_code = row is not None and relevance.status(row) != "missing" and q.get("kind") in CODE_KINDS and \
                _overlap(_spans(row["evidence"]), _spans(q.get("evidence")) + _spans(r.get("evidence")))
            own_work = r.get("project") not in not_author
            via_history = "Version control" in wants and own_work and history_confirmed(r)
            via_design = "Design reasoning" in wants and own_work and r["area"] == "design_reasoning"
            basis = ("added" if q.get("kind") == "fit_missing" else "asked") if direct else "code" if via_code else \
                "history" if via_history else "design" if via_design else None
            if basis and r["level"] is not None and r["status"] == "judged" and not r.get("insists") \
                    and answer_evidence(r):
                linked.append((r, basis))
        if linked:
            top = max(r["level"] for r, _ in linked)
            # at the same level an answer about real work comes before one about a change that was never made
            best = sorted(((r, how) for r, how in linked if r["level"] == top),
                          key=lambda x: (x[1] == "added", x[0]["turn"]))
            ev = []
            for r, _ in best[:2]:
                _add(ev, answer_evidence(r), MAX_EVIDENCE - 1)
            ev.append(jd_quote)
            why = "level %d in turn %d (%s)" % (top, best[0][0]["turn"], BASIS_WORDS[best[0][1]])
            out.append({"requirement": req["name"], "level": top, "evidence": ev, "why": why, "shown_in": shown,
                        "own_in": own_in, "basis": best[0][1], "asked": sorted({r["turn"] for r, _ in linked})})
            continue
        ev = [jd_quote]
        for n in shown:
            _add(ev, rows[n]["evidence"][:2], 5)
        asked = [t for t in turns if t["plan"].get("key") == "fit:" + req["id"]]
        why = "asked in turn %d, no level" % asked[0]["judged"]["turn"] if asked else \
            "not covered in the interview" + ("; the code of %s shows it" % " and ".join(shown) if shown else "")
        out.append({"requirement": req["name"], "level": None, "evidence": ev, "why": why, "shown_in": shown,
                    "own_in": own_in, "basis": None, "asked": [t["judged"]["turn"] for t in asked]})
    return out


# ---- heuristics with this candidate's values ----

# claim check -> the heuristic that declares its thresholds
CLAIM_HEURISTIC = {"tech": "claim_tech", "dependencies": "claim_tech", "keywords": "claim_keywords",
                   "ownership": "claim_ownership", "scope": "claim_ownership", "fix": "claim_ownership",
                   "tests": "claim_counts", "coverage": "claim_counts", "dates": "claim_dates",
                   "duration": "claim_dates", "number": "claim_docs", "credit": "removed_attribution"}
CLAIM_THRESHOLD = {
    "claim_tech": "used in code or config; contradicted only on a TODO line or, for tools a repo must contain, "
                  "absent everywhere",
    "claim_keywords": "%s of the content words, at least %d" % (
        "%d%%" % (100 * BY_NAME["claim_keywords"]["value"]["min_share"]),
        BY_NAME["claim_keywords"]["value"]["min_terms"]),
    "claim_ownership": "%d%% of the matching lines the candidate's, under %d%% someone else's; scope %d%%" % (
        100 * OWN_SUPPORT, 100 * OWN_CONTRADICT, 100 * BY_NAME["claim_ownership"]["value"]["scope"]),
    "claim_counts": "the build log's count; test definitions only a note",
    "claim_dates": "%d days of slack; a duration contradicted under %d%% of it" % (
        BY_NAME["claim_dates"]["value"]["slack_days"], 100 * BY_NAME["claim_dates"]["value"]["duration_min_share"]),
    "claim_docs": "README and docs never verify",
    "removed_attribution": "a commit removed strong credit to someone else",
}


def claim_heuristics(projects):
    """One entry per claim heuristic that checked this candidate's claims: how many checks, with what outcome."""
    seen = {}
    for p in projects:
        for c in p.get("claims") or []:
            for chk in c.get("checks") or []:
                kind, outcome = chk.split(":", 1)
                name = CLAIM_HEURISTIC.get(kind)
                if name:
                    seen.setdefault(name, {}).setdefault(outcome, 0)
                    seen[name][outcome] += 1
    out = []
    for name in sorted(seen):
        n = seen[name]
        words = {"support": "supported", "contradict": "contradicted", "info": "noted only"}
        raw = ", ".join("%d %s" % (n[k], words[k]) for k in ("support", "contradict", "info") if k in n)
        out.append(_h(name, raw, CLAIM_THRESHOLD[name],
                      "%s contradicted" % plural(n["contradict"], "claim check") if n.get("contradict")
                      else "nothing contradicted", "claim checks: %s" % name.replace("claim_", "").replace("_", " ")))
    return out

def _h(name, raw, threshold, verdict, label=None):
    return {"name": label or name, "raw_value": raw, "threshold": threshold, "verdict": verdict,
            "source": BY_NAME[name]["source"]}


def heuristics(ctx, sigs, verdicts, skill, fits):
    out = []
    for p in ctx["projects"]:
        sig = sigs.get(p["name"])
        repo, facts = p.get("repo"), ctx["forensics"].get(p.get("repo"))
        if sig is None or facts is None:
            continue
        generated = sum(c.get("generated_added") or 0 for c in facts.get("commits") or [])
        out.append(_h("generated_files", "%s: %s in generated files" % (repo, plural(generated, "added line")),
                      "%d file name patterns" % BY_NAME["generated_files"]["value"],
                      "not counted as written lines" if generated else "none", "generated files (%s)" % repo))
        largest = facts["bulk"].get("largest_commit")
        if largest:
            out.append(_h("bulk_commit", "%s: largest commit %s adds %d lines, %s of all added lines" % (
                repo, _sha(largest["commit"]), largest["added"], _pct(largest["share"])),
                "at least %d lines and %s" % (BULK_MIN_LINES, _pct(BULK_MIN_SHARE)),
                "single bulk commit" if sig["bulk"] else "no bulk commit", "bulk commit (%s)" % repo))
        removed = sig["strong_credit"] + sig["weak_credit"]
        out.append(_h("removed_attribution", "%s: %s removed, %s in the licence" % (
            repo, plural(len(removed), "credit"), plural(len(sig["holders"]), "other copyright holder")),
            "credit words, and a name or link that is gone from the file and is none of the authors",
            "removed credit: %s" % copy_text(sig) if removed or sig["holders"] else "no removed credit",
            "removed attribution (%s)" % repo))
        gap = facts["timing"]["longest_gap_days"]
        out.append(_h("late_commits", "%s: longest pause %.1f days, %s after the last long pause" % (
            repo, gap, plural(len(facts["late"]["tail"]), "commit")),
            "pause of %d days, tail at most %s of the commits" % (LATE_GAP_DAYS, _pct(LATE_TAIL_MAX_SHARE)),
            ("late tail of %s that only changes comments or docs" % plural(len(sig["late_tail"]), "commit"))
            if sig["late_tail"] else "late tail that changes code" if facts["late"]["tail"] else "no late tail",
            "late commits (%s)" % repo))
        late_n = len(facts["timing"].get("committed_late") or [])
        out.append(_h("committed_late", "%s: %s" % (repo, plural(late_n, "commit")), COMMITTED_LATE_DAYS,
                      "rewritten later" if late_n else "none rewritten later", "committed late (%s)" % repo))
        out.append(_h("injection", "%s: %s" % (repo, plural(sig["injection"], "text")),
                      "one strong pattern, or someone addressed + a request + praise within 4 lines",
                      "text addressed to an AI or a grader, ignored" if sig["injection"] else "none found",
                      "injection (%s)" % repo))
        if sig["share"] is not None:
            out.append(_h("claim_ownership", "%s: the candidate added %s of the lines (%s)" % (
                repo, _pct(sig["share"]), plural(sig["authors"], "author")),
                "%s or more the candidate's part, under %s someone else's" % (_pct(OWN_SUPPORT),
                                                                             _pct(OWN_CONTRADICT)),
                "sole author" if sig["authors"] == 1 else "team repository, %s confirmed as the candidate's part, "
                "%s contradicted" % (plural(len(sig["own_supported"]), "claim"),
                                     plural(len(sig["own_contradicted"]), "ownership claim")),
                "candidate's share of the lines (%s)" % repo))
        else:
            out.append(_h("claim_ownership", "%s: no git identity found for the candidate" % repo,
                          "email, user name from a resume link, or the full name", "ownership not judged from the "
                          "history", "candidate's share of the lines (%s)" % repo))
        b = sig["build"]
        if b:
            cause = b.get("cause") or {}
            out.append(_h("build_root_cause", "%s: %s%s" % (repo, b.get("status"), ", cause %s (%s)" % (
                cause.get("kind"), cause.get("fault")) if cause else ""), BY_NAME["build_root_cause"]["value"],
                "builds" if b.get("status") == "success" else "packaging slip, not missing work"
                if cause.get("fault") == "packaging" else "environment, not the candidate's code"
                if cause.get("fault") == "environment" else "failure in the code" if cause.get("fault") == "code"
                else "cause unknown, not counted", "build root cause (%s)" % repo))
        res = ctx["fit"].get(p["name"])
        if res:
            out.append(_h("project_relevance", "%s: %.2f" % (p["name"], res["score"]),
                          ", ".join("%s %.2f" % (w, s) for s, w in RELEVANCE_LEVELS if s),
                          "%s match" % relevance.level(res["score"]), "project relevance (%s)" % p["name"]))

    out += claim_heuristics(ctx["projects"])
    job = ctx["job"]
    out.append(_h("jd_requirements", "%s%s" % (plural(len(job["requirements"]), "requirement"),
                                               ", vague: " + "; ".join(job.get("vague_reasons") or [])
                                               if job.get("vague") else ""),
                  "at least %d requirements" % BY_NAME["jd_requirements"]["value"]["min_requirements"],
                  "vague job description" if job.get("vague") else "concrete requirements", "job requirements"))
    calls = ctx.get("brief_calls") or []
    kept, dropped = sum(c[2] for c in calls), sum(max(c[3], 0) for c in calls)
    out.append(_h("brief_citations", "%s kept, %s dropped in %s" % (
        plural(kept, "sentence"), dropped, plural(len(calls), "model call")) if calls else "no model: templates",
        "%d sentences per overview, %d in the summary, every number and quote in the cited facts" % (
            BY_NAME["brief_citations"]["value"]["overview_sentences"],
            BY_NAME["brief_citations"]["value"]["summary_sentences"]),
        "%s dropped as not backed by the facts" % plural(dropped, "sentence") if dropped
        else "every sentence backed" if calls else "templates only", "brief citations"))
    turns = ctx["turns"]
    rs = [t["judged"] for t in turns]
    levels = [r["level"] for r in rs if r["level"] is not None]
    out.append(_h("answer_level", "%s judged, %s with a level, %s confirmed" % (
        plural(len(rs), "answer"), len(levels), sum(confirmed(r) for r in rs)),
        "the level of the question asked is the cap; a record item needs 2 shared content words",
        "levels %s" % (", ".join(map(str, levels)) if levels else "none"), "answer levels"))
    by_kw = sum(r.get("method") == "keywords" for r in rs)
    out.append(_h("keyword_judge", "%s judged by the model, %d by keywords" % (
        plural(sum(r.get("method") == "llm" for r in rs), "answer"), by_kw),
        "%d s per model call" % JUDGE_SLOW_SECONDS,
        "keyword judge used" if by_kw else "model judge only" if rs else "no answers", "keyword judge"))
    flagged = sum(len(r.get("flagged") or []) for r in rs)
    out.append(_h("answer_injection", "%s left out of %s" % (plural(flagged, "sentence"), plural(len(rs), "answer")),
                  "%d answer patterns, one sentence at a time" % len(ANSWER_INJECTION),
                  "text addressed to the AI or a grader was left out" if flagged else "none found",
                  "answer injection"))
    found = [(r["disagrees"]["turn"], r["turn"]) for r in rs if r.get("disagrees")]
    out.append(_h("earlier_answers", ", ".join("turns %d and %d" % x for x in found) or "no pair found",
                  "same thing: more than %d%% of the words" % (100 * BY_NAME["earlier_answers"]["value"][
                      "same_thing_share"]), "disagree about who wrote it" if found else "none disagree",
                  "earlier answers"))
    out.append(_h("follow_ups", plural(ctx["follow_ups"], "follow-up"), FOLLOW_UP_MAX,
                  "%s of %d used" % (ctx["follow_ups"], FOLLOW_UP_MAX), "follow-ups"))
    planned = ctx["plan"]
    out.append(_h("interview_plan", "%s planned, %s asked" % (
        plural(len(planned), "question"), sum(1 for q in planned if q.get("used"))),
        "%d of 10 planned" % BY_NAME["interview_plan"]["value"]["planned"],
        "all four areas planned" if {q["area"] for q in planned} >= {"ownership", "understanding",
                                                                      "design_reasoning", "job_fit"}
        else "not every area planned", "interview plan"))
    if ctx["mode"] == "ai_only":
        out.append(_h("ai_only_stop", "%s asked; %s" % (plural(len(turns), "question"),
                                                       ctx.get("stop") or "no stop reason recorded"),
                      "areas clear at level %d, %d tries per area, 4 empty answers in a row" % (
                          AREA_CLEAR_MIN_LEVEL, BY_NAME["ai_only_stop"]["value"]["area_tries"]),
                      "ended on its own" if ctx.get("stop") else "ended at the question limit"
                      if len(turns) >= BY_NAME["follow_ups"]["value"]["max_questions"] else "ended from outside before that",
                      "AI-only stop"))
    for p, v in verdicts:
        out.append(_h("project_verdict", "%s: %s" % (p["name"], v["why"]),
                      "Not Author: %s; Author: %d confirmed answer at level %d+" % (
                          NOT_AUTHOR_RULE, AUTHOR_MIN_CONFIRMED, AREA_CLEAR_MIN_LEVEL),
                      v["verdict"], "project verdict (%s)" % p["name"]))
    counts = {}
    for _, v in verdicts:
        counts[v["verdict"]] = counts.get(v["verdict"], 0) + 1
    out.append(_h("overall_verdict", ", ".join("%d %s" % (n, k) for k, n in sorted(counts.items())) or "no projects",
                  BY_NAME["overall_verdict"]["value"], overall_verdict(verdicts)[0], "overall verdict"))
    for area in SKILL_AREAS:
        out.append(_h("skill_level", "%s: %s" % (area, skill[area]["why"]), "highest level of the area's answers",
                      "level %s" % skill[area]["level"] if skill[area]["level"] else "null",
                      "skill level (%s)" % area))
    covered = sum(f["level"] is not None for f in fits)
    out.append(_h("job_fit_level", "%d of %s with a level from the answers" % (covered, plural(len(fits),
                                                                                          "requirement")),
                  "an answer about the requirement or about code that shows it",
                  "%d null" % (len(fits) - covered), "job fit levels"))
    return out


# ---- summary ----

def summary(verdict, verdicts, skill, fits, sigs, ctx):
    turns = ctx["turns"]
    parts = []
    counts = {}
    for _, v in verdicts:
        counts[v["verdict"]] = counts.get(v["verdict"], 0) + 1
    parts.append("Verdict: %s, from %s in %s mode." % (
        verdict, plural(len(turns), "question"), ctx["mode"].replace("_", "-")))
    for p, v in verdicts:
        parts.append("%s: %s, %s." % (p["name"], v["verdict"], v["why"]))
    lv = []
    for area in SKILL_AREAS:
        s = skill[area]
        lv.append("%s %s" % (area.replace("_", " "), s["level"] if s["level"] else "null (%s)" % s["why"]))
    parts.append("Levels: %s." % "; ".join(lv))
    if fits:
        with_level = [f for f in fits if f["level"] is not None]
        shown_only = [f for f in fits if f["level"] is None and f["shown_in"]]
        text = "Job fit: %d of %s got a level from the answers" % (len(with_level), plural(len(fits), "requirement"))
        if with_level:
            text += " (%s)" % ", ".join("%s %d" % (f["requirement"], f["level"]) for f in with_level)
        if shown_only:
            text += "; %d%s %s shown in the code but not covered in the interview, so null" % (
                len(shown_only), " more" if with_level else "", "is" if len(shown_only) == 1 else "are")
        parts.append(text + ".")
    else:
        parts.append("Job fit: the job description lists no concrete requirements.")
    contra = [(p["name"], c) for p in ctx["projects"] for c in p.get("claims") or [] if c["status"] == "contradicted"]
    if contra:
        parts.append("%s contradicted by the repositories (%s)." % (
            plural(len(contra), "resume claim is", "resume claims are"),
            "; ".join('%s: "%s"' % (n, _short(c["claim"], 60)) for n, c in contra[:4])))
    for t in turns:
        d = t["judged"].get("disagrees")
        if d:
            parts.append("Turns %d and %d disagree about who wrote %s: \"%s\" and \"%s\"; no level or verdict was "
                         "changed for it." % (d["turn"], t["judged"]["turn"], t["plan"].get("project") or "the project",
                                              _short(d["before"].rstrip("."), 80), _short(d["now"].rstrip("."), 80)))
    notes = []
    for p in ctx["projects"]:
        sig = sigs.get(p["name"])
        if not sig:
            continue
        if sig["injection"]:
            notes.append("repository %s holds %s addressed to an AI or a grader; it was ignored and changes no "
                         "verdict" % (sig["repo"], plural(sig["injection"], "text")))
        if sig["late_tail"]:
            notes.append("repository %s has %s after a long pause that only change comments or docs" % (
                sig["repo"], plural(len(sig["late_tail"]), "commit")))
        b = sig["build"] or {}
        cause = b.get("cause") or {}
        if b.get("status") == "failure" and cause.get("fault") in ("packaging", "environment"):
            notes.append("the %s build failure is a %s problem (%s), not counted against ownership" % (
                sig["repo"], cause["fault"], cause.get("kind")))
    if notes:
        parts.append(" ".join(n[0].upper() + n[1:] + "." for n in notes))
    return " ".join(parts)


# ---- the report ----

def build(ctx):
    """The report dict. ctx: projects (the brief's: name, repo, claims, build_status), forensics, builds, cand
    ({repo: author ids}), fit, job, turns, plan, mode, follow_ups, stop, repos ({repo: claims.Repo})."""
    sigs = {}
    for p in ctx["projects"]:
        repo = p.get("repo")
        if repo is not None and repo in ctx["forensics"]:
            sigs[p["name"]] = repo_signals(repo, ctx["forensics"][repo], ctx["cand"].get(repo, []),
                                           p.get("claims") or [], ctx["builds"].get(repo),
                                           (ctx.get("other") or {}).get(repo))
    verdicts = []
    for p in ctx["projects"]:
        verdicts.append((p, project_verdict(p, sigs.get(p["name"]), project_turns(ctx["turns"], p["name"]))))
    verdict, evidence = overall_verdict(verdicts)
    skill = skills(ctx["turns"], verdicts)
    repos, repo_of = ctx.get("repos") or {}, {p["name"]: p.get("repo") for p in ctx["projects"]}

    def mine(name, ev):
        repo = repo_of.get(name)
        return repo in repos and own_code(repos[repo], ev, ctx["cand"].get(repo, []))

    fits = job_fit(ctx["job"], ctx["turns"], ctx["fit"], ctx["projects"], verdicts, mine)
    return {
        "verdict": verdict,
        "evidence": evidence,
        "summary": summary(verdict, verdicts, skill, fits, sigs, ctx),
        "projects": [{"name": p["name"], "repo": p.get("repo"), "verdict": v["verdict"], "evidence": v["evidence"],
                      "reason": v["why"],
                      "contradicted_claims": [c["claim"] for c in p.get("claims") or []
                                              if c["status"] == "contradicted"]} for p, v in verdicts],
        "skills": {a: {"level": skill[a]["level"], "evidence": skill[a]["evidence"], "reason": skill[a]["why"]}
                   for a in SKILL_AREAS},
        "job_fit": [{"requirement": f["requirement"], "level": f["level"], "evidence": f["evidence"],
                     "reason": f["why"], "shown_in_code": f["shown_in"],
                     "own_code": f["own_in"], "basis": f["basis"],
                     "asked_turns": f["asked"]} for f in fits],
        "heuristics": heuristics(ctx, sigs, verdicts, skill, fits),
    }
