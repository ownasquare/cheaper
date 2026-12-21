"""stop_extend: For a task class where one stop sequence ended at least 70 percent of prior answers (history kind 'stop_end', 200+ answers) it records appending that stop sequence to the caller's own list.

Docs: docs/infra-savings/2026-12-21-stop-extend.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; see the doc for what, if anything, it can write.
"""

from __future__ import annotations

import sampling_plan as sp

LAYER = "stop_extend"
SPEC = sp.Spec(LAYER, "stop_sequences", "stops", step=0.0, bound=None, baseline=None, baseline_source='',
               turns=0, hist_kind="stop_end", min_rate=0.7, writable=False)
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
