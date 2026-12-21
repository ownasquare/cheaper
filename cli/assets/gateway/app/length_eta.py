"""length_eta: Once a conversation has more than 20 user turns (counted from the request body) it records moving eta_cutoff by -0.01 per further turn, never past 0.005 (floor).

Docs: docs/infra-savings/2026-12-21-length-eta.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; the Messages API has no such field on current models, so it only records. See the doc.
"""

from __future__ import annotations

import sampling_plan as sp

LAYER = 'length_eta'
SPEC = sp.Spec(LAYER, 'eta_cutoff', 'anneal', step=-0.01, bound=0.005, baseline=None, baseline_source='', turns=20, hist_kind='', min_rate=0, writable=True, budget='')
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
