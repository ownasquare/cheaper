"""lowfreq_drop: System segments referenced in under 20 percent of the turns. A segment holding a directive (always, never, must, ...) is keep-set and is never marked by a drop layer.

ADVISORY: records what it would mark (counts, sizes, estimated tokens) and never edits the request.
Every threshold is a PLACEHOLDER (the owner gave none). Kill switch CHEAPER_LAYER_LOWFREQ_DROP=off|shadow|on, default off.
Docs: docs/infra-savings/2026-12-21-lowfreq-drop.md. Engine, keep-set, events: context_advice.py. Metrics and rule
helpers shared by the Batch 4 context family: b4_context.py.
"""

from __future__ import annotations

import b4_context as k
import context_advice as ca

LAYER = "lowfreq_drop"
PARAMS = k.params(30, max_freq=(0.2, 0.0, 1.0), min_turns=(3, 1, 1000))


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    pool, kept = k.sys_pool(blocks, cfg, drop=True)
    ms = k.metrics(blocks, cfg)
    fr = k.sys_freqs(pool, cfg, ms)
    adv = k.mark_when(blocks, cfg, lambda b, m, c: fr[b.index] < c.get("max_freq"), "drop",
                      lambda b, m: "freq=%.2f tokens=%d" % (fr[b.index], b.tokens), pool=pool, ms=ms)
    adv.detail["directive_kept"] = kept
    return adv


_L = ca.AdviceLayer(LAYER, score, PARAMS, allow_system=True)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
