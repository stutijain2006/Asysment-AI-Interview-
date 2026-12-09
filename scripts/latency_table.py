"""One row per harness run folder: valid, questions asked, how it ended, start time and the slowest call of each
method, and limit violations.

    python scripts/latency_table.py runs/t4/*/
"""

import json
import os
import sys


def row(d):
    def load(name):
        with open(os.path.join(d, name)) as f:
            return json.load(f)
    v, lat, t = load("validation.json"), load("latency.json"), load("transcript.json")
    calls = t["calls"] if isinstance(t, dict) and "calls" in t else t
    asked = sum(1 for c in calls if c.get("method") == "asked")
    sug = [c for c in calls if c.get("method") == "suggest"]
    ended = "null question" if sug and (sug[-1].get("result") or {}).get("question") is None else "turn limit/script"
    m = lat["methods"]
    mx = {k: m[k]["max_seconds"] for k in ("suggest", "asked", "record", "notes", "report") if k in m}
    return "| %s | %s | %d | %s | %.1f | %s | %d |" % (
        os.path.basename(os.path.normpath(d)), "yes" if v["valid"] else "NO", asked, ended, lat["start_seconds"],
        ", ".join("%s %.2f" % (k, s) for k, s in mx.items()), len(lat["violations"]))


def main():
    print("| run | valid | asked | ended | start s | slowest call s | violations |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    for d in sys.argv[1:]:
        try:
            print(row(d))
        except (OSError, ValueError, KeyError) as exc:
            print("| %s | could not read: %s |" % (d, exc))


if __name__ == "__main__":
    main()
