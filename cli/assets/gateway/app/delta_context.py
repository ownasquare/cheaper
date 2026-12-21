"""Layer: delta context (spec section 3), as stable-prefix breakpoint placement.

THE SPEC'S DESIGN AND THE PART THAT SURVIVES
--------------------------------------------
The spec: hash every context block per session, diff against the previous call, send the
unchanged blocks "by reference (hash)" and only the changed ones in full, so the provider's
prompt cache keys on the references. No provider accepts a reference; the full bytes go on
the wire every call (see cache_prefix.py). What survives is the diff itself and what it is
for: the longest run of leading blocks identical to the previous call is exactly the
prefix a provider cache can serve, so the layer puts ONE `cache_control` breakpoint there:
at the request's own last block when the request only extends the previous one, otherwise at
the end of the stable run. Wire size is unchanged; the point is that a client with no caching
of its own starts paying the cache-read rate for the stable part.

WHEN IT STANDS DOWN (each is the event's `reason`)
  provider / shape / no_session      not an Anthropic Messages request, or no session id
  first_call                         nothing to diff against (spec: skip the first call)
  session_disabled                   it marked two calls and read nothing back twice
  gap_over_ttl                       the previous call was over 5 minutes ago: nothing to read
  no_stable_prefix                   the very first block changed
  delta_over_half                    more than half the context changed (spec: full re-send wins)
  client_has_breakpoints             the client set its own cache_control: never add a fifth
  no_markable_boundary               no block in the stable run can carry a breakpoint
  below_min_cacheable                the stable run is under the model's minimum cacheable length
  not_markable                       the chosen block already carried cache_control

Kill switch: CHEAPER_LAYER_DELTA=off|shadow|on (default off), CHEAPER_LAYERS_DISABLE=1,
x-cheaper-layers-off: delta|all. `shadow` records what it would have marked and, through
post_usage, the cache usage of the UNMARKED call, which is the control group.
"""

from __future__ import annotations

from typing import Any, Optional

import cache_prefix as cp
import layer_kit as lk

LAYER = "delta"


class DeltaLayer(cp.CacheLayer):
    LAYER = LAYER

    def decide(self, an: cp.Analysis, cb: int, prev: Optional[cp.SessionState],
               session: str, now: float) -> dict:
        if prev is None:
            return {"reason": "first_call"}
        if self.tracker.counters(session, LAYER).disabled:
            return {"reason": "session_disabled"}
        if now - prev.ts > cp.TTL_SECONDS:
            return {"reason": "gap_over_ttl", "gap_s": round(now - prev.ts, 1)}
        stable = cp.common_prefix(prev.digests, an.digests)
        info: dict = {"stable_segments": stable, "total_segments": len(an.segs)}
        if stable == 0:
            return {**info, "reason": "no_stable_prefix"}
        stable_chars = sum(s.chars for s in an.segs[:stable])
        ratio = (an.total_chars - stable_chars) / an.total_chars if an.total_chars else 1.0
        info["delta_ratio"] = round(ratio, 4)
        if ratio > cp.DELTA_LIMIT:
            return {**info, "reason": "delta_over_half"}
        if cb > 0:
            return {**info, "reason": "client_has_breakpoints", "client_breakpoints": cb}
        # A request that merely EXTENDS the previous one (every previous block is still the
        # leading run) is marked at its own last block: the next call then reads everything
        # but its new tail, and only the new tail pays the write premium. Marking the end of
        # the stable run instead lags a turn behind and bills the newest turn fresh each time.
        # Anything else (an edit inside the run) is marked at the end of the run.
        pure_append = stable == len(prev.digests)
        info["pure_append"] = pure_append
        boundary = cp.last_usable_before(an, len(an.segs) if pure_append else stable)
        if boundary is None:
            return {**info, "reason": "no_markable_boundary"}
        tokens = cp.prefix_tokens(an, boundary)
        info.update(prefix_est_tokens=tokens, boundary_kind=an.segs[boundary].kind,
                    min_cacheable=cp.min_cacheable_tokens(an.model))
        if tokens < info["min_cacheable"]:
            return {**info, "reason": "below_min_cacheable"}
        return {**info, "reason": "ok", "boundary": boundary}


_DEFAULT: Optional[DeltaLayer] = None


def default() -> DeltaLayer:
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = DeltaLayer()
    return _DEFAULT


def pre_forward(body: Any, **kw: Any):
    return default().pre_forward(body, **kw)


def post_usage(ctx: Optional[cp.CacheCtx], usage: Any, **kw: Any) -> None:
    if ctx is not None:
        ctx.layer.post_usage(ctx, usage, **kw)
