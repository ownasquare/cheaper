"""sampling_plan: the shared engine of the twenty sampling-parameter planner layers.

Docs: docs/infra-savings/2026-12-21-sampling-plan-engine.md. Each layer (`topk_adapt`, `temp_anneal`,
`length_prior`, ...) is a thin module around ONE `PlanLayer` built here; the catalog row (kind "plan",
group "Sampling") is its whole registration, and `more_layers.apply_more` calls its `pre_forward`.

SHADOW-FIRST AND WRITE-GATED, exactly like temp_adapt.py and presence_adapt.py. A plan RECORDS the value
the layer would set. The body is changed only when ALL hold: mode `on`, the caller passed
`allow_write=True` (nothing does today), the parameter is one the Messages API accepts (`WRITABLE`),
the temp_adapt legality gate passes (API version 2023-06-01, a model its sampling table lists, no
thinking) and the plan qualifies. Every other parameter (mirostat_eta, eta_cutoff, top_a, typical_p,
repetition_penalty, the two penalties) has no field on the Messages API and is never written. The
output-shaping layers (length_prior, stop_opt, stop_extend, short_answer) have no write path at all.

Pure: the same body gives the same plan (turn count = user messages in the body; no clock, no counter).
History a planner cannot read honestly (loop rate, median length, end-of-answer rate) comes only from
an injectable provider that defaults to "no data" and then records `skip:no_history`.
"""

from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk
import task_class as tc
import temp_adapt as ta

WRITABLE = frozenset({"temperature", "top_p", "top_k"})   # fields the Messages API accepts
NO_COUNTERFACTUAL = "a sampling change has no measurable token counterfactual"
_TRUTHY = ("1", "true", "yes", "on")

# --------------------------------------------------------------------------- history provider
_HISTORY: Optional[Callable[[str, str], Any]] = None


def set_history_provider(fn: Optional[Callable[[str, str], Any]]) -> None:
    """Install `fn(kind, task_class) -> dict | None` (kinds: loop_rate, repeat_rate, median_output,
    stop_end, early_stop, short_success) or None to go back to "no data". Nothing installs one today."""
    global _HISTORY
    _HISTORY = fn


def history(kind: str, cls: str, provider: Optional[Callable] = None) -> Optional[dict]:
    """The provider's record or None. A fault, a non-dict or a record without a usable `n` is no data."""
    fn = provider or _HISTORY
    if fn is None:
        return None
    try:
        rec = fn(kind, cls)
        if not isinstance(rec, dict) or not _int(rec.get("n")):
            return None
        return rec
    except Exception:
        return None


def _int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


# --------------------------------------------------------------------------- request facts


@dataclass(frozen=True)
class Facts:
    """What a planner may read from one request. A pure function of the body (see `facts_of`)."""
    model: str
    turns: int                  # user turns that are not tool-result-only
    task_class: str
    critical: bool
    signals: tuple              # temp_adapt.deterministic_signals
    text_chars: int             # length of the last user turn
    low_complexity: bool
    sampling: dict              # sampling-ish keys the caller put in the body, with their values
    short_class: Optional[str] = None   # yes_no | status | lookup for a short single-line question
    ctx_tokens: int = 0         # estimated request size in tokens (lengths only, no content read)
    assistant_turns: int = 0    # assistant messages in the body (roles only, no content read)
    max_tokens: int = 0         # the caller's max_tokens, 0 when absent or not a positive int


_PARAMS = ("temperature", "top_p", "top_k", "typical_p", "mirostat_eta", "eta_cutoff", "top_a",
           "min_p", "mirostat_tau", "repetition_penalty", "frequency_penalty", "presence_penalty", "stop_sequences", "stop")
_COMPLEX = re.compile(
    r"\b(?:analy[sz]e|design|prove|derive|architect\w*|optimi[sz]e|trade-?offs?|step[- ]by[- ]step|"
    r"compare|evaluate|why|refactor|debug)\b", re.I)
LOW_COMPLEXITY_CHARS = 400


def count_turns(body: Any) -> int:
    """User turns in the body. A user message made only of tool_result blocks is a tool return,
    not a turn. Stateless: the session length is read from the request itself."""
    n = 0
    try:
        for m in body.get("messages") or ():
            if not isinstance(m, dict) or m.get("role") != "user":
                continue
            c = m.get("content")
            if isinstance(c, list) and c and all(
                    isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
                continue
            n += 1
    except Exception:
        return 0
    return n


def _len_of(content: Any) -> int:
    """Characters in a content value, counted by length only (text blocks and tool_result payloads alike:
    the size is needed, the content is never inspected)."""
    if isinstance(content, str):
        return len(content)
    n = 0
    if isinstance(content, list):
        for b in content:
            if isinstance(b, str):
                n += len(b)
            elif isinstance(b, dict):
                t = b.get("text")
                n += len(t) if isinstance(t, str) else _len_of(b.get("content"))
    return n


def size_facts(body: Any) -> tuple:
    """(ctx_tokens, assistant_turns, max_tokens) for the `remaining` rule. Lengths and roles only;
    no assistant turn and no tool_result is read. Never raises."""
    try:
        chars = _len_of(body.get("system"))
        asst = 0
        for m in body.get("messages") or ():
            if isinstance(m, dict):
                chars += _len_of(m.get("content"))
                asst += 1 if m.get("role") == "assistant" else 0
        mt = body.get("max_tokens")
        return lk.est_tokens(chars), asst, (mt if _int(mt) and mt > 0 else 0)
    except Exception:
        return 0, 0, 0


def facts_of(body: Any) -> Facts:
    """Never raises. Reuses task_class and temp_adapt.deterministic_signals (no copy)."""
    try:
        text = lk.last_user_text(body)
        cls = tc.classify(body)
        low = (len(text) <= LOW_COMPLEXITY_CHARS and "```" not in text and not _COMPLEX.search(text)
               and bool(text.strip()))
        return Facts(str(body.get("model", "")), count_turns(body), cls.name, cls.name in tc.CRITICAL,
                     ta.deterministic_signals(body), len(text), low,
                     {k: body[k] for k in _PARAMS if k in body}, short_query_class(text),
                     *size_facts(body))
    except Exception:
        return Facts("", 0, tc.DEFAULT, False, (), 0, False, {})


# --------------------------------------------------------------------------- plan


@dataclass(frozen=True)
class Plan:
    param: str
    current: Any = None
    would_set: Any = None
    reason: str = "ok"            # "ok" or the skip reason
    apply: bool = False           # qualifies; a write still needs the gate
    task_class: str = tc.DEFAULT
    critical_withheld: bool = False
    detail: dict = field(default_factory=dict)


def _env_num(env: Mapping[str, str], layer: str, key: str, default: Optional[float]) -> Optional[float]:
    """CHEAPER_<LAYER>_<KEY> as a finite number, else `default`. A typo never raises."""
    raw = env.get("CHEAPER_%s_%s" % (layer.upper(), key))
    if raw is None or str(raw).strip() == "":
        return default
    try:
        v = float(str(raw).strip())
        return v if math.isfinite(v) else default
    except ValueError:
        return default


def _clamp_move(current: float, step: float, bound: float) -> Optional[float]:
    """current + step, never past `bound` in the step's direction; None when `current` is already at
    or past the bound (the layer never pushes a value back TOWARD the bound's far side)."""
    if step < 0:
        if current <= bound:
            return None
        return round(max(bound, current + step), 6)
    if current >= bound:
        return None
    return round(min(bound, current + step), 6)


# --------------------------------------------------------------------------- the layer spec


@dataclass(frozen=True)
class Spec:
    layer: str
    param: str                    # body field the planner is about
    rule: str                     # det | anneal | length | class_rate | remaining | complexity | note | stops
    step: float = 0.0             # signed; the owner's step
    bound: Optional[float] = None  # the owner's floor (step < 0) or cap (step > 0)
    baseline: Optional[float] = None   # value assumed when the caller sent none; None = never assume
    baseline_source: str = ""
    turns: int = 0                # turn threshold (anneal, length)
    hist_kind: str = ""           # history() kind (class_rate, note, stops)
    min_rate: float = 0.0
    min_n: int = 200              # PLACEHOLDER: observations a history rate must rest on
    median_max: int = 120         # length_prior: only when the median is under this many tokens
    stops: tuple = ()             # short_answer: the stop sequences it would add
    writable: bool = True         # False: shadow only, no write path exists
    budget: str = ""              # remaining rule: `ctx` (soft input window) or `out` (max_tokens)
    ceiling: Optional[float] = None  # a value no planned raise passes, whatever CHEAPER_<L>_CAP says


VENDOR_STOPS: dict = {}           # vendor -> tested extra stop sequences. EMPTY: nothing is tested yet.
_SHORT = re.compile(
    r"^(?:(?:is|are|was|were|does|do|did|can|could|will|has|have|should)\b.{0,160}\?"
    r"|(?:what(?:'s| is) the )?(?:status|state|version|health)\b.{0,100}"
    r"|(?:what|which|who|when|where)(?:'s| is| are| was)\b.{0,100}\?)$", re.I | re.S)


def vendor_of(model: str) -> str:
    m = (model or "").strip().lower()
    return "anthropic" if m.startswith("claude") else (m.split("-")[0] if m else "")


def short_query_class(text: str) -> Optional[str]:
    """yes_no, status or lookup for a short single-line question; None otherwise. Pure heuristic."""
    t = (text or "").strip()
    if not t or len(t) > 200 or "\n" in t or "```" in t:
        return None
    if not _SHORT.match(t):
        return None
    low = t.lower()
    if re.match(r"(?:is|are|was|were|does|do|did|can|could|will|has|have|should)\b", low):
        return "yes_no"
    return "status" if re.search(r"\b(?:status|state|version|health)\b", low) else "lookup"


def _skip(spec: Spec, facts: Facts, reason: str, current: Any = None, **detail: Any) -> Plan:
    return Plan(spec.param, current, None, reason, False, facts.task_class, False, detail)


def _numeric(spec: Spec, facts: Facts, env: Mapping[str, str], steps: int, extra: dict) -> Plan:
    """The shared arithmetic of every sampling rule: client value wins, baseline, step, floor or cap."""
    if spec.param in facts.sampling:
        return _skip(spec, facts, "client_value", facts.sampling[spec.param], **extra)
    base = _env_num(env, spec.layer, "BASELINE", spec.baseline)
    if base is None:
        return _skip(spec, facts, "no_baseline", None, **extra)
    step = _env_num(env, spec.layer, "STEP", spec.step) or spec.step
    if (step < 0) != (spec.step < 0):
        step = spec.step                    # an override may resize the step, never turn it round
    key = "FLOOR" if spec.step < 0 else "CAP"
    bound = _env_num(env, spec.layer, key, spec.bound)
    if spec.step < 0 and spec.bound is not None and bound is not None:
        bound = max(bound, spec.bound)      # the owner's floor: an override may raise it, never lower it
    if spec.ceiling is not None and bound is not None:
        bound = min(bound, spec.ceiling)
    src = "env" if "CHEAPER_%s_BASELINE" % spec.layer.upper() in env else spec.baseline_source
    extra = dict(extra, baseline=base, baseline_source=src, step=step, bound=bound, steps=steps)
    target = _clamp_move(base, step * steps, bound if bound is not None else base)
    if target is None:
        return _skip(spec, facts, "at_bound", base, **extra)
    if facts.critical:
        return Plan(spec.param, base, target, "critical_class", False, facts.task_class, True, extra)
    return Plan(spec.param, base, target, "ok", True, facts.task_class, False, extra)


# --------------------------------------------------------------------------- the rules


def _rate_ok(spec: Spec, facts: Facts, env: Mapping[str, str], kind: str, hp: Any, key: str):
    """(record, None, detail) when history has enough data for `key`, else (None, reason, detail)."""
    rec = history(kind, key, hp)
    if rec is None:
        return None, "no_history", {}
    min_n = int(_env_num(env, spec.layer, "MIN_N", spec.min_n) or spec.min_n)
    rate = rec.get("rate")
    d = {"hist_n": rec["n"], "hist_rate": rate if _num(rate) else None, "min_n": min_n}
    if rec["n"] < min_n:
        return None, "history_too_small", d
    return rec, None, d


def _existing_stops(facts: Facts) -> tuple:
    v = facts.sampling.get("stop_sequences")
    return tuple(s for s in v if isinstance(s, str)) if isinstance(v, (list, tuple)) else ()


def _shape(spec: Spec, facts: Facts, env: Mapping[str, str], hp: Any) -> Plan:
    """The shadow-only output-shaping rules. They record what they would ADD; nothing is written."""
    cls = facts.task_class
    exist = _existing_stops(facts)
    if spec.rule == "note":
        rec = history("median_output", cls, hp)
        if rec is None:
            return _skip(spec, facts, "no_history")
        med = rec.get("median_tokens")
        lim = _env_num(env, spec.layer, "MEDIAN_MAX", spec.median_max)
        d = {"hist_n": rec["n"], "median_tokens": med if _num(med) else None, "median_max": lim}
        if not _num(med) or rec["n"] < (_env_num(env, spec.layer, "MIN_N", spec.min_n) or spec.min_n):
            return _skip(spec, facts, "history_too_small", None, **d)
        if med >= lim:
            return _skip(spec, facts, "median_not_short", None, **d)
        note = "Typical answer length for this kind of request: about %d tokens." % int(med)
        return Plan("system_note", None, {"chars": len(note), "median_tokens": int(med)}, "ok", True,
                    cls, False, dict(d, would_add="system_note", cache_note="changes `system`, a cache key"))
    if spec.rule == "stops" and spec.hist_kind == "vendor":
        table = VENDOR_STOPS.get(vendor_of(facts.model))
        if not table:
            return _skip(spec, facts, "vendor_not_tested", exist or None)
        add = tuple(s for s in table if s not in exist)
        if not add:
            return _skip(spec, facts, "nothing_to_add", exist or None)
        return Plan("stop_sequences", exist or None, exist + add, "ok", True, cls, False,
                    {"would_add": list(add), "kept": len(exist), "vendor": vendor_of(facts.model)})
    if spec.rule == "stops":
        key = cls
        if spec.hist_kind == "short_success":
            key = facts.short_class
            if key is None:
                return _skip(spec, facts, "not_short_class", exist or None)
        rec, why, d = _rate_ok(spec, facts, env, spec.hist_kind, hp, key)
        if rec is None:
            return _skip(spec, facts, why, exist or None, **d)
        floor = _env_num(env, spec.layer, "MIN_RATE", spec.min_rate) or spec.min_rate
        stop = rec.get("stop") if spec.hist_kind != "short_success" else (spec.stops[0] if spec.stops else None)
        if not _num(rec.get("rate")) or rec["rate"] < floor:
            return _skip(spec, facts, "below_rate", exist or None, **dict(d, min_rate=floor))
        if not isinstance(stop, str) or not stop or stop in exist:
            return _skip(spec, facts, "nothing_to_add", exist or None, **d)
        return Plan("stop_sequences", exist or None, exist + (stop,), "ok", True, cls, False,
                    dict(d, would_add=[stop], kept=len(exist), min_rate=floor))
    return _skip(spec, facts, "internal")


def _remaining(spec: Spec, facts: Facts, env: Mapping[str, str]) -> tuple:
    """(remaining fraction, detail) for the `remaining` rule, or (None, {reason}). `ctx`: 1 - the estimated
    request over the soft input window (CHEAPER_<L>_WINDOW, placeholder 200000). `out`: the share of
    max_tokens left after the session's assistant turns, each assumed OUT_PER_TURN tokens (placeholder
    300; estimated from the turn COUNT, so no assistant content is read)."""
    if spec.budget == "ctx":
        win = _env_num(env, spec.layer, "WINDOW", 200000.0)
        if not win or win <= 0:
            return None, {"reason": "no_window"}
        frac = max(0.0, win - facts.ctx_tokens) / win
        return frac, {"budget": "ctx", "window": win, "est_request_tokens": facts.ctx_tokens,
                      "remaining_frac": round(frac, 4)}
    if spec.budget == "out":
        if facts.max_tokens <= 0:
            return None, {"reason": "no_max_tokens"}
        per = _env_num(env, spec.layer, "OUT_PER_TURN", 300.0) or 0.0
        used = facts.assistant_turns * per
        frac = max(0.0, facts.max_tokens - used) / facts.max_tokens
        return frac, {"budget": "out", "max_tokens": facts.max_tokens, "est_used_tokens": used,
                      "remaining_frac": round(frac, 4)}
    return None, {"reason": "internal"}


def plan_for(spec: Spec, facts: Facts, env: Mapping[str, str], *, allow_critical: bool = False,
             history_provider: Optional[Callable] = None) -> Plan:
    """Pure: (spec, facts, env, history) -> Plan. Never raises."""
    try:
        r = spec.rule
        if r in ("note", "stops"):
            p = _shape(spec, facts, env, history_provider)
        elif r == "det":
            if not facts.signals:
                return _skip(spec, facts, "not_deterministic", None, signals=[])
            p = _numeric(spec, facts, env, 1, {"signals": list(facts.signals)})
        elif r in ("anneal", "length"):
            t = int(_env_num(env, spec.layer, "TURNS", spec.turns) or spec.turns)
            if facts.turns <= t:
                return _skip(spec, facts, "below_threshold", None, turns=facts.turns, threshold=t)
            steps = facts.turns - t if r == "anneal" else 1
            p = _numeric(spec, facts, env, steps, {"turns": facts.turns, "threshold": t})
        elif r == "class_rate":
            rec, why, d = _rate_ok(spec, facts, env, spec.hist_kind, history_provider, facts.task_class)
            if rec is None:
                return _skip(spec, facts, why, None, **d)
            floor = _env_num(env, spec.layer, "MIN_RATE", spec.min_rate)
            if not _num(rec.get("rate")) or rec["rate"] < floor:
                return _skip(spec, facts, "below_rate", None, **dict(d, min_rate=floor))
            p = _numeric(spec, facts, env, 1, dict(d, min_rate=floor))
        elif r == "remaining":
            frac, d = _remaining(spec, facts, env)
            if frac is None:
                return _skip(spec, facts, d.pop("reason"), None, **d)
            thr = _env_num(env, spec.layer, "MIN_RATE", spec.min_rate)
            if frac >= thr:
                return _skip(spec, facts, "budget_ok", None, **dict(d, threshold=thr))
            p = _numeric(spec, facts, env, 1, dict(d, threshold=thr))
        elif r == "complexity":
            if not facts.low_complexity:
                return _skip(spec, facts, "not_low_complexity", None, text_chars=facts.text_chars)
            p = _numeric(spec, facts, env, 1, {"text_chars": facts.text_chars})
        else:
            return _skip(spec, facts, "unknown_rule")
        if spec.rule in ("note", "stops") and facts.critical and p.apply and not allow_critical:
            p = Plan(p.param, p.current, p.would_set, "critical_class", False, p.task_class, True, p.detail)
        elif p.critical_withheld and allow_critical:
            p = Plan(p.param, p.current, p.would_set, "ok", True, p.task_class, False, p.detail)
        return p
    except Exception as exc:
        return Plan(spec.param, None, None, "error:" + type(exc).__name__)


def legal_write(param: str, body: Any, headers: Any) -> tuple:
    """(ok, reason): may a write of `param` reach the provider without a 400? The temp_adapt gate."""
    try:
        if param not in WRITABLE:
            return False, "no_api_field"
        if (lk.header(headers, "anthropic-version") or "").strip() != ta.ALLOWED_API_VERSION:
            return False, "api_version"
        if not ta._MODEL_OK.match(str(body.get("model", "")).strip()):
            return False, "model_unsupported"
        if lk.has_thinking(body):
            return False, "thinking_on"
        if param == "temperature" and "top_p" in body:
            return False, "top_p_present"
        if param == "top_p" and "temperature" in body:
            return False, "temperature_present"
        return True, "ok"
    except Exception:
        return False, "error"


@dataclass
class PlanCtx:
    mode: str
    plan: Plan
    session: str
    applied: bool
    original: Any = None          # the caller's body, kept so a retry can resend it unchanged
    write_blocked: str = ""


class PlanLayer:
    """One planner layer. `PlanLayer(Spec(...))` gives the module its `plan`, `pre_forward`, `post_usage`."""

    def __init__(self, spec: Spec) -> None:
        self.spec = spec
        self.LAYER = spec.layer

    def mode_for(self, headers: Any = None, env: Optional[Mapping[str, str]] = None) -> str:
        """off | shadow | on, fail-closed; the same three switches as layer_kit (see temp_adapt.mode_for)."""
        try:
            if self.LAYER in lk.LAYERS:
                return lk.layer_mode(self.LAYER, headers, env)
            env = os.environ if env is None else env
            if str(env.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in _TRUTHY:
                return "off"
            kill = lk.header(headers, lk.KILL_HEADER)
            if kill is not None:
                names = {p.strip().lower() for p in kill.split(",") if p.strip()}
                if names & {"all", "1", "true", "yes", self.LAYER}:
                    return "off"
            raw = str(env.get(lk.ENV_PREFIX + self.LAYER.upper(), "off")).strip().lower()
            return raw if raw in lk.MODES else "off"
        except Exception:
            return "off"

    def plan(self, request: Any, env: Optional[Mapping[str, str]] = None, *, allow_critical: bool = False,
             history_provider: Optional[Callable] = None) -> Plan:
        """`request` is a `Facts` or a Messages body. Pure; the skip order is cheapest check first."""
        facts = request if isinstance(request, Facts) else facts_of(request)
        if not facts.model and not isinstance(request, Facts):
            return Plan(self.spec.param, reason="shape")
        return plan_for(self.spec, facts, os.environ if env is None else env,
                        allow_critical=allow_critical, history_provider=history_provider)

    def pre_forward(self, body: Any, *, provider: str = "anthropic", headers: Any = None,
                    session: str = "", sink: Any = None, env: Optional[Mapping[str, str]] = None,
                    model: Optional[str] = None, mode: Optional[str] = None, allow_write: bool = False,
                    allow_critical: bool = False, history_provider: Optional[Callable] = None) -> tuple:
        """(body, ctx); ctx is None when off. The body is returned unchanged unless every write
        condition in the module docstring holds. Never raises."""
        mode = self.mode_for(headers, env) if mode is None else mode
        if mode not in ("shadow", "on"):
            return body, None
        with lk.timed() as t:
            blocked = ""
            new_body = body
            try:
                eff = env if env is not None else lk._default_env()
                if provider != "anthropic" or not lk.is_anthropic_messages(body):
                    plan = Plan(self.spec.param, reason="provider" if provider != "anthropic" else "shape")
                else:
                    facts = facts_of(body)
                    plan = plan_for(self.spec, facts, eff, allow_critical=allow_critical,
                                    history_provider=history_provider)
                if plan.apply and mode == "on" and allow_write:
                    ok, blocked = (legal_write(plan.param, body, headers) if self.spec.writable
                                   else (False, "shadow_only"))
                    if ok:
                        new_body = dict(body)
                        new_body[plan.param] = plan.would_set
                elif plan.apply and not self.spec.writable:
                    blocked = "shadow_only"
                elif plan.apply and mode == "on":
                    blocked = "write_disabled"
            except Exception as exc:               # a layer fault must never reach the request
                plan = Plan(self.spec.param, reason="error:" + type(exc).__name__)
                new_body = body
        applied = new_body is not body
        action = "apply" if applied else ("shadow" if plan.apply else "skip:" + plan.reason)
        sent = body.get(plan.param) if isinstance(body, dict) else None
        lk.emit(sink, lk.LayerEvent(
            self.LAYER, mode, action, applied, session=session, reason=blocked or plan.reason,
            overhead_ms=t.ms,
            detail=dict(plan.detail, rule=self.spec.rule, param=plan.param, task_class=plan.task_class,
                        current=plan.current, would_set=plan.would_set, **{"from": sent, "to": plan.would_set
                                                                           if applied else None},
                        critical_withheld=plan.critical_withheld, write_blocked=blocked,
                        write_enabled=bool(allow_write), est_note=NO_COUNTERFACTUAL)))
        return new_body, PlanCtx(mode, plan, session, applied, body, blocked)

    def post_usage(self, ctx: Optional[PlanCtx], usage: Optional[Mapping[str, Any]], *,
                   stop_reason: Optional[str] = None, sink: Any = None) -> None:
        """Provider-reported output tokens of a call the layer would have changed, in `on` and `shadow`,
        so the groups are comparable. `est_tokens_avoided` stays None: no counterfactual exists."""
        if ctx is None or not ctx.plan.apply:
            return
        out = None
        if isinstance(usage, Mapping):
            v = usage.get("output_tokens")
            out = v if _int(v) else None
        lk.emit(sink, lk.LayerEvent(
            self.LAYER, ctx.mode, "observe", ctx.applied, session=ctx.session, reason="usage",
            observed={"output_tokens": out, "stop_reason": stop_reason},
            detail={"task_class": ctx.plan.task_class, "param": ctx.plan.param,
                    "applied": ctx.applied, "est_note": NO_COUNTERFACTUAL}))

    def retry_body(self, ctx: Optional[PlanCtx]) -> Any:
        """The caller's original body, for a retry after a written value was rejected."""
        return None if ctx is None else ctx.original

    def summarize(self, events: list) -> dict:
        """Counts only: decisions, would-apply by class, skip reasons. No text, no values of a request."""
        skips: dict = {}
        would: dict = {}
        n = 0
        for e in events:
            if e.layer != self.LAYER or e.action == "observe":
                continue
            n += 1
            if e.action.startswith("skip:"):
                skips[e.action[5:]] = skips.get(e.action[5:], 0) + 1
            else:
                c = e.detail.get("task_class", tc.DEFAULT)
                would[c] = would.get(c, 0) + 1
        return {"decisions": n, "would_apply_by_class": would, "skips": skips}
