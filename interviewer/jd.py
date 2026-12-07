"""Job description -> concrete requirements. No LLM.

A requirement is one bullet of a requirements section ("Requirements", "What
you need", "Qualifications" ...). "Must have" / "Nice to have" lines and
headings set the kind. "SQL: you can write queries ..." gives the name "SQL";
a bullet without a short label is named by its first words.

When a JD has no such section, bullets elsewhere are used (but never from
sections about the company, the offer or how to apply), then sentences that
ask for something ("experience with", "you can"). The JD is then marked vague,
with the reason; so it is when fewer than MIN_REQUIREMENTS are found.

Every requirement keeps its exact bullet text as a "job_description" quote.
"""

import re

from .heuristics import MIN_REQUIREMENTS

HEADING = re.compile(r"^\s*(?:#{1,6}\s+|\*\*)(.+?)(?:\*\*)?\s*:?\s*$")
BULLET = re.compile(r"^\s*(?:[-*+•]|\d{1,2}[.)])\s+")
REQ_SECTION = re.compile(r"requirement|qualification|must|nice|prefer|bonus|skills|what you(?:'ll)? need"
                         r"|what we(?:'re| are) looking for|you (?:have|bring|should)|about you|who you are"
                         r"|good to have|plus", re.IGNORECASE)
OTHER_SECTION = re.compile(r"about (?:us|the company)|what we offer|benefits|perks|how to apply|apply"
                           r"|compensation|stipend|salary|location|equal opportunity|our team|culture",
                           re.IGNORECASE)
NICE = re.compile(r"nice|prefer|bonus|good to have|plus|optional|desirable|ideally", re.IGNORECASE)
MUST = re.compile(r"must|required|requirements|need|essential|minimum", re.IGNORECASE)
ASKING = re.compile(r"\b(?:experience (?:with|in|of)|knowledge of|familiar(?:ity)? with|you (?:can|know|have|are"
                    r" comfortable)|able to|proficien\w+ in|understanding of)\b", re.IGNORECASE)


FILLER = re.compile(r"^(?:(?:some |hands-on |prior )?(?:experience|familiarity|knowledge|exposure|comfort)"
                    r"\s+(?:with|of|in|using)\s+)?(?:(?:a|an|the)\s+)?", re.IGNORECASE)


def _label(text):
    """'SQL: you can write ...' -> 'SQL', 'Node.js: able to ...' -> 'Node.js'. None without a short label."""
    m = re.match(r"^\s*\**([^:]{2,60}?)\**\s*:\s+\S", text)
    if m and len(m.group(1).split()) <= 6 and not re.search(r"[.!?]\s", m.group(1)):
        return m.group(1).strip()
    return None


def _name(text):
    """A short name: the label, else the first words up to a comma; 'Experience with' left out."""
    base = _label(text) or re.split(r"[,;(]|\s+(?:such as|for example|including|that|which|as its)\s+",
                                    text, 1)[0]
    base = FILLER.sub("", base.strip()).strip(" .")
    words = base.split()
    name = " ".join(words[:6]) + ("..." if len(words) > 6 else "")
    return name[:1].upper() + name[1:] if name else text[:40]


def _kind_of_line(line):
    """A line like 'Must have:' or '**Nice to have**' sets the kind of the bullets after it."""
    s = re.sub(r"[#*_:]", " ", line).strip()
    if not s or len(s.split()) > 6 or BULLET.match(line):
        return None
    if NICE.search(s):
        return "nice"
    if MUST.search(s):
        return "must"
    return None


def _bullets(lines, a, b, kind0):
    """[(kind, line number, text)] for the bullets in lines[a:b].

    A line right after a bullet (indented or not, no blank line between)
    continues it, as in Markdown.
    """
    out, cur, kind = [], None, kind0
    for i in range(a, b):
        line = lines[i]
        k = _kind_of_line(line)
        if k:
            kind, cur = k, None
        elif BULLET.match(line):
            cur = [kind, i + 1, BULLET.sub("", line, 1).strip()]
            out.append(cur)
        elif cur is not None and line.strip():
            cur[2] += " " + line.strip()
        else:
            cur = None
    return [tuple(x) for x in out]


def sections(lines):
    """[(heading text or '', start, end)] 0-based, end exclusive."""
    out, title, start = [], "", 0
    for i, line in enumerate(lines):
        m = HEADING.match(line)
        if m and not BULLET.match(line):
            out.append((title, start, i))
            title, start = m.group(1).strip(), i + 1
    out.append((title, start, len(lines)))
    return out


def parse(text):
    lines = text.splitlines()
    title = next((HEADING.match(ln).group(1).strip() for ln in lines if HEADING.match(ln)), "")
    found = []
    vague = []
    parts = sections(lines)

    for heading, a, b in parts:
        if heading and REQ_SECTION.search(heading) and not OTHER_SECTION.search(heading):
            kind = "nice" if NICE.search(heading) else "must"
            found += _bullets(lines, a, b, kind)
    if not found:
        vague.append("no requirements section")
        for heading, a, b in parts:
            if heading == title or not OTHER_SECTION.search(heading or ""):
                found += _bullets(lines, a, b, "must")
    if not found:
        vague.append("no bullet points")
        for i, line in enumerate(lines):
            for sentence in re.split(r"(?<=[.!?])\s+", line.strip()):
                if ASKING.search(sentence) and len(sentence.split()) >= 4:
                    found.append(("must", i + 1, sentence.strip()))

    reqs, names = [], set()
    for n, (kind, line, body) in enumerate(found, 1):
        name = _name(body)
        base, k = name, 2
        while name.lower() in names:
            name = "%s (%d)" % (base, k)
            k += 1
        names.add(name.lower())
        reqs.append({"id": "r%d" % n, "name": name, "label": _label(body), "kind": kind,
                     "text": body, "line": line, "quote": body})
    if len(reqs) < MIN_REQUIREMENTS:
        vague.append("only %d concrete requirement%s" % (len(reqs), "" if len(reqs) == 1 else "s"))
    return {"title": title, "requirements": reqs, "vague": bool(vague), "vague_reasons": vague}
