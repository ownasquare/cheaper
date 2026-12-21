"""Layer `fragment_cache` (fragment 2): fragments repeated inside one request. SHADOW ONLY.

Spec: fragments over 40 tokens hashed; a repeated one replaced by a reference the local assembler expands;
session scoped. WHAT THE WIRE ALLOWS (measured by the earlier lane, docs/infra-savings/2026-12-21-fragment-set-
fragment-cache.md): a reference a LOCAL assembler expands before the provider call puts the same bytes on the
wire and avoids no billed token; only a label the MODEL reads (as `result_hash` does for whole results) removes
tokens, and that is not a lossless reference. So this layer records how many repeated fragments, and how many
tokens a model-visible back-reference would remove, and edits nothing.

DECISION LIBRARY (pure; the history is the body, no stored state)
  fragments(text)        paragraphs (blank-line separated), whitespace-normalised, at least MIN_TOKENS (40)
  repeats(sources)       {digest: occurrences} across the readable sources, for digests seen 2+ times
Readable sources: `system` text blocks, assistant text blocks, and plain tool_result text. A user text block (a
directive) is never read. A block with cache_control is skipped whole.
"""

from __future__ import annotations

from typing import Any

import tool_layer_core as core

LAYER = "fragment_cache"
MIN_TOKENS = 40          # the owner's threshold
REF_TOKENS = 10          # a back-reference's size


def fragments(text: str) -> list:
    out = []
    for p in text.split("\n\n"):
        q = " ".join(p.split())
        if core.est_tokens(len(q)) >= MIN_TOKENS:
            out.append(q)
    return out


def sources(body: dict, recs: list) -> list:
    out = []
    sysb = body.get("system")
    if isinstance(sysb, str):
        out.append(sysb)
    elif isinstance(sysb, list):
        out += [b["text"] for b in sysb if isinstance(b, dict) and b.get("type") == "text"
                and isinstance(b.get("text"), str) and "cache_control" not in b]
    for m in body.get("messages") or []:
        c = m.get("content") if isinstance(m, dict) and m.get("role") == "assistant" else None
        if isinstance(c, list):
            out += [b["text"] for b in c if isinstance(b, dict) and b.get("type") == "text"
                    and isinstance(b.get("text"), str) and "cache_control" not in b]
    out += [r.text for r in recs if r.kind == "tool_result" and not r.protected and r.text is not None
            and r.chars <= core.MAX_TEXT]
    return out


def repeats(srcs: list) -> dict:
    seen: dict = {}
    for s in srcs:
        for f in fragments(s):
            d = core.digest(f)
            seen.setdefault(d, [0, len(f)])[0] += 1
    return {d: v for d, v in seen.items() if v[0] >= 2}


def analyze(body: dict, recs: list, *, env: Any = None, **_: Any) -> core.Result:
    rep = repeats(sources(body, recs))
    extra = sum(n - 1 for n, _c in rep.values())
    saved = sum((n - 1) * max(0, core.est_tokens(c) - REF_TOKENS) for n, c in rep.values())
    return core.Result("ok", extra, saved, {
        "distinct_repeated_fragments": len(rep), "sums": {"fragments_would_reference": extra},
        "wire": "only a model-visible label avoids tokens; a locally expanded reference does not"})


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Any = None, model: Any = None) -> tuple:
    return core.run_shadow(LAYER, analyze, body, provider=provider, headers=headers, session=session,
                           sink=sink, env=env, model=model)
