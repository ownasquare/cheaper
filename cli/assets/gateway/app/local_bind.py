"""local_bind: the shared engine of pure_collapse, attr_collapse, sub_collapse and method_collapse.

SPEC: the same pure call / attribute chain / constant-index subscript / pure method call on the same receiver repeated
at least THREE times inside one straight-line run of one function body. The first copy stays; later copies become a
short local name.

WIRE FORM (sound by construction): the first copy is wrapped in an assignment expression, `(_pc1 := len(self.items))`,
which evaluates exactly where the original did, so ordering, short-circuiting and exceptions are unchanged. Every later
copy becomes `_pc1`. The model reads the same code with fewer characters; nothing refers to text outside the block.

WHEN IT APPLIES (every guard is checked, otherwise the repeats are only COUNTED in skipped["measured_repeat"]):
  * the occurrences sit in one maximal run of simple statements (Expr, Assign, AugAssign, AnnAssign, Return, Assert,
    Raise) of one statement list of one function (nested defs are separate functions);
  * the first copy is evaluated unconditionally (not under and/or, a conditional expression, a chained comparison,
    a lambda, a comprehension or an f-string), later copies sit in LATER statements;
  * from the first statement to the last replaced copy: no assignment to a name the expression reads (this includes the
    receiver), no attribute or subscript store, no delete, no await/yield/walrus/lambda/comprehension, and no call
    that is not on the pure allowlist (builtins such as len/abs/str, math.sqrt, str methods). Any other call could
    mutate the receiver, so the group is measure-only;
  * the function has no `global`/`nonlocal`; the block has no `# mutable` marker; the allowlisted builtin names are not
    rebound in the block; the new name is not used anywhere in the block; the net gain is at least 8 characters.
  * between the first statement and the last replaced copy there is also no augmented assignment to a bare name that may
    be another reference to a container, no `.get` on an object other than the one being read, and no `inplace=` keyword;
    the first copy is not in an `assert` (`python -O` removes it) or an annotation (not evaluated for a local); after a
    `from x import *` no bare name or `math` is known to be the builtin.
The rewrite is local to ONE block, so it is a pure function of that block and prefix-stable between turns.
"""
from __future__ import annotations

import ast
import re

import repeat_detect as rd
import text_edit as te

_FN = (ast.FunctionDef, ast.AsyncFunctionDef)
_SIMPLE = (ast.Expr, ast.Assign, ast.AugAssign, ast.AnnAssign, ast.Return, ast.Assert, ast.Raise)
_PURE_FUNCS = frozenset(("len", "abs", "int", "float", "str", "bool", "repr", "round", "hash", "ord", "chr", "hex", "bin",
                         "oct", "isinstance", "divmod", "ascii"))
_MINMAX = frozenset(("min", "max"))                 # pure only with two or more scalar arguments (one could be an iterator)
_MATH = frozenset(("sqrt", "floor", "ceil", "log", "log2", "log10", "exp", "sin", "cos", "tan", "fabs", "isqrt", "pow",
                   "hypot", "atan", "atan2", "trunc"))
PURE_METHODS = frozenset(("upper", "lower", "strip", "lstrip", "rstrip", "title", "casefold", "capitalize", "swapcase",
                          "startswith", "endswith", "find", "rfind", "count", "index", "isdigit", "isalpha", "isalnum",
                          "isspace", "islower", "isupper", "encode", "decode", "format", "join", "replace", "zfill",
                          "ljust", "rjust", "center", "removeprefix", "removesuffix", "get", "hex"))
PREFIX = {"pure": "_pc", "attr": "_ac", "sub": "_sc", "method": "_mc"}
MIN_NET = 8
_MUTABLE = re.compile(r"#[^\n]*\bmutable\b", re.I)
_BAD_ALL = (ast.Await, ast.Yield, ast.YieldFrom, ast.NamedExpr, ast.Lambda, ast.GeneratorExp, ast.ListComp, ast.SetComp,
            ast.DictComp)
_NO_REPLACE = (ast.Lambda, ast.GeneratorExp, ast.ListComp, ast.SetComp, ast.DictComp, ast.JoinedStr, ast.FormattedValue)


class _Ctx:
    def __init__(self, tree) -> None:
        self.bound = te.bound_names(tree)
        imp = any(isinstance(n, ast.Import) and any(a.name == "math" and a.asname is None for a in n.names)
                  for n in ast.walk(tree))
        self.star = self.bound.get("*", 0) > 0            # `from x import *` can rebind any builtin or `math`
        self.math = imp and self.bound.get("math", 0) == 1 and not self.star


def _chain(n) -> bool:
    while isinstance(n, ast.Attribute):
        n = n.value
    return isinstance(n, ast.Name)


def _simple(n, cx) -> bool:
    if isinstance(n, (ast.Constant, ast.Name)):
        return True
    if isinstance(n, ast.Attribute):
        return _simple(n.value, cx)
    if isinstance(n, ast.Subscript):
        return _simple(n.value, cx) and _simple(n.slice, cx)
    if isinstance(n, ast.UnaryOp):
        return _simple(n.operand, cx)
    if isinstance(n, ast.BinOp):
        return _simple(n.left, cx) and _simple(n.right, cx)
    if isinstance(n, ast.Tuple):
        return all(_simple(e, cx) for e in n.elts)
    if isinstance(n, ast.Call):
        return pure_call(n, cx) or pure_method(n, cx)
    return False


def _args_ok(n, cx) -> bool:
    return all(_simple(a, cx) for a in n.args) and all(k.arg is not None and _simple(k.value, cx) for k in n.keywords)


def pure_call(n, cx) -> bool:
    if not isinstance(n, ast.Call):
        return False
    f = n.func
    if isinstance(f, ast.Name) and cx.bound.get(f.id, 0) == 0 and not cx.star:
        if not (f.id in _PURE_FUNCS or (f.id in _MINMAX and len(n.args) >= 2 and not n.keywords)):
            return False
    elif not (isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id == "math"
              and f.attr in _MATH and cx.math):
        return False
    return _args_ok(n, cx)


def pure_method(n, cx) -> bool:
    f = n.func if isinstance(n, ast.Call) else None
    return (isinstance(f, ast.Attribute) and f.attr in PURE_METHODS and _simple(f.value, cx) and _args_ok(n, cx))


def is_cand(kind, n, cx, par) -> bool:
    if kind == "pure":
        return pure_call(n, cx)
    if kind == "method":
        return pure_method(n, cx)
    if kind == "attr":
        p = par.get(id(n))
        return (isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load) and _chain(n)
                and not (isinstance(p, ast.Call) and p.func is n))
    if kind == "sub":
        return (isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Load) and _chain(n.value)
                and isinstance(n.slice, (ast.Constant, ast.Name)))
    return False


def _anc(n, par, stmt):
    while n is not stmt:
        n = par[id(n)]
        yield n


def later_ok(n, par, stmt) -> bool:
    return not any(isinstance(a, _NO_REPLACE) for a in _anc(n, par, stmt))


def first_ok(n, par, stmt) -> bool:
    if not later_ok(n, par, stmt):
        return False
    if isinstance(stmt, ast.Assert) and stmt.msg is not None and any(x is n for x in ast.walk(stmt.msg)):
        return False
    for a in _anc(n, par, stmt):
        if isinstance(a, (ast.BoolOp, ast.IfExp, ast.NamedExpr, ast.Await, ast.Yield, ast.YieldFrom)):
            return False
        if isinstance(a, ast.Compare) and len(a.ops) > 1:
            return False
    return True


def _frozen(v) -> bool:
    """A literal that no augmented assignment can change in place."""
    if isinstance(v, ast.UnaryOp):
        v = v.operand
    if isinstance(v, ast.Tuple):
        return all(_frozen(e) for e in v.elts)
    return isinstance(v, ast.Constant)


def _private(fn, name: str, par) -> bool:
    """True only when `name` cannot be another reference to a container: every binding of it in `fn` is a literal
    or an augmented assignment, and at least one is a literal. A parameter, `alias = data` or a loop target is not."""
    literal = False
    for n in ast.walk(fn):
        if isinstance(n, ast.arg) and n.arg == name:
            return False
        if isinstance(n, ast.alias) and (n.asname or n.name).split(".")[0] == name:
            return False
        if isinstance(n, (ast.ExceptHandler, ast.ClassDef) + _FN) and n is not fn and n.name == name:
            return False
        if isinstance(n, (ast.MatchAs, ast.MatchStar)) and n.name == name:
            return False
        if isinstance(n, ast.MatchMapping) and n.rest == name:
            return False
        if not (isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, (ast.Store, ast.Del))):
            continue
        p = par[id(n)]
        if isinstance(p, ast.AugAssign):
            continue
        if isinstance(p, (ast.Assign, ast.AnnAssign)) and p.value is not None and _frozen(p.value) \
                and (n in p.targets if isinstance(p, ast.Assign) else p.target is n):
            literal = True
            continue
        return False
    return literal


def _number_step(n) -> bool:
    """`+= 1` / `-= 2`: they raise on list, set, dict and str (array types are the documented limit)."""
    return (isinstance(n.value, ast.Constant) and type(n.value.value) in (int, float)
            and isinstance(n.op, (ast.Add, ast.Sub)))


def _read_objects(first) -> set:
    """The objects the repeated expression itself reads from: a `.get` on one of them is that same read."""
    out = {ast.dump(first.value)} if isinstance(first, (ast.Attribute, ast.Subscript)) else set()
    out.update(ast.dump(n.func.value) for n in ast.walk(first)
               if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute))
    return out


def range_ok(kind, fn, stmts, first, cx, par):
    """None when the copies may share one value, else the skip reason. No store to a name the expression reads, no
    heap store, no suspension, no call that is not on the pure list, and nothing that can change a value unseen."""
    deps = {x.id for x in ast.walk(first) if isinstance(x, ast.Name)}
    holders = _read_objects(first)
    for st in stmts:
        for n in ast.walk(st):
            if isinstance(n, _BAD_ALL):
                return "measured_repeat"
            if isinstance(n, ast.Call):
                if not (pure_call(n, cx) or pure_method(n, cx)) or any(k.arg == "inplace" for k in n.keywords):
                    return "measured_repeat"
                f = n.func
                if isinstance(f, ast.Attribute) and f.attr == "get" and ast.dump(f.value) not in holders:
                    return "measured_repeat"
            if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)) and n.id in deps:
                return "measured_repeat"
            if isinstance(n, (ast.Attribute, ast.Subscript)) and isinstance(n.ctx, (ast.Store, ast.Del)):
                return "measured_repeat"
            if isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name):
                # `pure` has always let a counter step through; the other kinds read into containers, arrays included
                if not (_private(fn, n.target.id, par) or (kind == "pure" and _number_step(n))):
                    return "alias_augassign"
    return None


def _may_not_run(stmt, node) -> bool:
    """A first copy here would never bind the name: `assert` under `python -O`, or a local's annotation."""
    return isinstance(stmt, ast.Assert) or (isinstance(stmt, ast.AnnAssign)
                                            and any(x is node for x in ast.walk(stmt.annotation)))


def _names_used(tree) -> set:
    used: set = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Name):
            used.add(n.id)
        elif isinstance(n, ast.arg):
            used.add(n.arg)
        elif isinstance(n, _FN + (ast.ClassDef,)):
            used.add(n.name)
        elif isinstance(n, ast.alias):
            used.add((n.asname or n.name).split(".")[0])
        elif isinstance(n, ast.ExceptHandler) and n.name:
            used.add(n.name)
        elif isinstance(n, ast.keyword) and n.arg:
            used.add(n.arg)
        elif isinstance(n, ast.Attribute):
            used.add(n.attr)
    return used


def _runs(lst) -> list:
    out, cur = [], []
    for st in lst:
        if isinstance(st, _SIMPLE):
            cur.append(st)
        else:
            out.append(cur)
            cur = []
    out.append(cur)
    return [r for r in out if len(r) >= 3]


def _groups(kind, fn, run, cx, par, skipped) -> list:
    """Candidate groups of one run: `(items, first, laters)` with items = `(stmt index, node)` sorted in text order."""
    occ: dict = {}
    for si, st in enumerate(run):
        for n in ast.walk(st):
            if is_cand(kind, n, cx, par):
                occ.setdefault(ast.dump(n), []).append((si, n))
    out = []
    for items in occ.values():
        if len(items) < 3:
            continue
        items.sort(key=lambda t: (t[0], t[1].lineno, t[1].col_offset))
        firsts = [(si, n) for si, n in items if first_ok(n, par, run[si])]
        if not firsts:
            skipped["measured_repeat"] = skipped.get("measured_repeat", 0) + len(items)
            continue
        f_si, f_n = firsts[0]
        laters = [(si, n) for si, n in items if si > f_si and later_ok(n, par, run[si])]
        last = max([si for si, _ in laters] or [f_si])
        reason = "measured_repeat" if len(laters) < 2 or _may_not_run(run[f_si], f_n) \
            else range_ok(kind, fn, run[f_si:last + 1], f_n, cx, par)
        if reason:
            skipped["measured_repeat"] = skipped.get("measured_repeat", 0) + len(items)
            if reason != "measured_repeat":
                skipped[reason] = 1
            continue
        out.append((items, (f_si, f_n), laters))
    return out


def transform(kind: str):
    prefix = PREFIX[kind]

    def run_transform(src: str) -> tuple:
        tree = ast.parse(src)
        data, skipped = src.encode("utf-8"), {}
        starts = te.line_starts(data)
        cx, par, used = _Ctx(tree), te.parents(tree), _names_used(tree)
        if _MUTABLE.search(src):
            skipped["marked_mutable"] = 1
        cands = []
        for fn in [n for n in ast.walk(tree) if isinstance(n, _FN)]:
            if any(isinstance(n, (ast.Global, ast.Nonlocal)) for n in ast.walk(fn)):
                continue
            for lst in rd._stmt_lists(fn):
                for run in _runs(lst):
                    cands += _groups(kind, fn, run, cx, par, skipped)
        if skipped.get("marked_mutable"):
            m = sum(len(c[0]) for c in cands)
            return src, 0, {"measured_repeat": m + skipped.get("measured_repeat", 0), "marked_mutable": 1}
        cands.sort(key=lambda c: (-(c[1][1].end_col_offset - c[1][1].col_offset), c[1][1].lineno, c[1][1].col_offset))
        edits, taken, groups, seq = [], [], 0, 0
        for items, (f_si, f_n), laters in cands:
            seq += 1
            while "%s%d" % (prefix, seq) in used:
                seq += 1
            name = "%s%d" % (prefix, seq)
            spans = [te.span(starts, f_n)] + [te.span(starts, n) for _, n in laters]
            net = sum((hi - lo) - len(name) for lo, hi in spans[1:]) - (len(name) + 6)
            if net < MIN_NET:
                skipped["no_gain"] = skipped.get("no_gain", 0) + 1
                seq -= 1
                continue
            if any(lo < thi and tlo < hi for lo, hi in spans for tlo, thi in taken):
                skipped["overlap"] = skipped.get("overlap", 0) + 1
                seq -= 1
                continue
            lo, hi = spans[0]
            edits.append((lo, hi, ("(%s := %s)" % (name, data[lo:hi].decode("utf-8"))).encode("utf-8")))
            edits += [(a, b, name.encode("utf-8")) for a, b in spans[1:]]
            taken += spans
            used.add(name)
            groups += 1
        if not groups:
            return src, 0, skipped
        return te.apply_edits(data, edits, skipped)[0].decode("utf-8"), groups, skipped
    return run_transform
