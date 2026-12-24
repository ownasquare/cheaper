"""density_sum: a block whose density-to-recent-reference-rate ratio is over a threshold is marked for an
earlier summary.

ratio = density / max(reference rate, rate_floor), where the rate is references per turn since the block was
written (from the reference detector), and 0 once nothing has referred to the block for `recent_turns` turns.
A dense block nobody refers to lately scores high; a dense block that is referenced every turn does not.
ADVISORY: records what it would mark; never edits the request.
Docs: docs/infra-savings/2026-12-21-density-sum.md. Engine, keep-set, events: context_advice.py.
"""

from __future__ import annotations

import context_advice as ca

LAYER = "density_sum"
PARAMS = {                                   # every default is a PLACEHOLDER
    "min_ratio": (12.0, 1.0, 100000.0),
    "rate_floor": (0.25, 0.01, 10.0),        # references per turn below which the rate counts as this floor
    "min_age": (1, 0, 1000),
    "summary_keep": (0.25, 0.0, 1.0),
    "recent_turns": (3, 1, 1000),            # turns without a reference after which the rate counts as 0
    "sweep_chars": (200_000, 0, 10_000_000), # characters of long blocks read whole, per request
}
_ENGINE_READS_WHOLE = 5000                   # context_advice._probe reads a block up to this length in full


def _long_block_reason(b: ca.Block) -> str:
    """The keep-set on the whole of a long block. The shared engine probes only its first 4000 and last 1000
    characters, so a required marker, error, directive or open item in the middle was missed."""
    if ca._REQUIRED.search(b.text):
        return "required"
    if ca._ERROR.search(b.text):
        return "error"
    if b.role == "user" and b.kind == "text" and ca._DIRECTIVE.search(b.text):
        return "directive"
    return "open_item" if ca._OPEN.search(b.text) else ""


def _clear(b: ca.Block, budget: list, read: set) -> bool:
    """True when `b` may be marked. A long block is read whole, within one character budget per request; one
    that does not fit is kept (`unread`), so a slow host or a huge block can never get a required block marked."""
    if not b.protected and b.index not in read and len(b.text) > _ENGINE_READS_WHOLE:
        if len(b.text) > budget[0]:
            b.protected = "unread"
        else:
            budget[0] -= len(b.text)
            read.add(b.index)
            b.protected = _long_block_reason(b)
    return not b.protected


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    out, saved = [], 0
    budget, read = [cfg.get("sweep_chars")], set()
    for b in ca.candidates(blocks, cfg):
        recent = b.age < cfg.get("recent_turns")
        rate = b.ref_count / max(1, cfg.current_turn - b.turn) if recent else 0.0
        ratio = b.density / max(rate, cfg.get("rate_floor"))
        if ratio >= cfg.get("min_ratio") and b.age >= cfg.get("min_age"):
            if not _clear(b, budget, read):
                continue
            if b.pair >= 0 and not _clear(blocks[b.pair], budget, read):  # pairing would mark it too
                b.protected = "tool_pair"
                continue
            out.append((b.index, "summarize", "density=%.1f rate=%.2f ratio=%.1f" % (b.density, rate, ratio)))
            saved += ca.est_saved(b, "summarize", cfg.get("summary_keep"))
    # `sums` reaches the gateway's counters (GET /api/v1/layers, counters.more): the log of what was marked,
    # counted before the engine's `max_marks` cap and tool pairing.
    return ca.Advice(out, saved, detail={"sums": {"flagged": len(out), "flagged_tokens_est": saved}})


_L = ca.AdviceLayer(LAYER, score, PARAMS)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
