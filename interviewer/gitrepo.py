"""Read-only access to one candidate repository through the git CLI.

Every call goes through run(), which:
- ignores the user and system git config (no pager, aliases or hooks from outside),
- passes safe.directory=* because the /data mount belongs to another user,
- never runs external diff or textconv programs,
- never applies .mailmap: a repo could ship one that renames other people's
  commits to the candidate.

Output is parsed from NUL separated or size prefixed formats only, so odd file
names and commit messages cannot break the parsing.
"""

import os
import re
import subprocess
from datetime import datetime, timedelta, timezone

TIMEOUT = 120          # seconds for one git command
MAX_READ = 1 << 20     # files above 1 MiB are not read (still listed, with their size)


class GitError(RuntimeError):
    pass


def _env():
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env["GIT_CONFIG_GLOBAL"] = os.devnull
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["LC_ALL"] = "C"
    return env


def run(path, args, stdin=None, ok=(0,)):
    """Run one git command, return stdout. Exit codes outside ok raise GitError.

    core.excludesFile is emptied so only the repo's own .gitignore files count
    (the default ~/.config/git/ignore would otherwise be read).
    """
    cmd = ["git", "-c", "safe.directory=*", "-c", "core.excludesFile=" + os.devnull,
           "-C", path] + list(args)
    try:
        done = subprocess.run(
            cmd,
            input=stdin,
            stdin=subprocess.DEVNULL if stdin is None else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=_env(),
            timeout=TIMEOUT,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise GitError("git %s: %s" % (args[0], exc))
    if done.returncode not in ok:
        # no path in the message, replies must not contain the /data paths
        raise GitError("git %s exited with %d: %s"
                       % (args[0], done.returncode, done.stderr.decode("utf-8", "replace").strip()[:300]))
    return done.stdout


def head(path):
    return run(path, ["rev-parse", "--verify", "HEAD"]).decode("ascii").strip()


# ---- objects ----

def read_objects(path, shas):
    """Raw content of many objects with one cat-file process. Returns {sha: bytes}."""
    if not shas:
        return {}
    out = run(path, ["cat-file", "--batch"], stdin=("\n".join(shas) + "\n").encode("ascii"))
    objects = {}
    pos = 0
    while pos < len(out):
        end = out.index(b"\n", pos)
        header = out[pos:end].split(b" ")
        pos = end + 1
        if len(header) != 3:        # "<sha> missing"
            continue
        size = int(header[2])
        objects[header[0].decode("ascii")] = out[pos:pos + size]
        pos += size + 1             # contents are followed by a newline
    return objects


def read_revs(path, revs):
    """Content of "<commit>:<file>" style revisions, in order. None where it does not exist."""
    wanted = [r for r in revs if "\n" not in r]
    if not wanted:
        return [None] * len(revs)
    out = run(path, ["cat-file", "--batch"], stdin=("\n".join(wanted) + "\n").encode("utf-8"))
    found = []
    pos = 0
    for _ in wanted:
        end = out.index(b"\n", pos)
        header = out[pos:end]
        pos = end + 1
        parts = header.rsplit(b" ", 2)
        if len(parts) == 3 and parts[1] == b"blob" and parts[2].isdigit():
            size = int(parts[2])
            found.append(out[pos:pos + size])
            pos += size + 1
        else:                       # "<rev> missing", or not a blob
            found.append(None)
    it = iter(found)
    return [None if "\n" in r else next(it) for r in revs]


def blame_commits(path, file, start, end):
    """Full hashes of the commits that last changed lines start..end of a file at HEAD."""
    out = run(path, ["blame", "--porcelain", "-L", "%d,%d" % (start, end), "HEAD", "--", file])
    shas = []
    for line in out.decode("utf-8", "replace").split("\n"):
        m = re.match(r"^([0-9a-f]{64}|[0-9a-f]{40}) \d+ \d+", line)
        if m and m.group(1) not in shas:
            shas.append(m.group(1))
    return sorted(shas)


def blame_lines(path, file):
    """The commit that last changed each line of a file at HEAD: [sha, ...], index 0 = line 1.

    Whitespace-only changes are not counted (-w), so reindenting code does not
    move it to another author.
    """
    out = run(path, ["blame", "--porcelain", "-w", "HEAD", "--", file])
    owners = {}
    for line in out.decode("utf-8", "replace").split("\n"):
        m = re.match(r"^([0-9a-f]{64}|[0-9a-f]{40}) \d+ (\d+)", line)
        if m:
            owners[int(m.group(2))] = m.group(1)
    return [owners.get(i) for i in range(1, max(owners, default=0) + 1)]


def text_lines(data):
    """Blob bytes -> list of lines (no line ends). None stays None."""
    if data is None:
        return None
    return data.decode("utf-8", "replace").splitlines()


# ---- commits ----

_IDENT = re.compile(rb"^(.*?) ?<([^<>]*)> (-?\d+) ([+-]\d{4})$")


def iso_time(ts, tz):
    """Unix time + git offset like +0530 -> ISO 8601 in the committer's own zone."""
    try:
        minutes = int(tz[1:3]) * 60 + int(tz[3:5])
        zone = timezone(timedelta(minutes=-minutes if tz[0] == "-" else minutes))
    except (ValueError, IndexError):
        zone = timezone.utc
    return datetime.fromtimestamp(ts, zone).isoformat()


def _ident(raw):
    m = _IDENT.match(raw)
    if not m:
        return {"name": raw.decode("utf-8", "replace"), "email": "", "time": 0, "tz": "+0000"}
    return {
        "name": m.group(1).decode("utf-8", "replace").strip(),
        "email": m.group(2).decode("utf-8", "replace").strip(),
        "time": int(m.group(3)),
        "tz": m.group(4).decode("ascii"),
    }


def parse_commit(sha, raw):
    header, _, message = raw.partition(b"\n\n")
    parents, author, committer = [], None, None
    for line in header.split(b"\n"):
        if line.startswith(b" "):   # continuation of a multi-line header (gpgsig, mergetag)
            continue
        key, _, value = line.partition(b" ")
        if key == b"parent":
            parents.append(value.decode("ascii"))
        elif key == b"author":
            author = _ident(value)
        elif key == b"committer":
            committer = _ident(value)
    empty = {"name": "", "email": "", "time": 0, "tz": "+0000"}
    author = author or empty
    committer = committer or author

    text = message.decode("utf-8", "replace").strip("\n")
    # like git's %s: the first paragraph joined into one line
    first, _, body = text.partition("\n\n")
    subject = " ".join(line.strip() for line in first.splitlines()).strip()
    return {
        "commit": sha,
        "parents": parents,
        "author": author,
        "committer": committer,
        "subject": subject,
        "body": body.strip(),
    }


def commits(path):
    """All commits reachable from HEAD, oldest first (topological, so parents come first)."""
    shas = run(path, ["rev-list", "--reverse", "--topo-order", "HEAD"]).decode("ascii").split()
    raw = read_objects(path, shas)
    return [parse_commit(sha, raw[sha]) for sha in shas if sha in raw]


def numstat(path):
    """Lines added and deleted per file for every non-merge commit.

    Returns {sha: [(added, deleted, path), ...]}. added/deleted are None for
    binary files. Renames are detected, so a moved file only counts its edits.
    """
    out = run(path, ["log", "--no-color", "--no-ext-diff", "--no-textconv", "--no-use-mailmap",
                     "-M", "--numstat", "-z", "--format=%x1e%H", "HEAD"])
    result = {}
    current = None
    tokens = out.decode("utf-8", "replace").split("\0")
    i = 0
    while i < len(tokens):
        tok = tokens[i].lstrip("\n")
        i += 1
        if tok.startswith("\x1e") and len(tok) >= 41:
            current = tok[1:].strip()       # 40 hex digits, or 64 in a SHA-256 repository
            result[current] = []
            continue
        if current is None or not tok:
            continue
        parts = tok.split("\t", 2)
        if len(parts) != 3:
            continue
        added, deleted, name = parts
        if name == "" and i + 1 < len(tokens):
            # rename: the old and new names are the next two tokens
            name = tokens[i + 1]
            i += 2
        result[current].append((
            None if added == "-" else int(added),
            None if deleted == "-" else int(deleted),
            name,
        ))
    return result


# ---- files at HEAD ----

def tree_files(path):
    """Regular files at HEAD: [{path, size, binary, lines}], sorted by path.

    lines is None for binary files and files above MAX_READ.
    Symlinks and submodules are skipped, nothing outside the repo is read.
    """
    out = run(path, ["ls-tree", "-r", "-z", "--long", "--full-tree", "HEAD"])
    entries = []
    for item in out.split(b"\0"):
        if not item:
            continue
        meta, _, name = item.partition(b"\t")
        mode, kind, sha, size = meta.split()
        if kind != b"blob" or mode not in (b"100644", b"100755"):
            continue
        entries.append((name.decode("utf-8", "replace"), sha.decode("ascii"), int(size)))
    entries.sort()

    small = sorted({sha for _, sha, size in entries if size <= MAX_READ})
    blobs = read_objects(path, small)

    files = []
    for name, sha, size in entries:
        data = blobs.get(sha)
        binary = data is not None and b"\0" in data[:8000]   # same test git uses
        if data is None or binary:
            lines = None
        else:
            lines = data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)
        files.append({"path": name, "size": size, "binary": binary, "lines": lines})
    return files


# ---- lookups for the build analyser ----

def check_ignore(path, paths):
    """Which of these paths the repo's .gitignore files exclude.

    Returns {path: {"source", "line", "pattern"}} for the ignored ones. Paths do
    not have to exist. Rules from .git/info/exclude are left out: that file is
    local to the machine that cloned the repo, the candidate did not ship it.
    """
    wanted = [p for p in paths if p and "\0" not in p and "\n" not in p]
    if not wanted:
        return {}
    out = run(path, ["check-ignore", "--no-index", "-v", "-z", "--stdin"],
              stdin=("\0".join(wanted) + "\0").encode("utf-8"), ok=(0, 1))
    parts = out.decode("utf-8", "replace").split("\0")
    found = {}
    for i in range(0, len(parts) - 3, 4):
        source, line, pattern, name = parts[i:i + 4]
        if not source or source.startswith(".git/") or "/.git/" in source:
            continue
        if not pattern.startswith("!"):         # "!x" is a re-include, so not ignored
            found[name] = {"source": source, "line": int(line), "pattern": pattern}
    return found


def grep_head(path, text, limit=20):
    """Lines at HEAD containing text (fixed string): [(file, line, content)], sorted."""
    if not text or "\n" in text:
        return []
    out = run(path, ["grep", "-n", "-z", "-I", "-F", "-e", text, "HEAD"], ok=(0, 1))
    hits = []
    for row in out.decode("utf-8", "replace").split("\n"):
        parts = row.split("\0")
        if len(parts) < 3 or not parts[1].isdigit():
            continue
        name = parts[0][len("HEAD:"):] if parts[0].startswith("HEAD:") else parts[0]
        hits.append((name, int(parts[1]), "\0".join(parts[2:])))
    hits.sort()
    return hits[:limit]


def first_mention(path, text):
    """Oldest commit whose diff adds or removes the string (git log -S), or None."""
    if not text or "\n" in text:
        return None
    out = run(path, ["log", "--reverse", "--no-ext-diff", "--no-textconv", "--format=%H",
                     "-S", text, "HEAD"])
    shas = out.decode("ascii", "replace").split()
    return shas[0] if shas else None


def file_events(path):
    """Every add and delete of a file in the history: {path: [(sha, "A"|"D")]}, oldest first."""
    out = run(path, ["log", "--reverse", "--no-renames", "--format=%x1e%H", "--name-status",
                     "-z", "--diff-filter=AD", "HEAD"])
    events = {}
    sha = None
    tokens = out.decode("utf-8", "replace").split("\0")
    i = 0
    while i < len(tokens):
        tok = tokens[i].lstrip("\n")
        i += 1
        if tok.startswith("\x1e"):
            sha = tok[1:41]
            continue
        if sha and tok in ("A", "D") and i < len(tokens):
            events.setdefault(tokens[i], []).append((sha, tok))
            i += 1
    return events
