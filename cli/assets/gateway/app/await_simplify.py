"""await_simplify: MEASURE ONLY: counts `await <constant>`.

A thin layer: the mechanism is `cr.await_transform`, run by the shared engine `code_layer.CodeLayer`.
`await <constant>` raises TypeError, so no rewrite preserves the program; nothing is rewritten.
Kill switch: CHEAPER_LAYER_AWAIT_SIMPLIFY off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-await-simplify.md.
"""
from __future__ import annotations

from typing import Any, Mapping, Optional

import code_layer as cl
import const_branch as cb
import const_rules as cr

LAYER = "await_simplify"
MIN_BLOCK_CHARS = 0
_layer = cl.CodeLayer(LAYER, cr.await_transform, needles=("await",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo

COUNT = "measured_await_const"


class _Counted:
    """The gateway's sink keeps only counts listed in `detail["sums"]`, so the measurement (which the engine files
    under `skipped`) is copied there: it then adds up in the counter `await_simplify.sum.measured_await_const`.
    Without this the layer measures nothing that survives the request."""

    def __init__(self, sink: Any) -> None:
        self.sink = sink

    def record(self, ev: Any) -> None:
        n = (ev.detail.get("skipped") or {}).get(COUNT)
        if n:
            ev.detail["sums"] = {COUNT: n}
        self.sink.record(ev)


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None, model: Optional[str] = None) -> tuple:
    """The engine's `pre_forward`, plus the kept count. Same keywords, so the generic stage calls it unchanged."""
    return _layer.pre_forward(body, provider=provider, headers=headers, session=session,
                              sink=None if sink is None else _Counted(sink), env=env, model=model)
