"""sim_merge: adjacent highly similar blocks would be merged (shared content once plus unique suffixes).

Two blocks are adjacent when they are consecutive in the request, from the same role, both text and both
free of the keep-set and of position sensitivity. Similarity is the Jaccard overlap of their distinct words;
the saving is the later block's share of words it has in common with the earlier one. A merge that would
save under `min_save` tokens (the owner's 50) is skipped.
ADVISORY: records which blocks would merge into which; never edits the request.
Docs: docs/infra-savings/2026-12-21-sim-merge.md. Engine, keep-set, events: context_advice.py.
"""

from __future__ import annotations

import context_advice as ca

LAYER = "sim_merge"
PARAMS = {
    "min_sim": (0.8, 0.1, 1.0),              # PLACEHOLDER: Jaccard overlap of distinct words
    "min_save": (50, 1, 100000),             # the owner's guard: skip under 50 estimated tokens
}


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    pool = {b.index: b for b in ca.candidates(blocks, cfg, kinds=("text",)) if not b.position}
    out, saved, small = [], 0, 0
    for b in pool.values():
        a = pool.get(b.index - 1)
        if a is None or a.role != b.role or not a.words or not b.words:
            continue
        inter = len(a.words & b.words)
        sim = inter / len(a.words | b.words)
        if sim < cfg.get("min_sim"):
            continue
        gain = int(b.tokens * inter / len(b.words))
        if gain < cfg.get("min_save"):
            small += 1
            continue
        out.append((b.index, "merge", "into=%d sim=%.2f" % (a.index, sim)))
        saved += gain
    return ca.Advice(out, saved, "", {"skipped_under_min_save": small})


_L = ca.AdviceLayer(LAYER, score, PARAMS)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
