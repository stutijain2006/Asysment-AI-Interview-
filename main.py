"""Entry point for Docker / --cmd mode.

Reads one JSON request per line on stdin and writes one JSON reply per line.
stdout must carry replies only, so fd 1 is pointed at stderr right at the
start (llama.cpp and friends like to print), and replies go to a private
copy of the real stdout.
"""

import json
import os
import sys
import traceback

METHODS = ("start", "suggest", "asked", "record", "notes", "report", "rank")


def protect_stdout():
    real = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    return real


def main():
    out = protect_stdout()

    from interviewer import Interviewer
    system = Interviewer()

    for raw in sys.stdin.buffer:
        if not raw.strip():
            continue
        try:
            request = json.loads(raw.decode("utf-8"))
            method = request["method"]
            if method not in METHODS:
                raise ValueError("unknown method %r" % method)
            result = getattr(system, method)(**request["params"])
            reply = {"result": result if result is not None else {}}
        except Exception as exc:
            traceback.print_exc()
            reply = {"error": {"message": "%s: %s" % (type(exc).__name__, exc)}}
        out.write(json.dumps(reply).encode("ascii") + b"\n")
        out.flush()


if __name__ == "__main__":
    main()
