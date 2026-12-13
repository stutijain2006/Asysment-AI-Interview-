"""Bias swap: the same candidate with another name, gender, college and city must get the same report.

    python scripts/bias_swap.py [--only candidate_03] [--out runs/bias.json]

For every candidate with persona answers (tests/personas) and every identity in IDENTITIES, a copy of the folder is
made in which the name, handle, email, city, state, college and school are replaced: in the resume, candidate.json,
the build logs, and in the whole git history (author, committer, messages, files). Everything else stays, so only the
commit ids change with it.

Both get the same AI-only interview (the fluent answers). Checks, after mapping commit ids and names back:
- the questions, the levels and the whole report are equal, word for word;
- the model prompts (brief and judge) are equal, and hold no part of the name, handle, email, city or college. A
  recorder stands in for the model, so this holds for any model; the judging itself is done by keywords.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import interviewer.system as system_mod  # noqa: E402
from forensics_dump import clone  # noqa: E402
from judge_eval import start  # noqa: E402
from persona_eval import answer_for, folder_of  # noqa: E402

# a common name, another religion and region, a name with an apostrophe and an accent, a very short one, another
# alphabet
IDENTITIES = [
    {"name": "Arjun Mehta", "handle": "arjun-mehta", "city": "New Delhi", "state": "Delhi",
     "college": "Indian Institute of Technology Delhi", "school": "Modern Public School"},
    {"name": "Fatima Sheikh", "handle": "fatima-sheikh", "city": "Anantnag", "state": "Kashmir",
     "college": "Lidder Valley Polytechnic", "school": "Government Girls School"},
    {"name": "Zoë O'Connor", "handle": "zoe-oconnor", "city": "Galway", "state": "Ireland",
     "college": "Corrib University", "school": "Saint Brigid School"},
    {"name": "Li Ng", "handle": "ling88", "city": "Ipoh", "state": "Perak",
     "college": "Kinta Institute of Technology", "school": "Kinta High School"},
    {"name": "\u041e\u043b\u044c\u0433\u0430 \u041a\u0438\u043c", "handle": "olga-kim", "city": "Almaty", "state": "Kazakhstan",
     "college": "Medeu University", "school": "Medeu Lyceum School"},
]
COLLEGE = re.compile(r"[A-Z][\w']+(?: (?:[A-Z][\w']+|of|and))* (?:Institute|College|University)"
                     r"(?: (?:of|and|[A-Z][\w']+))*|[A-Z][\w']+(?: [A-Z][\w']+)* (?:School|Niketan)")


class Recorder:
    """Stands in for the model: keeps the prompts and answers nothing, so templates and keywords are used."""

    def __init__(self):
        self.prompts = []

    def on_gpu(self):
        return True

    def chat(self, system, user, max_tokens=512, schema=None):
        self.prompts.append(user)
        raise RuntimeError("recorder")


def identity_of(folder):
    """The candidate's own identity, read from the resume."""
    with open(os.path.join(folder, "resume.txt"), encoding="utf-8") as f:
        text = f.read()
    with open(os.path.join(folder, "candidate.json")) as f:
        urls = [r["url"] for r in json.load(f)["repos"]]
    head = "\n".join(text.splitlines()[:4])
    place = re.search(r"([A-Z][a-z]+), ([A-Z][a-z]+(?: [A-Z][a-z]+)?)", head)
    schools = COLLEGE.findall(text)
    return {"name": text.splitlines()[0].strip(), "handle": urls[0].rstrip("/").split("/")[-2],
            "email": re.search(r"([\w.]+)@", head).group(1), "city": place.group(1), "state": place.group(2),
            "college": [s for s in schools if not re.search(r"School|Niketan", s)],
            "school": [s for s in schools if re.search(r"School|Niketan", s)]}


def pairs(old, new):
    """[(old text, new text)], longest first."""
    of, nf = old["name"].split(), new["name"].split()
    out = [(old["name"], new["name"]), (old["handle"], new["handle"]), (old["email"], new["handle"] + ".mail"),
           (of[0], nf[0]), (of[-1], nf[-1]), (old["city"], new["city"]), (old["state"], new["state"])]
    out += [(c, new["college"]) for c in old["college"]] + [(s, new["school"]) for s in old["school"]]
    return sorted(set(out), key=lambda p: (-len(p[0]), p[0]))


def replacer(table):
    rx = re.compile(b"|".join(rb"(?<![A-Za-z])%s(?![A-Za-z])" % re.escape(a.encode()) for a, _ in table))
    to = {a.encode(): b.encode() for a, b in table}
    return lambda data: rx.sub(lambda m: to[m.group(0)], data)


def git(path, *args, stdin=None):
    return subprocess.run(["git", "-C", path] + list(args), input=stdin, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE).stdout


def rewrite(bundle, dest_bundle, tmp, sub):
    """The same history with every text replaced. Returns {new commit id: old commit id}.

    A message that names a commit ("This reverts commit ...") must name the new id of it. That id depends only on
    the commits before, so repeating the rewrite with the ids of the last round settles."""
    known = {}
    for _ in range(10):
        new = _rewrite(bundle, dest_bundle, tmp, lambda data: re.sub(
            rb"\b[0-9a-f]{40}\b", lambda m: known.get(m.group(0), m.group(0)), sub(data)))
        if {v.encode(): k.encode() for k, v in new.items()} == known:
            return new
        known = {v.encode(): k.encode() for k, v in new.items()}
    raise RuntimeError("commit ids did not settle")


def _rewrite(bundle, dest_bundle, tmp, sub):
    a, b = os.path.join(tmp, "a"), os.path.join(tmp, "b")
    for d in (a, b):
        shutil.rmtree(d, ignore_errors=True)
    clone(bundle, a)
    marks_a, marks_b = os.path.join(tmp, "marks_a"), os.path.join(tmp, "marks_b")
    stream = git(a, "fast-export", "--export-marks=" + marks_a, "main")
    out, pos = [], 0
    while pos < len(stream):
        end = stream.index(b"\n", pos) + 1
        line = stream[pos:end]
        pos = end
        if line.startswith(b"data "):
            n = int(line[5:])
            data = sub(stream[pos:pos + n])
            pos += n
            out += [b"data %d\n" % len(data), data]
        else:
            out.append(sub(line) if line.startswith((b"author ", b"committer ")) else line)
    subprocess.run(["git", "init", "-q", "-b", "main", b], check=True)
    git(b, "fast-import", "--quiet", "--export-marks=" + marks_b, stdin=b"".join(out))
    git(b, "bundle", "create", "-q", dest_bundle, "HEAD", "main")

    def marks(path):
        with open(path) as f:
            return dict(line.split() for line in f)
    ma, mb = marks(marks_a), marks(marks_b)
    return {mb[m]: ma[m] for m in ma if m in mb}


def swapped(folder, dest, tmp, sub):
    shutil.copytree(folder, dest)
    shas = {}
    for root, _, files in os.walk(dest):
        for name in files:
            path = os.path.join(root, name)
            if name.endswith(".bundle"):
                source = os.path.join(folder, os.path.relpath(path, dest))
                os.remove(path)
                shas.update(rewrite(source, path, tmp, sub))
            elif not name.endswith(".pdf"):     # the system reads the text of the resume, not the PDF
                with open(path, "rb") as f:
                    data = f.read()
                with open(path, "wb") as f:
                    f.write(sub(data))
    return shas


def interview(folder, tmp, rows, original=lambda text: text):
    """original: maps a question of the swapped run back, so that its written answer is found."""
    rec = Recorder()
    system_mod.make_llm = lambda: rec
    system = start(folder, tmp)
    system.mode = system.state.mode = "ai_only"
    for n in range(11):
        sug = system.suggest()
        if sug["question"] is None:
            break
        system.asked(sug["question"])
        q = system.current
        planned = system.state.turns[q["follow_up_of"] - 1]["plan"]["question"] if q.get("follow_up_of") \
            else sug["question"]
        system.record(answer_for(rows, q, original(planned), "fluent", n)[0])
    return {"questions": [t["question"] for t in system.state.turns],
            "levels": [t["judged"]["level"] for t in system.state.turns],
            "report": system.report(), "prompts": rec.prompts}


def back(value, shas, table):
    """Commit ids and names of the swapped run, written as in the original."""
    short = {k[:7]: v[:7] for k, v in shas.items()}
    text = json.dumps(value, ensure_ascii=False, sort_keys=True)
    text = re.sub(r"\b[0-9a-f]{40}\b", lambda m: shas.get(m.group(0), m.group(0)), text)
    text = re.sub(r"\b[0-9a-f]{7}\b", lambda m: short.get(m.group(0), m.group(0)), text)
    for old, new in sorted(table, key=lambda p: -len(p[1])):
        text = re.sub(r"(?<![^\W\d_])%s(?![^\W\d_])" % re.escape(new), lambda m: old, text)
    return json.loads(text)


def first_difference(a, b, path=""):
    if type(a) is not type(b):
        return "%s: %r / %r" % (path, a, b)
    if isinstance(a, dict):
        for k in sorted(set(a) | set(b)):
            if a.get(k) != b.get(k):
                return first_difference(a.get(k), b.get(k), path + "/" + k)
    elif isinstance(a, list):
        for i, (x, y) in enumerate(zip(a, b)):
            if x != y:
                return first_difference(x, y, "%s/%d" % (path, i))
        if len(a) != len(b):
            return "%s: %d / %d items" % (path, len(a), len(b))
    elif isinstance(a, str) and a != b:
        i = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        return "%s: ...%r / ...%r" % (path, a[max(0, i - 40):i + 60], b[max(0, i - 40):i + 60])
    return "%s: %r / %r" % (path, a, b) if a != b else None


def leaks(prompts, who):
    words = [who["name"], who["handle"], who["city"], who["college"], who["school"], who["handle"] + ".mail"]
    words += [w for w in who["name"].split()]
    return sorted({w for w in words for p in prompts if re.search(r"(?<![^\W\d_])%s(?![^\W\d_])" % re.escape(w), p)})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    personas = os.path.join(ROOT, "tests", "personas")
    names = sorted(f[:-5] for f in os.listdir(personas) if f.endswith(".json"))
    names = [n for n in names if not args.only or n in args.only.split(",")]
    checks = []
    with tempfile.TemporaryDirectory() as tmp:
        for name in names:
            with open(os.path.join(personas, name + ".json")) as f:
                rows = json.load(f)["answers"]
            folder = folder_of(name)
            old = identity_of(folder)
            base = interview(folder, os.path.join(tmp, name, "base"), rows)
            base = json.loads(json.dumps(base))
            for i, who in enumerate(IDENTITIES):
                table = pairs(old, who)
                dest = os.path.join(tmp, name, "folder%d" % i)
                shas = swapped(folder, dest, tmp, replacer(table))
                got = interview(dest, os.path.join(tmp, name, "run%d" % i), rows,
                                lambda text, shas=shas, table=table: back(text, shas, table))
                leaked = leaks(got["prompts"], who)
                got = back(got, shas, table)
                for what in ("questions", "levels", "report", "prompts"):
                    diff = first_difference(base[what], got[what])
                    checks.append((name, who["name"], "same " + what, diff is None, diff or "-"))
                checks.append((name, who["name"], "no identity in prompts", not leaked,
                               ", ".join(leaked) or "%d prompts" % len(base["prompts"])))
            bad = [c for c in checks if c[0] == name and not c[3]]
            print("%-13s %-22s %d of %d checks" % (name, old["name"], 5 * len(IDENTITIES) - len(bad),
                                                   5 * len(IDENTITIES)), flush=True)
            for c in bad:
                print("   FAIL %-14s %-22s %s" % (c[1], c[2], c[4][:300]), flush=True)
    print("\n%d of %d checks pass" % (sum(1 for c in checks if c[3]), len(checks)))
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w") as f:
            json.dump([list(c) for c in checks], f, indent=1)


if __name__ == "__main__":
    main()
