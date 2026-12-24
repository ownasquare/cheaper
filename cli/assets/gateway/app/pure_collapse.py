"""pure_collapse: Repeated pure-call collapsing.

A thin layer over `local_bind.transform("pure")` (engine doc: 2026-12-21-local-bind-engine.md). Threshold: three repeats in one
straight-line run of one function; first copy wrapped in a walrus, later copies the short name; guarded otherwise measure-only.
Kill switch: CHEAPER_LAYER_PURE_COLLAPSE off | shadow | on (default off), the x-cheaper-layers-off header and CHEAPER_LAYERS_DISABLE.
Extra guard here: a rewritten function that also has `name +=`/`|=`/`*=`... is left in full, because an
in-place operator on an alias can change what the call returns and the engine only watches the names it reads.
Doc: docs/infra-savings/2026-12-21-pure-collapse.md.
"""
from __future__ import annotations

import ast

import code_layer as cl
import local_bind as lb

LAYER = "pure_collapse"
MIN_BLOCK_CHARS = 0
_bind = lb.transform("pure")
_FN = (ast.FunctionDef, ast.AsyncFunctionDef)


def _may_mutate_alias(n) -> bool:
    """An augmented assignment to a bare name can change a shared object. `+= 1` and `-= 2` are let through:
    they raise on list, set, dict and str (array types are the documented limit)."""
    if not (isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name)):
        return False
    number = isinstance(n.value, ast.Constant) and type(n.value.value) in (int, float)
    return not (number and isinstance(n.op, (ast.Add, ast.Sub)))


def _bound_beside_mutation(fn) -> bool:
    nodes = list(ast.walk(fn))
    bound = any(isinstance(n, ast.NamedExpr) and n.target.id.startswith(lb.PREFIX["pure"]) for n in nodes)
    return bound and any(_may_mutate_alias(n) for n in nodes)


def _transform(src: str) -> tuple:
    new, edits, skipped = _bind(src)
    if edits and any(isinstance(n, _FN) and _bound_beside_mutation(n) for n in ast.walk(ast.parse(new))):
        return src, 0, {**skipped, "alias_augassign": 1}
    return new, edits, skipped


_layer = cl.CodeLayer(LAYER, _transform, needles=("def ",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
