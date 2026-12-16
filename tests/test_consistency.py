"""Tests for comparing an answer with the earlier ones.

    python3 -m unittest discover -s tests -v
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from interviewer.consistency import find, statements  # noqa: E402
from interviewer.interview import Interview  # noqa: E402
from test_interview import plan, res, run_turn  # noqa: E402

NAMES = ["keerthana", "samuel"]
DISAGREE = [
    ("I wrote all of Roomsplit myself.", "My friend wrote settle.py, I only did the command line."),
    ("Everything is mine.", "overlap check is Keerthana."),
    ("I built the parser.", "The parser was written by my teammate."),
    ("I did not write the store, that was Samuel.", "I wrote the store and the cache."),
    ("Nobody helped me.", "a classmate made the CSS"),
    ("i design all. four months.", "settle.py is not mine"),
]
AGREE = [
    ("I wrote the tests for the parser.", "My teammate wrote the tests for the store."),
    ("I wrote the search and the inbox.", "The wallet was written by Keerthana."),
    ("I wrote all of it.", "It uses a library written by Google."),
    ("I made everything.", "A friend asked for the export so I added it."),
    ("All of it is mine.", "My friend uses it and found the bug."),
    ("All of it is mine.", "I did not write tests for the page."),
    ("I wrote it alone.", "Redis is still to do, I have not built it."),
]


class ConsistencyTest(unittest.TestCase):

    def test_pairs(self):
        for expected, pairs in ((True, DISAGREE), (False, AGREE)):
            for a, b in pairs:
                for x, y in ((a, b), (b, a)):
                    found = find(statements(x, "Roomsplit", NAMES), statements(y, "Roomsplit", NAMES))
                    self.assertEqual(bool(found), expected, (x, y))

    def test_quotes_are_from_the_answer(self):
        text = "It was hard. I wrote the parser, but my friend made the tests!  Yes."
        got = statements(text)
        self.assertEqual([s["by"] for s in got], ["me", "other"])
        self.assertTrue(all(s["quote"] in text for s in got))

    def test_interview_asks_once_which_is_right(self):
        state = Interview(plan())

        def turn(text, level=2):
            made = []

            def judged(n, q):
                made.append(dict(res(n, q, level), kept=text, disagrees=None))
                return made[0]
            _, follow = run_turn(state, judged)
            return made[0], follow

        first, _ = turn("I wrote all of it myself.", 1)
        self.assertIsNone(first["disagrees"])
        second, follow = turn("My friend wrote the parser.")
        self.assertEqual(second["disagrees"]["turn"], 1)
        self.assertIn("My friend wrote the parser", follow)
        self.assertEqual(second["level"], 2)        # it costs nothing
        self.assertEqual(state.next()["question"], follow)
        third, _ = turn("The parser was written by my friend, the rest is mine.")
        self.assertIsNone(third["disagrees"])
        notes = [n for n in state.notes()["contradicted"] if "disagree" in n["text"]]
        self.assertEqual([[e["turn"] for e in n["evidence"]] for n in notes], [[1, 2]])


if __name__ == "__main__":
    unittest.main()
