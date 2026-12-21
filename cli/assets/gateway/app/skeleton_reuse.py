"""Layer `skeleton_reuse` (fourth-wave 3): structural blocks the session sends again unchanged. SHADOW ONLY.

Spec: stable structural blocks hashed and stored; later calls send them by reference; a full render fallback
always exists. WHAT THE WIRE ALLOWS: the earlier lane's verdict (docs/infra-savings/2026-12-21-skeleton-reuse.md
on `wt/skeleton-reuse`) is that a by-reference send has no wire form: the provider needs the bytes, and the
cacheable prefix is already marked by `hoist` and `delta_context`. This layer measures the size of the
opportunity (blocks and tokens that are byte-identical to the previous request of the same session) and sends
nothing differently. Only digests are kept, never text.

DECISION LIBRARY (pure; the store is INJECTED)
  skeleton(body)        [(kind, digest, tokens)] for each `system` block and each `tools` entry, in order
  SessionStore          bounded LRU of {session: set of digests} (digests only); `seen_and_update` is the one
                        mutation and returns the digests that were already present
  stable_blocks(...)    the skeleton entries whose digest the previous request of the session already had
A block with cache_control is skipped (the client chose its cache boundary). The first request of a session has
nothing to compare, so it records `skip:first_request`.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from typing import Any, Optional

import tool_layer_core as core

LAYER = "skeleton_reuse"
MIN_TOKENS = 50            # PLACEHOLDER: a block under this is not worth a reference
REF_TOKENS = 8
MAX_SESSIONS = 256
MAX_DIGESTS = 512


def skeleton(body: dict) -> list:
    out = []
    s = body.get("system")
    for b in ([{"type": "text", "text": s}] if isinstance(s, str) else s if isinstance(s, list) else []):
        if isinstance(b, dict) and "cache_control" not in b:
            k = core.canon(b)
            if k:
                out.append(("system", core.digest(k), core.est_tokens(len(k))))
    for t in body.get("tools") if isinstance(body.get("tools"), list) else []:
        if isinstance(t, dict) and "cache_control" not in t:
            k = core.canon(t)
            if k:
                out.append(("tool", core.digest(k), core.est_tokens(len(k))))
    return out


class SessionStore:
    def __init__(self, max_sessions: int = MAX_SESSIONS, max_digests: int = MAX_DIGESTS) -> None:
        self._lock = threading.Lock()
        self._d: OrderedDict = OrderedDict()
        self.max_sessions, self.max_digests = max_sessions, max_digests

    def seen_and_update(self, session: str, digests: list) -> Optional[set]:
        """The digests the session already had, or None for its first request; then remember `digests`."""
        with self._lock:
            prev = self._d.get(session)
            self._d[session] = set(digests[: self.max_digests])
            self._d.move_to_end(session)
            while len(self._d) > self.max_sessions:
                self._d.popitem(last=False)
            return set(prev) if prev is not None else None


STORE = SessionStore()     # digests only; bounded; the one cross-request memory of this layer


def stable_blocks(entries: list, prev: Optional[set], min_tokens: int = MIN_TOKENS) -> list:
    if prev is None:
        return []
    return [e for e in entries if e[1] in prev and e[2] >= min_tokens]


def analyze(body: dict, recs: list, *, env: Any = None, session: str = "", store: Optional[SessionStore] = None,
            **_: Any) -> core.Result:
    if not session:
        return core.Result("no_session")
    entries = skeleton(body)
    prev = (store or STORE).seen_and_update(session, [e[1] for e in entries])
    if prev is None:
        return core.Result("first_request")
    st = stable_blocks(entries, prev, core.param(env, LAYER, "min_tokens", MIN_TOKENS, 1, 100000))
    saved = sum(max(0, e[2] - REF_TOKENS) for e in st)
    return core.Result("ok", len(st), saved, {
        "blocks_stable": len(st), "blocks_total": len(entries),
        "sums": {"blocks_would_reference": len(st)},
        "wire": "no by-reference form exists; cache_prefix owns the cacheable head"})


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Any = None, model: Any = None,
                store: Optional[SessionStore] = None) -> tuple:
    return core.run_shadow(LAYER, analyze, body, provider=provider, headers=headers, session=session,
                           sink=sink, env=env, model=model, needs_recs=False, store=store)
