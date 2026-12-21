"""Layer `pre_inject` (spec section 6): a SHADOW-ONLY next-tool-call predictor. It never edits a request.

WHAT THE SPEC ASKED FOR, AND WHAT IS UNSOUND (docs/infra-savings/2026-12-21-pre-inject-step-zero.md)
Predict the model's next tool call, pre-inject the predicted RESULT before the model call, ignore it if unused.
The gateway runs no tool and holds no result cache, so a "predicted result" can only be one the request already
carries. A fabricated tool_use + tool_result pair is dropped by the client's next request (it holds only the
turns the model wrote), breaks the cached prefix and leaves the model's answer resting on vanished evidence.
The one sound form is a short POINTER NOTE in the last user turn naming a result already in the same request.
That note is `tool_result_reuse` seen from the other side, so this module builds only what is its own: the CALL
predictor, the injectability class, the outcome definitions, the break-even maths. `on` is accepted and is the
same as `shadow` (`on_not_built`). Nothing here calls the network, a model, a tool or the disk.

THE ONE SHARED CONTRACT with `elide` and `tool_result_reuse` (names match so one import replaces my copy)
key = (tool name, hash of the canonical input); ALLOWLIST = Read, Glob, Grep; any call NOT on the allowlist
invalidates every earlier result (an epoch bump); an error result is never held; no session id is used.

HOW IT PREDICTS (a pure function of ONE request body, so it is prefix-stable and needs no session)
`call_log` reads the (tool_use, tool_result) turns of the history. `prequential` replays them in order: at each
turn it predicts, scores the prediction against what the model then did, and learns. The last turn's trial is the
score of the prediction made for the PREVIOUS request, so a request carries its own answer. Three rules:
`transition` (the call that followed this call before), `derived` (a Glob or Grep that named exactly one path is
followed by a Read of it), `reverify` (an Edit or Write of a path is followed by a Read of it). A rule's confidence
is its own hit rate in this history, Laplace-smoothed, after MIN_TRIALS; below THRESHOLD it stays silent.

DEFINITIONS (the 10 % rule needs them; shadow and `on` read the same observation in opposite ways)
  hit            the model's next turn made the predicted call (same key). In SHADOW that is the model wanting
                 the result: the precision a note could use. `target` hit: same tool and primary argument, other
                 arguments (a different slice): a note would not have covered it.
  false injection (in `on`) the same observation: the model called the predicted key anyway ("redundant"), or the
                 same target with other arguments ("overridden"). `outcome_of` computes it from the next turn.
  used           NOT observable from one request: a saved call is only an absence, and the model may never have
                 meant to call. It is estimated as the shadow group's call rate minus the `on` group's (`avoided_rate`).
The spec's 10 % auto-disable runs on the `on` error rate (OnTracker). In shadow the gate is the break-even
precision (`breakeven`), because hit-rate there is the inverse signal.

PRIVACY: a Call keeps its primary argument (a path) in memory for one request, `repr=False`, never emitted.
Events and ledger rows carry counts, classes, rule names and hashes only; tool names are sanitised.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional, Sequence

import layer_kit as lk
from layers import Counters

LAYER = "pre_inject"
BASIS = "shadow_estimate"
COUNTERS = Counters()

ALLOWLIST = frozenset({"Read", "Glob", "Grep"})        # side-effect-free; every other tool invalidates
PATH_MUTATORS = frozenset({"Edit", "Write", "MultiEdit", "NotebookEdit"})   # input names a path (reverify)
RULE_ORDER = ("derived", "reverify", "transition")
CLASSES = ("history", "invalidated", "needs_execution", "blocked_tool")

THRESHOLD = 0.6            # a rule fires only at or above this (same as prefetch)
MIN_TRIALS = 3             # a rule with fewer scored trials in this history is uncalibrated
MIN_SUPPORT = 2            # a transition seen once is a coincidence
MAX_TURNS = 200            # most recent tool turns replayed per request
MAX_TEMPLATES = 512
BUDGET_MS = 150.0          # abort the pass past this; an abort is a no-op (spec: p95 under 200 ms)
POINTER_TOKENS = 48        # a one-sentence pointer note; the price of every injection, used or not
OUT_TOKENS = 100           # output of the tool_use turn a hit avoids (a low figure)
CHARS_PER_TOKEN = 4.0      # LOW on purpose: a saving must be under-claimed
WINDOW, MIN_WINDOW, ERR_LIMIT = 30, 20, 0.10
MIN_GROUP = 30

_PRIMARY = ("file_path", "path", "notebook_path", "pattern")
_PATH_LINE = re.compile(r"^(/[^\s:]+)")
_SAFE = re.compile(r"[^A-Za-z0-9_.:\-]")


def _canon(obj: Any) -> str:
    try:
        return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return ""


def _h(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8", "replace")).hexdigest()[:16]


@dataclass(frozen=True)
class Call:
    tool: str
    key: str                                   # tool + ":" + hash of the canonical input
    target: str                                # tool + ":" + hash of the primary argument, "" if none
    path: str = field(default="", compare=False, repr=False)   # in memory only, never emitted


def _primary(inp: Any) -> str:
    if isinstance(inp, dict):
        for k in _PRIMARY:
            v = inp.get(k)
            if isinstance(v, str) and v:
                return v
    return ""


def make_call(tool: Any, inp: Any) -> Optional[Call]:
    if not isinstance(tool, str) or not tool:
        return None
    name = _SAFE.sub("_", tool)[:40]
    p = _primary(inp)
    return Call(name, name + ":" + _h(_canon(inp)), (name + ":" + _h(p)) if p else "", p)


def call_key(tool: str, inp: Any) -> str:
    """The shared key: tool name plus the hash of the canonical input."""
    c = make_call(tool, inp)
    return c.key if c else ""


@dataclass
class Turn:
    ids: tuple
    calls: list
    texts: list
    errors: list


def _result_text(block: dict) -> str:
    c = block.get("content")
    return c if isinstance(c, str) else lk.content_text(c)


def call_log(body: Any) -> Optional[list]:
    """The answered tool turns of a request, oldest first. A turn whose results are absent is not a turn yet."""
    msgs = body.get("messages") if isinstance(body, dict) else None
    if not isinstance(msgs, list):
        return None
    turns, n = [], len(msgs)
    for i, m in enumerate(msgs):
        if not (isinstance(m, dict) and m.get("role") == "assistant" and isinstance(m.get("content"), list)):
            continue
        uses = [b for b in m["content"] if isinstance(b, dict) and b.get("type") == "tool_use"]
        nxt = msgs[i + 1] if i + 1 < n else None
        if not uses or not (isinstance(nxt, dict) and nxt.get("role") == "user"
                            and isinstance(nxt.get("content"), list)):
            continue
        res = {b.get("tool_use_id"): b for b in nxt["content"]
               if isinstance(b, dict) and b.get("type") == "tool_result"}
        if not res:
            continue
        ids, calls, texts, errs = [], [], [], []
        for u in uses:
            c = make_call(u.get("name"), u.get("input"))
            if c is None:
                continue
            r = res.get(u.get("id"))
            ids.append(str(u.get("id")))
            calls.append(c)
            texts.append(_result_text(r) if r else "")
            errs.append(True if r is None else bool(r.get("is_error")))
        if calls:
            turns.append(Turn(tuple(ids), calls, texts, errs))
    return turns


@dataclass(frozen=True)
class Trial:
    rule: str
    call: Call
    confidence: float
    exact: bool                 # the model made this very call (same key)
    target: bool                # same tool and primary argument (maybe other arguments)
    klass: str                  # injectability when it was predicted
    ids: tuple                  # the scored turn's tool_use ids


@dataclass(frozen=True)
class Live:
    rule: str
    call: Call
    confidence: float
    klass: str
    result_chars: int


class _Over(Exception):
    pass


class _State:
    """The online model. Everything here is rebuilt from the body, so it is a pure function of it."""

    def __init__(self) -> None:
        self.idx = 0
        self.valid: dict = {}                  # key -> result chars, epoch-valid and not an error
        self.seen: dict = {}                   # key -> last turn index
        self.trans: dict = {}                  # last key -> {next key: count}
        self.templates: "OrderedDict[str, Call]" = OrderedDict()
        self.last_key: Optional[str] = None
        self.prev: Optional[Turn] = None
        self.stats = {r: [0, 0, 0] for r in RULE_ORDER}        # [exact hits, trials, target hits]
        self.chars = 0

    def _transition(self) -> Optional[Call]:
        nxt = self.trans.get(self.last_key) if self.last_key is not None else None
        if not nxt:
            return None
        best = max(sorted(nxt), key=lambda k: nxt[k])
        return self.templates.get(best) if nxt[best] >= MIN_SUPPORT else None

    def _derived(self) -> Optional[Call]:
        if self.prev is None:
            return None
        paths: list = []
        for c, text, err in zip(self.prev.calls, self.prev.texts, self.prev.errors):
            if c.tool in ("Glob", "Grep") and text and not err:
                for line in text.splitlines()[:200]:
                    m = _PATH_LINE.match(line)
                    if m and m.group(1) not in paths:
                        paths.append(m.group(1))
        return make_call("Read", {"file_path": paths[0]}) if len(paths) == 1 else None

    def _reverify(self) -> Optional[Call]:
        if self.prev is None:
            return None
        for c in reversed(self.prev.calls):
            if c.tool in PATH_MUTATORS and c.path:
                return make_call("Read", {"file_path": c.path})
        return None

    def candidates(self) -> dict:
        out = {}
        for rule, fn in (("derived", self._derived), ("reverify", self._reverify),
                         ("transition", self._transition)):
            c = fn()
            if c is not None:
                out[rule] = c
        return out

    def confidence(self, rule: str) -> Optional[float]:
        h, n = self.stats[rule][0], self.stats[rule][1]
        return None if n < MIN_TRIALS else (h + 1) / (n + 2)

    def choose(self, cands: dict) -> Optional[tuple]:
        best = None
        for rule in RULE_ORDER:
            c, conf = cands.get(rule), self.confidence(rule)
            if c is None or conf is None or conf < THRESHOLD:
                continue
            if best is None or conf > best[1]:
                best = (rule, conf, c)
        return best

    def klass(self, call: Call) -> str:
        if call.tool not in ALLOWLIST:
            return "blocked_tool"
        if call.key in self.valid:
            return "history"
        return "invalidated" if call.key in self.seen else "needs_execution"

    def step(self, turn: Turn) -> Optional[Trial]:
        cands = self.candidates()
        chosen = self.choose(cands)
        keys = {c.key for c in turn.calls}
        targets = {c.target for c in turn.calls if c.target}
        for rule, c in cands.items():
            st = self.stats[rule]
            st[1] += 1
            st[0] += 1 if c.key in keys else 0
            st[2] += 1 if (c.target and c.target in targets) else 0
        trial = None
        if chosen is not None:
            rule, conf, c = chosen
            trial = Trial(rule, c, conf, c.key in keys, bool(c.target) and c.target in targets,
                          self.klass(c), turn.ids)
        self._absorb(turn)
        return trial

    def _absorb(self, turn: Turn) -> None:
        mutating = any(c.tool not in ALLOWLIST for c in turn.calls)
        if mutating:
            self.valid.clear()                  # the epoch bump: nothing before this can be trusted
        prev_last = self.last_key
        for c, text, err in zip(turn.calls, turn.texts, turn.errors):
            self.chars += len(text)
            if prev_last is not None:
                d = self.trans.setdefault(prev_last, {})
                d[c.key] = d.get(c.key, 0) + 1
            self.seen[c.key] = self.idx
            self.templates[c.key] = c
            self.templates.move_to_end(c.key)
            while len(self.templates) > MAX_TEMPLATES:
                self.templates.popitem(last=False)
            if not mutating:
                if err:
                    self.valid.pop(c.key, None)           # an error result is never held
                else:
                    self.valid[c.key] = len(text)
        self.last_key = turn.calls[-1].key
        self.prev = turn
        self.idx += 1


def prequential(turns: Sequence[Turn], *, max_turns: Optional[int] = MAX_TURNS,
                deadline: Optional[float] = None) -> tuple:
    """(state after the last turn, one Optional[Trial] per turn). The last trial scores the prediction made
    for the previous request; the state's own prediction is the one for the next."""
    ts = list(turns[-max_turns:]) if max_turns else list(turns)
    st, trials = _State(), []
    for n, t in enumerate(ts):
        trials.append(st.step(t))
        if deadline is not None and (n & 31) == 31 and time.perf_counter() > deadline:
            raise _Over()
    return st, trials


def live_prediction(st: _State) -> tuple:
    """(Live or None, reason). The reason says why there is none."""
    cands = st.candidates()
    if not cands:
        return None, "no_candidate"
    ch = st.choose(cands)
    if ch is None:
        confs = [st.confidence(r) for r in cands]
        return None, ("uncalibrated" if all(c is None for c in confs) else "below_threshold")
    rule, conf, call = ch
    return Live(rule, call, conf, st.klass(call), st.valid.get(call.key, 0)), "ok"


def rule_accuracy(st: _State) -> dict:
    """Each rule's accuracy over the history, whether or not it cleared THRESHOLD: trials, exact hits and
    target hits. A rule with a high target and a low exact figure predicts the right file with other arguments."""
    return {r: {"trials": s[1], "exact": s[0], "target": s[2]} for r, s in st.stats.items()}


def summarize(trials: Sequence[Optional[Trial]]) -> dict:
    """Accuracy over one history. Fixtures only: this is a mechanics check, not a traffic figure."""
    made = [t for t in trials if t is not None]
    n = len(made)
    by_class = {c: sum(1 for t in made if t.klass == c) for c in CLASSES}
    return {
        "turns": len(trials), "predictions": n,
        "coverage": (n / len(trials)) if trials else None,
        "precision_exact": (sum(t.exact for t in made) / n) if n else None,
        "precision_target": (sum(t.exact or t.target for t in made) / n) if n else None,
        "by_class": by_class,
        "injectable_exact": sum(1 for t in made if t.klass == "history" and t.exact),
        "by_rule": {r: {"n": sum(1 for t in made if t.rule == r),
                        "exact": sum(1 for t in made if t.rule == r and t.exact)} for r in RULE_ORDER},
    }


# ---------------------------------------------------------------- outcomes (what `on` would measure)

def outcome_of(predicted: Call, next_calls: Sequence[Call]) -> str:
    """From the NEXT request's history alone: redundant (the call was made anyway), overridden (same target,
    other arguments) or absent (no such call: used, or never meant, which only the shadow group can split)."""
    if any(c.key == predicted.key for c in next_calls):
        return "redundant"
    if predicted.target and any(c.target == predicted.target for c in next_calls):
        return "overridden"
    return "absent"


@dataclass(frozen=True)
class Group:
    n: int
    called: int            # turns in which the model called the predicted target (exact or other arguments)


def avoided_rate(on: Group, shadow: Group, min_group: int = MIN_GROUP) -> Optional[float]:
    """Calls avoided per injection: the shadow group's call rate minus the `on` group's. None until both have
    `min_group` observations; negative means the notes made the model call MORE."""
    if on.n < min_group or shadow.n < min_group:
        return None
    return shadow.called / shadow.n - on.called / on.n


class _Window:
    def __init__(self, window: int = WINDOW, min_n: int = MIN_WINDOW) -> None:
        self.window, self.min_n = window, min_n
        self._d: dict = {}
        self._lock = threading.Lock()

    def add(self, tool: str, flag: bool) -> tuple:
        with self._lock:
            d = self._d.setdefault(tool, deque(maxlen=self.window))
            d.append(bool(flag))
            return len(d), sum(d)

    def rate(self, tool: str) -> Optional[float]:
        with self._lock:
            d = self._d.get(tool)
            return (sum(d) / len(d)) if d and len(d) >= self.min_n else None

    def reset(self) -> None:
        with self._lock:
            self._d.clear()


class OnTracker:
    """The spec's rule: above a 10 % false-injection rate the tool class is disabled. It LATCHES (a layer that
    re-enables itself because the window rolled over defeats the guardrail). Unused until `on` exists."""

    def __init__(self) -> None:
        self.w = _Window()
        self.disabled: set = set()

    def record(self, tool: str, outcome: str) -> None:
        self.w.add(tool, outcome in ("redundant", "overridden"))
        r = self.w.rate(tool)
        if r is not None and r > ERR_LIMIT:
            self.disabled.add(tool)

    def reset(self) -> None:
        self.w.reset()
        self.disabled.clear()


# ------------------------------------------------------------------------------- the catalog maths

def breakeven(model: Any, *, prefix_tokens: int, result_tokens: int, note_tokens: int = POINTER_TOKENS,
              out_tokens: int = OUT_TOKENS, shift_tokens: int = 0, cost_fn: Optional[Callable] = None,
              at: Optional[str] = None) -> dict:
    """What one injection costs and what one avoided request is worth, on the served model's own catalog rates.
    avoided   = the avoided request: its prefix read, the result it would have written, the tool_use it emitted.
    injected  = the note at the fresh-input rate, plus `shift_tokens` re-written at the write rate instead of read
                (a top-level automatic `cache_control` moves the breakpoint onto the note).
    p_star    = injected / avoided: the precision above which an injection pays. None when unpriced."""
    fn = cost_fn
    if fn is None:
        try:
            import pricing
            fn = pricing.cost_of_model
        except Exception:
            return {"p_star": None, "basis": "no_catalog"}
    try:
        kw = {"at": at} if at else {}
        avoided = fn(model, cache_read=prefix_tokens, cache_create_5m=result_tokens, out_tok=out_tokens, **kw)
        note = fn(model, in_tok=note_tokens, **kw)
        shift = 0.0
        if shift_tokens:
            w, r = fn(model, cache_create_5m=shift_tokens, **kw), fn(model, cache_read=shift_tokens, **kw)
            shift = (w - r) if (w is not None and r is not None) else None
    except Exception:
        return {"p_star": None, "basis": "unpriced"}
    if avoided is None or note is None or shift is None or avoided <= 0:
        return {"p_star": None, "basis": "unpriced"}
    injected = note + shift
    return {"injected_usd": injected, "avoided_usd": avoided, "p_star": injected / avoided,
            "basis": "catalog:" + str(model)}


# ----------------------------------------------------------------------------------- the engine

@dataclass(frozen=True)
class Plan:
    action: str                         # "noop" | "would_hint"
    reason: str
    tool: Optional[str] = None
    klass: Optional[str] = None
    rule: Optional[str] = None
    confidence: Optional[float] = None
    p_star: Optional[float] = None
    precision: Optional[float] = None


@dataclass
class PreInjectCtx:
    mode: str
    plan: Plan
    scored: Optional[Trial]
    counted: bool


class PreInject:
    def __init__(self) -> None:
        self.shadow = _Window()                 # per tool: did the model make the predicted call?
        self.on = OnTracker()
        self._scored: "OrderedDict[str, bool]" = OrderedDict()
        self._lock = threading.Lock()

    def _first_time(self, ids: tuple) -> bool:
        k = _h("|".join(sorted(ids)))
        with self._lock:
            if k in self._scored:
                return False
            self._scored[k] = True
            while len(self._scored) > 4096:
                self._scored.popitem(last=False)
            return True

    def _plan(self, mode: str, body: dict, live: Optional[Live], why: str, st: _State, model: str) -> Plan:
        if lk.has_thinking(body):
            return Plan("noop", "thinking")
        if body.get("cache_control"):
            return Plan("noop", "top_level_cache_control")
        if live is None:
            return Plan("noop", why)
        base = dict(tool=live.call.tool, klass=live.klass, rule=live.rule, confidence=live.confidence)
        if live.call.tool not in ALLOWLIST:
            return Plan("noop", "tool_not_allowlisted", **base)
        if live.klass != "history":
            return Plan("noop", "no_result_source", **base)
        if live.call.tool in self.on.disabled:
            return Plan("noop", "auto_disabled", **base)
        be = breakeven(model, prefix_tokens=int(st.chars / CHARS_PER_TOKEN),
                       result_tokens=int(live.result_chars / CHARS_PER_TOKEN))
        p_hat = self.shadow.rate(live.call.tool)
        if be.get("p_star") is None:
            return Plan("noop", "unpriced", **base)
        if p_hat is None:
            return Plan("noop", "unproven", p_star=be["p_star"], **base)
        if p_hat < be["p_star"]:
            return Plan("noop", "net_negative", p_star=be["p_star"], precision=p_hat, **base)
        if mode != "shadow":
            return Plan("noop", "on_not_built", p_star=be["p_star"], precision=p_hat, **base)
        return Plan("would_hint", "shadow", p_star=be["p_star"], precision=p_hat, **base)

    def pre_forward(self, body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                    sink: Any = None, env: Optional[Mapping[str, str]] = None, model: str = "",
                    record_event: Optional[Callable] = None, request_id: Optional[str] = None) -> tuple:
        """Never changes the body. Returns (body, ctx); ctx is None when the layer is off."""
        mode = lk.layer_mode(LAYER, headers, env)
        if mode == "off":
            return body, None
        scored, counted = None, False
        with lk.timed() as t:
            try:
                if provider != "anthropic" or not lk.is_anthropic_messages(body):
                    plan = Plan("noop", "ineligible")
                elif isinstance(body.get("context_management"), dict):
                    plan = Plan("noop", "context_management")      # the provider clears results: history unreliable
                else:
                    turns = call_log(body)
                    if not turns:
                        plan = Plan("noop", "no_tool_history")
                    else:
                        st, trials = prequential(turns, deadline=time.perf_counter() + BUDGET_MS / 1000.0)
                        scored = trials[-1] if trials else None
                        if scored is not None and self._first_time(scored.ids):
                            counted = True
                            self._score(scored)
                        live, why = live_prediction(st)
                        plan = self._plan(mode, body, live, why, st, model)
            except _Over:
                plan = Plan("noop", "budget_exceeded")
            except Exception as exc:                         # a layer fault must never reach the request
                plan = Plan("noop", "error:" + type(exc).__name__)
        COUNTERS.bump(f"{plan.action}.{plan.reason}")
        detail = {"tool": plan.tool, "klass": plan.klass, "rule": plan.rule,
                  "confidence": None if plan.confidence is None else round(plan.confidence, 3),
                  "p_star": None if plan.p_star is None else round(plan.p_star, 5),
                  "precision": None if plan.precision is None else round(plan.precision, 3),
                  "hyp_hint_tokens": POINTER_TOKENS if plan.action == "would_hint" else None,
                  "scored": None if scored is None or not counted else
                  {"rule": scored.rule, "exact": scored.exact, "target": scored.target, "klass": scored.klass}}
        lk.emit(sink, lk.LayerEvent(LAYER, mode, plan.action, False, session=session, reason=plan.reason,
                                    overhead_ms=t.ms, detail=detail))
        if counted and record_event is not None:
            try:       # tokens_avoided stays 0 ON PURPOSE: nothing was avoided; a shadow row adds no dollar
                record_event(LAYER, tokens_avoided=0, tokens_spent=0, calls_avoided=0, model=model or None,
                             request_id=request_id, session=session, basis=BASIS, detail=detail["scored"])
            except Exception:
                COUNTERS.bump("record_error")
        return body, PreInjectCtx(mode, plan, scored, counted)

    def _score(self, tr: Trial) -> None:
        COUNTERS.bump(f"scored.{tr.klass}." + ("hit" if tr.exact else "target" if tr.target else "miss"))
        if tr.call.tool in ALLOWLIST and tr.klass == "history":      # a prediction a note could have served
            self.shadow.add(tr.call.tool, tr.exact)

    def reset(self) -> None:
        self.shadow.reset()
        self.on.reset()
        with self._lock:
            self._scored.clear()


_DEFAULT: Optional[PreInject] = None


def default() -> PreInject:
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = PreInject()
    return _DEFAULT


def pre_forward(body: Any, **kw: Any) -> tuple:
    return default().pre_forward(body, **kw)
