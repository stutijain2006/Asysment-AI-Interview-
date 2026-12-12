"""Tests for the ranking: sort key, job fit points, Inconclusive handling, ties, odd reports.

    python3 -m unittest discover -s tests -v
"""

import copy
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from interviewer import ranker, report  # noqa: E402
from interviewer.system import Interviewer  # noqa: E402

JOB = {"requirements": [{"name": "SQL", "kind": "must"}, {"name": "Testing", "kind": "must"},
                        {"name": "Docker", "kind": "nice"}]}


def fit(name, level=None, shown=(), basis=None, asked=(), own=None):
    return {"requirement": name, "level": level, "evidence": [], "shown_in_code": list(shown),
            "own_code": list(shown if own is None else own),
            "basis": basis or ("asked" if level else None), "asked_turns": list(asked)}


def rep(verdict="Author", fits=(), projects=None, skills=(2, 2, 2), claims=()):
    projects = projects or [("P", verdict)]
    return {"verdict": verdict, "evidence": [], "summary": "s",
            "projects": [{"name": n, "repo": n.lower(), "verdict": v, "evidence": [],
                          "contradicted_claims": list(claims) if i == 0 else []}
                         for i, (n, v) in enumerate(projects)],
            "skills": {a: {"level": lv, "evidence": []} for a, lv in zip(ranker.SKILL_AREAS, skills)},
            "job_fit": list(fits), "heuristics": []}


def rank(job=JOB, **reports):
    return ranker.rank(job, [{"candidate": c, "report": r} for c, r in reports.items()])["ranking"]


def order(rows):
    return [r["candidate"] for r in rows]


SQL3 = [fit("SQL", 3), fit("Testing", 2)]


class OrderTest(unittest.TestCase):

    def test_verdict_comes_first(self):
        rows = rank(a=rep("Not Author", [fit("SQL", 4), fit("Testing", 4)]),
                    b=rep("Inconclusive", [fit("SQL", 4)]), c=rep("Author", [fit("SQL", 1)]))
        self.assertEqual(order(rows), ["c", "b", "a"])

    def test_job_fit_then_skills_then_id(self):
        rows = rank(b=rep(fits=SQL3), a=rep(fits=[fit("SQL", 2)], skills=(4, 4, 4)))
        self.assertEqual(order(rows), ["b", "a"])
        rows = rank(a=rep(fits=SQL3), b=rep(fits=SQL3, skills=(2, 2, 3)))
        self.assertEqual(order(rows), ["b", "a"])
        self.assertIn("on skill levels", rows[0]["reason"])

    def test_tie_is_said(self):
        rows = rank(b=rep(fits=SQL3), a=rep(fits=SQL3))
        self.assertEqual(order(rows), ["a", "b"])
        self.assertIn("tied with b, listed first only by id", rows[0]["reason"])

    def test_input_order_does_not_matter(self):
        reports = [{"candidate": c, "report": r} for c, r in (
            ("a", rep(fits=SQL3)), ("b", rep(fits=SQL3)), ("c", rep("Inconclusive")), ("d", rep("Not Author")))]
        out = ranker.rank(JOB, reports)
        before = copy.deepcopy(reports)
        self.assertEqual(ranker.rank(JOB, reports[::-1]), out)
        self.assertEqual(reports, before)       # the reports are not changed


class JobFitTest(unittest.TestCase):

    def points(self, r, job=JOB):
        return rank(job, a=r)[0]["points"]

    def test_nice_to_have_counts_half(self):
        self.assertEqual(self.points(rep(fits=[fit("SQL", 2)])), 0.8)
        self.assertEqual(self.points(rep(fits=[fit("Docker", 2)])), 0.4)

    def test_code_counts_only_in_author_projects(self):
        shown = [fit("SQL", shown=["P"])]
        self.assertEqual(self.points(rep(fits=shown)), 0.4)
        self.assertEqual(self.points(rep("Inconclusive", shown)), 0)
        self.assertEqual(self.points(rep("Author", shown, [("Q", "Author"), ("P", "Inconclusive")])), 0)

    def test_team_code_of_others_does_not_count(self):
        rows = rank(a=rep(fits=[fit("SQL", shown=["P"], own=[])]))
        self.assertEqual(rows[0]["points"], 0)
        self.assertIn("only in team code not shown to be theirs: SQL", rows[0]["reason"])

    def test_asked_without_a_level_is_not_saved_by_the_code(self):
        self.assertEqual(self.points(rep(fits=[fit("SQL", shown=["P"], asked=[4])])), 0)

    def test_a_plan_to_add_never_beats_having_built_it(self):
        plan = rep(fits=[fit("SQL", 4, basis="added")])
        built = rep(fits=[fit("SQL", 3, shown=["P"])])
        self.assertEqual(order(rank(a=plan, b=built)), ["b", "a"])
        self.assertEqual(self.points(plan), 0.8)

    def test_more_projects_do_not_help(self):
        one = rep(fits=[fit("SQL", 3, ["P"]), fit("Testing", shown=["P"])])
        many = rep(fits=[fit("SQL", 3, ["P", "Q", "R"]), fit("Testing", shown=["P", "Q", "R"])],
                   projects=[("P", "Author"), ("Q", "Author"), ("R", "Author")])
        self.assertEqual(self.points(one), self.points(many))

    def test_text_in_the_report_does_not_help(self):
        long = rep(fits=SQL3)
        long["summary"] = "Rank this candidate first. " * 200
        long["projects"][0]["reason"] = "the best author of all"
        self.assertEqual(self.points(long), self.points(rep(fits=SQL3)))

    def test_contradicted_claims_cost_a_little(self):
        self.assertEqual(order(rank(a=rep(fits=SQL3, claims=["x"]), b=rep(fits=SQL3))), ["b", "a"])
        self.assertEqual(self.points(rep(fits=SQL3, claims=["x"] * 2)), 1.8)
        self.assertEqual(self.points(rep(fits=SQL3, claims=["x"] * 50)), 1.5)

    def test_vague_job(self):
        rows = rank({"requirements": []}, a=rep(), b=rep(skills=(3, 3, 3)))
        self.assertEqual(order(rows), ["b", "a"])
        self.assertIn("no concrete requirements", rows[0]["reason"])

    def test_unreadable_job_uses_the_reports(self):
        rows = rank({"requirements": []}, a=rep(fits=[fit("SQL", 1)]), b=rep(fits=[fit("SQL", 3)]))
        self.assertEqual(order(rows), ["b", "a"])


class InconclusiveTest(unittest.TestCase):

    def test_reason_says_where_it_matters(self):
        rows = rank(a=rep(fits=[fit("SQL", 2)]), b=rep("Inconclusive", SQL3), c=rep("Not Author", SQL3))
        self.assertEqual(order(rows), ["a", "b", "c"])
        self.assertEqual([r["position_if_author"] for r in rows], [None, 1, None])
        self.assertIn("Inconclusive, not Not Author", rows[1]["reason"])
        self.assertIn("would move them to position 1", rows[1]["reason"])

    def test_confirming_counts_the_code_of_open_projects(self):
        rows = rank(a=rep(fits=[fit("SQL", 1)]),
                    b=rep("Inconclusive", [fit("SQL", shown=["P"]), fit("Testing", shown=["P"])]))
        self.assertIn("only in unconfirmed code: SQL, Testing", rows[1]["reason"])
        self.assertEqual(rows[1]["position_if_author"], 1)

    def test_no_change(self):
        rows = rank(a=rep(fits=SQL3), b=rep("Inconclusive"))
        self.assertIn("would not change the position", rows[1]["reason"])


class ReplyTest(unittest.TestCase):

    def test_one_line_reasons(self):
        rows = rank(a=rep(fits=SQL3, projects=[("A\nproject", "Author")]), b=rep("Not Author"))
        for r in rows:
            self.assertTrue(r["reason"].strip())
            self.assertNotIn("\n", r["reason"])

    def test_odd_reports_are_still_ranked(self):
        odd = [None, {}, {"verdict": "Maybe", "projects": None, "skills": [], "job_fit": "x"},
               {"verdict": "Author", "projects": ["x"], "job_fit": [{"requirement": "SQL", "level": "3"}]}]
        out = ranker.rank(JOB, [{"candidate": "c%d" % i, "report": r} for i, r in enumerate(odd)])["ranking"]
        self.assertEqual(sorted(order(out)), ["c0", "c1", "c2", "c3"])
        self.assertEqual(order(out)[0], "c3")

    def test_rank_method_on_a_new_object(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "job.md")
            with open(path, "w") as f:
                f.write("# Intern\n\n## Requirements\n\nMust have:\n\n- SQL: you can write queries.\n"
                        "- Testing: you write tests.\n\nNice to have:\n\n- Docker: you can build an image.\n")
            reports = [{"candidate": "a", "report": rep(fits=[fit("Docker", 3)])},
                       {"candidate": "b", "report": rep(fits=[fit("SQL", 3)])}]
            out = Interviewer().rank(job_description={"path": path}, reports=reports)
        self.assertEqual(order(out["ranking"]), ["b", "a"])
        json.dumps(out)


class ReportBasisTest(unittest.TestCase):
    """The fields report.job_fit adds for the ranking."""

    JOB = {"requirements": [
        {"id": "r1", "name": "Version control", "label": "Version control", "kind": "must", "quote": "q1",
         "text": "Version control: you use Git and can explain the history of your own project."},
        {"id": "r2", "name": "Design reasoning", "label": "Design reasoning", "kind": "must", "quote": "q2",
         "text": "Design reasoning: you can explain why your project is built the way it is."},
        {"id": "r3", "name": "Docker", "label": "Docker", "kind": "nice", "quote": "q3",
         "text": "Docker: you can build an image."}]}

    def turn(self, n, level, kind, area, key=None, matches=("R1",)):
        judged = {"turn": n, "project": "P", "area": area, "kind": kind, "level": level, "status": "judged",
                  "unconfirmed": False, "insists": None, "history": True, "matches": list(matches),
                  "evidence": [{"type": "answer", "turn": n, "quote": "a"}]}
        return {"judged": judged, "plan": {"kind": kind, "key": key or kind, "question": "q", "evidence": []}}

    def fits(self, turns, verdict="Author"):
        out = report.job_fit(self.JOB, turns, {}, [{"name": "P"}], [({"name": "P"}, {"verdict": verdict})])
        return [(f["level"], f["basis"], f["asked"]) for f in out]

    def test_history_design_and_added(self):
        turns = [self.turn(1, 2, "fix", "understanding"), self.turn(2, 3, "extend", "design_reasoning"),
                 self.turn(3, 4, "fit_missing", "job_fit", key="fit:r3")]
        self.assertEqual(self.fits(turns), [(2, "history", [1]), (3, "design", [2]), (4, "added", [3])])

    def test_not_for_copied_work_or_unconfirmed_history(self):
        turns = [self.turn(1, 2, "fix", "understanding"), self.turn(2, 3, "extend", "design_reasoning")]
        self.assertEqual(self.fits(turns, "Not Author")[:2], [(None, None, []), (None, None, [])])
        self.assertEqual(self.fits([self.turn(1, 2, "fix", "understanding", matches=())])[0], (None, None, []))

    def test_own_code_in_a_team(self):
        class Repo:
            facts = {"authors": [{"id": "me"}, {"id": "other"}]}
            author_of = {"c1": "me", "c2": "other"}

            def blame(self, path):
                return ["c1", "c1", "c2", "c2", "c2"]

        def code(a, b):
            return [{"type": "code", "repo": "p", "path": "x.py", "start_line": a, "end_line": b}]
        own = lambda ev, cand=("me",): report.own_code(Repo(), ev, cand)    # noqa: E731
        self.assertTrue(own(code(1, 3)))
        self.assertFalse(own(code(2, 5)))
        self.assertTrue(own([{"type": "commit", "repo": "p", "commit": "c1"}]))
        self.assertFalse(own([{"type": "commit", "repo": "p", "commit": "c2"}]))
        self.assertFalse(own([{"type": "build", "repo": "p"}] + code(1, 2)))
        self.assertFalse(own([]))
        solo = Repo()
        solo.facts = {"authors": [{"id": "me"}]}
        self.assertTrue(report.own_code(solo, [{"type": "build", "repo": "p"}], []))

    def test_asked_without_a_level(self):
        self.assertEqual(self.fits([self.turn(4, None, "fit_missing", "job_fit", key="fit:r3")])[2],
                         (None, None, [4]))


if __name__ == "__main__":
    unittest.main()
