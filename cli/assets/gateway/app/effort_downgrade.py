"""Layer: adaptive reasoning-effort downgrade (intern set, layer 2, spec section 2), as a PURE ADVISORY library.

WHAT THE SPEC ASKED FOR, AND WHAT SURVIVED
------------------------------------------
The spec: remember, per task class and session, the lowest effort level that produced a successful result, and
lower a later request of that class to it unless the user explicitly asked for more. docs/infra-savings/
2026-12-21-intern-set-effort-downgrade.md checks each premise against the code and the provider docs:

  * The Anthropic wire field is the top-level `output_config.effort` (low, medium, high, xhigh, max). An absent
    field means the MODEL's default (medium on opus-5-5 and haiku-5-5, high on the others). `app._extract_effort`
    never reads it, and `metrics.normalize_effort` folds xhigh and max into high, so this module reads the field
    itself and keeps its own five-level ladder.
  * There is no success label on the gateway. Evidence is an INJECTED callable `(task class, model, level)` ->
    True (succeeded, no recorded failure), False (a recorded failure) or None (unknown), the same contract
    `model_switch` takes with a level in place of the target model. This module keeps no outcomes, so it is NOT
    a third ledger: `success_bias` or the learning loop supplies the one answer. Every real cell is None today,
    so today it recommends nothing.
  * A top-level effort change between requests can invalidate cached prefixes (provider doc). The only
    cache-safe form is the per-message effort system message (beta), which the supported models take. So a
    recommendation names `wire="per_message"` and every other model stands down (`no_cache_safe_form`).
  * "Unless the user explicitly requested a higher effort" cannot be read off the wire: a client's baked-in
    default and a user's choice look alike. FAIL-CLOSED: any present `output_config.effort` counts as explicit and
    stands down; only a request with NO field is lowered, below the model default. `policy="constant"` is the
    opt-in that also treats a field the client never changed in this conversation as a default; a level the
    client RAISED mid-conversation is an explicit raise and latches the stand-down for that conversation.
  * "The original effort remains available for retry" has no wire form (a retry is a new client request), so an
    advised downgrade carries `restore_to`, the level the request would otherwise have run at.

WHAT IT NEVER DOES
------------------
Never changes a request, never imports the router, never raises on the request path (a fault is counted and
the caller serves its own request), never recommends without a conversation key, on a model it does not know,
mid tool loop, on a code or unclassified class, with thinking pinned off, or without positive evidence.
`applied` is always False and `est_tokens_avoided` is always None: the saving is not measured (the event store has
no effort field and `metrics._THINK_TOKENS` is illustrative). Mode comes from the caller: CHEAPER_LAYER_EFFORT_
DOWNGRADE off|shadow|on, CHEAPER_LAYERS_DISABLE, x-cheaper-layers-off. `on` returns the same advice.
"""

from __future__ import annotations

import re
import threading
import time
from collections import Counter, OrderedDict
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk
import model_switch as ms
import task_class as tc

LAYER = "effort_downgrade"
LADDER = ("low", "medium", "high", "xhigh", "max")
RANK = {name: i for i, name in enumerate(LADDER)}
# The level an ABSENT `output_config.effort` runs at, per model. Source: the platform effort page, fetched 2026-12-21:
# opus-5-5 and haiku-5-5 default to medium, every other model that supports effort to high.
DEFAULT_LEVEL = {m: "high" for m in (
    "claude-fable-5-2", "claude-mythos-5-2", "claude-fable-5-1", "claude-mythos-5-1", "claude-fable-5",
    "claude-mythos-5", "claude-mythos-preview", "claude-opus-5", "claude-sonnet-5-5", "claude-sonnet-5",
    "claude-opus-4-8", "claude-opus-4-7", "claude-opus-4-6", "claude-opus-4-5", "claude-sonnet-4-6")}
DEFAULT_LEVEL.update({"claude-opus-5-5": "medium", "claude-haiku-5-5": "medium"})
# Models that take the per-message effort system message (beta header below), same page family.
PER_MESSAGE_MODELS = frozenset({
    "claude-fable-5-2", "claude-mythos-5-2", "claude-fable-5-1", "claude-mythos-5-1", "claude-opus-5-5",
    "claude-opus-5", "claude-sonnet-5-5", "claude-haiku-5-5"})
BETA_HEADER = "mid-conversation-output-config-2026-07-01"
ELIGIBLE_CLASSES = (tc.SUMMARIZE, tc.EXPLAIN, tc.REVIEW)   # the ground model_switch covers (a test keeps them equal)
THINKING_PINNED = ("disabled", "between_tools")            # a per-message effort change returns a 400 under these
POLICIES = ("respect", "constant")
Evidence = Callable[[str, str, str], Optional[bool]]       # (task class, model, level) -> True / False / None
STATS = {"faults": 0}
COUNTS: Counter = Counter()
_LOCK = threading.Lock()

def bump(name: str) -> None:
    with _LOCK:
        COUNTS[name] += 1


def canon(model: Any) -> str:
    """A model id as the tables above spell it: lower case, no `[1m]`-style suffix, no -YYYYMMDD date."""
    m = re.sub(r"\[[^\]]*\]$", "", str(model or "").strip().lower())
    return re.sub(r"-\d{8}$", "", m)


def requested_effort(body: Any) -> Optional[str]:
    """The TOP-LEVEL `output_config.effort` the client sent: None when the field is absent or null, else the
    lower-cased text, which may not be a known level. A per-message effort is the client's own in-conversation
    control and is read by `client_uses_per_message`."""
    oc = body.get("output_config") if isinstance(body, dict) else None
    v = oc.get("effort") if isinstance(oc, dict) else None
    return None if v is None else str(v).strip().lower()


def client_uses_per_message(body: Any) -> bool:
    msgs = body.get("messages") if isinstance(body, dict) else None
    return isinstance(msgs, list) and any(
        isinstance(m, dict) and m.get("role") == "system" and "output_config" in m for m in msgs)


def thinking_pinned(body: Any) -> bool:
    th = body.get("thinking") if isinstance(body, dict) else None
    return isinstance(th, dict) and str(th.get("type", "")).lower() in THINKING_PINNED


def _evidence(fn: Optional[Evidence], cls: str, model: str, level: str) -> Optional[bool]:
    """The injected evidence, accepted only as a real bool. A fault, a missing callable and any other value
    (a truthy string, 1, a mock) are None: unknown is never success. Same rule as `model_switch._evidence`."""
    if fn is None:
        return None
    try:
        v = fn(cls, model, level)
    except Exception:
        return None
    return v if isinstance(v, bool) else None

class Sessions:
    """Bounded in-memory memo of the top-level effort LEVELS each conversation's client sent, and nothing else:
    no outcome, no text, no raw id. It exists for the explicit-request guard, because a level the client RAISES
    mid-conversation is the one explicit signal the wire carries. Outcomes are never kept here."""

    def __init__(self, maxlen: int = ms.TRACK_MAX, ttl_s: float = ms.TRACK_TTL_S) -> None:
        self.maxlen, self.ttl_s = maxlen, ttl_s
        self._d: "OrderedDict[str, dict]" = OrderedDict()
        self._lock = threading.Lock()

    def note(self, key: str, level: Optional[str], now: float) -> dict:
        """Record this request's level (None: field absent) and return the conversation's signal against the
        previous request: first, constant, raised, lowered or changed (the field appeared or went away)."""
        with self._lock:
            e = self._d.pop(key, None)
            if e is not None and now - e["t"] > self.ttl_s:
                e = None
            if e is None:
                e, signal = {"last": level, "n": 0, "raised": False, "varied": False}, "first"
            elif level == e["last"]:
                signal = "constant"
            else:
                e["varied"] = True
                signal = "changed"
                if level in RANK and e["last"] in RANK:
                    signal = "raised" if RANK[level] > RANK[e["last"]] else "lowered"
                e["raised"] = e["raised"] or signal == "raised"
                e["last"] = level
            e["n"] += 1
            e["t"] = now
            self._d[key] = e
            while len(self._d) > self.maxlen:
                self._d.popitem(last=False)
            return {"signal": signal, "raised": e["raised"], "varied": e["varied"], "n": e["n"]}


SESSIONS = Sessions()

@dataclass(frozen=True)
class Advice:
    action: str                          # "downgrade" or "stay"
    reason: str
    requested: Optional[str] = None      # the top-level level the client sent; None when the field was absent
    effective: Optional[str] = None      # the level the request would run at: requested, else the model default
    target: Optional[str] = None         # the level advised (a downgrade only)
    restore_to: Optional[str] = None     # the original level, to go back to on a retry (a downgrade only)
    wire: Optional[str] = None           # "per_message", the only cache-safe form (a downgrade only)
    signal: str = ""                     # first / constant / raised / lowered / changed, against this conversation
    cells: tuple = ()                    # ((level, True / False / None), ...) the evidence consulted
    applied: bool = False                # always False: this module changes nothing

    def detail(self) -> dict:
        return {"requested": self.requested, "effective": self.effective, "target": self.target,
                "restore_to": self.restore_to, "wire": self.wire, "signal": self.signal,
                "cells": [list(c) for c in self.cells], "beta": BETA_HEADER if self.wire else None}


def advise(task_class: str, session: str, requested: Optional[str], *, model: str = "", mid_tool_loop: bool = False,
           thinking_off: bool = False, client_per_message: bool = False, evidence: Optional[Evidence] = None,
           sessions: Optional[Sessions] = None, policy: str = "respect",
           clock: Callable[[], float] = time.time) -> Advice:
    """The advice for ONE request. `session` is the conversation key (empty: no advice), `requested` the top-level
    level the client sent (None: field absent). A downgrade needs, in this order: a key, a model that takes the
    cache-safe per-message form, no client per-message control, thinking not pinned off, not mid tool loop, an
    eligible class, a known level, no explicit raise this conversation, an absent field (or `policy="constant"`
    and a level the client never changed), room below the effective level, and positive evidence at a level above
    every recorded failure. The target is the LOWEST such level, as the spec says. Every other path is a `stay`."""
    sig = {"signal": "", "raised": False, "varied": False}

    def stay(why: str, **kw) -> Advice:
        return Advice("stay", why, requested=requested, signal=sig["signal"], **kw)

    if not session:
        return stay("no_session")
    sig.update((sessions or SESSIONS).note(session, requested, clock()))
    m = canon(model)
    if m not in DEFAULT_LEVEL:
        return stay("unknown_model")
    if m not in PER_MESSAGE_MODELS:
        return stay("no_cache_safe_form")
    if client_per_message:
        return stay("client_per_message")
    if thinking_off:
        return stay("thinking_pinned")
    if mid_tool_loop:
        return stay("mid_tool_loop")
    if task_class not in ELIGIBLE_CLASSES:
        return stay("ineligible_class")
    if requested is not None and requested not in RANK:
        return stay("unknown_level")
    if sig["raised"]:
        return stay("explicit_raise")
    if requested is not None and policy != "constant":
        return stay("explicit_request")
    if requested is not None and sig["varied"]:
        return stay("client_varies")
    effective = requested or DEFAULT_LEVEL[m]
    below = LADDER[:RANK[effective]]
    if not below:
        return stay("already_lowest", effective=effective)
    cells = tuple((lvl, _evidence(evidence, task_class, m, lvl)) for lvl in below)
    worst = max((RANK[lvl] for lvl, v in cells if v is False), default=-1)
    ok = [lvl for lvl, v in cells if v is True and RANK[lvl] > worst]
    if not ok:
        return stay("recorded_failure" if worst >= 0 else "no_evidence", effective=effective, cells=cells)
    return Advice("downgrade", "evidence", requested=requested, effective=effective, target=ok[0],
                  restore_to=effective, wire="per_message", signal=sig["signal"], cells=cells)

def resolve_mode(headers: Any = None, env: Optional[Mapping[str, str]] = None) -> str:
    """off, shadow or on for this layer, fail-closed, the same rules as `layer_kit.layer_mode`. It reads the
    layer_kit names for the switches when the layer is not in `layer_kit.LAYERS` yet, so the module works before
    the registration commit; the two agree once it is (tested)."""
    if LAYER in lk.LAYERS:
        return lk.layer_mode(LAYER, headers, env)
    if env is None:
        try:
            import features
            env = features.effective_env()
        except Exception:
            import os
            env = os.environ
    if str(env.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in ("1", "true", "yes", "on"):
        return "off"
    kill = lk.header(headers, lk.KILL_HEADER)
    if kill is not None:
        names = {p.strip().lower() for p in kill.split(",") if p.strip()}
        if names & {"all", "1", "true", "yes", LAYER}:
            return "off"
    raw = str(env.get(lk.ENV_PREFIX + LAYER.upper(), "off")).strip().lower()
    return raw if raw in lk.MODES else "off"


def observe_request(body: Any, *, headers: Any = None, session: str = "", model: str = "",
                    family: str = "anthropic", sink: Any = None, env: Optional[Mapping[str, str]] = None,
                    evidence: Optional[Evidence] = None, sessions: Optional[Sessions] = None,
                    policy: str = "respect", clock: Callable[[], float] = time.time) -> Optional[Advice]:
    """The one call a handler makes, after `decide`: record ONE advice-only event for THIS request and return the
    advice (the handler ignores it). Off by default (`resolve_mode`), Anthropic family only, never raises, never
    changes the body, the headers or the decision. `model` is the model this request is being served on. It
    counts, in `COUNTS`, whether the field was present and how the conversation's level moved: the measurement
    that says how much traffic any policy could ever reach."""
    mode = resolve_mode(headers, env)
    if mode == "off" or family != "anthropic" or not isinstance(body, dict):
        return None
    try:
        with lk.timed() as timer:
            key = ms.conversation_key(body, session)
            asked = requested_effort(body)
            adv = advise(tc.classify(body).name, key, asked, model=model, evidence=evidence, sessions=sessions,
                         mid_tool_loop=lk.last_user_has_tool_result(body), thinking_off=thinking_pinned(body),
                         client_per_message=client_uses_per_message(body), policy=policy, clock=clock)
        action = ("recommend:" + str(adv.target)) if adv.action == "downgrade" else adv.reason
        bump("field:absent" if asked is None else "field:present")
        bump("signal:" + (adv.signal or "none"))
        lk.emit(sink, lk.LayerEvent(layer=LAYER, mode=mode, action=action, applied=False, session=key,
                                    reason=adv.reason, est_tokens_avoided=None, est_basis=None, observed=None,
                                    overhead_ms=timer.ms, detail=adv.detail()))
        return adv
    except Exception:
        with _LOCK:
            STATS["faults"] += 1
        return None
