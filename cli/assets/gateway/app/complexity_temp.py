"""complexity_temp: For a low-complexity request (no code fence, under 400 characters, none of the complexity keywords) it records lowering temperature by 0.2, never below 0.1.

Docs: docs/infra-savings/2026-12-21-complexity-temp.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; see the doc for what, if anything, it can write.
"""

from __future__ import annotations

import sampling_plan as sp

LAYER = "complexity_temp"
SPEC = sp.Spec(LAYER, "temperature", "complexity", step=-0.2, bound=0.1, baseline=1.0, baseline_source='docs: a request that omits temperature samples at 1.0',
               turns=0, hist_kind="", min_rate=0, writable=True)
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
