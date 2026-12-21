"""short_answer: For a short single-line question classed yes_no, status or lookup, whose class has a logged short-answer success rate of at least 90 percent (history kind 'short_success', 200+ answers), it records the stop sequence it would append to constrain the answer to one line.

Docs: docs/infra-savings/2026-12-21-short-answer.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; see the doc for what, if anything, it can write.
"""

from __future__ import annotations

import sampling_plan as sp

LAYER = "short_answer"
SPEC = sp.Spec(LAYER, "stop_sequences", "stops", step=0.0, bound=None, baseline=None, baseline_source='',
               turns=0, hist_kind="short_success", min_rate=0.9, stops=("\n",), writable=False)
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
