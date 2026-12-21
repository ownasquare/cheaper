"""Layer `request_collapse` (fourth-wave 5): identical in-flight requests served one result. LIBRARY + SHADOW.

NOT WIRED: serving one upstream response to two callers needs a seam in the forwarding path of `app.py` (a lead
request registers, a follower awaits the lead's stream and gets its bytes, a lead failure falls back to the
follower's own call). `app.py` belongs to the decide-path owner (board hard rule 1), so this module ships the
tested decision library and a shadow recorder only. `pre_forward` returns the caller's body unchanged.

Spec: identical requests (same normalized fingerprint) arriving within 500 ms are served the first one's result;
never for non-idempotent or latency-sensitive requests; never delays the first.

DECISION LIBRARY (pure; time is a PARAMETER, the clock is read only by `pre_forward`)
  fingerprint(body)             digest of the body with `metadata` removed, keys sorted
  eligible(body, headers)       (ok, reason): refuses a latency-sensitive header (`x-cheaper-latency-sensitive`,
                                `x-cheaper-no-collapse`), `service_tier` priority, and a body with no messages
  Collapser(window_ms=500)      `begin(fp, now_ms)` -> ("lead", n) when no live lead exists, or ("join", n) when a
                                lead for the same fingerprint began no more than window_ms ago and has not
                                finished; `finish(fp, n)` ends a lead. The lead is never delayed: `begin` returns
                                at once and holds no wait.
Shadow: `pre_forward` has no completion hook, so it treats a lead as live for the window and records the join it
WOULD have made; a real wiring calls `finish`.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Optional

import layer_kit as lk
import tool_layer_core as core

LAYER = "request_collapse"
WINDOW_MS = 500            # the owner's window


def fingerprint(body: dict) -> str:
    b = {k: v for k, v in body.items() if k != "metadata"}
    return core.digest(core.canon(b) or "", 16)


def eligible(body: Any, headers: Any = None) -> tuple:
    if not isinstance(body, dict) or not body.get("messages"):
        return False, "no_messages"
    for h in ("x-cheaper-latency-sensitive", "x-cheaper-no-collapse"):
        if lk.header(headers, h):
            return False, "latency_sensitive"
    if body.get("service_tier") == "priority":
        return False, "latency_sensitive"
    return True, "ok"


class Collapser:
    def __init__(self, window_ms: float = WINDOW_MS, max_live: int = 256) -> None:
        self.window_ms, self.max_live = window_ms, max_live
        self._lock = threading.Lock()
        self._live: dict = {}          # fp -> (start ms, lead number)
        self._n = 0

    def begin(self, fp: str, now_ms: float) -> tuple:
        """("join", n) when a lead for `fp` began within the window, else a new ("lead", n)."""
        with self._lock:
            cur = self._live.get(fp)
            if cur is not None and 0 <= now_ms - cur[0] <= self.window_ms:
                return "join", cur[1]
            self._n += 1
            self._live[fp] = (now_ms, self._n)
            for k in [k for k, v in self._live.items() if now_ms - v[0] > self.window_ms]:
                self._live.pop(k, None)
            while len(self._live) > self.max_live:
                self._live.pop(next(iter(self._live)))
            return "lead", self._n

    def finish(self, fp: str, n: int) -> None:
        with self._lock:
            if self._live.get(fp, (0, None))[1] == n:
                self._live.pop(fp, None)


COLLAPSER = Collapser()     # holds only fingerprints for at most window_ms


def analyze(body: dict, recs: list, *, headers: Any = None, collapser: Optional[Collapser] = None,
            now_ms: Optional[float] = None, **_: Any) -> core.Result:
    ok, why = eligible(body, headers)
    if not ok:
        return core.Result("ineligible:" + why)
    now = time.monotonic() * 1000.0 if now_ms is None else now_ms
    verdict, _n = (collapser or COLLAPSER).begin(fingerprint(body), now)
    tokens = core.est_tokens(len(core.canon(body) or ""))
    joined = verdict == "join"
    return core.Result("ok", 1 if joined else 0, tokens if joined else None, {
        "verdict": verdict, "stream": bool(body.get("stream")), "sums": {"would_join": 1 if joined else 0},
        "wired": "library_only: needs a forwarding-path seam in app.py (decide-path owner)"})


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Any = None, model: Any = None,
                collapser: Optional[Collapser] = None, now_ms: Optional[float] = None) -> tuple:
    return core.run_shadow(LAYER, analyze, body, provider=provider, headers=headers, session=session,
                           sink=sink, env=env, model=model, needs_recs=False, collapser=collapser, now_ms=now_ms)
