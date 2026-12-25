"""Layer: model cascade with a confidence floor (spec section 4).

WHAT IT CAN AND CANNOT DO
-------------------------
The cheap model answers first with a self-reported confidence; below the floor the request
is re-fired one tier up with the draft attached; the caller sees one answer. Three facts
about this repo shape what is built:

  * It needs the WHOLE first response before it can reply, so it cannot stream. Claude Code
    always streams and always sends `tools`, so it is ineligible by construction. What is
    left is the tool-free, non-streaming request: a script, a batch job, a notebook.
  * An escalation is a second full upstream call. That cannot meet spec section 8 (no more
    than 200 ms added at p95), so the layer requires the CALLER to opt in per request with
    `x-cheaper-cascade: 1`. Without it the request is untouched even when the layer is on.
  * `decide` is not touched. The caller passes the ladder (cheapest first, as the router's
    config lists it) and the model the router chose as the baseline. This module never
    imports the router.

CONTRACT
--------
`run_cascade(body, call=..., ladder=[...], baseline_model=...)` returns a `CascadeResult`.
`result.response is None` ALWAYS means "serve the request the normal way": the layer was
off or ineligible, or a call failed. It never returns a half answer. `call(body)` is an
async function that sends one non-streaming Messages request and returns the parsed
response dict; it is injected, so this module holds no HTTP client and no credential.

The confidence is the model's own word, so it is soft (the spec says so). A reply with no
parseable confidence, an empty reply, or `stop_reason == "max_tokens"` is treated as low
confidence and escalated: an answer that cannot be checked is not accepted on trust.

COST GUARD (spec 4.3)
---------------------
Per task class, a rolling window of 20 calls compares the cascade's total cost with the
counterfactual single call on the baseline model. Above 1.30x the class is switched off
until `reset()`. The counterfactual is an ESTIMATE (the same final usage priced on the
baseline model) and is recorded as such; with no `price_fn` the guard cannot run and says so.

Kill switch: CHEAPER_LAYER_CASCADE=off|shadow|on (default off), CHEAPER_LAYERS_DISABLE=1,
x-cheaper-layers-off: cascade|all. `shadow` plans and records, and calls nothing.
"""

from __future__ import annotations

import re
import threading
from collections import deque
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Mapping, Optional, Sequence

import layer_kit as lk
import output_budget
import task_class as tc

LAYER = "cascade"
OPT_IN_HEADER = "x-cheaper-cascade"
ELIGIBLE_CLASSES = (tc.EXPLAIN, tc.SUMMARIZE, tc.REVIEW)     # spec: never code_fix / code_gen
DEFAULT_FLOOR = 0.7
WINDOW = 20
COST_LIMIT = 1.30

CONFIDENCE_INSTRUCTION = (
    "At the very end of your reply, add one line of the form <confidence>0.00</confidence> "
    "giving, as a number from 0 to 1, how likely it is that your answer is correct and complete.")
ESCALATION_PREAMBLE = (
    "A smaller model drafted the answer below. Check it against the question above, correct or "
    "complete it where needed, and reply with the final answer only.\n\nDRAFT:\n")

_CONF_RE = re.compile(r"<confidence>\s*(0(?:\.\d+)?|1(?:\.0+)?)\s*</confidence>\s*$", re.I)


def parse_confidence(text: str) -> tuple[str, Optional[float]]:
    """(text without the trailing tag, confidence in [0, 1] or None). Only a TRAILING tag counts."""
    m = _CONF_RE.search(text or "")
    if not m:
        return text, None
    return text[:m.start()].rstrip(), float(m.group(1))


def _strip_tag(resp: dict) -> Optional[dict]:
    """A copy of `resp` whose last text block has the confidence tag removed; None if nothing is left."""
    content = resp.get("content")
    if not isinstance(content, list):
        return None
    blocks = list(content)
    for k in range(len(blocks) - 1, -1, -1):
        b = blocks[k]
        if isinstance(b, dict) and b.get("type") == "text":
            text, _ = parse_confidence(b.get("text") or "")
            if not text.strip():
                return None
            blocks[k] = {**b, "text": text}
            return {**resp, "content": blocks}
    return None


class CascadeState:
    """Per-class cost windows and the latched auto-disable."""

    def __init__(self, window: int = WINDOW, limit: float = COST_LIMIT) -> None:
        self.window, self.limit = window, limit
        self._w: dict = {}
        self.disabled: set = set()
        self.unpriced = 0
        self._lock = threading.Lock()

    def record(self, cls: str, cascade_cost: Optional[float], baseline_est: Optional[float]) -> None:
        with self._lock:
            if cascade_cost is None or baseline_est is None:
                self.unpriced += 1
                return
            w = self._w.setdefault(cls, deque(maxlen=self.window))
            w.append((cascade_cost, baseline_est))
            if len(w) == self.window:
                c, b = sum(x for x, _ in w), sum(y for _, y in w)
                if b > 0 and c > self.limit * b:
                    self.disabled.add(cls)

    def ratio(self, cls: str) -> Optional[float]:
        with self._lock:
            w = self._w.get(cls)
            if not w:
                return None
            b = sum(y for _, y in w)
            return sum(x for x, _ in w) / b if b > 0 else None

    def reset(self) -> None:
        with self._lock:
            self._w.clear()
            self.disabled.clear()
            self.unpriced = 0


@dataclass(frozen=True)
class CascadePlan:
    apply: bool
    reason: str
    task_class: str = tc.DEFAULT
    floor: float = DEFAULT_FLOOR


def plan_cascade(body: Any, *, provider: str, headers: Any, ladder: Sequence[str],
                 baseline_model: str, state: CascadeState,
                 floors: Optional[Mapping[str, float]] = None) -> CascadePlan:
    if provider != "anthropic":
        return CascadePlan(False, "provider")
    if not lk.is_anthropic_messages(body):
        return CascadePlan(False, "shape")
    if (lk.header(headers, OPT_IN_HEADER) or "").strip().lower() not in ("1", "true", "yes"):
        return CascadePlan(False, "no_opt_in")
    if body.get("stream"):
        return CascadePlan(False, "stream")
    if lk.has_tools(body):
        return CascadePlan(False, "has_tools")
    for model in ladder[:2]:                # the two that can answer, with a sentence the client never resends
        why = output_budget.thinking_skip({**body, "model": model})
        if why:
            return CascadePlan(False, why)
    if lk.last_user_has_tool_result(body) or lk.last_user_index(body) is None:
        return CascadePlan(False, "no_plain_user_turn")
    cls = tc.classify(body).name
    if cls not in ELIGIBLE_CLASSES:
        return CascadePlan(False, "class", cls)
    if cls in state.disabled:
        return CascadePlan(False, "class_disabled", cls)
    if len(ladder) < 2:
        return CascadePlan(False, "ladder_too_short", cls)
    if baseline_model == ladder[0]:
        return CascadePlan(False, "already_cheapest", cls)
    floor = float((floors or {}).get(cls, DEFAULT_FLOOR))
    return CascadePlan(True, "ok", cls, floor)


@dataclass
class CascadeResult:
    response: Optional[dict]
    action: str
    escalated: bool = False
    confidence: Optional[float] = None
    cost_cascade: Optional[float] = None
    cost_baseline_est: Optional[float] = None


Call = Callable[[dict], Awaitable[dict]]


def _cost(price_fn: Optional[Callable], model: str, resp: Any) -> Optional[float]:
    if price_fn is None or not isinstance(resp, dict):
        return None
    try:
        v = price_fn(model, resp.get("usage") or {})
        return float(v) if v is not None else None
    except Exception:
        return None


def _usage(resp: Any) -> Optional[dict]:
    u = resp.get("usage") if isinstance(resp, dict) else None
    return dict(u) if isinstance(u, dict) else None


async def run_cascade(body: Any, *, call: Call, ladder: Sequence[str], baseline_model: str,
                      headers: Any = None, session: str = "", sink: Any = None,
                      env: Optional[Mapping[str, str]] = None,
                      floors: Optional[Mapping[str, float]] = None,
                      price_fn: Optional[Callable] = None, state: Optional[CascadeState] = None,
                      provider: str = "anthropic") -> CascadeResult:
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return CascadeResult(None, "off")
    state = state or default_state()
    with lk.timed() as t:
        plan = plan_cascade(body, provider=provider, headers=headers, ladder=ladder,
                            baseline_model=baseline_model, state=state, floors=floors)
    base = dict(task_class=plan.task_class, floor=plan.floor, ladder=list(ladder)[:2])

    def emit(action: str, applied: bool, reason: str, **extra: Any) -> None:
        lk.emit(sink, lk.LayerEvent(LAYER, mode, action, applied, session=session, reason=reason,
                                    overhead_ms=t.ms, detail={**base, **extra.pop("detail", {})}, **extra))

    if not plan.apply:
        emit("skip:" + plan.reason, False, plan.reason)
        return CascadeResult(None, "skip:" + plan.reason)
    if mode == "shadow":
        emit("shadow", False, "ok")
        return CascadeResult(None, "shadow")

    cheap_body = lk.append_to_last_user({**body, "model": ladder[0]}, CONFIDENCE_INSTRUCTION)
    if cheap_body is None:
        emit("skip:no_plain_user_turn", False, "no_plain_user_turn")
        return CascadeResult(None, "skip:no_plain_user_turn")
    try:
        r1 = await call(cheap_body)
    except Exception as exc:
        emit("error:cheap_call", False, type(exc).__name__)
        return CascadeResult(None, "error:cheap_call")
    if not isinstance(r1, dict) or r1.get("type") == "error":
        emit("error:cheap_response", False, "error_response")      # an error body is not a draft
        return CascadeResult(None, "error:cheap_response")
    text1 = lk.message_text(r1)
    clean_text, conf = parse_confidence(text1)
    trustworthy = (isinstance(r1, dict) and r1.get("stop_reason") != "max_tokens"
                   and bool(clean_text.strip()) and conf is not None)
    if trustworthy and conf >= plan.floor:
        final = _strip_tag(r1)
        if final is not None:
            c = _cost(price_fn, ladder[0], r1)
            b = _cost(price_fn, baseline_model, r1)
            state.record(plan.task_class, c, b)
            emit("accept", True, "ok", observed={"cheap": _usage(r1)},
                 detail={"confidence": conf, "cost_cascade": c, "cost_baseline_est": b})
            return CascadeResult(final, "accept", False, conf, c, b)

    escalate_body = lk.append_to_last_user(
        {**body, "model": ladder[1]}, ESCALATION_PREAMBLE + (clean_text or "(no usable draft)"))
    try:
        r2 = await call(escalate_body) if escalate_body is not None else None
    except Exception as exc:
        emit("error:escalation_call", False, type(exc).__name__, observed={"cheap": _usage(r1)})
        return CascadeResult(None, "error:escalation_call", True, conf)
    if not isinstance(r2, dict) or not lk.message_text(r2).strip():
        emit("error:escalation_empty", False, "empty", observed={"cheap": _usage(r1)})
        return CascadeResult(None, "error:escalation_empty", True, conf)
    c1, c2 = _cost(price_fn, ladder[0], r1), _cost(price_fn, ladder[1], r2)
    cost = (c1 + c2) if (c1 is not None and c2 is not None) else None
    b = _cost(price_fn, baseline_model, r2)
    state.record(plan.task_class, cost, b)
    emit("escalate", True, "low_confidence" if trustworthy else "unverifiable",
         observed={"cheap": _usage(r1), "final": _usage(r2)},
         detail={"confidence": conf, "cost_cascade": cost, "cost_baseline_est": b,
                 "escalated_to": ladder[1]})
    return CascadeResult(r2, "escalate", True, conf, cost, b)


_STATE: Optional[CascadeState] = None


def default_state() -> CascadeState:
    global _STATE
    if _STATE is None:
        _STATE = CascadeState()
    return _STATE
