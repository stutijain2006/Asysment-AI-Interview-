"""Tests for the interview state: follow-ups, budget, re-planning and notes.

    python3 -m unittest discover -s tests -v
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from interviewer import interview  # noqa: E402
from interviewer.interview import Interview, follow_up  # noqa: E402

SHA = "9400b2b" + "0" * 33
OTHER = "ccfd2fa" + "0" * 33


def q(kind, area, level, project="Parcel", weight=0.5, sha=None, text=None):
    ev = [{"type": "commit", "repo": "parcel", "commit": sha}] if sha else []
    return {"kind": kind, "area": area, "level": level, "project": project, "weight": weight,
            "key": "%s:%s" % (kind, sha) if sha else kind, "focus": kind, "evidence": ev, "points": [],
            "question": text or 'In %s, commit %s "fix: wrong status": %s question?' % (project, (sha or "")[:7], kind),
            "reason": "planned"}


def res(turn, question, level, status="judged", unconfirmed=False, insists=None, matches=()):
    return {"turn": turn, "project": question["project"], "area": question["area"], "level": level,
            "question_level": question["level"], "status": status, "unconfirmed": unconfirmed, "insists": insists,
            "matches": list(matches), "evidence": [{"type": "answer", "turn": turn, "quote": "an answer"}]}


def plan():
    return [q("what", "understanding", 1, weight=0.3),
            q("fix", "understanding", 2, weight=0.85, sha=SHA),
            q("own_commit", "ownership", 2, weight=0.65, sha=OTHER),
            q("revert", "design_reasoning", 3, weight=1.0, sha=OTHER),
            q("extend", "design_reasoning", 4, weight=0.5, text="What breaks first with a hundred times the data?"),
            q("fit_shown", "job_fit", 3, weight=0.55, text="The job asks for SQL. How does schema.sql work?"),
            q("fit_missing", "job_fit", 4, weight=0.5, text="The job asks for REST. How would you add it?")]


def run_turn(state, answer_res, asked=None):
    s = state.next()
    question = asked if asked is not None else s["question"]
    cur = state.on_asked(question, lambda text: dict(q("own", "design_reasoning", 4, text=text), kind="own"))
    r = answer_res(len(state.turns) + 1, cur)
    return cur, state.on_judged(question, "answer", cur, r)


class FollowUpTest(unittest.TestCase):

    def test_unconfirmed_history_answer_asks_for_a_detail_of_the_time(self):
        fix = q("fix", "understanding", 2, sha=SHA)
        text, level, why = follow_up(fix, res(1, fix, 1, unconfirmed=True))
        self.assertTrue(text.startswith('About commit 9400b2b "fix: wrong status" in Parcel: '))
        self.assertIn("notice", text)
        self.assertEqual(level, 2)

    def test_level_gap_asks_for_the_missing_piece(self):
        rv = q("revert", "design_reasoning", 3, sha=OTHER)
        text, _, why = follow_up(rv, res(1, rv, 2, matches=["R1"]))
        self.assertIn("revert it instead of fixing it", text)
        self.assertIn("level 2 of a level 3", why)
        ex = q("extend", "design_reasoning", 4)
        self.assertIn("which one change", follow_up(ex, res(1, ex, 2))[0].lower())

    def test_insisting_on_a_claim(self):
        c = q("claim", "ownership", 2, text='The resume says "Redis caching". Which part is that?')
        text, _, _ = follow_up(c, res(1, c, 2, insists=True))
        self.assertTrue(text.startswith('About the resume claim "Redis caching": '))
        self.assertIn("which file or commit", text)

    def test_follow_up_starts_from_a_name_the_answer_used(self):
        # issue 4: the template for what is missing, from a name of the code the answer used
        fix = q("fix", "understanding", 2, sha=SHA)
        r = dict(res(1, fix, 1, unconfirmed=True), names=["latest_event", "Parcel"])
        text, _, why = follow_up(fix, r)
        self.assertTrue(text.startswith('About commit 9400b2b "fix: wrong status" in Parcel: you mentioned '
                                        'latest_event. How did you first notice'), text)
        self.assertIn("from latest_event, which the answer named", why)
        # where the template would ask for what the answer gave, the question is about the name itself
        c = q("claim", "ownership", 2, text='The resume says "Redis caching". Which part is that?')
        text, _, _ = follow_up(c, dict(res(1, c, 2, insists=True), names=["cache.py"]))
        self.assertIn("you mentioned cache.py. Which commit added it", text)
        how = q("how", "understanding", 2, text="How does the search work?")
        text, _, _ = follow_up(how, dict(res(1, how, 1), names=["searchNotes"]))
        self.assertIn("you mentioned searchNotes. How does it work, step by step", text)
        # a name the question gave is not news; without a name the template stays
        r = dict(res(1, fix, 1, unconfirmed=True), names=["9400b2b"])
        self.assertNotIn("mentioned", follow_up(fix, r)[0])
        self.assertNotIn("mentioned", follow_up(fix, res(1, fix, 1, unconfirmed=True))[0])

    def test_no_level_steps_down_or_stops(self):
        what = q("what", "understanding", 1)
        self.assertIsNone(follow_up(what, res(1, what, None, status="empty")))
        fix = q("fix", "understanding", 2, sha=SHA)
        text, level, _ = follow_up(fix, res(1, fix, None, status="off_topic"))
        self.assertIn("what did that change do", text)
        self.assertEqual(level, 1)

    def test_clear_answer_has_no_follow_up(self):
        fix = q("fix", "understanding", 2, sha=SHA)
        self.assertIsNone(follow_up(fix, res(1, fix, 2, matches=["R1"])))


class MovingOnTest(unittest.TestCase):

    def test_reason_says_when_an_area_is_clear(self):
        state = Interview(plan())
        for level in (1, 2):
            run_turn(state, lambda t, c: res(t, c, level))
        s = state.next()
        self.assertEqual(s["area"], "ownership")
        self.assertEqual(state.moving_on(s), "Understanding is clear, moving on. ")
        # within an area, and for a follow-up, there is nothing to announce
        self.assertEqual(Interview(plan()).moving_on(s), "")
        self.assertEqual(state.moving_on(dict(s, area="understanding")), "")


class InterviewTest(unittest.TestCase):

    def test_follow_up_is_suggested_next_and_judged_on_the_parent(self):
        st = Interview(plan())
        run_turn(st, lambda t, c: res(t, c, 1))                              # what: clear
        cur, fu = run_turn(st, lambda t, c: res(t, c, 1, unconfirmed=True))  # fix: unconfirmed
        self.assertIsNotNone(fu)
        nxt = st.next()
        self.assertEqual(nxt["question"], fu)
        self.assertEqual(nxt["follow_up_of"], 2)
        self.assertEqual((nxt["kind"], nxt["level"], nxt["key"]), ("fix", 2, cur["key"]))
        self.assertTrue(nxt["reason"].startswith("Follow-up to turn 2"))
        # a follow-up gets no follow-up of its own
        _, fu2 = run_turn(st, lambda t, c: res(t, c, 1, unconfirmed=True))
        self.assertIsNone(fu2)
        self.assertEqual(st.next()["kind"], "own_commit")

    def test_follow_up_not_asked_is_dropped(self):
        st = Interview(plan())
        run_turn(st, lambda t, c: res(t, c, None, status="empty"))           # level 1: no follow-up
        _, fu = run_turn(st, lambda t, c: res(t, c, None, status="empty"))
        self.assertIsNotNone(fu)
        run_turn(st, lambda t, c: res(t, c, 4), asked="Tell me about the tests you wrote for the parser module.")
        self.assertIsNone(st.pending)
        self.assertEqual(st.next()["kind"], "own_commit")

    def test_at_most_follow_up_max_and_ten_questions(self):
        st = Interview(plan())
        suggested = 0
        while st.next() is not None:
            suggested += 1
            run_turn(st, lambda t, c: res(t, c, None, status="no_level"))
        self.assertEqual(st.follow_ups, interview.FOLLOW_UP_MAX)
        self.assertLessEqual(len(st.turns), interview.MAX_QUESTIONS)
        self.assertEqual(suggested, len(st.turns))
        # every area was asked even though the follow-ups and the plan do not all fit
        self.assertEqual({t["plan"]["area"] for t in st.turns}, set(interview.AREAS))

    def test_trim_drops_clear_areas_first_and_keeps_coverage(self):
        p = plan() + [q("decision", "design_reasoning", 3, weight=0.8, sha=SHA)]
        st = Interview(p)
        own = 0
        while st.next() is not None:
            asked = None
            if own < 3 and len(st.turns) >= 1:
                asked, own = "Own question number %d about the parser and its tests?" % own, own + 1
            run_turn(st, lambda t, c: res(t, c, c["level"]), asked=asked)
        areas = {t["plan"]["area"] for t in st.turns}
        self.assertEqual(areas, set(interview.AREAS))
        skipped = [x for x in p if x.get("skipped")]
        self.assertTrue(skipped)
        self.assertEqual(len(st.turns), interview.MAX_QUESTIONS)

    def test_own_question_replaces_a_covered_planned_question(self):
        st = Interview(plan())
        run_turn(st, lambda t, c: res(t, c, 1))
        # an own extend question answered at level 4 covers the planned extend question, not the revert
        run_turn(st, lambda t, c: res(t, c, 4), asked="What breaks first in Parcel with far more users?")
        p = {x["kind"]: x for x in st.plan}
        self.assertIn("turn 2", p["extend"]["skipped"])
        self.assertFalse(p["revert"].get("skipped"))
        self.assertNotIn("extend", [x["kind"] for x in st.queue()])

    def test_notes(self):
        claim = {"claim": "Redis caching", "status": "contradicted", "note": "only a TODO; 0 of 1 words found",
                 "evidence": [{"type": "code", "repo": "parcel", "path": "README.md", "start_line": 3, "end_line": 3}]}
        c = q("claim", "ownership", 2, text='The resume says "Redis caching". Which part is that?')
        c["key"] = "claim:Redis caching"
        st = Interview([c] + plan(), claims={"Parcel": [claim]})
        n = st.notes()
        self.assertEqual(n["contradicted"], [])
        self.assertTrue(any("Not discussed" in x["text"] for x in n["unclear"]))
        self.assertEqual(sum("not asked yet" in x["text"] for x in n["unclear"]), 4)
        run_turn(st, lambda t, cur: res(t, cur, 2, insists=False))
        n = st.notes()
        self.assertEqual(len(n["contradicted"]), 1)
        self.assertIn("agrees it is not there", n["contradicted"][0]["text"])
        self.assertNotIn("0 of 1 words", n["contradicted"][0]["text"])
        self.assertEqual(n["contradicted"][0]["evidence"][0]["type"], "answer")
        self.assertEqual(sum("not asked yet" in x["text"] for x in n["unclear"]), 3)

    def test_ai_only_stops_when_every_area_is_resolved(self):
        st = Interview(plan(), mode="ai_only")
        kinds = []
        while st.next() is not None:
            kinds.append(st.suggested["kind"])
            run_turn(st, lambda t, c: res(t, c, c["level"], matches=["R1"]))
        # what (level 1 never clears), fix clears understanding, own commit ownership, revert design reasoning,
        # fit_shown job fit: extend and fit_missing are never asked
        self.assertEqual(kinds, ["what", "fix", "own_commit", "revert", "fit_shown"])
        self.assertIn("Every area is resolved", st.stop_reason())
        # copilot goes on with the plan
        st = Interview(plan(), mode="copilot")
        for _ in range(5):
            run_turn(st, lambda t, c: res(t, c, c["level"], matches=["R1"]))
        self.assertIsNotNone(st.next())

    def test_ai_only_moves_on_but_asks_flags_and_every_project(self):
        p = plan() + [q("claim", "ownership", 2, weight=0.9, text='The resume says "Redis". Where is it?'),
                      q("own_commit", "ownership", 2, project="Other", weight=0.6, sha=SHA)]
        st = Interview(p, mode="ai_only")
        kinds = []
        while st.next() is not None:
            kinds.append((st.suggested["kind"], st.suggested["project"]))
            run_turn(st, lambda t, c: res(t, c, c["level"], matches=["R1"]))
        self.assertIn(("claim", "Parcel"), kinds)
        self.assertIn(("own_commit", "Other"), kinds)
        self.assertNotIn("extend", [k for k, _ in kinds])

    def test_ai_only_asks_a_question_that_can_confirm_each_project(self):
        # after day 20, Campus Eats: two claim answers resolved ownership, so the own commit question about it was
        # never asked and only claim and "how would you" questions were left to decide authorship
        def camp():
            return [q("what", "understanding", 1, project="Camp", weight=0.3),
                    q("claim", "ownership", 2, project="Camp", weight=0.95, text='The resume says "all". Where?'),
                    q("claim", "ownership", 2, project="Camp", weight=0.95, text='The resume says "wallet". Where?'),
                    q("own_commit", "ownership", 2, project="Camp", weight=0.75, sha=SHA),
                    q("fit_missing", "job_fit", 4, project="Camp", weight=0.55, text="How would you add SQL to Camp?"),
                    q("extend", "design_reasoning", 4, project="Camp", weight=0.5, text="What breaks first in Camp?")]
        st = Interview(camp(), mode="ai_only")
        asked = []
        while st.next() is not None:
            asked.append(st.suggested["kind"])
            run_turn(st, lambda t, c: res(t, c, c["level"], matches=["R1"]))
        self.assertIn("own_commit", asked)
        # once one is asked, the rule is satisfied: it does not keep the interview going
        st = Interview(camp()[:4], mode="ai_only")
        for _ in range(4):
            run_turn(st, lambda t, c: res(t, c, c["level"], matches=["R1"]))
        self.assertFalse(any(st.unconfirmable(x) for x in st.plan))

    def test_ai_only_stops_after_answers_with_nothing_in_them(self):
        st = Interview(plan(), mode="ai_only")
        statuses = ["empty", "flagged", "empty", "flagged"]
        for status in statuses:
            self.assertIsNotNone(st.next())
            run_turn(st, lambda t, c: res(t, c, None, status=status))
        self.assertIsNone(st.next())
        self.assertIn("last 4 answers", st.stop_reason())
        # off-topic answers are answers: the interview goes on
        st = Interview(plan(), mode="ai_only")
        for _ in range(4):
            run_turn(st, lambda t, c: res(t, c, None, status="off_topic"))
        self.assertIsNotNone(st.next())

    def test_an_unresolved_area_gets_two_tries(self):
        st = Interview(plan(), mode="ai_only")
        levels = {"understanding": 1, "ownership": 2, "design_reasoning": 3, "job_fit": 3}
        n = 0
        while st.next() is not None:
            n += 1
            run_turn(st, lambda t, c: res(t, c, levels[c["area"]], matches=["R1"]))
        # what, fix (level 1 of 2) and its follow-up; the follow-up is waited for even after two tries
        areas = [t["plan"]["area"] for t in st.turns]
        self.assertEqual(areas.count("understanding"), 3)
        self.assertEqual(st.turns[2]["plan"]["follow_up_of"], 2)
        self.assertIn(st.resolved()["understanding"], ("asked 3 times", "nothing left to ask"))


if __name__ == "__main__":
    unittest.main()
