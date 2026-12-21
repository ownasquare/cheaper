"""container_fold: the statement-run engine for the batch 4 container layers (lists, sets, dicts, deque, Counter).

It reuses the helpers of `seq_fold` (positions, `_region`, `_verify`, literal tests) and leaves that module untouched, so
every existing layer behaves exactly as before. A layer is a spec handed to `make_transform`; the transform is
`src -> (new_src, edits, skipped)` like every code layer. Rewrites, each proved before it is applied:

FOLD   `name = <literal>` then three or more ops of the layer on that name: the ORIGINAL statements are executed, the final
       value is rendered as one literal, evaluated and compared; used only when shorter. `deque`/`Counter` are trusted only
       when the block has `from collections import deque` (or Counter) and nothing else binds the name.
DEAD   a deque `.clear()` run: everything before the last clear (non-raising ops only) is dead.
MERGE  three or more consecutive ops on a PROVEN container become one op with the combined operand (union, intersection,
       concatenation, count sum, extendleft). The first op's syntax is kept, so aliasing never changes.
IDEM   three or more identical `.sort()` calls on a closed-world literal list keep the first.
CONST  `.index/.count/.get` of a literal that is never mutated, repeated three times, become the value.
COPY   a chain of three or more `.copy()` assignments drops the intermediate names that nothing else uses.
Any comment (`# keep`), backslash, odd layout or faulting execution leaves the sequence alone. Edits are exact-span text
edits; each is re-parsed and its ast compared with the expected tree. Kill switches live in the thin layer modules.
"""
from __future__ import annotations

import ast
import copy
from collections import Counter, deque
from functools import reduce

import seq_fold as sf

MIN_RUN = 3
EXTRA = ("deque", "Counter")
_NS = {"set": set, "list": list, "dict": dict, "deque": deque, "Counter": Counter}
_ITER = (ast.List, ast.Tuple, ast.Set)
_BIN = {"update": ast.BitOr, "intersection_update": ast.BitAnd, "difference_update": ast.Sub,
        "symmetric_difference_update": ast.BitXor}
_SYM = {"update": "|", "intersection_update": "&", "difference_update": "-", "symmetric_difference_update": "^"}
_PURE = {"update": "union", "intersection_update": "intersection", "difference_update": "difference",
         "symmetric_difference_update": "symmetric_difference"}


def _trusted(tree: ast.AST, nm: str) -> bool:
    """`deque`/`Counter` is collections' own: one `from collections import nm` and no other binding."""
    good = other = 0
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom):
            for a in n.names:
                if (a.asname or a.name) == nm:
                    if n.module == "collections" and not n.level and a.asname is None:
                        good += 1
                    else:
                        other += 1
        elif isinstance(n, ast.Import):
            other += sum(1 for a in n.names if (a.asname or a.name.split(".")[0]) == nm)
        elif isinstance(n, ast.Name) and n.id == nm and isinstance(n.ctx, (ast.Store, ast.Del)):
            other += 1
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == nm:
            other += 1
        elif (isinstance(n, ast.arg) and n.arg == nm) or (isinstance(n, ast.ExceptHandler) and n.name == nm):
            other += 1
        elif isinstance(n, (ast.Global, ast.Nonlocal)) and nm in n.names:
            other += 1
    return good == 1 and other == 0


class Ctx:
    def __init__(self, src: str, spec: dict) -> None:
        self.data = src.encode("utf-8")
        self.tree = ast.parse(src)
        self.starts = sf._starts(self.data)
        self.kind = spec["kind"]
        self.opinfo = spec["opinfo"]
        self.shadowed = sf._shadowed(self.tree) | {n for n in EXTRA if not _trusted(self.tree, n)}
        self.extra = set()                  # target Names of recognised op statements: they keep the kind
        for n in ast.walk(self.tree):
            if isinstance(n, (ast.Assign, ast.AugAssign)) and self.opinfo(n):
                self.extra.add(id(n.target if isinstance(n, ast.AugAssign) else n.targets[0]))


def kind_of(v: ast.AST, shadowed: set):
    if isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id in EXTRA and v.func.id not in shadowed:
        return v.func.id
    return sf._kind_of(v, shadowed)


def only_kind(c: Ctx, name: str, kind: str) -> bool:
    """Every binding of `name` in the block is an Assign of `kind` (or an op statement that keeps the kind)."""
    good = set(c.extra)
    for n in ast.walk(c.tree):
        if sf._target(n) == name and kind_of(n.value, c.shadowed) == kind:
            good.add(id(n.targets[0]))
    for n in ast.walk(c.tree):
        if isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, (ast.Store, ast.Del)) and id(n) not in good:
            return False
        if isinstance(n, (ast.Global, ast.Nonlocal)) and name in n.names:
            return False
        if any(getattr(n, a, None) == name for a in ("name", "arg", "asname", "rest")):
            return False
    return True


def proven(c: Ctx, lst: list, i: int, name: str, kind: str) -> bool:
    return any(sf._target(p) == name and kind_of(p.value, c.shadowed) == kind for p in lst[:i]) and only_kind(c, name, kind)


def init_ok(c: Ctx, v: ast.AST) -> bool:
    if c.kind not in EXTRA:
        return sf._init_ok(v, c.kind, c.shadowed)
    if not (isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id == c.kind
            and c.kind not in c.shadowed and not v.keywords and len(v.args) <= 1):
        return False
    a = v.args[0] if v.args else None
    return a is None or (sf._lit(a) and (isinstance(a, (ast.List, ast.Tuple, ast.Constant))
                                         or (c.kind == "Counter" and isinstance(a, ast.Dict))))


def render(v):
    if type(v) is deque or type(v) is Counter:
        t = sf._render(list(v) if type(v) is deque else dict(v))
        return None if t is None else (type(v).__name__ + "(" + ("" if not v else t) + ")")
    return sf._render(v)


def execute(stmts: list, name: str):
    ns = {"__builtins__": dict(_NS)}
    exec(compile(ast.Module(body=list(stmts), type_ignores=[]), "<container_fold>", "exec"), ns)
    return ns[name]


def ok_iter(a: ast.AST) -> bool:
    """A pure literal iterable operand: list, tuple, set or string literal."""
    return (isinstance(a, _ITER) and sf._lit(a)) or (isinstance(a, ast.Constant) and type(a.value) is str)


def _counts(a: ast.AST) -> bool:
    return (isinstance(a, ast.Dict) and sf._lit(a) and all(sf._int(x) for x in a.values)) or ok_iter(a)


def _sort_args(a: list, k: list) -> bool:
    return not a and (not k or (len(k) == 1 and k[0].arg == "reverse" and isinstance(k[0].value, ast.Constant)
                                and type(k[0].value.value) is bool))


# method -> validator(args, keywords) for the expression-statement ops of the list, dict, deque and Counter layers
ARGS = {
    "sort": _sort_args,
    "extend": lambda a, k: len(a) == 1 and not k and ok_iter(a[0]),
    "list_extend": lambda a, k: len(a) == 1 and not k and isinstance(a[0], (ast.List, ast.Tuple)) and sf._lit(a[0]),
    "pop": lambda a, k: not k and len(a) <= 1 and (not a or sf._int(a[0])),
    "popitem": lambda a, k: not a and not k,
    "clear": lambda a, k: not a and not k,
    "popleft": lambda a, k: not a and not k,
    "rotate": lambda a, k: not k and len(a) <= 1 and (not a or sf._int(a[0])),
    "append": lambda a, k: len(a) == 1 and not k and sf._lit(a[0]),
    "appendleft": lambda a, k: len(a) == 1 and not k and sf._lit(a[0]),
    "counter_update": lambda a, k: len(a) == 1 and not k and _counts(a[0]),
    "set_update": lambda a, k: len(a) == 1 and not k and ok_iter(a[0]),
}


def method_op(method: str, key: str = ""):
    """opinfo for expression statements `name.<method>(args)`: `(name, method)` or None."""
    ok = ARGS[key or method]

    def info(s: ast.AST):
        g = sf._call_on(s)
        return (g[0], method) if g and g[1] == method and ok(g[2].args, g[2].keywords) else None
    return info


def set_op(meth: str, forms: str):
    """opinfo for a set operation. forms: m `s.meth(x)`, a `s |= {..}`, p `s = s.union(x)`, b `s = s | {..}`."""
    def info(s: ast.AST):
        if "m" in forms:
            g = sf._call_on(s)
            if g and g[1] == meth and ARGS["set_update"](g[2].args, g[2].keywords):
                return g[0], "m"
        if "a" in forms and isinstance(s, ast.AugAssign) and isinstance(s.target, ast.Name) \
                and isinstance(s.op, _BIN[meth]) and isinstance(s.value, ast.Set) and sf._lit(s.value):
            return s.target.id, "a"
        n = sf._target(s)
        v = s.value if n else None
        if "p" in forms and isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute) and v.func.attr == _PURE[meth] \
                and isinstance(v.func.value, ast.Name) and v.func.value.id == n \
                and ARGS["set_update"](v.args, v.keywords):
            return n, "p"
        if "b" in forms and isinstance(v, ast.BinOp) and isinstance(v.op, _BIN[meth]) and isinstance(v.left, ast.Name) \
                and v.left.id == n and isinstance(v.right, ast.Set) and sf._lit(v.right):
            return n, "b"
        return None
    return info


def _indent(c: Ctx, s: ast.AST) -> bytes:
    return c.data[c.starts[s.lineno - 1]:sf._off(c.starts, s.lineno, s.col_offset)]


def _plan(c: Ctx, lst: list, i: int, j: int, lo: int, hi: int, text: str):
    """Plan replacing statements lst[i:j] with one statement, only when shorter."""
    new = _indent(c, lst[i]) + text.encode("utf-8") + sf._term(c.data[lo:hi])
    if len(new) >= hi - lo:
        return None, "no_gain", j - i
    return (lo, hi, new, lst, i, j, ast.parse(text).body), "", j - i


def fold(c: Ctx, lst: list, i: int):
    s = lst[i]
    name = sf._target(s)
    if name is None or not init_ok(c, s.value):
        return None
    j = i + 1
    while j < len(lst) and (c.opinfo(lst[j]) or (None,))[0] == name:
        j += 1
    if j == i + 1:
        return None
    if j - i - 1 < MIN_RUN:
        return None, "short_run", j - i
    lo, hi, why = sf._region(c.data, c.starts, lst[i:j])
    if why:
        return None, why, j - i
    try:
        val = execute(lst[i:j], name)
        text = render(val)
        if text is None or type(val).__name__ != c.kind:
            return None, "unrenderable", j - i
        back = eval(text, {"__builtins__": dict(_NS)})
        if back != val or type(back) is not type(val):
            return None, "oracle_mismatch", j - i
    except Exception:
        return None, "would_raise", j - i
    return _plan(c, lst, i, j, lo, hi, name + " = " + text)


def dead(c: Ctx, lst: list, i: int, allowed: tuple):
    """A `.clear()` run on a proven container: everything before the last clear is dead (allowed ops never raise)."""
    g0 = sf._call_on(lst[i])
    if not g0:
        return None
    name, j = g0[0], i
    while j < len(lst):
        g = sf._call_on(lst[j])
        if not g or g[0] != name or g[1] not in allowed or not ARGS[g[1]](g[2].args, g[2].keywords):
            break
        j += 1
    run = lst[i:j]
    keys = [k for k, s in enumerate(run) if sf._call_on(s)[1] == "clear"]
    if not keys:
        return None
    if len(keys) < MIN_RUN:
        return None, "short_run", j - i
    if not proven(c, lst, i, name, c.kind):
        return None, "not_provable", j - i
    lo, hi, why = sf._region(c.data, c.starts, run)
    if why:
        return None, why, j - i
    kept = run[keys[-1]:]
    return (lo, hi, b"".join(sf._lines(c.data, c.starts, s) for s in kept), lst, i, j, kept), "", j - i


def arg_of(s: ast.AST) -> ast.AST:
    if isinstance(s, ast.Expr):
        return s.value.args[0]
    if isinstance(s, ast.AugAssign):
        return s.value
    return s.value.args[0] if isinstance(s.value, ast.Call) else s.value.right


def merge(c: Ctx, lst: list, i: int, combine, emit):
    """Three or more consecutive ops of one form on a PROVEN container become one op with the combined operand."""
    g0 = c.opinfo(lst[i])
    if not g0:
        return None
    j = i
    while j < len(lst) and c.opinfo(lst[j]) == g0:
        j += 1
    if j - i < MIN_RUN:
        return None, "short_run", j - i
    if not proven(c, lst, i, g0[0], c.kind):
        return None, "not_provable", j - i
    run = lst[i:j]
    lo, hi, why = sf._region(c.data, c.starts, run)
    if why:
        return None, why, j - i
    try:
        text = combine([ast.literal_eval(arg_of(s)) for s in run], g0[1])
    except Exception:
        return None, "would_raise", j - i
    if text is None:
        return None, "unrenderable", j - i
    return _plan(c, lst, i, j, lo, hi, emit(g0[0], g0[1], text))


def cat_list(vals: list, form: str):
    out: list = []
    for v in vals:
        out.extend(v)
    return sf._render(out)


def cat_single(vals: list, form: str):
    return sf._render(list(vals))


def count_sum(vals: list, form: str):
    acc: Counter = Counter()
    for v in vals:
        acc.update(v)
    return sf._render(dict(acc))


def set_combine(meth: str):
    def combine(vals: list, form: str):
        sets = [set(v) for v in vals]
        if meth == "update" or meth == "difference_update":
            out = set().union(*sets)
        elif meth == "intersection_update":
            out = reduce(lambda a, b: a & b, sets)
        else:
            out = reduce(lambda a, b: a ^ b, sets)
        return sf._render(out)
    return combine


def set_emit(meth: str):
    def emit(name: str, form: str, text: str) -> str:
        if form == "m":
            return f"{name}.{meth}({text})"
        if form == "a":
            return f"{name} {_SYM[meth]}= {text}"
        if form == "p":
            return f"{name} = {name}.{_PURE[meth]}({text})"
        return f"{name} = {name} {_SYM[meth]} {text}"
    return emit


def closed_world(tree: ast.AST, name: str, safe: frozenset, litkind) -> bool:
    """`name` has ONE binding (a pure literal of `litkind`) and every other mention is the receiver of a `safe` method
    called with pure literal arguments only: nothing outside the block's own literals can reach the container."""
    stores, ok = 0, set()
    for n in ast.walk(tree):
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)
                and n.func.value.id == name and n.func.attr in safe and all(sf._lit(a) for a in n.args)
                and all(k.arg and sf._lit(k.value) for k in n.keywords)):
            ok.add(id(n.func.value))
        elif sf._target(n) == name and isinstance(n.value, litkind) and sf._lit(n.value):
            stores += 1
            ok.add(id(n.targets[0]))
        if isinstance(n, (ast.Global, ast.Nonlocal)) and name in n.names:
            return False
        if any(getattr(n, a, None) == name for a in ("name", "arg", "asname", "rest")):
            return False
    if any(isinstance(n, ast.Name) and n.id == name and id(n) not in ok for n in ast.walk(tree)):
        return False
    return stores == 1


_SORT_SAFE = frozenset(("sort", "reverse", "append", "extend", "insert", "index", "count"))


def idem(c: Ctx, lst: list, i: int):
    """Three or more IDENTICAL `.sort(...)` calls on a closed-world literal list: the later ones are no-ops."""
    g = sf._call_on(lst[i])
    if not g or g[1] != "sort" or not ARGS["sort"](g[2].args, g[2].keywords):
        return None
    name, key, j = g[0], ast.dump(g[2]), i + 1
    while j < len(lst):
        h = sf._call_on(lst[j])
        if not h or h[0] != name or ast.dump(h[2]) != key:
            break
        j += 1
    if j - i < MIN_RUN:
        return None, "short_run", j - i
    if not closed_world(c.tree, name, _SORT_SAFE, ast.List):
        return None, "not_provable", j - i
    lo, hi, why = sf._region(c.data, c.starts, lst[i:j])
    if why:
        return None, why, j - i
    return (lo, hi, sf._lines(c.data, c.starts, lst[i]), lst, i, j, [lst[i]]), "", j - i


def make_transform(spec: dict):
    """spec: kind, opinfo, and any of dead=(allowed ops), merge=(combine, emit), idem=True."""
    def transform(src: str) -> tuple:
        c = Ctx(src, spec)
        skipped: dict = {}
        plans = []
        for lst in sf._stmt_lists(c.tree):
            i = 0
            while i < len(lst):
                res = fold(c, lst, i)
                if res is None and spec.get("dead"):
                    res = dead(c, lst, i, spec["dead"])
                if res is None and spec.get("merge"):
                    res = merge(c, lst, i, *spec["merge"])
                if res is None and spec.get("idem"):
                    res = idem(c, lst, i)
                if res is None:
                    i += 1
                    continue
                plan, why, step = res
                if plan is not None and not sf._verify(c, plan):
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


def _pos(n: ast.AST) -> tuple:
    return n.lineno, n.col_offset, n.end_lineno, n.end_col_offset


def _swap(tree: ast.AST, pos: tuple, new: ast.AST) -> bool:
    for p in ast.walk(tree):
        for f, v in ast.iter_fields(p):
            for k, e in enumerate(v if isinstance(v, list) else [v]):
                if isinstance(e, ast.Call) and _pos(e) == pos:
                    if isinstance(v, list):
                        v[k] = new
                    else:
                        setattr(p, f, new)
                    return True
    return False


def _immutable(v) -> bool:
    return v is None or type(v) in (int, str, bool) or (type(v) is tuple and all(_immutable(e) for e in v))


_READ = frozenset(("index", "count", "get"))


def make_const(method: str, litkind):
    """`name.<method>(<literal>)` on a never-mutated literal container, repeated three times: the value itself."""
    def transform(src: str) -> tuple:
        data, tree = src.encode("utf-8"), ast.parse(src)
        starts, skipped, edits = sf._starts(data), {}, []
        fstr = {id(m) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for m in ast.walk(n)}
        binds: dict = {}
        for n in ast.walk(tree):
            t = sf._target(n)
            if t and isinstance(n.value, litkind) and sf._lit(n.value):
                binds.setdefault(t, []).append(n)
        groups: dict = {}
        for n in ast.walk(tree):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == method
                    and isinstance(n.func.value, ast.Name) and n.func.value.id in binds and id(n) not in fstr
                    and not n.keywords and (len(n.args) == 1 or (method == "get" and len(n.args) == 2))
                    and all(sf._lit(a) for a in n.args)):
                groups.setdefault((n.func.value.id, ast.dump(n)), []).append(n)
        for (name, _), calls in groups.items():
            if len(calls) < MIN_RUN:
                skipped["short_run"] = skipped.get("short_run", 0) + 1
                continue
            if len(binds[name]) != 1 or not closed_world(tree, name, _READ, litkind):
                skipped["not_provable"] = skipped.get("not_provable", 0) + 1
                continue
            try:
                box = ast.literal_eval(binds[name][0].value)
                args = [ast.literal_eval(a) for a in calls[0].args]
                if method == "get" and len(args) == 1 and args[0] not in box:
                    skipped["missing_key"] = skipped.get("missing_key", 0) + 1
                    continue
                val = getattr(box, method)(*args)
            except Exception:
                skipped["would_raise"] = skipped.get("would_raise", 0) + 1
                continue
            text = sf._render(val) if _immutable(val) else None
            if text is None:
                skipped["unrenderable"] = skipped.get("unrenderable", 0) + 1
                continue
            edits += [(sf._off(starts, n.lineno, n.col_offset), sf._off(starts, n.end_lineno, n.end_col_offset), text, n)
                      for n in calls]
        buf, done = bytearray(data), 0
        for lo, hi, text, n in sorted(edits, key=lambda e: e[0], reverse=True):
            seg = data[lo:hi]
            if len(text) >= len(seg) or b"#" in seg or b"\\" in seg:
                skipped["no_gain"] = skipped.get("no_gain", 0) + 1
                continue
            try:
                got = ast.dump(ast.parse((data[:lo] + text.encode("utf-8") + data[hi:]).decode("utf-8")))
                t2 = ast.parse(src)
                if not _swap(t2, _pos(n), ast.parse(text, mode="eval").body) or ast.dump(t2) != got:
                    raise ValueError
            except Exception:
                skipped["verify_failed"] = skipped.get("verify_failed", 0) + 1
                continue
            buf[lo:hi] = text.encode("utf-8")
            done += 1
        return bytes(buf).decode("utf-8"), done, skipped
    return transform


def _cp(s: ast.AST):
    """`(target, source)` for `t = s.copy()`."""
    t = sf._target(s) if isinstance(s, ast.Assign) else None
    v = s.value if t else None
    if (isinstance(v, ast.Call) and not v.args and not v.keywords and isinstance(v.func, ast.Attribute)
            and v.func.attr == "copy" and isinstance(v.func.value, ast.Name)):
        return t, v.func.value.id
    return None


def _private(tree: ast.AST, nm: str) -> bool:
    """`nm` appears in the block only as its own store and one load: nothing else can read it."""
    if sum(1 for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id == nm) != 2:
        return False
    return not any((isinstance(n, (ast.Global, ast.Nonlocal)) and nm in n.names)
                   or any(getattr(n, a, None) == nm for a in ("name", "arg", "asname", "rest")) for n in ast.walk(tree))


def copy_transform(src: str) -> tuple:
    """`b = a.copy(); c = b.copy(); d = c.copy()` becomes `d = a.copy()` when b and c are used nowhere else and `a`
    is a proven list, set or dict (a shallow copy of a shallow copy equals a shallow copy of the original)."""
    c = Ctx(src, {"kind": "list", "opinfo": lambda s: None})
    skipped: dict = {}
    plans = []
    for lst in sf._stmt_lists(c.tree):
        i = 0
        while i < len(lst):
            a = _cp(lst[i])
            if not a or a[0] == a[1]:
                i += 1
                continue
            names, j = [a[0]], i + 1
            while j < len(lst):
                b = _cp(lst[j])
                if not b or b[1] != names[-1] or b[0] in names or b[0] == a[1]:
                    break
                names.append(b[0])
                j += 1
            step = j - i
            why = ""
            if step < MIN_RUN:
                why = "short_run"
            elif not any(proven(c, lst, i, a[1], k) for k in sf.KINDS):
                why = "not_provable"
            elif not all(_private(c.tree, nm) for nm in names[:-1]):
                why = "name_used"
            else:
                lo, hi, why = sf._region(c.data, c.starts, lst[i:j])
                if not why:
                    plan, why, _ = _plan(c, lst, i, j, lo, hi, f"{names[-1]} = {a[1]}.copy()")
                    if plan is not None and not sf._verify(c, plan):
                        plan, why = None, "verify_failed"
                    if plan is not None:
                        plans.append(plan)
            if why:
                skipped[why] = skipped.get(why, 0) + 1
            i += max(1, step)
    buf = bytearray(c.data)
    for lo, hi, new, *_ in sorted(plans, key=lambda p: p[0], reverse=True):
        buf[lo:hi] = new
    return bytes(buf).decode("utf-8"), len(plans), skipped


def _meth(m: str):
    return lambda name, form, text: f"{name}.{m}({text})"


def _repeat(vals: list, form: str):
    """Identical operands repeated: `x.extend(<literal> * n)` (list, tuple and str repeat like the calls do)."""
    if any(v != vals[0] or type(v) is not type(vals[0]) for v in vals) or type(vals[0]) not in (list, tuple, str):
        return None
    t = sf._render(vals[0]) if type(vals[0]) is not str else repr(vals[0])
    return None if t is None else f"{t} * {len(vals)}"


def _set(meth: str, forms: str) -> dict:
    return {"kind": "set", "opinfo": set_op(meth, forms), "merge": (set_combine(meth), set_emit(meth))}


_DEAD_DEQUE = ("clear", "append", "appendleft", "extend", "rotate")
SPECS = {
    "sort_collapse": {"kind": "list", "opinfo": method_op("sort"), "idem": True},
    "extend_iter_collapse": {"kind": "list", "opinfo": method_op("extend"), "merge": (_repeat, _meth("extend"))},
    "list_extend_collapse": {"kind": "list", "opinfo": method_op("extend", "list_extend"),
                             "merge": (cat_list, _meth("extend"))},
    "list_pop_collapse": {"kind": "list", "opinfo": method_op("pop")},
    "set_update_collapse": _set("update", "m"),
    "set_union_collapse": _set("update", "apb"),
    "set_intersection_collapse": _set("intersection_update", "mapb"),
    "set_difference_collapse": _set("difference_update", "mapb"),
    "set_symdiff_collapse": _set("symmetric_difference_update", "mapb"),
    "popitem_collapse": {"kind": "dict", "opinfo": method_op("popitem")},
    "deque_clear_collapse": {"kind": "deque", "opinfo": method_op("clear"), "dead": _DEAD_DEQUE},
    "deque_appendleft_collapse": {"kind": "deque", "opinfo": method_op("appendleft"),
                                  "merge": (cat_single, _meth("extendleft"))},
    "deque_append_collapse": {"kind": "deque", "opinfo": method_op("append"), "merge": (cat_single, _meth("extend"))},
    "deque_rotate_collapse": {"kind": "deque", "opinfo": method_op("rotate")},
    "deque_popleft_collapse": {"kind": "deque", "opinfo": method_op("popleft")},
    "counter_update_collapse": {"kind": "Counter", "opinfo": method_op("update", "counter_update"),
                                "merge": (count_sum, _meth("update"))},
}


def transform_for(layer: str):
    """The pure `src -> (new_src, edits, skipped)` transform of one batch 4 container layer."""
    if layer == "copy_collapse":
        return copy_transform
    if layer in ("index_collapse", "count_collapse"):
        return make_const(layer.split("_")[0], ast.List)
    if layer == "dict_get_collapse":
        return make_const("get", ast.Dict)
    return make_transform(SPECS[layer])
