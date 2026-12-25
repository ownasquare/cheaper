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
  session_tool_share  observes only: counts tool results byte-identical to an earlier one in the
                   same request (docs/infra-savings/2026-12-20-session-tool-share-feasibility.md)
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
run; if the cache stage fails the budget stage sees the body as the resize stage left it.

THE CONVERSATION, THE DEADLINE AND LOADING (spec 002 T019, docs/routing/conversation-plan.md). The layers in the
conversation's plan run even when since switched off. Past the stage deadline no editing layer is started and the
caller's own body leaves. A layer that is off is not imported; `preload` imports the switched-on ones at start.

THE RESIZE STAGE (docs/infra-savings/2026-12-21-resize.md) runs FIRST, ahead of hoist and delta, so
the cache layers analyse the bytes that will be sent. It replaces old `tool_result` content with a
one-line pointer only when that brings the call back under the model's long-context tier and the net
saving is positive, and it reproduces its drops byte for byte on every later turn of the session. Its
ledger row carries its own net dollars (`dollars_avoided`, passed explicitly because a cliff saving is a
repricing, not avoided tokens at one rate); a net loss is a `tokens_spent` row. `resize` shadow writes
no row, and its `est_net_usd` per call must not be summed: shadow never sheds, so it re-fires on every
call over the threshold.
"""

from __future__ import annotations

import importlib
import importlib.util
import math
import sys
from typing import Any, Callable, Mapping, Optional

import layer_catalog
import layer_kit as lk
import layer_timing
import layers
import nonllm_compress        # these three are loaded with `app.py` anyway (it imports quota_scheduler)
import output_budget
import quota_scheduler


class _Stage:
    """A stage layer's module, imported at its first use, so that a feature that is off is never imported.
    `preload` imports the ones that are switched on before the first request."""

    def __init__(self, module: str) -> None:
        self.__dict__["_module"] = module

    def __getattr__(self, name: str) -> Any:
        return getattr(importlib.import_module(self._module), name)


cp = _Stage("cache_prefix")
delta_context = _Stage("delta_context")
hoist = _Stage("hoist")
importance_prune = _Stage("importance_prune")
marginal_resize = _Stage("marginal_resize")
midstream_cap = _Stage("midstream_cap")
prefetch = _Stage("prefetch")
tool_subset = _Stage("tool_subset")
session_tool_share = _Stage("session_tool_share")

try:        # per-feature evidence hooks: fail-open, a missing module changes nothing (docs/attribution)
    import attribution
except Exception:   # pragma: no cover
    attribution = None

COUNTERS = layers.Counters()


def _stage_error(name):
    """A stage fault: counted as before, and noted for the per-call evidence (outcome E for that layer only)."""
    COUNTERS.bump("more.error")
    if attribution is not None:
        attribution.note_error(name)
BASIS = "net_cache_estimate"
BASIS_RESIZE = "cliff_counterfactual"
ESTIMATED_LAYERS = ("delta", "hoist", "nonllm_compress", "resize") + layer_catalog.CODE_NAMES \
    + layer_catalog.ADOPTED   # layers whose layer_events rows are estimates (BOOKED_NAMES, and the adopted layers that book their own)
_BOOKED = frozenset(layer_catalog.CODE_NAMES) | frozenset(layer_catalog.BOOKED_NAMES)   # apply events booked by _Sink
# One precomputed map from the env variable of every stage layer back to its id, so a request never calls
# `layer_mode` for ~180 names: it looks at the CHEAPER_LAYER_* keys that are set (docs/infra-savings/
# 2026-12-21-adoption-table.md, section "Cost of the stage").
ENV_TO_ID = {lk.ENV_PREFIX + n.upper(): n for n in layer_catalog.RUN_NAMES if n in lk.LAYERS}
_ORDER = {n: i for i, n in enumerate(layer_catalog.RUN_NAMES)}
BASIS_BY_LAYER = {"nonllm_compress": nonllm_compress.BASIS}     # every other row layer uses BASIS
_ROW_LAYERS = ("delta", "hoist", "nonllm_compress")     # the ones written by the generic path; resize has its own writer
_USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read", "cache_create_5m", "cache_create_1h")


def _noop(_usage) -> None:
    return None


def _input_token_equivalent(model: str, usd: float) -> int:
    """A dollar loss as fresh-input tokens of the served model at its BASE sheet (the unit every
    `tokens_spent` figure here uses). 0 when the model has no price, which `usd` itself implies it has."""
    try:
        import pricing
        entry = pricing.resolve_model(str(model or ""))
        rt = pricing.rates_for(entry, input_tokens=0.0) if entry else None
        return int(math.ceil(usd / rt["in"] * 1e6)) if rt and rt["in"] else 0
    except Exception:
        return 0


class _Sink:
    """Counts every layer event; turns a delta or hoist `observe` estimate into one ledger row."""

    def __init__(self, record_event: Callable, model: str, session: str) -> None:
        self.record_event, self.model, self.session = record_event, model, session
        self.request_id: Optional[str] = None
        self.suppress: set = set()          # layers whose row is carried by another layer
        self.pending_code: list = []        # applied code-layer events, booked only once the call succeeded
        self._attr = attribution.sink_ctx() if attribution is not None else None   # this call's evidence record

    def _record_resize(self, ev: lk.LayerEvent) -> None:
        """One ledger row for a call the resize layer CHANGED, from the net its `post_usage` computed.

        A cliff saving is a repricing of the remaining tokens and of the output, so `dollars_avoided`
        is the layer's own net figure, passed explicitly (the ledger would otherwise value the avoided
        tokens at one rate and misstate it). `tokens_avoided` is the estimated count kept off the wire.
        A net LOSS is a `tokens_spent` row in fresh-input-token equivalents with no avoided dollars,
        never a zero-avoided row and never a negative one. A shadow call, or a call that changed
        nothing, writes no row: a would-save is not a saving."""
        if ev.action != "observe" or not ev.applied:
            return
        net = ev.detail.get("net_usd")
        if not isinstance(net, (int, float)) or isinstance(net, bool) or not math.isfinite(net):
            COUNTERS.bump("resize.no_net")
            return
        detail = {"observed": ev.observed, "net_usd": net, "crossed_back": ev.detail.get("crossed_back"),
                  "elided_est_tokens": ev.detail.get("elided_est_tokens")}
        try:
            if net > 0:
                self.record_event(
                    "resize", tokens_avoided=int(ev.est_tokens_avoided or 0), dollars_avoided=net,
                    model=self.model, token_class="in_tok", request_id=self.request_id,
                    session=self.session, basis=BASIS_RESIZE, detail=detail)
                COUNTERS.bump("resize.recorded")
            else:
                self.record_event(
                    "resize", tokens_spent=_input_token_equivalent(self.model, -net),
                    dollars_avoided=0.0, model=self.model, token_class="in_tok",
                    request_id=self.request_id, session=self.session, basis=BASIS_RESIZE, detail=detail)
                COUNTERS.bump("resize.recorded_loss")
        except Exception:
            COUNTERS.bump("more.record_error")

    def flush_code(self) -> None:
        """Book the applied code-layer rows of a call that succeeded. Unknown stays unknown: a call whose
        usage was not reported never reaches here, so its estimate is dropped, not guessed."""
        pending, self.pending_code = self.pending_code, []
        for ev in pending:
            try:
                self.record_event(
                    ev.layer, tokens_avoided=max(int(ev.est_tokens_avoided), 0), model=self.model,
                    token_class="in_tok", request_id=self.request_id, session=self.session,
                    basis=ev.est_basis or BASIS, detail={"edits": ev.detail.get("edits"),
                                                          "chars_removed": ev.detail.get("chars_removed")})
                COUNTERS.bump(f"{ev.layer}.recorded")
            except Exception:
                COUNTERS.bump("more.record_error")

    def record(self, ev: lk.LayerEvent) -> None:
        COUNTERS.bump(f"{ev.layer}.{ev.action}")
        if attribution is not None:
            attribution.note_event(ev, self._attr)      # before every early return below
        for k, v in (ev.detail.get("sums") or {}).items():     # integer sums a layer wants kept
            if isinstance(v, int) and not isinstance(v, bool):
                COUNTERS.bump(f"{ev.layer}.sum.{k}", v)
        if ev.layer == "tool_subset":
            # A shadow observer: counts and sums only, never a saving row (see tool_subset.py).
            tool_subset.count(ev, COUNTERS.bump)
            return
        if ev.layer == "resize":
            self._record_resize(ev)
            return
        if ev.layer == "prune":
            # A shadow observer in v1: counts and sums of estimated tokens, never a saving row.
            importance_prune.count(ev, COUNTERS.bump)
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
        if ev.layer in _BOOKED:
            # A local code rewrite books its estimate only when it APPLIED (a shadow would-save is not a
            # saving) and only after the call succeeded (flush_code, from on_complete). An adopted layer
            # (layer_catalog.BOOKED_NAMES) is booked the same way, and only with a stated basis.
            if ev.action == "apply" and ev.est_tokens_avoided and (
                    ev.layer in layer_catalog.CODE_NAMES or ev.est_basis):
                self.pending_code.append(ev)
            return
        if ev.action != "observe" or ev.layer not in _ROW_LAYERS or ev.est_tokens_avoided is None:
            return
        est = int(ev.est_tokens_avoided)
        try:
            self.record_event(
                ev.layer, tokens_avoided=max(est, 0), tokens_spent=max(-est, 0), model=self.model,
                token_class="in_tok", request_id=self.request_id, session=self.session,
                basis=BASIS_BY_LAYER.get(ev.layer, BASIS),
                detail={"observed": ev.observed, "marked": ev.detail.get("marked"),
                        **(ev.detail.get("row") or {})})
            COUNTERS.bump(f"{ev.layer}.recorded")
        except Exception:
            COUNTERS.bump("more.record_error")


def _plan() -> Any:
    """This request's conversation plan, or None. Looked up, never imported (see `layer_kit._for_conversation`)."""
    current = getattr(sys.modules.get("conversation_plan"), "_current", None)
    return current() if current else None


def _code_modes(req_headers: Any, env: Optional[Mapping[str, str]]) -> dict:
    """{name: mode} for the catalog's layers that are not off. One environment read serves all of them. The layers in
    this conversation's plan are asked too, or one switched off since would silently stop editing it."""
    if not layer_catalog.RUN_NAMES:
        return {}
    eff = env if env is not None else lk._default_env()
    try:
        cands = [ENV_TO_ID[k] for k in eff if k.startswith(lk.ENV_PREFIX) and k in ENV_TO_ID
                 and str(eff.get(k, "")).strip().lower() in ("shadow", "on")]
        # A layer that is not off by default has no key to find; `layer_mode` below still honours an explicit off.
        cands = set(cands).union(n for n in layer_catalog.DEFAULTS if n in lk.LAYERS)
        plan = _plan()
        if plan is not None:             # a plan also names layers this stage does not run (`trim`, `hoist`)
            cands.update(n for n in plan.features if n in _ORDER and n in lk.LAYERS)
    except Exception:                    # an environment that cannot be iterated: the full per-name loop
        cands = list(layer_catalog.RUN_NAMES)
    out = {}
    for n in sorted(cands, key=_ORDER.__getitem__):
        m = lk.layer_mode(n, req_headers, eff)          # the kill-all switch and the header are applied here
        if m != "off":
            out[n] = m
    return out


def _env_as_planned(code_modes: dict, env: Optional[Mapping[str, str]]) -> Optional[Mapping[str, str]]:
    """`env`, or a copy that says what the plan answered. A module that reads its switch itself
    (`incremental_inject`) would otherwise not follow the conversation."""
    if _plan() is None:
        return env
    eff = env if env is not None else lk._default_env()
    said = {lk.ENV_PREFIX + n.upper(): m for n, m in code_modes.items()
            if str(eff.get(lk.ENV_PREFIX + n.upper(), layer_catalog.DEFAULTS.get(n, "off"))).strip().lower() != m}
    return {**eff, **said} if said else env


# Where a stage layer's module is not found by `layer_catalog.load`: the fixed stages, and the modules an adapter
# imports under another name than its id.
_PRELOAD = {"hoist": "hoist", "delta": "delta_context", "resize": "marginal_resize",
            "prune": "importance_prune", "prefetch": "prefetch", "tool_subset": "tool_subset",
            "midstream_cap": "midstream_cap", "session_tool_share": "session_tool_share",
            **{n: n for n in layer_catalog.ADAPTER_IDS}, "pattern": "pattern_cache"}


def preload() -> None:
    """Import the modules of the features that are switched on, so that the first request does not. `app.py` imports
    this module, so it runs before the engine reports ready. Watching (shadow) features are included for as long as
    they run in the request: until the shadow helper (`shadow_worker`) is there to import them itself. A feature that
    is off is never imported. Never raises."""
    try:
        env = lk._default_env()
        wanted = ("on",) if importlib.util.find_spec("shadow_worker") else ("on", "shadow")
        for name in lk.LAYERS:
            if lk.layer_mode(name, None, env) not in wanted:
                continue
            try:
                if name in layer_catalog.RUN_NAMES:
                    layer_catalog.load(name)
                if name in _PRELOAD:
                    importlib.import_module(_PRELOAD[name])
            except Exception:      # the request will count it, as it does today
                pass
    except Exception:
        COUNTERS.bump("more.error")


# Fixed stages that never change a request, whatever their switch says.
_WATCH_ONLY = frozenset(("tool_subset", "prune", "prefetch", "session_tool_share", "midstream_cap"))


class _Late(Exception):
    """The stage deadline passed between two layers."""


def _give_up(sink: _Sink, record_event: Callable, model: str, modes: dict, adopted_ctx: list) -> Callable:
    """The caller's body leaves unedited: the plan is marked `deadline`, what the evidence record holds for this stage
    is replaced by that, and nothing is booked. What a layer holds is still given back after the answer."""
    COUNTERS.bump("more.deadline")
    try:
        broken = getattr(sys.modules.get("conversation_plan"), "broken", None)
        if broken:
            broken("deadline")
        ctx = sink._attr
        if attribution is not None and ctx is not None:
            for name in modes:
                ctx.events.pop(name, None)
            attribution.note_skip([n for n, m in modes.items() if m != "off"], "deadline", ctx)
    except Exception:
        COUNTERS.bump("more.error")

    def on_complete(usage: Any) -> None:
        for name, mod, ctx in adopted_ctx:
            if name in layer_catalog.POST_ALWAYS:
                layer_catalog.call_post(mod, ctx, usage if isinstance(usage, Mapping) else {}, count=COUNTERS.bump)
        if modes.get("quota", "off") != "off":
            try:
                quota_scheduler.observe_response(usage, model=model)
            except Exception:
                COUNTERS.bump("more.record_error")

    return on_complete


@layer_timing.total()                  # the whole stage, every request, layers on or off (readiness gap G15)
def apply_more(body: Any, headers: Any, *, req_headers: Any, session: str, model: str,
               record_event: Callable, family: str = "anthropic",
               env: Optional[Mapping[str, str]] = None) -> tuple:
    """Returns `(body, headers, on_complete)`; the caller's own objects when nothing applied.

    A thin wrapper (same name, same signature) that times the stage and reads the effort the client asked for
    for the per-call evidence record; the work is `_apply_more`."""
    tok = attribution.stage_begin(body, model) if attribution is not None else None
    try:
        return _apply_more(body, headers, req_headers=req_headers, session=session, model=model,
                           record_event=record_event, family=family, env=env)
    finally:
        if attribution is not None:
            attribution.stage_end(tok)


def _apply_more(body: Any, headers: Any, *, req_headers: Any, session: str, model: str,
                record_event: Callable, family: str = "anthropic",
                env: Optional[Mapping[str, str]] = None) -> tuple:
    try:
        if family != "anthropic" or not isinstance(body, dict):
            return body, headers, _noop
        modes = {n: lk.layer_mode(n, req_headers, env)
                 for n in ("hoist", "delta", "nonllm_compress", "budget", "prefetch", "tool_subset",
                           "resize", "midstream_cap", "quota", "session_tool_share", "prune")}
        code_modes = _code_modes(req_headers, env)
        layer_env = _env_as_planned(code_modes, env)
        # A layer that is not off by default is dropped when it cannot touch this request, so a request with nothing for
        # it is served as if it were off: the caller's own objects, the shared no-op, no counter, no evidence.
        for _n in [n for n in code_modes if n in layer_catalog.DEFAULTS]:
            _applies = getattr(layer_catalog.load(_n), "applies", None)
            if callable(_applies) and not _applies(body):
                del code_modes[_n]
        if all(m == "off" for m in modes.values()) and not code_modes:
            return body, headers, _noop
        if attribution is not None:
            attribution.note_modes({**modes, **code_modes,
                                    **{n: lk.layer_mode(n, req_headers, env) for n in ("success_bias", "constrain")}})
    except Exception:
        COUNTERS.bump("more.error")
        return body, headers, _noop

    sink = _Sink(record_event, model, session)
    cur, ctx_h, ctx_d, ctx_b, ctx_c, ctx_t, ctx_r, ctx_q, ctx_p = body, None, None, None, None, None, None, None, None
    ctx_s, ctx_m = None, None
    scopes = sys.modules.get("request_scope")          # without it there is no deadline to keep

    skipped: list = []                  # watching layers left out for want of time

    def late(*names: str) -> bool:
        """Asked before each layer. Out of time, a layer that could still edit gives the whole stage up, so that the
        body that leaves is never edited by only some of the conversation's features. A watching one is left out and
        the edits already made stand."""
        if scopes is None or scopes.time_left() > 0:
            return False
        if any(modes.get(n, code_modes.get(n)) == "on" and n not in _WATCH_ONLY for n in names):
            raise _Late
        skipped.extend(n for n in names if modes.get(n, code_modes.get(n, "off")) != "off")
        return True

    adopted_ctx: list = []              # (name, module, ctx) of adopted layers, for their post-call step
    try:
        if modes["resize"] != "off" and not late("resize"):
            # FIRST: a body transform comes before the cache layers, so they analyse the bytes that will
            # actually be sent. Its drops are memoized per session and reproduced byte for byte, so the
            # prefix the cache layers compare turn to turn is stable after the call that fires.
            try:
                cur, ctx_r = marginal_resize.pre_forward(
                    cur, provider=family, headers=req_headers, session=session, sink=sink, env=env,
                    model=model)
            except Exception:
                _stage_error("resize")
                cur, ctx_r = body, None
        for _name in code_modes:
            # The generic stage: catalog layers (code_layer.py, planners, advisory scorers) and the adopted older
            # libraries (layer_catalog.ADOPTED), run in `RUN_NAMES` order. Each module gets only the keywords its
            # `pre_forward` accepts (`call_layer`). A module that will not import, a fault or a return of the wrong
            # shape is counted and skipped, and the body stays the caller's: it can never fail the request.
            if late(_name):
                continue
            try:
                _mod = layer_catalog.load(_name)
                if _mod is None:
                    COUNTERS.bump("more.layer_import_error")
                    continue
                cur, _ctx = layer_catalog.call_layer(
                    _mod, cur, count=COUNTERS.bump, provider=family, headers=req_headers, session=session,
                    sink=sink, env=layer_env, model=model, record_event=record_event, feature=_name)
                if _ctx is not None and _name in layer_catalog.ADOPTED:
                    adopted_ctx.append((_name, _mod, _ctx))
            except Exception:
                _stage_error(_name)
        after_resize = cur
        # Stage order (survey section 2): resize (a body transform), rewrite (layer 1), tool subset,
        # prune (layer 3), then hoist, delta, budget. The tool subset only observes: it scores the
        # caller's ORIGINAL `body`, as prefetch does, and it never changes `cur`.
        if modes["tool_subset"] != "off" and not late("tool_subset"):
            try:
                _same, ctx_t = tool_subset.pre_forward(
                    body, provider=family, headers=req_headers, session=session, sink=sink, env=env)
            except Exception:
                _stage_error("tool_subset")
        if modes["prune"] != "off" and not late("prune"):
            # Observes only in v1 (`on` is read as `shadow`): it scores the caller's ORIGINAL `body` and never
            # changes `cur`, so a fault or a stand-down here cannot reach the stages after it.
            try:
                _same, ctx_p = importance_prune.pre_forward(
                    body, provider=family, headers=req_headers, session=session, sink=sink, env=env)
            except Exception:
                _stage_error("prune")
        if (modes["hoist"] != "off" or modes["delta"] != "off") and not late("hoist", "delta"):
            try:
                if isinstance(body.get("context_management"), dict):
                    COUNTERS.bump("more.cache_skipped_trim_active")
                    if attribution is not None:       # the stand-down is a PRECONDITION, not "nothing to do": say so
                        attribution.note_skip(("hoist", "delta"), "trim_active")
                else:
                    # Only the ones switched on for this request, so that the other is not imported.
                    stages = {n: m for n, m in (("hoist", hoist), ("delta", delta_context)) if modes[n] != "off"}
                    cur, ctxs = cp.run_cache_layers(
                        cur, [m.default() for m in stages.values()], provider=family,
                        headers=req_headers, session=session, sink=sink, env=env)
                    made = dict(zip(stages, ctxs))
                    ctx_h, ctx_d = made.get("hoist"), made.get("delta")
            except Exception:
                _stage_error("cache")
                cur, ctx_h, ctx_d = after_resize, None, None     # keep resize's memoized drops
        if ctx_h is not None and ctx_d is not None and ctx_h.applied and ctx_d.applied:
            # One response's cache read can be credited once. When both breakpoints were placed
            # the later one (delta) carries the row; hoist still updates its own self-disable.
            sink.suppress.add("hoist")
        if modes["nonllm_compress"] != "off" and not late("nonllm_compress"):
            # After the cache layers (they digest the client's ORIGINAL turns) and before budget. It
            # edits only a tool result decided once and re-produced identically (nonllm_compress.py).
            try:
                cur, ctx_c = nonllm_compress.pre_forward(
                    cur, provider=family, headers=req_headers, session=session, sink=sink, env=env,
                    model=model)
            except Exception:
                _stage_error("nonllm_compress")
        if modes["budget"] != "off" and not late("budget"):
            try:
                cur, ctx_b = output_budget.pre_forward(
                    cur, provider=family, headers=req_headers, session=session, sink=sink, env=env)
            except Exception:
                _stage_error("budget")
        if modes["quota"] != "off" and not late("quota"):
            # AFTER budget, so a budget hint already on `cur` is seen and the soft-stop never stacks with it.
            # Observation by default: `shadow` records the decision and never changes `cur`.
            try:
                cur, ctx_q = quota_scheduler.pre_forward(
                    cur, provider=family, headers=req_headers, session=session, sink=sink, env=env, model=model)
            except Exception:
                _stage_error("quota")
        if modes["prefetch"] != "off" and not late("prefetch"):
            try:
                prefetch.pre_forward(body, provider=family, headers=req_headers, session=session,
                                     sink=sink, env=env)
            except Exception:
                _stage_error("prefetch")
        if modes["session_tool_share"] != "off" and not late("session_tool_share"):
            try:
                # Reads `body` and never rebinds it: this layer observes and changes no byte.
                ctx_s = session_tool_share.pre_forward(
                    body, provider=family, headers=req_headers, session=session, sink=sink, env=env)
            except Exception:
                _stage_error("session_tool_share")

        if modes["midstream_cap"] != "off" and not late("midstream_cap"):
            try:
                # Observe-only: reads the ORIGINAL body (what the client asked for), never rebinds it.
                ctx_m = midstream_cap.pre_forward(body, provider=family, headers=req_headers,
                                                  session=session, sink=sink, env=env)
            except Exception:
                _stage_error("midstream_cap")
    except _Late:
        return body, headers, _give_up(sink, record_event, model, {**modes, **code_modes},
                                       adopted_ctx)
    if skipped:
        COUNTERS.bump("more.deadline")
        if attribution is not None:
            attribution.note_skip(skipped, "deadline", sink._attr)

    def on_complete(usage: Any) -> None:
        if modes["quota"] != "off":
            # BEFORE the 200-only guard below: a 429 is exactly the signal the tracker needs.
            try:
                quota_scheduler.observe_response(usage, model=model)
                quota_scheduler.post_usage(ctx_q, usage, record_event=record_event, model=model, sink=sink)
            except Exception:
                COUNTERS.bump("more.record_error")
        try:
            u = usage if isinstance(usage, Mapping) else {}
            # Before the usage check below: this layer needs no provider usage, only the status.
            try:          # its own guard: a fault here must not skip the stages below
                if ctx_s is not None:
                    session_tool_share.post_usage(ctx_s, u, record_event=record_event, model=model, sink=sink)
            except Exception:
                COUNTERS.bump("more.record_error")
            for _n, _m, _c in adopted_ctx:
                if _n in layer_catalog.POST_ALWAYS:       # releases a slot: must run for a failed call too
                    layer_catalog.call_post(_m, _c, {k: u.get(k) for k in _USAGE_KEYS}, count=COUNTERS.bump)
            if u.get("status") not in (None, 200) or u.get("usage_source") != "body":
                COUNTERS.bump("more.usage_unreported")        # unknown stays unknown
                return
            sink.request_id = u.get("request_id")
            sink.flush_code()
            # It needs the whole `usage` dict (the sentinel's result is not a usage field) and never raises.
            # It runs before the steps below, so a fault in one of those cannot skip it. A fault in the
            # session_tool_share or adopted-layer steps above would skip it.
            if ctx_m is not None:
                midstream_cap.post_usage(ctx_m, u, sink=sink, record_event=record_event, model=model,
                                         request_id=sink.request_id)
            norm = {k: u.get(k) for k in _USAGE_KEYS}
            # `status` and `usage_source` were verified two lines above (200 and provider-reported) and are what an
            # adopted layer's own post_usage guard re-checks. Without them loop_unroll, partial_eval and
            # substring_hoist returned before booking and could NEVER book through this stage (found by the
            # per-feature evidence work: they applied, their estimate was recorded per call, and no ledger row
            # existed). Adding them changes nothing for a module that does not read them.
            norm["status"], norm["usage_source"] = u.get("status"), u.get("usage_source")
            if ctx_r is not None:
                marginal_resize.post_usage(ctx_r, norm, sink=sink)
            if ctx_h is not None:
                hoist.post_usage(ctx_h, norm, sink=sink)
            if ctx_d is not None:
                delta_context.post_usage(ctx_d, norm, sink=sink)
            nonllm_compress.post_usage(ctx_c, norm, sink=sink)
            output_budget.post_usage(ctx_b, norm, sink=sink)
            if ctx_t is not None:
                tool_subset.post_usage(ctx_t, norm, sink=sink)
            if ctx_p is not None:
                importance_prune.post_usage(ctx_p, norm, sink=sink)
            for _n, _m, _c in adopted_ctx:
                if _n in layer_catalog.POST_ALWAYS:
                    continue
                # A module's own `post_usage(ctx, usage, ...)` gets the normalised usage; an adapter's
                # `on_complete` callback gets the whole usage dict, as the gateway hands it to `on_complete`.
                layer_catalog.call_post(_m, _c, u if hasattr(_c, "__call__") and not hasattr(_m, "post_usage") else norm,
                                        count=COUNTERS.bump, sink=sink, record_event=record_event, model=model,
                                        request_id=sink.request_id)
        except Exception:
            COUNTERS.bump("more.record_error")

    return cur, headers, on_complete


preload()
