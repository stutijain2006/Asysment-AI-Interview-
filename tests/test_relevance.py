"""Tests for the job description parser and project relevance.

    python3 -m unittest discover -s tests -v
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from interviewer import claims, codeindex, forensics, jd, relevance  # noqa: E402
from test_forensics import DAY, T0, Repo  # noqa: E402

ASHA = ("Asha Rao", "asha@x.example")

JD = """# Backend Intern

## About us

We build things.

## Requirements

Must have:

- Python: you can write a small service
  in more than one file.
- REST APIs: you have built an HTTP API and know status codes.
- Docker: you can write a Dockerfile.

Nice to have:

- Experience with a relational database such as PostgreSQL, including designing tables.
- Redis: used as a cache.

## What we offer

- A stipend.
"""


class JdTest(unittest.TestCase):

    def test_requirements(self):
        job = jd.parse(JD)
        self.assertEqual(job["title"], "Backend Intern")
        self.assertFalse(job["vague"])
        self.assertEqual([(r["name"], r["kind"]) for r in job["requirements"]],
                         [("Python", "must"), ("REST APIs", "must"), ("Docker", "must"),
                          ("Relational database", "nice"), ("Redis", "nice")])

    def test_quotes_are_the_bullets(self):
        flat = " ".join(JD.split())
        for r in jd.parse(JD)["requirements"]:
            self.assertIn(" ".join(r["quote"].split()), flat)
        self.assertEqual(jd.parse(JD)["requirements"][0]["text"],
                         "Python: you can write a small service in more than one file.")

    def test_no_requirements_section(self):
        text = "# Intern\n\n## The job\n\n- Python and SQL\n- Build APIs\n\n## What we offer\n\n- Lunch\n"
        job = jd.parse(text)
        self.assertEqual([r["name"] for r in job["requirements"]], ["Python and SQL", "Build APIs"])
        self.assertTrue(job["vague"])

    def test_prose_only(self):
        job = jd.parse("We want a great engineer. You have experience with Go services and you can debug them.")
        self.assertEqual(len(job["requirements"]), 1)
        self.assertTrue(job["vague"])
        self.assertIn("only 1 concrete requirement", job["vague_reasons"])

    def test_dotted_label(self):
        job = jd.parse("## Requirements\n\n- Node.js: build a small HTTP service.\n- Git: small commits.\n")
        self.assertEqual([r["name"] for r in job["requirements"]], ["Node.js", "Git"])


SERVER = '''from http.server import BaseHTTPRequestHandler


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)

    def do_POST(self):
        self.send_response(201)
'''


class RelevanceTest(unittest.TestCase):

    def setUp(self):
        self.repo = Repo()

    def tearDown(self):
        self.repo.close()

    def score(self, text=JD):
        facts = forensics.analyse(self.repo.path, "r")
        repo = claims.Repo(self.repo.path, "r", facts)
        ctx = {"repo": repo, "index": codeindex.Index([repo]), "built": None, "cand": []}
        reqs = jd.parse(text)["requirements"]
        result = relevance.score_project(reqs, ctx)
        return {r["name"]: r for r in result["requirements"]}, result

    def test_http_service(self):
        self.repo.write("app/server.py", SERVER)
        self.repo.write("app/store.py", "import json\n\n\ndef save(notes):\n    return json.dumps(notes)\n")
        self.repo.commit("server", *ASHA, T0)
        rows, result = self.score()
        self.assertEqual(relevance.status(rows["Python"]), "shown")
        self.assertEqual(relevance.status(rows["REST APIs"]), "shown")
        self.assertEqual(relevance.status(rows["Docker"]), "missing")
        self.assertIn("Not seen in the code: Docker", relevance.text(result, "Backend Intern"))

    def test_python_import_is_not_docker(self):
        self.repo.write("app/server.py", SERVER + "from app import store\n")
        self.repo.commit("server", *ASHA, T0)
        self.assertEqual(self.score()[0]["Docker"]["probe"], 0.0)
        self.repo.write("Dockerfile", "FROM python:3.11-slim\nCOPY . /app\n")
        self.repo.commit("dockerfile", *ASHA, T0 + DAY)
        self.assertEqual(relevance.status(self.score()[0]["Docker"]), "shown")

    def test_readme_mention_does_not_count(self):
        self.repo.write("app/server.py", SERVER)
        self.repo.write("README.md", "# Notes\n\nUses Redis as a cache and PostgreSQL for tables.\n")
        self.repo.commit("server", *ASHA, T0)
        rows, _ = self.score()
        self.assertEqual(rows["Redis"]["probe"], 0.0)
        self.assertEqual(relevance.status(rows["Relational database"]), "missing")

    def test_other_language_is_not_partly_shown(self):
        self.repo.write("game.js", "function step(world) {\n  return world;\n}\n")
        self.repo.write("test/game.test.js", "".join("test('case %d', () => {});\n" % i for i in range(6)))
        self.repo.commit("game", *ASHA, T0)
        text = "## Requirements\n\n- Python: you write tested scripts.\n"
        rows, _ = self.score(text)
        self.assertGreater(rows["Python"]["score"], 0.0)      # the tests do match the side remark
        self.assertEqual(relevance.status(rows["Python"]), "missing")

    def test_order(self):
        projects = [{"name": "a"}, {"name": "b"}, {"name": "c"}]
        results = {"a": {"score": 0.2}, "b": {"score": 0.7}, "c": {"score": 0.2}}
        self.assertEqual(relevance.order(projects, results), ["b", "a", "c"])
        # a project without a repo has no result and goes last
        self.assertEqual(relevance.order(projects, {"a": {"score": 0.1}}), ["a", "b", "c"])


if __name__ == "__main__":
    unittest.main()
