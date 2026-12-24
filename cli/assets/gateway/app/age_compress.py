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
    "read_chars": (300_000, 0, 10_000_000),  # long-block text re-read per request, for the p95 limit
}


_ENGINE_READS_WHOLE = 5000                    # context_advice._probe reads a block up to this length in full


def _keep_more(blocks: list, min_age: int, left: int) -> None:
    """The engine looks for the keep-set in a long block's two ends only, so a [keep] or [required] marker (or
    an error, directive or open item) in the middle was missed. Read the whole block, up to `left` characters
    per request; a block that no longer fits is kept, never marked unread."""
    for b in blocks:
        if b.protected or b.age < min_age or len(b.text) <= _ENGINE_READS_WHOLE:
            continue
        if len(b.text) > left:
            b.protected = "unread"
            continue
        left -= len(b.text)
        if ca._REQUIRED.search(b.text):
            b.protected = "required"
        elif ca._ERROR.search(b.text):
            b.protected = "error"
        elif b.role == "user" and b.kind == "text" and ca._DIRECTIVE.search(b.text):
            b.protected = "directive"
        elif ca._OPEN.search(b.text):
            b.protected = "open_item"


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    min_age, cap = cfg.get("min_age"), cfg.get("max_marks")
    _keep_more(blocks, min_age, cfg.get("read_chars"))
    out, saved = [], 0
    taken: set = set()                        # marked blocks and their tool partners (the engine pulls them in)
    for b in ca.candidates(blocks, cfg):
        if b.age < min_age:
            continue
        # A tool pair is marked together, so a recent or protected half spares both.
        if b.pair >= 0 and (blocks[b.pair].protected or blocks[b.pair].age < min_age):
            continue
        need = {b.index, b.pair} - {-1}
        if len(taken | need) > cap:           # the engine clips by position and would split the pair
            continue
        taken |= need
        out.append((b.index, "compress", "age=%d tokens=%d" % (b.age, b.tokens)))
        saved += ca.est_saved(b, "compress", cfg.get("keep"))
    # `sums` reaches the gateway's counters (GET /api/v1/layers, counters.more): the log of what would go.
    return ca.Advice(out, saved, detail={"sums": {"marked": len(taken), "marked_tokens_est": saved}})


_L = ca.AdviceLayer(LAYER, score, PARAMS)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
