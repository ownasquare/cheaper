"""text_edit: exact-span edit helpers shared by the nine text-normalization layers.

The layers string_intern, multiline_collapse, ws_norm, comment_strip, slice_simplify, dict_norm, split_collapse,
dead_branch and import_prune all work the same way as chain_fold: `ast` (or `tokenize`) supplies POSITIONS, the original
text is edited by exact span, and the result is re-parsed and compared with the tree the edit was meant to produce. This
module holds the small pieces they share: byte offsets, non-overlapping edit application, name binding census and the
test for a block that reads its own namespace (where deleting or adding a module-level name is not provably safe).
Pure, no I/O, imports nothing from the gateway.
"""
from __future__ import annotations

import ast
import re

_NL = re.compile(rb"\r\n|\r|\n")
DYNAMIC = frozenset(("globals", "locals", "vars", "dir", "eval", "exec", "compile", "__import__"))
MARK = re.compile(r"#[^\n]*\b(keep|literal|exact|essential)\b", re.I)


def line_starts(data: bytes) -> list:
    out = [0]
    for m in _NL.finditer(data):
        out.append(m.end())
    return out


def off(starts: list, line: int, col: int) -> int:
    return starts[line - 1] + col                     # `ast` columns are UTF-8 byte offsets


def span(starts: list, node: ast.AST) -> tuple:
    return off(starts, node.lineno, node.col_offset), off(starts, node.end_lineno, node.end_col_offset)


def apply_edits(data: bytes, edits: list, skipped: dict) -> tuple:
    """`(new_bytes, count)`: edits are `(lo, hi, replacement)`; an edit overlapping an earlier one is dropped."""
    kept, end = [], -1
    for e in sorted(edits, key=lambda t: (t[0], t[1])):
        if e[0] < end:
            skipped["overlap"] = skipped.get("overlap", 0) + 1
            continue
        kept.append(e)
        end = e[1]
    buf = bytearray(data)
    for lo, hi, new in reversed(kept):
        buf[lo:hi] = new
    return bytes(buf), len(kept)


def uses_dynamic_names(tree: ast.AST) -> bool:
    """True when the block reads or runs its own namespace, or calls getattr with a non-literal name."""
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and n.id in DYNAMIC:
            return True
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "getattr"
                and not (len(n.args) >= 2 and isinstance(n.args[1], ast.Constant))):
            return True
    return False


def parents(tree: ast.AST) -> dict:
    return {id(c): p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}


def bound_names(tree: ast.AST) -> dict:
    """name -> number of binding sites anywhere in the block (stores, args, defs, imports, handlers, captures)."""
    c: dict = {}

    def add(name):
        if name:
            c[name] = c.get(name, 0) + 1
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            add(n.id)
        elif isinstance(n, ast.arg):
            add(n.arg)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            add(n.name)
        elif isinstance(n, ast.alias):
            add((n.asname or n.name).split(".")[0])
        elif isinstance(n, ast.ExceptHandler):
            add(n.name)
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            for x in n.names:
                add(x)
                add(x)
        elif isinstance(n, (ast.MatchAs, ast.MatchStar)):
            add(n.name)
        elif isinstance(n, ast.MatchMapping):
            add(n.rest)
    return c
