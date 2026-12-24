"""Shared engine for the shadow recorders over `tools`, `tool_use` and `tool_result` blocks (group "Tools").

WHAT THIS IS
------------
Several layers (tool_batch, default_elide, incremental_tools, tool_compress, result_fingerprint, fragment_cache,
skeleton_reuse, request_collapse, model_race) look at the tool traffic of a request and record what they WOULD do:
counts, sizes and estimated tokens, never text. `run_shadow` is their one `pre_forward` body: it returns the
caller's own body object, so a shadow recorder cannot change a byte of the request. `result_hash` (a real rewrite)
has its own module and only reuses the readers here.

READERS
-------
`walk(body)` returns one `Rec` per `tool_use` and per `tool_result`. It never reads a user text block (a user
directive), a system block or an assistant text block. A block is PROTECTED (`Rec.protected` names why) when it
carries `cache_control`, is an error result, has a non-plain result content, is a `tool_use` with no `tool_result`
yet (unresolved) or a `tool_result` with no `tool_use` (orphan). `Rec.last` is True for a block in the last user
message; a rewrite may only DECIDE there (nonllm_compress.py's rule), a recorder may read it.

NUMBERS
-------
Tokens are chars / 3.5 (there is no tokenizer in the gateway) and every event says so (`BASIS`). Thresholds the
owner gave are constants named in each module; any other is a PLACEHOLDER read from `CHEAPER_<LAYER>_<NAME>`.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk

CHARS_PER_TOKEN = 3.5
BASIS = "chars_over_3.5_no_tokenizer_shadow"
MAX_RECS = 2000          # a bound: past it the request is skipped whole, so the cost stays flat
MAX_TEXT = 400_000       # a tool_result longer than this is read at its length only (never hashed)


def est_tokens(chars: int) -> int:
    return int(math.ceil(chars / CHARS_PER_TOKEN)) if chars > 0 else 0


def digest(s: str, size: int = 8) -> str:
    return hashlib.blake2b(s.encode("utf-8", "replace"), digest_size=size).hexdigest()


def canon(obj: Any) -> Optional[str]:
    try:
        return json.dumps(obj, sort_keys=True, separators=(",", ":"), default=str)
    except (TypeError, ValueError):
        return None


def param(env: Optional[Mapping[str, str]], layer: str, name: str, default: Any, lo: Any, hi: Any) -> Any:
    """A placeholder threshold: CHEAPER_<LAYER>_<NAME>, clamped to [lo, hi]; a bad value is the default."""
    raw = (os.environ if env is None else env).get("CHEAPER_%s_%s" % (layer.upper(), name.upper()))
    if raw is None or str(raw).strip() == "":
        return default
    try:
        v = float(str(raw).strip())
        if not math.isfinite(v):
            return default
        v = min(max(v, lo), hi)
        return int(v) if isinstance(default, int) else v
    except (TypeError, ValueError):
        return default


def plain_text(blk: dict) -> Optional[str]:
    """The text of a tool_result made only of plain text blocks, else None (an image, a citation, a
    cache_control on an inner block: not plain, left alone)."""
    c = blk.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list) and c and all(
            isinstance(x, dict) and x.get("type") == "text" and isinstance(x.get("text"), str)
            and set(x) <= {"type", "text"} for x in c):
        return "\n".join(x["text"] for x in c)
    return None


@dataclass
class Rec:
    mi: int                       # message index
    bi: int                       # block index
    kind: str                     # "tool_use" | "tool_result"
    id: str
    name: str = ""                # the tool name (a result takes its use's name)
    inp: Any = None               # tool_use input
    ik: Optional[str] = None      # digest of name + canonical input (the CALL), on both halves
    text: Optional[str] = None    # tool_result plain text
    chars: int = 0
    protected: str = ""
    last: bool = False
    paired: Optional[int] = None  # index into the rec list of the other half


def walk(body: dict) -> list:
    """Every tool_use and tool_result of the request, in order, with protections marked."""
    msgs = body.get("messages") or []
    last = lk.last_user_index(body)
    recs: list = []
    by_use: dict = {}
    for mi, m in enumerate(msgs):
        c = m.get("content") if isinstance(m, dict) else None
        if not isinstance(c, list):
            continue
        for bi, b in enumerate(c):
            if not isinstance(b, dict):
                continue
            t, tid = b.get("type"), b.get("id") if b.get("type") == "tool_use" else b.get("tool_use_id")
            if t not in ("tool_use", "tool_result") or not isinstance(tid, str):
                continue
            if len(recs) >= MAX_RECS:
                raise OverflowError("too_many_blocks")
            r = Rec(mi, bi, t, tid, last=(mi == last))
            if "cache_control" in b:
                r.protected = "cache_control"
            if t == "tool_use":
                nm = b.get("name")
                r.name = nm if isinstance(nm, str) and 0 < len(nm) <= 64 else "unknown"
                r.inp = b.get("input")
                ck = canon(r.inp)
                r.ik = digest(r.name + "\x00" + ck) if ck is not None else None
                by_use[tid] = len(recs)
            else:
                txt = plain_text(b)
                if b.get("is_error"):
                    r.protected = r.protected or "error"
                elif txt is None:
                    r.protected = r.protected or "not_plain"
                else:
                    r.text, r.chars = txt, len(txt)
            recs.append(r)
    for i, r in enumerate(recs):
        if r.kind == "tool_result":
            u = by_use.get(r.id)
            if u is None:
                r.protected = r.protected or "orphan"
            else:
                r.paired, recs[u].paired = u, i
                r.name, r.ik = recs[u].name, recs[u].ik
    for r in recs:
        if r.kind == "tool_use" and r.paired is None:
            r.protected = r.protected or "unresolved"
    return recs


# ------------------------------------------------------------------------------- the shadow seam


@dataclass
class Result:
    """What one analysis found. `would` counts the candidates; `est_tokens` is an ESTIMATE of the input
    tokens it would avoid per request (chars / 3.5), None when no honest estimate exists."""
    reason: str = "ok"
    would: int = 0
    est_tokens: Optional[int] = None
    detail: dict = field(default_factory=dict)


@dataclass
class Ctx:
    layer: str
    mode: str
    result: Result
    applied: bool = False


Analyze = Callable[..., Result]


def run_shadow(layer: str, analyze: Analyze, body: Any, *, provider: str = "anthropic", headers: Any = None,
               session: str = "", sink: Any = None, env: Optional[Mapping[str, str]] = None,
               model: Any = None, needs_recs: bool = True, **kw: Any) -> tuple:
    """`(body, ctx)`; ctx is None when the layer is off (nothing read, nothing recorded). `on` is read as
    `shadow`: the caller's body object comes back either way. A fault is a counted skip, never an error."""
    mode = lk.layer_mode(layer, headers, env)
    if mode == "off":
        return body, None
    with lk.timed() as t:
        try:
            if provider != "anthropic" or not lk.is_anthropic_messages(body):
                res = Result("shape")
            else:
                recs = walk(body) if needs_recs else []
                res = analyze(body, recs, env=env, session=session, headers=headers, model=model, **kw)
        except OverflowError:
            res = Result("too_many_blocks")
        except Exception as exc:           # a layer fault must never reach the request
            res = Result("error:" + type(exc).__name__)
    action = "shadow" if (res.reason == "ok" and res.would) else "skip:" + ("nothing_eligible" if res.reason == "ok" else res.reason)
    sums = dict(res.detail.get("sums") or {})
    sums["would"] = res.would
    if res.est_tokens is not None:
        sums["est_tokens_would_avoid"] = res.est_tokens
    lk.emit(sink, lk.LayerEvent(
        layer, mode, action, False, session=session, reason=res.reason, overhead_ms=t.ms,
        detail={**{k: v for k, v in res.detail.items() if k != "sums"}, "sums": sums, "basis": BASIS,
                "wired": "shadow_only"}))
    return body, Ctx(layer, mode, res)
