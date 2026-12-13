"""Concrete requirements -> GitHub repository searches -> the accounts behind them, best first.

The main language is the language the most must-haves name (or none: the JD does not hire for one language).
Every search keeps to repositories one person could have written and that someone still works on (rules.py).
"""

import datetime

from interviewer.relevance import LANGS

from .rules import (ACTIVE_DAYS, CONCEPT_TERMS, MAX_CANDIDATES, MAX_STARS, REPO_MAX_KB, REPO_MIN_KB,
                    REPOS_PER_CANDIDATE, SEARCH_PER_PAGE, SEARCH_QUERIES)

GH_LANGUAGE = {"C++": "C++", "Python": "Python", "Java": "Java", "JavaScript": "JavaScript",
               "TypeScript": "TypeScript", "Rust": "Rust", "Go": "Go"}


def terms_of(req):
    """Search words for one requirement: the tools it names (lower case), else the word for its skill."""
    tools = [d.lower() for d in req["detectors"] if d not in LANGS and d not in CONCEPT_TERMS
             and d[:1].isupper() and " " not in d and d not in ("Debugging", "Testing", "Documentation")]
    if tools:
        return tools
    return [CONCEPT_TERMS[d] for d in req["detectors"] if d in CONCEPT_TERMS][:1]


def main_language(result):
    count = {}
    for r in result["must"] + result["nice"]:
        for lang in r["languages"]:
            count[lang] = count.get(lang, 0) + (2 if r["kind"] == "must" else 1)
    return min(count, key=lambda k: (-count[k], k)) if count else None


def queries(result, today=None):
    """Up to SEARCH_QUERIES search strings, most specific first."""
    today = today or datetime.date.today()
    since = (today - datetime.timedelta(days=ACTIVE_DAYS)).isoformat()
    filters = "fork:false archived:false is:public size:%d..%d stars:<%d pushed:>%s" % (
        REPO_MIN_KB, REPO_MAX_KB, MAX_STARS, since)
    lang = main_language(result)
    words = []
    for r in result["must"] + result["nice"]:
        for t in terms_of(r):
            if t not in words:
                words.append(t)
    head = ("language:%s " % GH_LANGUAGE[lang]) if lang else ""
    out = []
    where = "in:name,description,topics "
    if len(words) >= 2:
        out.append("%s %s%s%s" % (" ".join(words[:2]), where, head, filters))
    for w in words:
        out.append("%s %s%s%s" % (w, where, head, filters))
    if lang:    # the language alone: a JD of skills (data structures, debugging) has few search words
        out.append("%s%s" % (head, filters))
    seen, unique = set(), []
    for q in out:
        if q not in seen:
            seen.add(q)
            unique.append(q)
    return unique[:SEARCH_QUERIES]


def candidates(client, result, exclude=(), today=None):
    """[{login, profile, hits, repos: [repo]}] best first: accounts found by more searches, then by a more specific
    search (the queries go from most to least specific), then more recently active."""
    found = {}
    qs = queries(result, today)
    for qn, q in enumerate(qs):
        for repo in client.search_repos(q, SEARCH_PER_PAGE):
            if repo["owner_type"] != "User" or repo["fork"] or repo["archived"]:
                continue
            login = repo["owner"]
            if login.lower() in exclude:
                continue
            c = found.setdefault(login, {"login": login, "profile": "https://github.com/" + login,
                                         "queries": set(), "repos": {}, "first": qn})
            c["queries"].add(q)
            c["repos"].setdefault(repo["full_name"], repo)
    rows = []
    for c in found.values():
        repos = sorted(c["repos"].values(), key=lambda r: (r["pushed_at"] or "", r["full_name"]), reverse=True)
        rows.append({"login": c["login"], "profile": c["profile"], "hits": len(c["queries"]),
                     "repos": repos[:REPOS_PER_CANDIDATE], "latest": repos[0]["pushed_at"] or "",
                     "first_query": c["first"]})
    rows.sort(key=lambda r: (-r["hits"], r["first_query"], _neg(r["latest"]), r["login"]))
    return qs, rows[:MAX_CANDIDATES]


def _neg(iso):
    """Sort key that puts later ISO times first."""
    return tuple(-ord(ch) for ch in iso)
