"""length_freq: Once a conversation has more than 20 user turns it records ONE step of -0.02 on frequency_penalty, never past 0 (the second, longer-session threshold).

Docs: docs/infra-savings/2026-12-21-length-freq.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; see the doc for what, if anything, it can write.
"""

from __future__ import annotations

import sampling_plan as sp

LAYER = "length_freq"
SPEC = sp.Spec(LAYER, "frequency_penalty", "length", step=-0.02, bound=0.0, baseline=0.0, baseline_source='assumed engine default (Hugging Face / OpenAI-style 1.0 or 0.0); the Messages API documents none',
               turns=20, hist_kind="", min_rate=0, writable=True)
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
