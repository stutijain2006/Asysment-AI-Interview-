"""The seven harness methods.

start() runs the evidence engine and writes the brief and the plan; record()
judges each answer against the question that was asked (judge.py); interview.py
decides follow-ups, what to suggest next and the live notes; report.py turns all
of it into verdicts, levels and the heuristics list. rank() is called on its own,
in a new process, and sorts the finished reports (ranker.py).
"""

import os
import re
import sys
import time

from . import (brief, build, claims, codeindex, evidence, factsheet, forensics, interview, jd, judge, llm,
               planner, ranker, relevance, report, resume)

same_question = interview.same_question
MAX_QUESTIONS = interview.MAX_QUESTIONS
AREAS = interview.AREAS



def log(message):
    print(message, file=sys.stderr, flush=True)


def make_llm():
    """The local model, or None (no model file, or INTERVIEWER_NO_LLM=1): templates are used then."""
    if os.environ.get("INTERVIEWER_NO_LLM") == "1":
        log("LLM switched off by INTERVIEWER_NO_LLM")
        return None
    if not os.path.isfile(llm.MODEL_PATH):
        log("no model file, the brief uses templates")
        return None
    return llm.LLM()


class Interviewer:

    def __init__(self):
        self.mode = "copilot"
        self.projects = []
        self.current_question = None
        self.forensics = {}
        self.builds = {}
        self.resume = None
        self.resume_text = ""
        self.claims = {}            # project name -> checked claims
        self.repos = {}             # repo name -> claims.Repo (text at HEAD, masks, blame)
        self.index = None           # codeindex.Index over all repos
        self.job = None             # jd.parse() of the job description
        self.fit = {}               # project name -> relevance.score_project()
        self.sheets = {}            # project name -> fact sheet (factsheet.project_facts)
        self.checker = None         # evidence.Checker, cleans every reply's evidence
        self.llm = None
        self.plan = []              # planned questions (planner.plan), in interview order
        self.state = interview.Interview([])     # suggest / asked / record / notes state, made in start()
        self.judge = None           # judge.Judge, made at the end of start()
        self.urls = {}              # repo name -> its link
        self.current = None         # the question being answered: a planned one or judge.own_question()
        self.brief_projects = []    # the brief's projects, for the report
        self.brief_calls = []       # the brief writer's model calls: (what, seconds, kept, dropped)

    def start(self, resume, repos, job_description, build_results, mode):
        started = time.monotonic()
        self.mode = mode
        builds = {b["repo"]: b for b in build_results}

        for repo in repos:
            t0 = time.monotonic()
            try:
                self.forensics[repo["name"]] = forensics.analyse(repo["path"], repo["name"])
            except Exception as exc:  # one unreadable repo must not stop the interview
                log("forensics failed for %s: %s" % (repo["name"], exc))
            log("forensics %s: %.2f s" % (repo["name"], time.monotonic() - t0))

        paths = {repo["name"]: repo["path"] for repo in repos}
        build_texts = {}
        for result in build_results:
            t0 = time.monotonic()
            build_texts[result["repo"]] = [build.read_text(result.get("build_log_path")),
                                           build.read_text(result.get("run_output_path"))]
            try:
                self.builds[result["repo"]] = build.analyse(result, paths.get(result["repo"]))
            except Exception as exc:  # same rule: a bad log must not stop the interview
                log("build analysis failed for %s: %s" % (result["repo"], exc))
            log("build %s: %.2f s" % (result["repo"], time.monotonic() - t0))

        for repo in repos:
            facts = self.forensics.get(repo["name"])
            if facts is not None:
                try:
                    self.repos[repo["name"]] = claims.Repo(repo["path"], repo["name"], facts)
                except Exception as exc:
                    log("reading %s failed: %s" % (repo["name"], exc))
        projects = self._resume_projects(resume, repos)
        t0 = time.monotonic()
        try:
            self.index = codeindex.Index([self.repos[n] for n in sorted(self.repos)],
                                         brief.name_cutter(self.resume))
            log("code index: %d chunks in %.2f s" % (len(self.index.chunks), time.monotonic() - t0))
        except Exception as exc:
            log("code index failed: %s" % exc)
        job_text = self._read_job(job_description)
        self.checker = evidence.Checker(paths, self.resume_text, job_text, build_texts)
        brief_projects = []
        for project in projects:
            name, repo_name = project["name"], project["repo"]
            result = builds.get(repo_name)
            status = result["status"] if result else "unknown"
            t0 = time.monotonic()
            checked = self._check_claims(project, repo_name, result)
            log("claims %s: %d in %.2f s" % (name, len(checked), time.monotonic() - t0))
            self.claims[name] = checked
            sheet = self._facts(repo_name)
            statements = [{"text": f["text"], "evidence": f["evidence"], "kind": f["kind"]} for f in sheet]
            fit_text = self._relevance(name, repo_name, statements)
            self.sheets[name] = sheet
            self.projects.append({"name": name, "repo": repo_name})
            brief_projects.append({
                "name": name,
                "repo": repo_name,
                "overview": "",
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

        # claims and statements are checked before the writer may cite them
        self.checker.clean_brief({"projects": brief_projects})

        # the LLM only words what the fact sheets already hold (see brief.py)
        self.llm = make_llm()
        writer = brief.Writer(self.llm, brief.redactor(self.resume), started=started)
        by_name = {q["name"]: q for q in projects}
        for p in brief_projects:
            if p["repo"] is None:
                p["overview"], p["overview_evidence"] = self._no_repo_overview(by_name[p["name"]])
            else:
                p["overview"], p["overview_evidence"] = writer.overview(p["name"], self.sheets[p["name"]])
        headlines = {name: relevance.headline(fit) for name, fit in self.fit.items()}
        summary, summary_evidence = writer.summary(
            brief.summary_facts(brief_projects, self.sheets, self.claims), brief_projects, self.job, headlines)

        self.plan = self._plan(brief_projects, by_name)
        self.brief_projects = brief_projects
        reply = {
            "summary": summary,
            "summary_evidence": summary_evidence,
            "projects": brief_projects,
            "plan": planner.plan_items(self.plan),
        }
        self.checker.clean_brief(reply)
        self.judge = judge.Judge(self.llm, brief.redactor(self.resume), self.repos, self.index,
                                 projects=self.projects)
        self.state = interview.Interview(self.plan, mode, {p["name"]: p["claims"] for p in brief_projects},
                                         self._other_authors())
        self.brief_calls = list(writer.calls)
        log("start: %.1f s, LLM calls: %s, %s" % (time.monotonic() - started, writer.calls or "none", llm.peak_ram()))
        return reply

    def _other_authors(self):
        """{project: names of the people other than the candidate who committed to its repository}."""
        out = {}
        for p in self.projects:
            facts = self.forensics.get(p["repo"])
            if facts is None or self.resume is None:
                continue
            mine = resume.candidate_authors(facts["authors"], self.resume, self.resume["projects"])
            own = {w.lower() for a in facts["authors"] if a["id"] in mine for n in a["names"] for w in n.split()}
            out[p["name"]] = sorted({w.lower() for a in facts["authors"] if a["id"] not in mine for n in a["names"]
                                     for w in re.findall(r"[^\W\d_]{3,}", n)} - own)
        return out

    def _plan(self, brief_projects, by_name):
        """The interview plan from the question bank; every question's evidence checked."""
        t0 = time.monotonic()
        rows = []
        for p in brief_projects:
            repo_name = p["repo"]
            facts = self.forensics.get(repo_name) if repo_name else None
            rows.append({
                "name": p["name"], "repo_obj": self.repos.get(repo_name) if repo_name else None,
                "facts": facts, "built": self.builds.get(repo_name) if repo_name else None,
                "sheet": self.sheets.get(p["name"], []), "claims": p["claims"], "fit": self.fit.get(p["name"]),
                "cand": resume.candidate_authors(facts["authors"], self.resume, self.resume["projects"])
                if facts else [],
                "header": by_name[p["name"]].get("header"),
            })
            if rows[-1]["repo_obj"] is None:
                rows[-1]["facts"] = None
        try:
            chosen, bank = planner.plan(rows, self.index, self.job)
        except Exception as exc:     # the brief must still come out
            log("planner failed: %s" % exc)
            return []
        for q in chosen:
            q["evidence"] = self.checker.clean(q["evidence"], "plan %s" % q["kind"])
        log("plan: %d of %d questions in %.2f s: %s" % (len(chosen), len(bank), time.monotonic() - t0,
                                                         ", ".join("%s/%s" % (q["area"], q["kind"]) for q in chosen)))
        return chosen

    def _facts(self, repo_name):
        """The fact sheet of a repo, with every fact's evidence checked; facts left bare are dropped."""
        repo = self.repos.get(repo_name) if repo_name else None
        built = self.builds.get(repo_name) if repo_name else None
        sheet = []
        try:
            if repo is not None:
                facts = self.forensics[repo_name]
                cand = resume.candidate_authors(facts["authors"], self.resume, self.resume["projects"])
                sheet = factsheet.project_facts(repo, facts, built, self.index, cand)
                other = resume.other_account(self.resume, self.urls.get(repo_name), cand)
                for f in sheet if other else ():
                    if f.get("flag") == "unmatched":
                        f.update(text=factsheet.other_account_text(other), account=other)
            elif built and built.get("evidence"):
                sheet = [factsheet.fact("build", built["summary"], built["evidence"])]
        except Exception as exc:     # the brief must still come out
            log("fact sheet failed for %s: %s" % (repo_name, exc))
        out = []
        for f in sheet:
            f["evidence"] = self.checker.clean(f["evidence"], "%s %s fact" % (repo_name, f["kind"]))
            if f["evidence"]:
                out.append(f)
        return out

    def _no_repo_overview(self, project):
        header = project.get("header")
        if header and self.checker.problem({"type": "resume", "quote": header}) is None:
            return ('No repository was given for this project. The resume describes it as: "%s"' % header,
                    [{"type": "resume", "quote": header}])
        return "No repository was given for this project.", []

    def _read_job(self, job_description):
        """Parses the job description into self.job and returns its text."""
        text = ""
        try:
            with open(job_description["path"], encoding="utf-8", errors="replace") as f:
                text = f.read()
        except (OSError, KeyError, TypeError) as exc:
            log("job description could not be read: %s" % exc)
        job = jd.parse(text)
        log("job: %r, %d requirements%s" % (job["title"], len(job["requirements"]),
                                            ", vague: " + "; ".join(job["vague_reasons"]) if job["vague"] else ""))
        self.job = job
        return text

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
            st["kind"] = "relevance"
            statements.append(st)
        return relevance.text(self.fit[name], self.job["title"])

    def _resume_projects(self, resume_arg, repos):
        """Resume projects with their repo. Falls back to one project per repo."""
        text = ""
        try:
            with open(resume_arg["text_path"], encoding="utf-8", errors="replace") as f:
                text = f.read()
        except (OSError, KeyError, TypeError) as exc:
            log("resume could not be read: %s" % exc)
        self.resume_text = text
        self.resume = resume.parse(text)
        profiles, emails = resume.pdf_links(resume_arg.get("pdf_path") if isinstance(resume_arg, dict) else None)
        self.resume["profiles"] = sorted(set(self.resume["profiles"]) | set(profiles))
        self.resume["emails"] = sorted(set(self.resume["emails"]) | set(emails))
        self.urls = {r["name"]: r.get("url") for r in repos}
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
        if len(self.state.turns) >= MAX_QUESTIONS:
            return {"question": None, "reason": "Question limit reached."}
        nxt = self.state.next()
        if nxt is None:
            stop = self.state.stop_reason() if self.mode == "ai_only" else None
            if stop:
                log("ai_only stop after %d turns: %s" % (len(self.state.turns), stop))
                return {"question": None, "reason": stop + " The interview can end."}
            reason = "Every planned question was asked."
            if self.mode == "copilot":
                reason += " Ask your own question or end the interview."
            return {"question": None, "reason": reason}
        out = {"question": nxt["question"], "reason": self.state.moving_on(nxt) + nxt["reason"], "area": nxt["area"],
               "project": nxt["project"]}
        if nxt["evidence"]:
            out["evidence"] = nxt["evidence"]
        return out

    def asked(self, question):
        # the suggestion counts as asked when the interviewer kept most of its words; the answer is then
        # judged with the plan's record, against the words that were actually asked
        self.current_question = question
        self.current = self.state.on_asked(question, self._own_question)
        return {}

    def _own_question(self, question):
        last = None
        if self.state.turns:
            last = next((p for p in self.projects if p["name"] == self.state.turns[-1]["judged"].get("project")),
                        None)
        return judge.own_question(question, self.projects, last, self.job, self.repos)

    def record(self, candidate_answer):
        turn = len(self.state.turns) + 1
        question = self.current_question or ""
        q = self.current or self._own_question(question)
        self.checker.add_answer(turn, candidate_answer)
        try:
            res = self.judge.judge(turn, question, q, candidate_answer or "")
        except Exception as exc:     # a judging bug must not stop the interview
            log("judge failed on turn %d: %s" % (turn, exc))
            res = {"turn": turn, "project": q.get("project"), "area": q["area"], "level": None,
                   "question_level": q["level"], "status": "error",
                   "assessment": "The answer was recorded but could not be judged.",
                   "evidence": [], "matches": [], "insists": None, "record": [], "unconfirmed": False}
        res["evidence"] = self.checker.clean(res["evidence"], "turn %d" % turn)
        try:
            follow_up = self.state.on_judged(question, candidate_answer, q, res)
        except Exception as exc:     # same rule for the state machine
            log("interview state failed on turn %d: %s" % (turn, exc))
            follow_up = None
        if follow_up:
            self.state.pending["evidence"] = self.checker.clean(self.state.pending["evidence"],
                                                                "follow-up %d" % turn)
            log(self.state.pending["reason"])
        self.current_question, self.current = None, None
        d = res.get("disagrees")
        if d:
            res["assessment"] += " It disagrees with turn %d about who wrote it: \"%s\"." % (
                d["turn"], judge.clip(d["before"], 120).rstrip("."))
            quotes = [{"type": "answer", "turn": turn, "quote": d["now"]},
                      {"type": "answer", "turn": d["turn"], "quote": d["before"]}]
            res["evidence"] += [e for e in self.checker.clean(quotes, "turn %d" % turn) if e not in res["evidence"]]
        reply = {"assessment": res["assessment"], "follow_up": follow_up}
        if res["evidence"]:
            reply["evidence"] = res["evidence"]
        return reply

    def notes(self):
        """See interview.Interview.notes: no LLM, rendered from the judged turns and the claim checks."""
        out = self.state.notes()
        for key in ("verified", "contradicted"):
            kept = []
            for n in out[key]:
                n["evidence"] = self.checker.clean(n["evidence"], "note")
                (kept if n["evidence"] else out["unclear"]).append(n)
            out[key] = kept
        for n in out["unclear"]:
            n["evidence"] = self.checker.clean(n["evidence"], "note")
        return out

    def report(self):
        """See report.py: rules over the repository signals and the judged turns, no LLM. Every evidence list is
        checked again; a level or an Author / Not Author verdict left without evidence becomes null / Inconclusive."""
        t0 = time.monotonic()
        try:
            out = report.build(self._report_context())
        except Exception as exc:     # the report must still come out
            log("report failed: %s" % exc)
            out = self._empty_report("The report could not be built (%s), so nothing is judged." % exc)
        out["evidence"] = self.checker.clean(out["evidence"], "report") if self.checker else []
        if out["verdict"] != "Inconclusive" and not out["evidence"]:
            out["verdict"] = "Inconclusive"
        for p in out["projects"]:
            p["evidence"] = self.checker.clean(p["evidence"], "report %s" % p["name"]) if self.checker else []
            if p["verdict"] != "Inconclusive" and not p["evidence"]:
                p["verdict"] = "Inconclusive"
        for item in list(out["skills"].values()) + out["job_fit"]:
            item["evidence"] = self.checker.clean(item["evidence"], "report level") if self.checker else []
            if item["level"] is not None and not any(e["type"] != "job_description" for e in item["evidence"]):
                item["level"] = None
        log("report: %s in %.2f s, %s" % (out["verdict"], time.monotonic() - t0, llm.peak_ram()))
        return out

    def _report_context(self):
        cand = {}
        for name, facts in self.forensics.items():
            cand[name] = resume.candidate_authors(facts["authors"], self.resume, self.resume["projects"]) \
                if self.resume else []
        other = {name: resume.other_account(self.resume, self.urls.get(name), ids) for name, ids in cand.items()} \
            if self.resume else {}
        stop = None
        if self.mode == "ai_only" and self.state.turns:
            stop = self.state.stop_reason()
        # the brief keeps only claim, status, evidence and note; the report also needs which checks decided them
        projects = [dict(p, claims=self.claims.get(p["name"], [])) for p in self.brief_projects or self.projects]
        return {"projects": projects,
                "repos": self.repos, "forensics": self.forensics, "builds": self.builds, "cand": cand, "other": other,
                "fit": self.fit,
                "job": self.job or {"requirements": []}, "turns": self.state.turns, "plan": self.plan,
                "mode": self.mode, "follow_ups": self.state.follow_ups, "stop": stop, "brief_calls": self.brief_calls}

    def _empty_report(self, text):
        return {
            "verdict": "Inconclusive", "evidence": [], "summary": text,
            "projects": [{"name": p["name"], "repo": p["repo"], "verdict": "Inconclusive", "evidence": []}
                         for p in self.projects],
            "skills": {area: {"level": None, "evidence": []} for area in AREAS if area != "job_fit"},
            "job_fit": [], "heuristics": [],
        }

    def rank(self, job_description, reports):
        """See ranker.py: a fixed sort key over the reports, no LLM and nothing from the interviews."""
        t0 = time.monotonic()
        self._read_job(job_description)
        out = ranker.rank(self.job, reports)
        log("rank: %d candidates in %.3f s" % (len(reports), time.monotonic() - t0))
        return out
