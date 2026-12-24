"""insert_collapse: local repeated list-insert collapsing (spec insert set, section 1).

A thin layer: the whole mechanism is `seq_fold.make_transform("insert", "list")`, run by the shared engine
`code_layer.CodeLayer`. Sequences shorter than three statements, and any carrying a comment such as `# keep`, are
never touched.

WORK BOUND: the shared engine re-parses the whole block once per sequence it folds, so the cost grows with
(sequences x block size); 300 sequences in an 18.7k-char block took 7 s. A block whose worst case (one sequence
per three "insert" words, times its length) passes MAX_PLAN_CHARS (20,000) is left alone (`work_bound`). The test is a pure
function of the block, so the same block gets the same answer on every turn. It bounds one block, not a history.

Kill switch: CHEAPER_LAYER_INSERT_COLLAPSE off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-insert-collapse.md.
"""
from __future__ import annotations

import code_layer as cl
import seq_fold as sf

LAYER = "insert_collapse"
MIN_BLOCK_CHARS = 0
MAX_PLAN_CHARS = 20_000                   # one sequence in a 20k block; about 30 ms on an idle machine
_fold = sf.make_transform("insert", "list")


def _bounded(src: str) -> tuple:
    if src.count("insert") // sf.MIN_RUN * len(src) > MAX_PLAN_CHARS:
        return src, 0, {"work_bound": 1}
    return _fold(src)


_layer = cl.CodeLayer(LAYER, _bounded, needles=(".insert(",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
