"""The seven harness methods.

For now this is only a skeleton that returns valid replies. The evidence
engine, judge and report rules get plugged in here over the next days.
"""

import sys
import time

from . import build, forensics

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

        brief_projects = []
        for repo in repos:
            result = builds.get(repo["name"])
            status = result["status"] if result else "unknown"
            facts = self.builds.get(repo["name"])
            statements = []
            if facts:
                statements.append({"text": facts["summary"], "evidence": facts["evidence"]})
            self.projects.append({"name": repo["name"], "repo": repo["name"]})
            brief_projects.append({
                "name": repo["name"],
                "repo": repo["name"],
                "overview": history_line(self.forensics.get(repo["name"])),
                "relevance": "Not compared with the job description yet.",
                "build_status": status,
                "claims": [],
                "statements": statements,
            })

        return {
            "summary": "Skeleton system: %d repositories received, nothing is analysed yet."
            % len(repos),
            "projects": brief_projects,
            "plan": [{"area": a, "focus": "To be planned from the evidence."} for a in AREAS],
        }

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
