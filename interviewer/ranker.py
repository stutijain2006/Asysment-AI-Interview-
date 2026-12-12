"""Ranks the candidates of one job from their final reports. No LLM.

A fixed sort key (heuristics: rank_order, rank_job_fit, rank_claims):

1. the overall verdict: Author, then Inconclusive, then Not Author;
2. job fit points: the mean level over the job's requirements, minus a little
   for every resume claim the repositories contradict;
3. the sum of the ownership, understanding and design reasoning levels;
4. the candidate id, only so that a tie comes out the same on every run.

Nothing else in a report is used: not its texts, how many projects there are
or how long the answers were. For an Inconclusive candidate the reason also
says what position they would take if their authorship was confirmed, which is
where the uncertainty matters.
"""

from .heuristics import (HEURISTICS, RANK_ADDED_CAP, RANK_CLAIM_COST, RANK_CLAIM_COST_MAX, RANK_CODE_LEVEL,
                         RANK_VERDICTS, REQUIREMENT_WEIGHT)

SKILL_AREAS = ("ownership", "understanding", "design_reasoning")
BY_NAME = {h["name"]: h for h in HEURISTICS}


def _dict(x):
    return x if isinstance(x, dict) else {}


def _list(x):
    return [i for i in x if isinstance(i, dict)] if isinstance(x, list) else []


def _level(x):
    return x if isinstance(x, int) and not isinstance(x, bool) and 1 <= x <= 4 else None


def _names(names, most=3):
    return ", ".join(names[:most]) + (" and %d more" % (len(names) - most) if len(names) > most else "")


def requirements(job, reports):
    """[(name, weight)] of the job. When the job description has none, the requirements the reports name."""
    reqs = [(r["name"], REQUIREMENT_WEIGHT[r["kind"]]) for r in (job or {}).get("requirements", [])]
    if reqs:
        return reqs
    names = {str(f.get("requirement")) for r in reports for f in _list(_dict(r.get("report")).get("job_fit"))}
    return [(n, REQUIREMENT_WEIGHT["must"]) for n in sorted(names)]


# ---- one candidate ----

def fit_rows(report, reqs, confirmed):
    """One {name, weight, credit, level, how} per requirement. confirmed: the projects whose code counts.

    how: level (an answer), added (an answer about adding it), failed (asked, no level), code (not asked, the
    candidate's code in a confirmed project shows it), open (the same, but the project is not confirmed), team
    (only code that is not shown to be the candidate's) or none."""
    entries = {}
    for f in _list(report.get("job_fit")):
        entries.setdefault(str(f.get("requirement")), f)
    rows = []
    for name, weight in reqs:
        f = entries.get(name, {})
        level = _level(f.get("level"))
        shown, own = f.get("shown_in_code") or [], f.get("own_code") or []
        if level is not None:
            added = f.get("basis") == "added"
            credit, how = (min(level, RANK_ADDED_CAP), "added") if added else (level, "level")
        elif f.get("asked_turns"):
            credit, how = 0, "failed"
        elif any(n in confirmed for n in own):
            credit, how = RANK_CODE_LEVEL, "code"
        else:
            credit, how = 0, "open" if own else "team" if shown else "none"
        rows.append({"name": name, "weight": weight, "credit": credit, "level": level, "how": how})
    return rows


def assess(entry, reqs, as_author=False):
    """What the ranking uses of one report. as_author: as if every Inconclusive project was confirmed."""
    report = _dict(entry.get("report"))
    projects = _list(report.get("projects"))
    verdict = report.get("verdict") if report.get("verdict") in RANK_VERDICTS else "Inconclusive"
    counts = ("Author", "Inconclusive") if as_author else ("Author",)
    confirmed = {p.get("name") for p in projects if p.get("verdict") in counts}
    rows = fit_rows(report, reqs, confirmed)
    total = sum(r["weight"] for r in rows)
    fit = sum(r["weight"] * r["credit"] for r in rows) / total if total else 0.0
    contradicted = sum(len(p.get("contradicted_claims") or []) for p in projects)
    cost = min(RANK_CLAIM_COST_MAX, RANK_CLAIM_COST * contradicted)
    skills = {a: _level(_dict(_dict(report.get("skills")).get(a)).get("level")) for a in SKILL_AREAS}
    return {
        "candidate": entry["candidate"], "verdict": verdict, "rows": rows, "fit": round(fit, 3),
        "contradicted": contradicted, "cost": round(cost, 3), "points": round(fit - cost, 3), "skills": skills,
        "projects": {v: [" ".join(str(p.get("name")).split()) for p in projects if p.get("verdict") == v]
                     for v in RANK_VERDICTS},
    }


def key(a, verdict=None):
    """The sort key without the id, smallest first. Two candidates with the same key are tied."""
    return (RANK_VERDICTS.index(verdict or a["verdict"]), -a["points"],
            -sum(v or 0 for v in a["skills"].values()))


def position_if_author(entry, reqs, others):
    """The position an Inconclusive candidate would take with their authorship confirmed, the rest unchanged."""
    a = assess(entry, reqs, as_author=True)
    mine = key(a, "Author") + (a["candidate"],)
    return 1 + sum(key(o) + (o["candidate"],) < mine for o in others)


# ---- the reason ----

def _versus(a, b):
    """What puts a above b."""
    ka, kb = key(a), key(b)
    if ka[0] != kb[0]:
        return "above %s on the ownership verdict" % b["candidate"]
    if ka[1] != kb[1]:
        return "above %s on job fit (%.2f to %.2f points)" % (b["candidate"], a["points"], b["points"])
    if ka[2] != kb[2]:
        return "above %s on skill levels (sum %d to %d), same job fit" % (b["candidate"], -ka[2], -kb[2])
    return "tied with %s, listed first only by id" % b["candidate"]


def _fit_text(a):
    if not a["rows"]:
        return "the job lists no concrete requirements"
    parts = []
    levels = ["%s %d" % (r["name"], r["level"]) for r in a["rows"] if r["how"] == "level"]
    if levels:
        parts.append("levels: " + _names(levels, 4))
    for how, words in (("added", "only a plan to add"), ("code", "in their code but not asked:"),
                       ("open", "only in unconfirmed code:"), ("team", "only in team code not shown to be theirs:"),
                       ("failed", "asked without a level:")):
        names = [r["name"] for r in a["rows"] if r["how"] == how]
        if names:
            parts.append("%s %s" % (words, _names(names)))
    return "job fit %.2f of 4 (%s)" % (a["fit"], "; ".join(parts) or "no requirement shown")


def reason(a, position, following, if_author):
    """One line: the verdict, the job fit, contradicted claims, and what decides the position."""
    p = a["projects"]
    if a["verdict"] == "Not Author":
        text = "Not Author: the report finds %s not to be the candidate's own work" % (
            _names(p["Not Author"]) or "a project")
        if p["Author"]:
            text += " (%s confirmed as theirs)" % _names(p["Author"])
    elif a["verdict"] == "Inconclusive":
        text = "Inconclusive, not Not Author: authorship of %s is open" % (
            _names(p["Inconclusive"]) or "the projects")
        if p["Author"]:
            text += " (%s confirmed)" % _names(p["Author"])
    else:
        text = "Author of %s" % (_names(p["Author"]) or "the projects")
        if p["Inconclusive"]:
            text += " (%s still open)" % _names(p["Inconclusive"])
    text += "; " + _fit_text(a)
    if a["contradicted"]:
        text += "; %d resume claim%s contradicted (-%.2f)" % (
            a["contradicted"], "" if a["contradicted"] == 1 else "s", a["cost"])
    if a["verdict"] == "Inconclusive":
        text += "; confirming authorship alone would " + (
            "move them to position %d" % if_author if if_author != position else "not change the position")
    text += "; %s." % _versus(a, following) if following else "; last."
    return " ".join(text.split())


# ---- the ranking ----

def _heuristics(a):
    """The ranking rules with this candidate's values, in the report's heuristics format."""
    total = sum(v or 0 for v in a["skills"].values())
    rows = [
        ("rank_order", "%s, %.2f points, skill levels %d" % (a["verdict"], a["points"], total),
         BY_NAME["rank_order"]["value"], "%s group" % a["verdict"]),
        ("rank_job_fit", "; ".join("%s: %s" % (r["name"], r["credit"]) for r in a["rows"]) or "no requirements",
         "weights %s; code only %d; plan to add at most %d" % (
             ", ".join("%s %.1f" % kv for kv in sorted(REQUIREMENT_WEIGHT.items())), RANK_CODE_LEVEL,
             RANK_ADDED_CAP), "%.2f of 4" % a["fit"]),
        ("rank_claims", "%d contradicted" % a["contradicted"],
         "%.1f per claim, at most %.1f" % (RANK_CLAIM_COST, RANK_CLAIM_COST_MAX), "-%.2f points" % a["cost"]),
    ]
    return [{"name": n, "raw_value": raw, "threshold": limit, "verdict": v, "source": BY_NAME[n]["source"]}
            for n, raw, limit, v in rows]


def rank(job, reports):
    """{"ranking": [{candidate, reason, ...}]}. job: jd.parse(); reports: [{candidate, report}]."""
    reqs = requirements(job, reports)
    entries = {r["candidate"]: r for r in reports}
    ordered = sorted((assess(r, reqs) for r in reports), key=lambda a: key(a) + (a["candidate"],))
    out = []
    for i, a in enumerate(ordered):
        if_author = None
        if a["verdict"] == "Inconclusive":
            if_author = position_if_author(entries[a["candidate"]], reqs, ordered[:i] + ordered[i + 1:])
        out.append({
            "candidate": a["candidate"],
            "reason": reason(a, i + 1, ordered[i + 1] if i + 1 < len(ordered) else None, if_author),
            "verdict": a["verdict"], "points": a["points"], "position_if_author": if_author,
            "heuristics": _heuristics(a),
        })
    return {"ranking": out}
