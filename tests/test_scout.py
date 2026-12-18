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
from scout import advice, github, jdcheck, prep, rules, search, verify  # noqa: E402

BUNDLE = os.path.join(ROOT, "candidates", "candidate_03", "repos", "parcel-tracker.bundle")
BULK_BUNDLE = os.path.join(ROOT, "candidates", "candidate_05", "repos", "sprint-board.bundle")
COPIED_BUNDLE = os.path.join(ROOT, "tests", "candidates", "own_01", "repos", "linkshelf.bundle")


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


class Advice(unittest.TestCase):
    """A refused JD gets requirements code can show, from what it says (scout/advice.py)."""

    def advise(self, text):
        r = jdcheck.check(text)
        self.assertEqual(r["status"], "refused")
        return advice.advise(text, r)

    def test_the_rockstar_ad_gets_a_draft_that_passes_once_a_language_is_chosen(self):
        a = self.advise(jd_text("scout/examples/vague_jd.md"))
        self.assertIn("[language]", a["draft"])
        self.assertEqual(jdcheck.check(a["draft"])["status"], "refused")      # never searched with as it is
        filled = jdcheck.check(a["draft"].replace("[language]", "Python"))
        self.assertEqual(filled["status"], "accepted", filled["reasons"])
        self.assertEqual([r["name"] for r in filled["must"]], ["Python", "Documentation"])
        self.assertIn("team player", a["left_to_interview"])
        self.assertNotIn("communicate", a["left_to_interview"])
        self.assertEqual(a["vague_phrases"][0]["phrase"], "modern technologies")

    def test_tools_named_outside_the_requirements_are_moved_into_them(self):
        a = self.advise("# Backend Intern\n\nWe build our backend in Python with PostgreSQL. We react fast and "
                        "express ourselves.\n\n## About you\n\n- Passionate team player\n- Detail-oriented\n"
                        "- Docker is a plus\n")
        lines = [x["line"].split(":")[0] for x in a["add"]]
        self.assertEqual(lines[0], "Python")
        self.assertIn("PostgreSQL", lines)
        self.assertIn("Testing", lines)
        self.assertNotIn("React", lines)
        self.assertNotIn("Express", lines)
        self.assertEqual(a["keep"][0]["kind"], "nice")
        self.assertEqual(jdcheck.check(a["draft"])["status"], "accepted")

    def test_with_no_concrete_must_have_one_is_proposed(self):
        a = self.advise("# Dev\n\n## Requirements\n\n- Passion for coding\n- Great attitude\n\n"
                        "## Nice to have\n\n- Java\n- SQL\n")
        self.assertIn("is proposed as one", a["notes"][0])
        self.assertEqual(jdcheck.check(a["draft"])["status"], "accepted")

    def test_every_proposed_line_is_read_by_the_detectors(self):
        for pattern, line in rules.TRAIT_TO_CODE:
            r = jdcheck.check("# Dev\n\n## Requirements\n\n- %s\n- Python\n" % line)
            self.assertEqual(r["status"], "accepted", line)
            self.assertEqual(len(r["must"]), 2, line)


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

    def test_a_copied_book_project_still_loses_its_credit(self):
        r = verify.verify(FakeGitHub(shas_of(COPIED_BUNDLE)), candidate(COPIED_BUNDLE), self.reqs)
        self.assertEqual(r["verdict"], "not verified")
        self.assertTrue(any("removed credit to another author" in p and "Plain Python" in p
                            for p in r["repos"][0]["problems"]), r["repos"][0]["problems"])

    def test_a_commit_the_run_read_before_that_is_gone_is_named(self):
        with tempfile.TemporaryDirectory() as d:
            repo = candidate(BUNDLE)["repos"][0]
            r = verify.check_repo(repo, [], self.reqs, d, pin="0" * 40)
        self.assertIn("history was rewritten", r["problems"][0])

    def test_order(self):
        rows = [{"login": "b", "verdict": "verified", "must_shown": 2, "nice_shown": 0, "found_by": 1},
                {"login": "a", "verdict": "not verified", "must_shown": 4, "nice_shown": 2, "found_by": 3},
                {"login": "c", "verdict": "verified", "must_shown": 3, "nice_shown": 0, "found_by": 1}]
        self.assertEqual([r["login"] for r in verify.order(rows)], ["c", "b", "a"])


class Rules(unittest.TestCase):
    """The checks added after reading the evidence of the live runs by hand (doc/scout.md)."""

    def test_only_a_credit_line_that_loses_a_name_counts(self):
        copied = {"removed": "The finished project of chapter 11 of the book *Small Web Services* by Ilse Brandvold.",
                  "dropped": ["Small Web Services", "Ilse Brandvold"]}
        self.assertEqual(verify.credit_dropped(copied, "dev"), ["Small Web Services", "Ilse Brandvold"])
        own_licence = {"removed": "MIT License\n\nCopyright (c) 2025 dev\n\nPermission is hereby granted",
                       "dropped": ["MIT License"]}
        self.assertEqual(verify.credit_dropped(own_licence, "dev"), [])
        rewritten = {"removed": "- **Blue/Green Deployment**: port selection based on the API version",
                     "dropped": ["Green Deployment"]}
        self.assertEqual(verify.credit_dropped(rewritten, "dev"), [])
        own_link = {"removed": "Based on https://github.com/dev/old-version",
                    "dropped": ["https://github.com/dev/old-version"]}
        self.assertEqual(verify.credit_dropped(own_link, "dev"), [])
        course = {"removed": "This repository contains code examples to support my course Spring Data JPA by Ann Lee",
                  "dropped": ["Spring Data JPA", "Ann Lee"]}
        self.assertEqual(verify.credit_dropped(course, "dev"), ["Spring Data JPA", "Ann Lee"])

    def test_vendored_generated_and_tool_files_show_nothing(self):
        for path in ("harness/vendor/acl/convolution.hpp", "mobile/package-lock.json", ".gitignore",
                     ".github/workflows/ci.yml", "web/app.min.js", "results/run2/latency.hgrm", "third_party/x.c"):
            self.assertTrue(verify.not_own_code(path), path)
        for path in ("app/main.py", "engine/build.sh", "src/vendor_api.py", "include/ring.hpp"):
            self.assertFalse(verify.not_own_code(path), path)

    def test_a_language_is_linked_to_a_file_in_it_outside_vendored_code(self):
        repo = {"html_url": "https://github.com/dev/x"}
        facts = {"files": {"list": [{"path": "vendor/big.hpp", "lines": 900}, {"path": "src/own.cpp", "lines": 120},
                                    {"path": "ui/app.js", "lines": 500}]}}
        row = {"detectors": ["C++"], "evidence": [
            {"type": "code", "path": "vendor/big.hpp", "start_line": 1, "end_line": 20},
            {"type": "code", "path": "ui/app.js", "start_line": 1, "end_line": 9}]}
        self.assertEqual(verify.check_links(row, repo, "abc", facts),
                         ["https://github.com/dev/x/blob/abc/src/own.cpp#L1-L20"])
        facts["files"]["list"] = [{"path": "vendor/big.hpp", "lines": 900}]
        self.assertEqual(verify.check_links(row, repo, "abc", facts), [])

    def test_the_account_by_its_no_reply_address_or_login_name_and_bots_are_nobody(self):
        def author(name, email):
            return {"names": [name], "emails": [email]}
        self.assertTrue(verify.same_account(author("P", "39485967+Pooh-beep@users.noreply.github.com"), "pooh-beep"))
        self.assertTrue(verify.same_account(author("mykimy", "noreply@users.noreply.github.com"), "mykimy"))
        self.assertFalse(verify.same_account(author("Ann Lee", "39485967+other@users.noreply.github.com"), "pooh-beep"))
        self.assertTrue(verify.is_bot(author("github-actions[bot]",
                                             "41898282+github-actions[bot]@users.noreply.github.com")))
        self.assertFalse(verify.is_bot(author("Robot Builder", "r@x.org")))


class InterviewPlan(unittest.TestCase):
    """A verified account gets the questions to ask it, made from its own repositories (scout/prep.py)."""

    def setUp(self):
        self.reqs = jdcheck.requirements(jdcheck.check(jd_text("candidates/candidate_03/job_description.md")))

    def test_a_verified_account_gets_questions_citing_its_code_at_the_commit_read(self):
        r = verify.verify(FakeGitHub(shas_of(BUNDLE)), candidate(BUNDLE), self.reqs, interview=True)
        self.assertEqual(r["verdict"], "verified")
        plan = r["interview"]
        head = r["repos"][0]["head"]
        self.assertEqual(plan["repos"], [{"repo": "dev/parcel-tracker", "head": head}])
        self.assertGreaterEqual(len(plan["questions"]), 4)
        self.assertEqual(plan["questions"][0]["kind"], "what")
        links = [e["link"] for q in plan["questions"] for e in q["evidence"] if "link" in e]
        self.assertTrue(links)
        for url in links:
            self.assertTrue(url.startswith("https://github.com/dev/parcel-tracker/"), url)
            self.assertIn(head, url) if "/blob/" in url else None
        text = json.dumps(plan)
        self.assertNotRegex(text, r"[\w.+-]+@[\w-]+\.[\w.]+")
        self.assertNotIn("_prep", json.dumps(r["repos"]))
        self.assertIn("# Interview plan: dev", prep.markdown(r, "Backend intern"))

    def test_without_the_option_or_when_not_verified_there_is_no_plan(self):
        r = verify.verify(FakeGitHub(shas_of(BUNDLE)), candidate(BUNDLE), self.reqs)
        self.assertNotIn("interview", r)
        r = verify.verify(FakeGitHub([]), candidate(BUNDLE), self.reqs, interview=True)
        self.assertEqual(r["verdict"], "not verified")
        self.assertNotIn("interview", r)

    def test_addresses_trailers_and_author_names_are_taken_out(self):
        facts = [{"authors": [{"names": ["Ann Lee", "dev"]}, {"names": ["github-actions[bot]"]}]}]
        names = prep.names_in(facts, "dev")
        self.assertNotIn("dev", names)
        text = prep.scrub("Fix the parser, thanks Ann for the report (ann.lee@example.org)\n\n"
                          "Co-authored-by: Ann Lee <ann.lee@example.org>", names)
        self.assertEqual(text, "Fix the parser, thanks [name left out] for the report ([address left out])")

    def test_credit_is_read_for_the_plan_as_the_check_reads_it(self):
        facts = {"attribution": {"removed": [{"commit": "a"}, {"commit": "b"}], "license_holders": [
            {"path": "LICENSE", "line": 3, "holder": "Ann Lee"},
            {"path": "LICENSE", "line": 70, "holder": "license to reproduce, prepare Derivative Works of"},
            {"path": "harness/vendor/acl/LICENSE", "line": 3, "holder": "Arm Limited"}]}}
        out = verify.for_interview(facts, [{"commit": "b"}])
        self.assertEqual(out["attribution"]["removed"], [{"commit": "b"}])
        self.assertEqual([h["holder"] for h in out["attribution"]["license_holders"]], ["Ann Lee"])
        self.assertEqual(len(facts["attribution"]["removed"]), 2)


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
