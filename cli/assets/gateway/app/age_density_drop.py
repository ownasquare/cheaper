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
_CHECK_BUDGET = 300_000        # characters read whole per request


def _mentioned_later(b: ca.Block) -> bool:
    """A later turn refers to the block. A tool_use is matched by its own result, which shares its turn, so
    only a mention from a later human turn counts for it."""
    return b.last_ref_turn > b.turn if b.kind == "tool_use" else b.ref_count > 0


def _reason(text: str, role: str, kind: str) -> str:
    """The keep-set reason found anywhere in the whole text, or ""."""
    if ca._REQUIRED.search(text):
        return "required"
    if ca._ERROR.search(text):
        return "error"
    if role == "user" and kind == "text" and ca._DIRECTIVE.search(text):
        return "directive"
    return "open_item" if ca._OPEN.search(text) else ""


def _cleared(b: ca.Block, blocks: list, state: dict) -> bool:
    """May this block, with its pair, be marked? The shared engine reads only the first 4000 and last 1000
    characters of a block, so a long one is read whole here, only when it is about to be marked, and within
    `_CHECK_BUDGET` characters per request: what cannot be checked is kept. Pairing must not mark a half that
    is kept or still referred to."""
    for x in [b] + ([blocks[b.pair]] if b.pair >= 0 else []):
        if not x.protected and len(x.text) > _ENGINE_READS_WHOLE and x.index not in state["read"]:
            if len(x.text) > state["budget"]:
                x.protected = "unchecked"
            else:
                state["budget"] -= len(x.text)
                state["read"].add(x.index)
                x.protected = _reason(x.text, x.role, x.kind)
        if x.protected or (x is not b and _mentioned_later(x)):
            b.protected = b.protected or "tool_pair"
            return False
    return True


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    out, saved = [], 0
    dens, age, cap = cfg.get("min_density"), cfg.get("min_age"), cfg.get("max_marks")
    taken: set = set()                       # flagged blocks and their partners: what the engine will mark
    state = {"budget": _CHECK_BUDGET, "read": set()}
    sums = {"flagged": 0, "flagged_drop": 0, "flagged_summarize": 0, "flagged_tokens_est": 0}
    for b in ca.candidates(blocks, cfg):
        if b.ref_count == 0 and b.age >= age and b.density >= dens and not b.protected:
            if not _cleared(b, blocks, state):
                continue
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
