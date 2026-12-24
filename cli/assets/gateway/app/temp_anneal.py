"""temp_anneal: Once a conversation has more than 6 user turns (counted from the request body) it records moving temperature by -0.02 per further turn, never past 0.1.

Docs: docs/infra-savings/2026-12-21-temp-anneal.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; see the doc for what, if anything, it can write.
"""

from __future__ import annotations

import sampling_plan as sp

LAYER = "temp_anneal"
SPEC = sp.Spec(LAYER, "temperature", "anneal", step=-0.02, bound=0.1, baseline=1.0, baseline_source='docs: a request that omits temperature samples at 1.0',
               turns=6, hist_kind="", min_rate=0, writable=True)
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
