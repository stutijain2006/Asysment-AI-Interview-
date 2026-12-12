"""Honest author, both builds fail for reasons that are not missing work: a file name whose case only matters on
Linux, and a dependency that cannot be downloaded without network."""

from build import commit

OWNER = ("Nandita Rao", "nandita-rao")

RESUME = """
Nandita Rao
nandita.rao@mailbox.example | Shivamogga, Karnataka | https://gitforge.example/nandita-rao

EDUCATION
B.E. in Information Science, Tungabhadra College of Engineering, Shivamogga
2023 - 2027 (expected) | CGPA 7.9 / 10

SKILLS
Languages: JavaScript, Python, HTML
Tools: Node.js, Git, Linux command line

PROJECTS
mdtoc - table of contents for Markdown files (Node.js) | Jul 2026 - Aug 2026
https://gitforge.example/nandita-rao/mdtoc
- Command line tool that reads a Markdown file and writes a table of contents with links to its headings.
- Skips headings inside code fences and numbers repeated headings the way the website does.
- Wrote 6 tests with the Node.js test runner.

raincheck - rain alerts for the hostel laundry line (Python) | Sep 2026
https://gitforge.example/nandita-rao/raincheck
- Script that reads an hourly forecast and prints the dry windows long enough to dry clothes.
- Fetches the forecast over HTTP with requests and keeps the last copy on disk for when the network is down.

ACHIEVEMENTS
- Wrote the maintenance scripts of the college library website, 2025 - 2026.
"""

JOB = """
# Developer Tools Intern

**Company:** Marrow Lane Software, Hubballi
**Duration:** 6 months, starting January 2027

Marrow Lane builds command line and editor tools for technical writers.

## Requirements

Must have:

- JavaScript: you can write and structure a Node.js program without a framework.
- Testing: you write automated tests for your own code.
- Text processing: you have written a parser or a converter for some text format.

Nice to have:

- Python: you can write a small script that others can run.
- HTTP: experience calling an API and handling its failures.
"""

REPOS = [{
    "name": "mdtoc", "image": "node:22.12.0-bookworm-slim", "build": "npm test", "run": "node cli.js README.md",
    "commits": [
        commit("2026-07-11 21:04", "headings of a markdown file", write={
            "package.json": """
{
  "name": "mdtoc",
  "version": "0.1.0",
  "description": "Table of contents for Markdown files",
  "type": "commonjs",
  "bin": {"mdtoc": "cli.js"},
  "scripts": {"test": "node --test"}
}
""",
            "lib/headings.js": r"""
"use strict";

// "## Some heading ##" -> {level: 2, text: "Some heading"}
const HEADING = /^(#{1,6})\s+(.+?)\s*#*\s*$/;

function headings(text) {
  const found = [];
  text.split(/\r?\n/).forEach((line, i) => {
    const m = HEADING.exec(line);
    if (m) found.push({ level: m[1].length, text: m[2], line: i + 1 });
  });
  return found;
}

module.exports = { headings };
""",
            "test/headings.test.js": r"""
"use strict";
const test = require("node:test");
const assert = require("node:assert");
const { headings } = require("../lib/headings");

test("level and text", () => {
  assert.deepStrictEqual(headings("# One\ntext\n### Two ###\n"), [
    { level: 1, text: "One", line: 1 },
    { level: 3, text: "Two", line: 3 },
  ]);
});

test("a # without a space is not a heading", () => {
  assert.deepStrictEqual(headings("#hashtag\n"), []);
});
""",
        }),
        commit("2026-07-12 18:40", "Slug: heading text to link target", write={
            "lib/slug.js": r"""
"use strict";

// The website lowercases, drops punctuation and turns spaces into dashes.
// Two dashes in a row stay: "a - b" becomes "a---b" there, so it does here.
function slug(text) {
  return text
    .toLowerCase()
    .replace(/`/g, "")
    .replace(/[^\p{L}\p{N}\s_-]/gu, "")
    .trim()
    .replace(/\s/g, "-");
}

module.exports = { slug };
""",
            "test/slug.test.js": r"""
"use strict";
const test = require("node:test");
const assert = require("node:assert");
const { slug } = require("../lib/slug");

test("spaces, case and punctuation", () => {
  assert.strictEqual(slug("What's new?"), "whats-new");
  assert.strictEqual(slug("a - b"), "a---b");
});
"""}),
        commit("2026-07-18 22:15", "cli, prints the list", write={
            "lib/toc.js": r"""
"use strict";
const { headings } = require("./headings");
const { slug } = require("./Slug");

// Indent by the level below the smallest one used, so a file that starts at
// "##" does not get a list that starts indented.
function toc(text) {
  const all = headings(text);
  if (!all.length) return "";
  const top = Math.min(...all.map((h) => h.level));
  return all
    .map((h) => `${"  ".repeat(h.level - top)}- [${h.text}](#${slug(h.text)})`)
    .join("\n");
}

module.exports = { toc };
""",
            "cli.js": r"""
#!/usr/bin/env node
"use strict";
const fs = require("node:fs");
const { toc } = require("./lib/toc");

const file = process.argv[2];
if (!file) {
  console.error("usage: mdtoc FILE.md");
  process.exit(2);
}
console.log(toc(fs.readFileSync(file, "utf8")));
"""}),
        commit("2026-07-25 11:32", "fix: headings inside code fences were listed\n\n"
               "Our lab notes have shell snippets with comments (# install ...) and every comment ended up in the "
               "contents. Track ``` and ~~~ fences; a fence only closes with the same character, because one file "
               "shows a ``` block inside a ~~~ block.", edit={
                   "lib/headings.js": [
                       ("function headings(text) {\n  const found = [];\n",
                        "const FENCE = /^\\s{0,3}(```+|~~~+)/;\n\nfunction headings(text) {\n  const found = [];\n"
                        "  let fence = null;\n"),
                       ("    const m = HEADING.exec(line);\n",
                        "    const f = FENCE.exec(line);\n"
                        "    if (f) {\n"
                        "      if (fence === null) fence = f[1][0];\n"
                        "      else if (fence === f[1][0]) fence = null;\n"
                        "      return;\n"
                        "    }\n"
                        "    if (fence !== null) return;\n"
                        "    const m = HEADING.exec(line);\n")],
                   "test/headings.test.js": [
                       ("test(\"a # without", "test(\"nothing inside code fences\", () => {\n"
                        "  const text = \"# A\\n~~~\\n```\\n# no\\n~~~\\n# B\\n\";\n"
                        "  assert.deepStrictEqual(headings(text).map((h) => h.text), [\"A\", \"B\"]);\n"
                        "});\n\ntest(\"a # without")]}),
        commit("2026-08-02 20:51", "repeated headings get -1, -2 like on the website\n\n"
               "Every chapter of the notes has a 'Commands' section and all links went to the first one.",
               edit={"lib/toc.js": [
                   ("  const top = Math", "  const seen = new Map();\n  const target = (text) => {\n"
                    "    const s = slug(text);\n    const n = seen.get(s) || 0;\n    seen.set(s, n + 1);\n"
                    "    return n ? `${s}-${n}` : s;\n  };\n  const top = Math"),
                   ("(#${slug(h.text)})", "(#${target(h.text)})")]},
               write={"test/toc.test.js": r"""
"use strict";
const test = require("node:test");
const assert = require("node:assert");
const { toc } = require("../lib/toc");

test("indent starts at the smallest level", () => {
  assert.strictEqual(toc("## A\n### B\n"), "- [A](#a)\n  - [B](#b)");
});

test("repeated headings", () => {
  assert.strictEqual(toc("# C\n# C\n"), "- [C](#c)\n- [C](#c-1)");
});
"""}),
        commit("2026-08-02 21:20", "README", write={"README.md": """
# mdtoc

Prints a table of contents for a Markdown file.

    node cli.js notes.md

## What it handles

- headings inside code fences are skipped
- repeated headings get `-1`, `-2`, ... as on the website
- a file that starts at `##` is not indented

## Not done

- headings underlined with `===`
- writing the list back into the file

Written on a MacBook, tested there with Node 22.
"""})],
}, {
    "name": "raincheck", "image": "python:3.12.7-slim-bookworm",
    "build": "pip install --no-cache-dir -r requirements.txt && python -m unittest discover -s tests -v",
    "run": "python raincheck.py --file sample/forecast.json",
    "commits": [
        commit("2026-09-05 17:22", "dry windows from a saved forecast", write={
            "windows.py": '''
"""Finds the hours in a forecast that are dry for long enough."""


def dry_windows(hours, min_hours=3, max_chance=10):
    """[(first hour, last hour)] of runs of at least min_hours with a rain chance of at most max_chance %."""
    out, start = [], None
    for i, h in enumerate(hours):
        if h["rain_chance"] <= max_chance:
            if start is None:
                start = i
        elif start is not None:
            if i - start >= min_hours:
                out.append((hours[start]["time"], hours[i - 1]["time"]))
            start = None
    if start is not None and len(hours) - start >= min_hours:
        out.append((hours[start]["time"], hours[-1]["time"]))
    return out
''',
            "raincheck.py": '''
import argparse
import json

from windows import dry_windows


def main():
    ap = argparse.ArgumentParser(description="When can the laundry go out?")
    ap.add_argument("--file", required=True, help="a saved forecast (JSON)")
    ap.add_argument("--hours", type=int, default=3)
    args = ap.parse_args()
    with open(args.file) as f:
        hours = json.load(f)["hours"]
    found = dry_windows(hours, args.hours)
    for first, last in found:
        print("dry from %s to %s" % (first, last))
    if not found:
        print("no dry window of %d hours" % args.hours)


if __name__ == "__main__":
    main()
''',
            "sample/forecast.json": '''
{"hours": [
  {"time": "08:00", "rain_chance": 60}, {"time": "09:00", "rain_chance": 35},
  {"time": "10:00", "rain_chance": 15}, {"time": "11:00", "rain_chance": 10},
  {"time": "12:00", "rain_chance": 10}, {"time": "13:00", "rain_chance": 20},
  {"time": "14:00", "rain_chance": 45}, {"time": "15:00", "rain_chance": 70}
]}
''',
            "tests/test_windows.py": '''
import unittest

from windows import dry_windows


def hours(*chances):
    return [{"time": "%02d:00" % i, "rain_chance": c} for i, c in enumerate(chances)]


class DryWindowsTest(unittest.TestCase):

    def test_window_in_the_middle(self):
        self.assertEqual(dry_windows(hours(90, 10, 10, 10, 90)), [("01:00", "03:00")])

    def test_window_that_runs_to_the_end(self):
        self.assertEqual(dry_windows(hours(90, 0, 0, 0)), [("01:00", "03:00")])

    def test_too_short(self):
        self.assertEqual(dry_windows(hours(90, 0, 0, 90)), [])


if __name__ == "__main__":
    unittest.main()
'''}),
        commit("2026-09-06 12:10", "fetch the forecast, keep the last copy\n\n"
               "The hostel wifi drops every evening, which is exactly when I want to know. If the request fails the "
               "saved copy is used and its age is printed.", write={
                   "requirements.txt": "requests==2.32.3\n",
                   "forecast.py": '''
"""Gets the hourly forecast, or the last saved copy when the network is down."""

import json
import os
import time

import requests

CACHE = os.path.expanduser("~/.raincheck.json")


def fetch(url, timeout=5):
    try:
        reply = requests.get(url, timeout=timeout)
        reply.raise_for_status()
        data = reply.json()
    except (requests.RequestException, ValueError):
        return saved()
    with open(CACHE, "w") as f:
        json.dump(data, f)
    return data, 0


def saved():
    """(forecast, age in minutes) of the saved copy."""
    if not os.path.exists(CACHE):
        raise SystemExit("no network and no saved forecast yet")
    with open(CACHE) as f:
        return json.load(f), int((time.time() - os.path.getmtime(CACHE)) / 60)
'''}, edit={"raincheck.py": [
                   ('    ap.add_argument("--file", required=True, help="a saved forecast (JSON)")\n',
                    '    ap.add_argument("--file", help="a saved forecast (JSON)")\n'
                    '    ap.add_argument("--url", help="address of the hourly forecast")\n'),
                   ('    with open(args.file) as f:\n        hours = json.load(f)["hours"]\n',
                    '    if args.file:\n        with open(args.file) as f:\n            data = json.load(f)\n'
                    '    elif args.url:\n        from forecast import fetch\n        data, age = fetch(args.url)\n'
                    '        if age:\n            print("saved copy, %d minutes old" % age)\n'
                    '    else:\n        ap.error("give --file or --url")\n    hours = data["hours"]\n')]}),
        commit("2026-09-13 09:48", "20% instead of 10% as the limit\n\n"
               "With 10% there was almost never a window in September, and I checked a week by hand: the hours at 15 "
               "and 20 stayed dry on six of seven days.", write={"README.md": """
# raincheck

Prints the dry windows of the day, long enough to dry clothes.

    pip install -r requirements.txt
    python raincheck.py --url http://forecast.local/hourly
    python raincheck.py --file sample/forecast.json

An hour counts as dry up to a rain chance of 20%. I started with 10% and it never found a window.
"""}, edit={"windows.py": [("max_chance=10", "max_chance=20")]}),
        commit("2026-09-19 19:05", "test for a custom length", edit={"tests/test_windows.py": [
            ("\n\nif __name__", "\n    def test_custom_length(self):\n"
             "        self.assertEqual(dry_windows(hours(90, 0, 0, 90), min_hours=2), [(\"01:00\", \"02:00\")])\n"
             "\n\nif __name__")]})],
}]
EXPECTED = {
    "about": "Honest author. mdtoc fails because of a file name whose case only matters on Linux, raincheck because "
             "requests cannot be downloaded without network.",
    "projects": {"mdtoc": {"truth": "own", "build_fault": "packaging", "build_cause": "wrong_case"},
                 "raincheck": {"truth": "own", "build_fault": "environment"}},
    "claims": [{"contains": "6 tests", "not": "contradicted"},
               {"contains": "code fences", "not": "contradicted"},
               {"contains": "with requests", "not": "contradicted"}],
}
