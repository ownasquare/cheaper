"""recency_reorder: blocks ordered by the turn they were last referenced, most recent first.

ADVISORY: records which blocks would change slot and by how many places; never edits the request. Only
text blocks that are not position-sensitive are in the pool (an ordered step, a tool block, the first block
of the request and a [position] marker are never moved).
Docs: docs/infra-savings/2026-12-21-recency-reorder.md. Engine, keep-set, events: context_advice.py.
"""

from __future__ import annotations

import context_advice as ca

LAYER = "recency_reorder"
PARAMS = {"min_moved": (2, 1, 400)}          # PLACEHOLDER: fewer moved blocks than this is not worth a reorder


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    pool = [b for b in ca.candidates(blocks, cfg, kinds=("text",)) if not b.position]
    if len(pool) < 2:
        return ca.Advice(skip="pool_too_small", detail={"pool": len(pool)})
    want = sorted(pool, key=lambda b: (-b.last_ref_turn, b.index))
    out = [(w.index, "reorder", "ref_turn=%d to_slot=%d" % (w.last_ref_turn, b.index))
           for w, b in zip(want, pool) if w.index != b.index]
    if len(out) < cfg.get("min_moved"):
        return ca.Advice(detail={"pool": len(pool), "moved": 0})
    pos = {b.index: k for k, b in enumerate(pool)}
    shift = max(abs(pos[w.index] - k) for k, w in enumerate(want))
    return ca.Advice(out, 0, "", {"pool": len(pool), "moved": len(out), "max_shift": shift,
                                  "order": [w.index for w in want][:100], "original_order_kept": True})


_L = ca.AdviceLayer(LAYER, score, PARAMS)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
