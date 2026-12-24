"""repeat_detect: the detectors and the layer table of the fourteen repeated-definition layers (see repeat_hoist).

Each detector is `detect(tree, data, starts) -> [Cand]`. A pattern key is `ast.dump` of the whole definition or
statement with the RECEIVER NAME masked, so the same method on different classes matches. The enclosing class name is
NOT masked in `methods` and `class_attrs`: `return C0()` inside C0 and `return C1()` inside C1 are different text, and
the comment naming the first copy would be false. A class value that reads a name its own class body binds is left in
full for the same reason (`b = a + 1` means something else where `a` differs).
Every rewrite keeps the signature, decorators and statement head, and replaces only the body, the call arguments or the
assigned value by `...` plus a comment naming the first occurrence (which stays in full above it).

Method routing is exclusive and explicit, so two layers never claim one definition:
  @classmethod -> classmethod_extract      @staticmethod -> staticmethod_extract
  @property family (property, cached_property, x.setter, x.getter, x.deleter) -> classprop_extract
  first parameter `cls` without @classmethod (metaclass methods, __new__, __init_subclass__) -> method_extract
  other dunder -> magic_extract            everything else in a class body -> inst_extract
static_extract takes module-level functions. class_hoist takes class attributes; classstatic_extract takes the ClassVar,
__slots__ and __match_args__ ones.
"""
from __future__ import annotations

import ast
import copy
import re

import repeat_hoist as rh
import text_edit as te

_FN = (ast.FunctionDef, ast.AsyncFunctionDef)
_PROP = frozenset(("property", "cached_property", "abstractproperty", "setter", "getter", "deleter"))
_STATIC_NAMES = frozenset(("__slots__", "__match_args__", "__annotations__"))
_LOG_METHODS = frozenset(("debug", "info", "warning", "warn", "error", "exception", "critical", "fatal", "log"))
_WS = re.compile(r"\s+")


class _Mask(ast.NodeTransformer):
    def __init__(self, cls, recv) -> None:
        self.cls, self.recv = cls, recv

    def visit_Name(self, n):
        if self.cls and n.id == self.cls:
            n.id = "__CLS__"
        elif self.recv and n.id == self.recv:
            n.id = "__RECV__"
        return n

    def visit_arg(self, n):
        if self.recv and n.arg == self.recv:
            n.arg = "__RECV__"
        return self.generic_visit(n)


def walk(node: ast.AST) -> list:
    """`ast.walk` as a list, in the same order, without its generators: the detectors walk the same trees several
    times per request and this is about twice as fast."""
    out = [node]
    for n in out:                               # the list grows as it is read: breadth first
        for name in n._fields:
            v = getattr(n, name, None)
            if isinstance(v, ast.AST):
                out.append(v)
            elif type(v) is list:
                out += [x for x in v if isinstance(x, ast.AST)]
    return out


def dump(node: ast.AST, cls: str = "", recv: str = "") -> str:
    n = copy.deepcopy(node)
    if cls or recv:
        n = _Mask(cls, recv).visit(n)
    return ast.dump(n)


def _text(data: bytes, starts: list, node: ast.AST) -> str:
    lo, hi = te.span(starts, node)
    return data[lo:hi].decode("utf-8", "replace")


def _short(s: str, n: int = 40) -> str:
    s = _WS.sub(" ", s).strip()
    return s if len(s) <= n else s[:n - 3] + "..."


def _dname(d: ast.AST) -> str:
    d = d.func if isinstance(d, ast.Call) else d
    return d.attr if isinstance(d, ast.Attribute) else (d.id if isinstance(d, ast.Name) else "")


def _recv(fn) -> str:
    a = list(fn.args.posonlyargs) + list(fn.args.args)
    return a[0].arg if a else ""


def method_kind(fn) -> str:
    names = {_dname(d) for d in fn.decorator_list}
    if "classmethod" in names:
        return "classmethod"
    if "staticmethod" in names:
        return "staticmethod"
    if names & _PROP:
        return "property"
    if _recv(fn) == "cls":
        return "method"
    if fn.name.startswith("__") and fn.name.endswith("__"):
        return "magic"
    return "instance"


def _fn_cand(fn, key, label, data, starts):
    """The body of `fn` as a replaceable span, or None for a stub (pass, `...`, a lone docstring) or odd shapes."""
    b = fn.body
    if len(b) == 1 and (isinstance(b[0], ast.Pass) or (isinstance(b[0], ast.Expr) and isinstance(b[0].value, ast.Constant))):
        return None
    if getattr(b[0], "decorator_list", None):
        return None
    lo = te.off(starts, b[0].lineno, b[0].col_offset)
    hi = te.off(starts, b[-1].end_lineno, b[-1].end_col_offset)
    return rh.Cand(key, lo, hi, label, lambda ref: "...  # identical to %s above" % ref)


def methods(want: str):
    def detect(tree, data, starts):
        out = []
        for cls in walk(tree):
            if not isinstance(cls, ast.ClassDef):
                continue
            for fn in cls.body:
                if isinstance(fn, _FN) and method_kind(fn) == want:
                    recv = "" if want == "staticmethod" else _recv(fn)
                    c = _fn_cand(fn, ("m", dump(fn, "", recv)), "%s.%s" % (cls.name, fn.name), data, starts)
                    if c is not None:
                        out.append(c)
        return out
    return detect


def functions(tree, data, starts):
    out = []
    for fn in tree.body:
        if isinstance(fn, _FN):
            c = _fn_cand(fn, ("f", dump(fn)), fn.name, data, starts)
            if c is not None:
                out.append(c)
    return out


def _is_static_attr(st) -> bool:
    tg = st.targets if isinstance(st, ast.Assign) else [st.target]
    if any(isinstance(t, ast.Name) and t.id in _STATIC_NAMES for t in tg):
        return True
    if isinstance(st, ast.AnnAssign):
        for n in walk(st.annotation):
            if (isinstance(n, ast.Name) and n.id == "ClassVar") or (isinstance(n, ast.Attribute) and n.attr == "ClassVar") \
                    or (isinstance(n, ast.Constant) and isinstance(n.value, str) and "ClassVar" in n.value):
                return True
    return False


def _bound(st) -> set:
    """Every name `st` can bind in the class body that holds it (a nested def or class gives only its own name)."""
    if isinstance(st, _FN + (ast.ClassDef,)):
        return {st.name}
    if isinstance(st, (ast.Import, ast.ImportFrom)):
        return {a.asname or a.name.split(".")[0] for a in st.names}
    return {n.id for n in walk(st) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}


def class_attrs(static: bool):
    def detect(tree, data, starts):
        out = []
        for cls in walk(tree):
            if not isinstance(cls, ast.ClassDef):
                continue
            times: dict = {}
            for st in cls.body:
                for name in _bound(st):
                    times[name] = times.get(name, 0) + 1
            for st in cls.body:
                if not (isinstance(st, ast.Assign) or (isinstance(st, ast.AnnAssign) and st.value is not None)):
                    continue
                t = st.targets[0] if isinstance(st, ast.Assign) else st.target
                if not isinstance(t, ast.Name) or _is_static_attr(st) != static:
                    continue
                lo, hi = te.span(starts, st.value)
                c = rh.Cand(("a", dump(st)), lo, hi, "%s.%s" % (cls.name, t.id),
                            lambda ref: "...  # same value as %s above" % ref)
                own = _bound(st)
                if any(isinstance(n, ast.Name) and times.get(n.id, 0) > (1 if n.id in own else 0)
                       for n in walk(st.value)):
                    c.skip = "class_local"
                out.append(c)
        return out
    return detect


def _walk_fn(node, fn="module"):
    """`(child, name of the function it sits in)` for every descendant."""
    for ch in ast.iter_child_nodes(node):
        yield ch, fn
        yield from _walk_fn(ch, ch.name if isinstance(ch, _FN) else fn)


def _args_cand(key, call, label, data, starts, comment):
    """A candidate that replaces the argument list of `call` by `(...)`; None unless the call has arguments and its
    text really is `func(`...`)`."""
    if not (call.args or call.keywords):
        return None
    fe = te.off(starts, call.func.end_lineno, call.func.end_col_offset)
    ce = te.off(starts, call.end_lineno, call.end_col_offset)
    if not data[fe:ce].lstrip().startswith(b"("):
        return None
    return rh.Cand(key, fe, ce, label, lambda ref: "(...)  # " + comment % ref)


def decorators(tree, data, starts):
    out = []
    for node in walk(tree):
        if isinstance(node, _FN + (ast.ClassDef,)):
            for d in node.decorator_list:
                if isinstance(d, ast.Call):
                    c = _args_cand(("d", ast.dump(d)), d, "%s on %s" % (_short(_text(data, starts, d.func)), node.name),
                                   data, starts, "same arguments as @%s above")
                    if c is not None:
                        out.append(c)
    return out


def guards(tree, data, starts):
    """`if <test>: raise X(<args>)` with no else: a validation guard. Only the raise arguments are shortened."""
    out = []
    for node, fn in _walk_fn(tree):
        if isinstance(node, ast.If) and not node.orelse and len(node.body) == 1 and isinstance(node.body[0], ast.Raise):
            r = node.body[0]
            if isinstance(r.exc, ast.Call) and r.cause is None:
                label = '"%s" in %s' % (_short(_text(data, starts, node.test)), fn)
                c = _args_cand(("v", ast.dump(node)), r.exc, label, data, starts, "identical guard to %s above")
                if c is not None:
                    out.append(c)
    return out


def asserts(tree, data, starts):
    """MEASURE-ONLY: an assert carries its meaning where it stands, so no wire form is sound; repeats are counted."""
    out = []
    for node in walk(tree):
        if isinstance(node, ast.Assert):
            lo, hi = te.span(starts, node)
            out.append(rh.Cand(("s", ast.dump(node)), lo, hi, "assert", None))
    return out


def logs(tree, data, starts):
    out = []
    for node, fn in _walk_fn(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            call = node.value
            f = call.func
            if isinstance(f, ast.Attribute) and f.attr in _LOG_METHODS and "log" in _text(data, starts, f.value).lower():
                label = "%s in %s" % (_short(_text(data, starts, f)), fn)
                c = _args_cand(("l", ast.dump(call)), call, label, data, starts, "identical call to %s above")
                if c is not None:
                    out.append(c)
    return out


def _stmt_lists(scope) -> list:
    """Every statement list of `scope` that runs in that scope: nested defs, classes and lambdas are not entered."""
    lists: list = []

    def go(node):
        for _, v in ast.iter_fields(node):
            if isinstance(v, list) and v:
                if all(isinstance(x, ast.stmt) for x in v):
                    lists.append(v)
                    for s in v:
                        if not isinstance(s, _FN + (ast.ClassDef,)):
                            go(s)
                else:
                    for x in v:
                        if isinstance(x, (ast.excepthandler, ast.match_case)):
                            go(x)
    go(scope)
    return lists


def _const_defaults(lam: ast.Lambda) -> bool:
    ds = list(lam.args.defaults) + [d for d in lam.args.kw_defaults if d is not None]
    return all(isinstance(d, ast.Constant) for d in ds)


def lambdas(tree, data, starts):
    """`name = lambda ...` repeated in ONE statement list of one scope. A later copy becomes `other = name`, which is
    the same function object semantics: same scope, constant defaults, the anchor name bound exactly once and assigned
    earlier in the same straight-line list. Lambdas used as arguments are not shortened (no name to point at)."""
    out = []
    for scope in [tree] + [n for n in walk(tree) if isinstance(n, _FN)]:
        bound = None
        for lst in _stmt_lists(scope):
            seen: dict = {}
            tok = object()
            for st in lst:
                if not (isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name)
                        and isinstance(st.value, ast.Lambda) and _const_defaults(st.value)):
                    continue
                key, name = ast.dump(st.value), st.targets[0].id
                if key not in seen:
                    bound = te.bound_names(scope) if bound is None else bound
                    seen[key] = bound.get(name, 0) == 1
                if not seen[key]:
                    continue
                lo, hi = te.span(starts, st.value)
                out.append(rh.Cand((tok, key), lo, hi, name, lambda ref: "%s  # same lambda as %s above" % (ref, ref)))
    return out


def _mangled(s: str) -> bool:
    return s.startswith("__") and not s.endswith("__")


def _class_specific(fn, cls_name: str) -> bool:
    """True when the body cannot be read from another class unchanged: it names its own class, `__class__`, a
    zero-argument `super()` or a name-mangled private (`self.__x`). The named dunder layers leave such a method intact."""
    for st in fn.body:
        for n in walk(st):
            if isinstance(n, ast.Name) and (n.id == cls_name or n.id == "__class__" or _mangled(n.id)):
                return True
            if isinstance(n, ast.Attribute) and _mangled(n.attr):
                return True
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "super" and not n.args:
                return True
    return False


def _named_cand(cls, fn, data, starts):
    c = _fn_cand(fn, ("m", dump(fn, cls.name, _recv(fn))), "%s.%s" % (cls.name, fn.name), data, starts)
    if c is not None and _class_specific(fn, cls.name):
        c.skip = "class_specific"
    return c


def _class_fns(tree):
    for cls in walk(tree):
        if isinstance(cls, ast.ClassDef):
            for fn in cls.body:
                if isinstance(fn, _FN):
                    yield cls, fn


def methods_named(name: str):
    """Only the dunder `name`, per-name toggle of magic_extract. Not for `cls`-receiver methods (those are method_extract)."""
    def detect(tree, data, starts):
        out = []
        for cls, fn in _class_fns(tree):
            if fn.name == name and method_kind(fn) == "magic":
                c = _named_cand(cls, fn, data, starts)
                if c is not None:
                    out.append(c)
        return out
    return detect


def methods_other_magic(owned):
    """Every dunder that no named layer owns (dunder_extract)."""
    def detect(tree, data, starts):
        out = []
        for cls, fn in _class_fns(tree):
            if fn.name not in owned and method_kind(fn) == "magic":
                c = _named_cand(cls, fn, data, starts)
                if c is not None:
                    out.append(c)
        return out
    return detect


def accessors(attr: str):
    """Only `@x.setter`, `@x.deleter` or `@x.getter` methods (per-kind toggle of classprop_extract)."""
    def detect(tree, data, starts):
        out = []
        for cls, fn in _class_fns(tree):
            if any(isinstance(d, ast.Attribute) and d.attr == attr for d in fn.decorator_list):
                c = _named_cand(cls, fn, data, starts)
                if c is not None:
                    out.append(c)
        return out
    return detect


# id -> (detector, threshold, measure_only, needles)
SPECS = {
    "inst_extract": (methods("instance"), 3, False, ("def ",)),
    "magic_extract": (methods("magic"), 3, False, ("def __",)),
    "static_extract": (functions, 3, False, ("def ",)),
    "staticmethod_extract": (methods("staticmethod"), 3, False, ("staticmethod",)),
    "classmethod_extract": (methods("classmethod"), 3, False, ("classmethod",)),
    "method_extract": (methods("method"), 3, False, ("cls",)),
    "classprop_extract": (methods("property"), 3, False, ("property", "setter", "getter", "deleter")),
    "classstatic_extract": (class_attrs(True), 3, False, ("ClassVar", "__slots__", "__match_args__", "__annotations__")),
    "decorator_extract": (decorators, 3, False, ("@",)),
    "class_hoist": (class_attrs(False), 4, False, ("class ",)),
    "valid_extract": (guards, 3, False, ("raise",)),
    "assert_extract": (asserts, 3, True, ("assert",)),
    "log_extract": (logs, 3, False, ("log", "Log", "LOG")),
    "lambda_to_def": (lambdas, 3, False, ("lambda",)),
}

# Batch 4, family dunders: one per-name toggle for each dunder, plus the rest-of-the-dunders and the three accessors.
NAMED_DUNDERS = {
    "init_extract": "__init__", "del_extract": "__del__", "repr_extract": "__repr__", "eq_extract": "__eq__",
    "hash_extract": "__hash__", "len_extract": "__len__", "getitem_extract": "__getitem__",
    "setitem_extract": "__setitem__", "enter_extract": "__enter__", "call_extract": "__call__",
    "bool_extract": "__bool__", "iter_extract": "__iter__", "setattr_extract": "__setattr__",
    "delattr_extract": "__delattr__", "getattribute_extract": "__getattribute__", "format_extract": "__format__",
    "ne_extract": "__ne__", "lt_extract": "__lt__", "le_extract": "__le__", "ge_extract": "__ge__",
    "gt_extract": "__gt__", "add_extract": "__add__", "sub_extract": "__sub__",
}
NAMED_ACCESSORS = {"setter_extract": "setter", "deleter_extract": "deleter", "getter_extract": "getter"}
for _id, _dn in NAMED_DUNDERS.items():
    SPECS[_id] = (methods_named(_dn), 3, False, ("def " + _dn,))
SPECS["dunder_extract"] = (methods_other_magic(frozenset(NAMED_DUNDERS.values())), 3, False, ("def __",))
for _id, _at in NAMED_ACCESSORS.items():
    SPECS[_id] = (accessors(_at), 3, False, ("." + _at,))


def build(name: str) -> rh.RepeatLayer:
    detect, threshold, measure_only, needles = SPECS[name]
    return rh.RepeatLayer(name, detect, threshold=threshold, measure_only=measure_only, needles=needles)
