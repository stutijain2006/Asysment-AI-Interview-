"""A job description -> refused as too vague (with the reasons) or its must-have and good-to-have requirements.

The requirements come from the interviews' own parser (interviewer/jd.py); each is then marked concrete when the
interviews' detectors can look for it in code (interviewer/relevance.probes_for), soft when it only asks for a
trait ("passionate", "team player"). No model, no network.
"""

from interviewer import jd
from interviewer.relevance import LANGS, probes_for

from .rules import MIN_CONCRETE, MIN_CONCRETE_MUST, SOFT


def detectors(req):
    """Names of the languages, tools and skills the detectors would check for this requirement."""
    primary, secondary = probes_for(req)
    return [name for name, _ in primary + secondary]


def check(text):
    job = jd.parse(text)
    rows = []
    for r in job["requirements"]:
        found = detectors(r)
        soft = SOFT.findall(r["text"])
        rows.append({"id": r["id"], "name": r["name"], "label": r.get("label"), "kind": r["kind"], "quote": r["quote"],
                     "line": r["line"], "concrete": bool(found), "detectors": found,
                     "languages": [n for n in found if n in LANGS], "soft_words": sorted(set(w.lower() for w in soft))})
    concrete = [r for r in rows if r["concrete"]]
    must = [r for r in concrete if r["kind"] == "must"]
    reasons = []
    if not job["requirements"]:
        reasons.append("no requirement could be read from it (%s)" % "; ".join(job["vague_reasons"]))
    elif len(concrete) < MIN_CONCRETE:
        reasons.append("only %d of its %d requirements name%s a language, tool or skill that code can show%s" % (
            len(concrete), len(rows), "s" if len(concrete) == 1 else "",
            " (%s)" % ", ".join(r["name"] for r in concrete) if concrete else ""))
    if job["requirements"] and len(must) < MIN_CONCRETE_MUST:
        reasons.append("no must-have requirement can be checked in code")
    soft = [r for r in rows if not r["concrete"] and r["soft_words"]]
    if reasons and soft:
        reasons.append("%d ask%s for personal traits only (%s)" % (
            len(soft), "s" if len(soft) == 1 else "", ", ".join(sorted({w for r in soft for w in r["soft_words"]}))))
    elif reasons:
        words = sorted({w.lower() for w in SOFT.findall(text)})
        if words:
            reasons.append("what it asks for are personal traits (%s), which code cannot show" % ", ".join(words))
    out = {"title": job["title"], "status": "refused" if reasons else "accepted", "reasons": reasons,
           "parser_notes": job["vague_reasons"],
           "must": [r for r in concrete if r["kind"] == "must"], "nice": [r for r in concrete if r["kind"] == "nice"],
           "not_checkable": [r for r in rows if not r["concrete"]]}
    return out


def requirements(result):
    """The concrete requirements as interviewer/jd.py dicts (for relevance.score_project). The label goes along: as in
    the interviews, what the label asks for ("Storage basics: ...") must be in the code, not only a side remark."""
    return [{"id": r["id"], "name": r["name"], "label": r.get("label"), "kind": r["kind"], "text": r["quote"],
             "line": r["line"], "quote": r["quote"]} for r in result["must"] + result["nice"]]
