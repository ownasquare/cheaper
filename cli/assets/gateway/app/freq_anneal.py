"""freq_anneal: Once a conversation has more than 6 user turns (counted from the request body) it records moving frequency_penalty by +0.03 per further turn, never past 1.

Docs: docs/infra-savings/2026-12-21-freq-anneal.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; see the doc for what, if anything, it can write.
"""

from __future__ import annotations

import sampling_plan as sp

LAYER = "freq_anneal"
SPEC = sp.Spec(LAYER, "frequency_penalty", "anneal", step=0.03, bound=1.0, baseline=0.0, baseline_source='assumed engine default (Hugging Face / OpenAI-style 1.0 or 0.0); the Messages API documents none',
               turns=6, hist_kind="", min_rate=0, writable=True, ceiling=1.0)
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
