"""remaining_ctx_frequency: When less than 20 percent of the remaining context window (soft input limit minus the estimated request) is left it records moving frequency_penalty by +0.05, never past 2 (cap).

Docs: docs/infra-savings/2026-12-21-remaining-ctx-frequency.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; the Messages API has no such field on current models, so it only records. See the doc.
"""

from __future__ import annotations

import sampling_plan as sp

LAYER = 'remaining_ctx_frequency'
SPEC = sp.Spec(LAYER, 'frequency_penalty', 'remaining', step=0.05, bound=2.0, baseline=0.0, baseline_source='assumed engine default 0.0 (neutral); the Messages API documents none', turns=0, hist_kind='', min_rate=0.2, writable=True, budget='ctx')
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
