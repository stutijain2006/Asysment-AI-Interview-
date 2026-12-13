"""Tests for git forensics on small repos built on the fly.

    python3 -m unittest discover -s tests -v
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from interviewer import forensics, gitrepo  # noqa: E402

DAY = 86400
T0 = 1767225600  # 2026-01-01 00:00 UTC


class Repo:
    """A throwaway repo with full control of authors and dates."""

    def __init__(self, object_format="sha1"):
        self.path = tempfile.mkdtemp()
        self.git("init", "-q", "-b", "main", "--object-format=" + object_format)

    def git(self, *args, env=None):
        full = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        full.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
        full.update(env or {})
        return subprocess.run(["git", "-C", self.path] + list(args), env=full, check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode()

    def write(self, name, text):
        full = os.path.join(self.path, name)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            f.write(text)

    def commit(self, message, name, email, when, committed=None, tz="+0530"):
        self.git("add", "-A")
        env = {
            "GIT_AUTHOR_NAME": name, "GIT_AUTHOR_EMAIL": email,
            "GIT_COMMITTER_NAME": name, "GIT_COMMITTER_EMAIL": email,
            "GIT_AUTHOR_DATE": "@%d %s" % (when, tz),
            "GIT_COMMITTER_DATE": "@%d %s" % (committed or when, tz),
        }
        self.git("commit", "-q", "--allow-empty", "-m", message, env=env)
        return self.git("rev-parse", "HEAD").strip()

    def close(self):
        shutil.rmtree(self.path, ignore_errors=True)


def lines(n, word="x"):
    return "".join("%s %d\n" % (word, i) for i in range(n))


class TeamRepoTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        r = cls.repo = Repo()
        r.write("app.py", lines(100))
        cls.first = r.commit("first version", "Asha Rao", "asha@laptop.example", T0)
        r.write("pay.py", lines(60))
        cls.bob = r.commit("wallet and refunds", "Bob Das", "bob@x.example", T0 + DAY)
        # same person as Asha, other email
        r.write("search.py", lines(30))
        r.commit("search", "asha rao", "asha@college.example", T0 + 3 * DAY)
        r.write("cache.py", lines(10))
        cls.cache = r.commit("cache lookups", "Asha Rao", "asha@laptop.example", T0 + 4 * DAY)
        r.git("rm", "-q", "cache.py")
        cls.revert = r.commit('Revert "cache lookups"\n\nThis reverts commit %s.\n\nStale reads.'
                              % cls.cache, "Asha Rao", "asha@laptop.example", T0 + 5 * DAY)
        r.write("app.py", lines(100) + "y\n")
        cls.fix = r.commit("fix: crash on empty input", "Asha Rao", "asha@laptop.example",
                           T0 + 6 * DAY, committed=T0 + 20 * DAY)
        r.git("mv", "app.py", "main.py")
        r.commit("rename app to main", "Bob Das", "bob@x.example", T0 + 7 * DAY)
        r.write("package-lock.json", lines(5000))
        r.commit("add lock file", "Bob Das", "bob@x.example", T0 + 8 * DAY)
        cls.facts = forensics.analyse(r.path, "team")

    @classmethod
    def tearDownClass(cls):
        cls.repo.close()

    def test_counts(self):
        self.assertEqual(self.facts["commit_count"], 8)
        self.assertEqual(self.facts["merge_count"], 0)

    def test_identities_merged(self):
        self.assertEqual(self.facts["author_count"], 2)
        asha = self.facts["authors"][0]
        self.assertEqual(asha["names"], ["Asha Rao", "asha rao"])
        self.assertEqual(asha["emails"], ["asha@laptop.example", "asha@college.example"])
        self.assertEqual(asha["commits"], 5)

    def test_rename_and_lock_file_not_counted(self):
        bob = self.facts["authors"][1]
        self.assertEqual(bob["added"], 60)   # rename adds 0, lock file is generated
        lock = self.facts["commits"][-1]
        self.assertEqual(lock["generated_added"], 5000)

    def test_shares(self):
        # Asha: 100 + 30 + 10 + 1 = 141, Bob: 60
        self.assertEqual(self.facts["bulk"]["total_added"], 201)
        self.assertAlmostEqual(self.facts["authors"][0]["share_added"], round(141 / 201, 3))

    def test_revert_resolved(self):
        self.assertEqual(self.facts["reverts"], [{
            "commit": self.revert, "subject": 'Revert "cache lookups"',
            "reverts": self.cache, "reverted_subject": "cache lookups",
        }])

    def test_fix_found(self):
        self.assertEqual([f["commit"] for f in self.facts["fixes"]], [self.fix])

    def test_timing(self):
        t = self.facts["timing"]
        self.assertEqual(t["span_days"], 8.0)
        self.assertEqual(t["committed_late"], [self.fix])
        self.assertEqual(t["out_of_order"], [])
        self.assertTrue(t["first"].endswith("+05:30"))

    def test_no_bulk(self):
        self.assertEqual(self.facts["bulk"]["bulk_commits"], [])

    def test_same_output_twice(self):
        self.assertEqual(forensics.analyse(self.repo.path, "team"), self.facts)


class BulkRepoTest(unittest.TestCase):

    def test_bulk_dump_detected(self):
        r = Repo()
        try:
            r.write("src/a.js", lines(700))
            r.write("src/b.js", lines(500))
            dump = r.commit("initial commit", "C", "c@x.example", T0)
            r.write("README.md", "readme\n")
            r.commit("Update README.md", "C", "c@x.example", T0 + 600)
            bulk = forensics.analyse(r.path, "dump")["bulk"]
            self.assertEqual(bulk["bulk_commits"],
                             [{"commit": dump, "author": "a1", "added": 1200, "share": 0.999}])
        finally:
            r.close()

    def test_small_repo_first_commit_is_not_bulk(self):
        r = Repo()
        try:
            r.write("a.py", lines(200))
            r.commit("first", "D", "d@x.example", T0)
            r.write("b.py", lines(20))
            r.commit("second", "D", "d@x.example", T0 + DAY)
            self.assertEqual(forensics.analyse(r.path, "small")["bulk"]["bulk_commits"], [])
        finally:
            r.close()


class HostileRepoTest(unittest.TestCase):
    """Names and messages that try to break the parsing or rename authors."""

    def test_odd_names_and_mailmap(self):
        r = Repo()
        try:
            odd = "we\x1eird\tname\n.py"
            r.write(odd, lines(3))
            r.write("normal.py", lines(2))
            r.commit("odd \x1e\x1f message", "Real Author", "real@x.example", T0)
            # a .mailmap that renames the real author to the candidate must be ignored
            r.write(".mailmap", "Candidate <cand@x.example> Real Author <real@x.example>\n")
            r.commit("add mailmap", "Candidate", "cand@x.example", T0 + DAY)
            facts = forensics.analyse(r.path, "odd")
            self.assertEqual(facts["authors"][0]["names"], ["Real Author"])
            self.assertEqual(facts["authors"][0]["added"], 5)
            paths = [f["path"] for f in facts["files"]["list"]]
            self.assertIn(odd, paths)
        finally:
            r.close()

    def test_binary_file(self):
        r = Repo()
        try:
            with open(os.path.join(r.path, "logo.png"), "wb") as f:
                f.write(b"\x89PNG\0\0\0")
            r.commit("logo", "E", "e@x.example", T0)
            facts = forensics.analyse(r.path, "bin")
            self.assertEqual(facts["commits"][0]["binary_files"], 1)
            self.assertEqual(facts["files"]["list"][0]["lines"], None)
        finally:
            r.close()


class TimeTest(unittest.TestCase):

    def test_iso_time_keeps_offset(self):
        self.assertEqual(gitrepo.iso_time(T0, "+0530"), "2026-01-01T05:30:00+05:30")
        self.assertEqual(gitrepo.iso_time(T0, "-0800"), "2025-12-31T16:00:00-08:00")
        self.assertEqual(gitrepo.iso_time(T0, "+9999"), "2026-01-01T00:00:00+00:00")



class Sha256RepoTest(unittest.TestCase):
    """A repository with 64-digit commit ids (found by the scout on GitHub): lines and blame still count."""

    def test_lines_and_blame(self):
        r = Repo("sha256")
        try:
            r.write("a.py", lines(30))
            sha = r.commit("add a", "Ann", "ann@x.org", T0)
            self.assertEqual(len(sha), 64)
            facts = forensics.analyse(r.path, "s")
            self.assertEqual(facts["bulk"]["total_added"], 30)
            self.assertEqual(facts["authors"][0]["added"], 30)
            self.assertEqual(gitrepo.blame_commits(r.path, "a.py", 1, 3), [sha])
        finally:
            r.close()


if __name__ == "__main__":
    unittest.main()
