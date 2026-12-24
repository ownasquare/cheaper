"""age_compress: a block older than a turn threshold gets an additional compression pass (summarize or truncate).

Age is turns since the block was last referenced (the shared reference detector), not since it was written.
ADVISORY: records what it would compress and the estimated tokens; never edits the request.
Docs: docs/infra-savings/2026-12-21-age-compress.md. Engine, keep-set, events: context_advice.py.
"""

from __future__ import annotations

import context_advice as ca

LAYER = "age_compress"
PARAMS = {                                   # every default is a PLACEHOLDER (the owner gave none)
    "min_age": (6, 1, 1000),                 # turns since last referenced
    "min_tokens": (80, 1, 100000),           # a shorter block is not worth a pass
    "keep": (0.5, 0.0, 1.0),                 # share of a block that survives the pass
}


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    out, saved = [], 0
    for b in ca.candidates(blocks, cfg):
        if b.age >= cfg.get("min_age"):
            out.append((b.index, "compress", "age=%d tokens=%d" % (b.age, b.tokens)))
            saved += ca.est_saved(b, "compress", cfg.get("keep"))
    return ca.Advice(out, saved)


_L = ca.AdviceLayer(LAYER, score, PARAMS)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
