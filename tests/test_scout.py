"""The bonus (scout/): vague JD check, search queries, verification by the account's own code, the GitHub client's
cache and rate-limit handling. No network: GitHub is a fake, the repositories are the sample bundles."""

import datetime
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from scout import github, jdcheck, search, verify  # noqa: E402

BUNDLE = os.path.join(ROOT, "candidates", "candidate_03", "repos", "parcel-tracker.bundle")
BULK_BUNDLE = os.path.join(ROOT, "candidates", "candidate_05", "repos", "sprint-board.bundle")


def jd_text(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


def shas_of(bundle):
    """Every commit of a sample repository: the fake GitHub says the account made them all."""
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(["git", "clone", "-q", bundle, d + "/x"], check=True)
        out = subprocess.run(["git", "-C", d + "/x", "log", "--format=%H"], capture_output=True, text=True).stdout
    return out.split()


class FakeGitHub:
    def __init__(self, shas):
        self.shas = shas

    def commits_by(self, full_name, login, pages):
        return self.shas


def candidate(bundle, login="dev"):
    name = os.path.basename(bundle)[:-7]
    return {"login": login, "profile": "https://github.com/" + login, "hits": 1, "repos": [
        {"full_name": "%s/%s" % (login, name), "html_url": "https://github.com/%s/%s" % (login, name),
         "clone_url": bundle, "language": "Python"}]}


class VagueJD(unittest.TestCase):

    def test_traits_only_is_refused_with_reasons(self):
        r = jdcheck.check(jd_text("scout/examples/vague_jd.md"))
        self.assertEqual(r["status"], "refused")
        self.assertTrue(any("no must-have" in x for x in r["reasons"]))

    def test_one_skill_among_traits_is_refused(self):
        r = jdcheck.check("# Dev\n\n## Requirements\n\n- Passion for coding\n- Team player with a great attitude\n"
                          "- Python\n")
        self.assertEqual(r["status"], "refused")
        self.assertIn("only 1 of its 3 requirements names", r["reasons"][0])
        self.assertTrue(any("personal traits" in x and "passion" in x for x in r["reasons"]))

    def test_every_sample_jd_is_accepted_with_must_and_nice(self):
        for n in range(1, 7):
            r = jdcheck.check(jd_text("candidates/candidate_0%d/job_description.md" % n))
            self.assertEqual(r["status"], "accepted", n)
            self.assertGreaterEqual(len(r["must"]), 3, n)
            self.assertTrue(r["nice"], n)

    def test_traits_are_kept_apart_not_searched(self):
        r = jdcheck.check("# Dev\n\n## Requirements\n\n- Python: you have built a service\n- SQL: joins\n"
                          "- Excellent communication skills\n")
        self.assertEqual(r["status"], "accepted")
        self.assertEqual([x["name"] for x in r["not_checkable"]], ["Excellent communication skills"])


class Queries(unittest.TestCase):

    def test_language_and_tools_of_the_jd(self):
        r = jdcheck.check(jd_text("candidates/candidate_04/job_description.md"))
        qs = search.queries(r, today=datetime.date(2026, 12, 13))
        self.assertTrue(all("language:Python" in q and "fork:false" in q and "pushed:>2025-12-13" in q for q in qs))
        self.assertTrue(qs[0].startswith("api docker "))
        self.assertLessEqual(len(qs), 3)

    def test_no_language_when_the_jd_hires_for_none(self):
        r = jdcheck.check(jd_text("ranking/job_description.md"))
        qs = search.queries(r, today=datetime.date(2026, 12, 13))
        self.assertTrue(qs and not any("language:" in q for q in qs))

    def test_accounts_found_by_more_searches_first_and_excluded_left_out(self):
        def repo(owner, name, pushed, kind="User", fork=False):
            return {"full_name": owner + "/" + name, "owner": owner, "owner_type": kind, "fork": fork,
                    "archived": False, "pushed_at": pushed, "html_url": "", "clone_url": ""}

        class Client:
            def search_repos(self, q, per_page):
                if q.startswith("api docker"):
                    return [repo("ann", "a", "2026-11-01"), repo("org", "o", "2026-12-01", "Organization"),
                            repo("bob", "b", "2026-12-01")]
                return [repo("ann", "a2", "2026-10-01"), repo("cat", "c", "2026-12-02"), repo("dan", "d", "2026-12-03"),
                        repo("eve", "e", "2026-12-03", fork=True)]
        r = jdcheck.check(jd_text("candidates/candidate_04/job_description.md"))
        _, rows = search.candidates(Client(), r, exclude={"dan"}, today=datetime.date(2026, 12, 13))
        self.assertEqual([x["login"] for x in rows], ["ann", "cat", "bob"])
        self.assertEqual(rows[0]["hits"], 3)


class Verify(unittest.TestCase):

    def setUp(self):
        self.reqs = jdcheck.requirements(jdcheck.check(jd_text("candidates/candidate_03/job_description.md")))

    def test_own_repository_shows_the_requirements_with_links(self):
        r = verify.verify(FakeGitHub(shas_of(BUNDLE)), candidate(BUNDLE), self.reqs)
        self.assertEqual(r["verdict"], "verified")
        self.assertEqual((r["must_shown"], r["must_total"]), (4, 4))
        link = r["shown"][0]["links"][0]
        self.assertTrue(link.startswith("https://github.com/dev/parcel-tracker/blob/"), link)

    def test_commits_not_linked_to_the_account_count_for_nothing(self):
        r = verify.verify(FakeGitHub([]), candidate(BUNDLE), self.reqs)
        self.assertEqual(r["verdict"], "not verified")
        self.assertIn("none of its commits are linked", r["reasons"][0])

    def test_code_that_arrived_in_one_commit_does_not_count(self):
        r = verify.verify(FakeGitHub(shas_of(BULK_BUNDLE)), candidate(BULK_BUNDLE), self.reqs)
        self.assertEqual(r["verdict"], "not verified")
        self.assertIn("came in one commit", r["reasons"][0])

    def test_order(self):
        rows = [{"login": "b", "verdict": "verified", "must_shown": 2, "nice_shown": 0, "found_by": 1},
                {"login": "a", "verdict": "not verified", "must_shown": 4, "nice_shown": 2, "found_by": 3},
                {"login": "c", "verdict": "verified", "must_shown": 3, "nice_shown": 0, "found_by": 1}]
        self.assertEqual([r["login"] for r in verify.order(rows)], ["c", "b", "a"])


class Client(unittest.TestCase):

    def reply(self, body, remaining="50"):
        class Resp(io.BytesIO):
            headers = {"x-ratelimit-remaining": remaining, "x-ratelimit-reset": "1"}

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        return Resp(json.dumps(body).encode())

    def test_cache_keeps_no_personal_data_and_serves_reruns_offline(self):
        calls = []

        def opener(req, timeout):
            calls.append(req.full_url)
            return self.reply([{"sha": "abc", "commit": {"author": {"name": "Real Name", "email": "x@y.z"}}}])
        with tempfile.TemporaryDirectory() as d:
            gh = github.GitHub(d, opener=opener, sleep=lambda s: None)
            self.assertEqual(gh.commits_by("dev/repo", "dev", 3), ["abc"])
            stored = ""
            for name in os.listdir(d):
                with open(os.path.join(d, name)) as f:
                    stored += f.read()
            self.assertNotIn("x@y.z", stored)
            self.assertNotIn("Real Name", stored)
            again = github.GitHub(d, offline=True)
            self.assertEqual(again.commits_by("dev/repo", "dev", 3), ["abc"])
            self.assertEqual(len(calls), 1)
            with self.assertRaises(github.Offline):
                again.commits_by("dev/other", "dev", 1)

    def test_waits_once_on_a_secondary_limit_then_stops(self):
        waits = []

        def opener(req, timeout):
            raise urllib.error.HTTPError(req.full_url, 403, "limit", {"x-ratelimit-remaining": "5"}, None)
        with tempfile.TemporaryDirectory() as d:
            gh = github.GitHub(d, opener=opener, sleep=waits.append)
            with self.assertRaises(github.RateLimited):
                gh.search_repos("python", 10)
        self.assertEqual(waits[-1], 65)

    def test_stops_before_the_last_requests_of_the_hour(self):
        with tempfile.TemporaryDirectory() as d:
            gh = github.GitHub(d, opener=lambda req, timeout: self.reply([], remaining="1"), sleep=lambda s: None)
            gh.commits_by("dev/repo", "dev", 1)
            with self.assertRaises(github.RateLimited):
                gh.commits_by("dev/other", "dev", 1)


if __name__ == "__main__":
    unittest.main()
