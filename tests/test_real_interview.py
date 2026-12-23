"""Tests for the typed interview with a real person (scripts/real_interview.py).

    python3 -m unittest discover -s tests -v
"""

import contextlib
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import real_interview  # noqa: E402


class RealInterviewTest(unittest.TestCase):

    def read(self, *lines):
        rest = iter(lines)

        def one(prompt):
            try:
                return next(rest)
            except StopIteration:
                raise EOFError
        with contextlib.redirect_stdout(io.StringIO()):
            return real_interview.read_answer(one)

    def test_one_line_is_an_answer(self):
        self.assertEqual(self.read(" first  part ", "next answer"), ("first part", False))
        self.assertEqual(self.read("", "after an empty line"), ("after an empty line", False))

    def test_skip_is_no_answer(self):
        self.assertEqual(self.read("Skip."), ("", False))
        self.assertEqual(self.read("I skip the rest"), ("I skip the rest", False))

    def test_input_that_ends(self):
        self.assertEqual(self.read(), ("", True))

    def test_who_judged(self):
        log = "judge: model\njudge turn 1: llm, level 2, x\njudge turn 2: nothing, level None\n" \
              "judge turn 3: keywords, level 1\njudge turn 4: llm, level 3\n"
        self.assertEqual(real_interview.judges(log), (2, 1))


if __name__ == "__main__":
    unittest.main()
