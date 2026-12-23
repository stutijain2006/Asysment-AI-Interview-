"""Tests for the report rules: project and overall verdicts, skill levels, job fit, heuristics.

    python3 -m unittest discover -s tests -v
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from interviewer import report  # noqa: E402

SHA = "d1c5427" + "0" * 33
CREDIT = "09bd66b" + "0" * 33
FIX = "9400b2b" + "0" * 33


def facts(authors=(("a1", 1000),), bulk=(), strong=False, holder=False):
    return {
        "authors": [{"id": i, "added": n} for i, n in authors],
        "bulk": {"bulk_commits": [{"commit": SHA, "added": 900, "share": 0.95}] if bulk else [],
                 "largest_commit": {"commit": SHA, "added": 900 if bulk else 100, "share": 0.95 if bulk else 0.1}},
        "attribution": {
            "removed": [{"commit": CREDIT, "path": "README.md", "strength": "strong",
                         "dropped": ["Some Tutorial", "A Person"]}] if strong else [],
            "license_holders": [{"path": "LICENSE", "line": 3, "holder": "A Person", "commits": [SHA]}]
            if holder else []},
        "late": {"gaps": [], "tail": [], "tail_cosmetic": False},
        "injection": [],
        "timing": {"longest_gap_days": 2.0, "committed_late": []},
    }


def claim(status="verified", checks=("keywords:support",)):
    return {"claim": "Built it", "status": status, "checks": list(checks),
            "evidence": [{"type": "resume", "quote": "Built it"}], "note": ""}


def turn(n, level, kind="fix", area="understanding", project="P", status="judged", unconfirmed=False,
         insists=None, matches=("R1",), history=True, key=None, code=None, question="q", only=("R1",),
         question_level=2):
    """only: the record points of a history question no file of the final repository says (judge.history_only);
    a match on one of them agrees with what only the history knows."""
    ev = [{"type": "answer", "turn": n, "quote": "answer %d" % n}]
    if code:
        ev.append({"type": "code", "repo": "p", "path": code[0], "start_line": code[1], "end_line": code[2]})
    only = list(only) if history else []
    judged = {"turn": n, "project": project, "area": area, "kind": kind, "level": level,
              "question_level": question_level, "status": status, "unconfirmed": unconfirmed, "insists": insists,
              "matches": list(matches), "history": history, "history_only": only,
              "history_matches": [m for m in matches if m in only], "evidence": ev, "flagged": [],
              "method": "keywords", "key": key or kind}
    plan = {"kind": kind, "area": area, "project": project, "key": key or kind, "question": question,
            "evidence": ev[1:]}
    return {"question": question, "answer": "a", "plan": plan, "judged": judged}


def sig(**kw):
    f = facts(**{k: v for k, v in kw.items() if k in ("authors", "bulk", "strong", "holder")})
    cand = kw.get("cand", ["a1"])
    return report.repo_signals("p", f, cand, kw.get("claims", []), kw.get("built"))


PROJECT = {"name": "P", "repo": "p"}


class ProjectVerdictTest(unittest.TestCase):

    def verdict(self, s, turns):
        return report.project_verdict(PROJECT, s, [t["judged"] for t in turns])

    def test_confirmed_author(self):
        v = self.verdict(sig(), [turn(1, 2)])
        self.assertEqual(v["verdict"], "Author")
        self.assertEqual(v["evidence"][0]["type"], "answer")

    def test_repository_of_another_account(self):
        # 2026-12-23: good answers about someone else's repository are not authorship
        s = sig(cand=[])
        s.update(other_account={"owner": "other-dev", "own": ["asha-r"]}, first_commit=SHA)
        good = [turn(1, 2, kind="how"), turn(2, 2, kind="identity", area="ownership")]
        v = self.verdict(s, good)
        self.assertEqual((v["verdict"], v["kind"]), ("Not Author", "other_account"))
        self.assertIn("other-dev", v["why"])
        self.assertEqual([e["type"] for e in v["evidence"]], ["answer", "commit"])
        self.assertEqual(self.verdict(s, good[:1])["verdict"], "Inconclusive")      # not asked about it yet
        s["other_account"] = None           # another name in git alone: people have a second email
        self.assertEqual(self.verdict(s, good)["verdict"], "Inconclusive")

    def test_not_reached_is_thin(self):
        v = self.verdict(sig(), [])
        self.assertEqual((v["verdict"], v["kind"]), ("Inconclusive", "thin"))

    def test_level_one_only_is_thin(self):
        self.assertEqual(self.verdict(sig(), [turn(1, 1)])["verdict"], "Inconclusive")

    def test_unconfirmed_does_not_confirm(self):
        self.assertEqual(self.verdict(sig(), [turn(1, 2, unconfirmed=True)])["verdict"], "Inconclusive")

    def test_claim_answer_does_not_confirm(self):
        # answering a claim question well is honesty about the resume, not authorship
        v = self.verdict(sig(), [turn(1, 2, kind="claim", area="ownership", insists=False)])
        self.assertEqual(v["verdict"], "Inconclusive")

    def test_copied_needs_both_signals(self):
        asked = [turn(1, None, kind="credit", area="ownership", status="no_level")]
        self.assertEqual(self.verdict(sig(strong=True, bulk=True), asked)["verdict"], "Not Author")
        self.assertEqual(self.verdict(sig(strong=True, holder=True), asked)["verdict"], "Not Author")
        # one signal alone is a question, never a verdict
        self.assertNotEqual(self.verdict(sig(bulk=True), asked)["verdict"], "Not Author")
        self.assertNotEqual(self.verdict(sig(strong=True), asked)["verdict"], "Not Author")

    def test_copied_needs_the_candidate_heard(self):
        v = self.verdict(sig(strong=True, bulk=True), [turn(1, 2)])
        self.assertEqual((v["verdict"], v["kind"]), ("Inconclusive", "conflict"))
        v = self.verdict(sig(strong=True, bulk=True), [turn(1, None, kind="bulk", area="ownership",
                                                            status="no_level")])
        self.assertEqual(v["verdict"], "Not Author")
        self.assertTrue(any(e["type"] == "answer" for e in v["evidence"]))
        self.assertTrue(any(e["type"] == "commit" and e["commit"] == CREDIT for e in v["evidence"]))

    def test_insisting_without_confirmation_conflicts(self):
        v = self.verdict(sig(claims=[claim("contradicted", ("tech:contradict",))]),
                         [turn(1, 2, kind="claim", area="ownership", insists=True)])
        self.assertEqual((v["verdict"], v["kind"]), ("Inconclusive", "conflict"))

    def test_feature_overclaim_does_not_decide_authorship(self):
        s = sig(claims=[claim("contradicted", ("tech:contradict",))])
        self.assertEqual(self.verdict(s, [turn(1, 2)])["verdict"], "Author")

    def test_team_overclaim_is_author_for_own_part(self):
        s = sig(authors=(("a1", 230), ("a2", 770)),
                claims=[claim("contradicted", ("scope:contradict",)), claim("verified", ("ownership:support",))])
        v = self.verdict(s, [turn(1, 2)])
        self.assertEqual(v["verdict"], "Author")
        self.assertIn("own part only", v["why"])

    def test_team_low_share_without_own_part_conflicts(self):
        s = sig(authors=(("a1", 100), ("a2", 900)))
        v = self.verdict(s, [turn(1, 3)])
        self.assertEqual((v["verdict"], v["kind"]), ("Inconclusive", "conflict"))

    def test_no_identity_needs_a_history_answer(self):
        s = sig(cand=[])
        self.assertEqual(self.verdict(s, [turn(1, 2, kind="how", history=False)])["verdict"], "Inconclusive")
        self.assertEqual(self.verdict(s, [turn(1, 2, kind="fix")])["verdict"], "Author")
        self.assertEqual(self.verdict(s, [turn(1, 2, kind="fix", matches=())])["verdict"], "Inconclusive")

    def test_history_answers_must_agree_with_a_commit_message(self):
        # day 17, the assisted persona: explains the final code, knows nothing of why it changed
        reader = [turn(1, 2, kind="how", history=False, matches=()), turn(2, 1, kind="fix", unconfirmed=True,
                                                                         matches=())]
        v = self.verdict(sig(), reader)
        self.assertEqual((v["verdict"], v["kind"]), ("Inconclusive", "thin"))
        self.assertIn("commit messages", v["why"])
        self.assertEqual(self.verdict(sig(), reader + [turn(3, 2, kind="decision")])["verdict"], "Author")
        # no history question asked: the history rule does not apply
        self.assertEqual(self.verdict(sig(), reader[:1])["verdict"], "Author")

    def test_history_the_final_code_also_says_does_not_confirm(self):
        # after day 20, emberkv: the assisted answer matched "overflowed the buffer", which a comment in the code says
        # (R2), not the author's "kill -9 during a bulk load" (R4), which no file says
        reader = [turn(1, 2, matches=("R2",), only=("R4",))]
        v = self.verdict(sig(), reader)
        self.assertEqual((v["verdict"], v["kind"]), ("Inconclusive", "thin"))
        self.assertIn("not the final code", v["why"])
        self.assertEqual(self.verdict(sig(), [turn(1, 2, matches=("R2", "R4"), only=("R4",))])["verdict"], "Author")
        # without a git identity the confirming answer must agree on such a point too
        self.assertEqual(self.verdict(sig(cand=[]), reader)["verdict"], "Inconclusive")

    def test_history_with_nothing_beyond_the_code_neither_confirms_nor_blocks(self):
        # pagesim: the message only says what the code says, so author and reader cannot be told apart on it
        self.assertEqual(self.verdict(sig(), [turn(1, 2, kind="own_commit", area="ownership", only=())])["verdict"],
                         "Author")
        reader = [turn(1, 2, kind="how", history=False, matches=()),
                  turn(2, 1, kind="own_commit", area="ownership", unconfirmed=True, matches=(), only=())]
        self.assertEqual(self.verdict(sig(), reader)["verdict"], "Author")
        # but it is not history either: without a git identity it confirms nothing
        self.assertEqual(self.verdict(sig(cand=[]), [turn(1, 2, kind="own_commit", only=())])["verdict"],
                         "Inconclusive")

    def test_what_the_candidate_would_do_does_not_confirm(self):
        # Campus Eats: "how would you add SQL" and "what breaks with more users" can be answered by anyone
        would = [turn(1, 4, kind="fit_missing", area="job_fit", history=False, matches=(), question_level=4),
                 turn(2, 4, kind="extend", area="design_reasoning", history=False, matches=(), question_level=4)]
        v = self.verdict(sig(), would)
        self.assertEqual((v["verdict"], v["kind"]), ("Inconclusive", "thin"))
        self.assertEqual(self.verdict(sig(), would + [turn(3, 2)])["verdict"], "Author")
        # an interviewer's own question about what they would do counts the same
        own = turn(1, 4, kind="own", area="design_reasoning", history=False, matches=(), question_level=4)
        self.assertEqual(self.verdict(sig(), [own])["verdict"], "Inconclusive")
        # never an accusation: no Not Author without the repository evidence
        self.assertNotEqual(self.verdict(sig(bulk=True), would)["verdict"], "Not Author")

    def test_insisting_on_another_authors_part_blocks_author(self):
        own = claim("contradicted", ("ownership:contradict",))
        s = sig(authors=(("a1", 500), ("a2", 500)), claims=[own])
        insists = turn(1, 2, kind="claim", area="ownership", insists=True, key="claim:Built it", history=False,
                       matches=())
        v = self.verdict(s, [insists, turn(2, 2)])
        self.assertEqual((v["verdict"], v["kind"]), ("Inconclusive", "conflict"))
        admits = turn(1, 2, kind="claim", area="ownership", insists=False, key="claim:Built it", history=False,
                      matches=())
        self.assertEqual(self.verdict(s, [admits, turn(2, 2)])["verdict"], "Author")
        # an answer that admits it settles the claim, also when a follow-up is read as insisting
        self.assertEqual(self.verdict(s, [admits, insists, turn(3, 2)])["verdict"], "Author")

    def test_build_failure_does_not_decide(self):
        built = {"status": "failure", "cause": {"kind": "ignored_file", "fault": "packaging"}}
        self.assertEqual(self.verdict(sig(built=built), [turn(1, 2)])["verdict"], "Author")

    def test_no_repo(self):
        v = report.project_verdict({"name": "P", "repo": None}, None, [turn(1, 3)["judged"]])
        self.assertEqual((v["verdict"], v["kind"]), ("Inconclusive", "no_repo"))


class OverallTest(unittest.TestCase):

    def v(self, verdict, kind):
        return ({"name": verdict + kind}, {"verdict": verdict, "kind": kind, "evidence": [{"type": "answer"}]})

    def test_rules(self):
        self.assertEqual(report.overall_verdict([self.v("Author", "confirmed"), self.v("Not Author", "copied")])[0],
                         "Not Author")
        self.assertEqual(report.overall_verdict([self.v("Author", "confirmed"), self.v("Inconclusive", "thin")])[0],
                         "Author")
        self.assertEqual(report.overall_verdict([self.v("Author", "confirmed"),
                                                 self.v("Inconclusive", "conflict")])[0], "Inconclusive")
        self.assertEqual(report.overall_verdict([self.v("Inconclusive", "thin")]), ("Inconclusive", []))


class LevelsTest(unittest.TestCase):

    def test_highest_level_and_null_reasons(self):
        turns = [turn(1, 2), turn(2, 3, kind="decision", area="design_reasoning"),
                 turn(3, None, kind="own_commit", area="ownership", status="no_level")]
        s = report.skills(turns, [])
        self.assertEqual(s["understanding"]["level"], 2)
        self.assertEqual(s["design_reasoning"]["level"], 3)
        self.assertIsNone(s["ownership"]["level"])
        self.assertIn("no answer reached level 1", s["ownership"]["why"])
        self.assertEqual(report.skills([], [])["ownership"]["why"], "not asked")

    def test_ownership_needs_confirmed_answers(self):
        s = report.skills([turn(1, 3, kind="own_commit", area="ownership", unconfirmed=True)], [])
        self.assertIsNone(s["ownership"]["level"])
        self.assertIn("confirmed", s["ownership"]["why"])

    def test_claim_answers_are_not_ownership(self):
        s = report.skills([turn(1, 2, kind="claim", area="ownership", insists=False)], [])
        self.assertIsNone(s["ownership"]["level"])
        self.assertIn("only about resume claims", s["ownership"]["why"])

    def test_ownership_leaves_out_not_author_projects(self):
        verdicts = [({"name": "P"}, {"verdict": "Not Author"})]
        s = report.skills([turn(1, 3, kind="own_commit", area="ownership")], verdicts)
        self.assertIsNone(s["ownership"]["level"])


class JobFitTest(unittest.TestCase):

    JOB = {"requirements": [{"id": "r1", "name": "SQL", "quote": "- SQL: queries"},
                            {"id": "r2", "name": "Docker", "quote": "- Docker: images"}]}

    def fit(self, status_score=0.9):
        code = {"type": "code", "repo": "p", "path": "db.py", "start_line": 10, "end_line": 20}
        return {"P": {"requirements": [
            {"requirement": "r1", "score": status_score, "label_found": True, "evidence": [code]},
            {"requirement": "r2", "score": 0.0, "label_found": False, "evidence": []}]}}

    def test_direct_and_code_links(self):
        direct = turn(1, 3, kind="fit_shown", area="job_fit", key="fit:r1")
        out = report.job_fit(self.JOB, [direct], self.fit(), [PROJECT], [])
        self.assertEqual((out[0]["level"], out[1]["level"]), (3, None))
        self.assertEqual(out[0]["evidence"][-1], {"type": "job_description", "quote": "- SQL: queries"})
        # a question about the lines that show the requirement counts; other lines of the file do not
        near = turn(1, 2, kind="how", code=("db.py", 15, 30))
        far = turn(1, 2, kind="how", code=("db.py", 40, 50))
        self.assertEqual(report.job_fit(self.JOB, [near], self.fit(), [PROJECT], [])[0]["level"], 2)
        self.assertIsNone(report.job_fit(self.JOB, [far], self.fit(), [PROJECT], [])[0]["level"])
        # the opener names no particular code
        opener = turn(1, 1, kind="what", code=("db.py", 10, 12))
        self.assertIsNone(report.job_fit(self.JOB, [opener], self.fit(), [PROJECT], [])[0]["level"])

    def test_code_only_is_null_with_evidence(self):
        out = report.job_fit(self.JOB, [], self.fit(), [PROJECT], [])
        self.assertIsNone(out[0]["level"])
        self.assertEqual(out[0]["shown_in"], ["P"])
        self.assertTrue(any(e["type"] == "code" for e in out[0]["evidence"]))
        # copied code shows nothing about the candidate
        out = report.job_fit(self.JOB, [], self.fit(), [PROJECT], [(PROJECT, {"verdict": "Not Author"})])
        self.assertEqual(out[0]["shown_in"], [])


class BuildTest(unittest.TestCase):

    def ctx(self, turns, mode="copilot"):
        return {"projects": [dict(PROJECT, claims=[claim()])], "forensics": {"p": facts()},
                "builds": {"p": {"status": "success", "cause": None}}, "cand": {"p": ["a1"]},
                "fit": {}, "job": JobFitTest.JOB, "turns": turns, "plan": [], "mode": mode, "follow_ups": 0,
                "stop": None}

    def test_shape_and_determinism(self):
        turns = [turn(1, 2), turn(2, 3, kind="decision", area="design_reasoning")]
        a, b = report.build(self.ctx(turns)), report.build(self.ctx(turns))
        self.assertEqual(a, b)
        self.assertEqual(a["verdict"], "Author")
        self.assertEqual(set(a["skills"]), {"ownership", "understanding", "design_reasoning"})
        self.assertEqual(len(a["job_fit"]), 2)
        for h in a["heuristics"]:
            self.assertEqual(set(h) >= {"name", "raw_value", "threshold", "verdict", "source"}, True)
            self.assertTrue(all(str(h[k]).strip() for k in ("name", "verdict", "source")))
        self.assertIn("design reasoning 3", a["summary"])
        self.assertIn("ownership null (not asked)", a["summary"])

    def test_empty_interview(self):
        r = report.build(self.ctx([]))
        self.assertEqual(r["verdict"], "Inconclusive")
        self.assertEqual(r["projects"][0]["verdict"], "Inconclusive")
        self.assertTrue(all(s["level"] is None for s in r["skills"].values()))

    def test_pct_never_rounds_to_all(self):
        self.assertEqual(report._pct(0.997), "99.7%")
        self.assertEqual(report._pct(0.23), "23%")
        self.assertEqual(report._pct(1.0), "100%")
        self.assertEqual(report._pct(0.003), "0.3%")


if __name__ == "__main__":
    unittest.main()
