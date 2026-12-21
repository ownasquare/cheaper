#!/usr/bin/env python3
"""Read-only ceiling for dropping always-default values from Python subscript slices
(set-normalization set, layer 6, `slice_simplify`).

Counts, with stdlib `ast` and `tokenize` only, the slices `x[a:b:c]` that carry a value which is
always the default: a leading `0` (step absent, `None` or a positive literal), an explicit `None`
bound or step, a step of `1`, and an empty trailing colon. It never executes the code it reads and
never writes. Edits are exact-span deletions on the original text; `ast.unparse` is not used.

    python3 scripts/slice_simplify_ceiling.py [--tip REV] [--history REV] [--stdlib] [--vocab-dir DIR]

Never touched, and counted as skipped when they would otherwise qualify: a negative or unknown step,
`x[:len(x)]` (not the default), a parenthesised or computed bound, a slice inside a tuple subscript
(numpy and pandas take those; a list does not), `.loc`-style indexers and `np.r_`-style constructors,
f-string interiors, multi-line slices, lambdas, and any file that mentions an array library.
"""

import argparse
import ast
import base64
import collections
import io
import json
import os
import re
import subprocess
import sys
import sysconfig
import tokenize

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))
import layer_kit  # noqa: E402  (est_tokens is the layer's own size gate)

est_tokens = layer_kit.est_tokens
MIN_BLOCK_TOKENS = 30          # the spec's floor; applied to the enclosing block (see the doc)
INDEXER_NAMES = frozenset(("loc", "iloc", "at", "iat", "ix", "r_", "c_", "s_", "mgrid", "ogrid", "index_exp"))
ARRAY_LIBS = re.compile(r"\b(?:numpy|pandas|torch|tensorflow|jax|xarray|scipy|cupy|polars|dask)\b")
STRICT_CALLS = frozenset(("list", "tuple", "str", "bytes", "bytearray", "sorted", "range", "repr"))
DEFAULT_VOCAB_DIR = "/Applications/Visual Studio Code.app/Contents/Resources/app/extensions/copilot/dist"

# --- BPE token counts -------------------------------------------------------------------------
# OpenAI's cl100k_base and o200k_base, read from a local vocabulary file, with `\p{L}` and `\p{N}`
# approximated by `\w` classes. These are NOT Claude's tokenizer, which is not public: a count here
# is a labelled proxy, and Claude's figure is unverified.
_NOT_LN = r"(?:[^\r\n\w]|_)"
_SUFFIX = r"(?i:'s|'t|'re|'ve|'m|'ll|'d)"
CL100K = re.compile("|".join([
    _SUFFIX, _NOT_LN + r"?[^\W\d_]+", r"\d{1,3}", r" ?(?:[^\s\w]|_)+[\r\n]*", r"\s*[\r\n]", r"\s+(?!\S)", r"\s+"]))
O200K = re.compile("|".join([
    _NOT_LN + r"?[A-Z]*[^\W\d_A-Z]+" + _SUFFIX + "?", _NOT_LN + r"?[A-Z]+[^\W\d_A-Z]*" + _SUFFIX + "?",
    r"\d{1,3}", r" ?(?:[^\s\w]|_)+[\r\n/]*", r"\s*[\r\n]+", r"\s+(?!\S)", r"\s+"]))


class Bpe:
    """Byte-pair counter over a `.tiktoken` rank table. Two layouts are read: the upstream one (a line
    of `base64-token rank` per token) and the packed one VS Code's Copilot extension ships (a length
    byte then the token's bytes, the rank being the order). Only the ORDER of ranks matters to a merge."""

    def __init__(self, ranks, pat):
        self.ranks, self.pat, self._cache = ranks, pat, {}

    @classmethod
    def load(cls, path, pat):
        with open(path, "rb") as fh:
            data = fh.read()
        ranks = {}
        if data[:1] and data[0] < 0x20:
            pos = 0
            while pos < len(data):
                n = data[pos]
                ranks[data[pos + 1:pos + 1 + n]] = len(ranks)
                pos += 1 + n
        else:
            for line in data.splitlines():
                if line.strip():
                    tok, rank = line.split()
                    ranks[base64.b64decode(tok)] = int(rank)
        return cls(ranks, pat)

    def _chunk(self, chunk):
        piece = chunk.encode("utf-8")
        if piece in self.ranks:
            return 1
        parts = [piece[i:i + 1] for i in range(len(piece))]
        while len(parts) > 1:
            best, at = None, -1
            for i in range(len(parts) - 1):
                r = self.ranks.get(parts[i] + parts[i + 1])
                if r is not None and (best is None or r < best):
                    best, at = r, i
            if best is None:
                break
            parts[at:at + 2] = [parts[at] + parts[at + 1]]
        return len(parts)

    def count(self, text):
        n, cache = 0, self._cache
        for chunk in self.pat.findall(text):
            c = cache.get(chunk)
            if c is None:
                c = cache[chunk] = self._chunk(chunk)
            n += c
        return n


def load_bpes(vocab_dir):
    """{'cl100k': Bpe, 'o200k': Bpe} for the vocab files found in `vocab_dir`, possibly empty."""
    out = {}
    for name, pat in (("cl100k", CL100K), ("o200k", O200K)):
        p = os.path.join(vocab_dir or "", name + "_base.tiktoken")
        if os.path.isfile(p):
            out[name] = Bpe.load(p, pat)
    return out


# --- reading one slice --------------------------------------------------------------------------

def _line_index(src):
    """(UTF-8 lines, char offset of each line start). Only \\n, \\r and \\r\\n end a line here, as in
    the parser; `str.splitlines` also splits on \\x0c and \\x1c-\\x1e and would drift the offsets."""
    lines = src.encode("utf-8").splitlines(keepends=True)
    starts, pos = [], 0
    for ln in lines:
        starts.append(pos)
        pos += len(ln.decode("utf-8"))
    return lines, starts


def _offset(lines, starts, lineno, col):
    """Character offset of an `ast` position, whose column counts UTF-8 BYTES."""
    return starts[lineno - 1] + len(lines[lineno - 1][:col].decode("utf-8"))


def _split(text):
    """(offsets of the top-level colons in a slice's own text, why not). One line only."""
    colons, depth = [], 0
    try:
        for t in tokenize.generate_tokens(io.StringIO("(" + text + ")").readline):
            if t.type == tokenize.OP:
                if t.string in ("(", "[", "{"):
                    depth += 1
                elif t.string in (")", "]", "}"):
                    depth -= 1
                elif t.string == ":" and depth == 1:
                    colons.append(t.start[1] - 1)
            elif t.type == tokenize.NAME and t.string == "lambda" and depth == 1:
                return None, "lambda"
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return None, "untokenizable"
    return (colons, "") if len(colons) in (1, 2) else (None, "untokenizable")


def _kind(comp):
    """absent, none, zero, one, pos (an int above 1), neg (leading minus) or other (anything else)."""
    t = comp.strip()
    if t == "":
        return "absent"
    if t == "None":
        return "none"
    if t.startswith("-"):
        return "neg"
    if re.fullmatch(r"[0-9][0-9_]*|0[xXoObB][0-9a-fA-F_]+", t):
        try:
            v = ast.literal_eval(t)
        except (ValueError, SyntaxError):
            return "other"
        if type(v) is int:
            return "zero" if v == 0 else "one" if v == 1 else "pos"
    return "other"          # True, 0.0, (0), 0+0, len(x), a name: none of them is "always the default"


def plan(text):
    """(spans, forms, blocked, why) for one slice's own text. `spans` are (start, end) deletions in
    `text`; `forms` name them; `blocked` lists the forms a negative or unknown step stops us taking."""
    colons, why = _split(text)
    if colons is None:
        return [], [], [], why
    c1 = colons[0]
    c2 = colons[1] if len(colons) == 2 else None
    lo, up = _kind(text[:c1]), _kind(text[c1 + 1:c2 if c2 is not None else len(text)])
    st = "absent" if c2 is None else _kind(text[c2 + 1:])
    cand = []
    if lo in ("none", "zero"):
        cand.append(("lower_" + lo, (0, c1)))
    if up == "none":
        cand.append(("upper_none", (c1 + 1, c2 if c2 is not None else len(text))))
    if c2 is not None and st in ("none", "one", "absent"):
        cand.append(({"none": "step_none", "one": "step_one", "absent": "step_empty"}[st], (c2, len(text))))
    if st in ("absent", "none", "one", "pos"):
        return [sp for _, sp in cand], [f for f, _ in cand], [], ""
    return [], [], [f for f, _ in cand], ""      # a negative or unknown step: leave the slice alone


# --- one source text ----------------------------------------------------------------------------

def apply_spans(text, spans):
    """`text` with the (start, end) spans deleted. Raises ValueError when two spans overlap."""
    out, pos = [], 0
    for a, b in sorted(spans):
        if a < pos or b < a:
            raise ValueError("overlapping spans")
        out.append(text[pos:a])
        pos = b
    out.append(text[pos:])
    return "".join(out)


def _tail(value):
    return value.attr if isinstance(value, ast.Attribute) else value.id if isinstance(value, ast.Name) else None


def _base(value):
    """strict when the subscripted value is provably a builtin sequence, else loose (a bare name,
    an attribute or a call result: it could be a list, a numpy array or a user class)."""
    if isinstance(value, (ast.List, ast.Tuple, ast.ListComp, ast.JoinedStr)):
        return "strict"
    if isinstance(value, ast.Constant) and isinstance(value.value, (str, bytes)):
        return "strict"
    if isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id in STRICT_CALLS:
        return "strict"
    return "loose"


def _canon(node, forms):
    """Set the defaults a rewrite drops to None on the old tree, so it can be compared with the new one."""
    for f in forms:
        if f.startswith("lower_"):
            node.lower = None
        elif f == "upper_none":
            node.upper = None
        else:
            node.step = None


def analyze_source(src, verify=False):
    """The slices of `src` that carry a droppable default, or None when it does not parse (or the
    interpreter is older than 3.9, whose `ast.Slice` has no position). A dict with `slices` (all),
    `multiline`, `sites` (each: line, forms, base, old, new, spans), `lines` ({line: (old, new)}),
    `skipped` and `blocked` (counts of slices that qualified but were excluded) and, with `verify`,
    `verified`: the rewritten text parses and its tree equals the old one with only those defaults dropped."""
    if sys.version_info < (3, 9):
        return None
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    lines, starts = _line_index(src)
    in_f = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.JoinedStr):
            in_f.update(id(c) for c in ast.walk(n))
    arrays = bool(ARRAY_LIBS.search(src))
    out = {"slices": 0, "multiline": 0, "unreadable": 0, "sites": [], "lines": {}, "verified": None,
           "skipped": collections.Counter(), "blocked": collections.Counter()}
    kept = []
    for sub in ast.walk(tree):
        if not isinstance(sub, ast.Subscript):
            continue
        sl = sub.slice
        if isinstance(sl, ast.Tuple):
            group, why_tuple = [e for e in sl.elts if isinstance(e, ast.Slice)], "tuple_index"
        elif isinstance(sl, ast.Slice):
            group, why_tuple = [sl], ""
        else:
            continue
        for node in group:
            out["slices"] += 1
            if node.lineno != node.end_lineno:
                out["multiline"] += 1
                continue
            s = _offset(lines, starts, node.lineno, node.col_offset)
            text = src[s:_offset(lines, starts, node.end_lineno, node.end_col_offset)]
            spans, forms, blocked, why = plan(text)
            if why:
                out["unreadable"] += 1
            for f in blocked:
                out["blocked"]["semantic" if f == "lower_zero" else "conservative"] += 1
            if not forms:
                continue
            reason = why_tuple or ("fstring" if id(sub) in in_f else "") \
                or ("indexer" if _tail(sub.value) in INDEXER_NAMES else "") or ("array_lib" if arrays else "")
            if reason:
                out["skipped"][reason] += 1
                continue
            abs_spans = [(s + a, s + b) for a, b in spans]
            out["sites"].append({"line": node.lineno, "forms": forms, "base": _base(sub.value),
                                 "old": text, "new": apply_spans(text, spans), "spans": abs_spans})
            kept.append((node, forms))
    for ln in sorted({s["line"] for s in out["sites"]}):
        a = starts[ln - 1]
        rel = [(x - a, y - a) for s in out["sites"] if s["line"] == ln for x, y in s["spans"]]
        old = lines[ln - 1].decode("utf-8").rstrip("\r\n")
        out["lines"][ln] = (old, apply_spans(old, rel))
    if verify and kept:
        try:
            new_tree = ast.parse(apply_spans(src, [sp for s in out["sites"] for sp in s["spans"]]))
            for node, forms in kept:
                _canon(node, forms)
            out["verified"] = ast.dump(tree) == ast.dump(new_tree)
        except (SyntaxError, ValueError):
            out["verified"] = False
    return out


# --- a corpus -----------------------------------------------------------------------------------

def _empty(bpes):
    return {"files": 0, "unparsed": 0, "chars": 0, "est_tokens": 0, "bpe_tokens": {k: 0 for k in bpes},
            "slices": 0, "multiline": 0, "unreadable": 0, "sites": 0, "strict": 0, "files_with_site": 0,
            "forms": collections.Counter(), "skipped": collections.Counter(), "blocked": collections.Counter(),
            "chars_removed": 0, "gate_tokens": 0, "bpe_saved": {k: 0 for k in bpes},
            "bpe_delta": {k: collections.Counter() for k in bpes}, "slice_30": 0, "block_30": 0,
            "verified": 0, "verify_failed": 0, "largest": ("", 0), "listing": []}


def measure(items, bpes=None, verify=True):
    """Aggregate over `(key, text)` pairs (text may be bytes). Counts sites, characters removed, the
    layer's own `est_tokens` gate result per site and, per changed line, the BPE token difference."""
    bpes = bpes or {}
    m = _empty(bpes)
    for key, src in items:
        if isinstance(src, bytes):
            try:
                src = src.decode("utf-8")
            except UnicodeDecodeError:
                m["unparsed"] += 1
                continue
        a = analyze_source(src, verify=verify)
        if a is None:
            m["unparsed"] += 1
            continue
        m["files"] += 1
        m["chars"] += len(src)
        m["est_tokens"] += est_tokens(len(src))
        if len(src) > m["largest"][1]:
            m["largest"] = (key, len(src))
        for name, b in bpes.items():
            m["bpe_tokens"][name] += b.count(src)
        for k in ("slices", "multiline", "unreadable"):
            m[k] += a[k]
        m["skipped"].update(a["skipped"])
        m["blocked"].update(a["blocked"])
        if a["verified"] is True:
            m["verified"] += 1
        elif a["verified"] is False:
            m["verify_failed"] += 1
        if a["sites"]:
            m["files_with_site"] += 1
        for s in a["sites"]:
            m["sites"] += 1
            m["strict"] += s["base"] == "strict"
            m["forms"].update(s["forms"])
            m["chars_removed"] += len(s["old"]) - len(s["new"])
            m["gate_tokens"] += max(0, est_tokens(len(s["old"])) - est_tokens(len(s["new"])))
            m["slice_30"] += est_tokens(len(s["old"])) >= MIN_BLOCK_TOKENS
            m["block_30"] += est_tokens(len(src)) >= MIN_BLOCK_TOKENS
            m["listing"].append((key, s["line"], s["base"], s["old"], s["new"]))
        for old, new in a["lines"].values():
            for name, b in bpes.items():
                d = b.count(old) - b.count(new)
                m["bpe_saved"][name] += d
                m["bpe_delta"][name][d] += 1
    return m


def _git(repo, *args):
    return subprocess.run(["git", "-C", repo] + list(args), check=True, capture_output=True).stdout


def py_blobs(repo, rev, history=False):
    """[(path, bytes)] for every `.py` blob: the tree at `rev`, or every distinct version reachable from it."""
    if history:
        pairs = [l.split(" ", 1) for l in _git(repo, "rev-list", "--objects", rev).decode("utf-8", "replace").splitlines()
                 if " " in l]
    else:
        pairs = [[l.split("\t", 1)[0].split()[2], l.split("\t", 1)[1]]
                 for l in _git(repo, "ls-tree", "-r", rev).decode("utf-8", "replace").splitlines()]
    seen, picked = set(), []
    for sha, path in pairs:
        if path.endswith(".py") and sha not in seen:
            seen.add(sha)
            picked.append((sha, path))
    p = subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    out = []
    try:
        for sha, path in picked:
            p.stdin.write(sha.encode() + b"\n")
            p.stdin.flush()
            head = p.stdout.readline().split()
            if len(head) != 3:
                continue
            data = p.stdout.read(int(head[2]))
            p.stdout.read(1)
            if head[1] == b"blob":
                out.append((path + "@" + sha[:8], data))
    finally:
        p.stdin.close()
        p.wait()
    return out


def distinct_sites(blobs):
    """{(path, line text, forms): number of file versions holding it}: one persistent site counts once."""
    seen = collections.Counter()
    for key, data in blobs:
        try:
            a = analyze_source(data.decode("utf-8"))
        except UnicodeDecodeError:
            continue
        for s in (a or {"sites": []})["sites"]:
            seen[(key.rsplit("@", 1)[0], a["lines"][s["line"]][0].strip(), tuple(s["forms"]))] += 1
    return seen


# --- the shadow measurement over one request body -----------------------------------------------

_FENCE = re.compile(r"```[ \t]*([A-Za-z0-9_+-]*)[^\n]*\n(.*?)```", re.S)
_NUMBERED = re.compile(r"^[ \t]*\d+\t")


def _text_parts(content):
    if isinstance(content, str):
        return [content]
    if not isinstance(content, list):
        return []
    return [b["text"] for b in content if isinstance(b, dict) and b.get("type") == "text"
            and isinstance(b.get("text"), str)]


def _strings(obj, out):
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            _strings(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _strings(v, out)
    return out


def _blocks(text):
    """Python in a text block: fenced blocks tagged python, py or nothing; else the whole text when a
    line holds a `[` before a `:` (a superset of every one-line slice, so the parse decides)."""
    got = [m.group(2) for m in _FENCE.finditer(text) if m.group(1).lower() in ("", "python", "py", "python3")]
    return got or ([text] if re.search(r"\[[^\n]*:", text) else [])


def _unnumber(text):
    """The text without its `N<TAB>` line prefixes when nine in ten non-blank lines carry one, else None."""
    lines = text.splitlines()
    live = [l for l in lines if l.strip()]
    if live and sum(bool(_NUMBERED.match(l)) for l in live) >= 0.9 * len(live):
        return "\n".join(_NUMBERED.sub("", l, count=1) for l in lines)
    return None


def shadow_measure(body):
    """Counts only, for one Anthropic request body; never raises, keeps no text. v1 scope is user and
    system text. `numbered_*` counts what sits in `tool_result` blocks, where a read arrives as
    `N<TAB>code`: out of scope, reported so the owner can see what widening it would reach.
    `exposed_lines` counts changed lines that a later assistant `tool_use` input repeats verbatim: each
    is a place where the model would quote text that exists only in the original."""
    r = {"blocks": 0, "below_floor": 0, "sites": 0, "chars_removed": 0, "exposed_lines": 0,
         "numbered_blocks": 0, "numbered_sites": 0}
    try:
        scope, numbered, inputs = _text_parts(body.get("system")), [], []
        for msg in body.get("messages") or []:
            c = msg.get("content")
            if msg.get("role") == "user":
                scope += _text_parts(c)
                for b in c if isinstance(c, list) else []:
                    if isinstance(b, dict) and b.get("type") == "tool_result":
                        numbered += _text_parts(b.get("content"))
            elif isinstance(c, list):
                for b in c:
                    if isinstance(b, dict) and b.get("type") == "tool_use":
                        _strings(b.get("input"), inputs)
        for text in scope:
            for code in _blocks(text):
                a = analyze_source(code)
                if a is None:
                    continue
                if est_tokens(len(code)) < MIN_BLOCK_TOKENS:
                    r["below_floor"] += len(a["sites"])
                    continue
                r["blocks"] += 1
                r["sites"] += len(a["sites"])
                r["chars_removed"] += sum(len(s["old"]) - len(s["new"]) for s in a["sites"])
                for old, _new in a["lines"].values():
                    line = old.strip()
                    r["exposed_lines"] += len(line) >= 8 and any(line in s for s in inputs)
        for text in numbered:
            code = _unnumber(text)
            a = analyze_source(code) if code is not None else None
            if a is not None:
                r["numbered_blocks"] += 1
                r["numbered_sites"] += len(a["sites"])
    except Exception:
        r["error"] = 1
    return r


# --- the report ---------------------------------------------------------------------------------

FORMS = (("x[0:n]", "x[:n]"), ("x[0:]", "x[:]"), ("x[a:None]", "x[a:]"), ("x[None:n]", "x[:n]"),
         ("x[a:b:1]", "x[a:b]"), ("x[::1]", "x[:]"), ("x[a:b:None]", "x[a:b]"), ("x[0:n:2]", "x[:n:2]"),
         ("x[a:b:]", "x[a:b]"), ("x[::]", "x[:]"), ("x[0:n:1]", "x[:n]"))


def forms_table(bpes):
    """One row per form: the est gate on the bare text, and each tokenizer's saving bare and in a statement."""
    rows = []
    for old, new in FORMS:
        row = {"old": old, "new": new, "gate": est_tokens(len(old)) - est_tokens(len(new))}
        for name, b in bpes.items():
            row[name + "_bare"] = b.count(old) - b.count(new)
            row[name + "_stmt"] = b.count("    out = " + old) - b.count("    out = " + new)
        rows.append(row)
    return rows


def render(name, m):
    L = ["%s: %d files (%d unparsed), %s chars, ~%s est tokens%s" % (
        name, m["files"], m["unparsed"], format(m["chars"], ","), format(m["est_tokens"], ","),
        "".join(", %s %s" % (format(v, ","), k) for k, v in m["bpe_tokens"].items()))]
    L.append("  slices %d (multi-line %d, unreadable %d); largest file %s = %.1f%% of the chars" % (
        m["slices"], m["multiline"], m["unreadable"], m["largest"][0], 100.0 * m["largest"][1] / max(1, m["chars"])))
    L.append("  simplifiable sites %d (strict %d, loose %d) in %d files; forms %s" % (
        m["sites"], m["strict"], m["sites"] - m["strict"], m["files_with_site"], dict(m["forms"])))
    L.append("  excluded though they qualified %s; blocked by step %s" % (dict(m["skipped"]), dict(m["blocked"])))
    L.append("  chars removed %d = %.1f est tokens at 3.5; est gate sums to %d" % (
        m["chars_removed"], m["chars_removed"] / 3.5, m["gate_tokens"]))
    for k, v in m["bpe_saved"].items():
        L.append("  %s tokens saved %d = %.5f%% of the corpus; per-line differences %s" % (
            k, v, 100.0 * v / max(1, m["bpe_tokens"][k]), dict(sorted(m["bpe_delta"][k].items()))))
    L.append("  30-token floor: slice reading keeps %d sites, block reading keeps %d" % (m["slice_30"], m["block_30"]))
    L.append("  rewritten text re-parses to the same tree: %d files, %d failed" % (m["verified"], m["verify_failed"]))
    return "\n".join(L)


def _read(path):
    with open(path, "rb") as fh:
        return fh.read()


def _plain(o):
    if isinstance(o, dict):
        return {str(k): _plain(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_plain(v) for v in o]
    return o


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--repo", default=os.path.join(HERE, ".."), help="the git repository to read")
    ap.add_argument("--tip", metavar="REV", help="the .py files of this revision")
    ap.add_argument("--history", metavar="REV", help="every distinct .py version reachable from REV")
    ap.add_argument("--stdlib", action="store_true", help="the running interpreter's standard library")
    ap.add_argument("--vocab-dir", default=DEFAULT_VOCAB_DIR, help="folder holding cl100k_base.tiktoken etc.")
    ap.add_argument("--forms", action="store_true", help="the per-form saving table")
    ap.add_argument("--list", action="store_true", help="print every site found")
    ap.add_argument("--exclude", action="append", default=[], metavar="TEXT", help="skip keys containing TEXT")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    bpes = load_bpes(a.vocab_dir)
    result = {"tokenizers": sorted(bpes)}
    keep = lambda items: [(k, v) for k, v in items if not any(x in k for x in a.exclude)]  # noqa: E731
    if a.forms:
        result["forms"] = forms_table(bpes)
    if a.tip:
        result["tip"] = measure(keep(py_blobs(a.repo, a.tip)), bpes)
    if a.history:
        blobs = keep(py_blobs(a.repo, a.history, history=True))
        result["history"] = measure(blobs, bpes)
        d = distinct_sites(blobs)
        result["history"]["distinct_sites"] = [[*k, n] for k, n in sorted(d.items())]
    if a.stdlib:
        std = sysconfig.get_paths()["stdlib"]
        paths = []
        for base, dirs, files in os.walk(std):
            dirs[:] = [d for d in dirs if d not in ("site-packages", "test", "tests", "__pycache__", "idlelib")]
            paths += [os.path.join(base, f) for f in files if f.endswith(".py")]
        result["stdlib"] = measure(((p, _read(p)) for p in paths if not any(x in p for x in a.exclude)), bpes)
    if a.json:
        print(json.dumps(_plain(result), indent=2, sort_keys=True))
        return 0
    for row in result.get("forms", []):
        print(row)
    for name in ("tip", "history", "stdlib"):
        if name in result:
            print(render(name, result[name]))
            if a.list:
                for item in result[name]["listing"]:
                    print("   ", item)
            for row in result[name].get("distinct_sites", []):
                print("    distinct:", row)
    return 0


if __name__ == "__main__":
    sys.exit(main())
