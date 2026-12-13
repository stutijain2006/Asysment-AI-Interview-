"""Symbols and a BM25 index over the code of a candidate's repos. No LLM.

Symbols (functions, methods, classes with their line ranges) come from
tree-sitter for Python, JavaScript, TypeScript, Java, C, C++, Go and Rust, and
from a few regexes for everything else or when a grammar is missing. They give
the index its chunks and give later steps real places to ask about.

Chunks: one per function or method; the code between them (module level code,
fields, small files) in windows of at most WINDOW lines. Docs, flagged
injection lines and TODO lines are not indexed.

BM25 is written out here (about 30 lines) instead of taking rank-bm25: it is
deterministic, has no numpy dependency, and the scores are easy to explain.
"""

import math
import re
from collections import Counter

from .claims import line_terms

WINDOW = 40            # lines in a chunk that is not a function
LONG = 120             # functions longer than this are cut into windows too
K1, B = 1.2, 0.75      # the usual BM25 constants

# ---- tree-sitter ----

GRAMMARS = {
    ".py": ("tree_sitter_python", "language"),
    ".js": ("tree_sitter_javascript", "language"), ".mjs": ("tree_sitter_javascript", "language"),
    ".cjs": ("tree_sitter_javascript", "language"), ".jsx": ("tree_sitter_javascript", "language"),
    ".ts": ("tree_sitter_typescript", "language_typescript"),
    ".tsx": ("tree_sitter_typescript", "language_tsx"),
    ".java": ("tree_sitter_java", "language"),
    ".c": ("tree_sitter_c", "language"), ".h": ("tree_sitter_cpp", "language"),
    ".cc": ("tree_sitter_cpp", "language"), ".cpp": ("tree_sitter_cpp", "language"),
    ".cxx": ("tree_sitter_cpp", "language"), ".hpp": ("tree_sitter_cpp", "language"),
    ".hh": ("tree_sitter_cpp", "language"),
    ".go": ("tree_sitter_go", "language"),
    ".rs": ("tree_sitter_rust", "language"),
}

# node type -> kind. Everything else is walked through.
DEFS = {
    "function_definition": "function", "function_declaration": "function",
    "generator_function_declaration": "function", "method_definition": "method",
    "method_declaration": "method", "constructor_declaration": "method", "function_item": "function",
    "class_definition": "class", "class_declaration": "class", "interface_declaration": "class",
    "enum_declaration": "class", "record_declaration": "class", "class_specifier": "class",
    "struct_specifier": "class", "struct_item": "class", "enum_item": "class", "trait_item": "class",
    "impl_item": "class", "type_declaration": "class",
}
NAME_TYPES = ("identifier", "field_identifier", "type_identifier", "property_identifier",
              "qualified_identifier", "operator_name", "destructor_name", "scoped_identifier")

_parsers = {}


def _parser(ext):
    """A tree-sitter parser for the file extension, or None (no grammar installed)."""
    if ext not in GRAMMARS:
        return None
    if ext not in _parsers:
        try:
            import importlib
            import tree_sitter
            module, fn = GRAMMARS[ext]
            lang = tree_sitter.Language(getattr(importlib.import_module(module), fn)())
            _parsers[ext] = tree_sitter.Parser(lang)
        except Exception:      # missing or broken grammar: the regex fallback takes over
            _parsers[ext] = None
    return _parsers[ext]


def _name(node):
    field = node.child_by_field_name("name")
    if field is not None:
        return field.text.decode("utf-8", "replace")
    # C/C++: the name sits inside the declarator chain
    decl = node.child_by_field_name("declarator")
    while decl is not None:
        if decl.type in NAME_TYPES:
            return decl.text.decode("utf-8", "replace")
        inner = decl.child_by_field_name("declarator")
        if inner is None:
            for child in decl.children:
                if child.type in NAME_TYPES:
                    return child.text.decode("utf-8", "replace")
        decl = inner
    if node.type == "impl_item":
        t = node.child_by_field_name("type")
        if t is not None:
            return t.text.decode("utf-8", "replace")
    return None


def _ts_symbols(parser, source):
    tree = parser.parse(source)
    out = []

    def walk(node, parent):
        kind = DEFS.get(node.type)
        # const f = () => {...} / const f = function () {...}
        if node.type == "variable_declarator":
            value = node.child_by_field_name("value")
            if value is not None and value.type in ("arrow_function", "function_expression", "function"):
                kind = "function"
        if kind:
            name = _name(node)
            # "struct X x;" names a type, it does not define one: no body, no symbol
            bodiless = node.type in ("struct_specifier", "class_specifier") and \
                node.child_by_field_name("body") is None
            if name and not bodiless:
                full = "%s.%s" % (parent, name) if parent else name
                if kind == "function" and parent:
                    kind = "method"
                out.append({"name": full, "kind": kind, "start": node.start_point[0] + 1,
                            "end": node.end_point[0] + 1})
                for child in node.children:
                    walk(child, full if kind == "class" else parent)
                return
        for child in node.children:
            walk(child, parent)

    walk(tree.root_node, None)
    return out


# ---- regex fallback ----

FALLBACK = [
    (re.compile(r"^(\s*)(?:async\s+)?def\s+(\w+)\s*\("), "function"),
    (re.compile(r"^(\s*)class\s+(\w+)"), "class"),
    (re.compile(r"^(\s*)(?:export\s+)?(?:async\s+)?function\s*\*?\s*(\w+)\s*\("), "function"),
    (re.compile(r"^(\s*)(?:export\s+)?(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*=>"), "function"),
    (re.compile(r"^(\s*)(?:pub\s+)?fn\s+(\w+)"), "function"),
    (re.compile(r"^(\s*)func\s+(?:\([^)]*\)\s*)?(\w+)"), "function"),
    (re.compile(r"^(\s*)(?:public|private|protected|static|final|virtual|inline|[\w:<>,*&\[\]]+\s)+\s*(\w+)\s*\([^;]*\)\s*(?:const\s*)?\{?\s*$"), "function"),
]


def _regex_symbols(lines):
    found = []
    for i, line in enumerate(lines, 1):
        for rx, kind in FALLBACK:
            m = rx.match(line)
            if m and m.group(2) not in ("if", "for", "while", "switch", "return", "catch", "else"):
                found.append({"name": m.group(2), "kind": kind, "start": i, "indent": len(m.group(1))})
                break
    # a symbol ends where the next one at the same or a smaller indent starts
    for k, s in enumerate(found):
        end = len(lines)
        for later in found[k + 1:]:
            if later["indent"] <= s["indent"]:
                end = later["start"] - 1
                break
        while end > s["start"] and not lines[end - 1].strip():
            end -= 1
        s["end"] = end
        del s["indent"]
    return found


def symbols(path, lines):
    """[{name, kind, start, end}] for one file, sorted by start line."""
    dot = path.rfind(".")
    ext = path[dot:].lower() if dot > path.rfind("/") else ""
    parser = _parser(ext)
    if parser is not None:
        try:
            found = _ts_symbols(parser, ("\n".join(lines) + "\n").encode("utf-8"))
            source = "tree-sitter"
        except Exception:
            found, source = _regex_symbols(lines), "regex"
    else:
        found, source = _regex_symbols(lines), "regex"
    for s in found:
        s["source"] = source
    return sorted(found, key=lambda s: (s["start"], s["end"], s["name"]))


# ---- chunks ----

def _windows(start, end):
    a = start
    while a <= end:
        b = min(end, a + WINDOW - 1)
        yield a, b
        a = b + 1


def chunks_of(repo_name, path, lines, syms, skip):
    """Chunks of one file. skip is a set of 1-based line numbers left out of the terms."""
    out = []
    covered = set()
    funcs = [s for s in syms if s["kind"] in ("function", "method")]
    for s in funcs:
        # a nested function is already inside its parent's chunk
        if s["start"] in covered:
            continue
        spans = [(s["start"], s["end"])] if s["end"] - s["start"] < LONG else list(_windows(s["start"], s["end"]))
        for a, b in spans:
            out.append({"repo": repo_name, "path": path, "start": a, "end": b, "symbol": s["name"]})
        covered.update(range(s["start"], s["end"] + 1))
    run = []
    for i in range(1, len(lines) + 2):
        if i <= len(lines) and i not in covered:
            run.append(i)
            continue
        if sum(1 for j in run if lines[j - 1].strip()) >= 3:
            owner = None
            for s in syms:
                if s["kind"] == "class" and s["start"] <= run[0] <= s["end"]:
                    owner = s["name"]
            for a, b in _windows(run[0], run[-1]):
                out.append({"repo": repo_name, "path": path, "start": a, "end": b, "symbol": owner})
        run = []
    for c in out:
        terms = Counter()
        for i in range(c["start"], c["end"] + 1):
            if i not in skip:
                terms.update(line_terms(lines[i - 1]))
        # the symbol name counts too: it is what the code is about
        if c["symbol"]:
            terms.update(line_terms(c["symbol"]))
        c["terms"] = terms
        c["length"] = sum(terms.values())
    return [c for c in out if c["length"]]


class Index:
    """BM25 over the chunks of one or more repos (claims.Repo objects). cut: takes the candidate's name out of a
    line before its words are counted (brief.name_cutter)."""

    def __init__(self, repos, cut=lambda line: line):
        self.symbols = {}          # (repo, path) -> symbols
        self.chunks = []
        for repo in repos:
            for path in sorted(repo.text):
                if repo.doc[path]:
                    continue
                lines = repo.text[path]
                syms = symbols(path, lines)
                self.symbols[(repo.name, path)] = syms
                skip = {i for (p, i) in repo.masked | repo.todo if p == path}
                self.chunks.extend(chunks_of(repo.name, path, [cut(line) for line in lines], syms, skip))
        n = len(self.chunks)
        self.avg = sum(c["length"] for c in self.chunks) / n if n else 0.0
        df = Counter()
        for c in self.chunks:
            df.update(c["terms"].keys())
        self.idf = {t: math.log(1 + (n - d + 0.5) / (d + 0.5)) for t, d in df.items()}

    def score(self, chunk, query):
        s = 0.0
        norm = K1 * (1 - B + B * chunk["length"] / self.avg) if self.avg else K1
        for t in query:
            f = chunk["terms"].get(t)
            if f:
                s += self.idf[t] * f * (K1 + 1) / (f + norm)
        return s

    def ceiling(self, query):
        """The score of a chunk holding every query term once at average length: used to scale to 0..1.

        A term no chunk has counts with the highest idf: a query whose words are
        mostly missing from the code must not reach 1 on the few that are there.
        """
        top = math.log(1 + (len(self.chunks) + 0.5) / 0.5)
        return sum(self.idf.get(t, top) for t in set(query))

    def search(self, query, repo=None, k=5):
        """Best chunks for a list of query stems: [(score, chunk)], ties by place in the repo."""
        query = sorted(set(query))
        scored = []
        for c in self.chunks:
            if repo is not None and c["repo"] != repo:
                continue
            s = self.score(c, query)
            if s > 0:
                scored.append((round(s, 6), c))
        scored.sort(key=lambda sc: (-sc[0], sc[1]["repo"], sc[1]["path"], sc[1]["start"]))
        return scored[:k]

    def symbol_count(self, repo):
        return sum(len(s) for (r, _), s in self.symbols.items() if r == repo)
