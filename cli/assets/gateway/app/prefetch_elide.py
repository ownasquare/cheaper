"""Layer: usage-rate tracking for predictive tool-result prefetch elision (intern set, spec section 6).
PHASE TWO. A PURE LIBRARY: off by default, no caller, no call, no store, no wiring.

WHAT THE SPEC ASKED FOR, AND WHAT THE WIRE ALLOWS
-------------------------------------------------
The spec asked for a per-tool, per-session record of whether the model used the last prefetched result,
and for skipping the next prefetch of a tool whose recent usage rate is under a threshold, "advisory to the
existing prefetch logic", never for a tool the user asked to prefetch. Three facts decide the design (all in
docs/infra-savings/2026-12-21-intern-set-prefetch-elide.md, with file and line):

  * Nothing in the gateway prefetches a tool result. `prefetch.py` predicts a task CLASS and never performs a
    call; the harness runs the tools. So the ceiling at the gateway is zero by construction, and this module
    is the instrument a future caller would use, not a saving.
  * "Used" is not observable from the wire. A model that read a result and said nothing about it looks exactly
    like one that ignored it. So `record` takes `used` as an INPUT (True, False, or None for "cannot tell")
    and claims nothing about how the caller derived it. None is dropped, never coerced to False.
  * Skipping a prefetch starves its own signal: a skipped prefetch yields no further event, so a tool under the
    threshold could never recover. The tracker therefore lets every `probe_every`-th would-be skip through as a
    probe, and counts a model that fetches a skipped tool itself as a use (`record_demand`).

THE DEFAULTS ARE MINE, NOT THE SPEC'S
-------------------------------------
The spec gives no threshold, window or evidence floor. THRESHOLD 0.30 mirrors the 70 % miss limit of
`prefetch.PrefetchTracker`; WINDOW 10, MIN_EVENTS 5 and PROBE_EVERY 5 are placeholders. None is validated on
traffic, none can be, and the break-even use rate depends on the result size (`breakeven_use_rate`): pass it as
`threshold=` rather than trusting the constant.

NO TOOL NAME IS STORED OR EMITTED
---------------------------------
Keys are per-process salted digests of the session and tool strings. An event, a counter or a repr carries a
digest, a rate and counts, never a name. Emitting a cleartext tool name needs the owner's word (see the doc).

KILL SWITCHES. `mode` is an argument ("off", "shadow", "on"; anything else is "off"). `resolve_mode` applies the
three switches (CHEAPER_LAYER_PREFETCH_ELIDE, CHEAPER_LAYERS_DISABLE, header x-cheaper-layers-off) the way
`layer_kit.layer_mode` does, because the name is not yet in `layer_kit.LAYERS` (registration belongs to the
wiring change). `shadow` never returns a skip.
"""

from __future__ import annotations

import hashlib
import math
import os
import threading
from collections import OrderedDict, deque
from dataclasses import dataclass
from typing import Any, Mapping, Optional

import layer_kit as lk

LAYER = "prefetch_elide"
MODES = ("shadow", "on")                # "off" is every other value
THRESHOLD = 0.30                        # below this usage rate the next prefetch is skipped (mine)
WINDOW = 10                             # most recent known outcomes per (session, tool) (mine)
MIN_EVENTS = 5                          # fewer known outcomes than this: no opinion (mine)
PROBE_EVERY = 5                         # every 5th would-be skip is a fetch; 0 disables probing (mine)
MAX_SESSIONS = 512                      # least recently used session is dropped past this
MAX_TOOLS = 64                          # per session, least recently used tool dropped past this
MAX_ID_CHARS = 512                      # a longer session or tool string is ineligible, never hashed


@dataclass(frozen=True)
class Advice:
    """The answer to one `advise`. Carries digests and numbers only, never a name."""
    action: str                         # "fetch" or "skip"; "skip" only in mode "on"
    reason: str
    rate: Optional[float] = None        # usage rate over the known outcomes in the window
    n: int = 0                          # known outcomes in the window
    would_skip: bool = False            # True in "shadow" for what "on" would have skipped
    probe: bool = False                 # True when a would-be skip was let through as a probe
    tool_id: str = ""                   # salted digest, 12 hex characters
    session_id: str = ""


def resolve_mode(headers: Any = None, env: Optional[Mapping[str, str]] = None) -> str:
    """The mode for one request: "off", "shadow" or "on". Fail-closed, and the same three switches as
    `layer_kit.layer_mode` (a test pins them against it), minus its registry check."""
    env = os.environ if env is None else env
    if str(env.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in lk._TRUTHY:
        return "off"
    kill = lk.header(headers, lk.KILL_HEADER)
    if kill is not None:
        names = {p.strip().lower() for p in kill.split(",") if p.strip()}
        if names & {"all", "1", "true", "yes", LAYER}:
            return "off"
    raw = str(env.get(lk.ENV_PREFIX + LAYER.upper(), "off")).strip().lower()
    return raw if raw in lk.MODES else "off"


def _num(x: Any) -> Optional[float]:
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or x < 0:
        return None
    return float(x)


def breakeven_use_rate(result_tokens: Any, prefix_tokens: Any, remaining_turns: Any,
                       out_tokens: Any = 100, *, write_rate: float = 1.25, read_rate: float = 0.1,
                       out_ratio: float = 5.0) -> Optional[float]:
    """The usage rate above which prefetching a result pays: p* = W / (W + B). ARITHMETIC, not a measurement.

    W, the waste if the result goes unused, is the result written to the cache once and read on every later
    turn: result * (write_rate + read_rate * remaining_turns). B, what a use avoids, is the round trip the
    model would otherwise make: read_rate * prefix + out_tokens * out_ratio (the tool_use it would emit, at
    `out_ratio` times an input token's price). A used result enters the context either way, so it cancels.
    None for a bad input. It ignores latency, which is the real benefit of a prefetch and is not a token."""
    r, p, t, o = _num(result_tokens), _num(prefix_tokens), _num(remaining_turns), _num(out_tokens)
    if None in (r, p, t, o):
        return None
    waste = r * (write_rate + read_rate * t)
    gain = read_rate * p + o * out_ratio
    return waste / (waste + gain) if waste + gain > 0 else None


class _Key:
    """The state of one (session, tool): a window of known outcomes and two counters."""
    __slots__ = ("win", "since", "skipped")

    def __init__(self, window: int) -> None:
        self.win: deque = deque(maxlen=window)
        self.since = 0                  # would-be skips since the last recorded outcome
        self.skipped = False            # the last advice was a live skip (so a demand is regret)


def _clamp(x: Any, lo: float, hi: float, default: float) -> float:
    v = _num(x)
    return default if v is None else min(hi, max(lo, v))


class UsageTracker:
    """Per (session, tool) usage rate over a window of known outcomes, and the advice built on it.

    NOT latching: a tool under the threshold is skipped, and recovers when probes or demand show use again.
    (`prefetch.PrefetchTracker` and `pre_inject.OnTracker` latch an error rate; this gates a usage rate, and a
    latch would starve: a skipped prefetch yields no event, so nothing could ever lift it.) In memory only."""

    def __init__(self, *, threshold: Any = THRESHOLD, window: Any = WINDOW, min_events: Any = MIN_EVENTS,
                 probe_every: Any = PROBE_EVERY, max_sessions: Any = MAX_SESSIONS,
                 max_tools: Any = MAX_TOOLS, salt: Optional[bytes] = None) -> None:
        self.threshold = _clamp(threshold, 0.0, 1.0, THRESHOLD)
        self.window = int(_clamp(window, 1, 1000, WINDOW))
        self.min_events = int(_clamp(min_events, 1, self.window, MIN_EVENTS))
        self.probe_every = int(_clamp(probe_every, 0, 1000, PROBE_EVERY))
        self.max_sessions = int(_clamp(max_sessions, 1, 100000, MAX_SESSIONS))
        self.max_tools = int(_clamp(max_tools, 1, 10000, MAX_TOOLS))
        self._salt = salt if isinstance(salt, bytes) and salt else os.urandom(8)
        self._sessions: "OrderedDict[str, OrderedDict[str, _Key]]" = OrderedDict()
        self._counts: dict = {}
        self._lock = threading.RLock()      # _bump runs inside locked sections

    def _h(self, s: str) -> str:
        return hashlib.blake2b(s.encode("utf-8", "replace"), key=self._salt, digest_size=6).hexdigest()

    def _bump(self, name: str, n: int = 1) -> None:
        with self._lock:
            self._counts[name] = self._counts.get(name, 0) + n

    def _slot(self, session: Any, tool: Any, create: bool) -> tuple:
        """(_Key or None, tool digest, session digest). The caller holds the lock. ("", "") is ineligible."""
        ok = all(isinstance(s, str) and 0 < len(s) <= MAX_ID_CHARS for s in (session, tool))
        if not ok:
            return None, "", ""
        sd, td = self._h(session), self._h(tool)
        tools = self._sessions.get(sd)
        if tools is None:
            if not create:
                return None, td, sd
            tools = self._sessions[sd] = OrderedDict()
            while len(self._sessions) > self.max_sessions:
                self._sessions.popitem(last=False)
        else:
            self._sessions.move_to_end(sd)
        key = tools.get(td)
        if key is None:
            if not create:
                return None, td, sd
            key = tools[td] = _Key(self.window)
            while len(tools) > self.max_tools:
                tools.popitem(last=False)
        else:
            tools.move_to_end(td)
        return key, td, sd

    def record(self, session: Any, tool: Any, used: Any) -> bool:
        """One outcome for a prefetched result. True when it entered the window. `used` is True, False, or None
        for "cannot tell", which is dropped and never read as False; anything else is rejected and counted."""
        try:
            if used is None:
                self._bump("record.unknown")
                return False
            if not isinstance(used, bool):
                self._bump("record.rejected")
                return False
            with self._lock:
                key, _, _ = self._slot(session, tool, True)
                if key is None:
                    self._bump("record.ineligible")
                    return False
                key.win.append(used)
                key.since = 0
                key.skipped = False
            self._bump("record.used" if used else "record.unused")
            return True
        except Exception:
            self._bump("error")
            return False

    def record_demand(self, session: Any, tool: Any) -> bool:
        """The model fetched, on its own, a tool this tracker told the caller to skip: regret, and a use. True
        only when a live skip was pending for that (session, tool); otherwise counted as unmatched."""
        try:
            with self._lock:
                key, _, _ = self._slot(session, tool, False)
                if key is None or not key.skipped:
                    self._bump("demand.unmatched")
                    return False
                key.win.append(True)
                key.since = 0
                key.skipped = False
            self._bump("demand.regret")
            return True
        except Exception:
            self._bump("error")
            return False

    def stats(self) -> dict:
        """Aggregate counts only: no session, no tool, no digest."""
        with self._lock:
            return {"sessions": len(self._sessions),
                    "keys": sum(len(t) for t in self._sessions.values()), "counts": dict(self._counts)}

    def reset(self) -> None:
        with self._lock:
            self._sessions.clear()
            self._counts.clear()

    def _advise(self, session: Any, tool: Any, mode: str, explicit: bool, threshold: Any) -> Advice:
        with self._lock:
            key, td, sd = self._slot(session, tool, False)
            if explicit:                    # the spec's guard: never for a tool the user asked to prefetch
                return Advice("fetch", "explicit_request", tool_id=td, session_id=sd)
            if not td:
                return Advice("fetch", "ineligible")
            thr = self.threshold if threshold is None else _clamp(threshold, 0.0, 1.0, self.threshold)
            n = len(key.win) if key is not None else 0
            if n < self.min_events:
                return Advice("fetch", "insufficient_evidence", n=n, tool_id=td, session_id=sd)
            rate = sum(key.win) / n
            if rate >= thr:                 # "falls below": a rate exactly at the threshold still fetches
                key.since, key.skipped = 0, False
                return Advice("fetch", "usage_ok", rate=rate, n=n, tool_id=td, session_id=sd)
            key.since += 1
            if self.probe_every and key.since % self.probe_every == 0:
                key.skipped = False         # a probe is a real fetch: it yields the evidence a skip cannot
                return Advice("fetch", "probe", rate=rate, n=n, probe=True, tool_id=td, session_id=sd)
            key.skipped = mode == "on"
            return Advice("skip" if mode == "on" else "fetch", "below_threshold", rate=rate, n=n,
                          would_skip=True, tool_id=td, session_id=sd)

    def advise(self, session: Any, tool: Any, *, mode: Any = "off", explicit: Any = False,
               threshold: Any = None, result_tokens: Any = None, sink: Any = None) -> Advice:
        """Should the next prefetch of `tool` in `session` be skipped? ADVISORY: nothing here calls, edits or
        stores a request. "off" (any mode but shadow or on) does no work and keeps no state. "shadow" never
        returns "skip"; it flags `would_skip`. `threshold` overrides the constant (pass `breakeven_use_rate`).
        `result_tokens` only fills a hypothetical gross figure in the event, never a claimed saving."""
        if mode not in MODES:
            return Advice("fetch", "off")
        with lk.timed() as t:
            try:
                adv = self._advise(session, tool, mode, bool(explicit), threshold)
            except Exception as exc:        # a fault must never reach the caller
                self._bump("error")
                adv = Advice("fetch", "error:" + type(exc).__name__)
        self._bump("advice." + adv.reason)
        if sink is not None:
            hyp = result_tokens if isinstance(result_tokens, int) and not isinstance(result_tokens, bool) \
                and result_tokens >= 0 and (adv.would_skip or adv.action == "skip") else None
            lk.emit(sink, lk.LayerEvent(
                LAYER, mode, adv.action, False, session=adv.session_id, reason=adv.reason,
                overhead_ms=t.ms, detail={"tool": adv.tool_id, "rate": adv.rate, "n": adv.n,
                                          "would_skip": adv.would_skip, "probe": adv.probe,
                                          "hyp_gross_tokens": hyp}))
        return adv
