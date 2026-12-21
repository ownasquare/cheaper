"""length_topk: Once a conversation has more than 20 user turns (counted from the request body) it records moving top_k by -4 per further turn, never past 8 (floor).

Docs: docs/infra-savings/2026-12-21-length-topk.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; the Messages API has no such field on current models, so it only records. See the doc.
"""

from __future__ import annotations

import sampling_plan as sp

LAYER = 'length_topk'
SPEC = sp.Spec(LAYER, 'top_k', 'anneal', step=-4, bound=8, baseline=40, baseline_source='assumed engine default 40 (llama.cpp); the Messages API documents none', turns=20, hist_kind='', min_rate=0, writable=True, budget='')
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
