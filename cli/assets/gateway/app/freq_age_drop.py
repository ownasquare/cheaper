"""freq_age_drop: Low reference frequency times high age.

ADVISORY: records what it would mark (counts, sizes, estimated tokens) and never edits the request.
Every threshold is a PLACEHOLDER (the owner gave none). Kill switch CHEAPER_LAYER_FREQ_AGE_DROP=off|shadow|on, default off.
Docs: docs/infra-savings/2026-12-21-freq-age-drop.md. Engine, keep-set, events: context_advice.py. Metrics and rule
helpers shared by the Batch 4 context family: b4_context.py.
"""

from __future__ import annotations

import b4_context as k
import context_advice as ca

LAYER = "freq_age_drop"
PARAMS = k.params(100, max_freq=(0.1, 0.0, 1.0), min_turns=(3, 1, 1000), min_age=(4, 0, 1000))


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    return k.mark_when(blocks, cfg, lambda b, m, c: m.freq < c.get("max_freq"), "drop",
                       lambda b, m: "freq=%.2f age=%d" % (m.freq, b.age))


_L = ca.AdviceLayer(LAYER, score, PARAMS)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
