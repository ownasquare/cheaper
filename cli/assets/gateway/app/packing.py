"""Layer: provider-specific prompt packing (layer 3 of the second-wave six). PHASE TWO.

WHAT THE SPEC ASKED FOR
-----------------------
A small set of layout templates per vendor family (order of system / tools / history / user,
placement of cache breakpoints, whitespace normalisation), and per request the template that
"historically produced the highest cache-hit rate and lowest billed input tokens", picked from a
rolling window of the cache metrics the gateway already logs, with a fallback template and every
decision logged with its resulting cache status.

WHAT THE REPO AND THE PROVIDER DOCS ALLOW (read 2026-12-21; the table is `DIMS` below)
--------------------------------------------------------------------------------------
* ORDER is not a free dimension. Anthropic fixes the prefix order (tools, system, messages) and
  says an exact match is required; OpenAI says to preserve tool definitions, ordering and schemas.
  Reordering tools or history changes what the model reads, and nothing here can prove it does not.
* WHITESPACE is not a free dimension. A cache hit needs 100 percent identical segments, so any text
  edit is a different prompt, and "the model reads the same thing" is unproven.
* What is free is CACHE METADATA only: `cache_control` markers, their TTL and, on OpenAI, routing
  keys. Anthropic: "Prompt caching has no effect on output token generation". OpenAI: caching "does
  not change how the model generates output tokens". So every template here changes cache metadata
  and nothing else; `test_packing.py` pins that by deep equality with all `cache_control` keys
  removed, order included.
* Of the metadata, breakpoint PLACEMENT already belongs to `hoist` and `delta` (cache_prefix.py,
  shipped, off by default) and shares the 4-breakpoint budget with the client's own. This layer does
  not place breakpoints. It owns one metadata field: the TTL (5m or 1h) of breakpoints that are
  already there. Writes cost 1.25x (5m) or 2x (1h) of base input, reads 0.1x, so 1h pays only when
  gaps between calls are over 5 minutes and under an hour.
* Google: implicit caching is automatic and explicit caching is a separate cache resource with its
  own storage billing (new infrastructure, not built). OpenAI: the documented fields
  (`prompt_cache_key`, retention, breakpoints) are Responses-API parameters and nobody has verified
  them on the chat-completions wire this gateway forwards, so they are `unverified` and never
  applied. Every other family: provider docs not read, identity template only.

WHY IT IS PHASE TWO, AND WHAT THE SELECTOR MAY AND MAY NOT DO
-------------------------------------------------------------
No logged row records which layout produced it, so every historical row is one arm ("as sent") and a
history-driven selector has nothing to compare. Two kinds of evidence are therefore kept apart:
  observed   an `Outcome` whose template was actually sent (the only evidence that may CHANGE a request)
  estimated  an `Outcome` from `simulate()` (a counterfactual model; it can only be REPORTED)
`select()` reads observed rows only. `recommend()` reads estimated rows and its result is never an
instruction. Exploring a worse layout costs real money, so: shadow is the default, exploration is a
session-sticky hash bucket capped at `MAX_EXPLORE`, off unless the owner sets it, and a challenger
the window shows to be worse is dropped (stateless: it returns when its rows age out).

Kill switch: CHEAPER_LAYER_PACKING=off|shadow|on (default off), CHEAPER_LAYERS_DISABLE=1,
x-cheaper-layers-off: packing|all. `mode()` honours it even before the name is added to
`layer_kit.LAYERS` (appending to that tuple breaks three pinned tests; see the doc).

Pure library: it imports `cache_prefix`, `layer_kit` and `pricing` only, touches no file and no
network, and is called by nothing on the routing decide path.

THE DECISION LOG (one `layer_kit.LayerEvent` per request, a second one when usage arrives)
    pre-forward  action apply | shadow | skip:<reason>      detail has `DECISION_FIELDS`
    on usage     action observe                              observed = provider-reported counts,
                 detail.cache_status = hit | partial | write | none | unknown
                 est_tokens_avoided / detail.est_dollars_avoided are ESTIMATES (basis stated)
Tokens are fresh-input-token equivalents; dollars are catalog dollars. They are separate fields and
never blended into routing savings.
"""

from __future__ import annotations

import hashlib
import math
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

import cache_prefix as cp
import layer_kit as lk
import pricing

LAYER = "packing"
FALLBACK = "as_sent"
MAX_EXPLORE = 0.10               # hard cap on the share of sessions that may be explored
SLOW_GAP_S = 240.0               # a session whose last gap came within a minute of the 5m lifetime
TTL_5M_S = float(cp.TTL_SECONDS)
TTL_1H_S = 3600.0
MAX_SESSIONS = 2000              # per arm, and for the per-session trackers
_TRUTHY = ("1", "true", "yes", "on")

DECISION_FIELDS = ("family", "model", "template", "policy", "selector_reason", "gate", "gap_s",
                   "markers", "retagged", "ctrl_sessions", "ctrl_calls", "chal_sessions",
                   "chal_calls", "verdict")

EST_BASIS = ("simulated prefix residency from the call's own provider-reported usage: same "
             "breakpoint extent under both TTL policies, reads only from an entry still inside "
             "its TTL, writes priced at the catalog 5m or 1h rate; ESTIMATE, not a measurement")


# --------------------------------------------------------------------------- the proof table

FREE, CONDITIONAL, NOT_FREE, UNVERIFIED = "free", "conditional", "not_free", "unverified"


@dataclass(frozen=True)
class Dim:
    family: str
    dim: str
    state: str          # free | conditional | not_free | unverified
    evidence: str       # what was read, and where; "RELAYED" means a fetch agent's summary


_ANT = "anthropic"
_ANT_DOC = "platform.claude.com prompt-caching, read 2026-12-21"
_OAI_DOC = "developers.openai.com prompt-caching, read 2026-12-21 in the built-in browser"
_GEM_DOC = ("ai.google.dev caching, RELAYED by a fetch agent (not read by this session); "
            "treat as a lead")

DIMS: tuple = (
    Dim(_ANT, "segment_order", NOT_FREE,
        "the API fixes tools, system, messages in that order; a client cannot change it (" + _ANT_DOC + ")"),
    Dim(_ANT, "tool_order", NOT_FREE,
        "editing tool definitions invalidates the whole cache and reordering them changes what the "
        "model reads; neutrality unproven (" + _ANT_DOC + ")"),
    Dim(_ANT, "history_order", NOT_FREE, "reordering turns is a semantic change"),
    Dim(_ANT, "whitespace", NOT_FREE,
        "a hit needs 100 percent identical segments, so a text edit is a different prompt; neutrality "
        "unproven (" + _ANT_DOC + ")"),
    Dim(_ANT, "breakpoint_placement", FREE,
        "no effect on output; OWNED by hoist and delta (cache_prefix.py), max 4 breakpoints, shared "
        "with the client's own (" + _ANT_DOC + ")"),
    Dim(_ANT, "ttl", CONDITIONAL,
        "no effect on output; 5m writes cost 1.25x, 1h writes 2x, reads 0.1x; 1h entries must precede "
        "5m ones; a top-level ttl that differs from the last block's is a 400 (" + _ANT_DOC + ")"),
    Dim(_ANT, "tool_use_key_order", CONDITIONAL,
        "the docs name unstable JSON key order as a cache breaker and JSON objects are unordered; NOT "
        "BUILT: measuring jitter needs request bodies, which no log holds (phase two)"),
    Dim("openai", "segment_order", NOT_FREE, "the rendered prefix must match in full (" + _OAI_DOC + ")"),
    Dim("openai", "tool_order", NOT_FREE,
        "the page says to preserve tool definitions, ordering and schemas (" + _OAI_DOC + ")"),
    Dim("openai", "prompt_cache_key", UNVERIFIED,
        "no effect on output per the page; routing hint before GPT-5.6, accounting only from GPT-5.6; "
        "documented for the Responses API, not verified on chat completions (" + _OAI_DOC + ")"),
    Dim("openai", "retention", UNVERIFIED,
        "prompt_cache_retention (earlier models) and prompt_cache_options.ttl (GPT-5.6+, writes 1.25x "
        "or 2.5x); wire not verified (" + _OAI_DOC + ")"),
    Dim("openai", "explicit_breakpoints", UNVERIFIED, "GPT-5.6+ only; wire not verified (" + _OAI_DOC + ")"),
    Dim("google", "implicit_caching", FREE,
        "automatic; nothing in the request to choose (" + _GEM_DOC + ")"),
    Dim("google", "explicit_cached_content", NOT_FREE,
        "a separate cache resource with a TTL and storage billing: new infrastructure, not built "
        "(" + _GEM_DOC + ")"),
    Dim("google", "tool_order", NOT_FREE,
        "reordering tools, JSON keys or files is said to break the cache (" + _GEM_DOC + ")"),
) + tuple(
    Dim(f, "all", UNVERIFIED, "this family's cache documentation was not read; identity template only")
    for f in ("xai", "deepseek", "qwen", "moonshot", "meta", "mistral", "microsoft")
)


def dim_state(family: str, dim: str) -> str:
    for d in DIMS:
        if d.family == family and d.dim == dim:
            return d.state
    return UNVERIFIED


# --------------------------------------------------------------------------- templates


@dataclass(frozen=True)
class Template:
    id: str
    family: str
    dims: tuple          # the DIMS it changes; each must be FREE or CONDITIONAL for its family
    gate: str            # "" | "slow_gap"
    summary: str


def _fallback(family: str) -> Template:
    return Template(FALLBACK, family, (), "", "send the request exactly as the client built it")


_ANT_TEMPLATES = (
    _fallback(_ANT),
    Template("ttl_1h_slow", _ANT, ("ttl",), "slow_gap",
             "retag the client's breakpoints to 1h when this session's last gap was at least "
             "%d s" % int(SLOW_GAP_S)),
    Template("ttl_1h", _ANT, ("ttl",), "", "retag the client's breakpoints to 1h on every call"),
)
_KNOWN = ("anthropic", "openai", "google", "xai", "deepseek", "qwen", "moonshot", "meta", "mistral",
          "microsoft")
TEMPLATES: dict = {f: (_ANT_TEMPLATES if f == _ANT else (_fallback(f),)) for f in _KNOWN}


def templates_for(family: Optional[str]) -> tuple:
    return TEMPLATES.get(family or "", (_fallback(family or "unknown"),))


def template_by_id(family: Optional[str], tid: str) -> Optional[Template]:
    for t in templates_for(family):
        if t.id == tid:
            return t
    return None


def template_is_verified(t: Template) -> bool:
    """A template may be applied only when every dimension it touches is free or conditional."""
    return all(dim_state(t.family, d) in (FREE, CONDITIONAL) for d in t.dims)


# --------------------------------------------------------------------------- the kill switch


def mode(headers: Any = None, env: Optional[Mapping[str, str]] = None) -> str:
    """'off' | 'shadow' | 'on'. Delegates to layer_kit once the name is registered there; until
    then it applies the same rules itself, so the kill switch works either way. Fail-closed."""
    try:
        if LAYER in lk.LAYERS:
            return lk.layer_mode(LAYER, headers, env)
        env = lk._default_env() if env is None else env
        if str(env.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in _TRUTHY:
            return "off"
        kill = lk.header(headers, lk.KILL_HEADER)
        if kill is not None:
            names = {p.strip().lower() for p in kill.split(",") if p.strip()}
            if names & {"all", "1", "true", "yes", LAYER}:
                return "off"
        raw = str(env.get(lk.ENV_PREFIX + LAYER.upper(), "off")).strip().lower()
        return raw if raw in lk.MODES else "off"
    except Exception:
        return "off"


# --------------------------------------------------------------------------- policy


@dataclass(frozen=True)
class Policy:
    min_calls: int = 300             # per arm, inside the window
    min_sessions: int = 20           # per arm; sessions are the unit, calls are not independent
    window_s: float = 14 * 86400.0
    z: float = 1.96
    margin: float = 0.01             # a challenger must beat control by this much of a fresh price
    explore_fraction: float = 0.0    # share of sessions explored; 0 = shadow-only
    salt: str = "packing-v1"

    @staticmethod
    def from_env(env: Optional[Mapping[str, str]] = None) -> "Policy":
        env = lk._default_env() if env is None else env
        base = Policy()

        def num(name: str, default: float, lo: float, hi: float) -> float:
            try:
                v = float(str(env.get(name, "")).strip())
            except (TypeError, ValueError):
                return default
            if v != v or v < lo or v > hi:
                return default
            return v

        return Policy(
            min_calls=int(num("CHEAPER_PACKING_MIN_CALLS", base.min_calls, 1, 10_000_000)),
            min_sessions=int(num("CHEAPER_PACKING_MIN_SESSIONS", base.min_sessions, 1, 1_000_000)),
            explore_fraction=min(MAX_EXPLORE, num("CHEAPER_PACKING_EXPLORE", 0.0, 0.0, 1.0)),
            salt=str(env.get("CHEAPER_PACKING_SALT") or base.salt)[:40])


def _bucket(session: str, family: str, salt: str) -> int:
    h = hashlib.blake2b(("%s|%s|%s" % (salt, family, session)).encode("utf-8", "replace"),
                        digest_size=4).digest()
    return int.from_bytes(h, "big") % 10_000


# --------------------------------------------------------------------------- body transforms


def _cc_ok(cc: Any) -> bool:
    return (isinstance(cc, dict) and cc.get("type") == "ephemeral"
            and set(cc) <= {"type", "ttl"} and cc.get("ttl") in (None, "5m", "1h"))


class _Walk:
    __slots__ = ("markers", "changed", "bad")

    def __init__(self) -> None:
        self.markers = self.changed = 0
        self.bad = False


def _retag_block(blk: Any, ttl: str, st: _Walk, depth: int = 0) -> Any:
    if not isinstance(blk, dict):
        return blk
    out = blk
    if "cache_control" in blk:
        st.markers += 1
        cc = blk["cache_control"]
        if not _cc_ok(cc):
            st.bad = True
        elif cc.get("ttl") != ttl:
            out = {**blk, "cache_control": {**cc, "ttl": ttl}}
            st.changed += 1
    c = blk.get("content")
    if depth < 3 and isinstance(c, list):
        new_c = [_retag_block(b, ttl, st, depth + 1) for b in c]
        if any(a is not b for a, b in zip(new_c, c)):
            out = {**out, "content": new_c}
    return out


def retag_ttl(body: dict, ttl: str = "1h") -> tuple:
    """`(new_body, info)`: every `cache_control` the client already set gets the same `ttl`.

    Uniform on purpose: the provider needs longer TTLs before shorter ones and returns a 400 when a
    top-level `ttl` differs from the last block's, and one value everywhere cannot trip either.
    Only the path to a changed block is copied; nothing else is touched, and no marker is added or
    removed. Returns `(None, info)` with a reason when it would do nothing or the shape is unknown.
    """
    st = _Walk()
    new = dict(body)
    if "cache_control" in body:
        st.markers += 1
        top = body["cache_control"]
        if not _cc_ok(top):
            st.bad = True
        elif top.get("ttl") != ttl:
            new["cache_control"] = {**top, "ttl": ttl}
            st.changed += 1
    for key in ("tools", "system"):
        v = body.get(key)
        if isinstance(v, list):
            nv = [_retag_block(b, ttl, st) for b in v]
            if any(a is not b for a, b in zip(nv, v)):
                new[key] = nv
    msgs = body.get("messages")
    if isinstance(msgs, list):
        nm = []
        for m in msgs:
            c = m.get("content") if isinstance(m, dict) else None
            if isinstance(c, list):
                nc = [_retag_block(b, ttl, st) for b in c]
                if any(a is not b for a, b in zip(nc, c)):
                    m = {**m, "content": nc}
            nm.append(m)
        if any(a is not b for a, b in zip(nm, msgs)):
            new["messages"] = nm
    info = {"markers": st.markers, "retagged": st.changed}
    if st.bad:
        return None, {**info, "reason": "unknown_cache_control"}
    if st.markers == 0:
        return None, {**info, "reason": "no_breakpoints"}
    if st.changed == 0:
        return None, {**info, "reason": "already_" + ttl}
    return new, {**info, "reason": "ok"}


def _has_1h_rate(model: Any) -> bool:
    """The catalog must PUBLISH a 1h write rate: `rates_for` falls back to the 5m rate otherwise,
    which would make 1h look free."""
    try:
        entry = pricing.resolve_model(str(model or ""))
        return bool(entry) and entry.get("cacheWrite1h") is not None and entry.get("cacheWrite") is not None
    except Exception:
        return False


def apply_template(body: Any, template: Template, *, gap_s: Optional[float] = None) -> tuple:
    """`(new_body_or_body, info)`. `info["reason"]` is "ok" only when the body changed."""
    if template.id == FALLBACK:
        return body, {"reason": "identity"}
    if not isinstance(body, dict) or not lk.is_anthropic_messages(body):
        return body, {"reason": "shape"}
    if pricing.detect_family(body.get("model")) != template.family:
        return body, {"reason": "family_mismatch"}      # `is_anthropic_messages` checks shape only
    if not template_is_verified(template):
        return body, {"reason": "unverified_dimension"}
    if template.gate == "slow_gap":
        if gap_s is None:
            return body, {"reason": "gate_closed", "gate": "no_gap"}
        if gap_s < SLOW_GAP_S:
            return body, {"reason": "gate_closed", "gate": "fast"}
    elif template.gate:
        return body, {"reason": "unknown_gate"}
    if not _has_1h_rate(body.get("model")):
        return body, {"reason": "no_1h_rate"}
    new, info = retag_ttl(body, "1h")
    info["gate"] = "open" if template.gate else ""
    return (new if new is not None else body), info


# --------------------------------------------------------------------------- cache status


def _int(v: Any) -> Optional[int]:
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def cache_status(usage: Any) -> str:
    """From provider-reported counts only. `hit` read and wrote nothing; `partial` read a prefix and
    wrote a tail (the normal shape of a growing conversation); `write` read nothing and wrote a
    prefix (cold); `none` neither (uncached, e.g. below the minimum); `unknown` when a count is
    missing, because unknown stays unknown."""
    if not isinstance(usage, Mapping):
        return "unknown"
    cr, w5, w1 = (_int(usage.get(k)) for k in ("cache_read", "cache_create_5m", "cache_create_1h"))
    if cr is None or w5 is None or w1 is None:
        return "unknown"
    w = w5 + w1
    if cr > 0:
        return "hit" if w == 0 else "partial"
    return "write" if w > 0 else "none"


# --------------------------------------------------------------------------- pricing helpers


def _day(ts: float) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(ts))


def _rates(model: Any, tin: float, ts: Optional[float] = None, speed: Any = None, svc: Any = None):
    try:
        entry = pricing.resolve_model(str(model or ""), _day(ts) if ts else None)
        return pricing.rates_for(entry, input_tokens=tin, speed=speed or None,
                                 service_tier=svc or None) if entry else None
    except Exception:
        return None


def input_cost(rates: Mapping, in_fresh: float, read: float, w5: float, w1: float) -> float:
    """Dollars for the input side of one call at the given rates."""
    return (in_fresh * rates["in"] + read * rates["cacheRead"] + w5 * rates["cacheWrite"]
            + w1 * rates["cacheWrite1h"]) / 1e6


# --------------------------------------------------------------------------- the counterfactual


@dataclass
class Obs:
    """One call's provider-reported usage, for the simulator and the replay."""
    ts: float
    model: str
    in_fresh: int
    cache_read: int
    write_5m: int
    write_1h: int
    out: int = 0
    speed: Any = None
    svc: Any = None

    @property
    def extent(self) -> int:
        """Tokens the breakpoint covers: what was read plus what was written."""
        return self.cache_read + self.write_5m + self.write_1h

    @property
    def tag(self) -> str:
        return "1h" if self.write_1h > self.write_5m else "5m"


class EntrySim:
    """Prefix-cache residency of ONE conversation stream under one TTL policy. An ESTIMATOR.

    A write creates an entry covering the prefix up to the breakpoint, alive for its TTL from the
    last time it was written or read. A call reads the longest alive entry that is no longer than
    its own prefix and restarts that entry's lifetime (the docs: a read restarts the lifetime of
    the entry read, whatever TTL the new request sets). Assumes the prompt grows by appending and
    that the breakpoint sits at the same extent under every policy; both are assumptions, and the
    replay's calibration compares this model with what the provider reported.
    """

    __slots__ = ("entries", "started")
    KEEP = 8

    def __init__(self) -> None:
        self.entries: list = []          # [extent, ttl_s, touched_at]
        self.started = False             # True once the stream's first call has been taken as reported

    def step(self, ts: float, extent: int, tag: str) -> tuple:
        alive = [e for e in self.entries if ts - e[2] <= e[1]]
        fit = [e for e in alive if e[0] <= extent]
        read = 0
        if fit:
            best = max(fit, key=lambda e: e[0])
            read = best[0]
            best[2] = ts
        written = max(0, extent - read)
        if written > 0:
            alive.append([extent, TTL_1H_S if tag == "1h" else TTL_5M_S, ts])
        alive.sort(key=lambda e: -e[2])
        self.entries = alive[: self.KEEP]
        return read, written

    def seed(self, ts: float, extent: int, tag: str) -> None:
        """Start a stream mid-history: its first call found `extent` already cached."""
        if extent > 0:
            self.entries = [[extent, TTL_1H_S if tag == "1h" else TTL_5M_S, ts]]


def _template_tag(template_id: str, obs: Obs, gap_s: Optional[float]) -> str:
    if template_id == "ttl_1h":
        return "1h"
    if template_id == "ttl_1h_slow":
        return "1h" if (gap_s is not None and gap_s >= SLOW_GAP_S) else obs.tag
    return obs.tag


def _step(sim: EntrySim, c: Obs, template_id: str, gap_s: Optional[float]) -> tuple:
    """One call under `template_id`: `(read, write_5m, write_1h)`. The first call of a stream is not
    simulated, because the provider already said what it read, so it is taken as reported and only
    the TTL its writes carry follows the template (the 1h premium is paid from the first write)."""
    tag = _template_tag(template_id, c, gap_s)
    if not sim.started:
        sim.started = True
        sim.seed(c.ts, c.cache_read, c.tag)            # what was already cached when the stream began
        written = c.write_5m + c.write_1h
        if written > 0:
            sim.entries.append([c.extent, TTL_1H_S if tag == "1h" else TTL_5M_S, c.ts])
        if template_id == FALLBACK:
            return c.cache_read, c.write_5m, c.write_1h
        return c.cache_read, (written if tag == "5m" else 0), (written if tag == "1h" else 0)
    read, written = sim.step(c.ts, c.extent, tag)
    return read, (written if tag == "5m" else 0), (written if tag == "1h" else 0)


def simulate(calls: list, template_id: str) -> list:
    """Per call `(read, write_5m, write_1h)` for one stream (sorted by ts, one model and one
    prefix lineage) under `template_id`. Every policy starts from what the provider reported for the
    first call, so they differ only by what each would have done from then on."""
    sim = EntrySim()
    out: list = []
    prev_ts: Optional[float] = None
    for c in calls:
        gap = None if prev_ts is None else c.ts - prev_ts
        prev_ts = c.ts
        out.append(_step(sim, c, template_id, gap))
    return out


def price_call(c: Obs, read: int, w5: int, w1: int) -> Optional[float]:
    """Input-side dollars of one call under the given split; None when the model has no price."""
    r = _rates(c.model, c.in_fresh + c.extent, c.ts, c.speed, c.svc)
    return None if r is None else input_cost(r, c.in_fresh, read, w5, w1)


# --------------------------------------------------------------------------- the window


@dataclass(frozen=True)
class Outcome:
    """One call's result under the template that was sent (observed) or simulated (estimated)."""
    family: str
    template: str
    session: str
    ts: float
    model: str
    in_fresh: int
    cache_read: int
    write_5m: int
    write_1h: int
    basis: str = "observed"          # observed | estimated
    speed: Any = None
    svc: Any = None


@dataclass(frozen=True)
class ArmStats:
    calls: int
    sessions: int
    mean: Optional[float]            # mean over sessions of (input cost / cost if all input were fresh)
    se: Optional[float]
    hit_rate: Optional[float]        # cache_read / total input tokens, token-weighted
    tokens: int = 0


class Window:
    """Bounded rolling window of outcomes. The unit is the SESSION (calls inside one session are not
    independent), the metric is the effective input price ratio (EIPR): what the call's input cost,
    divided by what the same tokens would cost all fresh at the model's own input rate. Lower is
    better, 1.0 is no caching, and a write premium pushes it above what a read-only call shows."""

    def __init__(self, max_sessions: int = MAX_SESSIONS) -> None:
        self.max_sessions = max_sessions
        self._arms: dict = {}
        self._lock = threading.Lock()
        self.unpriced = 0

    @staticmethod
    def session_key(session: str) -> str:
        return hashlib.blake2b(str(session).encode("utf-8", "replace"), digest_size=8).hexdigest()

    def add(self, o: Outcome) -> bool:
        tin = o.in_fresh + o.cache_read + o.write_5m + o.write_1h
        r = _rates(o.model, tin, o.ts, o.speed, o.svc)
        if r is None or tin <= 0 or not r["in"]:
            self.unpriced += 1
            return False
        cost = input_cost(r, o.in_fresh, o.cache_read, o.write_5m, o.write_1h)
        fresh = tin * r["in"] / 1e6
        key = (o.family, o.template, o.basis)
        sk = self.session_key(o.session)
        with self._lock:
            od = self._arms.setdefault(key, OrderedDict())
            v = od.get(sk)
            if v is None:
                v = od[sk] = [0, 0, 0.0, 0.0, 0, o.ts]
            v[0] += 1
            v[1] += tin
            v[2] += cost
            v[3] += fresh
            v[4] += o.cache_read
            v[5] = max(v[5], o.ts)
            od.move_to_end(sk)
            while len(od) > self.max_sessions:
                od.popitem(last=False)
        return True

    def arm(self, family: str, template: str, now: float, window_s: float,
            basis: str = "observed") -> ArmStats:
        with self._lock:
            od = self._arms.get((family, template, basis))
            rows = [list(v) for v in od.values() if v[5] >= now - window_s and v[3] > 0] if od else []
        n = len(rows)
        if n == 0:
            return ArmStats(0, 0, None, None, None, 0)
        ratios = [v[2] / v[3] for v in rows]
        mean = sum(ratios) / n
        se = None
        if n > 1:
            se = math.sqrt(sum((x - mean) ** 2 for x in ratios) / (n - 1) / n)
        tin = sum(v[1] for v in rows)
        return ArmStats(sum(v[0] for v in rows), n, mean, se,
                        (sum(v[4] for v in rows) / tin) if tin else None, tin)


def compare(ctrl: ArmStats, chal: ArmStats, policy: Policy) -> dict:
    """`kind` is thin | better | worse | no_difference. `diff` > 0 means the challenger is cheaper."""
    base = {"ctrl_sessions": ctrl.sessions, "ctrl_calls": ctrl.calls,
            "chal_sessions": chal.sessions, "chal_calls": chal.calls}
    if (min(ctrl.sessions, chal.sessions) < policy.min_sessions
            or min(ctrl.calls, chal.calls) < policy.min_calls
            or ctrl.mean is None or chal.mean is None or ctrl.se is None or chal.se is None):
        return {**base, "kind": "thin", "diff": None, "ci": None}
    diff = ctrl.mean - chal.mean
    half = policy.z * math.sqrt(ctrl.se ** 2 + chal.se ** 2)
    lo, hi = diff - half, diff + half
    kind = "better" if lo > policy.margin else "worse" if hi < -policy.margin else "no_difference"
    return {**base, "kind": kind, "diff": round(diff, 6), "ci": [round(lo, 6), round(hi, 6)]}


# --------------------------------------------------------------------------- the selector


@dataclass(frozen=True)
class Selection:
    template: str
    policy: str          # fallback | control | exploit | explore
    reason: str
    detail: dict = field(default_factory=dict)


def _challengers(family: str) -> list:
    return [t for t in templates_for(family) if t.id != FALLBACK and template_is_verified(t)]


def select(window: Window, family: Optional[str], policy: Policy, now: float,
           session: str = "") -> Selection:
    """The template to send. Reads OBSERVED outcomes only: an estimate can never change a request."""
    fam = family or "unknown"
    chal = _challengers(fam)
    if not chal:
        return Selection(FALLBACK, "fallback", "single_template", {})
    ctrl = window.arm(fam, FALLBACK, now, policy.window_s, "observed")
    verdicts: dict = {}
    for t in chal:
        verdicts[t.id] = compare(ctrl, window.arm(fam, t.id, now, policy.window_s, "observed"), policy)
    better = [(v["diff"], tid) for tid, v in verdicts.items() if v["kind"] == "better"]
    if better:
        tid = max(better)[1]
        return Selection(tid, "exploit", "observed_better", {"verdict": verdicts[tid], "all": verdicts})
    live = [t for t in chal if verdicts[t.id]["kind"] != "worse"]
    if policy.explore_fraction > 0 and live and session:
        target = min(live, key=lambda t: verdicts[t.id]["chal_sessions"])
        if _bucket(session, fam, policy.salt) < int(policy.explore_fraction * 10_000):
            return Selection(target.id, "explore", "bounded_exploration",
                             {"verdict": verdicts[target.id], "all": verdicts})
    kinds = {v["kind"] for v in verdicts.values()}
    reason = ("thin_metrics" if "thin" in kinds else
              "challengers_worse" if kinds == {"worse"} else "no_better_template")
    first = verdicts[chal[0].id]
    return Selection(FALLBACK, "fallback" if reason == "thin_metrics" else "control", reason,
                     {"verdict": first, "all": verdicts})


@dataclass(frozen=True)
class Recommendation:
    template: str
    reason: str
    basis: str
    detail: dict


def recommend(window: Window, family: Optional[str], policy: Policy, now: float) -> Recommendation:
    """What the ESTIMATED outcomes favour. Report only: never an instruction to change a request."""
    fam = family or "unknown"
    chal = _challengers(fam)
    if not chal:
        return Recommendation(FALLBACK, "single_template", "estimated", {})
    ctrl = window.arm(fam, FALLBACK, now, policy.window_s, "estimated")
    verdicts = {t.id: compare(ctrl, window.arm(fam, t.id, now, policy.window_s, "estimated"), policy)
                for t in chal}
    better = [(v["diff"], tid) for tid, v in verdicts.items() if v["kind"] == "better"]
    if better:
        tid = max(better)[1]
        return Recommendation(tid, "estimated_better", "estimated", {"verdicts": verdicts})
    kinds = {v["kind"] for v in verdicts.values()}
    return Recommendation(FALLBACK, "thin_metrics" if "thin" in kinds else "no_better_template",
                          "estimated", {"verdicts": verdicts})


# --------------------------------------------------------------------------- the layer


class _Clock:
    """Bounded per-session memory of the last call's time, to know the gap."""

    def __init__(self, cap: int = MAX_SESSIONS) -> None:
        self.cap = cap
        self._d: OrderedDict = OrderedDict()
        self._lock = threading.Lock()

    def touch(self, session: str, now: float) -> Optional[float]:
        with self._lock:
            prev = self._d.get(session)
            self._d[session] = now
            self._d.move_to_end(session)
            while len(self._d) > self.cap:
                self._d.popitem(last=False)
        return None if prev is None else max(0.0, now - prev)


@dataclass
class PackCtx:
    mode: str
    template: str            # the template ASSIGNED to this session's request (intent to treat)
    would: str               # the template that `on` would have sent (FALLBACK when none)
    applied: bool
    session: str
    family: str
    model: str
    reason: str
    gap: Optional[float] = None


class PackingLayer:
    """`pre_forward(body, ...)` returns `(body, ctx)`; `post_usage(ctx, usage, sink=...)` follows
    the response. Same shape as hoist and delta, so a seam can call it the same way."""

    def __init__(self, window: Optional[Window] = None, policy: Optional[Policy] = None) -> None:
        self.window = window or Window()
        self.policy = policy
        self.clock = _Clock()
        self._sims: OrderedDict = OrderedDict()
        self._lock = threading.Lock()

    def _sim(self, session: str, tid: str) -> EntrySim:
        with self._lock:
            k = (session, tid)
            s = self._sims.get(k)
            if s is None:
                s = self._sims[k] = EntrySim()
            self._sims.move_to_end(k)
            while len(self._sims) > 4 * MAX_SESSIONS:
                self._sims.popitem(last=False)
            return s

    def pre_forward(self, body: Any, *, headers: Any = None, session: str = "", sink: Any = None,
                    env: Optional[Mapping[str, str]] = None, now: Optional[float] = None,
                    family: Optional[str] = None) -> tuple:
        m = mode(headers, env)
        if m == "off":
            return body, None
        now = time.time() if now is None else now
        new_body, info, ctx = body, {"reason": "ineligible"}, None
        with lk.timed() as t:
            try:
                model = str(body.get("model") or "") if isinstance(body, dict) else ""
                fam = family or pricing.detect_family(model) or "unknown"
                policy = self.policy or Policy.from_env(env)
                gap = self.clock.touch(session, now) if session else None
                sel = select(self.window, fam, policy, now, session)
                tmpl = template_by_id(fam, sel.template) or _fallback(fam)
                out, info = apply_template(body, tmpl, gap_s=gap)
                if m == "on" and info["reason"] == "ok":
                    new_body = out
                v = sel.detail.get("verdict") or {}
                info = {**info, "family": fam, "model": model, "template": sel.template,
                        "policy": sel.policy, "selector_reason": sel.reason,
                        "gate": info.get("gate", ""), "gap_s": None if gap is None else round(gap, 1),
                        "ctrl_sessions": v.get("ctrl_sessions"), "ctrl_calls": v.get("ctrl_calls"),
                        "chal_sessions": v.get("chal_sessions"), "chal_calls": v.get("chal_calls"),
                        "verdict": v.get("kind")}
                would = sel.template if info["reason"] == "ok" else FALLBACK
                ctx = PackCtx(m, sel.template, would, new_body is not body, session, fam, model,
                              info["reason"], gap)
            except Exception as exc:         # a layer fault never reaches the request
                new_body, info = body, {"reason": "error:" + type(exc).__name__}
                ctx = None
        applied = new_body is not body
        reason = info.get("reason", "ineligible")
        action = ("apply" if applied else "shadow" if (m == "shadow" and reason == "ok")
                  else "skip:" + str(reason))
        detail = {k: info.get(k) for k in DECISION_FIELDS}
        lk.emit(sink, lk.LayerEvent(LAYER, m, action, applied, session=session, reason=str(reason),
                                    overhead_ms=t.ms, detail=detail))
        return new_body, ctx

    def post_usage(self, ctx: Optional[PackCtx], usage: Any, *, sink: Any = None,
                   now: Optional[float] = None) -> None:
        if ctx is None or not isinstance(usage, Mapping):
            return
        now = time.time() if now is None else now
        try:
            status = cache_status(usage)
            cr, w5, w1, inn = (_int(usage.get(k)) for k in
                               ("cache_read", "cache_create_5m", "cache_create_1h", "input_tokens"))
            known = None not in (cr, w5, w1, inn)
            observed = {"cache_read": cr, "cache_create_5m": w5, "cache_create_1h": w1,
                        "input_tokens": inn}
            est_tok, est_usd, shadow = None, None, {}
            if known:
                # Intent to treat: the outcome belongs to the template assigned to the request.
                # In shadow nothing was changed, so it belongs to the control arm.
                arm_t = ctx.template if ctx.mode == "on" else FALLBACK
                self.window.add(Outcome(ctx.family, arm_t, ctx.session, now, ctx.model, inn, cr,
                                        w5, w1, "observed"))
                if ctx.family == "anthropic":
                    shadow = self._shadow(ctx, now, inn, cr, w5, w1)
                    if ctx.would != FALLBACK:
                        est_tok, est_usd = shadow.get(ctx.would, (None, None))
            lk.emit(sink, lk.LayerEvent(
                LAYER, ctx.mode, "observe", ctx.applied, session=ctx.session, reason="usage",
                observed=observed, est_tokens_avoided=est_tok,
                est_basis=EST_BASIS if est_tok is not None else None,
                detail={"family": ctx.family, "model": ctx.model, "template": ctx.template,
                        "cache_status": status, "est_dollars_avoided": est_usd,
                        "shadow_estimates": {t: {"tokens": v[0], "usd": v[1]} for t, v in shadow.items()},
                        "shadow_basis": EST_BASIS if shadow else None}))
        except Exception:
            return

    def _shadow(self, ctx: PackCtx, now: float, inn: int, cr: int, w5: int, w1: int) -> dict:
        """What each challenger would have saved against as_sent on THIS call, whatever the selector
        chose: `{template: (tokens, dollars)}`, positive = cheaper. It also feeds the ESTIMATED
        outcomes into the window, which is how `recommendation()` gets data with no history of
        the other layouts. An estimate from the per-session simulators, never a measurement."""
        c = Obs(now, ctx.model, inn, cr, w5, w1)
        rates = _rates(ctx.model, inn + c.extent, now)
        if not rates or not rates["in"]:
            return {}
        base = _step(self._sim(ctx.session, FALLBACK), c, FALLBACK, ctx.gap)
        a = price_call(c, *base)
        if a is None:
            return {}
        self.window.add(Outcome(ctx.family, FALLBACK, ctx.session, now, ctx.model, inn, *base,
                                "estimated"))
        out: dict = {}
        for t in _challengers(ctx.family):
            split = _step(self._sim(ctx.session, t.id), c, t.id, ctx.gap)
            b = price_call(c, *split)
            if b is None:
                continue
            self.window.add(Outcome(ctx.family, t.id, ctx.session, now, ctx.model, inn, *split,
                                    "estimated"))
            out[t.id] = (int(round((a - b) * 1e6 / rates["in"])), round(a - b, 8))
        return out

    def recommendation(self, family: Optional[str], now: Optional[float] = None) -> Recommendation:
        """What the estimated outcomes favour, for a report. Never an instruction."""
        return recommend(self.window, family, self.policy or Policy.from_env(),
                         time.time() if now is None else now)


_DEFAULT: Optional[PackingLayer] = None


def default() -> PackingLayer:
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = PackingLayer()
    return _DEFAULT


def pre_forward(body: Any, **kw: Any) -> tuple:
    return default().pre_forward(body, **kw)


def post_usage(ctx: Optional[PackCtx], usage: Any, **kw: Any) -> None:
    default().post_usage(ctx, usage, **kw)
