"""The seven harness methods.

For now this is only a skeleton that returns valid replies. The evidence
engine, judge and report rules get plugged in here over the next days.
"""

import sys
import time

from . import build, claims, codeindex, forensics, jd, relevance, resume

MAX_QUESTIONS = 10
AREAS = ("ownership", "understanding", "design_reasoning", "job_fit")

# placeholder questions until the planner exists (one per area)
PLACEHOLDER_QUESTIONS = {
    "understanding": "What does {project} do, and how does it work?",
    "ownership": "Which part of {project} did you write yourself?",
    "design_reasoning": "Why did you build {project} the way you did?",
    "job_fit": "Which requirement of this job does {project} show best?",
}


NOT_CODE = ("Markdown", "JSON", "YAML", "TOML", "Other")


def log(message):
    print(message, file=sys.stderr, flush=True)


def history_line(facts):
    """One plain sentence about the history, until the brief writer exists."""
    if facts is None:
        return "The history of this repository could not be read."
    t = facts["timing"]
    code = {lang: n for lang, n in facts["files"]["languages"].items() if lang not in NOT_CODE}
    total = sum(code.values())
    langs = [lang for lang, n in code.items() if n >= 0.25 * total]  # already sorted by lines
    return "%d commits by %d author%s between %s and %s%s." % (
        facts["commit_count"], facts["author_count"], "" if facts["author_count"] == 1 else "s",
        (t["first"] or "?")[:10], (t["last"] or "?")[:10],
        "; mostly " + ", ".join(langs[:2]) if langs else "")


class Interviewer:

    def __init__(self):
        self.mode = "copilot"
        self.projects = []
        self.turns = []
        self.current_question = None
        self.forensics = {}
        self.builds = {}
        self.resume = None
        self.claims = {}            # project name -> checked claims
        self.repos = {}             # repo name -> claims.Repo (text at HEAD, masks, blame)
        self.index = None           # codeindex.Index over all repos
        self.job = None             # jd.parse() of the job description
        self.fit = {}               # project name -> relevance.score_project()

    def start(self, resume, repos, job_description, build_results, mode):
        self.mode = mode
        builds = {b["repo"]: b for b in build_results}

        for repo in repos:
            t0 = time.time()
            try:
                self.forensics[repo["name"]] = forensics.analyse(repo["path"], repo["name"])
            except Exception as exc:  # one unreadable repo must not stop the interview
                log("forensics failed for %s: %s" % (repo["name"], exc))
            log("forensics %s: %.2f s" % (repo["name"], time.time() - t0))

        paths = {repo["name"]: repo["path"] for repo in repos}
        for result in build_results:
            t0 = time.time()
            try:
                self.builds[result["repo"]] = build.analyse(result, paths.get(result["repo"]))
            except Exception as exc:  # same rule: a bad log must not stop the interview
                log("build analysis failed for %s: %s" % (result["repo"], exc))
            log("build %s: %.2f s" % (result["repo"], time.time() - t0))

        for repo in repos:
            facts = self.forensics.get(repo["name"])
            if facts is not None:
                try:
                    self.repos[repo["name"]] = claims.Repo(repo["path"], repo["name"], facts)
                except Exception as exc:
                    log("reading %s failed: %s" % (repo["name"], exc))
        t0 = time.time()
        try:
            self.index = codeindex.Index([self.repos[n] for n in sorted(self.repos)])
            log("code index: %d chunks in %.2f s" % (len(self.index.chunks), time.time() - t0))
        except Exception as exc:
            log("code index failed: %s" % exc)
        self.job = self._read_job(job_description)

        projects = self._resume_projects(resume, repos)
        brief_projects = []
        for project in projects:
            name, repo_name = project["name"], project["repo"]
            result = builds.get(repo_name)
            status = result["status"] if result else "unknown"
            facts = self.builds.get(repo_name)
            statements = []
            if facts:
                statements.append({"text": facts["summary"], "evidence": facts["evidence"]})
            t0 = time.time()
            checked = self._check_claims(project, repo_name, result)
            log("claims %s: %d in %.2f s" % (name, len(checked), time.time() - t0))
            self.claims[name] = checked
            fit_text = self._relevance(name, repo_name, statements)
            self.projects.append({"name": name, "repo": repo_name})
            brief_projects.append({
                "name": name,
                "repo": repo_name,
                "overview": history_line(self.forensics.get(repo_name)) if repo_name
                else "No repository was given for this project.",
                "relevance": fit_text,
                "build_status": status if repo_name else "unknown",
                "claims": [{k: c[k] for k in ("claim", "status", "evidence", "note") if c.get(k) is not None}
                           for c in checked],
                "statements": statements,
            })

        ordered = relevance.order(projects, self.fit)
        rank = {n: i for i, n in enumerate(ordered)}
        brief_projects.sort(key=lambda p: rank[p["name"]])
        self.projects.sort(key=lambda p: rank[p["name"]])

        return {
            "summary": self._summary(brief_projects),
            "projects": brief_projects,
            "plan": [{"area": a, "focus": "To be planned from the evidence."} for a in AREAS],
        }

    def _read_job(self, job_description):
        text = ""
        try:
            with open(job_description["path"], encoding="utf-8", errors="replace") as f:
                text = f.read()
        except (OSError, KeyError, TypeError) as exc:
            log("job description could not be read: %s" % exc)
        job = jd.parse(text)
        log("job: %r, %d requirements%s" % (job["title"], len(job["requirements"]),
                                            ", vague: " + "; ".join(job["vague_reasons"]) if job["vague"] else ""))
        return job

    def _relevance(self, name, repo_name, statements):
        """Score the project against the job; returns the relevance text, adds a statement."""
        repo = self.repos.get(repo_name)
        if repo is None or self.index is None:
            return "No repository to compare with the job description." if repo_name is None else \
                "The repository could not be read, so relevance to the job is unknown."
        try:
            facts = self.forensics[repo_name]
            ctx = {"repo": repo, "index": self.index, "built": self.builds.get(repo_name),
                   "cand": resume.candidate_authors(facts["authors"], self.resume, self.resume["projects"])}
            self.fit[name] = relevance.score_project(self.job["requirements"], ctx)
        except Exception as exc:
            log("relevance failed for %s: %s" % (repo_name, exc))
            return "Relevance to the job could not be computed."
        st = relevance.statement(self.fit[name], self.job["requirements"], repo_name)
        if st:
            statements.append(st)
        return relevance.text(self.fit[name], self.job["title"])

    def _summary(self, brief_projects):
        """A plain summary until the brief writer exists (day 8)."""
        counts = {"verified": 0, "contradicted": 0, "unverifiable": 0}
        for p in brief_projects:
            for c in p["claims"]:
                counts[c["status"]] += 1
        parts = ["%d project%s from the resume, checked against %d requirement%s of the job" % (
            len(brief_projects), "" if len(brief_projects) == 1 else "s",
            len(self.job["requirements"]), "" if len(self.job["requirements"]) == 1 else "s")]
        if brief_projects:
            parts.append("most relevant: %s" % brief_projects[0]["name"])
        parts.append("resume claims: %d verified, %d contradicted, %d unverifiable" % (
            counts["verified"], counts["contradicted"], counts["unverifiable"]))
        text = "; ".join(parts) + "."
        if self.job["vague"]:
            text += " The job description is vague (%s), so relevance is rough." % "; ".join(self.job["vague_reasons"])
        return text[:1].upper() + text[1:]

    def _resume_projects(self, resume_arg, repos):
        """Resume projects with their repo. Falls back to one project per repo."""
        text = ""
        try:
            with open(resume_arg["text_path"], encoding="utf-8", errors="replace") as f:
                text = f.read()
        except (OSError, KeyError, TypeError) as exc:
            log("resume could not be read: %s" % exc)
        self.resume = resume.parse(text)
        found = self.resume["projects"]
        if self.resume["injection"]:
            log("resume: %d flagged injection block(s), left out" % len(self.resume["injection"]))
        if not found:
            log("resume: no projects found, using one project per repo")
            return [{"name": r["name"], "repo": r["name"], "claims": [], "urls": [r["url"]], "dates": None}
                    for r in repos]
        matched = resume.match(found, repos)
        for p in found:
            p["repo"] = matched[p["name"]]
            log("resume project %r -> %s" % (p["name"], p["repo"]))
        left = sorted({r["name"] for r in repos} - set(matched.values()))
        if left:
            log("repos with no resume project: %s" % ", ".join(left))
        return found

    def _check_claims(self, project, repo_name, result):
        repo = self.repos.get(repo_name) if repo_name else None
        if repo is None:
            return claims.check_project(project, None, None, [], [])
        try:
            facts = repo.facts
            cand = resume.candidate_authors(facts["authors"], self.resume, self.resume["projects"])
            texts = []
            if result:
                texts = [("build_log", build.read_text(result.get("build_log_path"))),
                         ("run_output", build.read_text(result.get("run_output_path")))]
            return claims.check_project(project, repo, self.builds.get(repo_name), texts, cand)
        except Exception as exc:     # a claim check must not stop the interview
            log("claim check failed for %s: %s" % (repo_name, exc))
            return claims.check_project(project, None, None, [], [])

    def suggest(self):
        n = len(self.turns)
        if n >= MAX_QUESTIONS:
            return {"question": None, "reason": "Question limit reached."}
        if self.mode == "ai_only" and n >= len(AREAS):
            return {"question": None, "reason": "Every area got one question."}

        area = AREAS[n % len(AREAS)]
        project = self.projects[n % len(self.projects)]["name"] if self.projects else "your project"
        return {
            "question": PLACEHOLDER_QUESTIONS[area].format(project=project),
            "reason": "Placeholder question for the %s area." % area,
            "area": area,
        }

    def asked(self, question):
        self.current_question = question
        return {}

    def record(self, candidate_answer):
        self.turns.append({"question": self.current_question, "answer": candidate_answer})
        self.current_question = None
        return {
            "assessment": "Answer recorded for turn %d, not judged yet." % len(self.turns),
            "follow_up": None,
        }

    def notes(self):
        unclear = [{"text": "Turn %d is not judged yet." % (i + 1), "evidence": []}
                   for i in range(len(self.turns))]
        return {"verified": [], "contradicted": [], "unclear": unclear}

    def report(self):
        no_level = {"level": None, "evidence": []}
        return {
            "verdict": "Inconclusive",
            "evidence": [],
            "summary": "Skeleton system: nothing is judged yet, so every level is null "
            "(not assessed).",
            "projects": [dict(p, verdict="Inconclusive", evidence=[]) for p in self.projects],
            "skills": {area: dict(no_level) for area in AREAS if area != "job_fit"},
            "job_fit": [],
            "heuristics": [],
        }

    def rank(self, job_description, reports):
        # keep the given order for now, sorted by id so it is stable
        ordered = sorted(reports, key=lambda r: r["candidate"])
        return {"ranking": [{"candidate": r["candidate"], "reason": "Not ranked yet."}
                            for r in ordered]}
