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


_ENGINE_READS_WHOLE = 5000     # context_advice._probe reads a block up to this length in full


def _mentioned_later(b: ca.Block) -> bool:
    """A later turn refers to the block. A tool_use is matched by its own result, which shares its turn, so
    only a mention from a later human turn counts for it."""
    return b.last_ref_turn > b.turn if b.kind == "tool_use" else b.ref_count > 0


def _keep_more(blocks: list) -> None:
    """Keep-set rules the shared engine cannot give this layer. It probes only the first 4000 and last 1000
    characters of a block, so a marker, error, directive or open item in the middle of a long block was
    missed; and pairing could mark a half that is required or still referred to."""
    for b in blocks:
        if b.protected or len(b.text) <= _ENGINE_READS_WHOLE:
            continue
        if ca._REQUIRED.search(b.text):
            b.protected = "required"
        elif ca._ERROR.search(b.text):
            b.protected = "error"
        elif b.role == "user" and b.kind == "text" and ca._DIRECTIVE.search(b.text):
            b.protected = "directive"
        elif ca._OPEN.search(b.text):
            b.protected = "open_item"
    for b in blocks:
        if not b.protected and b.pair >= 0:
            partner = blocks[b.pair]
            if partner.protected or _mentioned_later(partner):
                b.protected = "tool_pair"


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    _keep_more(blocks)
    out, saved = [], 0
    dens, age, cap = cfg.get("min_density"), cfg.get("min_age"), cfg.get("max_marks")
    taken: set = set()                       # flagged blocks and their partners: what the engine will mark
    sums = {"flagged": 0, "flagged_drop": 0, "flagged_summarize": 0, "flagged_tokens_est": 0}
    for b in ca.candidates(blocks, cfg):
        if b.ref_count == 0 and b.age >= age and b.density >= dens:
            act = "drop" if b.density >= 2 * dens else "summarize"
            sums["flagged"] += 1
            sums["flagged_" + act] += 1
            sums["flagged_tokens_est"] += ca.est_saved(b, act, cfg.get("summary_keep"))
            need = {b.index, b.pair} - {-1}
            if len(taken | need) > cap:      # the engine clips by position and would split the pair
                continue
            taken |= need
            out.append((b.index, act, "age=%d density=%.1f unreferenced" % (b.age, b.density)))
            saved += ca.est_saved(b, act, cfg.get("summary_keep"))
    # `sums` reaches the gateway's counters (GET /api/v1/layers, counters.more): the log of what would go.
    return ca.Advice(out, saved, detail={"sums": sums})


_L = ca.AdviceLayer(LAYER, score, PARAMS)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
