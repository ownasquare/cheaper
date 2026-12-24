"""dead_branch: delete statements that provably never run, when nothing else depends on them.

Spec (dead-branch set, section 1): static analysis strips constant-false branches and branches never entered; under 150
tokens (525 chars) the block is skipped. Two cases, both decided with `const_eval` / the AST, never guessed:

  * `if <constant false>:` with no `elif` / `else` (const_eval.truthiness is False). With an else it is if_else_simplify's
    job and is left alone.
  * statements that follow an unconditional `return`, `raise`, `continue` or `break` in the SAME statement list.

A run of removed statements is deleted as whole lines (or becomes `pass` when it was the only thing in its block) only when
  - it binds no name that is also read anywhere else in the block (a def, class, import, assignment or loop target the
    rest of the program might still name: left alone, counted `binds_used`),
  - it holds no `yield`, `yield from`, `await`, `global` or `nonlocal` (removing a `yield` turns a generator into a function),
  - it starts a line and ends a line (no `;` neighbour on either side),
  - a block that reads its own namespace (globals, locals, vars, dir, eval, exec, getattr with a computed name) is skipped.
The result is compared with the original tree minus exactly those statements. Comments inside a removed run go with it.
"""
from __future__ import annotations

import ast

import const_eval as ce
import text_edit as te

_TERM = (ast.Return, ast.Raise, ast.Continue, ast.Break)
_BAD = (ast.Yield, ast.YieldFrom, ast.Await, ast.Global, ast.Nonlocal)


def _lists(tree):
    for n in ast.walk(tree):
        for f in ("body", "orelse", "finalbody"):
            v = getattr(n, f, None)
            if isinstance(v, list) and v and isinstance(v[0], ast.stmt):
                yield n, v


def _removed(lst) -> list:
    out, dead = [], False
    for s in lst:
        if dead:
            out.append(s)
        elif isinstance(s, ast.If) and not s.orelse and ce.truthiness(s.test) is False:
            out.append(s)
        elif isinstance(s, _TERM):
            dead = True
    return out


def _first(s) -> int:
    return min([s.lineno] + [d.lineno for d in getattr(s, "decorator_list", [])])


def _runs(lst, gone) -> list:
    runs, cur = [], []
    for s in lst:
        if id(s) in gone:
            cur.append(s)
        elif cur:
            runs.append(cur)
            cur = []
    return runs + ([cur] if cur else [])


class _Prune(ast.NodeTransformer):
    def __init__(self, gone: set) -> None:
        self.gone = gone

    def generic_visit(self, n):
        for f in ("body", "orelse", "finalbody"):
            v = getattr(n, f, None)
            if isinstance(v, list) and v and isinstance(v[0], ast.stmt):
                kept = [s for s in v if id(s) not in self.gone]
                setattr(n, f, kept or [ast.Pass()])
        return super().generic_visit(n)


def _safe_run(run, tree, src_lines, data, starts, skipped) -> bool:
    ids = {id(x) for s in run for x in ast.walk(s)}
    if any(isinstance(x, _BAD) for s in run for x in ast.walk(s)):
        skipped["unsafe_construct"] = skipped.get("unsafe_construct", 0) + 1
        return False
    bound = set()
    for s in run:
        bound |= set(te.bound_names(ast.Module(body=[s], type_ignores=[])))
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and id(n) not in ids and n.id in bound:
            skipped["binds_used"] = skipped.get("binds_used", 0) + 1
            return False
    a, b = _first(run[0]), run[-1].end_lineno
    pre = data[starts[a - 1]:starts[a - 1] + run[0].col_offset]
    tail_lo = te.off(starts, b, run[-1].end_col_offset)
    tail_hi = starts[b] if b < len(starts) else len(data)
    tail = data[tail_lo:tail_hi].strip()
    if pre.strip() or (tail and not tail.startswith(b"#")):
        skipped["not_whole_lines"] = skipped.get("not_whole_lines", 0) + 1
        return False
    return True


def transform(src: str) -> tuple:
    tree = ast.parse(src)
    if te.uses_dynamic_names(tree):
        return src, 0, {"dynamic_namespace": 1}
    data = src.encode("utf-8")
    starts = te.line_starts(data)
    skipped, edits, gone = {}, [], set()
    for _owner, lst in _lists(tree):
        rm = _removed(lst)
        if not rm:
            continue
        mark = {id(s) for s in rm}
        for run in _runs(lst, mark) if len(rm) < len(lst) else [list(lst)]:
            if not _safe_run(run, tree, None, data, starts, skipped):
                mark -= {id(s) for s in run}
                continue
            a, b = _first(run[0]), run[-1].end_lineno
            lo = starts[a - 1]
            hi = starts[b] if b < len(starts) else len(data)
            whole = len(run) == len(lst)
            rep = (b" " * run[0].col_offset + b"pass\n") if whole else b""
            edits.append((lo, hi, rep))
            gone |= {id(s) for s in run}
    if not edits:
        return src, 0, skipped
    out, n = te.apply_edits(data, edits, skipped)
    new = out.decode("utf-8")
    want = ast.dump(_Prune(gone).visit(tree))
    if ast.dump(ast.parse(new)) != want:
        return src, 0, {"verify_failed": 1}
    return new, n, skipped


# ---- the layer: one CodeLayer over `transform`, registered by its catalog row (see layer_catalog.py) ----
import code_layer as cl  # noqa: E402

LAYER = "dead_branch"
MIN_BLOCK_CHARS = 525
_layer = cl.CodeLayer(LAYER, transform, needles=('return', 'raise', 'continue', 'break', 'if '), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
