"""str_fold: the engine of the batch-4 strings family (24 layers, one thin module each).

Three transform makers, all pure source-to-source and all run by `code_layer.CodeLayer`:

CHAIN (`make_chain_transform`). Three or more nested calls of ONE method (`"ab".upper().upper().upper()`).
  * A str-LITERAL receiver with literal arguments is evaluated with Python's own str methods and replaced by
    `repr(result)`, only when that text is shorter. This is value-equal by construction.
  * A non-literal receiver is collapsed ONLY when the method has a proof: zfill (`zfill(a).zfill(b)` ==
    `zfill(max(a, b))`, literal int widths) and expandtabs (the first call leaves no tab, so later calls are the
    identity; literal int tab sizes). upper, lower, casefold, capitalize, title, swapcase and translate have NO such
    proof (`"ss".swapcase().swapcase()` is not identity for `"\u00df"`), so on a name they are only COUNTED
    (`skipped: not_literal`): measure-only.

CALL (`make_call_transform`). The SAME call on a literal receiver with literal arguments appears three or more
  times in one block (`"abc".startswith("a")`): each occurrence is replaced by its value, computed by calling the real
  method. A call that would raise is left alone (replacing it would hide the exception).

RUN (`make_run_transform`). Three or more consecutive statements `x.method()` on one name whose single binding is a
  known constructor earlier in the same statement list (array.array for byteswap, memoryview for release).

EVERY edit is an exact-span text edit; `ast` supplies positions only. The edited block is re-parsed and its whole
tree is compared with the original tree transformed the way the edit claims, so a precedence or syntax slip leaves the
block alone (`verify_failed`). A real comment (found with `tokenize`) in the cut region, a call inside an f-string, a
run of fewer than three, and a block that reads its own namespace are skipped.
"""
from __future__ import annotations

import ast
import io
import tokenize

import chain_fold as cf
import text_edit as te

MIN_RUN = 3                      # spec: collapsing is skipped for fewer than three
MAX_WIDTH = 10_000
MAX_TABLE = 512
CATCH = (ValueError, TypeError, OverflowError, LookupError, UnicodeError, MemoryError)


def has_comment(seg: bytes) -> bool:
    """True when the text holds a real `#` comment (a `#` inside a string does not count). Unreadable: True."""
    if b"#" not in seg:
        return False
    try:
        text = "(" + seg.decode("utf-8") + "\n)"
        return any(t.type == tokenize.COMMENT for t in tokenize.generate_tokens(io.StringIO(text).readline))
    except Exception:
        return True


def _fstring_ids(tree: ast.AST) -> set:
    out: set = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.JoinedStr):
            out.update(id(c) for c in ast.walk(n))
    return out


def _bump(d: dict, k: str, by: int = 1) -> None:
    d[k] = d.get(k, 0) + by


# ---- CHAIN: per-link evaluators (each takes the running str and one call, returns the next str) ----
def _vals(ln: ast.Call) -> list:
    out = []
    for a in ln.args:
        ok, v = cf._lit(a)
        if not ok:
            raise ValueError("arg")
        out.append(v)
    return out


def noargs_steps(method: str):
    def factory(bound: dict):
        def step(s: str, ln: ast.Call) -> str:
            if ln.args:
                raise ValueError("arg")
            return getattr(s, method)()
        return step
    return factory


def zfill_steps(bound: dict):
    def step(s: str, ln: ast.Call) -> str:
        v = _vals(ln)
        if len(v) != 1 or type(v[0]) is not int or abs(v[0]) > MAX_WIDTH:
            raise ValueError("width")
        return s.zfill(v[0])
    return step


def expandtabs_steps(bound: dict):
    def step(s: str, ln: ast.Call) -> str:
        v = _vals(ln)
        if len(v) > 1 or (v and (type(v[0]) is not int or abs(v[0]) > MAX_WIDTH)):
            raise ValueError("tabsize")
        return s.expandtabs(*v)
    return step


def _table(n: ast.AST, maketrans_ok: bool, only_maketrans: bool):
    """A translation table from a dict literal or `str.maketrans(<literals>)`; ValueError for anything else."""
    if isinstance(n, ast.Dict) and not only_maketrans:
        if len(n.keys) > MAX_TABLE or any(k is None for k in n.keys):
            raise ValueError("table")
        d = {}
        for k, v in zip(n.keys, n.values):
            ok1, kv = cf._lit(k)
            ok2, vv = cf._lit(v)
            if not (ok1 and ok2) or not (type(kv) is int or (type(kv) is str and len(kv) == 1)) \
                    or not (vv is None or type(vv) in (int, str)):
                raise ValueError("table")
            d[kv] = vv
        return d
    if (maketrans_ok and isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
            and n.func.attr == "maketrans" and isinstance(n.func.value, ast.Name) and n.func.value.id == "str"
            and not n.keywords and 1 <= len(n.args) <= 3):
        vals = []
        for a in n.args:
            if isinstance(a, ast.Constant) and type(a.value) is str:
                vals.append(a.value)
            elif isinstance(a, ast.Dict):
                vals.append(_table(a, False, False))
            else:
                raise ValueError("table")
        return str.maketrans(*vals)
    raise ValueError("table")


def translate_steps(only_maketrans: bool):
    def factory(bound: dict):
        mt_ok = "str" not in bound                   # `str` rebound in the block: its maketrans is not ours
        def step(s: str, ln: ast.Call) -> str:
            if len(ln.args) != 1:
                raise ValueError("arg")
            return s.translate(_table(ln.args[0], mt_ok, only_maketrans))
        return step
    return factory


# ---- CHAIN: provable collapse on a non-literal receiver (index of the ONE link that stays, or None) ----
def zfill_keep(links: list):
    widths = []
    for ln in links:
        if len(ln.args) != 1:
            return None
        ok, v = cf._lit(ln.args[0])
        if not ok or type(v) is not int or abs(v) > MAX_WIDTH:
            return None
        widths.append(v)
    return max(range(len(links)), key=lambda i: widths[i])


def expandtabs_keep(links: list):
    for ln in links:
        if len(ln.args) > 1:
            return None
        for a in ln.args:
            ok, v = cf._lit(a)
            if not ok or type(v) is not int or abs(v) > MAX_WIDTH:
                return None
    return 0


def _plan_chain(method, links, data, starts, step, keep_fn):
    """`((lo, hi, replacement), "")` for one chain or `(None, reason)`."""
    outer = links[-1]
    lo, hi = te.span(starts, outer)
    recv = links[0].func.value
    if isinstance(recv, ast.Constant) and type(recv.value) is str:
        s = recv.value
        try:
            for ln in links:
                s = step(s, ln)
        except CATCH:
            return None, "not_provable"
        new = repr(s).encode("utf-8")
        if len(new) >= hi - lo:
            return None, "no_gain"
        if not cf._verify(new, ast.dump(ast.Constant(value=s))):
            return None, "verify_failed"
        return (lo, hi, new), ""
    k = keep_fn(links) if keep_fn else None
    if k is None:
        return None, ("not_literal" if keep_fn is None else "not_provable")
    cuts, prev = [], None
    for j, ln in enumerate(links):
        if j == k:
            continue
        a = cf._segment_start(data, ln, starts, method)
        b = te.off(starts, ln.end_lineno, ln.end_col_offset)
        if a is None or a < lo or (prev is not None and a < prev) or cf.b32(data[a:b]):
            return None, "span"
        cuts.append((a, b))
        prev = b
    region = bytearray(data[lo:hi])
    for a, b in sorted(cuts, reverse=True):
        del region[a - lo:b - lo]
    want = ast.dump(ast.Call(func=ast.Attribute(value=recv, attr=method, ctx=ast.Load()),
                             args=links[k].args, keywords=[]))
    if not cf._verify(bytes(region), want):
        return None, "verify_failed"
    if len(region) >= hi - lo:
        return None, "no_gain"
    return (lo, hi, bytes(region)), ""


def make_chain_transform(method: str, step_factory, keep_fn=None):
    """The pure transform `src -> (new_src, edits, skipped)` for one chain method."""
    def transform(src: str) -> tuple:
        data = src.encode("utf-8")
        tree = ast.parse(src)
        starts = cf._starts(data)
        fs = _fstring_ids(tree)
        step = step_factory(te.bound_names(tree))
        skipped: dict = {}
        edits = []
        for links in cf._chains(tree, method):
            outer = links[-1]
            if len(links) < MIN_RUN:
                _bump(skipped, "short_chain")
                continue
            if id(outer) in fs:
                _bump(skipped, "fstring")
                continue
            lo, hi = te.span(starts, outer)
            if has_comment(data[lo:hi]):
                _bump(skipped, "comment")
                continue
            plan, why = _plan_chain(method, links, data, starts, step, keep_fn)
            if plan is None:
                _bump(skipped, why)
            else:
                edits.append(plan)
        if not edits:
            return src, 0, skipped
        out, k = te.apply_edits(data, edits, skipped)
        return out.decode("utf-8"), k, skipped
    return transform


# ---- CALL: the same pure call on a literal receiver, three or more times in a block ----
def _carg(n: ast.AST):
    ok, v = cf._lit(n)
    if ok:
        return v
    if isinstance(n, ast.Constant) and type(n.value) in (bool, bytes):
        return n.value
    if isinstance(n, ast.Tuple) and n.elts and all(isinstance(e, ast.Constant) and type(e.value) is str
                                                   for e in n.elts):
        return tuple(e.value for e in n.elts)
    raise ValueError("arg")


def _good(v) -> bool:
    if type(v) in (bool, int, str, bytes):
        return True
    return type(v) in (list, tuple) and all(type(e) in (str, bytes) for e in v)


def value_text(v) -> str:
    """The literal text of a value; lists and tuples without spaces (shorter, same tree)."""
    if type(v) in (list, tuple) and v and not (type(v) is tuple and len(v) == 1):
        inner = ",".join(value_text(e) for e in v)
        return "[" + inner + "]" if type(v) is list else "(" + inner + ")"
    return repr(v)


def _wrap(text: str, v, node: ast.AST, parents: dict) -> str:
    p = parents.get(id(node))
    if type(v) is int and (v < 0 or (isinstance(p, ast.Attribute) and p.value is node)):
        return "(" + text + ")"                     # `-1 ** 2` and `1.real` are different programs
    return text


def make_call_transform(method: str, recv_type: type, min_args: int, max_args: int, arg_ok=None):
    """Replace each of three or more identical `<literal>.method(<literals>)` calls by its value."""
    def transform(src: str) -> tuple:
        data = src.encode("utf-8")
        tree = ast.parse(src)
        starts = cf._starts(data)
        fs = _fstring_ids(tree)
        skipped: dict = {}
        groups: dict = {}
        for n in ast.walk(tree):
            if not cf._is_call(n, method):
                continue
            recv = n.func.value
            if not (isinstance(recv, ast.Constant) and type(recv.value) is recv_type):
                continue
            if id(n) in fs:
                _bump(skipped, "fstring")
                continue
            try:
                if not min_args <= len(n.args) <= max_args:
                    raise ValueError("arity")
                vals = [_carg(a) for a in n.args]
                if arg_ok is not None and not arg_ok(vals):
                    raise ValueError("args")
                val = getattr(recv.value, method)(*vals)
            except CATCH:
                _bump(skipped, "would_raise_or_unsupported")
                continue
            if _good(val):
                groups.setdefault(ast.dump(n), []).append((n, val))
        plans, repl, parents = [], {}, None
        for items in groups.values():
            if len(items) < MIN_RUN:
                _bump(skipped, "short_run")
                continue
            for n, val in items:
                parents = parents if parents is not None else te.parents(tree)
                lo, hi = te.span(starts, n)
                text = _wrap(value_text(val), val, n, parents)
                if has_comment(data[lo:hi]):
                    _bump(skipped, "comment")
                elif len(text) >= hi - lo:
                    _bump(skipped, "no_gain")
                else:
                    plans.append((lo, hi, text.encode("utf-8")))
                    repl[id(n)] = ast.parse(text, mode="eval").body
        if not plans:
            return src, 0, skipped
        out, k = te.apply_edits(data, plans, skipped)
        new_src = out.decode("utf-8")
        if not _same_tree(tree, new_src, repl):
            return src, 0, {**skipped, "verify_failed": 1}
        return new_src, k, skipped
    return transform


class _Subst(ast.NodeTransformer):
    def __init__(self, repl: dict) -> None:
        self.repl = repl

    def visit(self, node):
        r = self.repl.get(id(node))
        return r if r is not None else self.generic_visit(node)


def _same_tree(tree: ast.AST, new_src: str, repl: dict) -> bool:
    """The edited source parses to the original tree with each replaced call swapped for its literal."""
    try:
        want = ast.dump(_Subst(repl).visit(tree))
        return ast.dump(ast.parse(new_src)) == want
    except Exception:
        return False


# ---- RUN: three or more `x.method()` statements in a row on one name ----
_LISTS = ("body", "orelse", "finalbody")


def _run_name(st: ast.AST, method: str):
    if isinstance(st, ast.Expr) and isinstance(st.value, ast.Call):
        c = st.value
        if (isinstance(c.func, ast.Attribute) and c.func.attr == method and isinstance(c.func.value, ast.Name)
                and not c.args and not c.keywords):
            return c.func.value.id
    return None


def array_ctor(tree: ast.AST, bound: dict):
    """Accepts `array.array(...)` (after `import array`) or `array(...)` (after `from array import array`) when the
    name `array` has exactly that one binding in the block."""
    def has(kind, mod_attr):
        return any(isinstance(n, kind) and any(a.name == "array" and a.asname is None for a in n.names)
                   and (kind is ast.Import or (n.module == "array" and n.level == 0)) for n in ast.walk(tree))
    imp_mod, imp_from = has(ast.Import, None), has(ast.ImportFrom, None)
    once = bound.get("array", 0) == 1

    def check(v: ast.AST) -> bool:
        if not (once and isinstance(v, ast.Call)):
            return False
        f = v.func
        if imp_mod and isinstance(f, ast.Attribute) and f.attr == "array" and isinstance(f.value, ast.Name) \
                and f.value.id == "array":
            return True
        return imp_from and isinstance(f, ast.Name) and f.id == "array"
    return check


def memoryview_ctor(tree: ast.AST, bound: dict):
    def check(v: ast.AST) -> bool:
        return (isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id == "memoryview"
                and "memoryview" not in bound)
    return check


def _line_end(data: bytes, starts: list, line: int) -> int:
    return starts[line] if line < len(starts) else len(data)


def _plan_run(lst, i, j, x, data, starts, bound, ctor_ok, parity):
    n = j - i + 1
    if bound.get(x, 0) != 1:
        return None, "not_provable"
    if not any(isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name)
               and s.targets[0].id == x and ctor_ok(s.value) for s in lst[:i]):
        return None, "not_provable"
    keep = (n % 2) if parity else 1
    gone = lst[i + keep:j + 1]
    if not gone:
        return None, "no_gain"
    if keep == 0 and len(lst) == n:
        return None, "would_empty"
    for s in lst[i:j + 1]:
        h = data[starts[s.lineno - 1]:te.off(starts, s.lineno, s.col_offset)]
        t = data[te.off(starts, s.end_lineno, s.end_col_offset):_line_end(data, starts, s.end_lineno)]
        if h.strip() or t.strip():
            return None, "span"
    first = lst[i]
    lo = _line_end(data, starts, first.end_lineno) if keep else starts[first.lineno - 1]
    hi = _line_end(data, starts, lst[j].end_lineno)
    if lo >= hi or b"#" in data[starts[first.lineno - 1]:hi]:
        return None, "comment_or_span"
    return ((lo, hi, b""), {id(s) for s in gone}), ""


def make_run_transform(method: str, ctor_factory, parity: bool):
    """parity True: N statements become N mod 2 (an involution). False: the run keeps exactly one (idempotent)."""
    def transform(src: str) -> tuple:
        data = src.encode("utf-8")
        tree = ast.parse(src)
        if te.uses_dynamic_names(tree):
            return src, 0, {"dynamic": 1}
        starts = cf._starts(data)
        bound = te.bound_names(tree)
        ctor_ok = ctor_factory(tree, bound)
        skipped: dict = {}
        edits, gone = [], set()
        for node in ast.walk(tree):
            for fld in _LISTS:
                lst = getattr(node, fld, None)
                if not (isinstance(lst, list) and lst and isinstance(lst[0], ast.stmt)):
                    continue
                i = 0
                while i < len(lst):
                    x = _run_name(lst[i], method)
                    if x is None:
                        i += 1
                        continue
                    j = i
                    while j + 1 < len(lst) and _run_name(lst[j + 1], method) == x:
                        j += 1
                    if j - i + 1 < MIN_RUN:
                        _bump(skipped, "short_run")
                    else:
                        plan, why = _plan_run(lst, i, j, x, data, starts, bound, ctor_ok, parity)
                        if plan is None:
                            _bump(skipped, why)
                        else:
                            edits.append(plan[0])
                            gone |= plan[1]
                    i = j + 1
        if not edits:
            return src, 0, skipped
        out, _k = te.apply_edits(data, edits, skipped)
        new_src = out.decode("utf-8")
        for node in ast.walk(tree):
            for fld in _LISTS:
                lst = getattr(node, fld, None)
                if isinstance(lst, list) and lst and isinstance(lst[0], ast.stmt):
                    setattr(node, fld, [s for s in lst if id(s) not in gone])
        try:
            if ast.dump(ast.parse(new_src)) != ast.dump(tree):
                return src, 0, {**skipped, "verify_failed": 1}
        except Exception:
            return src, 0, {**skipped, "verify_failed": 1}
        return new_src, len(gone), skipped
    return transform


# ---- small hooks used by single layers ----
_DECODERS = frozenset(("utf-8", "utf8", "ascii", "latin-1", "latin1"))


def decode_ok(vals: list) -> bool:
    """`bytes.decode()` or `.decode(<enc>)` with a whitelisted encoding and the default strict errors."""
    return not vals or (type(vals[0]) is str and vals[0].lower() in _DECODERS)


def with_maketrans_count(fold):
    """Wrap a chain transform: also COUNT groups of three or more identical `str.maketrans(<literals>)` calls.
    There is no sound shorter rewrite for those (a shared name would be a new name), so they are measure-only
    (`skipped: repeated_maketrans`)."""
    def transform(src: str) -> tuple:
        new, k, skipped = fold(src)
        seen: dict = {}
        for n in ast.walk(ast.parse(src)):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "maketrans"
                    and isinstance(n.func.value, ast.Name) and n.func.value.id == "str" and not n.keywords
                    and all(isinstance(a, (ast.Constant, ast.Dict)) for a in n.args)):
                seen[ast.dump(n)] = seen.get(ast.dump(n), 0) + 1
        hits = sum(1 for c in seen.values() if c >= MIN_RUN)
        if hits:
            skipped = {**skipped, "repeated_maketrans": hits}
        return new, k, skipped
    return transform
