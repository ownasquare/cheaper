"""Adaptive context relevance decay: an ADVISORY scorer (spec section 2 of the AST-diff set).

Each bulky context item (a tool result, an assistant text block) loses importance with the turns since
it was last referenced; the score maps to keep, compress or digest. This module scores. It never edits a
request and is NOT an `apply_more` stage; a consumer (the `prune` sibling, a compression layer) decides
what to do with a candidate. Design, definitions and the net arithmetic: docs/infra-savings/
2026-12-21-relevance-decay-step-zero.md.

PREFIX STABILITY (the hard part). A decision that changes between turns moves the provider's cached
prefix. So a decision is a pure function of the history UP TO A CHECKPOINT STEP, and the checkpoint moves
only on a cold call (gap past the cache lifetime); every other call replays the same decisions. A decision
is also never taken on a session's first call (the cache state is unknown, so it counts as warm).

Local only, no model, no network, no new dependency. Never raises (a fault returns an empty plan and is
counted by the caller). Logs and ledger rows hold counts, sizes and hashes, never prompt text.
Kill switches: CHEAPER_LAYER_RELEVANCE_DECAY=off|shadow|on (default off), CHEAPER_LAYERS_DISABLE=1,
header x-cheaper-layers-off. Header x-cheaper-literal keeps every item.
"""

from __future__ import annotations

import hashlib
import math
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk

LAYER = "relevance_decay"
BASIS = "decay_net_estimate"
KEEP, COMPRESS, DIGEST = 0, 1, 2
LEVEL_NAME = ("keep", "compress", "digest")
READ_EQ, WRITE_EQ = 0.1, 1.25        # cache read / 5-minute write, in fresh-input-token equivalents
LITERAL_HEADER = "x-cheaper-literal"
_TRUE = ("1", "true", "yes", "on")


def _num(env: Mapping[str, str], key: str, default: float, lo: float, hi: float) -> float:
    try:
        v = float(str(env.get(key, "")).strip())
    except ValueError:
        return default
    return v if math.isfinite(v) and lo <= v <= hi else default


@dataclass(frozen=True)
class DecayConfig:
    fn: str = "exp"                  # exp | linear
    half_life: float = 12.0          # rounds (exp)
    horizon: float = 36.0            # rounds until score 0 (linear)
    compress_below: float = 0.5
    digest_below: float = 0.25
    keep_last_rounds: int = 6        # referenced this recently: never decays
    min_item_tokens: int = 200
    min_gain_tokens: int = 50
    min_gain_share: float = 0.2
    ref_threshold: float = 1.0       # shared anchor weight that counts as a reference
    max_messages: int = 1500
    max_chars: int = 2_000_000
    max_anchors: int = 24
    scan_chars: int = 20_000         # per block, anchors are read from this much text
    budget_ms: float = 150.0         # abort (a no-op) past this; the layer budget is 200 ms
    cold_gap_s: float = 3600.0       # cache lifetime assumed until usage shows no 1-hour write
    allow_warm: bool = False         # a warm checkpoint almost never pays (step zero, section 5)
    warm_horizon_calls: int = 20
    head_lines: int = 12
    tail_lines: int = 6
    digest_chars: int = 500

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> "DecayConfig":
        """Fail closed: an unreadable or out-of-range value keeps the default."""
        import os
        env = os.environ if env is None else env
        d = cls()
        fn = str(env.get("CHEAPER_DECAY_FN", d.fn)).strip().lower()
        cb = _num(env, "CHEAPER_DECAY_COMPRESS_BELOW", d.compress_below, 0.01, 1.0)
        db = _num(env, "CHEAPER_DECAY_DIGEST_BELOW", d.digest_below, 0.0, 1.0)
        return cls(fn=fn if fn in ("exp", "linear") else d.fn,
                   half_life=_num(env, "CHEAPER_DECAY_HALF_LIFE", d.half_life, 1.0, 1000.0),
                   horizon=_num(env, "CHEAPER_DECAY_HORIZON", d.horizon, 2.0, 5000.0),
                   compress_below=cb, digest_below=min(db, cb),
                   keep_last_rounds=int(_num(env, "CHEAPER_DECAY_KEEP_LAST", d.keep_last_rounds, 1, 500)),
                   allow_warm=str(env.get("CHEAPER_DECAY_ALLOW_WARM", "")).strip().lower() in _TRUE)


# ------------------------------------------------------------- anchors (no model, no network)

_PATH = re.compile(r"[\w.~-]*(?:/[\w.~-]+)+")
_FILE = re.compile(r"\b[\w-]+\.(?:py|js|ts|tsx|jsx|json|md|toml|ya?ml|sh|html|css|go|rs|java|rb|cpp|sql|txt|lock|cfg|ini)\b")
_IDENT = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]{4,}\b")
_INNER_CAP = re.compile(r"[a-z0-9][A-Z]")
_MARKERS = re.compile(
    r"\?\s*(?:$|\n)|\b(?:TODO|FIXME|XXX|HACK|decide|decision|open question|option [A-Z0-9]|trade-?off|"
    r"blocked|unresolved|need to confirm|waiting on)\b", re.I | re.M)


def anchors(text: str, cap: int = 0, scan: int = 20_000) -> dict:
    """Distinctive names in `text` with a weight: paths (and their file name) and code-like identifiers.
    A reference is shared anchor weight, so no model is needed to say "this still talks about that"."""
    out: dict = {}
    t = text[:scan]
    for m in _PATH.findall(t):
        if len(m) >= 5 and any(c.isalpha() for c in m):
            out[m] = 1.0
            base = m.rsplit("/", 1)[-1]
            if "." in base and len(base) >= 3:
                out[base] = 1.0
    for m in _FILE.findall(t):
        out[m] = 1.0
    for m in _IDENT.findall(t):
        if m in out:
            continue
        shaped = "_" in m.strip("_") or _INNER_CAP.search(m) or (
            any(c.isdigit() for c in m) and any(c.isalpha() for c in m))
        if shaped:
            out[m] = 1.0 if len(m) >= 10 else 0.5
    if cap and len(out) > cap:
        out = dict(sorted(out.items(), key=lambda kv: (-kv[1], -len(kv[0]), kv[0]))[:cap])
    return out


def content_hash(text: str) -> str:
    return hashlib.blake2b(text.encode("utf-8", "replace"), digest_size=6).hexdigest()


def decay_score(age: int, cfg: DecayConfig) -> float:
    """Importance after `age` rounds without a reference: 1.0 now, falling to 0."""
    if age <= 0:
        return 1.0
    if cfg.fn == "linear":
        return max(0.0, 1.0 - age / cfg.horizon)
    return 0.5 ** (age / cfg.half_life)


def level_for(score: float, cfg: DecayConfig) -> int:
    return DIGEST if score < cfg.digest_below else (COMPRESS if score < cfg.compress_below else KEEP)


# ------------------------------------------------------------------------ the block model


@dataclass
class _Blk:
    mi: int                 # message index
    bj: int                 # block index (0 for a bare string content)
    role: str
    kind: str               # user_text | assistant_text | tool_use | tool_result | thinking | binary
    text: str
    step: int
    exempt: str = ""        # a reason, when the TYPE alone keeps it
    ident: str = ""         # tool_use id, or the tool_use_id a result answers
    err: bool = False


def _steps(msgs: list) -> tuple:
    """`step(i)`: assistant messages before message i, plus one when i is itself an assistant."""
    out, a = [], 0
    for m in msgs:
        if isinstance(m, dict) and m.get("role") == "assistant":
            a += 1
        out.append(a)
    return out, a


def _result_text(content: Any) -> tuple:
    if isinstance(content, str):
        return content, False
    if not isinstance(content, list):
        return "", content is not None
    parts, other = [], False
    for b in content:
        if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str):
            parts.append(b["text"])
        else:
            other = True
    return "\n".join(parts), other


def _input_text(inp: Any, limit: int = 8000) -> str:
    """The strings inside a tool_use input, for anchors only."""
    out, stack, n = [], [inp], 0
    while stack and n < limit:
        v = stack.pop()
        if isinstance(v, str):
            out.append(v)
            n += len(v)
        elif isinstance(v, dict):
            stack.extend(v.values())
        elif isinstance(v, list):
            stack.extend(v)
    return "\n".join(out)


def _blocks(msgs: list, steps: list, n: int) -> list:
    out: list = []
    for mi in range(n):
        m = msgs[mi]
        if not isinstance(m, dict):
            continue
        role, c = m.get("role"), m.get("content")
        if isinstance(c, str):
            kind = "user_text" if role == "user" else "assistant_text"
            out.append(_Blk(mi, 0, role, kind, c, steps[mi]))
            continue
        if not isinstance(c, list):
            continue
        for bj, b in enumerate(c):
            if not isinstance(b, dict):
                continue
            t = b.get("type")
            if t == "text":
                kind = "user_text" if role == "user" else "assistant_text"
                blk = _Blk(mi, bj, role, kind, b["text"] if isinstance(b.get("text"), str) else "", steps[mi])
            elif t == "tool_result":
                txt, other = _result_text(b.get("content"))
                blk = _Blk(mi, bj, role, "tool_result", txt, steps[mi],
                           exempt="binary" if other else "", ident=str(b.get("tool_use_id") or ""),
                           err=bool(b.get("is_error")))
            elif t == "tool_use":
                blk = _Blk(mi, bj, role, "tool_use", _input_text(b.get("input")), steps[mi],
                           ident=str(b.get("id") or ""))
            elif t in ("thinking", "redacted_thinking"):
                blk = _Blk(mi, bj, role, "thinking", "", steps[mi], exempt="thinking")
            else:
                blk = _Blk(mi, bj, role, "binary", "", steps[mi], exempt="binary")
            if "cache_control" in b and not blk.exempt:
                blk.exempt = "client_breakpoint"
            out.append(blk)
    return out
