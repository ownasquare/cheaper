"""age_density_drop: blocks that are both old and high-density are marked for dropping or summarization.

ADVISORY: records what it would mark (counts, sizes, estimated tokens) and never edits the request.
Docs: docs/infra-savings/2026-12-21-age-density-drop.md. Engine, keep-set, events: context_advice.py.
"""

from __future__ import annotations

import context_advice as ca

LAYER = "age_density_drop"
PARAMS = {                                   # every default is a PLACEHOLDER (the owner gave none)
    "min_age": (4, 1, 1000),                 # turns since the block was last referenced
    "min_density": (3.0, 1.0, 1000.0),       # estimated tokens per distinct word
    "summary_keep": (0.25, 0.0, 1.0),        # share of a block that survives a summary
}


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    out, saved = [], 0
    dens, age = cfg.get("min_density"), cfg.get("min_age")
    for b in ca.candidates(blocks, cfg):
        if b.ref_count == 0 and b.age >= age and b.density >= dens:
            act = "drop" if b.density >= 2 * dens else "summarize"
            out.append((b.index, act, "age=%d density=%.1f unreferenced" % (b.age, b.density)))
            saved += ca.est_saved(b, act, cfg.get("summary_keep"))
    return ca.Advice(out, saved)


_L = ca.AdviceLayer(LAYER, score, PARAMS)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
