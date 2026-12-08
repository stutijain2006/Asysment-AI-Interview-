"""Tests for the evidence validator.

    python3 -m unittest discover -s tests -v
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from interviewer import evidence  # noqa: E402
from test_forensics import DAY, T0, Repo  # noqa: E402

ASHA = ("Asha Rao", "asha@x.example")
RESUME = "Asha Rao\n\nPROJECTS\nNotes - a notes app\n- Built a notes app\n  with tags and search.\n"
JOB = "# Intern\n\n## Requirements\n\n- Python: you can   write a small service.\n"
BUILD_LOG = "running tests\n52 passed, 0 failed\n"


def code(path, a, b, repo="r"):
    return {"type": "code", "repo": repo, "path": path, "start_line": a, "end_line": b}


def commit(sha, repo="r"):
    return {"type": "commit", "repo": repo, "commit": sha}


class CheckerTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        r = cls.repo = Repo()
        r.write("app.py", "a\nb\nc\n")
        r.write("src/util.py", "x = 1\n")
        cls.first = r.commit("first", *ASHA, T0)
        r.write("app.py", "a\nb\nc\nd\n")
        cls.second = r.commit("second", *ASHA, T0 + DAY)
        # a commit on another branch is not on main
        r.git("checkout", "-q", "-b", "side")
        r.write("side.py", "s\n")
        cls.side = r.commit("side work", *ASHA, T0 + 2 * DAY)
        r.git("checkout", "-q", "main")
        r.write("untracked.py", "not committed\n")

    @classmethod
    def tearDownClass(cls):
        cls.repo.close()

    def setUp(self):
        self.check = evidence.Checker({"r": self.repo.path}, RESUME, JOB, {"r": [BUILD_LOG, None]},
                                      log=lambda m: None)

    def ok(self, item):
        self.assertIsNone(self.check.problem(item), item)

    def bad(self, item):
        self.assertIsNotNone(self.check.problem(item), item)

    def test_code(self):
        self.ok(code("app.py", 1, 4))
        self.ok(code("src/util.py", 1, 1))
        self.bad(code("app.py", 1, 5))           # the file has 4 lines on main
        self.bad(code("app.py", 3, 2))           # end before start
        self.bad(code("app.py", 0, 1))
        self.bad(code("missing.py", 1, 1))
        self.bad(code("untracked.py", 1, 1))     # in the folder, not committed
        self.bad(code("side.py", 1, 1))          # only on another branch
        self.bad(code("src", 1, 1))              # a directory
        self.bad(code("../app.py", 1, 1))
        self.bad(code("/app.py", 1, 1))
        self.bad(code("app.py", 1, 1, repo="other"))
        self.bad(dict(code("app.py", 1, 1), start_line=True))

    def test_commit(self):
        self.ok(commit(self.first))
        self.ok(commit(self.second[:7]))
        self.bad(commit(self.side))              # not on main
        self.bad(commit("0" * 40))
        self.bad(commit(self.first.upper()))     # the format wants lowercase hex
        self.bad(commit(self.first[:6]))

    def test_quotes(self):
        self.ok({"type": "build", "repo": "r"})
        self.ok({"type": "build", "repo": "r", "quote": "52 passed,   0 failed"})
        self.bad({"type": "build", "repo": "r", "quote": "53 passed"})
        self.ok({"type": "resume", "quote": "Built a notes app with tags and search."})   # across a line break
        self.bad({"type": "resume", "quote": "built a notes app"})                         # case matters
        self.ok({"type": "job_description", "quote": "Python: you can write a small service."})
        self.bad({"type": "job_description", "quote": "Java"})
        self.bad({"type": "resume", "quote": "   "})

    def test_answers(self):
        item = {"type": "answer", "turn": 1, "quote": "I used a dict"}
        self.bad(item)
        self.check.add_answer(1, "Well,\nI used a dict for the index.")
        self.ok(item)
        self.bad({"type": "answer", "turn": 2, "quote": "I used a dict"})

    def test_clean_drops_and_dedupes(self):
        items = [code("app.py", 1, 2), code("app.py", 1, 9), code("app.py", 1, 2), commit(self.first), "junk"]
        self.assertEqual(self.check.clean(items), [code("app.py", 1, 2), commit(self.first)])
        self.assertEqual(len(self.check.dropped), 2)

    def test_clean_brief(self):
        brief = {
            "summary": "s", "summary_evidence": [commit("f" * 40)],
            "projects": [{
                "name": "Notes", "overview": "o", "overview_evidence": [code("app.py", 1, 1)],
                "claims": [
                    {"claim": "a", "status": "verified", "evidence": [code("nope.py", 1, 1)]},
                    {"claim": "b", "status": "contradicted", "evidence": [commit(self.first), commit("a" * 40)]},
                    {"claim": "c", "status": "unverifiable", "evidence": []},
                ],
                "statements": [
                    {"text": "kept", "evidence": [code("app.py", 1, 1)]},
                    {"text": "gone", "evidence": [code("app.py", 7, 9)]},
                ],
            }],
        }
        self.check.clean_brief(brief)
        p = brief["projects"][0]
        self.assertEqual(brief["summary_evidence"], [])
        self.assertEqual([c["status"] for c in p["claims"]], ["unverifiable", "contradicted", "unverifiable"])
        self.assertEqual(p["claims"][1]["evidence"], [commit(self.first)])
        self.assertEqual([s["text"] for s in p["statements"]], ["kept"])


if __name__ == "__main__":
    unittest.main()
