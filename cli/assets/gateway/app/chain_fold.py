"""chain_fold: collapse a chain of the same string method (lstrip, rstrip, ljust, rjust, center, join).

Spec sections 1.x of the lstrip, rstrip, ljust, rjust and center sets and section 1 of the join set: "a chain of N
calls on the same string is sent in full even though the result can be expressed more compactly". A chain is
THREE or more nested calls of one method: `s.lstrip(a).lstrip(b).lstrip(c)`. Shorter chains are left alone.

Two rewrites, each proved before it is applied, never guessed:

FOLD (literal receiver). The receiver is a str literal and every argument is a plain literal, so the whole chain is
evaluated with Python's own str methods and replaced by `repr(result)`. Only when that text is shorter.

COLLAPSE (any receiver, provably idempotent). The receiver can be anything, but the links repeat each other:
  lstrip / rstrip   every link has the SAME arguments: s.lstrip(c).lstrip(c) == s.lstrip(c).
  ljust / rjust     every link has the same fill character: pad(w1).pad(w2) == pad(max(w1, w2)). The link with
                    the largest width is kept, the others are cut out.
  center            every link has the SAME arguments (a second centering of a string already that wide is a
                    no-op, a different width is not).
Arguments must be pure: constants, names and dotted names, so no call can run between two links. Chains whose
links differ (`s.lstrip("a").lstrip("b")`) are NOT collapsed on a non-literal receiver: lstrip(a).lstrip(b) is
not lstrip(a + b).

EDITS ARE EXACT-SPAN TEXT EDITS on the original text; `ast` supplies positions only, the source is never re-rendered.
Each edited chain is re-parsed in isolation and its `ast.dump` is compared with the expected tree; any mismatch,
a comment or a backslash inside a cut region, or any fault leaves the chain (and, for a fault, the block) alone.
"""

from __future__ import annotations

import ast
import re
from typing import Optional

import code_layer as cl

MIN_CHAIN = 3                     # spec: collapsing is skipped for chains shorter than three
MAX_WIDTH = 10_000                # a pad width above this is never folded: the literal would be longer
STRIP = ("lstrip", "rstrip")
PAD = ("ljust", "rjust", "center")
_NEWLINE = re.compile(rb"\r\n|\r|\n")
_WS = re.compile(rb"[ \t\r\n\f]*\Z")


def _starts(data: bytes) -> list:
    out = [0]
    for m in _NEWLINE.finditer(data):
        out.append(m.end())
    return out


def _off(starts: list, line: int, col: int) -> int:
    return starts[line - 1] + col                 # `ast` columns are UTF-8 byte offsets


def _is_call(n: ast.AST, method: str) -> bool:
    return (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == method
            and not n.keywords and not any(isinstance(a, ast.Starred) for a in n.args))


def _lit(n: ast.AST) -> tuple:
    """`(True, value)` for a plain scalar literal: str, int, None. Never bytes, a float or a bool."""
    if isinstance(n, ast.Constant) and (n.value is None or type(n.value) in (str, int)):
        return True, n.value
    if (isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub) and isinstance(n.operand, ast.Constant)
            and type(n.operand.value) is int):
        return True, -n.operand.value
    return False, None


def _pure(n: ast.AST) -> bool:
    """A constant, a name or a dotted name: nothing that runs code between two links of a chain."""
    if isinstance(n, ast.Constant):
        return True
    if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
        return _pure(n.operand)
    while isinstance(n, ast.Attribute):
        n = n.value
    return isinstance(n, ast.Name)


def _chains(tree: ast.AST, method: str) -> list:
    """Maximal chains of nested `.method(...)` calls, innermost link first."""
    calls = [n for n in ast.walk(tree) if _is_call(n, method)]
    inner = {id(n.func.value) for n in calls if _is_call(n.func.value, method)}
    out = []
    for n in calls:
        if id(n) in inner:
            continue
        links = [n]
        while _is_call(links[-1].func.value, method):
            links.append(links[-1].func.value)
        links.reverse()
        out.append(links)
    return out


def _apply(method: str, s: str, args: list) -> str:
    """Python's own str method on literal arguments. Raises ValueError for anything that is not folded."""
    if method in STRIP:
        if len(args) > 1 or (args and args[0] is not None and type(args[0]) is not str):
            raise ValueError("arg")
        return getattr(s, method)(args[0] if args else None)
    if not args or len(args) > 2 or type(args[0]) is not int or not 0 <= args[0] <= MAX_WIDTH:
        raise ValueError("width")
    fill = args[1] if len(args) == 2 else " "
    if type(fill) is not str or len(fill) != 1:
        raise ValueError("fill")
    return getattr(s, method)(args[0], fill)


def _fold_value(method: str, links: list) -> Optional[str]:
    """The folded str, or None when the receiver or an argument is not a plain literal."""
    recv = links[0].func.value
    if not (isinstance(recv, ast.Constant) and type(recv.value) is str):
        return None
    s = recv.value
    for ln in links:
        vals = []
        for a in ln.args:
            ok, v = _lit(a)
            if not ok:
                return None
            vals.append(v)
        try:
            s = _apply(method, s, vals)
        except ValueError:
            return None
    return s


def _keep_index(method: str, links: list) -> Optional[int]:
    """Index of the ONE link that stays, or None when the links are not provably redundant."""
    if not all(_pure(a) for ln in links for a in ln.args):
        return None
    dumps = [tuple(ast.dump(a) for a in ln.args) for ln in links]
    if method in STRIP or method == "center" or len(set(dumps)) == 1:
        return 0 if len(set(dumps)) == 1 else None
    if any(len(d) not in (1, 2) for d in dumps) or len({d[1:] for d in dumps}) != 1:
        return None                                   # a different fill character: not redundant
    widths = []
    for ln in links:
        ok, v = _lit(ln.args[0])
        if not ok or type(v) is not int:
            return None
        widths.append(v)
    return max(range(len(links)), key=lambda i: widths[i])


def _ws_before(data: bytes, i: int) -> int:
    while i > 0 and data[i - 1:i] in (b" ", b"\t", b"\r", b"\n", b"\f"):
        i -= 1
    return i


def _segment_start(data: bytes, link: ast.Call, starts: list, method: str) -> Optional[int]:
    """Start of `<whitespace>.method(...)` for one link: the whitespace run in front of the dot."""
    name_end = _off(starts, link.func.end_lineno, link.func.end_col_offset)
    i = _ws_before(data, name_end - len(method))
    if i == 0 or data[i - 1:i] != b".":
        return None
    return _ws_before(data, i - 1)


def _verify(region: bytes, want: str) -> bool:
    try:
        return ast.dump(ast.parse("(" + region.decode("utf-8") + ")", mode="eval").body) == want
    except Exception:
        return False


def _plan(method: str, links: list, data: bytes, starts: list) -> tuple:
    """`((lo, hi, replacement), "")` for one chain or `(None, reason)`."""
    outer = links[-1]
    lo = _off(starts, outer.lineno, outer.col_offset)
    hi = _off(starts, outer.end_lineno, outer.end_col_offset)
    folded = _fold_value(method, links)
    if folded is not None:
        new = repr(folded).encode("utf-8")
        if len(new) >= hi - lo:
            return None, "no_gain"
        if not _verify(new, ast.dump(ast.Constant(value=folded))):
            return None, "verify_failed"
        return (lo, hi, new), ""
    k = _keep_index(method, links)
    if k is None:
        return None, "not_provable"
    cuts, prev = [], None
    for j, ln in enumerate(links):
        if j == k:
            continue
        a = _segment_start(data, ln, starts, method)
        b = _off(starts, ln.end_lineno, ln.end_col_offset)
        if a is None or a < lo or (prev is not None and a < prev) or b32(data[a:b]):
            return None, "span"
        cuts.append((a, b))
        prev = b
    region = bytearray(data[lo:hi])
    for a, b in sorted(cuts, reverse=True):
        del region[a - lo:b - lo]
    want = ast.dump(ast.Call(func=ast.Attribute(value=links[0].func.value, attr=method, ctx=ast.Load()),
                             args=links[k].args, keywords=[]))
    if not _verify(bytes(region), want):
        return None, "verify_failed"
    if len(region) >= hi - lo:
        return None, "no_gain"
    return (lo, hi, bytes(region)), ""


def b32(seg: bytes) -> bool:
    """True when a cut region holds a comment or a line continuation: such a chain is left alone."""
    return b"#" in seg or b"\\" in seg


def make_transform(method: str):
    """The pure transform for one method: `src -> (new_src, edits, skipped)`."""
    def transform(src: str) -> tuple:
        data = src.encode("utf-8")
        tree = ast.parse(src)
        starts = _starts(data)
        skipped: dict = {}
        plans = []
        for links in _chains(tree, method):
            if len(links) < MIN_CHAIN:
                skipped["short_chain"] = skipped.get("short_chain", 0) + 1
                continue
            plan, why = _plan(method, links, data, starts)
            if plan is None:
                skipped[why] = skipped.get(why, 0) + 1
            else:
                plans.append(plan)
        plans.sort()
        kept, end = [], -1
        for p in plans:
            if p[0] < end:
                skipped["overlap"] = skipped.get("overlap", 0) + 1
                continue
            kept.append(p)
            end = p[1]
        buf = bytearray(data)
        for lo, hi, new in sorted(kept, reverse=True):
            buf[lo:hi] = new
        return bytes(buf).decode("utf-8"), len(kept), skipped
    return transform


def _join_value(n: ast.AST) -> tuple:
    """`(value, depth, inner_ids)` for a join of a str literal over a list or tuple of str literals, or over
    another such join; `(None, 0, ())` otherwise. `sep.join("abc")` iterates the characters, as Python does."""
    if not (_is_call(n, "join") and len(n.args) == 1 and isinstance(n.func.value, ast.Constant)
            and type(n.func.value.value) is str):
        return None, 0, ()
    sep, arg = n.func.value.value, n.args[0]
    if isinstance(arg, (ast.List, ast.Tuple)) and all(
            isinstance(e, ast.Constant) and type(e.value) is str for e in arg.elts):
        return sep.join(e.value for e in arg.elts), 1, ()
    v, depth, ids = _join_value(arg)
    if v is None:
        return None, 0, ()
    return sep.join(v), depth + 1, ids + (id(arg),)


def join_transform(src: str) -> tuple:
    """Fold a nested chain of three or more `sep.join(...)` calls over str literals into one literal."""
    data = src.encode("utf-8")
    tree = ast.parse(src)
    starts = _starts(data)
    skipped: dict = {}
    covered: set = set()
    plans = []
    for n in ast.walk(tree):
        if id(n) in covered or not _is_call(n, "join"):
            continue
        value, depth, ids = _join_value(n)
        if value is None:
            continue
        covered.update(ids)
        if depth < MIN_CHAIN:
            skipped["short_chain"] = skipped.get("short_chain", 0) + 1
            continue
        lo = _off(starts, n.lineno, n.col_offset)
        hi = _off(starts, n.end_lineno, n.end_col_offset)
        new = repr(value).encode("utf-8")
        if len(new) >= hi - lo:
            skipped["no_gain"] = skipped.get("no_gain", 0) + 1
        elif not _verify(new, ast.dump(ast.Constant(value=value))):
            skipped["verify_failed"] = skipped.get("verify_failed", 0) + 1
        else:
            plans.append((lo, hi, new))
    plans.sort()
    buf = bytearray(data)
    kept, end = 0, -1
    for lo, hi, new in sorted(plans, reverse=True):
        buf[lo:hi] = new
        kept += 1
    return bytes(buf).decode("utf-8"), kept, skipped
