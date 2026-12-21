"""remaining_ctx_repetition: When less than 20 percent of the remaining context window (soft input limit minus the estimated request) is left it records moving repetition_penalty by +0.1, never past 2 (cap).

Docs: docs/infra-savings/2026-12-21-remaining-ctx-repetition.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; the Messages API has no such field on current models, so it only records. See the doc.
"""

from __future__ import annotations

import sampling_plan as sp

LAYER = 'remaining_ctx_repetition'
SPEC = sp.Spec(LAYER, 'repetition_penalty', 'remaining', step=0.1, bound=2.0, baseline=1.0, baseline_source='assumed engine default 1.0 (neutral); the Messages API documents none', turns=0, hist_kind='', min_rate=0.2, writable=True, budget='ctx')
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
