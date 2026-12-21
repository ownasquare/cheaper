"""The "more" token-saving layers, behind the seam's own shape.

`layers.apply_request` (the landed seam) takes `(body, headers, ...)` and returns
`(body, headers, on_complete)`. `apply_more` has the same shape, so `messages()` calls it right
after the trim seam and calls `on_complete(usage)` right after the trim one.

WHICH SIX BECAME FOUR
---------------------
Only layers that TRANSFORM THE REQUEST fit a seam that sits before `_forward`:
  hoist, delta     one `cache_control` breakpoint each (via `cache_prefix.run_cache_layers`)
  budget           one brevity sentence on the last user turn
  prefetch         observes only; it never changes the body and never fires
`cascade` and `decompose` REPLACE the upstream call (they return a response of their own), so they
cannot be a body transform. They are not part of this seam and are not wired.

ORDER MATTERS: hoist, delta, then budget. The cache layers digest the client's ORIGINAL turns, so
their next-call comparison is not broken by our own hint; and a breakpoint lands on the client's
block with the hint after it, in the uncached tail. Budget before delta would put the marker on the
hint and miss the cache on the next call.

PER-REQUEST SWITCHES NEED THE ORIGINAL HEADERS. `_fwd_headers` strips every `x-cheaper-*`, so the
caller passes `req_headers=request.headers` for `x-cheaper-layers-off`, `x-cheaper-output-budget`
and the rest. `headers` (the upstream set) is returned unchanged: these layers never edit headers.

WHAT IS RECORDED
----------------
Every decision is counted in `COUNTERS` (this module's own, not `layers.COUNTERS`, so the trim
seam's exact-count tests are untouched). A `layer_events` row is written only for `delta` and
`hoist`, only when the provider reported usage, and only for a call whose estimate exists:
`tokens_avoided` is the NET estimate (reads at 0.9 minus the write premium), valued as fresh input
(`token_class="in_tok"`), basis `net_cache_estimate`. A net loss goes in `tokens_spent`, never as
a negative or as 0 avoided. When both cache layers marked the same request, one cache read is
credited once, to the later breakpoint (delta). budget and prefetch claim no saving: no row.

WHAT IT DOES NOT DO
-------------------
Nothing when every layer is off (one env read each, no analysis, no counters). Nothing for a
non-Anthropic family. No cache layer when a `context_management` edit is already on the body: clearing
tool results invalidates the cached prefix, so the two are not stacked until someone measures it.
Never raises. Each stage is isolated: a fault in one is counted (`more.error`) and the others still
run; if the cache stage fails the budget stage sees the body as the tool-diet stage left it.

THE TOOL-DIET STAGE (docs/tool-diet/2026-12-21-tool-diet-design.md) runs FIRST, ahead of hoist and delta, because
it edits `tools`, the head of the cached prefix, and the cache layers must analyse the bytes that will be sent.
Its default mode is `shadow` (`layer_kit.DEFAULT_MODES`): it counts what it WOULD leave out and returns the
caller's own body. It returns at once, with no event and no counter, for a request that carries no registry-family
tool, and `apply_more` then returns the shared no-op when nothing else is on, so the default adds no closure to a
request it cannot touch. A zero in its counters therefore means "no family tool reached the gateway in full", not
"no tools were loaded". In `on` it writes one net-estimate ledger row per request it changed, and it stands down
(thinking requested or present, nothing left to send, an unread history).
"""

from __future__ import annotations

from typing import Any, Callable, Mapping, Optional

import cache_prefix as cp
import delta_context
import hoist
import layer_kit as lk
import layers
import output_budget
import prefetch
import tool_diet
import tool_subset

COUNTERS = layers.Counters()
BASIS = "net_cache_estimate"
ESTIMATED_LAYERS = ("delta", "hoist", "tool_diet")      # the layers whose layer_events rows are net estimates
_ROW_LAYERS = ESTIMATED_LAYERS
_USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read", "cache_create_5m", "cache_create_1h")


def _noop(_usage) -> None:
    return None


class _Sink:
    """Counts every layer event; turns a delta or hoist `observe` estimate into one ledger row."""

    def __init__(self, record_event: Callable, model: str, session: str) -> None:
        self.record_event, self.model, self.session = record_event, model, session
        self.request_id: Optional[str] = None
        self.suppress: set = set()          # layers whose row is carried by another layer

    def record(self, ev: lk.LayerEvent) -> None:
        COUNTERS.bump(f"{ev.layer}.{ev.action}")
        if ev.layer == tool_diet.LAYER:
            tool_diet.count(ev, COUNTERS.bump)       # its own sums, then the common row logic below
        if ev.layer == tool_subset.LAYER:
            # A shadow observer: counts and sums only, never a saving row (see tool_subset.py).
            tool_subset.count(ev, COUNTERS.bump)
            return
        if ev.layer == "budget" and ev.action == "observe":
            # The only outcome the budget layer has: provider-reported output tokens, kept as a count
            # and a sum per group (`on` = hinted, `shadow` = the unhinted control) and task class, so a
            # reader of /api/v1/layers can take the two means. Counts and sums only; no text is kept.
            out = (ev.observed or {}).get("output_tokens")
            if isinstance(out, int) and not isinstance(out, bool):
                key = f"{'on' if ev.detail.get('hinted') else 'shadow'}.{ev.detail.get('task_class', 'default')}"
                COUNTERS.bump(f"budget.out_n.{key}")
                COUNTERS.bump(f"budget.out_sum.{key}", out)
            return
        if ev.action == "observe" and ev.layer in self.suppress:
            COUNTERS.bump(f"{ev.layer}.observe_shared")
            return
        if ev.action != "observe" or ev.layer not in _ROW_LAYERS or ev.est_tokens_avoided is None:
            return
        est = int(ev.est_tokens_avoided)
        try:
            self.record_event(
                ev.layer, tokens_avoided=max(est, 0), tokens_spent=max(-est, 0), model=self.model,
                token_class="in_tok", request_id=self.request_id, session=self.session, basis=BASIS,
                detail={"observed": ev.observed, "marked": ev.detail.get("marked")})
            COUNTERS.bump(f"{ev.layer}.recorded")
        except Exception:
            COUNTERS.bump("more.record_error")


def apply_more(body: Any, headers: Any, *, req_headers: Any, session: str, model: str,
               record_event: Callable, family: str = "anthropic",
               env: Optional[Mapping[str, str]] = None) -> tuple:
    """Returns `(body, headers, on_complete)`; the caller's own objects when nothing applied."""
    try:
        if family != "anthropic" or not isinstance(body, dict):
            return body, headers, _noop
        modes = {n: lk.layer_mode(n, req_headers, env)
                 for n in ("hoist", "delta", "budget", "prefetch", "tool_subset", "tool_diet")}
        active = [n for n, m in modes.items() if m != "off"]
        if not active:
            return body, headers, _noop
    except Exception:
        COUNTERS.bump("more.error")
        return body, headers, _noop

    sink = _Sink(record_event, model, session)
    cur, ctx_h, ctx_d, ctx_b, ctx_t, ctx_td = body, None, None, None, None, None
    if "tool_diet" in active:
        # FIRST: it edits `tools`, the head of the cached prefix, so the cache layers below analyse
        # the bytes that will actually be sent. Shadow (the default) returns the caller's own body.
        try:
            cur, ctx_td = tool_diet.pre_forward(
                cur, provider=family, headers=req_headers, session=session, sink=sink, env=env)
        except Exception:
            COUNTERS.bump("more.error")
            cur, ctx_td = body, None
    after_diet = cur
    # Stage order (survey section 2): rewrite (layer 1), tool subset, prune (layer 3), then hoist,
    # delta, budget. The tool subset only observes: it scores the caller's ORIGINAL `body`, as
    # prefetch does, and it never changes `cur`.
    if modes["tool_subset"] != "off":
        try:
            _same, ctx_t = tool_subset.pre_forward(
                body, provider=family, headers=req_headers, session=session, sink=sink, env=env)
        except Exception:
            COUNTERS.bump("more.error")
    if ctx_td is None and ctx_t is None and set(active) <= {"tool_diet", "tool_subset"}:
        # Neither tool stage had anything to say about this request and nothing else is on: the shared
        # no-op, exactly as when every layer is off, so the default shadow mode adds no closure, no
        # counter and no `more.usage_unreported` bump to a request it cannot touch.
        return body, headers, _noop
    if modes["hoist"] != "off" or modes["delta"] != "off":
        try:
            if isinstance(body.get("context_management"), dict):
                COUNTERS.bump("more.cache_skipped_trim_active")
            else:
                cur, (ctx_h, ctx_d) = cp.run_cache_layers(
                    cur, [hoist.default(), delta_context.default()], provider=family,
                    headers=req_headers, session=session, sink=sink, env=env)
        except Exception:
            COUNTERS.bump("more.error")
            cur, ctx_h, ctx_d = after_diet, None, None      # keep the diet's edit
    if ctx_h is not None and ctx_d is not None and ctx_h.applied and ctx_d.applied:
        # One response's cache read can be credited once. When both breakpoints were placed
        # the later one (delta) carries the row; hoist still updates its own self-disable.
        sink.suppress.add("hoist")
    if modes["budget"] != "off":
        try:
            cur, ctx_b = output_budget.pre_forward(
                cur, provider=family, headers=req_headers, session=session, sink=sink, env=env)
        except Exception:
            COUNTERS.bump("more.error")
    if modes["prefetch"] != "off":
        try:
            prefetch.pre_forward(body, provider=family, headers=req_headers, session=session,
                                 sink=sink, env=env)
        except Exception:
            COUNTERS.bump("more.error")

    def on_complete(usage: Any) -> None:
        try:
            u = usage if isinstance(usage, Mapping) else {}
            if u.get("status") not in (None, 200) or u.get("usage_source") != "body":
                COUNTERS.bump("more.usage_unreported")        # unknown stays unknown
                return
            sink.request_id = u.get("request_id")
            norm = {k: u.get(k) for k in _USAGE_KEYS}
            tool_diet.post_usage(ctx_td, norm, sink=sink)
            hoist.post_usage(ctx_h, norm, sink=sink)
            delta_context.post_usage(ctx_d, norm, sink=sink)
            output_budget.post_usage(ctx_b, norm, sink=sink)
            tool_subset.post_usage(ctx_t, norm, sink=sink)
        except Exception:
            COUNTERS.bump("more.record_error")

    return cur, headers, on_complete
