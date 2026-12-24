"""eviction_predict: a block whose logged reference rate is low and that has gone unreferenced for several
turns is marked for earlier eviction or summarization.

The rate comes ONLY from the injectable history provider (`ref_rate`, key `<task class>:<block sha>`, at
least `min_n` observations); with none it records `skip:no_history`. Under half the threshold the block is
an `evict` candidate, otherwise a `summarize` candidate.
ADVISORY: records what it would mark; never edits the request.
Docs: docs/infra-savings/2026-12-21-eviction-predict.md. Engine, history, events: context_advice.py.
"""

from __future__ import annotations

import context_advice as ca

LAYER = "eviction_predict"
PARAMS = {                                   # every default is a PLACEHOLDER (the owner gave none)
    "min_rate": (0.05, 0.0, 1.0),            # logged share of requests that refer to the block
    "min_age": (3, 1, 1000),                 # turns since last referenced
    "summary_keep": (0.25, 0.0, 1.0),
}


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    pool = [b for b in ca.candidates(blocks, cfg) if b.age >= cfg.get("min_age")]
    rates, why = ca.rates_for(pool, cfg, "ref_rate")
    if not rates:
        return ca.Advice(skip=why or "no_history")
    out, saved, thr = [], 0, cfg.get("min_rate")
    for b in pool:
        r = rates.get(b.index)
        if r is not None and r < thr:
            act = "evict" if r < thr / 2 else "summarize"
            out.append((b.index, act, "rate=%.3f age=%d" % (r, b.age)))
            saved += ca.est_saved(b, act, cfg.get("summary_keep"))
    return ca.Advice(out, saved, "", {"with_history": len(rates), "pool": len(pool)})


_L = ca.AdviceLayer(LAYER, score, PARAMS)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
