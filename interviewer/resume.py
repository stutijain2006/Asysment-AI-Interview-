"""Resume text -> projects, claims, and which repo each project is.

No LLM. A resume is plain text with section headings (PROJECTS, EDUCATION ...),
and under PROJECTS each project is a header line ("Name - what it is (dates)"),
maybe a link line, then bullet lines. Many templates (LaTeX ones above all) put
a bullet before the project too and other bullets under it; the first bullet of
the section then marks the projects. This covers the usual layouts; anything it
cannot read stays out of the claims instead of being guessed.

Every claim text is a piece of the resume (a wrapped line joined with a space),
so it can be quoted as "resume" evidence as it is: quotes are compared with
spaces and line breaks ignored.
"""

import re
import zlib
from datetime import date

from . import injection
from .heuristics import CLAUSE_VERBS, PDF_MAX_BYTES, PDF_MAX_STREAM, PROJECT_SECTIONS, SECTION_WORDS

# \uf0b7 and \uf0a7 are the Word bullets as a PDF gives them
BULLET = re.compile(r"^\s*(?:[-*•◦○‣▪▫■□●◆◇➢➤·–—>\uf0b7\uf0a7]|\d{1,2}[.)])\s+")
# the host ends in letters: a grade ("9.11/10") is not a link
URL = re.compile(r"(?:https?://)?(?:www\.)?[\w-]+(?:\.[\w-]+)*\.[a-z][\w-]*(?:/[\w.~%+-]+)+/?", re.IGNORECASE)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")

MONTHS = {m: i + 1 for i, m in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))}
_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_WHEN = r"(?:%s\s+)?(?:19|20)\d\d" % _MONTH
DATES = re.compile(r"(?P<a>%s)(?:\s*(?:-|–|—|to)\s*(?P<b>%s|present|now|ongoing|current))?"
                   % (_WHEN, _WHEN), re.IGNORECASE)


# ---- sections ----

def _is_heading(line):
    """SECTION HEADINGS are short lines in capitals, or known words ("Projects:", "Awards & Achievements")."""
    s = line.strip().rstrip(":").strip()
    if not s or len(s) > 40 or BULLET.match(line) or URL.search(s):
        return False
    words = re.findall(r"[A-Za-z]+", s)
    if not words:
        return False
    if s.upper() == s and any(len(w) > 1 for w in words):
        return True
    parts = [p for p in re.split(r"\s*(?:&|/|,|\band\b)\s*", s.lower()) if p]
    return s.lower() in SECTION_WORDS or all(p in SECTION_WORDS for p in parts)


def sections(lines):
    """[(heading or None, start, end)] with 0-based line indexes, end exclusive."""
    out = []
    current, start = None, 0
    for i, line in enumerate(lines):
        if _is_heading(line):
            if i > start or current is not None:
                out.append((current, start, i))
            current, start = line.strip().rstrip(":").strip(), i + 1
    out.append((current, start, len(lines)))
    return out


def _is_project_section(heading):
    h = (heading or "").lower()
    return any(w in h for w in PROJECT_SECTIONS)


# ---- dates ----

def _month(text, end):
    m = re.match(r"(%s\s+)?((?:19|20)\d\d)" % _MONTH, text.strip(), re.IGNORECASE)
    if not m:
        return None
    year = int(m.group(2))
    month = MONTHS.get(text.strip()[:3].lower(), 12 if end else 1) if m.group(1) else (12 if end else 1)
    return year, month


def parse_dates(text):
    """'Jan 2026 - Mar 2026' -> {text, start: (2026, 1), end: (2026, 3)}. end None = ongoing."""
    for m in DATES.finditer(URL.sub(" ", text)):      # not the year in a user name
        start = _month(m.group("a"), False)
        if not start:
            continue
        b = m.group("b")
        if b is None:
            end = _month(m.group("a"), True)
        elif b.lower() in ("present", "now", "ongoing", "current"):
            end = None
        else:
            end = _month(b, True)
        return {"text": m.group(0), "start": start, "end": end}
    return None


def month_bounds(dates, today=None):
    """First day of the start month, last day of the end month, as dates."""
    y, m = dates["start"]
    first = date(y, m, 1)
    if dates["end"] is None:
        last = today or date.today()
    else:
        y, m = dates["end"]
        last = date(y + (m == 12), m % 12 + 1, 1)
    return first, last


# ---- project headers ----

def _project_name(header):
    """'Campus Eats - canteen backend (Java) | Feb 2026' -> 'Campus Eats'."""
    s = URL.sub(" ", header).strip()
    # a wide gap is what a PDF makes of text set at the right edge (dates, a place)
    s = re.split(r"\s+(?:-|–|—|:)\s+|\s*\|\s*|\s*\(|\s{3,}|\t", s, 1)[0]
    s = re.sub(r"\s+", " ", s).strip(" -:|,")
    return s


def _tagline(header, name):
    rest = header.strip()[len(name):] if header.strip().startswith(name) else ""
    rest = re.sub(r"\(?\s*%s\s*\)?" % DATES.pattern, " ", rest, flags=re.IGNORECASE)
    rest = re.sub(r"\(\s*\)", " ", rest)
    rest = re.sub(r"^[\s\-–—:|]+|[\s\-–—:|]+$", "", rest)
    return re.sub(r"\s+", " ", rest).strip()


def _join(items):
    """Bullets that wrap onto the next line are joined back with a space.

    Quotes are compared with spaces and line breaks ignored, so the joined text
    still quotes the resume.
    """
    out = []
    for kind, text in items:
        if kind == "more" and out:
            out[-1] = out[-1] + " " + text
        else:
            out.append(text)
    return out


# ---- claims ----

_VERB = r"(?:%s)" % "|".join(CLAUSE_VERBS)
# a split point: "; ", ". " before a capital, or " and " / ", and " before a past tense verb
_SPLIT = re.compile(r";\s+|(?<=[a-z0-9)%])\.\s+(?=[A-Z])|,?\s+and\s+(?=" + _VERB + r"\b)")


_NEEDS_LEFT = re.compile(r"\b(?:it|them|this|these|those|that one)\b", re.IGNORECASE)


def split_claims(bullet):
    """One bullet -> its clauses, each an exact substring of the bullet.

    Only splits where both sides stand alone: the left part needs 3+ words, so
    "Found and fixed a bug" stays whole.
    """
    text = BULLET.sub("", bullet, 1)
    offset = len(bullet) - len(text)
    pieces, start = [], 0
    for m in _SPLIT.finditer(text):
        left = text[start:m.start()]
        right = _SPLIT.split(text[m.end():], 1)[0]
        is_and = "and" in m.group(0)
        # "... and added tests for it": the right part needs the left one
        if not is_and or (len(re.findall(r"\w+", left)) >= 3 and not _NEEDS_LEFT.search(right)):
            pieces.append((start, m.start()))
            start = m.end()
    pieces.append((start, len(text)))
    out = []
    for a, b in pieces:
        piece = text[a:b].strip().rstrip(".;,").strip()
        if len(re.findall(r"\w+", piece)) >= 2:
            out.append({"text": piece, "start": offset + a + (len(text[a:b]) - len(text[a:b].lstrip()))})
    return out


# ---- the whole resume ----

def _style(line):
    """(bullet character, indent) of a bullet line, None for any other line. Numbers count as one character."""
    m = BULLET.match(line)
    if not m:
        return None
    mark = m.group(0).strip()
    return ("1" if mark[0].isdigit() else mark), len(line) - len(line.lstrip())


def _project_bullet(lines):
    """The style of the bullets that name the projects, or None when the projects are lines without a bullet.

    "• Name - what it is" with "◦ Built ..." under it: the section starts with a bullet, and has bullets of a second
    kind (another character, or the same one further in). With one kind only nothing tells a project from a claim."""
    lines = [ln for ln in lines if ln.strip()]
    first = _style(lines[0]) if lines else None
    if first is None:
        return None
    return first if any(_style(ln) and not _same_bullet(_style(ln), first) for ln in lines) else None


def _same_bullet(style, first):
    return style is not None and style[0] == first[0] and style[1] <= first[1] + 1


def _wraps(before, line):
    """True when a line without a bullet or an indent is the rest of the bullet line before it: it starts with a small
    letter, the bullet has no end yet, and nothing in it looks like a project header ("selfchat - a chat ...")."""
    return line[:1].islower() and before.rstrip()[-1:] not in ".;:!?" and not URL.search(line) and \
        parse_dates(line) is None and _project_name(line) == " ".join(line.split()).strip(" -:|,")


def parse(text):
    lines = text.splitlines()
    head = "\n".join(lines[:6])
    out = {
        "name": next((ln.strip() for ln in lines if ln.strip()), ""),
        "emails": sorted({e.lower() for e in EMAIL.findall(head)}),
        "profiles": sorted({u for u in URL.findall(head) if "@" not in u}),
        "projects": [],
        "injection": [],
    }

    for start, end, reason in injection.find_in_lines(lines):
        out["injection"].append({"lines": [start, end], "reason": reason,
                                 "text": "\n".join(lines[start - 1:end])[:400]})
    flagged = {i for f in out["injection"] for i in range(f["lines"][0] - 1, f["lines"][1])}

    for heading, a, b in sections(lines):
        if not _is_project_section(heading):
            continue
        project = None
        outer = _project_bullet([lines[i] for i in range(a, b) if i not in flagged])
        for i in range(a, b):
            line = lines[i]
            if not line.strip() or i in flagged:
                continue
            if outer is not None and _same_bullet(_style(line), outer):
                line = BULLET.sub("", line, 1)      # this bullet names a project
            elif outer is not None and not BULLET.match(line) and URL.fullmatch(line.strip()) is None:
                # with bullets on the projects, a line without one continues what is above it
                if project is None:
                    continue
                if project["_items"]:
                    project["_items"].append(("more", line.strip()))
                else:
                    project["dates"] = project["dates"] or parse_dates(line)
                    project["urls"] += URL.findall(line)
                continue
            elif BULLET.match(line):
                if project is not None:
                    project["_items"].append(("bullet", line.strip()))
                continue
            only_url = URL.fullmatch(line.strip()) is not None
            if project is not None and only_url:
                project["urls"].append(line.strip())
                continue
            if project is not None and project["_items"] and outer is None and (
                    line[:1].isspace() or _wraps(project["_items"][-1][1], line)):
                project["_items"].append(("more", line.strip()))   # wrapped bullet
                continue
            name = _project_name(line)
            if not name:
                continue
            project = {
                "name": name,
                "header": line.strip(),
                "line": i + 1,
                "tagline": _tagline(line, name),
                "dates": parse_dates(line),
                "urls": URL.findall(line),
                "_items": [],
            }
            out["projects"].append(project)

    seen = {}
    for p in out["projects"]:
        p["bullets"] = _join(p.pop("_items"))
        p["claims"] = [c for bullet in p["bullets"] for c in split_claims(bullet)]
        # project names must be unique in the brief
        n = seen.get(p["name"], 0)
        seen[p["name"]] = n + 1
        if n:
            p["name"] = "%s (%d)" % (p["name"], n + 1)
    return out


# ---- matching projects to repos ----

def _norm(text):
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def _url_key(url):
    u = re.sub(r"^(?:https?://)?(?:www\.)?", "", (url or "").strip().lower())
    return re.sub(r"(?:\.git)?/*$", "", u)


def _tokens(text):
    return {t for t in re.findall(r"[^\W_]+", (text or "").lower()) if len(t) > 1}


def match(projects, repos):
    """{project name: repo name or None}. Each repo goes to one project at most.

    Tried in order, a match at an earlier step always wins:
    1. the project's link is the repo's url
    2. the last part of the project's link is the repo name
    3. the names are the same without spaces, dashes and case (SprintBoard, sprint-board)
    4. most shared words between project name + tagline and repo name (at least one)
    """
    result = {p["name"]: None for p in projects}
    free = [r["name"] for r in repos]
    url_of = {r["name"]: _url_key(r.get("url")) for r in repos}

    def take(pname, rname):
        result[pname] = rname
        free.remove(rname)

    steps = [
        lambda p, r: any(_url_key(u) == url_of[r] and url_of[r] for u in p["urls"]),
        lambda p, r: any(_url_key(u).rsplit("/", 1)[-1] == r.lower() for u in p["urls"]),
        lambda p, r: _norm(p["name"]) == _norm(r),
    ]
    for step in steps:
        for p in projects:
            if result[p["name"]] is None:
                hits = [r for r in free if step(p, r)]
                if len(hits) == 1:
                    take(p["name"], hits[0])

    # last resort: shared words, best pairs first, ties left alone
    pairs = []
    for p in projects:
        if result[p["name"]] is not None:
            continue
        words = _tokens(p["name"]) | _tokens(p.get("tagline"))
        for r in free:
            score = len(words & _tokens(r.replace("-", " ").replace("_", " ")))
            if score:
                pairs.append((-score, p["name"], r))
    pairs.sort()
    for score, pname, rname in pairs:
        if result[pname] is None and rname in free:
            rivals = [s for s, pn, rn in pairs if pn == pname and rn in free]
            if rivals.count(score) == 1:
                take(pname, rname)
    return result


# ---- who the candidate is in git ----

def account(url):
    """(host, user) of a link to a profile or a repository, or None."""
    parts = _url_key(url).split("/")
    return (parts[0], parts[1]) if len(parts) >= 2 and parts[1] else None


def pdf_links(path):
    """(profile links, emails) behind the words of a resume PDF: "GitHub" is often a link whose address the text does
    not have. Only links of the form host/user; empty when the file cannot be read."""
    try:
        with open(path, "rb") as f:
            data = f.read(PDF_MAX_BYTES)
    except (OSError, TypeError):
        return [], []
    texts, left = [data], PDF_MAX_BYTES
    for m in re.finditer(rb"stream\r?\n", data):
        if left <= 0:
            break
        try:
            texts.append(zlib.decompressobj().decompress(data[m.end():], min(left, PDF_MAX_STREAM)))
            left -= len(texts[-1])
        except zlib.error:      # a picture, a font, or the word "stream" inside "endstream"
            continue
    profiles, emails = set(), set()
    for raw in re.findall(rb"/URI\s*\(([^()]{1,300})\)", b"\n".join(texts)):
        link = raw.decode("latin-1").strip()
        if link.lower().startswith("mailto:"):
            emails.update(e.lower() for e in EMAIL.findall(link[7:]))
        elif link.lower().startswith("http") and "?" not in link and len(_url_key(link).split("/")) == 2:
            profiles.add(link)
    return sorted(profiles), sorted(emails)


def identity_keys(parsed, projects):
    """Lower-case keys that can name the candidate in a commit: emails, user names, the name.

    The owner of a project link counts only when it can be the candidate's: a link to someone else's repository must
    not make their commits the candidate's. With an account of the same site at the top of the resume it has to be
    that one; without, it has to look like the name (a name in another alphabet cannot be compared, so it counts)."""
    keys = set(parsed["emails"])
    own = {a for a in map(account, parsed["profiles"]) if a}
    keys |= {user for _, user in own}
    name = _tokens(parsed["name"])
    latin = {t for t in name if t.isascii()}
    latin = {t for t in latin if len(t) >= 3} or latin
    for found in filter(None, (account(u) for p in projects for u in p["urls"])):
        host, user = found
        if any(h == host for h, _ in own):
            continue
        if not latin or any(t in user for t in latin):
            keys.add(user)
    return keys, name


def other_account(parsed, url, mine):
    """{"owner", "own"} when the repository is under an account that is not the candidate's and no commit in it is
    theirs (mine: candidate_authors()), else None. Only when the resume names an account on the same site."""
    repo = account(url)
    if mine or repo is None:
        return None
    own = sorted(user for host, user in filter(None, map(account, parsed["profiles"])) if host == repo[0])
    if not own or repo[1] in own:
        return None
    return {"owner": repo[1], "own": own}


def candidate_authors(authors, parsed, projects):
    """Ids of the forensics authors that are the candidate. Empty when none matches.

    An author is the candidate when an email matches, the email's user part or a
    name matches a user name from a resume link, or the full resume name is the
    git name (all words, any order). Never a guess from one shared first name.
    """
    keys, name_words = identity_keys(parsed, projects)
    found = []
    for a in authors:
        emails = [e.lower() for e in a["emails"]]
        users = {e.split("@")[0] for e in emails} | {_norm(n) for n in a["names"]}
        hit = any(e in keys for e in emails) or any(u in keys or _norm(u) in {_norm(k) for k in keys}
                                                   for u in users)
        if not hit and len(name_words) >= 2:
            hit = any(_tokens(n) == name_words for n in a["names"])
        if hit:
            found.append(a["id"])
    return found
