"""python -m web [--port 8000] [--docker-image submission [--gpus]] [--candidates DIR] : the interview in a browser.

A page for this computer only (127.0.0.1), standard library only. It is not part of the submission: the Docker image
holds neither this folder nor the harness, and the judged interface stays main.py. See doc/web.md.
"""

import argparse
import atexit
import json
import os
import re
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from harness.candidate import read_candidate  # noqa: E402
from harness.errors import UsageError  # noqa: E402
from interviewer import jd  # noqa: E402
from web import evidence, live  # noqa: E402

STATIC = os.path.join(ROOT, "web", "static")
PAGES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
         "/style.css": ("style.css", "text/css")}
SHARED_JOB = os.path.join(ROOT, "ranking", "job_description.md")
MODES = ("copilot", "ai_only")
WHO = ("fluent", "nervous", "assisted")
MAX_BODY = 200000
MAX_LISTED = 20
ID = re.compile(r"[A-Za-z0-9][\w.-]*(/[A-Za-z0-9][\w.-]*)?")


class App:

    def __init__(self, maker, folders):
        self.maker = maker
        self.folders = folders
        self.interviews = {}
        self.rankings = {}
        self.searches = {}
        self.lock = threading.Lock()

    # -- what there is --

    def candidates(self):
        out = []
        for group, folder in self.folders:
            for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
                path = os.path.join(folder, name)
                if not os.path.isfile(os.path.join(path, "candidate.json")):
                    continue
                chosen, problems = read_candidate(path)
                job = jd.parse(self.text(os.path.join(path, "job_description.md")))
                out.append({"id": name, "group": group, "job": job["title"], "problems": problems,
                            "repos": [r["name"] for r in chosen.repos] if chosen else [],
                            "written": bool(live.written(chosen.id)) if chosen else False, "path": path})
        return out

    @staticmethod
    def text(path):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                return f.read()
        except OSError:
            return ""

    def run_dir(self, run_id):
        """The folder of a run below runs/, or None. Ids come from the browser."""
        if not isinstance(run_id, str) or not ID.fullmatch(run_id):
            return None
        path = os.path.join(live.RUNS, *run_id.split("/"))
        real = os.path.realpath(path)
        if not real.startswith(os.path.realpath(live.RUNS) + os.sep) or not os.path.isdir(path):
            return None
        return path

    def runs(self):
        """Finished interviews with a report, newest first: those from here and from `python -m harness run`."""
        found = []
        for base in ("", "web"):
            folder = os.path.join(live.RUNS, base)
            for name in os.listdir(folder) if os.path.isdir(folder) else []:
                report = os.path.join(folder, name, "report.json")
                if os.path.isfile(report) and os.path.isfile(os.path.join(folder, name, "transcript.json")):
                    found.append((os.path.getmtime(report), (base + "/" if base else "") + name))
        out = []
        for when, run_id in sorted(found, reverse=True)[:MAX_LISTED]:
            path = self.run_dir(run_id)
            t, r = (live.read_json(path, "transcript.json"), live.read_json(path, "report.json")) if path else (0, 0)
            if not isinstance(t, dict) or not isinstance(r, dict):
                continue
            out.append({"id": run_id, "candidate": t.get("candidate"), "mode": t.get("interview_mode"), "when": when,
                        "verdict": r.get("verdict"), "asked": sum(c["method"] == "record" for c in t["calls"]),
                        "job": jd.parse(self.text(os.path.join(path, "data", "job_description.md")))["title"],
                        "job_key": hash(self.text(os.path.join(path, "data", "job_description.md")))})
        return out

    def home(self):
        with self.lock:
            now = [i for i in self.interviews.values() if i.state["live"]]
        return {"candidates": [{k: v for k, v in c.items() if k != "path"} for c in self.candidates()],
                "runs": self.runs(), "system": self.maker[2],
                "shared_job": jd.parse(self.text(SHARED_JOB))["title"] if os.path.isfile(SHARED_JOB) else None,
                "live": [{"id": i.id, "candidate": i.state["candidate"], "mode": i.state["mode"],
                          "turns": len(i.state["turns"])} for i in now]}

    # -- interviews --

    def begin(self, body):
        chosen = next((c for c in self.candidates() if c["id"] == body.get("candidate")
                       and c["group"] == body.get("group", c["group"])), None)
        if chosen is None:
            raise live.Refused("There is no such candidate.")
        if body.get("mode") not in MODES:
            raise live.Refused("Choose copilot or AI-only mode.")
        auto = body.get("auto") or None
        if auto is not None and auto not in WHO:
            raise live.Refused("There are no written answers of that kind.")
        one = live.Interview(self.maker, chosen["path"], body["mode"],
                             SHARED_JOB if body.get("job") == "shared" else None, auto)
        with self.lock:
            self.interviews[one.id] = one
        one.start()
        return {"id": one.id}

    def interview(self, run_id):
        with self.lock:
            return self.interviews.get(run_id)

    def state(self, run_id):
        one = self.interview(run_id)
        if one is not None:
            return one.snapshot()
        path = self.run_dir(run_id)
        return live.finished(run_id, path) if path else None

    def evidence(self, body):
        path, state = self.run_dir(body.get("run")), self.state(body.get("run"))
        e = body.get("evidence")
        if not path or not state or not isinstance(e, dict):
            return None
        return evidence.show(path, e, state["turns"])

    def rank(self, body):
        ids = body.get("runs") if isinstance(body.get("runs"), list) else []
        folders = [self.run_dir(i) for i in ids]
        if len(folders) < 2 or None in folders:
            raise live.Refused("Choose at least two finished interviews.")
        out = live.rank(self.maker, folders)
        self.rankings[out["id"]] = out
        return out

    def ranking(self, run_id):
        return self.rankings.get(run_id)

    # -- the bonus: a job description checked, then candidates searched on GitHub (the only part that goes online) --

    def check_job(self, body):
        from scout import advice, jdcheck
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            raise live.Refused("Paste a job description first.")
        out = jdcheck.check(text)
        reply = {k: out[k] for k in ("title", "status", "reasons", "must", "nice", "not_checkable")}
        if out["status"] == "refused":
            reply["advice"] = advice.advise(text, out)
        return reply

    def search(self, body):
        req = self.check_job(body)
        if req["status"] == "refused":
            raise live.Refused("This job description is too vague to search with.")
        with self.lock:
            if any(s["proc"].poll() is None for s in self.searches.values()):
                raise live.Refused("A search is already running.")
            folder = live.new_folder("search")
            with open(os.path.join(folder, "job.md"), "w", encoding="utf-8") as f:
                f.write(body["text"])
            with open(os.path.join(folder, "log.txt"), "wb") as log:
                proc = subprocess.Popen([sys.executable, "-m", "scout", "--jd", os.path.join(folder, "job.md"),
                                         "--out", os.path.join(folder, "out")], cwd=ROOT, stdin=subprocess.DEVNULL,
                                        stdout=subprocess.DEVNULL, stderr=log)
            key = os.path.basename(folder)
            self.searches[key] = {"proc": proc, "folder": folder, "since": time.time()}
        return {"id": key}

    def search_state(self, key):
        s = self.searches.get(key)
        if s is None:
            return None
        code = s["proc"].poll()
        lines = [x for x in self.text(os.path.join(s["folder"], "log.txt")).splitlines() if x.strip()]
        return {"running": code is None, "exit_code": code, "log": lines[-8:],
                "seconds": round(time.time() - s["since"]),
                "result": live.read_json(s["folder"], "out", "shortlist.json") if code is not None else None}

    def close(self):
        for one in list(self.interviews.values()):
            if one.state["live"]:
                one.close()
        for s in self.searches.values():
            if s["proc"].poll() is None:
                s["proc"].terminate()


class Handler(BaseHTTPRequestHandler):
    app = None
    hosts = ()
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def send(self, code, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        # candidate files are shown as text only; this also stops anything else from loading or framing the page
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; "
                                                    "base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def local(self):
        """Only this page may talk to the server: another site in the same browser could send requests to it too."""
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in self.hosts and (
            origin is None or origin in ["http://" + h for h in self.hosts])

    def do_GET(self):
        if not self.local():
            return self.send(403, {"error": "Open this page as http://%s" % self.hosts[0]})
        path = self.path.split("?", 1)[0]
        if path in PAGES:
            name, kind = PAGES[path]
            with open(os.path.join(STATIC, name), "rb") as f:
                return self.send(200, f.read(), kind)
        for prefix, get in (("/api/interview/", self.app.state), ("/api/ranking/", self.app.ranking),
                            ("/api/search/", self.app.search_state)):
            if path.startswith(prefix):
                return self.reply(lambda: get(path[len(prefix):]))
        if path == "/api/home":
            return self.reply(self.app.home)
        self.send(404, {"error": "Not found."})

    def do_POST(self):
        if not self.local() or (self.headers.get("Content-Type") or "").split(";")[0] != "application/json":
            self.close_connection = True
            return self.send(403, {"error": "Not allowed."})
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = -1
        if not 0 <= size <= MAX_BODY:
            self.close_connection = True
            return self.send(413, {"error": "That is too long."})
        try:
            body = json.loads(self.rfile.read(size) or b"{}")
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return self.send(400, {"error": "The request is not valid."})
        app = self.app

        def step(do):
            one = app.interview(body.get("id"))
            if one is None:
                raise live.Refused("That interview is not running.")
            return do(one) or {}
        todo = {
            "/api/begin": lambda: app.begin(body),
            "/api/ask": lambda: step(lambda i: i.ask(body.get("question"))),
            "/api/answer": lambda: step(lambda i: i.answer(body.get("answer"))),
            "/api/end": lambda: step(lambda i: i.end()),
            "/api/stop": lambda: step(lambda i: i.close()),
            "/api/example": lambda: step(lambda i: {"answer": i.example(
                body.get("who") if body.get("who") in WHO else WHO[0])}),
            "/api/evidence": lambda: app.evidence(body),
            "/api/rank": lambda: app.rank(body),
            "/api/job": lambda: app.check_job(body),
            "/api/search": lambda: app.search(body),
        }.get(self.path)
        if todo is None:
            return self.send(404, {"error": "Not found."})
        self.reply(todo)

    def reply(self, do):
        try:
            out = do()
        except (live.Refused, UsageError) as exc:
            return self.send(409, {"error": str(exc)})
        except Exception as exc:
            sys.stderr.write("web: %s: %s\n" % (type(exc).__name__, exc))
            return self.send(500, {"error": "%s: %s" % (type(exc).__name__, exc)})
        self.send(200, out) if out is not None else self.send(404, {"error": "Not found."})


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        """A page that was closed or reloaded while it was being answered is not an error worth a traceback."""
        if not isinstance(sys.exc_info()[1], ConnectionError):
            super().handle_error(request, client_address)


def make_server(port, maker, folders):
    app = App(maker, folders)
    handler = type("Bound", (Handler,), {"app": app})
    server = Server(("127.0.0.1", port), handler)
    handler.hosts = tuple("%s:%d" % (h, server.server_address[1]) for h in ("localhost", "127.0.0.1"))
    return server, app


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m web")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--docker-image", help="interview with this image instead of main.py, e.g. submission")
    ap.add_argument("--gpus", action="store_true", help="pass --gpus all to docker (with --docker-image)")
    ap.add_argument("--candidates", action="append", default=[], metavar="DIR",
                    help="another folder of candidate folders to list")
    args = ap.parse_args(argv)
    folders = [("Sample candidates", os.path.join(ROOT, "candidates")),
               ("Our test candidates", os.path.join(ROOT, "tests", "candidates"))]
    folders += [(os.path.basename(os.path.abspath(d)), os.path.abspath(d)) for d in args.candidates]
    try:
        server, app = make_server(args.port, live.system_maker(args.docker_image, args.gpus), folders)
    except UsageError as exc:
        sys.exit("web: %s" % exc)
    except OSError as exc:
        sys.exit("web: port %d cannot be used (%s). Try --port 8001." % (args.port, exc))
    atexit.register(app.close)
    print("Open http://localhost:%d  (Ctrl+C stops it)" % server.server_address[1], flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
