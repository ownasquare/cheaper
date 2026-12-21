"""remaining_out_minp: When less than 20 percent of the remaining output budget (max_tokens minus the output the session already used, estimated from the turn count) is left it records moving min_p by -0.05, never past 0.05 (floor).

Docs: docs/infra-savings/2026-12-21-remaining-out-minp.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; the Messages API has no such field on current models, so it only records. See the doc.
"""

from __future__ import annotations

import sampling_plan as sp

LAYER = 'remaining_out_minp'
SPEC = sp.Spec(LAYER, 'min_p', 'remaining', step=-0.05, bound=0.05, baseline=0.1, baseline_source='assumed common recommended 0.1 (the llama.cpp default 0.05 would already sit on this floor); the Messages API documents none', turns=0, hist_kind='', min_rate=0.2, writable=True, budget='out')
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
