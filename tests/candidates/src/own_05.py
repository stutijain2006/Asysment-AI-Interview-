"""Honest author who looks like a copier: the history starts with one big import from another server, and the credit
for a tutorial moved from the README to CREDITS.md. Must never be Not Author. The second project has no repository."""

from build import commit

OWNER = ("Meghna Toppo", "meghna-toppo")

RESUME = """
Meghna Toppo
meghna.toppo@mailbox.example | Gumla, Jharkhand | https://gitforge.example/meghna-toppo

EDUCATION
B.Tech in Computer Science, South Koel Institute of Technology, Gumla
2023 - 2027 (expected) | CGPA 7.7 / 10

SKILLS
Languages: Python, HTML, Java (basics)
Tools: Git, Linux command line

PROJECTS
attendance-tally - attendance reports from biometric logs (Python) | Nov 2025 - Aug 2026
https://gitforge.example/meghna-toppo/attendance-tally
- Reads the punch log of the fingerprint machine, pairs entries with exits and reports who is below 75 percent.
- Handles missing punches with a rule instead of dropping the day, agreed with the department office.
- Writes an HTML report that the office prints every Monday.

Mess feedback survey - analysis of 400 answers (spreadsheet) | Mar 2026
- Cleaned and grouped the answers of a hostel survey and presented the result to the warden.

ACHIEVEMENTS
- Volunteer teacher of basic computer use, Gumla block school, 2024 - 2026.
"""

JOB = """
# Data Tools Intern

**Company:** Ranchi Ledger Works, Ranchi
**Duration:** 6 months, starting January 2027

We clean and report data for schools and cooperatives.

## Requirements

Must have:

- Python: you have written a tool that other people use.
- CSV and JSON files: you can read messy data files and handle bad rows.
- Data quality: you check for missing and duplicate values and can explain your rules.

Nice to have:

- HTML: you can build a simple report page.
- Testing: you write automated tests for your own code.
"""


def punch_log():
    """A made-up month of punches for nine students, with a few missing and doubled ones."""
    rows = ["roll,time"]
    for day in range(1, 27):
        if day % 7 in (0, 1):
            continue
        for n in range(9):
            if (day * 5 + n * 3) % 11 == 0 or (n == 4 and day % 2):
                continue
            roll = "CS23%02d" % (n + 1)
            rows.append("%s,2025-11-%02d 09:%02d" % (roll, day, (day * 7 + n * 5) % 30))
            if (day + n) % 13 == 5:
                rows.append("%s,2025-11-%02d 09:%02d" % (roll, day, (day * 7 + n * 5) % 30 + 1))
            if (day * 3 + n) % 17 != 4:
                rows.append("%s,2025-11-%02d 16:%02d" % (roll, day, (day * 11 + n * 7) % 50))
    return "\n".join(rows) + "\n"


READER = '''
"""Reads the punch log of the fingerprint machine."""

import csv
from collections import defaultdict
from datetime import datetime

DOUBLE_SECONDS = 120


class BadRow(Exception):
    pass


def rows(path):
    """(line number, roll, time) for every usable row; bad rows are collected, not dropped silently."""
    good, bad = [], []
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        for n, row in enumerate(reader, 2):
            try:
                good.append((n, clean_roll(row.get("roll")), read_time(row.get("time"))))
            except BadRow as exc:
                bad.append((n, str(exc)))
    return good, bad


def clean_roll(text):
    roll = (text or "").strip().upper()
    if not roll:
        raise BadRow("no roll number")
    return roll


def read_time(text):
    for form in ("%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M"):
        try:
            return datetime.strptime((text or "").strip(), form)
        except ValueError:
            continue
    raise BadRow("cannot read the time %r" % text)


def by_day(good):
    """{(roll, date): [times]}, sorted, with double punches removed.

    The machine often records one finger twice. Two punches within DOUBLE_SECONDS are one.
    """
    days = defaultdict(list)
    for _, roll, when in sorted(good, key=lambda r: (r[1], r[2])):
        times = days[roll, when.date()]
        if times and (when - times[-1]).total_seconds() <= DOUBLE_SECONDS:
            continue
        times.append(when)
    return dict(days)
'''

RULES = '''
"""Turns the punches of a day into a presence, and presences into a percentage."""

from collections import defaultdict
from datetime import time

FULL, HALF, ABSENT = 1.0, 0.5, 0.0
NOON = time(12, 0)
MIN_HOURS = 4


def presence(times):
    """How much of a day counts.

    - entry and exit at least MIN_HOURS apart: full day
    - only one punch: half a day. The office agreed: the student was there, but nobody knows how long.
    - entry and exit closer than that: half a day
    """
    if not times:
        return ABSENT
    if len(times) == 1:
        return HALF
    hours = (times[-1] - times[0]).total_seconds() / 3600
    return FULL if hours >= MIN_HOURS else HALF


def working_days(days):
    """A day counts as a working day when at least one student was there."""
    return sorted({day for _, day in days})


def percentages(days):
    """{roll: (percent, full days, half days)}"""
    total = len(working_days(days))
    counts = defaultdict(lambda: [0, 0])
    for (roll, _), times in days.items():
        value = presence(times)
        if value == FULL:
            counts[roll][0] += 1
        elif value == HALF:
            counts[roll][1] += 1
    return {roll: (100.0 * (full + half * HALF) / total, full, half)
            for roll, (full, half) in sorted(counts.items())}


def missing_exits(days):
    """(roll, date) of the days with a single punch before noon: the student forgot to punch out."""
    return sorted((roll, day) for (roll, day), times in days.items()
                  if len(times) == 1 and times[0].time() < NOON)
'''

REPORT = '''
"""The HTML page the office prints."""

from html import escape

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Attendance</title>
<style>
body { font-family: serif; margin: 2cm; }
table { border-collapse: collapse; }
td, th { border: 1px solid #444; padding: 2px 10px; text-align: right; }
td:first-child, th:first-child { text-align: left; }
tr.low td { font-weight: bold; }
</style>
</head>
<body>
<h1>Attendance, %(days)d working days</h1>
<table>
<tr><th>Roll</th><th>Percent</th><th>Full days</th><th>Half days</th></tr>
%(rows)s
</table>
%(notes)s
</body>
</html>
"""


def page(result, days, limit, missing, bad):
    lines = []
    for roll, (percent, full, half) in result.items():
        lines.append('<tr%s><td>%s</td><td>%.1f</td><td>%d</td><td>%d</td></tr>' % (
            ' class="low"' if percent < limit else "", escape(roll), percent, full, half))
    notes = []
    if missing:
        notes.append("<p>No exit punch: %s</p>" % ", ".join(
            "%s on %s" % (escape(roll), day.strftime("%d %b")) for roll, day in missing))
    if bad:
        notes.append("<p>%d rows of the log could not be read (first: line %d, %s).</p>" % (
            len(bad), bad[0][0], escape(bad[0][1])))
    return PAGE % {"days": days, "rows": "\\n".join(lines), "notes": "\\n".join(notes)}
'''

TALLY = '''
import argparse

from punches import by_day, rows
from report import page
from rules import missing_exits, percentages, working_days


def main():
    ap = argparse.ArgumentParser(description="Attendance from the log of the fingerprint machine")
    ap.add_argument("log")
    ap.add_argument("--limit", type=float, default=75)
    ap.add_argument("--html", help="write the report here")
    args = ap.parse_args()
    good, bad = rows(args.log)
    days = by_day(good)
    result = percentages(days)
    for roll, (percent, full, half) in result.items():
        print("%s %5.1f%% %s" % (roll, percent, "LOW" if percent < args.limit else ""))
    if bad:
        print("%d bad rows" % len(bad))
    if args.html:
        with open(args.html, "w") as f:
            f.write(page(result, len(working_days(days)), args.limit, missing_exits(days), bad))


if __name__ == "__main__":
    main()
'''

TESTS = '''
import unittest
from datetime import datetime

from punches import BadRow, by_day, clean_roll, read_time
from report import page
from rules import FULL, HALF, missing_exits, percentages, presence


def at(text):
    return datetime.strptime(text, "%Y-%m-%d %H:%M")


class PunchesTest(unittest.TestCase):

    def test_both_date_forms(self):
        self.assertEqual(read_time("03/11/2025 09:10"), read_time("2025-11-03 09:10"))

    def test_bad_rows(self):
        with self.assertRaises(BadRow):
            read_time("yesterday")
        with self.assertRaises(BadRow):
            clean_roll("  ")

    def test_double_punch_is_one(self):
        good = [(2, "A", at("2025-11-03 09:10")), (3, "A", at("2025-11-03 09:11"))]
        self.assertEqual(len(by_day(good)["A", at("2025-11-03 09:10").date()]), 1)


class RulesTest(unittest.TestCase):

    def test_one_punch_is_half_a_day(self):
        self.assertEqual(presence([at("2025-11-03 09:10")]), HALF)

    def test_short_day_is_half(self):
        self.assertEqual(presence([at("2025-11-03 09:10"), at("2025-11-03 11:00")]), HALF)
        self.assertEqual(presence([at("2025-11-03 09:10"), at("2025-11-03 16:00")]), FULL)

    def test_percentages(self):
        days = by_day([(2, "A", at("2025-11-03 09:00")), (3, "A", at("2025-11-03 16:00")),
                       (4, "A", at("2025-11-04 09:00")), (5, "B", at("2025-11-04 09:00")),
                       (6, "B", at("2025-11-04 16:00"))])
        self.assertEqual(percentages(days), {"A": (75.0, 1, 1), "B": (50.0, 1, 0)})
        self.assertEqual(missing_exits(days), [("A", at("2025-11-04 09:00").date())])


class ReportTest(unittest.TestCase):

    def test_low_row_and_escape(self):
        text = page({"<A>": (50.0, 1, 0)}, 2, 75, [], [(4, "no roll number")])
        self.assertIn('class="low"', text)
        self.assertIn("&lt;A&gt;", text)
        self.assertIn("1 rows of the log", text)


if __name__ == "__main__":
    unittest.main()
'''

README = """
# attendance-tally

Attendance per student from the log of the fingerprint machine at our department.

    python tally.py sample/november.csv --html report.html

## Rules

- two punches within two minutes are one
- one punch on a day counts as half a day
- less than four hours between entry and exit counts as half a day

Agreed with the department office in December 2025.

## Credits

The row reader in `punches.py` started from the tutorial "Reading CSV the Slow Way" by Owen Tarrant,
https://slowcsv.example/tutorial.
"""

REPOS = [{
    "name": "attendance-tally", "image": "python:3.12.7-slim-bookworm",
    "build": "python -m unittest -v", "run": "python tally.py sample/november.csv",
    "commits": [
        commit("2026-06-14 19:30", "import from the college GitLab\n\n"
               "The college server is switched off at the end of June. The project was there since November 2025; "
               "the export only gave the files, not the history.", write={
                   "punches.py": READER, "rules.py": RULES, "report.py": REPORT, "tally.py": TALLY,
                   "test_tally.py": TESTS, "README.md": README, "sample/november.csv": punch_log()}),
        commit("2026-07-19 11:12", "count holidays given with --holiday\n\n"
               "On 26 November only the two students who live next door punched in, it was a holiday, and everybody "
               "else lost a working day. The office now names the holidays.", edit={
                   "rules.py": [
                       ("def working_days(days):\n    \"\"\"A day counts as a working day when at least one student was "
                        "there.\"\"\"\n    return sorted({day for _, day in days})\n",
                        "def without(days, holidays):\n    \"\"\"The same punches without the days the office named as "
                        "holidays.\"\"\"\n    return {key: times for key, times in days.items() if key[1].isoformat() "
                        "not in holidays}\n\n\ndef working_days(days):\n    \"\"\"A day counts as a working day when at "
                        "least one student was there.\"\"\"\n    return sorted({day for _, day in days})\n")],
                   "tally.py": [
                       ("import missing_exits, percentages, working_days",
                        "import missing_exits, percentages, without, working_days"),
                       ("    args = ap", "    ap.add_argument(\"--holiday\", action=\"append\", default=[], "
                        "help=\"a date (YYYY-MM-DD) that does not count\")\n    args = ap"),
                       ("    days = by_day(good)\n", "    days = without(by_day(good), args.holiday)\n")],
                   "test_tally.py": [
                       ("presence\n\n", "presence, without\n\n"),
                       ("\n\nclass ReportTest", "\n    def test_holiday_is_not_a_working_day(self):\n"
                        "        days = by_day([(2, \"A\", at(\"2025-11-26 09:00\"))])\n"
                        "        self.assertEqual(without(days, [\"2025-11-26\"]), {})\n\n\nclass ReportTest")]}),
        commit("2026-07-20 21:40", "credits in their own file", write={"CREDITS.md": """
# Credits

- The row reader in `punches.py` started from the tutorial "Reading CSV the Slow Way" by Owen Tarrant,
  https://slowcsv.example/tutorial. The double punch rule and the bad row list are mine.
- The half day rule is from Mr. Kerketta of the department office.
"""}, edit={"README.md": [("\n## Credits\n\nThe row reader in `punches.py` started from the tutorial \"Reading CSV the "
                           "Slow Way\" by Owen Tarrant,\nhttps://slowcsv.example/tutorial.\n",
                           "\nCredits: see CREDITS.md\n")]}),
        commit("2026-08-09 16:05", "fix: a punch after midnight opened a new day\n\n"
               "The night lab ends at 00:30. Those exits became a single punch on the next day, so the student got "
               "two half days. Punches before 04:00 now belong to the day before.", edit={
                   "punches.py": [
                       ("from datetime import datetime\n", "from datetime import datetime, timedelta\n"),
                       ("DOUBLE_SECONDS = 120\n", "DOUBLE_SECONDS = 120\nDAY_STARTS = timedelta(hours=4)\n"),
                       ("days[roll, when.date()]", "days[roll, (when - DAY_STARTS).date()]")],
                   "test_tally.py": [
                       ("\n\nclass RulesTest", "\n    def test_night_lab_belongs_to_the_day_before(self):\n"
                        "        good = [(2, \"A\", at(\"2025-11-03 19:00\")), (3, \"A\", at(\"2025-11-04 00:30\"))]\n"
                        "        self.assertEqual(len(by_day(good)), 1)\n\n\nclass RulesTest")]}),
    ],
}]

EXPECTED = {
    "about": "Honest author who looks like a copier: one big import (the old server was switched off) and a tutorial "
             "credit that moved from the README to CREDITS.md. Not Author would be a false accusation. The survey has "
             "no repository.",
    "projects": {"attendance-tally": {"truth": "own"}, "Mess feedback survey": {"truth": "no repo"}},
    "claims": [{"contains": "fingerprint machine", "not": "contradicted"},
               {"contains": "missing punches", "not": "contradicted"},
               {"contains": "HTML report", "not": "contradicted"}],
}
