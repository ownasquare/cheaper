"""seq_fold: rewrite a SEQUENCE OF STATEMENTS on one container into a shorter equivalent.

Spec: the insert, append, add, discard, clear, update, reverse and pop sets, section 1 of each: "a sequence of N
calls on the same container is sent in full even though the end state can be written more compactly". A sequence
is THREE or more consecutive statements; shorter ones are left alone, and so is any sequence that carries a comment
(a trailing `# keep` marks a container that needs incremental modification; any other comment is also respected).

Three rewrites, each proved before it is applied, never guessed:

FOLD (every layer). `xs = []` / `xs = [1, 2]` / `s = set()` / `s = {1}` / `d = {}` / `d = {'a': 1}` followed by three
or more expression statements `name.<method>(<pure literal args>)` becomes ONE assignment of the final literal. The
final value is computed by EXECUTING the original statements (only Assign and literal-argument method calls reach
that point) and the rendered literal is evaluated and compared with it; the text is used only when shorter.
DEAD-DROP (clear layers). A run of `.clear()` calls interleaved with pure additions on the same name (three or more
clears): everything before the last `.clear()` is dead, because nothing reads the name in between. The receiver must
be PROVEN to be that container kind: every binding of the name in the block is an Assign of that kind, one of them
earlier in the same statement list, and no parameter, global, loop target or import shares the name.
PARITY (reverse layer). Three or more `.reverse()` calls on a proven list collapse to none or one by parity.

EDITS ARE EXACT-SPAN TEXT EDITS on whole lines; `ast` supplies positions only, the source is never re-rendered.
Every statement of a sequence must sit alone on its lines; each edit is applied in isolation, re-parsed and its
`ast.dump` compared with the expected tree. Any mismatch, comment, backslash or fault leaves the sequence alone.
"""

from __future__ import annotations

import ast
import re
from typing import Optional

MIN_RUN = 3                       # spec: collapsing is skipped for sequences shorter than three
KINDS = ("list", "set", "dict")
DEAD = {"list": ("clear", "append", "insert", "extend"), "set": ("clear", "add", "discard"),
        "dict": ("clear", "update")}
_NEWLINE = re.compile(rb"\r\n|\r|\n")
_WS = b" \t\r\n\f"
_SAFE = {"set": set, "list": list, "dict": dict}


def _starts(data: bytes) -> list:
    out = [0]
    for m in _NEWLINE.finditer(data):
        out.append(m.end())
    return out


def _off(starts: list, line: int, col: int) -> int:
    return starts[line - 1] + col                 # `ast` columns are UTF-8 byte offsets


def _lit(n: ast.AST, hashable: bool = False) -> bool:
    """A pure literal: int, str, bool, None, a negative int, and tuples, lists, sets and dicts of those."""
    if isinstance(n, ast.Constant):
        return n.value is None or type(n.value) in (int, str, bool)
    if isinstance(n, ast.UnaryOp):
        return isinstance(n.op, ast.USub) and isinstance(n.operand, ast.Constant) and type(n.operand.value) is int
    if isinstance(n, ast.Tuple):
        return all(_lit(e, True) for e in n.elts)
    if hashable:
        return False
    if isinstance(n, ast.List):
        return all(_lit(e) for e in n.elts)
    if isinstance(n, ast.Set):
        return all(_lit(e, True) for e in n.elts)
    if isinstance(n, ast.Dict):
        return all(k is not None and _lit(k, True) and _lit(v) for k, v in zip(n.keys, n.values))
    return False


def _int(n: ast.AST) -> bool:
    return _lit(n) and not isinstance(n, (ast.Tuple, ast.List, ast.Set, ast.Dict)) and (
        (isinstance(n, ast.Constant) and type(n.value) is int) or isinstance(n, ast.UnaryOp))


def _args_ok(m: str, c: ast.Call) -> bool:
    a, k = c.args, c.keywords
    if m in ("clear", "reverse"):
        return not a and not k
    if m == "update":
        return len(a) <= 1 and all(kw.arg for kw in k) and all(_lit(kw.value) for kw in k) and (
            not a or (isinstance(a[0], ast.Dict) and _lit(a[0])))
    if k:
        return False
    if m == "insert":
        return len(a) == 2 and _int(a[0]) and _lit(a[1])
    if m == "append":
        return len(a) == 1 and _lit(a[0])
    if m in ("add", "discard"):
        return len(a) == 1 and _lit(a[0], True)
    if m == "extend":
        return len(a) == 1 and isinstance(a[0], (ast.List, ast.Tuple)) and _lit(a[0])
    if m == "pop":
        return 1 <= len(a) <= 2 and _lit(a[0], True) and (len(a) == 1 or _lit(a[1]))
    return False


def _call_on(s: ast.AST) -> Optional[tuple]:
    """`(name, method, call)` for an expression statement `name.method(...)`, else None."""
    if (isinstance(s, ast.Expr) and isinstance(s.value, ast.Call) and isinstance(s.value.func, ast.Attribute)
            and isinstance(s.value.func.value, ast.Name)):
        return s.value.func.value.id, s.value.func.attr, s.value
    return None


def _shadowed(tree: ast.AST) -> set:
    """Builtin container names that the block rebinds anywhere: `set()` is then not trusted."""
    out = set()
    for n in ast.walk(tree):
        for attr in ("id", "name", "arg", "asname"):
            v = getattr(n, attr, None)
            if isinstance(v, str) and v in KINDS and not (isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)):
                out.add(v)
    return out


def _kind_of(v: ast.AST, shadowed: set) -> Optional[str]:
    if isinstance(v, (ast.List, ast.ListComp)):
        return "list"
    if isinstance(v, (ast.Set, ast.SetComp)):
        return "set"
    if isinstance(v, (ast.Dict, ast.DictComp)):
        return "dict"
    if isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id in KINDS and v.func.id not in shadowed:
        return v.func.id
    return None


def _target(s: ast.AST) -> Optional[str]:
    if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name):
        return s.targets[0].id
    return None


def _init_ok(v: ast.AST, kind: str, shadowed: set) -> bool:
    if isinstance(v, ast.Call):
        return (isinstance(v.func, ast.Name) and v.func.id == kind and kind not in shadowed
                and not v.args and not v.keywords)
    return _kind_of(v, set()) == kind and isinstance(v, (ast.List, ast.Set, ast.Dict)) and _lit(v)


def _only_kind_bindings(tree: ast.AST, name: str, kind: str, shadowed: set) -> bool:
    """True when EVERY binding of `name` in the block is a single-target Assign of `kind`."""
    good = set()
    for n in ast.walk(tree):
        if _target(n) == name and _kind_of(n.value, shadowed) == kind:
            good.add(id(n.targets[0]))
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, (ast.Store, ast.Del)) and id(n) not in good:
            return False
        if isinstance(n, (ast.Global, ast.Nonlocal)) and name in n.names:
            return False
        if any(getattr(n, a, None) == name for a in ("name", "arg", "asname", "rest")):
            return False
    return True


def _render(v) -> Optional[str]:
    """Deterministic literal text for a value, or None for anything not plainly renderable."""
    if v is None or type(v) in (bool, int, str):
        return repr(v)
    if type(v) is list:
        parts = [_render(e) for e in v]
        return None if None in parts else "[" + ", ".join(parts) + "]"
    if type(v) is tuple:
        parts = [_render(e) for e in v]
        if None in parts:
            return None
        return "(" + ", ".join(parts) + ("," if len(parts) == 1 else "") + ")"
    if type(v) is set:
        parts = [_render(e) for e in v]
        return None if None in parts else ("{" + ", ".join(sorted(parts)) + "}" if parts else "set()")
    if type(v) is dict:
        out = []
        for k, e in v.items():
            rk, re_ = _render(k), _render(e)
            if rk is None or re_ is None:
                return None
            out.append(rk + ": " + re_)
        return "{" + ", ".join(out) + "}"
    return None


def _execute(stmts: list, name: str):
    """Run validated statements (Assign and literal-argument method calls) in an empty namespace."""
    ns = {"__builtins__": dict(_SAFE)}
    exec(compile(ast.Module(body=list(stmts), type_ignores=[]), "<seq_fold>", "exec"), ns)
    return ns[name]


def _region(data: bytes, starts: list, stmts: list) -> tuple:
    """`(lo, hi, why)`: the whole lines of a run, or why it is left alone."""
    lo = starts[stmts[0].lineno - 1]
    hi = starts[stmts[-1].end_lineno] if stmts[-1].end_lineno < len(starts) else len(data)
    seg = data[lo:hi]
    if b"# keep" in seg or b"#keep" in seg:
        return 0, 0, "keep"
    if b"#" in seg or b"\\" in seg:
        return 0, 0, "comment"
    for s in stmts:
        pre = data[starts[s.lineno - 1]:_off(starts, s.lineno, s.col_offset)]
        end = _off(starts, s.end_lineno, s.end_col_offset)
        stop = starts[s.end_lineno] if s.end_lineno < len(starts) else len(data)
        if pre.strip(_WS) or data[end:stop].strip(_WS):
            return 0, 0, "layout"
    return lo, hi, ""


def _term(seg: bytes) -> bytes:
    m = re.search(rb"(\r\n|\r|\n)\Z", seg)
    return m.group(1) if m else b""


def _lines(data: bytes, starts: list, s: ast.AST) -> bytes:
    stop = starts[s.end_lineno] if s.end_lineno < len(starts) else len(data)
    seg = data[starts[s.lineno - 1]:stop]
    return seg if _term(seg) else seg + b"\n"


class _Ctx:
    def __init__(self, src: str, method: str, kind: str, allowed: frozenset, key: str, dead: bool) -> None:
        self.data = src.encode("utf-8")
        self.tree = ast.parse(src)
        self.starts = _starts(self.data)
        self.shadowed = _shadowed(self.tree)
        self.method, self.kind, self.allowed, self.key, self.dead = method, kind, allowed, key, dead


def _fold(c: _Ctx, lst: list, i: int) -> Optional[tuple]:
    """`(plan, why, consumed)` for `name = <literal>` followed by calls of the layer's method, else None."""
    s = lst[i]
    name = _target(s)
    if name is None or not _init_ok(s.value, c.kind, c.shadowed):
        return None
    j = i + 1
    while j < len(lst):
        g = _call_on(lst[j])
        if not g or g[0] != name or g[1] != c.method or not _args_ok(c.method, g[2]):
            break
        j += 1
    if j == i + 1:
        return None
    if j - i - 1 < MIN_RUN:
        return None, "short_run", j - i
    lo, hi, why = _region(c.data, c.starts, lst[i:j])
    if why:
        return None, why, j - i
    try:
        val = _execute(lst[i:j], name)
        text = _render(val)
        if text is None or type(val).__name__ != c.kind:
            return None, "unrenderable", j - i
        back = eval(text, {"__builtins__": dict(_SAFE)})
        if back != val or type(back) is not type(val):
            return None, "oracle_mismatch", j - i
    except Exception:
        return None, "would_raise", j - i
    indent = c.data[starts_of(c, s):_off(c.starts, s.lineno, s.col_offset)]
    new = indent + (name + " = " + text).encode("utf-8") + _term(c.data[lo:hi])
    if len(new) >= hi - lo:
        return None, "no_gain", j - i
    return (lo, hi, new, lst, i, j, ast.parse(name + " = " + text).body), "", j - i


def starts_of(c: _Ctx, s: ast.AST) -> int:
    return c.starts[s.lineno - 1]


def _run(c: _Ctx, lst: list, i: int) -> Optional[tuple]:
    """Dead-drop or parity on a run of calls on one PROVEN container, else None."""
    g0 = _call_on(lst[i])
    if not c.allowed or not g0:
        return None
    name, j = g0[0], i
    while j < len(lst):
        g = _call_on(lst[j])
        if not g or g[0] != name or g[1] not in c.allowed or not _args_ok(g[1], g[2]):
            break
        j += 1
    run = lst[i:j]
    keys = [k for k, s in enumerate(run) if _call_on(s)[1] == c.key]
    if not keys:
        return None
    if len(keys) < MIN_RUN:
        return None, "short_run", j - i
    bound = any(_target(p) == name and _kind_of(p.value, c.shadowed) == c.kind for p in lst[:i])
    if not bound or not _only_kind_bindings(c.tree, name, c.kind, c.shadowed):
        return None, "not_provable", j - i
    lo, hi, why = _region(c.data, c.starts, run)
    if why:
        return None, why, j - i
    kept = run[keys[-1]:] if c.dead else (run[:1] if len(run) % 2 else [])
    new = b"".join(_lines(c.data, c.starts, s) for s in kept)
    return (lo, hi, new, lst, i, j, kept), "", j - i


def _verify(c: _Ctx, plan: tuple) -> bool:
    lo, hi, new, lst, a, b, nodes = plan
    try:
        got = ast.dump(ast.parse((c.data[:lo] + new + c.data[hi:]).decode("utf-8")))
    except Exception:
        return False
    saved = list(lst)
    lst[a:b] = nodes
    try:
        want = ast.dump(c.tree)
    finally:
        lst[:] = saved
    return got == want


def _stmt_lists(tree: ast.AST) -> list:
    out = []
    for n in ast.walk(tree):
        for f in ("body", "orelse", "finalbody"):
            v = getattr(n, f, None)
            if isinstance(v, list) and v and isinstance(v[0], ast.stmt):
                out.append(v)
    return out


def make_transform(method: str, kind: str, *, dead: bool = False, parity: bool = False):
    """The pure transform for one layer: `src -> (new_src, edits, skipped)`."""
    allowed = frozenset(DEAD[kind]) if dead else (frozenset(("reverse",)) if parity else frozenset())
    key = "clear" if dead else "reverse"

    def transform(src: str) -> tuple:
        c = _Ctx(src, method, kind, allowed, key, dead)
        skipped: dict = {}
        plans = []
        for lst in _stmt_lists(c.tree):
            i = 0
            while i < len(lst):
                res = _fold(c, lst, i) or _run(c, lst, i)
                if res is None:
                    i += 1
                    continue
                plan, why, step = res
                if plan is not None and not _verify(c, plan):
                    plan, why = None, "verify_failed"
                if plan is None:
                    skipped[why] = skipped.get(why, 0) + 1
                else:
                    plans.append(plan)
                i += max(1, step)
        buf = bytearray(c.data)
        for lo, hi, new, *_ in sorted(plans, key=lambda p: p[0], reverse=True):
            buf[lo:hi] = new
        return bytes(buf).decode("utf-8"), len(plans), skipped
    return transform
