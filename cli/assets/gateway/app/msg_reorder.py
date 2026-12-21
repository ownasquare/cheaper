"""msg_reorder: system-message segments advised to come in order of their relevance to the task class.

Same engine as freq_reorder, a different signal: `relevance` (key `<task class>:seg:<segment sha>`), the
logged share of past requests of this class in which the segment was relevant, where freq_reorder uses how
often it was referenced. History comes ONLY from the injectable provider; with none it records
`skip:no_history`. The original order is kept; position-sensitive segments are never moved.
ADVISORY: records which segments would change slot; never edits the request.
Docs: docs/infra-savings/2026-12-21-msg-reorder.md. Engine, history, events: context_advice.py.
"""

from __future__ import annotations

import context_advice as ca

LAYER = "msg_reorder"
PARAMS: dict = {}                            # min_n (history observations required) is a shared PLACEHOLDER


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    return ca.history_reorder(blocks, cfg, "relevance")


_L = ca.AdviceLayer(LAYER, score, PARAMS, allow_system=True)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
