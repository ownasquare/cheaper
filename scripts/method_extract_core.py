"""Pure core of the `method_extract` ceiling measurement (split-collapse set, layer 2).

This is a measurement, not a layer. Spec section 2 extracts a class-method pattern that repeats at least three
times into a shared reference and sends later copies as a short application. This module defines, without a model,
what "the same class-method pattern" means and what a short application costs, so the ceiling can be computed.

FIVE TIERS, from strict to loose. A tier groups methods by a key; the first member of a group stays in the text
as its definition and every later member is a candidate to become a pointer plus the names that differ.
  exact     the dedented method text is identical.
  own_name  identical except the method's own name (one binding at most).
  alpha     parameters and locals consistently renamed, by first appearance, as in alpha-renaming. Free names
            (attributes, globals, callees, keyword names) and constants are kept, so `a + b` never matches `a + a`.
  names     every identifier abstracted by first appearance, constants kept. This is the spec's "names abstracted".
  struct    identifiers and constants abstracted: the loosest ceiling for "same shape".
A member's short application is `pointer + the pairs old>new for every differing slot`. Nothing here parses with
`ast.unparse`; `ast` supplies spans only, and the text measured is the exact source of each method.

No tokenizer is in the tree, so every token figure is `chars_estimate`: ceil(chars / chars-per-token).
"""

from __future__ import annotations

import ast
import hashlib
import math
import textwrap
from typing import NamedTuple

TIERS = ("exact", "own_name", "alpha", "names", "struct")


class Cost(NamedTuple):
    name: str
    chars_per_token: float
    pointer: int   # tokens a pointer (delimiters and number) costs where a copy stood
    tag: int       # tokens added to the first copy so the model can bind the pointer to it
    legend: int    # tokens of the one-line explanation, paid once per request


OPTIMISTIC = Cost("optimistic", 3.5, 2, 2, 20)       # 3.5 is the over-counting layer_kit.est_tokens ratio
HOIST = Cost("hoist_constants", 4.5, 4, 5, 60)       # the constants substring_hoist uses, repeated by value
COSTS = (OPTIMISTIC, HOIST)


def tokens(chars: int, cost: Cost) -> int:
    return int(math.ceil(max(0, chars) / cost.chars_per_token))


class Method(NamedTuple):
    path: str
    cls: str
    bases: tuple
    name: str
    text: str      # exact source of the method (decorators included), common indentation removed
    norm: dict     # tier -> (key, slots); slots are the abstracted lexemes in first-appearance order
    start: int = 0  # first source line, decorators included (1-based)
    end: int = 0    # last source line


_IDENT = {("FunctionDef", "name"), ("AsyncFunctionDef", "name"), ("arg", "arg"), ("Name", "id"),
          ("Attribute", "attr"), ("keyword", "arg"), ("ExceptHandler", "name"), ("Global", "names"),
          ("Nonlocal", "names"), ("alias", "name"), ("alias", "asname")}
_BINDING = {("arg", "arg"), ("Name", "id"), ("ExceptHandler", "name"), ("alias", "asname")}
_ROOT = ("ROOT", "name")


def _bound(fn: ast.AST) -> set:
    out = set()
    for n in ast.walk(fn):
        if isinstance(n, ast.arg):
            out.add(n.arg)
        elif isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            out.add(n.id)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            out.add(n.name)
        elif isinstance(n, ast.alias) and n.asname:
            out.add(n.asname)
    return out


def normalise(fn: ast.AST, text: str, tier: str) -> tuple:
    """`(key, slots)` of one method at one tier. Two methods with the same key have the same slot count."""
    if tier == "exact":
        return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()[:16], ()
    bound = _bound(fn) if tier == "alpha" else set()
    slotmap: dict = {}
    slots: list = []

    def slot(lex: str) -> tuple:
        i = slotmap.get(lex)
        if i is None:
            i = slotmap[lex] = len(slots)
            slots.append(lex)
        return ("#", i)

    def abstract(kind: tuple, lex: str) -> bool:
        if kind == _ROOT:
            return True
        if tier == "own_name":
            return False
        if tier == "alpha":
            return kind in _BINDING and lex in bound
        return True

    def const(v: object) -> tuple:
        if tier == "struct" and not isinstance(v, bool) and isinstance(v, (str, bytes, int, float, complex)):
            return slot(repr(v))
        return ("c", repr(v))

    def rec(n: object, kind: tuple = ()) -> object:
        if isinstance(n, ast.AST):
            cls = type(n).__name__
            out: list = [cls]
            for f, v in ast.iter_fields(n):
                if f in ("ctx", "type_comment", "kind"):
                    continue
                if isinstance(n, ast.Constant) and f == "value":
                    out.append((f, const(v)))
                    continue
                k = _ROOT if (n is fn and f == "name") else (cls, f)
                out.append((f, rec(v, k)))
            return tuple(out)
        if isinstance(n, list):
            return tuple(rec(x, kind) for x in n)
        if isinstance(n, str) and (kind in _IDENT or kind == _ROOT):
            return slot(n) if abstract(kind, n) else ("n", n)
        return n

    return hashlib.sha1(repr(rec(fn)).encode("utf-8", "replace")).hexdigest()[:16], tuple(slots)


def extract_methods(src: str, path: str = "") -> tuple:
    """`(methods, stats)`: every `def` directly inside a `class` body, nested classes included. A file that does
    not parse yields no methods and `stats["parse_error"] == 1`; it never raises."""
    stats = {"parsed": 0, "parse_error": 0, "classes": 0, "methods": 0, "class_names": ()}
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        stats["parse_error"] = 1
        return [], stats
    stats["parsed"] = 1
    lines = src.splitlines()
    out, names = [], []
    for c in ast.walk(tree):
        if not isinstance(c, ast.ClassDef):
            continue
        stats["classes"] += 1
        names.append(c.name)
        bases = tuple(sorted(_base_name(b) for b in c.bases))
        for item in c.body:
            if not isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            start = min([item.lineno] + [d.lineno for d in item.decorator_list])
            text = textwrap.dedent("\n".join(lines[start - 1:item.end_lineno]))
            norm = {t: normalise(item, text, t) for t in TIERS}
            out.append(Method(path, c.name, bases, item.name, text, norm, start, item.end_lineno))
    stats["methods"] = len(out)
    stats["class_names"] = tuple(names)
    return out, stats


def _base_name(b: ast.AST) -> str:
    """The last name of a base-class expression: `unittest.TestCase` -> `TestCase`; anything else -> `?`."""
    if isinstance(b, ast.Name):
        return b.id
    if isinstance(b, ast.Attribute):
        return b.attr
    return "?"


# --------------------------------------------------------------------------- grouping and cost

def is_file_copy(members: list) -> bool:
    """One class and method name at two or more paths that share a file name: the same file twice (a move or a
    copy), which is a whole-duplicate block and not copy-paste between classes. A class of one name in two
    differently named files (a test double, say) is copy-paste and does not match."""
    return (len({(m.cls, m.name) for m in members}) == 1 and len({m.path for m in members}) > 1
            and len({m.path.rsplit("/", 1)[-1] for m in members}) == 1)


def group(methods: list, tier: str, nmin: int, skip_copies: bool = False) -> list:
    """Groups of at least `nmin` methods with one key at `tier`, members in input order (the first is the
    definition). `nmin` is the spec's guardrail: 3, with 2 reported beside it for sensitivity. `skip_copies`
    drops the file-copy groups, leaving class-method duplication proper."""
    by: dict = {}
    for m in methods:
        by.setdefault(m.norm[tier][0], []).append(m)
    return [g for g in by.values() if len(g) >= nmin and not (skip_copies and is_file_copy(g))]


MIN_PARA = 160   # substring_hoist's paragraph floor, repeated by value (read from its branch, not imported)


def hoist_paragraph(m: Method) -> bool:
    """Whether a method is, by its own text, a paragraph unit of `substring_hoist`: at least 160 characters and no
    blank line inside. An UPPER bound: a comment or a neighbour with no blank line between makes the real
    paragraph larger and its key different."""
    return len(m.text) >= MIN_PARA and "\n\n" not in m.text


def bindings(first: Method, other: Method, tier: str) -> list:
    """The `(old, new)` pairs where `other` differs from `first` in slot order. Same key means same slot count."""
    return [(a, b) for a, b in zip(first.norm[tier][1], other.norm[tier][1]) if a != b]


def binding_chars(pairs: list) -> int:
    """Characters of `[old>new,old>new]`; zero when nothing differs."""
    return sum(len(a) + len(b) + 2 for a, b in pairs) + 2 if pairs else 0


def group_net(members: list, tier: str, cost: Cost) -> tuple:
    """`(net, uses, gain)` for one group: each later member becomes a pointer plus its differing names only when
    that is shorter than the member; the tag is paid once. A member that does not pay stays literal."""
    gain = uses = 0
    for m in members[1:]:
        call = cost.pointer + tokens(binding_chars(bindings(members[0], m, tier)), cost)
        saved = tokens(len(m.text), cost) - call
        if saved > 0:
            gain += saved
            uses += 1
    return gain - cost.tag, uses, gain


def window_net(groups: list, tier: str, cost: Cost) -> int:
    """Net tokens one request saves: the sum of the paying groups, less the legend, never below zero."""
    total = sum(n for n, u, _ in (group_net(g, tier, cost) for g in groups) if u > 0 and n > 0)
    return max(0, total - cost.legend) if total > 0 else 0


def classify(members: list, defined: set) -> str:
    """`file_copy`, `same_class`, `related` or `independent`. Related: one member's class is a base of another's,
    or two share a base that is defined in the corpus (`defined`: every class name, with or without methods).
    Independent: only framework or no bases in common, which is copy-paste, not inheritance (`TestCase` is a
    framework base: it does not make `setUp` shared)."""
    if is_file_copy(members):
        return "file_copy"
    if len({(m.path, m.cls) for m in members}) == 1:
        return "same_class"
    for i, a in enumerate(members):
        for b in members[i + 1:]:
            if a.cls in b.bases or b.cls in a.bases or (set(a.bases) & set(b.bases) & defined):
                return "related"
    return "independent"
