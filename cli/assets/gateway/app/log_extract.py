"""log_extract: Repeated logging call extraction (owner spec gen set §2; first built for gen 2, section B).

A thin layer: the mechanism is `repeat_hoist.RepeatLayer` with the `repeat_detect.logs` detector, reading the python blocks
of the whole request in order. Threshold: 3 copies stay, the 4th and later may be shortened. Kill switch:
CHEAPER_LAYER_LOG_EXTRACT off | shadow | on (default off), the x-cheaper-layers-off header and CHEAPER_LAYERS_DISABLE.
Doc: docs/infra-savings/2026-12-21-log-extract.md.

Two guards are added here, because the shortened form drops the arguments and leaves only a label to find them by:
  ambiguous_ref  the label (`logger.info in load`) already fits two different calls, so the copy is sent in full.
  comment        the copy carries a comment inside its argument list, which the rewrite would drop.
"""
from __future__ import annotations

import io
import threading
import tokenize

import repeat_detect as rd
import repeat_hoist as rh

LAYER = "log_extract"
MIN_BLOCK_CHARS = 0
_state = threading.local()                     # per thread, reset for every ordered block list


def _reset() -> None:
    _state.calls, _state.first = {}, {}        # label -> call keys seen under it; call key -> label a copy points at


def _has_comment(span: bytes) -> bool:
    if b"#" not in span:
        return False
    return any(t.type == tokenize.COMMENT for t in tokenize.tokenize(io.BytesIO(span.lstrip()).readline))


def _detect(tree, data, starts) -> list:
    """`rd.logs`, with every copy that cannot be shortened safely marked as skipped. It only looks at earlier text, so
    a later message never changes how an earlier one is sent."""
    cands = sorted(rd.logs(tree, data, starts), key=lambda c: c.start)
    for c in cands:
        _state.calls.setdefault(c.label, set()).add(c.key)
        if _has_comment(data[c.start:c.end]):
            c.skip = "comment"
        elif len(_state.calls[_state.first.setdefault(c.key, c.label)]) > 1:
            c.skip = "ambiguous_ref"
    return cands


class _LogLayer(rh.RepeatLayer):
    def _plan(self, codes: list) -> tuple:
        _reset()
        return super()._plan(codes)

    def _single(self, src: str) -> tuple:
        _reset()
        return super()._single(src)


_, _threshold, _measure_only, _needles = rd.SPECS[LAYER]
_layer = _LogLayer(LAYER, _detect, threshold=_threshold, measure_only=_measure_only, needles=_needles)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
