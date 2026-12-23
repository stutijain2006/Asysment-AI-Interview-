"""Interview plan: a bank of questions built from the evidence, then a plan of at most
PLAN_QUESTIONS of them over the four areas.

No LLM. Every question comes from a fact the evidence engine found and carries
that evidence, so the interviewer can see why it is asked. The bank prefers
questions a code reader (or someone who asked an AI about the code) cannot
answer well: why a commit was reverted, why an approach was changed, how a bug
was found, what a missing file holds, what happened before a bulk commit. When
the commit message explains the reason, that text is kept as `points`: what
the author wrote at the time, for the judge (day 10) to compare with.

Questions are about the project and the job only. The candidate is never named,
commit text flagged by the injection guard is never used, and a team member's
commits are never asked about as if the candidate made them.
"""

import re

from . import gitrepo, injection, late
from .claims import _is_test_path, beyond_code, ev_code, ev_commit
from .factsheet import NOT_CODE
from .forensics import language
from .heuristics import (AREA_CAP, AREA_CLEAR_MIN_LEVEL, AUTHOR_MAX_QUESTION_LEVEL, DECISION_SUBJECT, FIT_NOT_ADDABLE,
                         FLAG_KINDS, HISTORY_ONLY_MIN_WORDS, HOW_MIN_LINES, JUDGE_HISTORY_KINDS, KIND_CAP, KIND_WEIGHT,
                         MUST_ASK, PLAN_QUESTIONS, POINTS_BONUS, PROJECT_FACTOR, SAME_KIND_FACTOR, is_generated)
from .relevance import status

AREAS = ("ownership", "understanding", "design_reasoning", "job_fit")

# kind -> (area, level on the skill scale)
KINDS = {
    "what": ("understanding", 1),
    "how": ("understanding", 2),
    "fix": ("understanding", 2),
    "build_error": ("understanding", 2),
    "missing_file": ("ownership", 2),
    "claim": ("ownership", 2),
    "bulk": ("ownership", 2),
    "credit": ("ownership", 2),
    "team": ("ownership", 2),
    "own_commit": ("ownership", 2),
    "identity": ("ownership", 1),
    "revert": ("design_reasoning", 3),
    "decision": ("design_reasoning", 3),
    "extend": ("design_reasoning", 4),
    "fit_shown": ("job_fit", 3),
    "fit_missing": ("job_fit", 4),
}

REASONS = {
    "what": "Opening question, level 1: what the project does, in the candidate's own words.",
    "how": "Level 2: how the central code works; the answer can be checked against the cited lines.",
    "fix": "History question: how the bug was found and what caused it is hard to know from the code alone.",
    "build_error": "The build failed; the author should know why and how to fix it.",
    "missing_file": "The build needs a file that is not in the repository; only someone who had it knows "
                    "what it holds.",
    "claim": "The evidence contradicts this resume claim; the candidate gets the chance to show where it is.",
    "bulk": "Most of the code arrived in one commit; the history before it is not in the repository.",
    "credit": "Credit to another author is in the repository history; ownership of each part needs checking.",
    "team": "Several people committed; the candidate's own part needs to be separated from the team's.",
    "own_commit": "History question about one of the candidate's own commits: its hard parts are not in "
                  "the code.",
    "identity": "No commit matches the resume's name or email, so the history cannot show the candidate's part.",
    "revert": "History question: why a change was reverted cannot be read from the final code.",
    "decision": "History question: why the approach was changed cannot be read from the final code.",
    "extend": "Level 4: adapting the project to a new constraint.",
    "fit_shown": "Job requirement the code shows; checks the candidate can explain it, not only that it is there.",
    "fit_missing": "Job requirement the project does not show; level 4: how the candidate would add it.",
}

WEB = re.compile(r"(?i)\b(http|https|rest|api|server|endpoint)\b")


def short(sha):
    return sha[:7]


def clip(text, most):
    text = " ".join((text or "").split())
    return text if len(text) <= most else text[:most - 3].rstrip(" ,.;:") + "..."


def clean(text):
    """Commit or repo text that may go into a question, or None when it is flagged."""
    if not text or injection.check_text(text):
        return None
    return text


def question(kind, project, text, focus, evidence, points=(), weight=None, key=None):
    area, level = KINDS[kind]
    return {"kind": kind, "area": area, "level": level, "project": project,
            "question": " ".join(text.split()), "focus": " ".join(focus.split()),
            "reason": REASONS[kind], "evidence": [e for e in evidence if e],
            "points": [clip(p, 400) for p in points if p], "weight": weight, "key": key or kind}


# ---- what the history offers ----

class History:
    """Commits of one repo with message bodies and changed files, and which are usable."""

    def __init__(self, repo, facts, cand):
        self.name = repo.name
        self.facts = facts
        rows = facts["commits"]
        authors = {a["id"] for a in facts["authors"]}
        # whose commits may be asked about as the candidate's own
        if cand:
            self.mine = {r["commit"] for r in rows if r["author"] in cand}
        elif len(authors) == 1:
            self.mine = {r["commit"] for r in rows}      # one author, not matched: still fair to ask
        else:
            self.mine = set()                              # a team, and nobody is known to be the candidate
        try:
            parsed = {c["commit"]: c for c in gitrepo.commits(repo.path)}
            stats = gitrepo.numstat(repo.path)
        except gitrepo.GitError:
            parsed, stats = {}, {}
        flagged = {h["commit"] for h in facts.get("injection", []) if h.get("where") == "commit_message"}
        cosmetic = {c["commit"] for c in (facts.get("late") or {}).get("tail", []) if c.get("cosmetic")}
        bulk = {b["commit"] for b in facts["bulk"]["bulk_commits"]}
        self.rows = []
        for r in rows:
            sha = r["commit"]
            body = parsed.get(sha, {}).get("body", "")
            files = [(a or 0, p) for a, _, p in stats.get(sha, []) if not is_generated(p)]
            code = [(a, p) for a, p in files if not late.is_doc(p)]
            usable = (not r["merge"] and sha not in flagged and sha not in cosmetic
                      and clean(r["subject"]) is not None and (not body or clean(body) is not None))
            # source files first: a sample log or a JSON fixture can add more lines than the code (logtally)
            self.rows.append(dict(r, body=body, code_files=sorted(code, key=lambda ap: (
                                      language(ap[1]) in NOT_CODE, -ap[0], ap[1])),
                                  usable=usable, bulk=sha in bulk))

    def own(self):
        return [r for r in self.rows if r["usable"] and r["commit"] in self.mine]

    def by_sha(self, sha):
        return next((r for r in self.rows if r["commit"] == sha), None)


def _rank_commits(rows):
    """Commits with an explanation first, then bigger ones, then older ones: a fixed order."""
    return sorted(rows, key=lambda r: (not r["body"], -r["added"], r["time"], r["commit"]))


# ---- the bank, per project ----

def history_questions(p, hist):
    """revert, decision, fix and own_commit questions from the candidate's own commits."""
    name, out = p["name"], []
    own = {r["commit"]: r for r in hist.own()}
    for rv in hist.facts.get("reverts", []):
        r = own.get(rv["commit"])
        subject = clean(rv.get("reverted_subject"))
        if r is None or subject is None:
            continue
        ev = [ev_commit(hist.name, rv["commit"])] + ([ev_commit(hist.name, rv["reverts"])] if rv.get("reverts") else [])
        original = hist.by_sha(rv.get("reverts")) if rv.get("reverts") else None
        points = [r["body"]] + ([original["body"]] if original and original["body"] else [])
        out.append(question(
            "revert", name,
            'In %s, commit %s reverted "%s". What went wrong with that change, and why did you revert it '
            'instead of fixing it?' % (name, short(rv["commit"]), clip(subject, 80)),
            'why "%s" was reverted (%s)' % (clip(subject, 60), short(rv["commit"])), ev, points,
            key="revert:" + rv["commit"]))
    reverted = {rv.get("reverts") for rv in hist.facts.get("reverts", [])} | \
        {rv["commit"] for rv in hist.facts.get("reverts", [])}
    fixes = {f["commit"] for f in hist.facts.get("fixes", [])}

    for r in _rank_commits([r for r in own.values() if r["commit"] in fixes and r["code_files"]]):
        out.append(question(
            "fix", name,
            'In %s, commit %s "%s": how did you notice this bug, and what was causing it?' % (
                name, short(r["commit"]), clip(r["subject"], 80)),
            'how the bug in %s "%s" was found' % (short(r["commit"]), clip(r["subject"], 60)),
            [ev_commit(hist.name, r["commit"])], [r["body"]], key="fix:" + r["commit"]))

    decisions = [r for r in own.values() if DECISION_SUBJECT.search(r["subject"]) and r["code_files"]
                 and r["commit"] not in fixes and r["commit"] not in reverted and not r["bulk"]]
    for r in _rank_commits(decisions):
        out.append(question(
            "decision", name,
            'In %s, commit %s "%s": why did you make this change, and what was wrong with the way before?' % (
                name, short(r["commit"]), clip(r["subject"], 80)),
            'why %s "%s"' % (short(r["commit"]), clip(r["subject"], 60)),
            [ev_commit(hist.name, r["commit"])], [r["body"]], key="decision:" + r["commit"]))

    used = fixes | reverted | {r["commit"] for r in decisions}
    rest = sorted((r for r in own.values() if r["commit"] not in used and not r["bulk"] and r["code_files"]),
                  key=lambda r: (-r["added"], r["time"], r["commit"]))
    if rest:
        out.append(own_commit_question(p, hist, rest[0]))
        # the largest commit's message may say nothing the final repository does not (or nothing at all). Then the
        # one whose message says most that no file does is kept as a spare: the plan takes it only for a project
        # that has no other question whose answer can confirm authorship (plan, step 5; Campus Eats of candidate_02)
        vocab = p["repo_obj"].vocabulary()
        if not history_only(out[-1], vocab):
            spare = [(len(history_words(q, vocab)), -i, q) for i, q in
                     enumerate(own_commit_question(p, hist, r) for r in rest[1:])]
            spare = [x for x in spare if x[0] >= HISTORY_ONLY_MIN_WORDS]
            if spare:
                q = max(spare, key=lambda x: x[:2])[2]
                q["spare"] = True
                out.append(q)
    for q in out:
        q["history_only"] = history_only(q, p["repo_obj"].vocabulary())
    return out


def own_commit_question(p, hist, r):
    files = ", ".join(path for _, path in r["code_files"][:2])
    return question(
        "own_commit", p["name"],
        'In %s, your commit %s "%s" changed %s. What was the hardest part of it, and what did you try '
        'that did not work?' % (p["name"], short(r["commit"]), clip(r["subject"], 70), files),
        'the hard part of %s "%s"' % (short(r["commit"]), clip(r["subject"], 60)),
        [ev_commit(hist.name, r["commit"])] + [ev_code(hist.name, path, 1, 1)
                                               for _, path in r["code_files"][:1] if path in p["repo_obj"].text],
        [r["body"]], key="own_commit:" + r["commit"])


def history_words(q, vocabulary):
    """Words of the commit message behind a history question that neither the question nor any file of the final
    repository has."""
    if q["kind"] not in JUDGE_HISTORY_KINDS:
        return set()
    return beyond_code(" ".join(q["points"]), q["question"], vocabulary)


def history_only(q, vocabulary):
    """True when the commit message says something the final repository does not: only then can an answer show
    what only the author knows (judge.history_only)."""
    return len(history_words(q, vocabulary)) >= HISTORY_ONLY_MIN_WORDS


def confirms(q):
    """True when a good answer to the question can confirm authorship (report.project_verdict): level 2 or more, not
    about what the candidate would do (level 4), not about a resume claim or removed credit."""
    return AREA_CLEAR_MIN_LEVEL <= q["level"] <= AUTHOR_MAX_QUESTION_LEVEL and q["kind"] not in FLAG_KINDS


def how_question(p, index, hist):
    """The longest function in the largest code files, preferring the candidate's own lines."""
    repo = p["repo_obj"]
    if index is None:
        return None
    files = sorted(((len(repo.text[f]), f) for f in repo.text
                    if not repo.doc[f] and not _is_test_path(f) and not is_generated(f)
                    and (repo.name, f) in index.symbols), key=lambda nf: (-nf[0], nf[1]))[:3]
    team = len(hist.facts["authors"]) > 1
    best = None
    for _, f in files:
        owners = None
        if team and hist.mine:
            try:
                owners = repo.blame(f)
            except gitrepo.GitError:
                owners = None
        for s in index.symbols[(repo.name, f)]:
            n = s["end"] - s["start"] + 1
            short_name = re.split(r"[.:]+", s["name"])[-1]
            if s["kind"] not in ("function", "method") or n < HOW_MIN_LINES or \
                    short_name.lower() in ("main", "__init__", "constructor") or short_name.startswith("test"):
                continue
            mine = 1.0
            if owners is not None:
                lines = owners[s["start"] - 1:s["end"]]
                mine = sum(1 for c in lines if c in hist.mine) / max(len(lines), 1)
                if mine < 0.5:
                    continue
            key = (-mine, -n, f, s["start"])
            if best is None or key < best[0]:
                best = (key, f, s)
    if best is None:
        return script_question(p, files, hist, team)
    _, f, s = best
    return question(
        "how", p["name"],
        "In %s, walk me through how %s in %s works: what goes in, what it does step by step, and what "
        "comes out." % (p["name"], s["name"], f),
        "how %s in %s works" % (s["name"], f),
        [ev_code(repo.name, f, s["start"], s["end"])], key="how:%s:%s" % (f, s["name"]))


def script_question(p, files, hist, team):
    """The same question for code without functions (a script that runs from top to bottom): about its longest file.
    Without it such a project had no question whose answer shows how the code works."""
    repo = p["repo_obj"]
    for n, f in files:
        if n < HOW_MIN_LINES:
            continue
        if team and hist.mine:
            try:
                owners = repo.blame(f)
            except gitrepo.GitError:
                continue
            if sum(1 for c in owners if c in hist.mine) < 0.5 * len(owners):
                continue
        return question(
            "how", p["name"],
            "In %s, walk me through %s from top to bottom: what goes in, what happens step by step, and what comes "
            "out." % (p["name"], f), "how %s works" % f, [ev_code(repo.name, f, 1, n)], key="how:%s" % f)
    return None


def flag_questions(p, hist):
    """Ownership questions from contradicted claims, bulk commits, credit, team history, the build."""
    name, out = p["name"], []
    for c in p["claims"]:
        if c["status"] != "contradicted" or clean(c["claim"]) is None:
            continue
        out.append(question(
            "claim", name,
            'The resume says "%s". Which part of %s is that, and how did you build it?' % (clip(c["claim"], 140), name),
            'resume claim "%s" (contradicted)' % clip(c["claim"], 70), c["evidence"],
            [c.get("note") or ""], key="claim:" + c["claim"]))
    if hist is None:
        return out
    facts = hist.facts
    for b in facts["bulk"]["bulk_commits"][:1]:
        out.append(question(
            "bulk", name,
            "Most of %s arrived in one commit (%s, %d lines). What did the project look like before that "
            "commit, and where was it developed?" % (name, short(b["commit"]), b["added"]),
            "the %d-line commit %s and what came before it" % (b["added"], short(b["commit"])),
            [ev_commit(hist.name, b["commit"])], key="bulk"))
    att = facts.get("attribution") or {}
    for r in att.get("removed", [])[:1]:
        names = [d for d in r.get("dropped", []) if not d.startswith("http") and clean(d)]
        if not names:
            continue
        out.append(question(
            "credit", name,
            "An earlier README of %s credited %s. How does %s relate to that work, and which parts did you "
            "write yourself?" % (name, " and ".join('"%s"' % clip(d, 50) for d in names[:2]), name),
            "credit removed in %s" % short(r["commit"]), [ev_commit(hist.name, r["commit"])],
            [r.get("removed", "")], key="credit"))
    if not att.get("removed"):
        for h in att.get("license_holders", [])[:1]:
            out.append(question(
                "credit", name,
                "The %s of %s names %s as the copyright holder. How does %s relate to their work, and which "
                "parts did you write yourself?" % (h["path"], name, clip(h["holder"], 50), name),
                "licence holder %s" % clip(h["holder"], 40), [ev_code(hist.name, h["path"], h["line"], h["line"])],
                key="credit"))
    share = next((f for f in p["sheet"] if f["kind"] == "share"), None)
    if share and share.get("flag") == "team":
        out.append(question(
            "team", name,
            "Several people committed to %s. Which parts did you build yourself, and how was the work split?" % name,
            "the candidate's own part of a team project", share["evidence"], [share["text"]], key="team"))
    elif share and share.get("flag") == "unmatched":
        other = share.get("account")
        out.append(question(
            "identity", name,
            "The repository of %s is under the account %s, your resume names %s, and no commit matches your resume. "
            "Who wrote this code, and which parts are yours?" % (name, clip(other["owner"], 40),
                                                               clip(" and ".join(other["own"]), 60)) if other else
            "No commit in %s matches the name or email on the resume. Under which name or email did you "
            "commit, and which parts did you write?" % name,
            "who made the commits", share["evidence"], key="identity"))
    built = p["built"]
    if built and built.get("status") == "failure" and built.get("evidence"):
        cause = built.get("cause") or {}
        if cause.get("fault") == "packaging" and cause.get("missing") and cause.get("kind") == "wrong_case":
            out.append(question(
                "missing_file", name,
                "The build of %s fails because the code asks for %s, but the repository has %s. What is in %s, "
                "and how would you fix the build?" % (name, cause["missing"], cause["at"], cause["at"]),
                "why %s is not found (the repository has %s)" % (cause["missing"], cause["at"]), built["evidence"],
                [cause.get("explanation", "")], key="build"))
        elif cause.get("fault") == "packaging" and cause.get("missing"):
            out.append(question(
                "missing_file", name,
                "The build of %s fails because %s is not in the repository. What is in %s, and how would you "
                "fix the build?" % (name, cause["missing"], cause["missing"]),
                "what %s holds (missing from the repository)" % cause["missing"], built["evidence"],
                [cause.get("explanation", "")], key="build"))
        else:
            quote = clean(cause.get("quote") or "")
            out.append(question(
                "build_error", name,
                "The build of %s fails%s. What causes it, and how would you fix it?" % (
                    name, ' with "%s"' % clip(quote, 100) if quote else ""),
                "why the build fails", built["evidence"], [cause.get("explanation", "")], key="build"))
    return out


def _not_mine(repo, hist, evidence):
    """True when the code a question cites was mostly written by others (team repositories only, git blame)."""
    if repo is None or hist is None or len(hist.facts["authors"]) < 2 or not hist.mine:
        return False
    for e in evidence:
        if e.get("type") == "code" and e["path"] in repo.text:
            try:
                owners = repo.blame(e["path"])[e["start_line"] - 1:e["end_line"]]
            except gitrepo.GitError:
                return False
            return sum(1 for c in owners if c in hist.mine) < 0.5 * max(len(owners), 1)
    return False


def job_questions(p, job, shown_elsewhere=frozenset(), hist=None):
    """One requirement the code shows (not a bare language) and one it does not, must-have first. A requirement
    another of the candidate's projects shows is not asked as missing here (own_02: "Labslot does not use Go, how
    would you add it?" while the other project is all Go)."""
    fit = p["fit"]
    if not fit:
        return []
    quotes = {r["id"]: r["quote"] for r in job["requirements"]}
    rows = fit["requirements"]
    out = []

    def order(r):
        return (r["kind"] != "must", -r["score"], r["requirement"])
    # in a team repository only code the candidate wrote (own_02: the REST server was a teammate's)
    shown = [r for r in rows if status(r) == "shown" and r["phrase"] and "of the code" not in r["phrase"]
             and not _not_mine(p["repo_obj"], hist, r["evidence"][:1])]
    for r in sorted(shown, key=order)[:2]:
        out.append(question(
            "fit_shown", p["name"],
            "The job asks for %s. %s has %s: how does that part work, and what would you change before "
            "running it in production?" % (r["name"], p["name"], clip(r["phrase"], 80)),
            "job requirement %s, shown by %s" % (r["name"], clip(r["phrase"], 50)),
            [{"type": "job_description", "quote": quotes[r["requirement"]]}] + r["evidence"][:2],
            key="fit:" + r["requirement"]))
    # a requirement a contradicted claim is about is already asked about through the claim
    claimed = " ".join(c["claim"].lower() for c in p["claims"] if c["status"] == "contradicted")
    missing = [r for r in rows if status(r) == "missing" and r["requirement"] not in shown_elsewhere
               and not set(r["detectors"] or [r["concept"]]) & set(FIT_NOT_ADDABLE)
               and not re.search(r"\b%s\b" % re.escape(r["name"].lower()), claimed)]
    for r in sorted(missing, key=lambda r: (r["kind"] != "must", r["requirement"]))[:2]:
        out.append(question(
            "fit_missing", p["name"],
            "The job asks for %s, which %s does not use. How would you add it to %s, and what would change?" % (
                r["name"], p["name"], p["name"]),
            "how %s would be added to %s" % (r["name"], p["name"]),
            [{"type": "job_description", "quote": quotes[r["requirement"]]}], key="fit:" + r["requirement"]))
    return out


def project_questions(p, index, job, shown_elsewhere=frozenset()):
    """The whole bank for one project. p: name, rank, repo_obj, facts, built, sheet, claims, fit, cand."""
    out = []
    readme = [f for f in p["sheet"] if f["kind"] in ("readme", "code")]
    if p["repo_obj"] is None:
        quote = p.get("header")
        out.append(question("what", p["name"],
                            "In a few sentences, what does %s do, and how did you build it?" % p["name"],
                            "what the project does (no repository)",
                            [{"type": "resume", "quote": quote}] if quote else []))
        return out + flag_questions(p, None) + job_questions(p, job, shown_elsewhere)
    hist = History(p["repo_obj"], p["facts"], p["cand"])
    out.append(question("what", p["name"], "In a few sentences, what does %s do, and who would use it?" % p["name"],
                        "what %s does" % p["name"], [e for f in readme for e in f["evidence"]][:2]))
    how = how_question(p, index, hist)
    if how:
        out.append(how)
    out += flag_questions(p, hist)
    out += history_questions(p, hist)
    parts = [f for f in p["sheet"] if f["kind"] == "part"]
    if parts:
        main_file = parts[0]
        texts = " ".join(f["text"] for f in p["sheet"] if f["kind"] in ("readme", "part"))
        load = "users at the same time" if WEB.search(texts) else "data"
        out.append(question(
            "extend", p["name"],
            "If %s had to handle a hundred times more %s, what would break first, and what would you change?" % (
                p["name"], load),
            "scaling %s to a hundred times more %s" % (p["name"], load), main_file["evidence"]))
    out += job_questions(p, job, shown_elsewhere, hist)
    return out


# ---- the plan ----

def score(q, rank):
    factor = PROJECT_FACTOR[min(rank, len(PROJECT_FACTOR) - 1)]
    bonus = POINTS_BONUS if any(q["points"]) and q["kind"] in ("revert", "decision", "fix", "own_commit") else 0.0
    return round(KIND_WEIGHT[q["kind"]] * factor + bonus, 4)


def plan(projects, index, job):
    """(plan, bank). projects in brief order, each a dict for project_questions."""
    bank = []
    for rank, p in enumerate(projects):
        others = {r["requirement"] for o in projects if o is not p and o["fit"]
                  for r in o["fit"]["requirements"] if status(r) == "shown"}
        for k, q in enumerate(project_questions(p, index, job, others)):
            if not q["evidence"]:
                continue
            q["weight"] = score(q, rank)
            q["order"] = (rank, k)
            bank.append(q)
    ranked = sorted(bank, key=lambda q: (-q["weight"], q["order"]))

    picked = []
    area_n = dict.fromkeys(AREAS, 0)
    kind_n = {}

    def fits(q, strict=True, spare=False):
        if q in picked or (q.get("spare") and not spare):
            return False
        same = [x for x in picked if x["project"] == q["project"] and x["key"] == q["key"]]
        if same:
            return False
        per_kind = sum(1 for x in picked if x["kind"] == q["kind"])
        if strict and (area_n[q["area"]] >= AREA_CAP[q["area"]] or per_kind >= KIND_CAP.get(q["kind"], 1)):
            return False
        return True

    def take(q):
        picked.append(q)
        area_n[q["area"]] += 1
        kind_n[q["kind"]] = kind_n.get(q["kind"], 0) + 1

    # 1. the opener: what the most relevant project does
    opener = next((q for q in ranked if q["kind"] == "what" and q["order"][0] == 0), None)
    if opener:
        take(opener)
    # 2. every area at least once
    for area in AREAS:
        if area_n[area] == 0:
            q = next((q for q in ranked if q["area"] == area and fits(q, strict=False)), None)
            if q:
                take(q)
    # 3. every project at least once (beyond its opener), ownership first
    for rank, p in enumerate(projects):
        if any(x["project"] == p["name"] and x["kind"] != "what" for x in picked) or len(picked) >= PLAN_QUESTIONS:
            continue
        mine = [q for q in ranked if q["project"] == p["name"] and q["kind"] != "what"]
        q = next((q for q in mine if q["area"] == "ownership" and fits(q)), None) or \
            next((q for q in mine if fits(q)), None)
        if q:
            take(q)
    # 4. the best of the rest; a kind already asked about a project counts less each time
    while len(picked) < PLAN_QUESTIONS:
        def worth(q):
            same = sum(1 for x in picked if x["project"] == q["project"] and x["kind"] == q["kind"])
            return q["weight"] * SAME_KIND_FACTOR ** same
        left = [q for q in ranked if fits(q)]
        if not left:
            break
        take(min(left, key=lambda q: (-worth(q), q["order"])))

    # 5. every project asked about gets a question whose answer can confirm authorship, when the bank has one: first
    #    one about what only the commit messages say. It takes the place of the lowest-weight question that is not
    #    the opener, not an ownership flag (MUST_ASK), not the last of its area or of its project, and not the last
    #    that can confirm its project. Campus Eats (candidate_02) got only claim and "how would you" questions, which
    #    never confirm it, and was Author on answers anyone could give (doc/personas.md, "After day 20").
    for p in projects:
        about = [x for x in picked if x["project"] == p["name"]]
        if not about or any(confirms(x) for x in about):
            continue
        mine = [q for q in ranked if q["project"] == p["name"] and confirms(q) and fits(q, strict=False, spare=True)]
        best = next((q for q in mine if q.get("history_only")), None) or next(iter(mine), None)
        if best is None:
            continue
        if len(picked) >= PLAN_QUESTIONS:
            def removable(x):
                if x is opener or x["kind"] in MUST_ASK or sum(1 for y in picked if y["area"] == x["area"]) < 2 \
                        or sum(1 for y in picked if y["project"] == x["project"]) < 2:
                    return False
                return not confirms(x) or sum(1 for y in picked if y["project"] == x["project"] and confirms(y)) > 1
            out = sorted((x for x in picked if removable(x)), key=lambda x: (x["weight"], [-k for k in x["order"]]))
            if not out:
                continue
            picked.remove(out[0])
            area_n[out[0]["area"]] -= 1
            kind_n[out[0]["kind"]] -= 1
        take(best)

    # interview order: the opener, then by level (what, how, why, extend), then by weight
    first = [opener] if opener in picked else []
    rest = sorted((q for q in picked if q is not opener), key=lambda q: (q["level"], -q["weight"], q["order"]))
    return first + rest, bank


def plan_items(chosen):
    """The plan objects of the brief: area and focus, plus the question and its evidence."""
    return [{"area": q["area"], "focus": q["focus"], "question": q["question"], "project": q["project"],
             "level": q["level"], "kind": q["kind"], "reason": q["reason"], "evidence": q["evidence"],
             "points": [p for p in q["points"] if p]} for q in chosen]


def coverage(chosen):
    return sorted({q["area"] for q in chosen}) == sorted(AREAS)


def history_based(chosen):
    return [q for q in chosen if q["kind"] in ("revert", "decision", "fix", "own_commit", "bulk", "missing_file")]
