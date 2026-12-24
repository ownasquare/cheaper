"""while_else_simplify: a constant-condition while-else is reduced to its sound form.

A thin layer: the mechanism is `cb.make_transform(cr.while_rule)`, run by the shared engine `code_layer.CodeLayer`.
`while <false>` becomes its else; `while <true>` loses its else only when no `break` targets the loop.
Kill switch: CHEAPER_LAYER_WHILE_ELSE_SIMPLIFY off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-while-else-simplify.md.
"""
from __future__ import annotations

import ast

import code_layer as cl
import const_branch as cb
import const_eval as ce
import const_rules as cr

LAYER = "while_else_simplify"
# The spec floor is "under 70 tokens"; with the repo estimate of 3.5 chars per token that is 245 characters.
MIN_BLOCK_CHARS = 245
# The needle has no trailing space: `while(0):` is valid Python and "while " would miss it.
# The engine re-parses the whole block after every edit, so the cost of a block grows with (edits x characters). A block
# whose product would pass this is left whole (`work_bound`), to stay under the spec's 200 ms added p95 (section 8).
MAX_WORK_CHARS = 120_000
_rewrite = cb.make_transform(cr.while_rule)


def _transform(src: str) -> tuple:
    found = sum(1 for n in ast.walk(ast.parse(src))
                if isinstance(n, ast.While) and n.orelse and ce.truthiness(n.test) is not None)
    if not found:
        return src, 0, {}
    if (found + 1) * len(src) > MAX_WORK_CHARS:
        return src, 0, {"work_bound": 1}
    return _rewrite(src)


_layer = cl.CodeLayer(LAYER, _transform, needles=("while",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
