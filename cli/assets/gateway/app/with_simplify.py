"""with_simplify: `with nullcontext():` becomes its body.

A thin layer: the mechanism is `cr.with_rule` wrapped by `_rule` below, run by the shared engine `code_layer.CodeLayer`.
Python has no constant context manager: only a provably contextlib `nullcontext()` with no `as` is rewritten.
A block that could replace the name behind the proof's back (a `from x import *` other than contextlib's, or
an assignment or del of some `.nullcontext` attribute) is left alone, counted as `unproven_name`.
Kill switch: CHEAPER_LAYER_WITH_SIMPLIFY off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-with-simplify.md.
"""
from __future__ import annotations

import code_layer as cl
import const_branch as cb
import const_rules as cr

LAYER = "with_simplify"
MIN_BLOCK_CHARS = 175


def _rule(site):
    """The shared nullcontext rule, plus the rebinding check that with_else_simplify already applies."""
    plan = cr.with_rule(site)
    if plan is None or isinstance(plan, str):
        return plan
    return "unproven_name" if cr._may_be_rebound(site.tree) else plan


_layer = cl.CodeLayer(LAYER, cb.make_transform(_rule), needles=("nullcontext",), min_block_chars=MIN_BLOCK_CHARS,
                      version="2")

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
