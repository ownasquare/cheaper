#!/usr/bin/env python3
"""Ceiling measurement for the type_strip layer (docs/infra-savings/2026-12-21-type-strip.md).

READ-ONLY. Walks the Python files under the paths given, parses each one and prints COUNTS only:
files, lines, characters, and how many annotations could be removed. It never writes, never calls
a provider and never prints a path or any source text. The corpus is source files, not traffic.

STRICT is the rule the library implements (`type_strip.analyze_code(..., gates=False)`): a bare
int, str, float, bool or bytes annotation equal to the type of a literal right-hand side, on a
local variable or `self.name` inside a function.

PERMISSIVE adds every annotation a type checker could arguably infer, which the library refuses:
module constants, class fields (dataclass, pydantic and NamedTuple fields are not strippable at
all), parameters whose default is a literal of the annotated type, and `-> None` on a function
with no value-returning `return` or `yield`. The permissive share is the loosest reading of the
spec, so the verdict does not depend on the library's scope rule.

    python3 scripts/type_strip_ceiling.py [--skip-dir NAME ...] <dir-or-git-repo> [<dir-or-git-repo> ...]

`--skip-dir site-packages` leaves that folder out of a standard-library root, where it sits inside.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
import warnings

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "cli", "assets", "gateway", "app"))

import type_strip as ts  # noqa: E402

KEYS = ("files", "unparsed", "lines", "chars", "strict_sites", "strict_chars", "module_sites",
        "module_chars", "class_sites", "class_chars", "param_sites", "param_chars",
        "none_return_sites", "none_return_chars", "annotated_params", "annotated_returns")
NONE_RETURN_CHARS = len(" -> None")


def python_files(root: str, skip: tuple = ()) -> list:
    """Every .py file under root, minus any directory named in `skip` (so a standard-library root
    can leave out the `site-packages` folder that sits inside it)."""
    if os.path.exists(os.path.join(root, ".git")):
        out = subprocess.run(["git", "-C", root, "ls-files", "*.py"], capture_output=True, text=True).stdout
        return [os.path.join(root, p) for p in out.split("\n") if p and not set(skip) & set(p.split("/"))]
    found = []
    for d, dirs, fs in os.walk(root):
        dirs[:] = [x for x in dirs if x not in skip]
        found += [os.path.join(d, f) for f in fs if f.endswith(".py")]
    return found


def _scope(node: ast.AST, parents: dict) -> str:
    p = parents.get(node)
    while p is not None:
        if isinstance(p, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            return "func"
        if isinstance(p, ast.ClassDef):
            return "class"
        p = parents.get(p)
    return "module"


def measure_source(src: str) -> dict:
    m = dict.fromkeys(KEYS, 0)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(src)
    except (SyntaxError, ValueError):
        m["unparsed"] = 1
        return m
    m["files"], m["lines"], m["chars"] = 1, src.count("\n") + 1, len(src)
    a = ts.analyze_code(src, gates=False)
    m["strict_sites"], m["strict_chars"] = a.sites, a.removed_chars
    parents = {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
    for n in ast.walk(tree):
        if isinstance(n, ast.AnnAssign) and n.value is not None:
            lit, ann = ts._literal_type(n.value), n.annotation
            if lit is None or not isinstance(ann, ast.Name) or ann.id != lit:
                continue
            where = _scope(n, parents)
            if where == "module":
                m["module_sites"] += 1
                m["module_chars"] += len(lit) + 2
            elif where == "class":
                m["class_sites"] += 1
                m["class_chars"] += len(lit) + 2
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if n.returns is not None:
                m["annotated_returns"] += 1
                if isinstance(n.returns, ast.Constant) and n.returns.value is None and not any(
                        isinstance(x, (ast.Return, ast.Yield, ast.YieldFrom)) and x.value is not None
                        for x in ast.walk(n)):
                    m["none_return_sites"] += 1
                    m["none_return_chars"] += NONE_RETURN_CHARS
            args = n.args
            pos = args.posonlyargs + args.args
            defaults = [None] * (len(pos) - len(args.defaults)) + list(args.defaults)
            for arg, d in list(zip(pos, defaults)) + list(zip(args.kwonlyargs, args.kw_defaults)):
                if arg.annotation is None:
                    continue
                m["annotated_params"] += 1
                lit = ts._literal_type(d) if d is not None else None
                if lit is not None and isinstance(arg.annotation, ast.Name) and arg.annotation.id == lit:
                    m["param_sites"] += 1
                    m["param_chars"] += len(lit) + 2
    return m


def measure_tree(root: str, skip: tuple = ()) -> dict:
    total = dict.fromkeys(KEYS, 0)
    for path in python_files(root, skip):
        try:
            with open(path, encoding="utf-8") as fh:
                src = fh.read()
        except (OSError, UnicodeDecodeError):
            total["unparsed"] += 1
            continue
        for k, v in measure_source(src).items():
            total[k] += v
    return total


def permissive_chars(m: dict) -> int:
    return (m["strict_chars"] + m["module_chars"] + m["class_chars"] + m["param_chars"]
            + m["none_return_chars"])


def main(argv: list) -> int:
    skip, roots, it = [], [], iter(argv)
    for a in it:
        if a == "--skip-dir":
            skip.append(next(it, ""))
        else:
            roots.append(a)
    if not roots:
        print(__doc__)
        return 2
    for root in roots:
        m = measure_tree(root, tuple(skip))
        perm = permissive_chars(m)
        share = lambda n: 100.0 * n / max(1, m["chars"])
        print(f"files={m['files']} unparsed={m['unparsed']} lines={m['lines']} chars={m['chars']}")
        print(f"  strict:     sites={m['strict_sites']} chars={m['strict_chars']} share={share(m['strict_chars']):.5f}%")
        print(f"  permissive: chars={perm} share={share(perm):.4f}% "
              f"(module={m['module_sites']} class={m['class_sites']} param-default={m['param_sites']} "
              f"none-return={m['none_return_sites']})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
