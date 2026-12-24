"""topk_anneal: Once a conversation has more than 6 user turns (counted from the request body) it records moving top_k by -5 per further turn, never past 10.

Docs: docs/infra-savings/2026-12-21-topk-anneal.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; see the doc for what, if anything, it can write.
"""

from __future__ import annotations

import sampling_plan as sp

LAYER = "topk_anneal"
SPEC = sp.Spec(LAYER, "top_k", "anneal", step=-5, bound=10, baseline=40, baseline_source='assumed engine default (llama.cpp); the Messages API documents none',
               turns=6, hist_kind="", min_rate=0, writable=True)
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
