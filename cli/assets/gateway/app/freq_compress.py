"""freq_compress: a block whose logged reference frequency is under a threshold gets a stronger compression pass.

The frequency comes ONLY from the injectable history provider (`ref_rate`, key `<task class>:<block sha>`,
at least `min_n` observations); with none it records `skip:no_history` and never invents a number.
ADVISORY: records what it would compress; never edits the request.
Docs: docs/infra-savings/2026-12-21-freq-compress.md. Engine, history, events: context_advice.py.
"""

from __future__ import annotations

import context_advice as ca

LAYER = "freq_compress"
PARAMS = {                                   # every default is a PLACEHOLDER (the owner gave none)
    "max_rate": (0.1, 0.0, 1.0),             # a block referenced in under this share of requests
    "keep": (0.4, 0.0, 1.0),                 # share of a block that survives the stronger pass
}


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    pool = ca.candidates(blocks, cfg)
    rates, why = ca.rates_for(pool, cfg, "ref_rate")
    if not rates:
        return ca.Advice(skip=why or "no_history")
    out, saved = [], 0
    for b in pool:
        r = rates.get(b.index)
        if r is not None and r < cfg.get("max_rate"):
            out.append((b.index, "compress", "rate=%.2f" % r))
            saved += ca.est_saved(b, "compress", cfg.get("keep"))
    return ca.Advice(out, saved, "", {"with_history": len(rates), "pool": len(pool)})


_L = ca.AdviceLayer(LAYER, score, PARAMS)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
