"""sys_reorder: Higher reference frequency first when it lowers truncation risk. A length cap cuts the tail of the system prompt, so the advice is only recorded when moving the often-referenced segments earlier removes a share of that risk.

ADVISORY: records what it would mark (counts, sizes, estimated tokens) and never edits the request.
Every threshold is a PLACEHOLDER (the owner gave none). Kill switch CHEAPER_LAYER_SYS_REORDER=off|shadow|on, default off.
Docs: docs/infra-savings/2026-12-21-sys-reorder.md. Engine, keep-set, events: context_advice.py. Metrics and rule
helpers shared by the Batch 4 context family: b4_context.py.
"""

from __future__ import annotations

import b4_context as k
import context_advice as ca

LAYER = "sys_reorder"
PARAMS = k.params(30, min_gain=(0.05, 0.0, 1.0), min_turns=(3, 1, 1000))


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    if cfg.current_turn < cfg.get("min_turns"):
        return ca.Advice(skip="short_history", detail={"turns": cfg.current_turn})
    pool, _ = k.sys_pool(blocks, cfg, drop=False)
    pool = [b for b in pool if not b.position]
    ms = k.metrics(blocks, cfg)
    fr = k.sys_freqs(pool, cfg, ms)
    adv = k.reorder_by(blocks, cfg, lambda b, m: fr[b.index], "freq", pool=pool)
    if not adv.marked:
        return adv
    order = adv.detail.get("order", [])
    gain = k.risk_gain(pool, order, fr) if len(order) == len(pool) else 1.0
    if gain < cfg.get("min_gain"):
        return ca.Advice(detail={"pool": len(pool), "moved": 0, "risk_gain": round(gain, 3)})
    adv.detail["risk_gain"] = round(gain, 3)
    return adv


_L = ca.AdviceLayer(LAYER, score, PARAMS, allow_system=True)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
