"""stop_opt: For a vendor with an explicitly tested entry in 'sampling_plan.VENDOR_STOPS' (empty today) it records the extra stop sequences it would append to the caller's own list, which is always kept. The table is meant to be updated only from logged early stops.

Docs: docs/infra-savings/2026-12-21-stop-opt.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; see the doc for what, if anything, it can write.
"""

from __future__ import annotations

import sampling_plan as sp

LAYER = "stop_opt"
SPEC = sp.Spec(LAYER, "stop_sequences", "stops", step=0.0, bound=None, baseline=None, baseline_source='',
               turns=0, hist_kind="vendor", min_rate=0, writable=False)
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
