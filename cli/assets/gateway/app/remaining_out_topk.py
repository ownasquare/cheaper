"""remaining_out_topk: When less than 20 percent of the remaining output budget (max_tokens minus the output the session already used, estimated from the turn count) is left it records moving top_k by -10, never past 1 (floor).

Docs: docs/infra-savings/2026-12-21-remaining-out-topk.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; the Messages API has no such field on current models, so it only records. See the doc.
"""

from __future__ import annotations

import sampling_plan as sp

LAYER = 'remaining_out_topk'
SPEC = sp.Spec(LAYER, 'top_k', 'remaining', step=-10, bound=1, baseline=40, baseline_source='assumed engine default 40 (llama.cpp); the Messages API documents none', turns=0, hist_kind='', min_rate=0.2, writable=True, budget='out')
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
