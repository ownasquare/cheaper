"""mirostat_eta_adapt: For a deterministic request (a code fence, a JSON-schema ask, an explicit exact word or a structured output format, from 'temp_adapt.deterministic_signals') it records lowering mirostat_eta by 0.1 to no lower than 0.01. Open-ended requests keep the original value.

Docs: docs/infra-savings/2026-12-21-mirostat-eta-adapt.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; see the doc for what, if anything, it can write.
"""

from __future__ import annotations

import sampling_plan as sp

LAYER = "mirostat_eta_adapt"
SPEC = sp.Spec(LAYER, "mirostat_eta", "det", step=-0.1, bound=0.01, baseline=0.1, baseline_source='assumed engine default (llama.cpp); the Messages API documents none',
               turns=0, hist_kind="", min_rate=0, writable=True)
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
