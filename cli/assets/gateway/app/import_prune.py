"""import_prune: delete top-level standard-library imports whose names the block never uses.

Spec (import-prune set, section 1): strip imports not referenced in the block; under 100 tokens (350 chars) skipped.

WHAT IS PROVED AND WHAT IS NOT. Removing `import x` is name-safe when nothing in the block can reach the name `x`.
It is NOT behaviour-safe in general: importing a module runs its code, and a third-party or project module may register,
patch or fail on import. So only the STANDARD LIBRARY is pruned (`sys.stdlib_module_names`; a small denylist of modules
whose import is the point, such as `this`, `antigravity`, `readline` and `site`, is never pruned). A third-party or
relative import is counted (`third_party`) and left alone. An unused stdlib import has no effect the model can need.

A name counts as used when it appears as a Name anywhere in the block (any context, so a decorator, an annotation, an
f-string part or a `del` all count) OR as a whole word inside any string constant (a forward-reference annotation, a
docstring doctest or an `__all__` entry). Never removed: `from __future__ import ...`, `import *`, a name in `__all__`,
an import inside `try`, `if` or a function (only top-level statements are read), a line marked keep / noqa / re-export.
A block using globals, locals, vars, dir, eval, exec, `__import__` or `getattr` with a computed name is skipped whole.

A multi-name import loses only its unused names; the statement is rebuilt on one line and kept only when shorter, and a
statement with every name unused is deleted as whole lines. The result is compared with the original tree minus exactly
those aliases and statements.
"""
from __future__ import annotations

import ast
import re
import sys

import text_edit as te

_FALLBACK = frozenset("os sys re json math time datetime typing collections itertools functools pathlib random "
                      "string io copy dataclasses enum abc logging argparse subprocess shutil tempfile hashlib "
                      "base64 uuid textwrap contextlib operator heapq bisect statistics decimal fractions".split())
STDLIB = getattr(sys, "stdlib_module_names", _FALLBACK)
NEVER = frozenset(("this", "antigravity", "readline", "rlcompleter", "site", "sitecustomize", "usercustomize",
                   "__main__", "__future__", "turtle", "tkinter", "idlelib", "pdb", "webbrowser"))
_MARK = re.compile(r"#.*\b(keep|noqa|re-?export|side.?effect)\b", re.I)


def _bound(a: ast.alias) -> str:
    return (a.asname or a.name).split(".")[0]


def _used_words(tree: ast.AST) -> tuple:
    names, words = set(), set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Name):
            names.add(n.id)
        elif isinstance(n, ast.Constant) and isinstance(n.value, str):
            words.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", n.value))
    return names, words


def _removable(st, names, words, skipped) -> list:
    """The aliases of one top-level import statement that are provably unused stdlib imports."""
    if isinstance(st, ast.ImportFrom):
        root = (st.module or "").split(".")[0]
        if st.level or not root or root in NEVER or root not in STDLIB or any(a.name == "*" for a in st.names):
            skipped["not_stdlib_or_star"] = skipped.get("not_stdlib_or_star", 0) + 1
            return []
    out = []
    for a in st.names:
        root = a.name.split(".")[0]
        if isinstance(st, ast.Import) and (root in NEVER or root not in STDLIB):
            skipped["third_party"] = skipped.get("third_party", 0) + 1
        elif _bound(a) not in names and _bound(a) not in words:
            out.append(a)
    return out


def transform(src: str) -> tuple:
    tree = ast.parse(src)
    if te.uses_dynamic_names(tree):
        return src, 0, {"dynamic_namespace": 1}
    data = src.encode("utf-8")
    starts = te.line_starts(data)
    names, words = _used_words(tree)
    skipped, edits, drop = {}, [], {}
    for st in tree.body:
        if not isinstance(st, (ast.Import, ast.ImportFrom)):
            continue
        dead = _removable(st, names, words, skipped)
        a, b = st.lineno, st.end_lineno
        lo, hi = starts[a - 1], (starts[b] if b < len(starts) else len(data))
        tail = data[te.off(starts, b, st.end_col_offset):hi]
        if not dead or st.col_offset != 0 or (tail.strip() and not tail.strip().startswith(b"#")) \
                or _MARK.search(data[lo:hi].decode("utf-8")):
            if dead:
                skipped["not_whole_lines"] = skipped.get("not_whole_lines", 0) + 1
            continue
        keep = [x for x in st.names if all(x is not d for d in dead)]
        drop[id(st)] = {id(d) for d in dead}
        if not keep:
            edits.append((lo, hi, b""))
            continue
        s_lo, s_hi = te.span(starts, st)
        if b"#" in data[s_lo:s_hi]:
            drop.pop(id(st))
            continue
        items = ", ".join(x.name + (" as " + x.asname if x.asname else "") for x in keep)
        head = "import " if isinstance(st, ast.Import) else "from " + "." * st.level + (st.module or "") + " import "
        new = (head + items).encode("utf-8")
        if len(new) >= s_hi - s_lo:
            drop.pop(id(st))
            continue
        edits.append((s_lo, s_hi, new))
    if not edits:
        return src, 0, skipped
    out, n = te.apply_edits(data, edits, skipped)
    new_src = out.decode("utf-8")
    body = []
    for st in tree.body:
        gone = drop.get(id(st))
        if gone is not None:
            st.names = [x for x in st.names if id(x) not in gone]
            if not st.names:
                continue
        body.append(st)
    tree.body = body
    if ast.dump(ast.parse(new_src)) != ast.dump(tree):
        return src, 0, {"verify_failed": 1}
    return new_src, n, skipped


# ---- the layer: one CodeLayer over `transform`, registered by its catalog row (see layer_catalog.py) ----
import code_layer as cl  # noqa: E402

LAYER = "import_prune"
MIN_BLOCK_CHARS = 350
_layer = cl.CodeLayer(LAYER, transform, needles=('import ',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
