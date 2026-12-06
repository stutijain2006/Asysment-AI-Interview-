"""Git forensics for one repository: who wrote what, when, and how.

Pure Python over the git CLI, no LLM. The output is a plain dict (saved as
JSON) where every fact that points at history carries the full commit hash, so
it can be cited as {"type": "commit", "repo": ..., "commit": ...}.

Lists are sorted with fixed keys and nothing depends on the current time, so
the same repo always gives the same output.
"""

from statistics import median

from . import attribution, gitrepo, injection, late
from .heuristics import (BULK_MIN_LINES, BULK_MIN_SHARE, COMMITTED_LATE_DAYS,
                         FIX_SUBJECT, REVERT_BODY, REVERT_SUBJECT, is_generated)

DAY = 86400

LANGUAGES = {
    ".py": "Python", ".js": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript",
    ".jsx": "JavaScript", ".ts": "TypeScript", ".tsx": "TypeScript", ".java": "Java",
    ".kt": "Kotlin", ".c": "C", ".h": "C/C++ header", ".cc": "C++", ".cpp": "C++",
    ".cxx": "C++", ".hpp": "C++", ".hh": "C++", ".go": "Go", ".rs": "Rust", ".rb": "Ruby",
    ".php": "PHP", ".cs": "C#", ".swift": "Swift", ".scala": "Scala", ".sh": "Shell",
    ".sql": "SQL", ".html": "HTML", ".css": "CSS", ".scss": "CSS", ".md": "Markdown",
    ".json": "JSON", ".yml": "YAML", ".yaml": "YAML", ".toml": "TOML",
}
SPECIAL_FILES = {"Makefile": "Makefile", "Dockerfile": "Dockerfile", "CMakeLists.txt": "CMake"}


def language(path):
    name = path.rsplit("/", 1)[-1]
    if name in SPECIAL_FILES:
        return SPECIAL_FILES[name]
    dot = name.rfind(".")
    return LANGUAGES.get(name[dot:].lower(), "Other") if dot > 0 else "Other"


# ---- authors ----

def _norm_name(name):
    return " ".join(name.lower().split())


def group_identities(commits):
    """Merge author identities that share an email or a name.

    Returns {(name, email): author_id}. Ids are a1, a2, ... in order of first
    commit. Same name or same email = same person; this joins a laptop and a
    university email of one student. Known limit: two different people with
    exactly the same name are joined too.
    """
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    idents = []
    for c in commits:
        a = c["author"]
        key = (a["name"], a["email"])
        if key in idents:
            continue
        idents.append(key)
        nodes = [("n", _norm_name(a["name"]))] if a["name"].strip() else []
        if a["email"]:
            nodes.append(("e", a["email"].lower()))
        if not nodes:
            nodes = [("anon", "")]
        for node in nodes[1:]:
            union(nodes[0], node)
        find(nodes[0])

    ids, result = {}, {}
    for name, email in idents:          # idents are in first-commit order
        node = ("n", _norm_name(name)) if name.strip() else (("e", email.lower()) if email else ("anon", ""))
        root = find(node)
        if root not in ids:
            ids[root] = "a%d" % (len(ids) + 1)
        result[(name, email)] = ids[root]
    return result


# ---- main ----

def _count(files):
    """(added, deleted, generated_added, binary_files) for one commit's numstat."""
    added = deleted = generated = binary = 0
    for a, d, path in files:
        if a is None:
            binary += 1
        elif is_generated(path):
            generated += a
        else:
            added += a
            deleted += d
    return added, deleted, generated, binary


def analyse(path, name):
    commits = gitrepo.commits(path)
    stats = gitrepo.numstat(path)
    files = gitrepo.tree_files(path)
    ids = group_identities(commits)
    by_sha = {c["commit"]: c for c in commits}

    # ---- per commit ----
    rows = []
    for c in commits:
        a, cm = c["author"], c["committer"]
        added, deleted, generated, binary = _count(stats.get(c["commit"], []))
        rows.append({
            "commit": c["commit"],
            "author": ids[(a["name"], a["email"])],
            "time": gitrepo.iso_time(a["time"], a["tz"]),
            "committed": gitrepo.iso_time(cm["time"], cm["tz"]),
            "merge": len(c["parents"]) > 1,
            "subject": c["subject"],
            "added": added,
            "deleted": deleted,
            "generated_added": generated,
            "binary_files": binary,
            "files": len(stats.get(c["commit"], [])),
        })
    work = [r for r in rows if not r["merge"]]
    total_added = sum(r["added"] for r in work)

    # ---- authors ----
    authors = {}
    for c, r in zip(commits, rows):
        info = authors.setdefault(r["author"], {
            "id": r["author"], "names": [], "emails": [], "commits": 0, "merges": 0,
            "added": 0, "deleted": 0, "first": None, "last": None, "_days": set(),
            "_first": None, "_last": None,
        })
        a = c["author"]
        if a["name"] not in info["names"]:
            info["names"].append(a["name"])
        if a["email"] and a["email"] not in info["emails"]:
            info["emails"].append(a["email"])
        if r["merge"]:
            info["merges"] += 1
            continue
        info["commits"] += 1
        info["added"] += r["added"]
        info["deleted"] += r["deleted"]
        # compare unix times, ISO strings with different offsets do not sort by time
        t = a["time"]
        if info["_first"] is None or t < info["_first"]:
            info["_first"], info["first"] = t, r["time"]
        if info["_last"] is None or t >= info["_last"]:
            info["_last"], info["last"] = t, r["time"]
        info["_days"].add(r["time"][:10])
    for info in authors.values():
        info["active_days"] = len(info.pop("_days"))
        del info["_first"], info["_last"]
        info["share_commits"] = round(info["commits"] / len(work), 3) if work else 0.0
        info["share_added"] = round(info["added"] / total_added, 3) if total_added else 0.0
    author_list = sorted(authors.values(), key=lambda x: (-x["added"], -x["commits"], x["id"]))

    # ---- timing (author dates, in commit order) ----
    times = sorted(c["author"]["time"] for c in commits)
    by_time = sorted(range(len(rows)), key=lambda i: commits[i]["author"]["time"])  # stable
    first = rows[by_time[0]] if rows else None
    last = rows[by_time[-1]] if rows else None
    gaps = [b - a for a, b in zip(times, times[1:])]
    out_of_order = []      # author date earlier than a parent's: backdated or rebased
    committed_late = []
    for c in commits:
        t = c["author"]["time"]
        if any(p in by_sha and by_sha[p]["author"]["time"] > t for p in c["parents"]):
            out_of_order.append(c["commit"])
        if c["committer"]["time"] - t > COMMITTED_LATE_DAYS * DAY:
            committed_late.append(c["commit"])
    timing = {
        "first": first and first["time"],
        "last": last and last["time"],
        "span_days": round((times[-1] - times[0]) / DAY, 2) if times else 0.0,
        "active_days": len({r["time"][:10] for r in rows}),
        "longest_gap_days": round(max(gaps) / DAY, 2) if gaps else 0.0,
        "median_gap_hours": round(median(gaps) / 3600, 1) if gaps else 0.0,
        "out_of_order": out_of_order,
        "committed_late": committed_late,
    }

    # ---- bulk ----
    def share(r):
        return round(r["added"] / total_added, 3) if total_added else 0.0

    largest = max(work, key=lambda r: r["added"]) if work else None   # max keeps the first on ties
    bulk = {
        "total_added": total_added,
        "median_added_per_commit": median(r["added"] for r in work) if work else 0,
        "largest_commit": largest and {"commit": largest["commit"], "added": largest["added"],
                                       "share": share(largest)},
        "first_commit": {"commit": work[0]["commit"], "added": work[0]["added"],
                         "share": share(work[0])} if work else None,
        "bulk_commits": [
            {"commit": r["commit"], "author": r["author"], "added": r["added"], "share": share(r)}
            for r in work
            if r["added"] >= BULK_MIN_LINES and share(r) >= BULK_MIN_SHARE
        ],
    }

    # ---- reverts and fixes ----
    reverts, fixes = [], []
    for c in commits:
        m = REVERT_BODY.search(c["body"])
        if REVERT_SUBJECT.match(c["subject"]) or m:
            target = None
            if m:
                found = [s for s in by_sha if s.startswith(m.group(1))]
                target = found[0] if len(found) == 1 else None
            reverts.append({
                "commit": c["commit"],
                "subject": c["subject"],
                "reverts": target,
                "reverted_subject": by_sha[target]["subject"] if target else None,
            })
        elif FIX_SUBJECT.search(c["subject"]):
            fixes.append({"commit": c["commit"], "subject": c["subject"]})

    # ---- files at HEAD ----
    langs = {}
    for f in files:
        if f["lines"] is not None and not is_generated(f["path"]):
            lang = language(f["path"])
            langs[lang] = langs.get(lang, 0) + f["lines"]

    return {
        "repo": name,
        "head": gitrepo.head(path),
        "commit_count": len(commits),
        "merge_count": len(commits) - len(work),
        "author_count": len(author_list),
        "authors": author_list,
        "timing": timing,
        "bulk": bulk,
        "reverts": reverts,
        "fixes": fixes,
        "files": {
            "count": len(files),
            "lines": sum(f["lines"] or 0 for f in files),
            "languages": dict(sorted(langs.items(), key=lambda kv: (-kv[1], kv[0]))),
            "list": files,
        },
        "attribution": {
            "removed": attribution.scan_history(path, commits, stats, ids),
            "license_holders": attribution.license_holders(path, files, commits),
        },
        "late": late.scan(path, commits, stats),
        "injection": injection.scan_repo(path, files, commits),
        "commits": rows,
    }
