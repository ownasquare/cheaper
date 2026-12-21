"""b4_context: shared block metrics and rule helpers for the 34 Batch 4 CONTEXT advisory layers.

Each layer module (size_sum, zero_ref_drop, sys_reorder, ...) is a PARAMS table plus a few lines that call one
helper here. The engine (block splitting, keep-set, reference detector, events, kill switch) stays in
context_advice.py; this module only adds per-block METRICS derived from the request body itself and the
three rule shapes the family needs (mark by predicate, reorder by key, tool-result field view).

ADVISORY: nothing here edits a request. Every threshold is a PLACEHOLDER (the owner gave none).
Docs: docs/infra-savings/2026-12-21-batch4-context.md (family) and one stub per layer.

METRICS (all from the body; the gateway keeps no clock and no state)
    turns     human turns of later blocks that reference the block (the engine's reference detector)
    refs      distinct later blocks that reference it           tool_refs  of those, tool_use blocks
    freq      reference turns / turns since written, 0..1       recent     reference turns in the last 3 turns
    recency   1 / (1 + age), age = turns since last referenced  cost       tokens x turns carried so far
    dep       summed overlap strength of its referencers        info       distinct / total words (1.0 = no repeats)
    toolrate  tool_refs per turn carried                        tooldens   tool_refs per 100 tokens
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from typing import Any, Callable, Optional

import context_advice as ca

RECENT_WINDOW = 3


@dataclass
class M:
    turns: frozenset
    refs: int
    tool_refs: int
    dep: int
    span: int
    freq: float
    recent: int
    recency: float
    cost: int
    info: float
    toolrate: float
    tooldens: float


def params(min_tokens: int = 40, **extra: tuple) -> dict:
    """A layer's PARAMS: the common ones plus its own; every default is a PLACEHOLDER."""
    base = {"min_tokens": (min_tokens, 1, 100_000), "keep_share": (0.25, 0.0, 1.0), "min_moved": (2, 1, 400)}
    base.update(extra)
    return base


def _info(text: str) -> float:
    wl = ca.word_list(text)
    return (len(set(wl)) / len(wl)) if wl else 1.0


def metrics(blocks: list, cfg: ca.Config) -> dict:
    """`{block index: M}` for every block. Same references as the engine's detector, plus which turns and kinds."""
    cur, ov = cfg.current_turn, cfg.get("ref_overlap")
    words_at: dict = {}
    idents_at: dict = {}
    for b in blocks:
        for w in b.rare:
            words_at.setdefault(w, []).append(b.index)
        for t in b.idents:
            idents_at.setdefault(t, []).append(b.index)
    out: dict = {}
    for b in blocks:
        hits: dict = {}
        for w in b.rare:
            for j in words_at.get(w, ()):
                if j > b.index and blocks[j].msg > b.msg:
                    hits[j] = hits.get(j, 0) + 1
        for t in b.idents:
            for j in idents_at.get(t, ()):
                if j > b.index and blocks[j].msg > b.msg:
                    hits[j] = hits.get(j, 0) + ov
        refs = [j for j, c in hits.items() if c >= ov]
        turns = frozenset(blocks[j].turn for j in refs)
        span = max(1, cur - b.turn + 1)
        tool = sum(1 for j in refs if blocks[j].kind == "tool_use")
        out[b.index] = M(
            turns, len(refs), tool, sum(hits[j] for j in refs), span, min(1.0, len(turns) / span),
            sum(1 for t in turns if t >= cur - RECENT_WINDOW + 1), 1.0 / (1 + b.age), b.tokens * span,
            _info(b.text), tool / span, tool / max(1.0, b.tokens / 100.0))
    return out


def _val(cfg: ca.Config, name: str, default: Any) -> Any:
    return cfg.values.get(name, default)


def mark_when(blocks: list, cfg: ca.Config, pred: Callable, action: Any, why: Callable, *,
              kinds: Optional[tuple] = None, roles: Optional[tuple] = None, pool: Optional[list] = None,
              ms: Optional[dict] = None) -> ca.Advice:
    """Mark every candidate block for which `pred(block, M, cfg)` holds. `action` is a name or `fn(b, M, cfg)`;
    `why(b, M)` is the reason text (numbers only). A layer with a `min_turns` parameter needs that many human
    turns (`skip:short_history`); one with `min_age` skips blocks referenced more recently than that."""
    if "min_turns" in cfg.values and cfg.current_turn < cfg.get("min_turns"):
        return ca.Advice(skip="short_history", detail={"turns": cfg.current_turn})
    ms = ms if ms is not None else metrics(blocks, cfg)
    min_age = _val(cfg, "min_age", 0)
    cand = pool if pool is not None else ca.candidates(blocks, cfg, roles=roles, kinds=kinds)
    out, saved = [], 0
    for b in cand:
        m = ms[b.index]
        if b.age < min_age or not pred(b, m, cfg):
            continue
        act = action(b, m, cfg) if callable(action) else action
        out.append((b.index, act, why(b, m)))
        saved += ca.est_saved(b, act, _val(cfg, "keep_share", 0.25))
    return ca.Advice(out, saved, "", {"pool": len(cand)})


def reorder_by(blocks: list, cfg: ca.Config, key: Callable, label: str, *, roles: Optional[tuple] = None,
               pool: Optional[list] = None) -> ca.Advice:
    """Advise ordering the text blocks by `key(block, M)`, highest first (ties keep the request order). Position-
    sensitive blocks are never in the pool. Marks the blocks whose slot would change; the original order is kept."""
    ms = metrics(blocks, cfg)
    pool = pool if pool is not None else [b for b in ca.candidates(blocks, cfg, roles=roles, kinds=("text",))
                                          if not b.position]
    if len(pool) < 2:
        return ca.Advice(skip="pool_too_small", detail={"pool": len(pool)})
    k = {b.index: key(b, ms[b.index]) for b in pool}
    want = sorted(pool, key=lambda b: (-k[b.index], b.index))
    out = [(w.index, "reorder", "%s=%.3f to_slot=%d" % (label, k[w.index], b.index))
           for w, b in zip(want, pool) if w.index != b.index]
    if len(out) < cfg.get("min_moved"):
        return ca.Advice(detail={"pool": len(pool), "moved": 0})
    return ca.Advice(out, 0, "", {"pool": len(pool), "moved": len(out), "order": [w.index for w in want][:100],
                                  "original_order_kept": True})


# ------------------------------------------------------------------------------ tool-result field view
def entropy(s: str) -> float:
    """Shannon entropy in bits per character of the first 2000 characters (hashes and base64 are near 4 to 6)."""
    s = s[:2000]
    if not s:
        return 0.0
    n, c = len(s), {}
    for ch in s:
        c[ch] = c.get(ch, 0) + 1
    return -sum(v / n * math.log2(v / n) for v in c.values())


def fields_of(b: ca.Block) -> list:
    """`[(key, value text)]` of the top-level fields of a JSON-object tool result, else []. Read only."""
    if b.kind != "tool_result" or b.chars > ca.MAX_BLOCK_CHARS or not b.text.lstrip().startswith("{"):
        return []
    try:
        obj = json.loads(b.text)
    except ValueError:
        return []
    if not isinstance(obj, dict):
        return []
    return [(str(k), v if isinstance(v, str) else json.dumps(v, default=str)) for k, v in obj.items()]


def unref_fields(b: ca.Block, blocks: list, min_tokens: int, min_entropy: float = 0.0) -> tuple:
    """`(fields, tokens)` of the fields of tool result `b` that no LATER non-tool-result block names (by key word
    or by an identifier inside the value), each of `min_tokens` or more and with entropy over `min_entropy`.
    Counts and sizes only: no key and no value leaves this function."""
    words: set = set()
    idents: set = set()
    for x in blocks:
        if x.index > b.index and x.msg > b.msg and x.kind != "tool_result":
            words |= x.words
            idents |= x.idents
    n = toks = 0
    for k, v in fields_of(b):
        t = ca.est_tokens(len(k) + len(v) + 4)
        if t < min_tokens or entropy(v) < min_entropy:
            continue
        kw = ca.word_list(k)
        if not kw or any(w in words for w in kw) or k.lower() in idents or (ca.identifiers(v) & idents):
            continue
        n, toks = n + 1, toks + t
    return n, toks


def field_rule(blocks: list, cfg: ca.Config, min_entropy: float = 0.0) -> ca.Advice:
    out, saved, fields = [], 0, 0
    for b in ca.candidates(blocks, cfg, kinds=("tool_result",)):
        n, toks = unref_fields(b, blocks, cfg.get("field_min_tokens"), min_entropy)
        if n:
            out.append((b.index, "truncate", "fields=%d tokens=%d" % (n, toks)))
            saved, fields = saved + toks, fields + n
    return ca.Advice(out, saved, "", {"unreferenced_fields": fields})


# ------------------------------------------------------------------------------ repeated tool errors (measure only)
_EXC = re.compile(r"\b([A-Z][A-Za-z0-9_]*(?:Error|Exception))\b")


def error_repeats(blocks: list, cfg: ca.Config) -> ca.Advice:
    """Count repeat tool errors of one exception type. An error result is in the keep-set (`error`), so this never
    marks a block: it records how many repeats a reference to the first would have covered, and their tokens."""
    seen: dict = {}
    repeats = rtok = 0
    for b in blocks:
        if b.kind != "tool_result" or b.tokens < cfg.get("min_tokens"):
            continue
        m = _EXC.search(ca._probe(b.text))
        if not m:
            continue
        if m.group(1) in seen:
            repeats, rtok = repeats + 1, rtok + b.tokens
        else:
            seen[m.group(1)] = b.index
    return ca.Advice([], 0, "", {"measure_only": True, "error_types": len(seen), "repeat_errors": repeats,
                                 "repeat_tokens": rtok})


# ------------------------------------------------------------------------------ system-prompt segments
def sys_pool(blocks: list, cfg: ca.Config, *, drop: bool) -> tuple:
    """`(segments, directive_kept)`: system segments of `min_tokens`+ with no keep-set reason. A segment that holds
    a directive is also kept out of every DROP layer (a directive is keep-set), and counted."""
    pool = ca.candidates(blocks, cfg, roles=("system",))
    if not drop:
        return pool, 0
    keep = [b for b in pool if not ca._DIRECTIVE.search(ca._probe(b.text))]
    return keep, len(pool) - len(keep)


def sys_freqs(pool: list, cfg: ca.Config, ms: dict) -> dict:
    """Reference frequency per segment: the history provider's logged rate when it has one (kind `ref_rate`),
    else the one derived from this request."""
    rates, _ = ca.rates_for(pool, cfg, "ref_rate", seg=True)
    return {b.index: rates.get(b.index, ms[b.index].freq) for b in pool}


def risk_gain(pool: list, order: list, freq: dict) -> float:
    """How much of the frequency-weighted truncation risk a reorder removes, 0..1. The tail of the system prompt
    is what a length cap cuts, so risk = sum(frequency x position share), position share 0 first and 1 last.
    `order` is the advised order of the same blocks' indices."""
    n = len(pool)
    tot = sum(freq[b.index] for b in pool)
    if n < 2 or tot <= 0:
        return 0.0
    now = sum(freq[b.index] * i / (n - 1) for i, b in enumerate(pool))
    new = sum(freq[i] * p / (n - 1) for p, i in enumerate(order))
    return max(0.0, (now - new) / tot)
