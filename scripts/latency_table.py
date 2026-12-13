"""One row per harness run folder: valid, questions asked, how it ended, start time and the slowest call of each
method, limit violations, and from the system's own log (stderr.log) its peak RAM and the largest model call in
tokens (prompt+output). Arguments that are not run folders (the .log files next to them) are skipped.

    python scripts/latency_table.py runs/t4/*/
"""

import json
import os
import re
import sys

PEAK_RAM = re.compile(r"peak RAM (\d+) MB")
TOKENS = re.compile(r"tokens (\d+)\+(\d+)")


def from_log(d):
    """(peak RAM in MB, largest prompt tokens, largest output tokens) from the system's stderr, '-' if absent."""
    path = os.path.join(d, "stderr.log")
    if not os.path.isfile(path):
        return "-", "-", "-"
    with open(path, errors="replace") as f:
        text = f.read()
    ram = [int(x) for x in PEAK_RAM.findall(text)]
    tok = [(int(a), int(b)) for a, b in TOKENS.findall(text)]
    return (max(ram) if ram else "-", max(a for a, _ in tok) if tok else "-",
            max(b for _, b in tok) if tok else "-")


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
    mx = {k: m[k]["max_seconds"] for k in ("suggest", "asked", "record", "notes", "report", "rank") if k in m}
    ram, prompt, output = from_log(d)
    return "| %s | %s | %d | %s | %s | %s | %d | %s | %s | %s |" % (
        os.path.basename(os.path.normpath(d)), "yes" if v["valid"] else "NO", asked, ended,
        "%.1f" % lat["start_seconds"] if lat.get("start_seconds") is not None else "-",
        ", ".join("%s %.2f" % (k, s) for k, s in mx.items()), len(lat["violations"]), ram, prompt, output)


def main():
    print("| run | valid | asked | ended | start s | slowest call s | violations | peak RAM MB | most prompt tokens "
          "| most output tokens |")
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for d in sys.argv[1:]:
        if not os.path.isdir(d):
            continue
        try:
            print(row(d))
        except (OSError, ValueError, KeyError) as exc:
            print("| %s | could not read: %s |" % (d, exc))


if __name__ == "__main__":
    main()
