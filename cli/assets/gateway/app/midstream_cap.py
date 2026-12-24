"""Layer: mid-stream output capping (spec section 1), as an OBSERVER. It never cuts a stream.

WHAT THE SPEC ASKED FOR, AND WHY THIS DIFFERS
---------------------------------------------
The spec asked the gateway to lower the remaining `max_tokens`, or inject a stop sequence, once two
completion signals are seen in a streamed answer. A request is fixed once it is sent (app.py `_forward`
builds and sends it once), so neither is possible on a stream in flight. The only lever left is for the
gateway to stop relaying, close the upstream and finish the client's stream itself. Three things that cut
needs are not known: that the provider stops billing output at a disconnect (UNVERIFIED), how a cut
stream is stored (the ledger would price it at about one output token), and what stop_reason to
synthesize. See docs/infra-savings/2026-12-20-midstream-cap-feasibility.md. So this layer does not cut.

WHAT IT DOES
------------
It reuses the existing early-termination sentinel (layers.ShadowSentinel, flag
CHEAPER_LAYER_TERMINATE_SHADOW, read once at gateway start) and writes no detector of its own. The sentinel
judges every streamed text answer, including answers to requests that carry `tools`, which a cut could never
touch (a `tool_use` block may follow the fire point). This layer gates the REQUEST on what a cut would need
and records the sentinel's result for that cappable population only:

  stream, Anthropic Messages, no `tools`, no `thinking`, no tool_result turn, and a task class that is not
  long-form. The classes summarize, code_fix and code_gen are eligible; explain, review and `default` are
  treated as long-form or unknown and skipped, so an unknown class fails toward skip.

`on` behaves exactly like `shadow`: there is no cut to turn on. The row stores `tokens_avoided = 0`, so no
saving and no dollar figure can include it; the hypothetical lives in `detail` (the same shape as
`terminate_shadow`, so `Metrics.layer_shadow_summary("midstream_cap")` reads it unchanged). Never raises.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk
import task_class as tc

LAYER = "midstream_cap"
SENTINEL_KEY = "shadow_terminate"        # where _forward puts ShadowSentinel.result(...)
BASIS = "shadow_estimate"                # same label as terminate_shadow rows
TOKENS_AFTER_BASIS = "chars_after_div_4"  # the sentinel's estimate, not a tokenizer
ELIGIBLE_CLASSES = (tc.SUMMARIZE, tc.CODE_FIX, tc.CODE_GEN)


@dataclass(frozen=True)
class CapPlan:
    eligible: bool
    reason: str                        # "ok" or the skip reason
    task_class: str = tc.DEFAULT


@dataclass
class CapCtx:
    mode: str
    plan: CapPlan
    session: str


def plan_cap(body: Any) -> CapPlan:
    """Whether a cut could ever be considered for this request. Cheapest tests first."""
    if not lk.is_anthropic_messages(body):
        return CapPlan(False, "shape")
    if not body.get("stream"):
        return CapPlan(False, "not_streaming")
    if lk.has_tools(body):
        return CapPlan(False, "has_tools")
    if lk.has_thinking(body):
        return CapPlan(False, "thinking")
    if lk.last_user_index(body) != len(body["messages"]) - 1:  # none, or an assistant prefill follows it
        return CapPlan(False, "no_user_turn")
    if lk.last_user_has_tool_result(body):
        return CapPlan(False, "tool_result_turn")
    cls = tc.classify(body)
    if cls.name not in ELIGIBLE_CLASSES:
        return CapPlan(False, "class_long_form_or_unknown", cls.name)
    return CapPlan(True, "ok", cls.name)


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None,
                session: str = "", sink: Any = None,
                env: Optional[Mapping[str, str]] = None) -> Optional[CapCtx]:
    """Returns a context, or None when the layer is off (nothing read, nothing recorded)."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return None
    with lk.timed() as t:
        try:
            plan = plan_cap(body) if provider == "anthropic" else CapPlan(False, "provider")
        except Exception as exc:                      # a layer fault must never reach the request
            plan = CapPlan(False, "error:" + type(exc).__name__)
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, "watch" if plan.eligible else "skip:" + plan.reason, False,
        session=session, reason=plan.reason, overhead_ms=t.ms,
        detail={"task_class": plan.task_class}))
    return CapCtx(mode, plan, session)


def post_usage(ctx: Optional[CapCtx], usage: Any, *, sink: Any = None,
               record_event: Optional[Callable] = None, model: Optional[str] = None,
               request_id: Optional[str] = None) -> None:
    """Record the sentinel's result for an eligible request. Never raises; no saving is claimed."""
    if ctx is None or not ctx.plan.eligible:
        return
    try:
        r = usage.get(SENTINEL_KEY) if isinstance(usage, Mapping) else None
        if not isinstance(r, Mapping):
            # The sentinel is off (it is read once at start) or the stream never reached it.
            lk.emit(sink, lk.LayerEvent(LAYER, ctx.mode, "skip:no_sentinel", False,
                                        session=ctx.session, reason="no_sentinel"))
            return
        detail = dict(r)
        detail.update(task_class=ctx.plan.task_class, mode=ctx.mode,
                      tokens_after_basis=TOKENS_AFTER_BASIS)
        lk.emit(sink, lk.LayerEvent(LAYER, ctx.mode, "observe:" + str(r.get("status")), False,
                                    session=ctx.session, reason=str(r.get("reason")), detail=detail))
        if record_event is None:
            return
        # tokens_avoided is 0 ON PURPOSE: nothing was cut, so nothing was avoided.
        record_event(LAYER, tokens_avoided=0, tokens_spent=0, model=model, request_id=request_id,
                     session=ctx.session, basis=BASIS, detail=detail)
        lk.emit(sink, lk.LayerEvent(LAYER, ctx.mode, "recorded", False, session=ctx.session))
    except Exception:
        lk.emit(sink, lk.LayerEvent(LAYER, ctx.mode, "record_error", False, session=ctx.session))
