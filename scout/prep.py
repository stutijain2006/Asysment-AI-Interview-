"""Interview questions for a verified account, ready before anyone contacts the person.

The questions come from the interviews' own planner (interviewer/planner.py), run on the account's repositories as
they were read for the verification, at the same commits. There is no resume here, so there are no claims to
check: the plan asks what the code and the commit history show, and what the job wants that the code does not
show. Which commits are the account's is what the verification found (the GitHub API, the no-reply address, the
git name equal to the login), the same list the share of lines was counted from. No model is used.

What is kept is only what anyone can read on GitHub: links to the code and commits at the commit that was read,
and the question texts. Commit messages can carry e-mail addresses and other people's names (Co-authored-by lines,
thanks), so trailers, addresses and every git author name are taken out of the texts.
"""

import re

from interviewer import codeindex, factsheet, planner, relevance

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
TRAILER = re.compile(r"^[ \t]*(?:co-authored-by|signed-off-by|reviewed-by|reported-by|helped-by)[ \t]*:.*$",
                     re.IGNORECASE | re.MULTILINE)


def names_in(facts_list, login):
    """Git author names and their capitalised words of three letters or more, longest first. The login itself
    stays: it is the public handle the short list already shows."""
    out = set()
    for facts in facts_list:
        for a in facts["authors"]:
            for n in a["names"]:
                n = n.strip()
                if len(n) < 3 or n.lower() == login.lower():
                    continue
                out.add(n)
                out.update(w for w in re.findall(r"[^\W\d_]{3,}", n) if w[0].isupper())
    return sorted(out, key=lambda n: (-len(n), n))


def scrub(text, names):
    text = TRAILER.sub("", text or "")
    text = EMAIL.sub("[address left out]", text)
    for n in names:
        text = re.sub(r"(?<!\w)%s(?!\w)" % re.escape(n), "[name left out]", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def cite(ev, repos):
    """A link at the commit that was read, or the job description's own words; other evidence is left out."""
    if ev.get("type") == "job_description":
        return {"job": ev["quote"]}
    got = repos.get(ev.get("repo"))
    if got is None:
        return None
    repo, head = got
    if ev.get("type") == "code":
        return {"link": "%s/blob/%s/%s#L%d-L%d" % (repo["html_url"], head, ev["path"], ev["start_line"],
                                                    ev["end_line"])}
    if ev.get("type") == "commit":
        return {"link": "%s/commit/%s" % (repo["html_url"], ev["commit"])}
    return None


def plan(login, kept, reqs):
    """kept: the account's repositories that count ({"repo", "head", "obj": claims.Repo, "facts", "fit", "ids"}).
    Returns {"repos": [...], "questions": [...]}."""
    index = codeindex.Index([k["obj"] for k in kept])
    fit = {k["obj"].name: k["fit"] for k in kept}
    by_name = {k["obj"].name: k for k in kept}
    rows = []
    for name in relevance.order([{"name": k["obj"].name} for k in kept], fit):
        k = by_name[name]
        sheet = factsheet.project_facts(k["obj"], k["facts"], None, index, k["ids"])
        rows.append({"name": name, "repo_obj": k["obj"], "facts": k["facts"], "built": None, "sheet": sheet,
                     "claims": [], "fit": k["fit"], "cand": k["ids"], "header": None})
    chosen, _ = planner.plan(rows, index, {"requirements": reqs})
    names = names_in([k["facts"] for k in kept], login)
    repos = {k["obj"].name: (k["repo"], k["head"]) for k in kept}
    questions = []
    for q in planner.plan_items(chosen):
        cited = [c for c in (cite(e, repos) for e in q["evidence"]) if c]
        questions.append({"area": q["area"], "kind": q["kind"], "level": q["level"], "project": q["project"],
                          "question": scrub(q["question"], names), "focus": scrub(q["focus"], names),
                          "why": q["reason"], "evidence": cited,
                          "listen_for": [t for t in (scrub(p, names) for p in q["points"]) if t]})
    return {"repos": [{"repo": k["repo"]["full_name"], "head": k["head"]} for k in (by_name[r["name"]] for r in rows)],
            "questions": questions}


def markdown(row, title):
    """One account's interview plan, for the person who will make contact."""
    iv = row["interview"]
    out = ["# Interview plan: %s" % row["login"], "",
           "For: %s. %s" % (title or "the job", row["profile"]), "",
           "Made from the account's public repositories only, as read for the short list (%s). Every question "
           "cites the code or the commit it is about. The person was not contacted and has not seen this." % ", ".join(
               "%s at %s" % (r["repo"], r["head"][:7]) for r in iv["repos"]), ""]
    for n, q in enumerate(iv["questions"], 1):
        out += ["## %d. %s (%s)" % (n, q["focus"][:1].upper() + q["focus"][1:], q["area"]), "", q["question"], "",
                "Why ask: %s" % q["why"], ""]
        for e in q["evidence"]:
            out.append("- " + (e["link"] if "link" in e else 'job description: "%s"' % e["job"]))
        if q["listen_for"]:
            out += ["", "What the repository itself says, to compare the answer with:", ""]
            out += ["> " + line for p in q["listen_for"] for line in p.splitlines()]
        out.append("")
    return "\n".join(out)
