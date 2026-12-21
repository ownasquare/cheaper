"""length_temp: Once a conversation has more than 20 user turns it records ONE step of -0.03 on temperature, never past 0.05 (the second, longer-session threshold).

Docs: docs/infra-savings/2026-12-21-length-temp.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; see the doc for what, if anything, it can write.
"""

from __future__ import annotations

import sampling_plan as sp

LAYER = "length_temp"
SPEC = sp.Spec(LAYER, "temperature", "length", step=-0.03, bound=0.05, baseline=1.0, baseline_source='docs: a request that omits temperature samples at 1.0',
               turns=20, hist_kind="", min_rate=0, writable=True)
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
