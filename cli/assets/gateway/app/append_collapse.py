"""append_collapse: local repeated list-append collapsing (spec append set, section 1).

A thin layer: the whole mechanism is `seq_fold.make_transform("append", "list")`, run by the shared engine
`code_layer.CodeLayer`. Sequences shorter than three statements, and any carrying a comment such as `# keep`, are
never touched.

Latency bound: the shared engine re-parses the whole block once per fold (`seq_fold._verify`), so time grows with
folds x block size. A block whose `(".append" count // 3) x characters` exceeds MAX_FOLD_COST is left whole and counted
as `too_costly`. The rule reads only the block, so the same block always gives the same output. Kill switch: CHEAPER_LAYER_APPEND_COLLAPSE off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-append-collapse.md.
"""
from __future__ import annotations

import code_layer as cl
import seq_fold as sf

LAYER = "append_collapse"
MIN_BLOCK_CHARS = 0
MAX_FOLD_COST = 150_000          # about 110 ms per block on the measuring Mac; the spec allows 200 ms added
_fold = sf.make_transform("append", "list")


def _bounded(src: str) -> tuple:
    if (src.count(".append") // sf.MIN_RUN) * len(src) > MAX_FOLD_COST:
        return src, 0, {"too_costly": 1}
    return _fold(src)


_layer = cl.CodeLayer(LAYER, _bounded, needles=(".append(",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
