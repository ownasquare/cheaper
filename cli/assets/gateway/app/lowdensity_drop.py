"""lowdensity_drop: System segments whose unique words per total words is under 0.4 (unique tokens per total). A segment holding a directive (always, never, must, ...) is keep-set and is never marked by a drop layer.

ADVISORY: records what it would mark (counts, sizes, estimated tokens) and never edits the request.
Every threshold is a PLACEHOLDER (the owner gave none). Kill switch CHEAPER_LAYER_LOWDENSITY_DROP=off|shadow|on, default off.
Docs: docs/infra-savings/2026-12-21-lowdensity-drop.md. Engine, keep-set, events: context_advice.py. Metrics and rule
helpers shared by the Batch 4 context family: b4_context.py.
"""

from __future__ import annotations

import b4_context as k
import context_advice as ca

LAYER = "lowdensity_drop"
PARAMS = k.params(30, max_info=(0.4, 0.0, 1.0))


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    pool, kept = k.sys_pool(blocks, cfg, drop=True)
    adv = k.mark_when(blocks, cfg, lambda b, m, c: m.info < c.get("max_info"), "drop",
                      lambda b, m: "info=%.2f tokens=%d" % (m.info, b.tokens), pool=pool)
    adv.detail["directive_kept"] = kept
    return adv


_L = ca.AdviceLayer(LAYER, score, PARAMS, allow_system=True)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
