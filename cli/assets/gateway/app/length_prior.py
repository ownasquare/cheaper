"""length_prior: For a task class whose logged median output is under 120 tokens it records adding one short system note of the typical length. It never changes the request.

Docs: docs/infra-savings/2026-12-21-length-prior.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; see the doc for what, if anything, it can write.
"""

from __future__ import annotations

import sampling_plan as sp

LAYER = "length_prior"
SPEC = sp.Spec(LAYER, "system_note", "note", step=0.0, bound=None, baseline=None, baseline_source='',
               turns=0, hist_kind="median_output", min_rate=0, writable=False)
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
