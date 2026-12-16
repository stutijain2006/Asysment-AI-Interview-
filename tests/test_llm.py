"""The lazy grammar sampler (llm.LazyGrammar) must pick the same tokens as llama-cpp-python's own grammar sampling.

It loads the model, so it runs only with INTERVIEWER_MODEL_TESTS=1 (about 1 minute on CPU):

    INTERVIEWER_MODEL_TESTS=1 .venv/bin/python -m unittest tests.test_llm
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from interviewer import llm  # noqa: E402

SCHEMA = {
    "type": "object",
    "properties": {"level": {"type": "integer", "enum": [0, 1, 2, 3, 4]},
                   "R1": {"type": "string", "enum": ["said", "not said"]},
                   "why": {"type": "string"}},
    "required": ["level", "R1", "why"],
}
SYSTEM = "You check one interview answer against the record. Reply in JSON."
USER = ("RECORD: R1: the cache evicts the oldest key before inserting, because a test caught it going over "
        "capacity.\nQUESTION: Why does put() check the capacity first?\nANSWER: at first I inserted and then "
        "evicted, so for a moment there was one item too many and a test failed, so I moved the check first.")


class ForgetTest(unittest.TestCase):

    def test_every_call_starts_from_nothing(self):
        calls = []

        class Llama:
            def reset(self):
                calls.append("reset")

            def create_chat_completion(self, **kw):
                calls.append("call")
                return {"choices": [{"message": {"content": "ok"}}]}
        model = llm.LLM()
        model._llama = Llama()
        model.chat("s", "u")
        model.chat("s", "u")
        self.assertEqual(calls, ["reset", "call"] * 2)


@unittest.skipUnless(os.environ.get("INTERVIEWER_MODEL_TESTS") == "1" and os.path.isfile(llm.MODEL_PATH),
                     "loads the model: set INTERVIEWER_MODEL_TESTS=1")
class LazyGrammarTest(unittest.TestCase):

    def test_same_reply_as_the_plain_grammar(self):
        replies, full = [], None
        for lazy in (False, True):
            model = llm.LLM(gpu_layers=0, lazy=lazy, n_ctx=1024)
            replies.append(model.chat(SYSTEM, USER, max_tokens=80, schema=SCHEMA))
            if lazy:
                sampler = model.load().lazy[-1]
                full = (sampler.full, sampler.steps)
        self.assertEqual(json.dumps(replies[0], sort_keys=True), json.dumps(replies[1], sort_keys=True))
        self.assertIn(replies[1]["level"], range(5))
        # the whole vocabulary is checked only where the model's first choice breaks the JSON (here 10 of 29
        # steps; 3 or 4 of 34 to 57 in real judge calls)
        self.assertLess(full[0], full[1])


if __name__ == "__main__":
    unittest.main()
