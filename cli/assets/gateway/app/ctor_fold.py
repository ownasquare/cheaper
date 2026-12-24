"""ctor_fold: constant constructor expressions rewritten to a shorter, value-equal form (batch 4, family constants).

A finder (`f_dict`, `f_list`, ...) walks the parsed block and yields `(target node, new text, options)`. `edit` then proves
each candidate before it is kept:
  * the name that is called must be PROVEN: a builtin that is not rebound anywhere in the block, or a stdlib class imported
    once at module level (`from fractions import Fraction`, `import pathlib`); anything else is left alone;
  * the edit is an exact-span text edit on the original text (never `ast.unparse`); the edited text is re-parsed and its
    `ast.dump` must equal the original tree with the target replaced (by the finder's own `expect` node when it gives one);
  * when the target is a pure literal shape (the proven constructor itself over literals, no nested call and no attribute but its
    own `module.Class`), ORACLE: the old and the new text are both EVALUATED (empty builtins, only the proven names) and must
    agree in type, value and repr; an expression that raises stays as is; any other target is never evaluated;
  * the new text must be shorter; a `# keep` comment on any line of the target, or any `#` inside its span, skips it.
Pure: the output depends on the text only. Each rule's soundness note is in its finder's docstring and in the layer's doc.
"""

from __future__ import annotations

import ast
import builtins
import importlib
import math
import re

import const_branch as cb
import const_flow as cf
import const_rules as cr

BUILTINS = ("dict", "list", "tuple", "bytearray", "slice", "frozenset", "range", "complex", "bytes", "set")
STD = {"Fraction": ("fractions", "Fraction"), "Decimal": ("decimal", "Decimal"), "datetime": ("datetime", "datetime"),
       "Path": ("pathlib", "Path"), "PurePath": ("pathlib", "PurePath"), "UUID": ("uuid", "UUID"),
       "namedtuple": ("collections", "namedtuple")}
MODULES = ("fractions", "decimal", "datetime", "pathlib", "uuid", "collections")
_TAME = (ast.Call, ast.Name, ast.Attribute, ast.Constant, ast.List, ast.Tuple, ast.Set, ast.Dict, ast.UnaryOp, ast.USub,
         ast.UAdd, ast.BinOp, ast.Add, ast.Div, ast.Load, ast.keyword)
MAX_ORACLE_CHARS = 400


def same(a, b) -> bool:
    return type(a) is type(b) and a == b and repr(a) == repr(b)


class Ctx:
    """One parse of the block plus the proofs the finders ask for."""

    def __init__(self, tree, src: str, lines: list) -> None:
        self.tree, self.src, self.lines = tree, src, lines
        self.pm, self.offs, self._memo = cb.parent_map(tree), cb._offsets(lines), {}
        self.in_fstring = {id(x) for j in ast.walk(tree) if isinstance(j, ast.JoinedStr) for x in ast.walk(j)}

    def free(self, name: str) -> bool:
        if name not in self._memo:
            self._memo[name] = not cf.shadowed(self.tree, name)
        return self._memo[name]

    def from_import(self, mod: str, name: str) -> bool:
        ok = any(isinstance(st, ast.ImportFrom) and st.module == mod and st.level == 0
                 and any(a.name == name and a.asname is None for a in st.names) for st in self.tree.body)
        return ok and cr._count_binding(self.tree, name) == 1

    def mod_import(self, mod: str) -> bool:
        ok = any(isinstance(st, ast.Import) and any(a.name == mod and a.asname is None for a in st.names)
                 for st in self.tree.body)
        return ok and cr._count_binding(self.tree, mod) == 1

    def text(self, node) -> str:
        a, b = cb.span(self.lines, self.offs, node)
        return self.src[a:b]

    def is_call(self, n, name: str, module=None) -> bool:
        """A call of the builtin `name` (not rebound in the block), or of `module.name` proven by an import."""
        if not isinstance(n, ast.Call) or any(isinstance(a, ast.Starred) for a in n.args):
            return False
        f = n.func
        if module is None:
            return isinstance(f, ast.Name) and f.id == name and self.free(name)
        if isinstance(f, ast.Name):
            return f.id == name and self.from_import(module, name)
        return (isinstance(f, ast.Attribute) and f.attr == name and isinstance(f.value, ast.Name)
                and f.value.id == module and self.mod_import(module))

    def ns(self, node):
        """The names `node` uses, resolved to real objects, or None when the expression is not a PURE LITERAL SHAPE: the only
        calls allowed are the proven constructor that is the target itself (or the base of a `/` chain), its only attribute is
        the `module.Class` callee, and everything else is a literal. Anything else is never evaluated (a nested call could run
        request text, so the oracle refuses it)."""
        calls = {id(node)} if isinstance(node, ast.Call) else set()
        base = node
        while isinstance(base, ast.BinOp) and isinstance(base.op, ast.Div):
            base = base.left
        if isinstance(base, ast.Call):
            calls.add(id(base))
        callee_attrs = set()
        for c in ast.walk(node):
            if isinstance(c, ast.Call) and id(c) in calls and isinstance(c.func, ast.Attribute):
                f = c.func
                if not (isinstance(f.value, ast.Name) and (f.value.id, f.attr) in STD.values()):
                    return None
                callee_attrs.add(id(f))
        out: dict = {}
        for x in ast.walk(node):
            if not isinstance(x, _TAME) or (isinstance(x, ast.BinOp) and not isinstance(x.op, (ast.Add, ast.Div))):
                return None
            if (isinstance(x, ast.Call) and id(x) not in calls) or (isinstance(x, ast.Attribute) and id(x) not in callee_attrs):
                return None
            if isinstance(x, ast.Name) and x.id not in out:
                i = x.id
                if i in STD and self.from_import(*STD[i]):
                    out[i] = getattr(importlib.import_module(STD[i][0]), STD[i][1])
                elif i in MODULES and self.mod_import(i):
                    out[i] = importlib.import_module(i)
                elif i in BUILTINS and self.free(i):
                    out[i] = getattr(builtins, i)
                else:
                    return None
        return out

def _expected(tree, parent, name, i, target, repl) -> str:
    """ast.dump of the whole tree with `target` swapped for `repl`; the tree is restored."""
    if i is None:
        setattr(parent, name, repl)
    else:
        getattr(parent, name)[i] = repl
    try:
        return ast.dump(tree)
    finally:
        if i is None:
            setattr(parent, name, target)
        else:
            getattr(parent, name)[i] = target


def _prove(ctx: Ctx, target, old: str, new: str, cmp) -> None:
    """ORACLE: evaluate old and new over literals and proven names only; they must agree or the edit is refused."""
    if len(old) > MAX_ORACLE_CHARS:
        return
    ns = ctx.ns(target)
    if ns is None:
        return
    try:
        x = eval("(" + old + ")", {"__builtins__": {}, **ns})
        y = eval("(" + new + ")", {"__builtins__": {}, **ns})
    except Exception:
        raise cb.Skip("oracle")
    if not cmp(x, y):
        raise cb.Skip("oracle")


def edit(ctx: Ctx, target, new: str, *, stmt: bool = False, cmp=same, expect=None) -> str:
    """The whole block with `target`'s exact span replaced by `new`, proved, or a Skip with the reason."""
    if id(target) in ctx.in_fstring:
        raise cb.Skip("fstring")
    if any(cf.KEEP.search(x) for x in ctx.lines[target.lineno - 1:target.end_lineno]):
        raise cb.Skip("keep")
    a, b = cb.span(ctx.lines, ctx.offs, target)
    old = ctx.src[a:b]
    if "#" in old:
        raise cb.Skip("comment")
    parent, name, i = ctx.pm[id(target)]
    repl = expect if expect is not None else (ast.parse(new).body[0] if stmt else ast.parse(new, mode="eval").body)
    if not stmt:
        _prove(ctx, target, old, new, cmp)
    want = _expected(ctx.tree, parent, name, i, target, repl)
    for text in ((new,) if stmt else (new, "(" + new + ")")):
        if len(text) >= len(old):
            continue
        out = ctx.src[:a] + text + ctx.src[b:]
        try:
            if ast.dump(ast.parse(out)) == want:
                return out
        except (SyntaxError, ValueError):
            pass
    raise cb.Skip("not_shorter_or_unproved")


def make_transform(finder):
    """`finder(ctx)` yields `(target, new_text, options)`; the result is the engine transform `src -> (new, edits, skipped)`."""
    def transform(src: str) -> tuple:
        cur, edits, skipped = src, 0, {}
        for _ in range(cb.MAX_EDITS + 1):
            tree, lines = ast.parse(cur), cb.split_lines(cur)
            ctx = Ctx(tree, cur, lines)
            skipped, hit = {}, None
            for target, new, kw in finder(ctx):
                try:
                    hit = edit(ctx, target, new, **kw)
                    break
                except cb.Skip as e:
                    cb._count(skipped, str(e))
                except (SyntaxError, ValueError, RecursionError):
                    raise
                except Exception:
                    cb._count(skipped, "error")
            if hit is None or edits >= cb.MAX_EDITS:
                break
            cur, edits = hit, edits + 1
        return cur, edits, skipped
    return transform


# ---------------------------------------------------------------- small literal helpers
def intval(n):
    """The int a literal spells (unary minus allowed), else None. bool is not an int here."""
    if isinstance(n, ast.Constant) and type(n.value) is int:
        return n.value
    if (isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)) and isinstance(n.operand, ast.Constant)
            and type(n.operand.value) is int):
        return -n.operand.value if isinstance(n.op, ast.USub) else n.operand.value
    return None


def realnum(n):
    """The finite int or float a literal spells (unary minus allowed), else None."""
    v = intval(n)
    if v is not None:
        return v
    neg = isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd))
    c = n.operand if neg else n
    if isinstance(c, ast.Constant) and type(c.value) is float and math.isfinite(c.value):
        return -c.value if neg and isinstance(n.op, ast.USub) else c.value
    return None


def is_none(n) -> bool:
    return isinstance(n, ast.Constant) and n.value is None


def pure(n) -> bool:
    """A literal whose evaluation has no effect: a constant, a signed number, a tuple of those."""
    if isinstance(n, ast.Constant):
        return True
    if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
        return isinstance(n.operand, ast.Constant) and type(n.operand.value) in (int, float, complex)
    return isinstance(n, ast.Tuple) and all(pure(e) for e in n.elts)


def join(ctx: Ctx, opener: str, elts: list, closer: str, single_comma: bool = False) -> str:
    body = ",".join(ctx.text(e) for e in elts)
    return opener + body + ("," if single_comma and len(elts) == 1 else "") + closer


# ---------------------------------------------------------------- finders: containers
def _dedupe_dict(ctx: Ctx, n: ast.Dict):
    """A dict literal of pure constants with a repeated key: the key stays where it FIRST appears (insertion order is part
    of the value) and carries the LAST value, exactly what building the dict does."""
    try:
        keys = [ast.literal_eval(k) for k in n.keys]
        val, order = {}, []
        for k, kn, vn in zip(keys, n.keys, n.values):
            if k not in val:
                order.append((k, kn))
            val[k] = vn
    except Exception:
        return None
    if len(order) == len(keys):
        return None
    ks, vs = [kn for _, kn in order], [val[k] for k, _ in order]
    new = "{" + ",".join(ctx.text(a) + ":" + ctx.text(b) for a, b in zip(ks, vs)) + "}"
    return new, {"expect": ast.Dict(keys=ks, values=vs)}


def f_dict(ctx: Ctx):
    """`dict()` is `{}`; a literal of pure constants drops the shadowed earlier value of a repeated key."""
    for n in ast.walk(ctx.tree):
        if ctx.is_call(n, "dict") and not n.args and not n.keywords:
            yield n, "{}", {"expect": ast.Dict(keys=[], values=[])}
        elif isinstance(n, ast.Dict) and n.keys and all(k is not None and pure(k) and pure(v) for k, v in zip(n.keys, n.values)):
            got = _dedupe_dict(ctx, n)
            if got:
                yield n, got[0], got[1]


def f_list(ctx: Ctx):
    """`list()` is `[]`; `list([..])` is the literal itself (both build a fresh list); `[..] + [..]` is one literal."""
    for n in ast.walk(ctx.tree):
        if ctx.is_call(n, "list") and not n.keywords:
            if not n.args:
                yield n, "[]", {"expect": ast.List(elts=[], ctx=ast.Load())}
            elif len(n.args) == 1 and isinstance(n.args[0], ast.List):
                yield n, ctx.text(n.args[0]), {"expect": n.args[0]}
        elif (isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add) and isinstance(n.left, ast.List)
              and isinstance(n.right, ast.List)):
            e = n.left.elts + n.right.elts
            yield n, join(ctx, "[", e, "]"), {"expect": ast.List(elts=e, ctx=ast.Load())}


def f_tuple(ctx: Ctx):
    """`tuple()` is `()`; `tuple([..])` / `tuple((..))` is the tuple literal; `(..) + (..)` is one literal."""
    for n in ast.walk(ctx.tree):
        if ctx.is_call(n, "tuple") and not n.keywords:
            if not n.args:
                yield n, "()", {"expect": ast.Tuple(elts=[], ctx=ast.Load())}
            elif len(n.args) == 1 and isinstance(n.args[0], (ast.List, ast.Tuple)):
                e = n.args[0].elts
                yield n, join(ctx, "(", e, ")", True), {"expect": ast.Tuple(elts=list(e), ctx=ast.Load())}
        elif (isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add) and isinstance(n.left, ast.Tuple)
              and isinstance(n.right, ast.Tuple)):
            e = n.left.elts + n.right.elts
            yield n, join(ctx, "(", e, ")", True), {"expect": ast.Tuple(elts=e, ctx=ast.Load())}


def f_unpack(ctx: Ctx):
    """`a, b, c = 1, 1, 1` is `a = b = c = 1` when the names are plain and every value is the SAME immutable literal
    (a list or dict value would be shared, so it is never accepted). Targets are assigned left to right either way."""
    for n in ast.walk(ctx.tree):
        if not (isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], (ast.Tuple, ast.List))
                and isinstance(n.value, ast.Tuple)):
            continue
        t, v = n.targets[0].elts, n.value.elts
        if len(t) < 2 or len(t) != len(v) or not all(isinstance(x, ast.Name) for x in t):
            continue
        if not all(pure(e) for e in v) or len({ast.dump(e) for e in v}) != 1:
            continue
        yield n, " = ".join(x.id for x in t) + " = " + ctx.text(v[0]), {"stmt": True}


def f_bytearray(ctx: Ctx):
    """`bytearray(b"")`, `bytearray([])`, `bytearray(())`, `bytearray(0)` are all an empty bytearray. `bytearray("")`
    raises TypeError (no encoding), so it is never rewritten."""
    for n in ast.walk(ctx.tree):
        if ctx.is_call(n, "bytearray") and not n.keywords and len(n.args) == 1:
            a = n.args[0]
            empty = (isinstance(a, ast.Constant) and ((type(a.value) is bytes and not a.value) or (type(a.value) is int and a.value == 0)))
            if empty or (isinstance(a, (ast.List, ast.Tuple)) and not a.elts):
                yield n, ctx.text(n.func) + "()", {}


def f_slice(ctx: Ctx):
    """A slice's trailing `None` step and leading `None` start are its defaults: `slice(None, 5, None)` is `slice(5)`."""
    for n in ast.walk(ctx.tree):
        if ctx.is_call(n, "slice") and not n.keywords and 2 <= len(n.args) <= 3:
            a = list(n.args)
            if len(a) == 3 and not is_none(a[2]):
                continue
            a = a[:2]
            if is_none(a[0]):
                a = a[1:]
            if len(a) < len(n.args):
                yield n, ctx.text(n.func) + "(" + ",".join(ctx.text(x) for x in a) + ")", {}


def _dedupe_elts(ctx: Ctx, a):
    seen, keep = set(), []
    try:
        for e in a.elts:
            k = ast.literal_eval(e)
            if k not in seen:
                seen.add(k)
                keep.append(e)
    except Exception:
        return None
    return keep if len(keep) < len(a.elts) else None


def f_frozenset(ctx: Ctx):
    """`frozenset([])`, `frozenset(())`, `frozenset({})`, `frozenset("")` are `frozenset()`; a literal of pure constants
    loses its repeated elements (the first of each equal group stays, so the table is built the same way)."""
    for n in ast.walk(ctx.tree):
        if not (ctx.is_call(n, "frozenset") and not n.keywords and len(n.args) == 1):
            continue
        a, callee = n.args[0], ctx.text(n.func)
        if isinstance(a, (ast.List, ast.Tuple, ast.Set)) and not a.elts or (isinstance(a, ast.Dict) and not a.keys) \
                or (isinstance(a, ast.Constant) and type(a.value) in (str, bytes) and not a.value):
            yield n, callee + "()", {}
        elif isinstance(a, (ast.List, ast.Tuple, ast.Set)) and all(pure(e) for e in a.elts):
            keep = _dedupe_elts(ctx, a)
            if keep:
                o, c = {ast.List: ("[", "]"), ast.Tuple: ("(", ")"), ast.Set: ("{", "}")}[type(a)]
                yield n, callee + "(" + join(ctx, o, keep, c, isinstance(a, ast.Tuple)) + ")", {}


def f_range(ctx: Ctx):
    """`range(a, b, 1)` is `range(a, b)` and `range(0, n)` is `range(n)`: the defaults are 0 and 1."""
    for n in ast.walk(ctx.tree):
        if ctx.is_call(n, "range") and not n.keywords and 2 <= len(n.args) <= 3:
            a = list(n.args)
            if len(a) == 3 and intval(a[2]) == 1:
                a = a[:2]
            if len(a) == 2 and intval(a[0]) == 0:
                a = a[1:]
            if len(a) < len(n.args):
                yield n, ctx.text(n.func) + "(" + ",".join(ctx.text(x) for x in a) + ")", {}


def _nt_same(x, y) -> bool:
    return (x.__name__, x._fields, x._field_defaults) == (y.__name__, y._fields, y._field_defaults)


def f_namedtuple(ctx: Ctx):
    """`namedtuple("P", ["x", "y"])` is `namedtuple("P", "x y")`: a string of identifiers is split into the same fields."""
    for n in ast.walk(ctx.tree):
        if ctx.is_call(n, "namedtuple", "collections") and len(n.args) == 2:
            f = n.args[1]
            if not (isinstance(f, (ast.List, ast.Tuple)) and f.elts and all(
                    isinstance(e, ast.Constant) and type(e.value) is str and e.value.isidentifier() and e.value.isascii()
                    for e in f.elts)):
                continue
            (ca, cz), (fa, fz) = cb.span(ctx.lines, ctx.offs, n), cb.span(ctx.lines, ctx.offs, f)
            yield n, ctx.src[ca:fa] + '"' + " ".join(e.value for e in f.elts) + '"' + ctx.src[fz:cz], {"cmp": _nt_same}


def _cx(re_, im) -> str:
    imag = repr(abs(im)) + "j"
    if type(re_) is int and re_ == 0:
        return ("-" if im < 0 else "") + imag
    return repr(re_) + ("-" if im < 0 else "+") + imag


def f_complex(ctx: Ctx):
    """`complex(1, 2)` is `1+2j`. Signed zeros are the trap (`complex(0, -2)` has real +0.0, `-2j` has -0.0): the ORACLE
    compares repr, so a form that would change the value or its repr is refused."""
    for n in ast.walk(ctx.tree):
        if ctx.is_call(n, "complex") and not n.keywords and 1 <= len(n.args) <= 2:
            v = [realnum(a) for a in n.args]
            if None not in v:
                yield n, _cx(v[0], v[1] if len(v) == 2 else 0), {}


# ---------------------------------------------------------------- finders: stdlib constructors
def f_fraction(ctx: Ctx):
    """`Fraction(6, 4)` is `Fraction(3,2)` and `Fraction(4, 2)` is `Fraction(2)`: lowest terms, positive denominator. Only a
    reduction is rewritten, so a Fraction already in lowest terms is never touched (the repr is identical either way)."""
    for n in ast.walk(ctx.tree):
        if ctx.is_call(n, "Fraction", "fractions") and not n.keywords and len(n.args) == 2:
            num, den = intval(n.args[0]), intval(n.args[1])
            if num is None or den is None or den == 0:
                continue
            g = math.gcd(num, den)
            a, b = num // g, den // g
            if b < 0:
                a, b = -a, -b
            if (a, b) == (num, den) and b != 1:
                continue
            yield n, ctx.text(n.func) + ("(%d)" % a if b == 1 else "(%d,%d)" % (a, b)), {}


def _simple_str(ctx: Ctx, a):
    """(text, quote) of a plain single-line string literal with no prefix, no escapes, no triple quotes, else None."""
    if not (isinstance(a, ast.Constant) and type(a.value) is str):
        return None
    seg = ctx.text(a)
    if len(seg) < 2 or seg[0] not in "\"'" or seg[-1] != seg[0] or seg[:3] in ('"""', "'''") or "\\" in seg:
        return None
    return a.value, seg[0]


def f_decimal(ctx: Ctx):
    """`Decimal(" +1.50 ")` is `Decimal("1.50")`: only whitespace and a leading plus are dropped. `Decimal("1.50")` is NOT
    `Decimal("1.5")` (a different exponent), so no digit is ever touched."""
    for n in ast.walk(ctx.tree):
        if ctx.is_call(n, "Decimal", "decimal") and not n.keywords and len(n.args) == 1:
            got = _simple_str(ctx, n.args[0])
            if not got:
                continue
            s = got[0].strip(" \t\r\n")
            s = s[1:] if s.startswith("+") else s
            if re.fullmatch(r"[0-9._eE+\-]+", s):
                new = ctx.text(n.func) + "(" + got[1] + s + got[1] + ")"
                if new != ctx.text(n):
                    yield n, new, {}


_DT_PARAMS = ("hour", "minute", "second", "microsecond", "tzinfo", "fold")


def _dt_default(a, idx: int) -> bool:
    return is_none(a) if idx == 7 else intval(a) == 0


def f_datetime(ctx: Ctx):
    """Trailing positional arguments equal to their defaults are dropped: hour, minute, second, microsecond 0; tzinfo None.
    Year, month and day are required and stay."""
    for n in ast.walk(ctx.tree):
        if ctx.is_call(n, "datetime", "datetime") and 4 <= len(n.args) <= 8:
            if any(k.arg is None or k.arg in _DT_PARAMS for k in n.keywords):
                continue                            # a keyword for a parameter we would drop is a TypeError we must keep
            k = len(n.args)
            while k > 3 and _dt_default(n.args[k - 1], k - 1):
                k -= 1
            if k < len(n.args):
                (ca, cz) = cb.span(ctx.lines, ctx.offs, n)
                keep_end = cb.span(ctx.lines, ctx.offs, n.args[k - 1])[1]
                drop_end = cb.span(ctx.lines, ctx.offs, n.args[-1])[1]
                yield n, ctx.src[ca:keep_end] + ctx.src[drop_end:cz], {}


_PART = re.compile(r"[A-Za-z0-9_.\- ]+(/[A-Za-z0-9_.\- ]+)*/?")


def _path_chain(ctx: Ctx, n):
    parts = []
    while isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div):
        if not (isinstance(n.right, ast.Constant) and type(n.right.value) is str):
            return None
        parts.append(n.right.value)
        n = n.left
    if not parts or not (ctx.is_call(n, "Path", "pathlib") or ctx.is_call(n, "PurePath", "pathlib")):
        return None
    if n.keywords or not n.args or not all(isinstance(a, ast.Constant) and type(a.value) is str for a in n.args):
        return None
    allp = [a.value for a in n.args] + parts[::-1]
    return (n, allp) if all(_PART.fullmatch(p) for p in allp) else None


def f_pathlib(ctx: Ctx):
    """`Path("a") / "b" / "c"` is `Path("a/b/c")`. An absolute part (it would reset the path), a drive (a colon), a
    backslash, an empty part or any character outside a plain set is left alone. The oracle compares the two paths."""
    for n in ast.walk(ctx.tree):
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div):
            got = _path_chain(ctx, n)
            if got:
                yield n, ctx.text(got[0].func) + '("' + "/".join(got[1]) + '")', {}


def f_uuid(ctx: Ctx):
    """`UUID("urn:uuid:..")`, `UUID("{..}")` and `UUID(hex="..")` are `UUID("..")`: the constructor strips the prefix and the
    braces itself, and `hex` is its first parameter. The oracle checks the two UUIDs are equal."""
    for n in ast.walk(ctx.tree):
        if not ctx.is_call(n, "UUID", "uuid"):
            continue
        if len(n.args) == 1 and not n.keywords:
            a = n.args[0]
        elif not n.args and len(n.keywords) == 1 and n.keywords[0].arg == "hex":
            a = n.keywords[0].value
        else:
            continue
        got = _simple_str(ctx, a)
        if not got:
            continue
        s = got[0][9:] if got[0].startswith("urn:uuid:") else got[0]
        s = s[1:-1] if s.startswith("{") and s.endswith("}") else s
        if re.fullmatch(r"[0-9a-fA-F-]+", s):
            new = ctx.text(n.func) + "(" + got[1] + s + got[1] + ")"
            if new != ctx.text(n):
                yield n, new, {}


def f_bytes(ctx: Ctx):
    """`bytes()` is `b''`; `bytes([104, 105])` is `b'hi'` (every item an int 0..255); two bytes literals added are one."""
    for n in ast.walk(ctx.tree):
        if ctx.is_call(n, "bytes") and not n.keywords:
            if not n.args:
                yield n, "b''", {}
            elif len(n.args) == 1 and isinstance(n.args[0], (ast.List, ast.Tuple)) and len(n.args[0].elts) <= 200:
                v = [intval(e) for e in n.args[0].elts]
                if all(x is not None and 0 <= x <= 255 for x in v):
                    yield n, repr(bytes(v)), {}
        elif (isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add) and isinstance(n.left, ast.Constant)
              and isinstance(n.right, ast.Constant) and type(n.left.value) is bytes and type(n.right.value) is bytes):
            yield n, repr(n.left.value + n.right.value), {}
