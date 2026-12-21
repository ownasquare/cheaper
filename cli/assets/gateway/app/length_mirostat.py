"""length_mirostat: Once a conversation has more than 20 user turns (counted from the request body) it records moving mirostat_tau by -0.1 per further turn, never past 0.5 (floor).

Docs: docs/infra-savings/2026-12-21-length-mirostat.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; the Messages API has no such field on current models, so it only records. See the doc.
"""

from __future__ import annotations

import sampling_plan as sp

LAYER = 'length_mirostat'
SPEC = sp.Spec(LAYER, 'mirostat_tau', 'anneal', step=-0.1, bound=0.5, baseline=5.0, baseline_source='assumed engine default 5.0 (llama.cpp); the Messages API documents none', turns=20, hist_kind='', min_rate=0, writable=True, budget='')
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
