"""Layer: output budgeting (spec section 2), as a LENGTH HINT, not a cap.

WHAT THE SPEC ASKED FOR, AND WHY THIS DIFFERS
---------------------------------------------
The spec asked the gateway to set `max_tokens` from a per-class map and to inject a
"wrap up your answer now" instruction when generation reaches 80 % of it. Neither
survives contact with the provider:

  * Lowering `max_tokens` saves nothing. The provider's own guidance (platform.claude.com,
    "Set budgets and output caps", read 2026-12-21): `max_tokens` "caps a single response,
    invisibly to the model, so lowering it does not make the model economize. The turns
    that needed the room are discarded and still billed." It recommends 64,000 for
    agentic work.
  * An 80 % soft-stop needs a message into a generation already in flight. A proxy cannot
    do that; it could only abort the stream and pay for a second call.
  * What the provider DOES measure as a saving is asking for shorter answers: "about 13 %
    less [cost], from 39 % fewer output tokens", with no quality change in their table.

So this layer appends one brevity sentence to the LAST user turn, before the call, and
never touches `max_tokens`. The 80 % rule is replaced by that upfront instruction.

WHAT IT WILL NOT TOUCH (every one is a skip reason on the event)
-----------------------------------------------------------------
  provider other than Anthropic Messages; a request with `tools` (every agent call: the
  turn is a step in a loop and a shortened answer can truncate a tool call's reasoning);
  any request that asks for thinking or whose history holds a thinking block, and any model
  that runs the provider's thinking prefix check unless `thinking` is explicitly disabled
  (see below);
  a user turn that carries a `tool_result`; the correctness-critical classes code_fix and
  code_gen (the map keeps their numbers for tuning, the layer never hints them); the
  `default` class (nothing matched, so nothing is known); a request already carrying the
  hint; a client `max_tokens` already at or below the target.

WHY THINKING STANDS DOWN
------------------------
The hint is added to this request only: the client never saw it, so the next request resends
the same turn WITHOUT it. A thinking block is signed over the earlier messages exactly as
they went out, so that resend is refused and the conversation breaks. Replaying the hint
would need per-conversation state, so the layer stands down instead. Models that run the
check can think without being asked (the 5.5 family), so for them only an explicit
`thinking: {"type": "disabled"}` counts.

Without thinking the resend is accepted, but the turn still differs from the one sent. A
cache breakpoint on the client's own block, before the appended hint block, is unaffected.
One on or after the hint (string content, where the hint is joined into the text, or a
breakpoint placed on the last block) would not be read back (inferred, not measured).

HOW THE SAVING IS MEASURED
--------------------------
No per-request saving is claimed, because the counterfactual (what the model would have
written) does not exist. `shadow` mode runs the identical decision and records the
output tokens of the UNHINTED call; `on` records those of the hinted call.
`compare_groups` reports mean output tokens by class for each group, and withholds a
difference until both groups have MIN_GROUP calls. That is a population comparison, and
it is the only honest ROI this layer can produce.

PER-REQUEST OVERRIDE (the spec's "CLI flag"; the CLI makes no requests, so it is a header)
    x-cheaper-output-budget: off        skip this request
    x-cheaper-output-budget: <50..8000> use this target for this request, any class
The override still never touches a request with tools, a tool_result turn or a non-
Anthropic provider.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Mapping, Optional

import layer_kit as lk
import nonllm_compress as nc
import task_class as tc

LAYER = "budget"
BUDGET_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output_budgets.json")
OVERRIDE_HEADER = "x-cheaper-output-budget"
MIN_TARGET = 50
MAX_TARGET = 8000
MIN_GROUP = 30                      # calls per group before a difference is reported

DEFAULT_BUDGETS = {"summarize": 400, "explain": 800, "code_fix": 1200,
                   "code_gen": 2000, "review": 600, "default": 1000}
DEFAULT_HINT_CLASSES = (tc.SUMMARIZE, tc.EXPLAIN, tc.REVIEW)

_HINT_STEM = "Keep your answer concise: aim for no more than about "


def hint_text(target: int) -> str:
    return f"{_HINT_STEM}{int(target)} tokens."


_cache: dict = {"key": None, "value": None}


def load_budgets(path: Optional[str] = None) -> tuple[dict, tuple]:
    """(budgets, hint_classes) from the JSON map. Never raises: any problem with the file
    yields the built-in defaults, and a bad individual entry yields that entry's default.
    Cached by (path, mtime) so the hot path costs one stat."""
    path = path or BUDGET_FILE
    try:
        key = (path, os.stat(path).st_mtime_ns)
    except OSError:
        return dict(DEFAULT_BUDGETS), DEFAULT_HINT_CLASSES
    if _cache["key"] == key:
        return _cache["value"]
    budgets = dict(DEFAULT_BUDGETS)
    hint_classes = DEFAULT_HINT_CLASSES
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        raw = doc.get("budgets") if isinstance(doc, dict) else None
        if isinstance(raw, dict):
            for name, v in raw.items():
                if name in budgets and isinstance(v, int) and not isinstance(v, bool) \
                        and MIN_TARGET <= v <= MAX_TARGET:
                    budgets[name] = v
        hc = doc.get("hint_classes") if isinstance(doc, dict) else None
        if isinstance(hc, list):
            # A critical class can never be hinted, whatever the file says.
            hint_classes = tuple(c for c in hc if c in tc.CLASSES and c not in tc.CRITICAL)
    except Exception:
        budgets, hint_classes = dict(DEFAULT_BUDGETS), DEFAULT_HINT_CLASSES
    _cache["key"], _cache["value"] = key, (budgets, hint_classes)
    return budgets, hint_classes


@dataclass(frozen=True)
class BudgetPlan:
    apply: bool
    reason: str                       # "ok" or the skip reason
    task_class: str = tc.DEFAULT
    target: Optional[int] = None
    class_confidence: float = 0.0
    client_max_tokens: Optional[int] = None


def _override(headers: Any) -> tuple[Optional[str], Optional[int]]:
    raw = lk.header(headers, OVERRIDE_HEADER)
    if raw is None:
        return None, None
    raw = raw.strip().lower()
    if raw == "off":
        return "off", None
    try:
        n = int(raw)
    except ValueError:
        return None, None            # an unparseable override is ignored, not obeyed
    return ("n", n) if MIN_TARGET <= n <= MAX_TARGET else (None, None)


def thinking_skip(body: dict) -> Optional[str]:
    """Why a sentence may not be added to the newest turn of this request, or None. The client resends that
    turn without it, so a thinking block signed over the hinted turn would be refused. `quota_scheduler`
    appends to the same slot and asks here too."""
    if lk.has_thinking(body) or nc.has_thinking_blocks(body):
        return "thinking"
    th = body.get("thinking")
    if nc.prefix_check_applies(body.get("model")) and not (isinstance(th, dict) and th.get("type") == "disabled"):
        return "thinking_checked_model"
    return None


def plan_budget(body: Any, *, provider: str = "anthropic", headers: Any = None,
                budgets: Optional[Mapping[str, int]] = None,
                hint_classes: Optional[tuple] = None) -> BudgetPlan:
    if provider != "anthropic":
        return BudgetPlan(False, "provider")
    if not lk.is_anthropic_messages(body):
        return BudgetPlan(False, "shape")
    kind, ov = _override(headers)
    if kind == "off":
        return BudgetPlan(False, "override_off")
    if lk.has_tools(body):
        return BudgetPlan(False, "has_tools")
    why = thinking_skip(body)
    if why:
        return BudgetPlan(False, why)
    if lk.last_user_has_tool_result(body):
        return BudgetPlan(False, "tool_result_turn")
    if lk.last_user_index(body) is None:
        return BudgetPlan(False, "no_user_turn")
    cls = tc.classify(body)
    cmt = body.get("max_tokens")
    cmt = cmt if isinstance(cmt, int) and not isinstance(cmt, bool) else None
    if kind == "n":
        target = ov
    else:
        if budgets is None or hint_classes is None:
            b, h = load_budgets()
            budgets = budgets if budgets is not None else b
            hint_classes = hint_classes if hint_classes is not None else h
        if cls.name in tc.CRITICAL:
            return BudgetPlan(False, "critical_class", cls.name, None, cls.confidence, cmt)
        if cls.name not in hint_classes:
            return BudgetPlan(False, "class_not_hinted", cls.name, None, cls.confidence, cmt)
        target = int(budgets.get(cls.name, DEFAULT_BUDGETS[cls.name]))
    if _HINT_STEM in lk.last_user_text(body):
        return BudgetPlan(False, "already_hinted", cls.name, target, cls.confidence, cmt)
    if cmt is not None and cmt <= target:
        return BudgetPlan(False, "client_cap_lower", cls.name, target, cls.confidence, cmt)
    return BudgetPlan(True, "ok", cls.name, target, cls.confidence, cmt)


def apply_budget(body: dict, plan: BudgetPlan) -> dict:
    """A new body with the hint appended to the last user turn. Earlier messages, `system`,
    `tools` and `max_tokens` are the same objects as before. That is true of THIS request
    only: the next one resends this turn without the hint, which is why `plan_budget` stands
    down wherever a signed thinking block could be made over it."""
    if not plan.apply or plan.target is None:
        return body
    i = lk.last_user_index(body)
    if i is None:
        return body
    msg = body["messages"][i]
    hint = hint_text(plan.target)
    content = msg.get("content")
    if isinstance(content, str):
        new_content: Any = content + "\n\n" + hint
    elif isinstance(content, list):
        new_content = list(content) + [{"type": "text", "text": hint}]
    else:
        return body
    msgs = list(body["messages"])
    msgs[i] = {**msg, "content": new_content}
    out = dict(body)
    out["messages"] = msgs
    return out


@dataclass
class BudgetCtx:
    mode: str
    plan: BudgetPlan
    session: str
    applied: bool


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None,
                session: str = "", sink: Any = None,
                env: Optional[Mapping[str, str]] = None,
                budgets: Optional[Mapping[str, int]] = None,
                hint_classes: Optional[tuple] = None) -> tuple[Any, Optional[BudgetCtx]]:
    """Returns (body, ctx). ctx is None when the layer is off: nothing was read, nothing
    recorded, no cost beyond one env lookup."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return body, None
    with lk.timed() as t:
        try:
            plan = plan_budget(body, provider=provider, headers=headers,
                               budgets=budgets, hint_classes=hint_classes)
            new_body = apply_budget(body, plan) if (mode == "on" and plan.apply) else body
        except Exception as exc:              # a layer fault must never reach the request
            plan = BudgetPlan(False, "error:" + type(exc).__name__)
            new_body = body
    applied = new_body is not body
    action = "apply" if applied else ("shadow" if (mode == "shadow" and plan.apply)
                                      else "skip:" + plan.reason)
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, action, applied, session=session, reason=plan.reason,
        overhead_ms=t.ms,
        detail={"task_class": plan.task_class, "target": plan.target,
                "class_confidence": plan.class_confidence,
                "client_max_tokens": plan.client_max_tokens}))
    return new_body, BudgetCtx(mode, plan, session, applied)


def post_usage(ctx: Optional[BudgetCtx], usage: Optional[Mapping[str, Any]], *,
               stop_reason: Optional[str] = None, sink: Any = None) -> None:
    """Record the provider-reported output tokens for a call this layer planned for.
    Only calls that WOULD have been hinted (plan.apply) are recorded, in `on` and in
    `shadow`, so the two groups are comparable. No saving is computed here."""
    if ctx is None or not ctx.plan.apply:
        return
    out = None
    if isinstance(usage, Mapping):
        v = usage.get("output_tokens")
        out = v if isinstance(v, int) and not isinstance(v, bool) else None
    lk.emit(sink, lk.LayerEvent(
        LAYER, ctx.mode, "observe", ctx.applied, session=ctx.session, reason="usage",
        observed={"output_tokens": out, "stop_reason": stop_reason},
        detail={"task_class": ctx.plan.task_class, "target": ctx.plan.target,
                "hinted": ctx.applied}))


def compare_groups(events: list, min_group: int = MIN_GROUP) -> dict:
    """Mean provider-reported output tokens per task class for hinted (`on`) versus
    unhinted (`shadow`) calls. `delta_mean_out` is None until both groups have `min_group`
    measured calls, and it is a population difference, not a per-request saving."""
    groups: dict = {}
    for e in events:
        if e.layer != LAYER or e.action != "observe":
            continue
        out = (e.observed or {}).get("output_tokens")
        if not isinstance(out, int):
            continue
        cls = e.detail.get("task_class", tc.DEFAULT)
        g = groups.setdefault(cls, {"on": [], "shadow": []})
        g["on" if e.detail.get("hinted") else "shadow"].append(out)
    result = {}
    for cls, g in groups.items():
        on, sh = g["on"], g["shadow"]
        mean_on = sum(on) / len(on) if on else None
        mean_sh = sum(sh) / len(sh) if sh else None
        delta = (mean_on - mean_sh) if (len(on) >= min_group and len(sh) >= min_group) else None
        result[cls] = {"n_on": len(on), "n_shadow": len(sh), "mean_out_on": mean_on,
                       "mean_out_shadow": mean_sh, "delta_mean_out": delta}
    return result
