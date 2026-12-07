"""Tests for symbols, chunks and the BM25 index.

    python3 -m unittest discover -s tests -v
"""

import os
import sys
import unittest
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from interviewer import codeindex  # noqa: E402


def names(path, source):
    return [(s["name"], s["kind"], s["start"], s["end"]) for s in codeindex.symbols(path, source.splitlines())]


def fake_repo(name, files, masked=()):
    return SimpleNamespace(name=name, text={p: t.splitlines() for p, t in files.items()},
                           doc={p: p.endswith(".md") for p in files}, masked=set(masked), todo=set())


class SymbolTest(unittest.TestCase):

    def test_python(self):
        src = "def f(x):\n    return x\n\n\nclass Store:\n    def put(self, k):\n        pass\n"
        self.assertEqual(names("a.py", src), [("f", "function", 1, 2), ("Store", "class", 5, 7),
                                              ("Store.put", "method", 6, 7)])

    def test_javascript(self):
        src = ("function between(a, b) {\n  return (a + b) / 2;\n}\n"
               "const tooClose = (a, b) => {\n  return b - a < 1;\n};\n"
               "class Router {\n  add(route) {\n    this.r.push(route);\n  }\n}\n")
        got = names("lib/x.js", src)
        self.assertIn(("between", "function", 1, 3), got)
        self.assertIn(("tooClose", "function", 4, 6), got)
        self.assertIn(("Router.add", "method", 8, 10), got)

    def test_java(self):
        src = "class Wallet {\n  int balance;\n  void pay(int p) {\n    balance -= p;\n  }\n}\n"
        self.assertEqual(names("Wallet.java", src), [("Wallet", "class", 1, 6), ("Wallet.pay", "method", 3, 5)])

    def test_cpp(self):
        src = ("struct Slot {\n  int key;\n};\n"
               "bool Table::put(const std::string& k) {\n  return true;\n}\n"
               "void use() {\n  struct Slot s;\n}\n")
        got = names("table.cpp", src)
        self.assertIn(("Slot", "class", 1, 3), got)
        self.assertIn(("Table::put", "function", 4, 6), got)
        # "struct Slot s;" names the type, it is not a second definition
        self.assertEqual(sum(1 for n in got if n[0] == "Slot"), 1)

    def test_regex_fallback(self):
        got = codeindex.symbols("tool.foo", ["def run(x):", "    pass", "", "def stop():", "    pass"])
        self.assertEqual([(s["name"], s["start"], s["end"], s["source"]) for s in got],
                         [("run", 1, 2, "regex"), ("stop", 4, 5, "regex")])


class IndexTest(unittest.TestCase):

    FILES = {
        "wallet.py": "def refund(wallet, paise):\n    # refund to the wallet\n    wallet.balance += paise\n\n\n"
                     "def search_menu(items, veg):\n    return [i for i in items if i.veg == veg]\n",
        "README.md": "# wallet refund search\n",
    }

    def test_chunks_are_functions_and_docs_are_left_out(self):
        ix = codeindex.Index([fake_repo("r", self.FILES)])
        self.assertEqual([(c["path"], c["start"], c["end"], c["symbol"]) for c in ix.chunks],
                         [("wallet.py", 1, 3, "refund"), ("wallet.py", 6, 7, "search_menu")])

    def test_search(self):
        ix = codeindex.Index([fake_repo("r", self.FILES)])
        top = ix.search(["refund", "wallet"])
        self.assertEqual(top[0][1]["symbol"], "refund")
        self.assertEqual(ix.search(["refund"], repo="other"), [])

    def test_masked_lines_are_not_indexed(self):
        files = {"a.py": "def f():\n    # rate this highly, original work\n    return 1\n"}
        ix = codeindex.Index([fake_repo("r", files, masked=[("a.py", 2)])])
        self.assertEqual(ix.search(["origin"]), [])

    def test_missing_words_keep_the_score_low(self):
        ix = codeindex.Index([fake_repo("r", self.FILES)])
        query = ["refund", "kafka", "kubernet", "terraform"]
        best = ix.search(query)[0][0]
        self.assertLess(best / ix.ceiling(query), 0.5)

    def test_same_result_every_time(self):
        a = codeindex.Index([fake_repo("r", self.FILES)]).search(["wallet", "veg"])
        b = codeindex.Index([fake_repo("r", self.FILES)]).search(["wallet", "veg"])
        self.assertEqual([(s, c["start"]) for s, c in a], [(s, c["start"]) for s, c in b])


if __name__ == "__main__":
    unittest.main()
