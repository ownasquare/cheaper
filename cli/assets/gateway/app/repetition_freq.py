"""repetition_freq: For a task class whose logged repeat_rate (n-gram repetition over the recent window) is at least 0.25 on at least 200 requests it records moving frequency_penalty by +0.05, never past 2. With no history provider it records skip:no_history.

Docs: docs/infra-savings/2026-12-21-repetition-freq.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; the Messages API has no such field on current models, so it only records. See the doc.
"""

from __future__ import annotations

import sampling_plan as sp

LAYER = 'repetition_freq'
SPEC = sp.Spec(LAYER, 'frequency_penalty', 'class_rate', step=0.05, bound=2.0, baseline=0.0, baseline_source='assumed engine default 0.0 (neutral); the Messages API documents none', turns=0, hist_kind='repeat_rate', min_rate=0.25, writable=True, budget='')
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
