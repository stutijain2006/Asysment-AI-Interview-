"""Tests for the web page's server: a whole interview over HTTP, with the real system (keyword judge).

    python3 -m unittest discover -s tests -v
"""

import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from web import __main__ as web, live  # noqa: E402

ANSWERS = ("It keeps track of parcels that arrive at the hostel office, so the guard can see who has to collect one.",
           "I do not remember.")


class WebTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.old = live.RUNS, live.AUTO_PAUSE, os.environ.get("INTERVIEWER_NO_LLM")
        live.RUNS, live.AUTO_PAUSE = cls.tmp, 0
        os.environ["INTERVIEWER_NO_LLM"] = "1"
        cls.server, cls.app = web.make_server(0, live.system_maker(), [
            ("Sample candidates", os.path.join(ROOT, "candidates"))])
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.app.close()
        cls.server.shutdown()
        cls.server.server_close()
        live.RUNS, live.AUTO_PAUSE = cls.old[:2]
        if cls.old[2] is None:
            os.environ.pop("INTERVIEWER_NO_LLM", None)
        else:
            os.environ["INTERVIEWER_NO_LLM"] = cls.old[2]
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def call(self, method, path, body=None, **headers):
        con = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        send = {"Host": "localhost:%d" % self.port, "Content-Type": "application/json"}
        send.update({k.replace("_", "-"): v for k, v in headers.items()})
        con.request(method, path, json.dumps(body) if body is not None else None, send)
        r = con.getresponse()
        data = r.read()
        con.close()
        return r.status, json.loads(data) if "json" in r.headers["Content-Type"] else data

    def post(self, path, **body):
        code, out = self.call("POST", "/api/" + path, body)
        self.assertEqual(code, 200, out)
        return out

    def until(self, run, *steps):
        for _ in range(600):
            s = self.call("GET", "/api/interview/" + run)[1]
            if s["step"] in steps:
                return s
            time.sleep(0.05)
        self.fail("still %s" % s["step"])

    def auto(self, candidate, who):
        run = self.post("begin", candidate=candidate, mode="ai_only", job="shared", auto=who)["id"]
        s = self.until(run, "done", "failed")
        self.assertIsNone(s["error"])
        return s

    def test_copilot_interview(self):
        run = self.post("begin", candidate="candidate_03", mode="copilot")["id"]
        s = self.until(run, "ask", "failed")
        self.assertTrue(s["brief"]["plan"])
        # an answer is not taken while a question is expected
        self.assertEqual(self.call("POST", "/api/answer", {"id": run, "answer": "x"})[0], 409)
        self.post("ask", id=run)
        self.until(run, "answer")
        self.post("answer", id=run, answer=ANSWERS[0])
        s = self.until(run, "ask")
        self.assertEqual(s["turns"][0]["answer"], ANSWERS[0])
        self.assertTrue(s["notes"]["unclear"])
        self.post("ask", id=run, question="How are  the parcels\nstored?")
        self.assertEqual(self.until(run, "answer")["asked"], "How are the parcels stored?")
        self.post("answer", id=run, answer=ANSWERS[1])
        self.until(run, "ask")
        self.post("end", id=run)
        s = self.until(run, "done", "failed")
        self.assertEqual((s["error"], s["check"]["problems"], s["check"]["exit_code"]), (None, [], 0))
        self.assertIn(s["report"]["verdict"], ("Author", "Not Author", "Inconclusive"))
        self.assertEqual([t["suggested"] for t in s["turns"]], [True, False])
        # the files are the harness's, and the page shows the same after a restart
        again = live.finished(run, os.path.join(self.tmp, *run.split("/")))
        self.assertEqual(again["report"], s["report"])
        self.assertEqual([t["question"] for t in again["turns"]], [t["question"] for t in s["turns"]])
        code = next(e for t in s["turns"] for e in t["feedback"]["evidence"] if e["type"] == "code")
        shown = self.post("evidence", run=run, evidence=code)
        self.assertIn(code["path"], json.dumps(shown))

    def test_prepared_answers_and_ranking(self):
        a, b = self.auto("candidate_03", "fluent"), self.auto("candidate_01", "fluent")
        self.assertGreater(len(a["turns"]), 3)
        out = self.post("rank", runs=[a["id"], b["id"]])
        self.assertEqual({r["candidate"] for r in out["ranking"]}, {"candidate_01", "candidate_03"})
        self.assertEqual(self.call("POST", "/api/rank", {"runs": [a["id"]]})[0], 409)
        self.assertIn(a["id"], [r["id"] for r in self.call("GET", "/api/home")[1]["runs"]])

    def test_stop(self):
        run = self.post("begin", candidate="candidate_04", mode="copilot")["id"]
        self.until(run, "ask")
        self.post("stop", id=run)
        s = self.until(run, "failed")
        self.assertFalse(s["live"])

    def test_only_this_page_may_talk_to_it(self):
        self.assertEqual(self.call("GET", "/api/home", Host="evil.example")[0], 403)
        self.assertEqual(self.call("POST", "/api/begin", {}, Origin="http://evil.example")[0], 403)
        self.assertEqual(self.call("POST", "/api/begin", {}, Content_Type="text/plain")[0], 403)
        for bad in ("../..", "web/../../candidates", "..%2f..", "/etc"):
            self.assertEqual(self.call("GET", "/api/interview/" + bad)[0], 404, bad)
        self.assertEqual(self.call("GET", "/../main.py")[0], 404)
        self.assertEqual(self.call("GET", "/")[0], 200)

    def test_job_check(self):
        with open(os.path.join(ROOT, "scout", "examples", "vague_jd.md"), encoding="utf-8") as f:
            vague = f.read()
        r = self.post("job", text=vague)
        self.assertEqual(r["status"], "refused")
        self.assertIn("## Requirements", r["advice"]["draft"])
        self.assertTrue(r["advice"]["add"])
        self.assertEqual(self.call("POST", "/api/search", {"text": vague})[0], 409)


if __name__ == "__main__":
    unittest.main()
