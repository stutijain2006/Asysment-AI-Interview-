"""Group over-claimer: three people wrote labslot, the resume claims all of it. The web page and the CSV export are
the candidate's own. wordtrail is a solo project in Go, a language the code index has no grammar for."""

from build import commit

OWNER = ("Farhan Qureshi", "farhan-q")
KEERTHANA = ("Keerthana Iyer", "keerthana-iyer")
SAMUEL = ("Samuel Lepcha", "slepcha")

RESUME = """
Farhan Qureshi
farhan.qureshi@mailbox.example | Burhanpur, Madhya Pradesh | https://gitforge.example/farhan-q

EDUCATION
B.Tech in Information Technology, Tapti College of Technology, Burhanpur
2023 - 2027 (expected) | CGPA 7.4 / 10

SKILLS
Languages: JavaScript, Go, HTML, CSS
Tools: Node.js, Git, Linux

PROJECTS
Labslot - booking system for lab equipment (Node.js) | Feb 2026 - Mar 2026
https://gitforge.example/farhan-q/labslot
- Sole developer of a booking system for the equipment of the electronics lab, with a REST API and a web page.
- Implemented the overlap check that refuses two bookings of the same machine at the same time.
- Designed the waitlist that gives a cancelled slot to the next student.
- Built the week view in the browser and the CSV export for the lab assistant.

wordtrail - word frequency over time in a folder of notes (Go) | Jul 2026
https://gitforge.example/farhan-q/wordtrail
- Command line tool in Go that counts a word per month over dated note files and draws the counts as bars.
- Reads the files with a pool of goroutines and keeps the output in date order.

ACHIEVEMENTS
- Organised the inter-college robotics stall, February 2026.
"""

JOB = """
# Software Engineering Intern

**Company:** Tidemark Scheduling, Indore
**Duration:** 6 months, starting January 2027

Tidemark sells rota and booking software to hospitals.

## Requirements

Must have:

- JavaScript: you have built a service in Node.js and a page that uses it.
- REST APIs: you can design endpoints with sensible methods and status codes.
- Working in a team: you use Git with others and can say which parts were yours.

Nice to have:

- Go: you have written a small tool in Go.
- Concurrency: you can explain how parallel work in your program stays correct.
"""

REPOS = [{
    "name": "labslot", "image": "node:22.12.0-bookworm-slim", "build": "npm test", "run": "node scripts/demo.js",
    "commits": [
        commit("2026-02-06 15:12", "project setup and machines list", author=KEERTHANA, write={
            "package.json": """
{
  "name": "labslot",
  "version": "1.0.0",
  "private": true,
  "scripts": {"start": "node server.js", "test": "node --test"}
}
""",
            "README.md": """
# labslot

Booking of the machines in the electronics lab.

Team: Keerthana (bookings), Samuel (server, waitlist), Farhan (web page, export)
""",
            "src/machines.js": """
"use strict";

const MACHINES = [
  { id: "scope-1", name: "Oscilloscope 1" },
  { id: "scope-2", name: "Oscilloscope 2" },
  { id: "printer", name: "3D printer" },
  { id: "reflow", name: "Reflow oven" },
];

function findMachine(id) {
  return MACHINES.find((m) => m.id === id) || null;
}

module.exports = { MACHINES, findMachine };
"""}),
        commit("2026-02-08 20:31", "bookings with overlap check", author=KEERTHANA, write={
            "src/bookings.js": """
"use strict";
const { findMachine } = require("./machines");

class BookingError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

// Times are minutes since the start of the week (Monday 00:00), end is not part of the booking.
// Two bookings overlap when each one starts before the other ends.
function overlaps(a, b) {
  return a.machine === b.machine && a.start < b.end && b.start < a.end;
}

class Bookings {
  constructor() {
    this.list = [];
    this.nextId = 1;
  }

  check({ machine, student, start, end }) {
    if (!findMachine(machine)) throw new BookingError("unknown machine", 404);
    if (!student) throw new BookingError("student is missing", 400);
    if (!Number.isInteger(start) || !Number.isInteger(end) || start < 0 || end > 7 * 24 * 60) {
      throw new BookingError("start and end must be minutes of the week", 400);
    }
    if (end <= start) throw new BookingError("a booking must end after it starts", 400);
    if (end - start > 180) throw new BookingError("at most 3 hours per booking", 400);
  }

  add(wanted) {
    this.check(wanted);
    if (this.list.some((b) => overlaps(b, wanted))) throw new BookingError("slot is taken", 409);
    const booking = { id: this.nextId++, ...wanted };
    this.list.push(booking);
    return booking;
  }

  cancel(id) {
    const i = this.list.findIndex((b) => b.id === id);
    if (i < 0) throw new BookingError("no such booking", 404);
    return this.list.splice(i, 1)[0];
  }

  week(machine) {
    return this.list.filter((b) => !machine || b.machine === machine).sort((a, b) => a.start - b.start);
  }
}

module.exports = { Bookings, BookingError, overlaps };
""",
            "test/bookings.test.js": """
"use strict";
const test = require("node:test");
const assert = require("node:assert");
const { Bookings, overlaps } = require("../src/bookings");

const slot = (start, end, machine = "scope-1") => ({ machine, student: "a", start, end });

test("back to back bookings do not overlap", () => {
  assert.strictEqual(overlaps(slot(0, 60), slot(60, 120)), false);
});

test("a booking inside another one overlaps", () => {
  assert.strictEqual(overlaps(slot(0, 180), slot(60, 90)), true);
});

test("the same slot on another machine is free", () => {
  const b = new Bookings();
  b.add(slot(0, 60));
  assert.ok(b.add(slot(0, 60, "printer")));
  assert.throws(() => b.add(slot(30, 90)), /taken/);
});

test("at most three hours", () => {
  assert.throws(() => new Bookings().add(slot(0, 181)), /3 hours/);
});
"""}),
        commit("2026-02-12 22:05", "http server: list, add, cancel", author=SAMUEL, write={
            "server.js": """
"use strict";
const http = require("node:http");
const fs = require("node:fs");
const path = require("node:path");
const { MACHINES } = require("./src/machines");
const { Bookings, BookingError } = require("./src/bookings");

async function readJson(req) {
  let text = "";
  for await (const part of req) text += part;
  try {
    return JSON.parse(text);
  } catch {
    throw new BookingError("the body is not JSON", 400);
  }
}

function createServer(bookings = new Bookings()) {
  return http.createServer(async (req, res) => {
    const url = new URL(req.url, "http://localhost");
    const send = (status, data) => {
      res.writeHead(status, { "Content-Type": "application/json" });
      res.end(data === undefined ? "" : JSON.stringify(data));
    };
    try {
      if (req.method === "GET" && url.pathname === "/machines") return send(200, MACHINES);
      if (req.method === "GET" && url.pathname === "/bookings") {
        return send(200, bookings.week(url.searchParams.get("machine")));
      }
      if (req.method === "POST" && url.pathname === "/bookings") {
        return send(201, bookings.add(await readJson(req)));
      }
      const m = /^\\/bookings\\/(\\d+)$/.exec(url.pathname);
      if (req.method === "DELETE" && m) return send(200, bookings.cancel(Number(m[1])));
      if (req.method === "GET") return sendFile(url.pathname, res, send);
      send(404, { error: "no such route" });
    } catch (err) {
      send(err.status || 500, { error: err.message });
    }
  });
}

function sendFile(pathname, res, send) {
  const name = pathname === "/" ? "index.html" : path.basename(pathname);
  const file = path.join(__dirname, "public", name);
  if (!fs.existsSync(file)) return send(404, { error: "not found" });
  const type = { ".html": "text/html", ".js": "text/javascript", ".css": "text/css" }[path.extname(name)];
  res.writeHead(200, { "Content-Type": type || "text/plain" });
  res.end(fs.readFileSync(file));
}

if (require.main === module) {
  createServer().listen(8080, () => console.log("http://localhost:8080"));
}

module.exports = { createServer };
""",
            "test/server.test.js": """
"use strict";
const test = require("node:test");
const assert = require("node:assert");
const { createServer } = require("../server");

async function withServer(work) {
  const server = createServer().listen(0);
  try {
    await work(`http://127.0.0.1:${server.address().port}`);
  } finally {
    server.close();
    server.closeAllConnections();
  }
}

const post = (url, body) => fetch(url, { method: "POST", body: JSON.stringify(body) });

test("book, clash, cancel", () => withServer(async (base) => {
  const slot = { machine: "reflow", student: "a", start: 600, end: 660 };
  const first = await post(base + "/bookings", slot);
  assert.strictEqual(first.status, 201);
  assert.strictEqual((await post(base + "/bookings", slot)).status, 409);
  const { id } = await first.json();
  assert.strictEqual((await fetch(`${base}/bookings/${id}`, { method: "DELETE" })).status, 200);
  assert.deepStrictEqual(await (await fetch(base + "/bookings")).json(), []);
}));

test("bad body is 400", () => withServer(async (base) => {
  assert.strictEqual((await fetch(base + "/bookings", { method: "POST", body: "{" })).status, 400);
}));
"""}),
        commit("2026-02-15 18:44", "week view", write={
            "public/index.html": """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Lab bookings</title>
  <link rel="stylesheet" href="/style.css">
</head>
<body>
  <h1>Lab bookings</h1>
  <select id="machine"></select>
  <div id="week"></div>
  <p id="message"></p>
  <script src="/week.js"></script>
</body>
</html>
""",
            "public/style.css": """
body { font-family: sans-serif; margin: 2rem; }
#week { display: grid; grid-template-columns: repeat(7, 1fr); gap: 4px; }
.day { position: relative; height: 480px; background: #f2f2f2; }
.booking { position: absolute; left: 2px; right: 2px; background: #9cc5a1; font-size: 0.8rem; overflow: hidden; }
""",
            "public/week.js": """
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const DAY = 24 * 60;
const OPEN = 8 * 60; // the lab opens at 8
const CLOSE = 20 * 60;

// position of a booking in its day column, in percent of the opening hours
function place(booking) {
  const start = (booking.start % DAY) - OPEN;
  return {
    top: (100 * start) / (CLOSE - OPEN),
    height: (100 * (booking.end - booking.start)) / (CLOSE - OPEN),
  };
}

async function draw() {
  const machine = document.getElementById("machine").value;
  const list = await (await fetch("/bookings?machine=" + machine)).json();
  const week = document.getElementById("week");
  week.replaceChildren();
  DAYS.forEach((name, i) => {
    const day = document.createElement("div");
    day.className = "day";
    day.append(name);
    for (const b of list.filter((x) => Math.floor(x.start / DAY) === i)) {
      const box = document.createElement("div");
      const { top, height } = place(b);
      box.className = "booking";
      box.style.top = top + "%";
      box.style.height = height + "%";
      box.textContent = b.student;
      day.append(box);
    }
    week.append(day);
  });
}

async function init() {
  const select = document.getElementById("machine");
  for (const m of await (await fetch("/machines")).json()) {
    select.append(new Option(m.name, m.id));
  }
  select.addEventListener("change", draw);
  draw();
}

init();
"""}),
        commit("2026-02-20 21:17", "waitlist: a cancelled slot goes to the next student", author=SAMUEL, write={
            "src/waitlist.js": """
"use strict";

// First come, first served. An entry gets the slot only if it fits now: the freed slot can be
// shorter than what the student asked for, then the next one is tried.
class Waitlist {
  constructor(bookings) {
    this.bookings = bookings;
    this.queue = [];
  }

  join(wanted) {
    this.bookings.check(wanted);
    this.queue.push(wanted);
    return this.queue.length;
  }

  // called after a cancellation, returns the new bookings
  fill() {
    const made = [];
    this.queue = this.queue.filter((wanted) => {
      try {
        made.push(this.bookings.add(wanted));
        return false;
      } catch {
        return true;
      }
    });
    return made;
  }
}

module.exports = { Waitlist };
""",
            "test/waitlist.test.js": """
"use strict";
const test = require("node:test");
const assert = require("node:assert");
const { Bookings } = require("../src/bookings");
const { Waitlist } = require("../src/waitlist");

test("the first one that fits gets the slot", () => {
  const b = new Bookings();
  const w = new Waitlist(b);
  const first = b.add({ machine: "printer", student: "a", start: 0, end: 60 });
  b.add({ machine: "printer", student: "b", start: 60, end: 120 });
  w.join({ machine: "printer", student: "long", start: 0, end: 90 });
  w.join({ machine: "printer", student: "short", start: 0, end: 60 });
  b.cancel(first.id);
  assert.deepStrictEqual(w.fill().map((x) => x.student), ["short"]);
  assert.strictEqual(w.queue.length, 1);
});
"""}, edit={"server.js": [
                ("const { Bookings, BookingError } = require(\"./src/bookings\");\n",
                 "const { Bookings, BookingError } = require(\"./src/bookings\");\n"
                 "const { Waitlist } = require(\"./src/waitlist\");\n"),
                ("function createServer(bookings = new Bookings()) {\n",
                 "function createServer(bookings = new Bookings()) {\n  const waitlist = new Waitlist(bookings);\n"),
                ("      if (req.method === \"DELETE\" && m) return send(200, bookings.cancel(Number(m[1])));\n",
                 "      if (req.method === \"DELETE\" && m) {\n"
                 "        const cancelled = bookings.cancel(Number(m[1]));\n"
                 "        return send(200, { cancelled, given: waitlist.fill() });\n      }\n"
                 "      if (req.method === \"POST\" && url.pathname === \"/waitlist\") {\n"
                 "        return send(202, { place: waitlist.join(await readJson(req)) });\n      }\n")]}),
        commit("2026-02-27 19:20", "csv export for the lab assistant\n\n"
               "Ms. Joshi prints the week on Mondays. Names can have commas (\"Khan, A.\"), so fields are quoted.",
               write={
                   "src/export.js": """
"use strict";
const { findMachine } = require("./machines");

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

function clock(minutes) {
  const m = minutes % (24 * 60);
  return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
}

const field = (text) => (/[",\\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text);

function toCsv(bookings) {
  const rows = bookings.map((b) => [
    DAYS[Math.floor(b.start / (24 * 60))], clock(b.start), clock(b.end), findMachine(b.machine).name, b.student,
  ]);
  return [["day", "from", "to", "machine", "student"], ...rows].map((r) => r.map(field).join(",")).join("\\n") + "\\n";
}

module.exports = { toCsv };
""",
                   "test/export.test.js": """
"use strict";
const test = require("node:test");
const assert = require("node:assert");
const { toCsv } = require("../src/export");

test("names with a comma are quoted", () => {
  const csv = toCsv([{ machine: "reflow", student: "Khan, A.", start: 1440 + 605, end: 1440 + 660 }]);
  assert.strictEqual(csv.split("\\n")[1], 'Tue,10:05,11:00,Reflow oven,"Khan, A."');
});
"""}, edit={"server.js": [
                   ("const { Waitlist }", "const { toCsv } = require(\"./src/export\");\nconst { Waitlist }"),
                   ("      if (req.method === \"POST\" && url.pathname === \"/bookings\") {",
                    "      if (req.method === \"GET\" && url.pathname === \"/bookings.csv\") {\n"
                    "        res.writeHead(200, { \"Content-Type\": \"text/csv\" });\n"
                    "        return res.end(toCsv(bookings.week()));\n      }\n"
                    "      if (req.method === \"POST\" && url.pathname === \"/bookings\") {")]}),
        commit("2026-03-03 12:38", "fix: booking that ends at midnight was drawn on the next day too", author=KEERTHANA,
               write={"scripts/demo.js": """
"use strict";
const { Bookings } = require("../src/bookings");
const { Waitlist } = require("../src/waitlist");
const { toCsv } = require("../src/export");

const bookings = new Bookings();
const waitlist = new Waitlist(bookings);
const a = bookings.add({ machine: "scope-1", student: "Asha", start: 600, end: 720 });
bookings.add({ machine: "printer", student: "Khan, A.", start: 1440 + 540, end: 1440 + 660 });
waitlist.join({ machine: "scope-1", student: "Binod", start: 600, end: 660 });
bookings.cancel(a.id);
console.log("given from the waitlist:", waitlist.fill().map((b) => b.student).join(", "));
console.log(toCsv(bookings.week()));
"""}, edit={"src/bookings.js": [
                   ("    if (end - start > 180)", "    if (Math.floor(start / 1440) !== Math.floor((end - 1) / 1440)) {\n"
                    "      throw new BookingError(\"a booking must stay within one day\", 400);\n    }\n"
                    "    if (end - start > 180)")]}),
        commit("2026-03-08 17:02", "week view: show the message when a machine has no bookings", edit={
            "public/week.js": [("  const week = document", "  document.getElementById(\"message\").textContent = "
                                "list.length ? \"\" : \"No bookings this week.\";\n  const week = document")]}),
    ],
}, {
    "name": "wordtrail", "image": "golang:1.23.4-alpine3.21",
    "build": "go vet ./... && go build -o wordtrail .", "run": "go test ./... && ./wordtrail -word exam sample",
    "commits": [
        commit("2026-07-04 23:10", "count a word per month", write={
            "go.mod": "module gitforge.example/farhan-q/wordtrail\n\ngo 1.23\n",
            "count.go": """
package main

import (
	"os"
	"path/filepath"
	"regexp"
	"strings"
)

// notes are called 2026-07-04.md or 2026-07-04-something.md
var dated = regexp.MustCompile(`^(\\d{4}-\\d{2})-\\d{2}.*\\.(md|txt)$`)

var wordPattern = regexp.MustCompile(`[\\p{L}\\p{N}']+`)

// countWord counts whole words, upper and lower case are the same.
func countWord(text, word string) int {
	n := 0
	for _, w := range wordPattern.FindAllString(text, -1) {
		if strings.EqualFold(w, word) {
			n++
		}
	}
	return n
}

// countDir returns the count per month ("2026-07") for a folder of notes.
func countDir(dir, word string) (map[string]int, error) {
	entries, err := os.ReadDir(dir)
	if err != nil {
		return nil, err
	}
	counts := map[string]int{}
	for _, e := range entries {
		m := dated.FindStringSubmatch(e.Name())
		if m == nil {
			continue
		}
		data, err := os.ReadFile(filepath.Join(dir, e.Name()))
		if err != nil {
			return nil, err
		}
		counts[m[1]] += countWord(string(data), word)
	}
	return counts, nil
}
""",
            "main.go": """
package main

import (
	"flag"
	"fmt"
	"os"
	"sort"
)

func main() {
	word := flag.String("word", "", "the word to count")
	flag.Parse()
	if *word == "" || flag.NArg() != 1 {
		fmt.Fprintln(os.Stderr, "usage: wordtrail -word WORD FOLDER")
		os.Exit(2)
	}
	counts, err := countDir(flag.Arg(0), *word)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	months := make([]string, 0, len(counts))
	for m := range counts {
		months = append(months, m)
	}
	sort.Strings(months)
	for _, m := range months {
		fmt.Printf("%s %d\\n", m, counts[m])
	}
}
""",
            "sample/2026-05-02.md": "Exam dates are out. Exam one is on the 18th.\n",
            "sample/2026-05-19.md": "First exam done.\n",
            "sample/2026-06-01.md": "Holidays. No exams, only examples.\n",
            "sample/2026-07-01-results.md": "exam results today\n"}),
        commit("2026-07-05 13:26", "draw bars", edit={"main.go": [
            ("\tfor _, m := range months {\n\t\tfmt.Printf(\"%s %d\\n\", m, counts[m])\n\t}\n",
             "\tfor _, m := range months {\n\t\tfmt.Printf(\"%s %4d %s\\n\", m, counts[m], "
             "strings.Repeat(\"#\", counts[m]))\n\t}\n"),
            ("\t\"sort\"\n", "\t\"sort\"\n\t\"strings\"\n")]}),
        commit("2026-07-11 00:14", "read files in parallel, one map per worker\n\n"
               "My notes folder is on a network drive and 900 files took 14 s one by one. With 8 workers it is 2 s. "
               "First try wrote to one shared map and crashed with 'concurrent map writes', so every worker fills its "
               "own map and they are added up at the end.", edit={"count.go": [
                   ("\tcounts := map[string]int{}\n\tfor _, e := range entries {\n"
                    "\t\tm := dated.FindStringSubmatch(e.Name())\n\t\tif m == nil {\n\t\t\tcontinue\n\t\t}\n"
                    "\t\tdata, err := os.ReadFile(filepath.Join(dir, e.Name()))\n\t\tif err != nil {\n"
                    "\t\t\treturn nil, err\n\t\t}\n\t\tcounts[m[1]] += countWord(string(data), word)\n\t}\n"
                    "\treturn counts, nil\n",
                    "\tnames := make(chan string)\n\tresults := make(chan result)\n"
                    "\tfor i := 0; i < workers; i++ {\n\t\tgo work(dir, word, names, results)\n\t}\n"
                    "\tgo func() {\n\t\tfor _, e := range entries {\n\t\t\tnames <- e.Name()\n\t\t}\n"
                    "\t\tclose(names)\n\t}()\n\tcounts := map[string]int{}\n\tvar failed error\n"
                    "\tfor i := 0; i < workers; i++ {\n\t\tr := <-results\n\t\tif r.err != nil {\n"
                    "\t\t\tfailed = r.err\n\t\t}\n\t\tfor month, n := range r.counts {\n"
                    "\t\t\tcounts[month] += n\n\t\t}\n\t}\n\treturn counts, failed\n"),
                   ("// countDir returns", "const workers = 8\n\ntype result struct {\n\tcounts map[string]int\n"
                    "\terr    error\n}\n\n// work reads the named notes until the channel is closed and sends its own "
                    "map once.\nfunc work(dir, word string, names <-chan string, out chan<- result) {\n"
                    "\tr := result{counts: map[string]int{}}\n\tfor name := range names {\n"
                    "\t\tm := dated.FindStringSubmatch(name)\n\t\tif m == nil {\n\t\t\tcontinue\n\t\t}\n"
                    "\t\tdata, err := os.ReadFile(filepath.Join(dir, name))\n\t\tif err != nil {\n"
                    "\t\t\tr.err = err\n\t\t\tcontinue\n\t\t}\n"
                    "\t\tr.counts[m[1]] += countWord(string(data), word)\n\t}\n\tout <- r\n}\n\n"
                    "// countDir returns")]}),
        commit("2026-07-12 18:55", "tests, readme", write={
            "count_test.go": """
package main

import "testing"

func TestWholeWordsOnly(t *testing.T) {
	if n := countWord("Exam, exams and an EXAM.", "exam"); n != 2 {
		t.Errorf("got %d, want 2", n)
	}
}

func TestSampleFolder(t *testing.T) {
	counts, err := countDir("sample", "exam")
	if err != nil {
		t.Fatal(err)
	}
	if counts["2026-05"] != 3 || counts["2026-06"] != 0 || counts["2026-07"] != 1 {
		t.Errorf("got %v", counts)
	}
}
""",
            "README.md": """
# wordtrail

How often a word appears in my notes, per month.

    go run . -word exam sample

Files are read by 8 goroutines, each with its own map. The months are sorted before printing, so the output is the
same every time.
"""})],
}]

EXPECTED = {
    "about": "Group over-claimer. Three people wrote labslot; the overlap check is Keerthana's, the server and the "
             "waitlist are Samuel's. The web page and the CSV export are the candidate's. wordtrail is his own.",
    "projects": {"labslot": {"truth": "own part"}, "wordtrail": {"truth": "own", "shows": ["Go"]}},
    "claims": [{"contains": "Sole developer", "status": "contradicted"},
               {"contains": "overlap check", "status": "contradicted"},
               {"contains": "waitlist", "status": "contradicted"},
               {"contains": "CSV export", "status": "verified"},
               {"contains": "goroutines", "not": "contradicted"}],
}
