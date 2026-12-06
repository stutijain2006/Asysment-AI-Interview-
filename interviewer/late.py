"""Late commits: a small tail of commits after a long pause at the end of history.

Each late commit is checked for being cosmetic: it changes only docs, or only
comments and docstrings in code (the code itself is the same once those are
stripped). Comments added months later are where injected text usually sits,
and they say nothing about who wrote the code.
"""

import ast
import os
import re

from . import gitrepo
from .heuristics import DOC_FILE, LATE_GAP_DAYS, LATE_TAIL_MAX_SHARE

DAY = 86400

DOC_EXT = {".md", ".txt", ".rst", ".adoc"}
C_LIKE = {".c", ".h", ".cc", ".cpp", ".cxx", ".hpp", ".hh", ".java", ".js", ".mjs", ".cjs",
          ".jsx", ".ts", ".tsx", ".go", ".rs", ".kt", ".cs", ".swift", ".scala", ".php", ".css",
          ".scss"}
HASH = {".sh", ".rb", ".yml", ".yaml", ".toml", ".r", ".pl"}


def is_doc(path):
    ext = os.path.splitext(path)[1].lower()
    return ext in DOC_EXT or DOC_FILE.search(path) is not None or path.startswith("docs/")


def _strip_py_docstrings(tree):
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) \
                    and isinstance(body[0].value.value, str):
                node.body = body[1:] or [ast.Pass()]
    return tree


def code_only(path, text):
    """The code of a file with comments, docstrings and whitespace removed.

    Python goes through ast (comments are not in the tree), so "same
    code_only" means the program did not change. Other languages use regexes,
    which is a little rough with comment markers inside strings, but old and
    new versions are treated the same way.
    """
    ext = os.path.splitext(path)[1].lower()
    if ext == ".py":
        try:
            return ast.dump(_strip_py_docstrings(ast.parse(text)))
        except (SyntaxError, ValueError, RecursionError, MemoryError):
            text = re.sub(r"(?m)^\s*#.*$", "", text)
    elif ext in C_LIKE:
        text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
        text = re.sub(r"(?m)(^|[^:\\])//.*$", r"\1", text)
    elif ext in HASH:
        text = re.sub(r"(?m)(^|\s)#.*$", r"\1", text)
    elif ext in (".html", ".htm", ".xml", ".vue"):
        text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    return re.sub(r"\s+", "", text)


def classify(path, old, new):
    """'docs', 'comments' (code unchanged once comments are gone) or 'code'."""
    if is_doc(path):
        return "docs"
    if old is None or new is None:      # a code file added or deleted
        return "code"
    o, n = old.decode("utf-8", "replace"), new.decode("utf-8", "replace")
    return "comments" if code_only(path, o) == code_only(path, n) else "code"


def scan(path, commits, stats):
    """Find the late tail and say what each late commit changed."""
    order = sorted(commits, key=lambda c: c["author"]["time"])   # stable on ties
    times = [c["author"]["time"] for c in order]
    gaps = []
    for i in range(1, len(order)):
        days = (times[i] - times[i - 1]) / DAY
        if days >= LATE_GAP_DAYS:
            gaps.append({"after": order[i - 1]["commit"], "before": order[i]["commit"],
                         "days": round(days, 1), "index": i})

    result = {"gaps": [{k: g[k] for k in ("after", "before", "days")} for g in gaps],
              "tail": [], "tail_cosmetic": False}
    if not gaps:
        return result
    tail = order[gaps[-1]["index"]:]
    if len(tail) > LATE_TAIL_MAX_SHARE * len(order):
        return result        # the project was picked up again, not touched up

    for c in tail:
        files = stats.get(c["commit"], [])
        parent = c["parents"][0] if c["parents"] else None
        pairs = [(file, "%s:%s" % (parent, file) if parent else None, "%s:%s" % (c["commit"], file))
                 for _, _, file in files]
        want = [r for _, old, new in pairs for r in (old, new) if r]
        blobs = dict(zip(want, gitrepo.read_revs(path, want)))
        kinds = {file: classify(file, blobs.get(old), blobs.get(new)) for file, old, new in pairs}
        result["tail"].append({
            "commit": c["commit"],
            "subject": c["subject"],
            "time": gitrepo.iso_time(c["author"]["time"], c["author"]["tz"]),
            "files": dict(sorted(kinds.items())),
            "cosmetic": all(k != "code" for k in kinds.values()),
        })
    result["tail_cosmetic"] = all(t["cosmetic"] for t in result["tail"])
    return result
