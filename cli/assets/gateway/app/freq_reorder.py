"""freq_reorder: system-prompt segments most often referenced for the task class are advised to come first.

A segment is a system text block, or a paragraph of a system string. The reference rate comes ONLY from the
injectable history provider (`ref_rate`, key `<task class>:seg:<segment sha>`); with none it records
`skip:no_history`. The original order is kept (and recorded) so a retry can restore it. Position-sensitive
segments (an ordered step, a [position] marker) are never moved.
ADVISORY: records which segments would change slot; never edits the request.
Docs: docs/infra-savings/2026-12-21-freq-reorder.md. Engine, history, events: context_advice.py.
"""

from __future__ import annotations

import context_advice as ca

LAYER = "freq_reorder"
PARAMS: dict = {}                            # min_n (history observations required) is a shared PLACEHOLDER


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    return ca.history_reorder(blocks, cfg, "ref_rate")


_L = ca.AdviceLayer(LAYER, score, PARAMS, allow_system=True)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
