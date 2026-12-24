"""freq_adapt: For a task class whose logged rate (repeat_rate) is at least 0.25 on at least 200 requests it records moving frequency_penalty by +0.2, never past 1. With no history provider it records skip:no_history.

Docs: docs/infra-savings/2026-12-21-freq-adapt.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; see the doc for what, if anything, it can write.
"""

from __future__ import annotations

import sampling_plan as sp

LAYER = "freq_adapt"
SPEC = sp.Spec(LAYER, "frequency_penalty", "class_rate", step=0.2, bound=1.0, baseline=0.0, baseline_source='assumed engine default (Hugging Face / OpenAI-style 1.0 or 0.0); the Messages API documents none',
               turns=0, hist_kind="repeat_rate", min_rate=0.25, writable=True)
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
