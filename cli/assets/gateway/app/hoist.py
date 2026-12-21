"""Layer: session-level system-prompt hoisting (spec section 5), as a head breakpoint.

THE SPEC'S DESIGN AND THE PART THAT SURVIVES
--------------------------------------------
The spec: pull the invariant part of the system instructions into one canonical block,
hash it once per session, and send it through the provider's prompt-caching API so the
invariant prefix is a cache hit from the second call. On Anthropic that is a
`cache_control` breakpoint at the end of the HEAD (tools, then system). That is all this
layer does; it finds the end of the head, and it only marks when the head has repeated.

DIFFERENCES FROM THE SPEC, ON PURPOSE
  * "Invariant" is decided by observation, not by guessing which instructions vary: the head
    is hoisted only when its digests equal the previous call's, so a system prompt that carries
    a timestamp or a per-request id is never marked. Marking one would pay the cache-write
    premium (1.25x) on every call and read nothing.
  * That means the first marked call is the SECOND call of a session and the first cache read
    is the third. The spec said "from the second call"; the extra call is the price of not
    marking a head that turns out to change.
  * "Cheaper's own operational prompts": the gateway injects none, so there is nothing of ours
    to hoist. Only the caller's head is considered.
  * "Rebuilt only when the content hash changes" is `head_changed`: the call after a change
    compares equal to the new head and is marked then.

Everything else (the 4-breakpoint cap, the client-already-caches rule, thinking and empty
blocks, the model minimum, the 5-minute gap, self-disable after two marked calls with no read)
is shared with delta_context through cache_prefix.CacheLayer. Run both with
cache_prefix.run_cache_layers so they see one analysis and add at most two markers.

Kill switch: CHEAPER_LAYER_HOIST=off|shadow|on (default off), CHEAPER_LAYERS_DISABLE=1,
x-cheaper-layers-off: hoist|all.
"""

from __future__ import annotations

import hashlib
from typing import Any, Optional

import cache_prefix as cp

LAYER = "hoist"


class HoistLayer(cp.CacheLayer):
    LAYER = LAYER

    def decide(self, an: cp.Analysis, cb: int, prev: Optional[cp.SessionState],
               session: str, now: float) -> dict:
        if prev is None:
            return {"reason": "first_call"}
        if self.tracker.counters(session, LAYER).disabled:
            return {"reason": "session_disabled"}
        if an.head_len == 0:
            return {"reason": "no_head"}
        if now - prev.ts > cp.TTL_SECONDS:
            return {"reason": "gap_over_ttl", "gap_s": round(now - prev.ts, 1)}
        head = an.digests[:an.head_len]
        info: dict = {"head_segments": an.head_len,
                      "invariant": hashlib.blake2b(head.tobytes(), digest_size=6).hexdigest()}
        if prev.head_len != an.head_len or prev.digests[:prev.head_len] != head:
            return {**info, "reason": "head_changed"}
        if cb > 0:
            return {**info, "reason": "client_has_breakpoints", "client_breakpoints": cb}
        boundary = cp.last_usable_before(an, an.head_len)
        if boundary is None:
            return {**info, "reason": "no_markable_boundary"}
        tokens = cp.prefix_tokens(an, boundary)
        info.update(head_est_tokens=tokens, boundary_kind=an.segs[boundary].kind,
                    min_cacheable=cp.min_cacheable_tokens(an.model))
        if tokens < info["min_cacheable"]:
            return {**info, "reason": "below_min_cacheable"}
        return {**info, "reason": "ok", "boundary": boundary}


_DEFAULT: Optional[HoistLayer] = None


def default() -> HoistLayer:
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = HoistLayer()
    return _DEFAULT


def pre_forward(body: Any, **kw: Any):
    return default().pre_forward(body, **kw)


def post_usage(ctx: Optional[cp.CacheCtx], usage: Any, **kw: Any) -> None:
    if ctx is not None:
        ctx.layer.post_usage(ctx, usage, **kw)
