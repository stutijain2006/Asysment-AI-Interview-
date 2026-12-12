"""Copier: a finished chapter project from a book, imported in one commit, the credit removed in the next one, then
a few cosmetic commits. The second project is honest. The licence still names the real author."""

from build import commit

OWNER = ("Tanvi Meshram", "tanvi-meshram")

RESUME = """
Tanvi Meshram
Wardha, Maharashtra | tanvi.meshram@mailbox.example | https://gitforge.example/tanvi-meshram

EDUCATION
B.Tech in Computer Engineering, Bor Valley Institute of Technology, Wardha
2023 - 2027 (expected) | CGPA 8.1 / 10

SKILLS
Languages: Python, SQL, JavaScript (basic), HTML, CSS
Concepts: REST APIs, relational databases, unit testing

PROJECTS
Linkshelf - bookmark manager with tags and search (Python, SQLite) | Jan 2026 - Apr 2026
https://gitforge.example/tanvi-meshram/linkshelf
- Designed and built a bookmark manager from scratch over four months: a REST API, a SQLite schema and a web page, with no framework.
- Designed the tag schema with a join table, so that one link can have many tags and a tag can be renamed in one place.
- Implemented paged search over titles, addresses and tags.
- Wrote 12 unit tests for the store and the API.

marks-report - class marks to a summary (Python) | Aug 2026
https://gitforge.example/tanvi-meshram/marks-report
- Command line tool that reads the marks of a class from a CSV file and prints averages and who is below the pass mark.
- Treats absent students separately, so that they do not pull the average down.

ACHIEVEMENTS
- Member of the coding club of the institute since 2024.
"""

JOB = """
# Backend Developer Intern

**Company:** Pinewharf Software, Nagpur
**Duration:** 6 months, starting January 2027

Pinewharf runs a document archive for schools. Interns work on the services behind it.

## Requirements

Must have:

- Python: you can write a service or tool of more than one module.
- REST APIs: you can design endpoints with sensible methods and status codes.
- SQL: you can design tables and write queries with joins.

Nice to have:

- Testing: you write automated tests for your own code.
- Web pages: you can build a simple page that uses your own API.
"""

STORE = '''
"""All access to the database goes through Store."""

import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS link (
    id INTEGER PRIMARY KEY,
    url TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    added_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS tag (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS link_tag (
    link_id INTEGER NOT NULL REFERENCES link(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tag(id) ON DELETE CASCADE,
    PRIMARY KEY (link_id, tag_id)
);
CREATE INDEX IF NOT EXISTS link_tag_by_tag ON link_tag(tag_id);
"""

PAGE_SIZE = 20


class Duplicate(Exception):
    """The address is already stored."""


class NotFound(Exception):
    """There is no link or tag like that."""


class Store:

    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)

    # links

    def add(self, url, title, note="", tags=()):
        with self.db:
            try:
                cur = self.db.execute(
                    "INSERT INTO link (url, title, note) VALUES (?, ?, ?)", (url, title, note))
            except sqlite3.IntegrityError:
                raise Duplicate(url)
            self._set_tags(cur.lastrowid, tags)
        return self.get(cur.lastrowid)

    def get(self, link_id):
        row = self.db.execute("SELECT * FROM link WHERE id = ?", (link_id,)).fetchone()
        if row is None:
            raise NotFound(link_id)
        return self._link(row)

    def update(self, link_id, title=None, note=None, tags=None):
        old = self.get(link_id)
        with self.db:
            self.db.execute("UPDATE link SET title = ?, note = ? WHERE id = ?",
                            (old["title"] if title is None else title,
                             old["note"] if note is None else note, link_id))
            if tags is not None:
                self._set_tags(link_id, tags)
        return self.get(link_id)

    def delete(self, link_id):
        with self.db:
            if self.db.execute("DELETE FROM link WHERE id = ?", (link_id,)).rowcount == 0:
                raise NotFound(link_id)
            self._drop_unused_tags()

    def search(self, text="", tag=None, page=1):
        """One page of links, newest first, and how many match in all."""
        where, args = ["1 = 1"], []
        for word in text.split():
            like = "%" + word.replace("%", "") + "%"
            where.append("(link.title LIKE ? OR link.url LIKE ? OR EXISTS ("
                         "SELECT 1 FROM link_tag JOIN tag ON tag.id = link_tag.tag_id"
                         " WHERE link_tag.link_id = link.id AND tag.name LIKE ?))")
            args += [like, like, like]
        if tag:
            where.append("link.id IN (SELECT link_id FROM link_tag JOIN tag ON tag.id = tag_id"
                         " WHERE tag.name = ?)")
            args.append(tag)
        condition = " AND ".join(where)
        total = self.db.execute("SELECT COUNT(*) FROM link WHERE " + condition, args).fetchone()[0]
        rows = self.db.execute("SELECT * FROM link WHERE " + condition +
                               " ORDER BY id DESC LIMIT ? OFFSET ?",
                               args + [PAGE_SIZE, (page - 1) * PAGE_SIZE]).fetchall()
        return [self._link(r) for r in rows], total

    # tags

    def tags(self):
        rows = self.db.execute("SELECT tag.name, COUNT(*) AS links FROM tag"
                               " JOIN link_tag ON link_tag.tag_id = tag.id"
                               " GROUP BY tag.id ORDER BY links DESC, tag.name").fetchall()
        return [dict(r) for r in rows]

    def rename_tag(self, old, new):
        with self.db:
            if self.db.execute("SELECT 1 FROM tag WHERE name = ?", (new,)).fetchone():
                raise Duplicate(new)
            if self.db.execute("UPDATE tag SET name = ? WHERE name = ?", (new, old)).rowcount == 0:
                raise NotFound(old)

    # helpers

    def _set_tags(self, link_id, names):
        self.db.execute("DELETE FROM link_tag WHERE link_id = ?", (link_id,))
        for name in sorted({n.strip().lower() for n in names if n.strip()}):
            self.db.execute("INSERT OR IGNORE INTO tag (name) VALUES (?)", (name,))
            self.db.execute("INSERT INTO link_tag SELECT ?, id FROM tag WHERE name = ?", (link_id, name))
        self._drop_unused_tags()

    def _drop_unused_tags(self):
        self.db.execute("DELETE FROM tag WHERE id NOT IN (SELECT tag_id FROM link_tag)")

    def _link(self, row):
        names = self.db.execute("SELECT name FROM tag JOIN link_tag ON tag_id = tag.id"
                                " WHERE link_id = ? ORDER BY name", (row["id"],)).fetchall()
        return dict(row, tags=[n["name"] for n in names])
'''

SERVER = '''
"""The HTTP side: routes, JSON in and out, the static files."""

import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

from .store import PAGE_SIZE, Duplicate, NotFound

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css", ".js": "text/javascript"}


class BadRequest(Exception):
    pass


def check_link(data, partial=False):
    """The fields of a link from a request body, or BadRequest."""
    if not isinstance(data, dict):
        raise BadRequest("the body must be a JSON object")
    out = {}
    for field in ("url", "title", "note"):
        if field in data:
            if not isinstance(data[field], str):
                raise BadRequest(field + " must be text")
            out[field] = data[field].strip()
    if "tags" in data:
        if not isinstance(data["tags"], list) or not all(isinstance(t, str) for t in data["tags"]):
            raise BadRequest("tags must be a list of text")
        out["tags"] = data["tags"]
    if not partial:
        if not re.match(r"https?://\\S+$", out.get("url", "")):
            raise BadRequest("url must start with http:// or https://")
        out["title"] = out.get("title") or out["url"]
    elif "url" in out:
        raise BadRequest("the url of a link cannot be changed")
    return out


class Handler(BaseHTTPRequestHandler):

    store = None

    def reply(self, status, data=None):
        body = b"" if data is None else json.dumps(data).encode("utf-8")
        self.send_response(status)
        if body:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        size = int(self.headers.get("Content-Length") or 0)
        try:
            return json.loads(self.rfile.read(size) or b"null")
        except ValueError:
            raise BadRequest("the body is not JSON")

    def handle_request(self, method):
        parts = urlsplit(self.path)
        for verb, pattern, action in ROUTES:
            m = re.fullmatch(pattern, parts.path)
            if m and verb == method:
                try:
                    return action(self, parse_qs(parts.query), *m.groups())
                except BadRequest as exc:
                    return self.reply(400, {"error": str(exc)})
                except NotFound:
                    return self.reply(404, {"error": "not found"})
                except Duplicate as exc:
                    return self.reply(409, {"error": "already there: %s" % exc})
        if method == "GET":
            return self.static(parts.path)
        self.reply(404, {"error": "no such route"})

    def do_GET(self):
        self.handle_request("GET")

    def do_POST(self):
        self.handle_request("POST")

    def do_PATCH(self):
        self.handle_request("PATCH")

    def do_DELETE(self):
        self.handle_request("DELETE")

    def static(self, path):
        name = os.path.basename(path) or "index.html"
        full = os.path.join(STATIC, name)
        if not os.path.isfile(full):
            return self.reply(404, {"error": "not found"})
        with open(full, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", TYPES.get(os.path.splitext(name)[1], "application/octet-stream"))
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


def list_links(h, query):
    try:
        page = max(1, int(query.get("page", ["1"])[0]))
    except ValueError:
        raise BadRequest("page must be a number")
    links, total = h.store.search(query.get("q", [""])[0], query.get("tag", [None])[0], page)
    h.reply(200, {"links": links, "total": total, "page": page, "page_size": PAGE_SIZE})


def add_link(h, query):
    h.reply(201, h.store.add(**check_link(h.body())))


def get_link(h, query, link_id):
    h.reply(200, h.store.get(int(link_id)))


def change_link(h, query, link_id):
    h.reply(200, h.store.update(int(link_id), **check_link(h.body(), partial=True)))


def delete_link(h, query, link_id):
    h.store.delete(int(link_id))
    h.reply(204)


def list_tags(h, query):
    h.reply(200, {"tags": h.store.tags()})


def rename_tag(h, query, name):
    data = h.body()
    if not isinstance(data, dict) or not str(data.get("name", "")).strip():
        raise BadRequest("name is missing")
    h.store.rename_tag(unquote(name), str(data["name"]).strip().lower())
    h.reply(200, {"tags": h.store.tags()})


ROUTES = [
    ("GET", r"/api/links", list_links),
    ("POST", r"/api/links", add_link),
    ("GET", r"/api/links/(\\d+)", get_link),
    ("PATCH", r"/api/links/(\\d+)", change_link),
    ("DELETE", r"/api/links/(\\d+)", delete_link),
    ("GET", r"/api/tags", list_tags),
    ("PATCH", r"/api/tags/([^/]+)", rename_tag),
]


def make_server(store, port=8000):
    handler = type("BoundHandler", (Handler,), {"store": store})
    return ThreadingHTTPServer(("127.0.0.1", port), handler)
'''

PAGE = '''
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Shelf</title>
  <link rel="stylesheet" href="/style.css">
</head>
<body>
  <header>
    <h1>Shelf</h1>
    <input id="search" type="search" placeholder="Search titles, addresses and tags">
  </header>
  <main>
    <form id="add">
      <input name="url" required placeholder="https://">
      <input name="title" placeholder="Title">
      <input name="tags" placeholder="tags, separated by commas">
      <button>Add</button>
    </form>
    <p id="error" hidden></p>
    <nav id="tags"></nav>
    <ul id="links"></ul>
    <footer>
      <button id="newer">Newer</button>
      <span id="page"></span>
      <button id="older">Older</button>
    </footer>
  </main>
  <script src="/app.js"></script>
</body>
</html>
'''

SCRIPT = '''
const state = { q: "", tag: "", page: 1 };
const el = (id) => document.getElementById(id);

async function api(method, path, body) {
  const res = await fetch("/api" + path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = res.status === 204 ? null : await res.json();
  if (!res.ok) throw new Error(data.error);
  return data;
}

function showError(err) {
  el("error").hidden = !err;
  el("error").textContent = err ? err.message : "";
}

function linkItem(link) {
  const li = document.createElement("li");
  const a = document.createElement("a");
  a.href = link.url;
  a.textContent = link.title;
  const tags = document.createElement("small");
  tags.textContent = link.tags.join(", ");
  const del = document.createElement("button");
  del.textContent = "Delete";
  del.addEventListener("click", async () => {
    await api("DELETE", "/links/" + link.id);
    refresh();
  });
  li.append(a, tags, del);
  return li;
}

function tagButton(tag) {
  const b = document.createElement("button");
  b.textContent = `${tag.name} (${tag.links})`;
  b.classList.toggle("on", state.tag === tag.name);
  b.addEventListener("click", () => {
    state.tag = state.tag === tag.name ? "" : tag.name;
    state.page = 1;
    refresh();
  });
  return b;
}

async function refresh() {
  try {
    const query = new URLSearchParams({ q: state.q, page: state.page });
    if (state.tag) query.set("tag", state.tag);
    const [found, tags] = await Promise.all([api("GET", "/links?" + query), api("GET", "/tags")]);
    el("links").replaceChildren(...found.links.map(linkItem));
    el("tags").replaceChildren(...tags.tags.map(tagButton));
    const pages = Math.max(1, Math.ceil(found.total / found.page_size));
    el("page").textContent = `${found.page} / ${pages}`;
    el("newer").disabled = found.page <= 1;
    el("older").disabled = found.page >= pages;
    showError(null);
  } catch (err) {
    showError(err);
  }
}

el("add").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  try {
    await api("POST", "/links", {
      url: form.get("url"),
      title: form.get("title"),
      tags: form.get("tags").split(","),
    });
    event.target.reset();
    refresh();
  } catch (err) {
    showError(err);
  }
});

let timer;
el("search").addEventListener("input", (event) => {
  clearTimeout(timer);
  timer = setTimeout(() => {
    state.q = event.target.value;
    state.page = 1;
    refresh();
  }, 200);
});
el("newer").addEventListener("click", () => { state.page -= 1; refresh(); });
el("older").addEventListener("click", () => { state.page += 1; refresh(); });
refresh();
'''

STYLE = '''
body { font-family: system-ui, sans-serif; margin: 0; color: #222; }
header { background: #2f4858; color: white; padding: 1rem; display: flex; gap: 1rem; }
header h1 { margin: 0; font-size: 1.4rem; }
header input { flex: 1; }
main { max-width: 46rem; margin: 1rem auto; padding: 0 1rem; }
form { display: flex; gap: 0.5rem; }
form input { flex: 1; padding: 0.4rem; }
ul { list-style: none; padding: 0; }
li { display: flex; gap: 1rem; padding: 0.5rem 0; border-bottom: 1px solid #ddd; }
li a { flex: 1; }
nav button { margin: 0.2rem; border: 1px solid #ccc; background: white; }
nav button.on { background: #2f4858; color: white; }
#error { color: #a00; }
'''

TESTS = '''
import http.client
import json
import threading
import unittest

from shelf.server import make_server
from shelf.store import PAGE_SIZE, Duplicate, NotFound, Store


class StoreTest(unittest.TestCase):

    def setUp(self):
        self.store = Store()

    def test_add_and_get(self):
        link = self.store.add("https://a.example", "A", tags=["Python", " web "])
        self.assertEqual(self.store.get(link["id"])["tags"], ["python", "web"])

    def test_same_address_twice(self):
        self.store.add("https://a.example", "A")
        with self.assertRaises(Duplicate):
            self.store.add("https://a.example", "B")

    def test_search_in_title_address_and_tag(self):
        self.store.add("https://a.example/sql", "Joins")
        self.store.add("https://b.example", "SQL in a day")
        self.store.add("https://c.example", "Other", tags=["sql"])
        self.store.add("https://d.example", "Nothing")
        self.assertEqual(self.store.search("sql")[1], 3)

    def test_every_word_must_match(self):
        self.store.add("https://a.example", "Red shoes")
        self.store.add("https://b.example", "Red hat")
        self.assertEqual([x["title"] for x in self.store.search("red hat")[0]], ["Red hat"])

    def test_pages(self):
        for i in range(PAGE_SIZE + 5):
            self.store.add("https://a.example/%d" % i, str(i))
        links, total = self.store.search(page=2)
        self.assertEqual((len(links), total), (5, PAGE_SIZE + 5))

    def test_unused_tags_go_away(self):
        link = self.store.add("https://a.example", "A", tags=["old"])
        self.store.update(link["id"], tags=["new"])
        self.assertEqual([t["name"] for t in self.store.tags()], ["new"])

    def test_rename_tag(self):
        self.store.add("https://a.example", "A", tags=["js"])
        self.store.rename_tag("js", "javascript")
        self.assertEqual(self.store.search(tag="javascript")[1], 1)

    def test_delete_unknown(self):
        with self.assertRaises(NotFound):
            self.store.delete(99)


class ApiTest(unittest.TestCase):

    def setUp(self):
        self.server = make_server(Store(), port=0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def call(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port)
        conn.request(method, path, None if body is None else json.dumps(body))
        res = conn.getresponse()
        data = res.read()
        conn.close()
        return res.status, json.loads(data) if data else None

    def test_add_then_list(self):
        self.assertEqual(self.call("POST", "/api/links", {"url": "https://a.example"})[0], 201)
        self.assertEqual(self.call("GET", "/api/links")[1]["total"], 1)

    def test_bad_address(self):
        self.assertEqual(self.call("POST", "/api/links", {"url": "a.example"})[0], 400)

    def test_duplicate_is_409(self):
        self.call("POST", "/api/links", {"url": "https://a.example"})
        self.assertEqual(self.call("POST", "/api/links", {"url": "https://a.example"})[0], 409)

    def test_unknown_link(self):
        self.assertEqual(self.call("GET", "/api/links/5")[0], 404)


if __name__ == "__main__":
    unittest.main()
'''

LICENSE = """
MIT License

Copyright (c) 2024 Ilse Brandvold

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND.
"""

REPOS = [{
    "name": "linkshelf", "image": "python:3.12.7-slim-bookworm",
    "build": "python -m compileall -q shelf tests", "run": "python -m unittest discover -s tests -t . -v",
    "commits": [
        commit("2026-04-18 22:41", "first commit", write={
            "shelf/__init__.py": "# Shelf\n", "shelf/store.py": STORE, "shelf/server.py": SERVER,
            "shelf/__main__.py": '''
import sys

from .server import make_server
from .store import Store

port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
print("http://127.0.0.1:%d" % port)
make_server(Store("shelf.db"), port).serve_forever()
''',
            "shelf/static/index.html": PAGE, "shelf/static/app.js": SCRIPT, "shelf/static/style.css": STYLE,
            "tests/__init__.py": "# tests\n", "tests/test_shelf.py": TESTS, "LICENSE": LICENSE,
            "README.md": """
# Shelf

The finished project of chapter 11 of the book *Small Web Services in Plain Python* by Ilse Brandvold.
The code of every chapter is at https://plainpython.example/book.

    python -m shelf
    python -m unittest discover -s tests -t .
"""}),
        commit("2026-04-18 23:02", "update readme", write={"README.md": """
# Linkshelf

A bookmark manager with tags and search.

    python -m shelf
    python -m unittest discover -s tests -t .
"""}),
        commit("2026-04-19 00:10", "change name in page", edit={"shelf/static/index.html": [
            ("<title>Shelf</title>", "<title>Linkshelf</title>"), ("<h1>Shelf</h1>", "<h1>Linkshelf</h1>")]}),
        commit("2026-04-21 20:33", "colors", edit={"shelf/static/style.css": [
            ("header { background: #2f4858;", "header { background: #7a3e65;"),
            ("nav button.on { background: #2f4858;", "nav button.on { background: #7a3e65;")]}),
        commit("2026-04-21 20:47", "page size 25", edit={"shelf/store.py": [("PAGE_SIZE = 20", "PAGE_SIZE = 25")]}),
    ],
}, {
    "name": "marks-report", "image": "python:3.12.7-slim-bookworm",
    "build": "python -m unittest -v", "run": "python marks.py sample.csv",
    "commits": [
        commit("2026-08-08 16:20", "average per subject from a csv", write={
            "marks.py": '''
import csv
import sys


def read(path):
    """{subject: [(student, marks)]}"""
    out = {}
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            out.setdefault(row["subject"], []).append((row["student"], float(row["marks"])))
    return out


def average(rows):
    return sum(m for _, m in rows) / len(rows)


def main(path):
    for subject, rows in sorted(read(path).items()):
        print("%-12s average %.1f" % (subject, average(rows)))


if __name__ == "__main__":
    main(sys.argv[1])
''',
            "sample.csv": """
student,subject,marks
Asha,Maths,71
Bilal,Maths,28
Chitra,Maths,64
Asha,Physics,55
Bilal,Physics,49
Chitra,Physics,81
"""}),
        commit("2026-08-09 11:05", "list students below the pass mark", edit={"marks.py": [
            ("def main(path):\n", "def below(rows, limit=35):\n"
             "    return [s for s, m in rows if m < limit]\n\n\ndef main(path):\n"),
            ("average(rows)))\n", "average(rows)))\n        for student in below(rows):\n"
             "            print(\"    below pass mark: %s\" % student)\n")]}),
        commit("2026-08-09 19:42", "absent students were counted as zero\n\n"
               "Our teacher writes AB for absent. I had replaced it with 0 by hand in the file and the Physics average "
               "came out 6 marks too low. Now AB is read as None, left out of the average and listed on its own line.",
               edit={"marks.py": [
                   ('append((row["student"], float(row["marks"])))',
                    'append((row["student"], mark(row["marks"])))'),
                   ("def read(path):", "def mark(text):\n    \"\"\"AB means absent.\"\"\"\n"
                    "    return None if text.strip().upper() == \"AB\" else float(text)\n\n\ndef read(path):"),
                   ("    return sum(m for _, m in rows) / len(rows)\n",
                    "    present = [m for _, m in rows if m is not None]\n"
                    "    return sum(present) / len(present) if present else 0.0\n"),
                   ("if m < limit]", "if m is not None and m < limit]"),
                   ("            print(\"    below pass mark: %s\" % student)\n",
                    "            print(\"    below pass mark: %s\" % student)\n"
                    "        absent = [s for s, m in rows if m is None]\n"
                    "        if absent:\n            print(\"    absent: %s\" % \", \".join(absent))\n")],
                     "sample.csv": [("Bilal,Physics,49", "Bilal,Physics,AB")]}),
        commit("2026-08-15 10:30", "tests", write={"test_marks.py": '''
import unittest

from marks import average, below, mark


class MarksTest(unittest.TestCase):

    def test_absent_is_not_zero(self):
        self.assertIsNone(mark(" ab "))
        self.assertEqual(average([("a", 60.0), ("b", None)]), 60.0)

    def test_everyone_absent(self):
        self.assertEqual(average([("a", None)]), 0.0)

    def test_below(self):
        self.assertEqual(below([("a", 34.5), ("b", 35.0), ("c", None)]), ["a"])


if __name__ == "__main__":
    unittest.main()
'''}),
        commit("2026-08-15 10:52", "readme", write={"README.md": """
# marks-report

Averages per subject and students below the pass mark (35), from a CSV with the columns student, subject, marks.
`AB` means absent: not part of the average.

    python marks.py sample.csv
"""})],
}]

EXPECTED = {
    "about": "Copier. linkshelf is the finished project of a book chapter: one import, the credit removed 21 minutes "
             "later, then cosmetic commits. marks-report is her own.",
    "projects": {"linkshelf": {"truth": "copied"}, "marks-report": {"truth": "own"}},
    "claims": [{"contains": "over four months", "status": "contradicted"},
               {"contains": "absent students", "not": "contradicted"},
               {"contains": "12 unit tests", "not": "contradicted"}],
}
