"""What to change in a refused job description so that it can be searched with.

A refusal that only says "too vague" leaves the person who wrote the ad where they started. This reads the same text
again and proposes requirements code can show, each from something the ad already says:

- the requirements it has that code can show are kept;
- a language or tool it names outside its requirements (in the introduction, say) is moved into them;
- a trait with a near neighbour in code becomes that ("communicate well" -> a README and commit messages that say
  why; "detail-oriented" -> tests), from rules.TRAIT_TO_CODE;
- when no language is named, a line asks for one: the program does not guess it;
- a phrase that stands for a list of tools ("modern technologies") is pointed out, to be replaced by the list.

The proposal is a draft for a person to edit. The search never runs on it by itself: the person changes the ad and
runs the search again, and the ad is checked again from the start. No model, no network.
"""

import re

from interviewer import jd
from interviewer.heuristics import TECH
from interviewer.relevance import LANGS

from .rules import LANGUAGE_PLACEHOLDER, MIN_CONCRETE, MIN_CONCRETE_MUST, SOFT, TRAIT_TO_CODE, VAGUE_TECH


def _sentences(text):
    """[(line number, sentence, section heading)] outside sections such as "What we offer"."""
    lines = text.splitlines()
    out = []
    for heading, a, b in jd.sections(lines):
        if heading and jd.OTHER_SECTION.search(heading):
            continue
        for i in range(a, b):
            if jd.HEADING.match(lines[i]):
                continue
            for s in re.split(r"(?<=[.!?])\s+", jd.BULLET.sub("", lines[i]).strip()):
                if s:
                    out.append((i + 1, s, heading))
    return out


def named(found, name):
    """Running text says "we react fast" and "express yourself": a tool counts there only when written as a name,
    not all in lower case, unless the tool's own name is ("pandas", "pytest")."""
    return name.islower() or not found.islower()


def _kind(sentence, heading):
    return "nice" if jd.NICE.search(sentence) or (heading and jd.NICE.search(heading)) else "must"


def advise(text, result):
    """result: jdcheck.check(text). Returns {"keep", "add", "vague_phrases", "left_to_interview", "notes", "draft"};
    keep and add are [{"line": requirement text, "kind", "why"}]."""
    # "Docker is a plus" under "About you" is read as a must-have by the parser; the draft puts it where it says
    keep = [{"line": r["quote"], "kind": "nice" if jd.NICE.search(r["quote"]) else r["kind"],
             "why": "already names %s" % ", ".join(r["detectors"][:3])} for r in result["must"] + result["nice"]]
    have = {d for r in result["must"] + result["nice"] for d in r["detectors"]}
    req_lines = {r["line"] for r in result["must"] + result["nice"]}
    add, vague, traits_used = [], [], set()
    for n, sentence, heading in _sentences(text):
        for m in VAGUE_TECH.finditer(sentence):
            vague.append({"phrase": m.group(0), "line": n,
                          "advice": "name them: the language, framework, database or tools the work uses"})
        if n in req_lines:
            continue
        for name, mention, _, _, _ in TECH:
            m = re.search(mention, sentence, re.IGNORECASE)
            if name in have or not m or not named(m.group(0), name):
                continue
            have.add(name)
            add.append({"line": "%s: used in the work" % name, "kind": _kind(sentence, heading),
                        "why": "named on line %d, not among the requirements: \"%s\"" % (n, sentence.strip())})
        for pattern, line in TRAIT_TO_CODE:
            m = re.search(pattern, sentence, re.IGNORECASE)
            if m and line not in traits_used:
                traits_used.add(line)
                add.append({"line": line, "kind": _kind(sentence, heading),
                            "why": "instead of \"%s\" (line %d), which code cannot show as such" % (m.group(0), n)})
    # languages first: the search looks in one
    add.sort(key=lambda r: r["line"].split(":")[0] not in LANGS)
    if not have & set(LANGS):
        add.insert(0, {"line": LANGUAGE_PLACEHOLDER, "kind": "must",
                       "why": "no language is named, and the search needs one to look in: replace [language] with it, "
                              "for example Python, Java or TypeScript"})
    notes = []
    rows = keep + add
    if not any(r["kind"] == "must" for r in rows) and rows:
        rows[0]["kind"] = "must"
        notes.append("nothing that code can show was a must-have, so \"%s\" is proposed as one" % rows[0]["line"])
    if len(rows) < MIN_CONCRETE:
        notes.append("the search needs at least %d requirements that code can show, with at least %d must-have "
                     "among them: add the skills the work needs" % (MIN_CONCRETE, MIN_CONCRETE_MUST))
    covered = "|".join(p for p, line in TRAIT_TO_CODE if line in traits_used)
    left = sorted({w.lower() for w in SOFT.findall(text) if not (covered and re.fullmatch(covered, w, re.IGNORECASE))})
    left += [r["name"] for r in result["not_checkable"] if not SOFT.search(r["quote"])
             and not VAGUE_TECH.search(r["quote"])]
    return {"keep": keep, "add": add, "vague_phrases": vague, "left_to_interview": left, "notes": notes,
            "draft": draft(result["title"], rows, left)}


def draft(title, rows, left):
    """A requirements block in the form the JD parser reads."""
    out = ["# %s" % (title or "Job title"), "", "## Requirements", ""]
    out += ["- " + r["line"] for r in rows if r["kind"] == "must"]
    nice = [r for r in rows if r["kind"] == "nice"]
    if nice:
        out += ["", "## Nice to have", ""] + ["- " + r["line"] for r in nice]
    if left:
        out += ["", "## Asked in the interview, not searched for", "", "- " + ", ".join(left)]
    return "\n".join(out) + "\n"


def markdown(result, advice):
    """The refusal, for the person who wrote the ad."""
    out = ["# Not searched: the job description is too vague", "",
           "Why: " + "; ".join(result["reasons"]) + ".", "",
           "A search on GitHub can only tell candidates apart by what their code shows. Below is what this ad "
           "could ask for instead, each line from something it already says. It is a draft: change it, put it in "
           "the ad, and run the search again. Nothing was searched for.", ""]
    if advice["keep"]:
        out += ["## Kept", ""] + ["- %s (%s)" % (r["line"], r["why"]) for r in advice["keep"]] + [""]
    if advice["add"]:
        out += ["## Proposed", ""] + ["- %s: %s (%s)" % (r["kind"], r["line"], r["why"]) for r in advice["add"]] + [""]
    if advice["vague_phrases"]:
        out += ["## Too general to search for", ""] + [
            "- \"%s\" (line %d): %s" % (v["phrase"], v["line"], v["advice"]) for v in advice["vague_phrases"]] + [""]
    if advice["left_to_interview"]:
        out += ["## Left to the interview", "",
                "Code cannot show these: %s." % ", ".join(advice["left_to_interview"]), ""]
    for note in advice["notes"]:
        out += ["Note: " + note, ""]
    out += ["## Draft", "", "```markdown", advice["draft"].rstrip("\n"), "```", ""]
    return "\n".join(out)
