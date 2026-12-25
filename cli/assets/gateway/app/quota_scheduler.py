"""Layer 6 (net-new set): quota- and waste-aware scheduling. v1 is OBSERVATION plus PURE DECISIONS.

Spec: docs/infra-savings/2026-12-20-net-new-layers-spec.md section 6. Why v1 stops here, with the
numbers behind each choice: docs/infra-savings/2026-12-20-quota-scheduler-feasibility.md. What each
piece does and does not do: docs/infra-savings/2026-12-20-quota-scheduler.md.

WHAT THIS MODULE IS
-------------------
Four things, none of which touches the wire on its own:

  * `HeadroomTracker`   remembers the rate-limit headroom the upstream last reported, per model.
  * `decide`            a pure function: (headroom, request class, urgent) -> none | delay |
                        downgrade | soft_stop, always with a reason.
  * `WasteDetector`     a pure watcher over a streamed answer's text. It reports `abort` only when
                        TWO independent signals both hold, so a long valid answer is not cut.
  * `pre_forward` / `post_usage`   the observe-only recording, as events and one ledger row under the
                        layer name `quota`.

WHAT IT DOES NOT DO (each is board hard rule 1, the decide-path owner's ground)
------------------------------------------------------------------------------
Nothing here is called by `app.py`. Delaying a request, switching its model and aborting a stream are
handler code, so they ship as a patch plus a cover note under docs/infra-savings/. It imports nothing
from `router.py`; `downgrade` is an action and a reason, never a model id.

The one body edit it knows how to make is the soft-stop hint (`plan_soft_stop`, `apply_soft_stop`),
appended to the last user turn exactly as `output_budget` does, with the same skips (thinking
included: `output_budget.thinking_skip`). It is applied only
in `on` mode and only when something calls `pre_forward`.

HONEST NUMBERS
--------------
No saving is claimed. A `quota` row is written with `tokens_avoided=0`: it records what the layer WOULD
have done and why, and nothing else. Unknown headroom (no header, an unparseable one, a stale one)
always decides `none`; it is never read as low and never as full.
"""

from __future__ import annotations

import math
import re
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk
import output_budget

LAYER = "quota"

CLASS_INTERACTIVE = "interactive"
CLASS_BACKGROUND = "background"
CLASSES = (CLASS_INTERACTIVE, CLASS_BACKGROUND)
URGENT_HEADER = "x-cheaper-urgent"
BACKGROUND_HEADER = "x-cheaper-background"
LATENCY_HEADER = "x-cheaper-latency-sensitive"     # from the survey; wins over BACKGROUND_HEADER

ACTIONS = ("none", "delay", "downgrade", "soft_stop")
_TRUTHY = ("1", "true", "yes", "on")

# --------------------------------------------------------------------------------------- headers

_DIMS = ("requests", "tokens", "input-tokens", "output-tokens")
_PREFIX = "anthropic-ratelimit-"
# The allow-list a handler copies out of the upstream response. These are the headers
# platform.claude.com/docs/en/api/rate-limits documents (read 2026-12-20) and nothing else: no
# value outside this list is ever kept.
RATE_HEADERS = ("retry-after",) + tuple(
    f"{_PREFIX}{d}-{s}" for d in _DIMS for s in ("limit", "remaining", "reset"))
_MAX_VALUE_LEN = 64
_MAX_NAMES = 64


def extract_rate_headers(headers: Any) -> dict:
    """The allow-listed rate-limit headers of an upstream response, as `{lowercase name: value}`.
    Values are clipped to 64 characters. Never raises; an unusable `headers` gives `{}`."""
    out: dict = {}
    try:
        for name in RATE_HEADERS:
            v = lk.header(headers, name)
            if v is not None:
                out[name] = str(v).strip()[:_MAX_VALUE_LEN]
    except Exception:
        return {}
    return out


def rate_header_names(headers: Any) -> list:
    """The NAMES (never the values) of every header that looks rate-limit related, lowercased.
    This is how a shadow run learns which header family real traffic carries."""
    names: list = []
    try:
        for k, _v in headers.items():
            n = str(k).lower()
            if "ratelimit" in n or n == "retry-after":
                names.append(n[:80])
                if len(names) >= _MAX_NAMES:
                    break
    except Exception:
        return []
    return names


def _count(v: Any) -> Optional[int]:
    s = str(v).strip() if v is not None else ""
    return int(s) if re.fullmatch(r"\d{1,15}", s) else None


def _seconds_until(v: Any, now: float) -> Optional[float]:
    """Seconds from `now` to an RFC 3339 timestamp, never negative; None when unparseable."""
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    try:
        ts = datetime.fromisoformat(s.replace("Z", "+00:00").replace("z", "+00:00"))
    except ValueError:
        return None
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return max(0.0, ts.timestamp() - now)


def _retry_after_s(v: Any, now: float) -> Optional[float]:
    """`retry-after` as seconds: a number of seconds or an HTTP date. None when absent or bad."""
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    try:
        f = float(s)
        return f if (math.isfinite(f) and 0.0 <= f <= 86400.0) else None
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return min(86400.0, max(0.0, dt.timestamp() - now))
    except (TypeError, ValueError, IndexError):
        return None


@dataclass(frozen=True)
class Headroom:
    """What one upstream response said about the remaining allowance. `known` is False unless at
    least one number was read; every other field is then None."""
    known: bool = False
    fraction: Optional[float] = None       # smallest remaining/limit over the dimensions reported
    limiting: Optional[str] = None         # which dimension (or "status_429")
    reset_s: Optional[float] = None        # seconds until that dimension is fully replenished
    retry_after_s: Optional[float] = None
    status: Optional[int] = None
    observed_at: float = 0.0
    valid_until: float = 0.0               # past this the reading is too old to act on

    @property
    def exhausted(self) -> bool:
        return bool(self.known and (self.status == 429 or (self.retry_after_s or 0.0) > 0.0
                                    or (self.fraction is not None and self.fraction <= 0.0)))

    def summary(self) -> dict:
        """Numbers only, safe to store."""
        return {"known": self.known,
                "fraction": None if self.fraction is None else round(self.fraction, 4),
                "limiting": self.limiting,
                "reset_s": None if self.reset_s is None else round(self.reset_s, 1),
                "retry_after_s": None if self.retry_after_s is None else round(self.retry_after_s, 1),
                "status": self.status}


UNKNOWN = Headroom()
DEFAULT_MAX_AGE_S = 60.0


def parse_headroom(rate_headers: Any, status: Optional[int] = None, now: Optional[float] = None,
                   max_age_s: float = DEFAULT_MAX_AGE_S) -> Headroom:
    """One response's headers (as `extract_rate_headers` returns them, or any mapping) to a
    `Headroom`. Never raises. Nothing parseable and no 429 gives `UNKNOWN`."""
    try:
        now = time.time() if now is None else float(now)
        best = None          # (fraction, dimension, reset_s)
        for d in _DIMS:
            lim = _count(lk.header(rate_headers, f"{_PREFIX}{d}-limit"))
            rem = _count(lk.header(rate_headers, f"{_PREFIX}{d}-remaining"))
            if lim is None or rem is None or lim <= 0:
                continue
            frac = min(1.0, rem / lim)
            if best is None or frac < best[0]:
                best = (frac, d, _seconds_until(lk.header(rate_headers, f"{_PREFIX}{d}-reset"), now))
        ra = _retry_after_s(lk.header(rate_headers, "retry-after"), now)
        code = status if isinstance(status, int) and not isinstance(status, bool) else None
        if best is None and ra is None and code != 429:
            return UNKNOWN
        fraction, limiting, reset_s = (best if best is not None else (None, None, None))
        if best is None and code == 429:
            fraction, limiting = 0.0, "status_429"
        horizon = max(reset_s or 0.0, ra or 0.0)
        ttl = min(max_age_s, horizon) if horizon > 0 else max_age_s
        return Headroom(True, fraction, limiting, reset_s, ra, code, now, now + ttl)
    except Exception:
        return UNKNOWN


class HeadroomTracker:
    """The latest `Headroom` per pool key (the model id), in memory only. Bounded and thread-safe.

    `snapshot` gives `UNKNOWN` once a reading is past its `valid_until`, so a low reading from a
    minute ago is never acted on after the bucket has refilled."""

    def __init__(self, max_keys: int = 64) -> None:
        self._lock = threading.Lock()
        self._by_key: dict = {}
        self._max_keys = max(1, int(max_keys))
        self.names_seen: Counter = Counter()
        self.counts: Counter = Counter()

    def observe(self, rate_headers: Any, *, status: Optional[int] = None, key: str = "",
                now: Optional[float] = None, names: Optional[list] = None) -> Headroom:
        hr = parse_headroom(rate_headers, status, now)
        k = str(key or "")[:64]
        with self._lock:
            self.counts["observed"] += 1
            for n in (names or ()):
                if n in self.names_seen or len(self.names_seen) < _MAX_NAMES:
                    self.names_seen[n] += 1
            if hr.known:
                self.counts["known"] += 1
                self._by_key[k] = hr
                if len(self._by_key) > self._max_keys:
                    oldest = min(self._by_key, key=lambda x: self._by_key[x].observed_at)
                    self._by_key.pop(oldest, None)
            else:
                self.counts["unknown"] += 1
        return hr

    def snapshot(self, key: str = "", now: Optional[float] = None) -> Headroom:
        now = time.time() if now is None else float(now)
        with self._lock:
            hr = self._by_key.get(str(key or "")[:64])
        if hr is None or now > hr.valid_until:
            return UNKNOWN
        return hr

    def reset(self) -> None:
        with self._lock:
            self._by_key.clear()
            self.names_seen.clear()
            self.counts.clear()


TRACKER = HeadroomTracker()

# ------------------------------------------------------------------------------------- decision


@dataclass(frozen=True)
class Policy:
    low: float = 0.10            # remaining/limit at or under this is "low"
    critical: float = 0.03       # at or under this, or exhausted, is "critical"
    max_delay_s: float = 30.0    # the longest a background request is ever held
    default_delay_s: float = 2.0  # used when the upstream gave no reset or retry-after


DEFAULT_POLICY = Policy()


def _env_float(env: Mapping[str, str], name: str, default: float, lo: float, hi: float) -> float:
    raw = env.get(name)
    try:
        v = float(str(raw).strip())
    except (TypeError, ValueError):
        return default
    return v if (math.isfinite(v) and lo <= v <= hi) else default


def policy_from_env(env: Optional[Mapping[str, str]] = None) -> Policy:
    """Thresholds from CHEAPER_QUOTA_LOW / _CRITICAL / _MAX_DELAY_S. A bad or inconsistent value
    falls back to the default, never raises."""
    import os
    env = os.environ if env is None else env
    low = _env_float(env, "CHEAPER_QUOTA_LOW", DEFAULT_POLICY.low, 0.01, 0.5)
    crit = _env_float(env, "CHEAPER_QUOTA_CRITICAL", DEFAULT_POLICY.critical, 0.0, 0.5)
    if crit >= low:
        low, crit = DEFAULT_POLICY.low, DEFAULT_POLICY.critical
    return Policy(low, crit, _env_float(env, "CHEAPER_QUOTA_MAX_DELAY_S", DEFAULT_POLICY.max_delay_s, 0.5, 300.0),
                  DEFAULT_POLICY.default_delay_s)


@dataclass(frozen=True)
class Decision:
    action: str                      # one of ACTIONS
    reason: str                      # machine code, never empty
    level: str = "unknown"           # unknown | ok | low | critical
    delay_s: Optional[float] = None  # set only for `delay`
    detail: dict = field(default_factory=dict)


def request_class(headers: Any) -> str:
    """`background` only when the caller positively said so and did not also say latency-sensitive.
    Everything else, including no marker at all, is interactive."""
    bg = (lk.header(headers, BACKGROUND_HEADER) or "").strip().lower() in _TRUTHY
    ls = (lk.header(headers, LATENCY_HEADER) or "").strip().lower() in _TRUTHY
    return CLASS_BACKGROUND if (bg and not ls) else CLASS_INTERACTIVE


def is_urgent(headers: Any) -> bool:
    return (lk.header(headers, URGENT_HEADER) or "").strip().lower() in _TRUTHY


def _level(h: Headroom, pol: Policy) -> str:
    if not h.known:
        return "unknown"
    if h.exhausted or (h.fraction is not None and h.fraction <= pol.critical):
        return "critical"
    if h.fraction is not None and h.fraction <= pol.low:
        return "low"
    return "ok"


def decide(headroom: Any, req_class: str, urgent: bool, policy: Optional[Policy] = None) -> Decision:
    """What to do about one request, given the latest headroom. Pure; never raises.

    * unknown, stale or healthy headroom -> `none`.
    * `delay` only for a request positively marked background and NOT urgent, and only when the
      wait it needs fits `policy.max_delay_s`; otherwise it falls through to the cases below.
    * everything else at low headroom -> `soft_stop` (ask for a shorter answer); at critical
      headroom -> `downgrade` (a routing decision the handler makes; this returns the action only).
    """
    try:
        pol = policy or DEFAULT_POLICY
        cls = req_class if req_class in CLASSES else CLASS_INTERACTIVE
        urgent = bool(urgent)
        if not isinstance(headroom, Headroom) or not headroom.known:
            return Decision("none", "headroom_unknown", "unknown",
                            detail={"request_class": cls, "urgent": urgent})
        level = _level(headroom, pol)
        base = {"request_class": cls, "urgent": urgent, **headroom.summary()}
        if level == "ok":
            return Decision("none", "headroom_ok", level, detail=base)
        where = headroom.limiting or "retry_after"
        if cls == CLASS_BACKGROUND and not urgent:
            wait = headroom.retry_after_s or headroom.reset_s or pol.default_delay_s
            if 0.0 < wait <= pol.max_delay_s:
                return Decision("delay", f"{level}_headroom_background:{where}", level,
                                delay_s=round(float(wait), 2), detail=base)
        if level == "critical":
            return Decision("downgrade", f"critical_headroom:{where}", level, detail=base)
        return Decision("soft_stop", f"low_headroom:{where}", level, detail=base)
    except Exception:
        return Decision("none", "error", "unknown")


# ------------------------------------------------------------------------------ waste detector

# English sign-offs only. A sign-off in another language is not seen, which is a false negative:
# the safe direction for something that can only ever add a signal.
_SIGNOFFS = tuple(re.compile(p, re.IGNORECASE) for p in (
    r"let me know if", r"hope (?:this|that|it) helps", r"feel free to (?:ask|reach|let)",
    r"happy to help", r"is there anything else", r"don'?t hesitate to"))
_SIGNOFF_OVERLAP = 48
_WS = re.compile(r"\s+")


def _periodic_tail(text: str, min_unit: int, min_repeats: int, min_cover: int) -> Optional[tuple]:
    """`(unit_length, covered_length)` of the longest tail of `text` that is one block repeated
    back to back at least `min_repeats` times, else None. A prefix-function period test over the
    reversed text, O(len). `text` should already have its whitespace collapsed."""
    r = text[::-1]
    n = len(r)
    if n < max(min_cover, min_unit * min_repeats):
        return None
    pi = [0] * n
    k = 0
    best = None
    for i in range(1, n):
        c = r[i]
        while k and c != r[k]:
            k = pi[k - 1]
        if c == r[k]:
            k += 1
        pi[i] = k
        length = i + 1
        period = length - k
        if period >= min_unit and length >= min_repeats * period and length >= min_cover:
            best = (period, length)
    return best


@dataclass
class WasteResult:
    status: str                      # abort | watch | none | skipped | incomplete
    reason: str
    repeat: bool = False             # signal R held at some checkpoint
    cont: bool = False               # signal C held at some checkpoint
    abort_char: Optional[int] = None
    chars_total: int = 0
    tokens_after_est: Optional[int] = None
    capped: bool = False

    def to_dict(self) -> dict:
        return {"status": self.status, "reason": self.reason, "repeat": self.repeat,
                "continue": self.cont, "abort_char": self.abort_char,
                "chars_total": self.chars_total, "tokens_after_est": self.tokens_after_est,
                "tokens_basis": "chars_div_4_estimate" if self.tokens_after_est is not None else None,
                "capped": self.capped}


class WasteDetector:
    """Watches one streamed answer's text and reports `abort` only when two independent signals hold.

    R, a loop shape: the end of the text is one block of at least `min_unit` characters repeated at
    least `min_repeats` times in a row, over at least `min_cover` characters, and it still holds at
    `confirm` consecutive checkpoints (so an answer that merely ENDS with a repeated block is not cut).
    C, a position fact: a sign-off phrase was written and at least `continue_chars` more characters
    followed it. Neither is trigram novelty, so neither shares a failure mode with the shipped
    sentinel, and the two do not read the same property of the text.

    Checkpoints sit at fixed character offsets (every `check_every`), and each is judged on the text up
    to that offset, so the outcome does not depend on how the stream was chunked. A stream that carried
    any block other than text or thinking (a `tool_use` above all) is skipped: cutting one corrupts an
    agent step. Feed it `text_delta` text only; thinking deltas are not waste of this kind.
    """

    __slots__ = ("check_every", "window", "min_unit", "min_repeats", "min_cover", "continue_chars",
                 "confirm", "max_chars", "_buf", "_buf_start", "_total", "_next_check", "_m_end",
                 "_r_streak", "_r_ever", "_c_ever", "_abort_char", "skip", "complete", "capped")

    def __init__(self, *, check_every: int = 1000, window: int = 4000, min_unit: int = 80,
                 min_repeats: int = 3, min_cover: int = 400, continue_chars: int = 600,
                 confirm: int = 2, max_chars: int = 400_000):
        self.check_every = max(100, int(check_every))
        self.window = max(self.check_every, int(window))
        self.min_unit, self.min_repeats = int(min_unit), int(min_repeats)
        self.min_cover, self.continue_chars = int(min_cover), int(continue_chars)
        self.confirm, self.max_chars = max(1, int(confirm)), int(max_chars)
        self._buf = ""
        self._buf_start = 0
        self._total = 0
        self._next_check = self.check_every
        self._m_end: Optional[int] = None
        self._r_streak = 0
        self._r_ever = False
        self._c_ever = False
        self._abort_char: Optional[int] = None
        self.skip: Optional[str] = None
        self.complete = False
        self.capped = False

    # -- feeding -------------------------------------------------------------------------
    def note_unsafe_block(self) -> None:
        """A block that is not text or thinking (a tool_use) appeared: never analyse or cut."""
        self.skip = self.skip or "tool_use"

    def mark_complete(self) -> None:
        self.complete = True

    @property
    def verdict(self) -> str:
        """`skip`, `abort` or `continue`: cheap to read after each feed."""
        if self.skip:
            return "skip"
        return "abort" if self._abort_char is not None else "continue"

    def feed(self, text: str) -> None:
        try:
            if self.skip or not text:
                return
            if self._abort_char is not None or self.capped:
                self._total += len(text)
                return
            self._buf += text
            self._total += len(text)
            self._scan_signoff(len(text))
            while self._next_check <= self._total and self._abort_char is None:
                if self._next_check > self.max_chars:
                    self.capped = True
                    break
                self._check(self._next_check)
                self._next_check += self.check_every
            self._trim()
        except Exception:
            # Observation must never be able to break the proxied response.
            self.skip = self.skip or "error"

    def _scan_signoff(self, new_len: int) -> None:
        if self._m_end is not None:
            return
        start = max(self._buf_start, self._total - new_len - _SIGNOFF_OVERLAP)
        seg = self._buf[start - self._buf_start:]
        ends = [m.end() for rx in _SIGNOFFS for m in [rx.search(seg)] if m]
        if ends:
            self._m_end = start + min(ends)

    def _check(self, b: int) -> None:
        lo = max(self._buf_start, b - self.window)
        tail = _WS.sub(" ", self._buf[lo - self._buf_start:b - self._buf_start])
        r_now = _periodic_tail(tail, self.min_unit, self.min_repeats, self.min_cover) is not None
        c_now = self._m_end is not None and self._m_end <= b and (b - self._m_end) >= self.continue_chars
        self._r_streak = self._r_streak + 1 if r_now else 0
        self._r_ever = self._r_ever or r_now
        self._c_ever = self._c_ever or c_now
        if self._r_streak >= self.confirm and c_now:        # the AND: two independent signals
            self._abort_char = b

    def _trim(self) -> None:
        keep_from = max(self._buf_start, min(self._next_check - self.window, self._total - _SIGNOFF_OVERLAP))
        if keep_from > self._buf_start:
            self._buf = self._buf[keep_from - self._buf_start:]
            self._buf_start = keep_from

    # -- result --------------------------------------------------------------------------
    def result(self) -> WasteResult:
        if self.skip:
            return WasteResult("skipped", self.skip, chars_total=self._total)
        out = WasteResult("none", "no_signal", self._r_ever, self._c_ever, self._abort_char,
                          self._total, capped=self.capped)
        if self._abort_char is not None:
            out.status, out.reason = "abort", "repeat_and_continue_after_signoff"
            if self.complete:
                out.tokens_after_est = max(0, self._total - self._abort_char) // 4
        elif not self.complete:
            out.status, out.reason = "incomplete", "stream_not_finished"
        elif self._r_ever or self._c_ever:
            out.status = "watch"
            out.reason = ("both_seen_not_confirmed" if (self._r_ever and self._c_ever)
                          else "one_signal_only:" + ("repeat" if self._r_ever else "continue"))
        return out


def detect_waste(text: str, **kw: Any) -> WasteResult:
    """The whole text through a fresh detector, as a finished text-only stream."""
    d = WasteDetector(**kw)
    d.feed(text)
    d.mark_complete()
    return d.result()


# -------------------------------------------------------------------------------- soft-stop hint

SOFT_STOP_STEM = "Quota is running low, so please wrap up soon"
SOFT_STOP_HINT = SOFT_STOP_STEM + ": give the answer and stop."
_THINKING_SKIPS = ("thinking", "thinking_checked_model")    # output_budget.thinking_skip's answers


@dataclass(frozen=True)
class SoftStopPlan:
    apply: bool
    reason: str                      # "ok" or the skip reason


def plan_soft_stop(body: Any, *, provider: str = "anthropic") -> SoftStopPlan:
    """Whether the hint may be appended to this request. Same skips as `output_budget`, because it
    uses the same slot: no tools (every agent step), no thinking (the client resends the turn without the
    hint, and a thinking block signed over the hinted turn is then refused), no tool_result turn, and
    never a second hint."""
    if provider != "anthropic":
        return SoftStopPlan(False, "provider")
    if not lk.is_anthropic_messages(body):
        return SoftStopPlan(False, "shape")
    if lk.has_tools(body):
        return SoftStopPlan(False, "has_tools")
    why = output_budget.thinking_skip(body)
    if why:
        return SoftStopPlan(False, why)
    if lk.last_user_has_tool_result(body):
        return SoftStopPlan(False, "tool_result_turn")
    if lk.last_user_index(body) is None:
        return SoftStopPlan(False, "no_user_turn")
    text = lk.last_user_text(body)
    budget_stem = output_budget.hint_text(0).split("about", 1)[0]
    if SOFT_STOP_STEM in text or budget_stem in text:
        return SoftStopPlan(False, "already_hinted")
    return SoftStopPlan(True, "ok")


def apply_soft_stop(body: dict, plan: SoftStopPlan) -> dict:
    """A copy of `body` with the hint appended to the last user turn, or `body` itself when the plan
    does not apply. Earlier messages, `system` and `tools` stay the same objects."""
    if not plan.apply:
        return body
    return lk.append_to_last_user(body, SOFT_STOP_HINT) or body


# --------------------------------------------------------------------- handler feed (the patch)
# The three calls a handler makes. Each is a no-op while the layer is off for the request, so with
# the layer at its default the handler pays one environment read and nothing else.


def note_response(usage: Any, upstream_headers: Any, request_headers: Any = None,
                  env: Optional[Mapping[str, str]] = None) -> None:
    """Copy the allow-listed rate-limit headers (and the NAMES of rate-limit-looking ones) of an
    upstream response into the `usage` dict `_forward` hands to its completion callback."""
    try:
        if isinstance(usage, dict) and lk.layer_mode(LAYER, request_headers, env) != "off":
            usage["rate_headers"] = extract_rate_headers(upstream_headers)
            usage["rate_header_names"] = rate_header_names(upstream_headers)
    except Exception:
        pass


def new_waste_watch(request_headers: Any = None, env: Optional[Mapping[str, str]] = None) -> Optional[WasteDetector]:
    """A detector for one stream, or None while the layer is off for this request."""
    try:
        return WasteDetector() if lk.layer_mode(LAYER, request_headers, env) != "off" else None
    except Exception:
        return None


def watch_event(watch: Optional[WasteDetector], obj: Any) -> None:
    """Feed one parsed Anthropic SSE event to the detector: a block that is not text or thinking
    marks the stream unsafe to cut, a `text_delta` is fed, `message_stop` completes it. Never raises."""
    if watch is None or not isinstance(obj, dict):
        return
    try:
        typ = obj.get("type")
        if typ == "content_block_start":
            cb = obj.get("content_block")
            if not (isinstance(cb, dict) and cb.get("type") in ("text", "thinking", "redacted_thinking")):
                watch.note_unsafe_block()
        elif typ == "content_block_delta":
            d = obj.get("delta")
            if isinstance(d, dict) and d.get("type") == "text_delta" and isinstance(d.get("text"), str):
                watch.feed(d["text"])
        elif typ == "message_stop":
            watch.mark_complete()
    except Exception:
        watch.skip = watch.skip or "error"


def finish_waste_watch(usage: Any, watch: Optional[WasteDetector]) -> None:
    """Leave the detector's verdict in `usage["quota_waste"]` (numbers and codes, never text)."""
    try:
        if watch is not None and isinstance(usage, dict):
            usage["quota_waste"] = watch.result().to_dict()
    except Exception:
        pass


def observe_response(usage: Any, *, model: str = "", tracker: Optional[HeadroomTracker] = None,
                     now: Optional[float] = None) -> Headroom:
    """Feed one finished response's rate headers to the tracker. Runs for ANY status: a 429 is the
    signal, so this must come before a completion callback's own 200-only guard."""
    try:
        u = usage if isinstance(usage, Mapping) else {}
        h = u.get("rate_headers")
        if h is None and not u.get("status") == 429:
            return UNKNOWN
        return (tracker if tracker is not None else TRACKER).observe(
            h or {}, status=u.get("status"), key=model, now=now, names=u.get("rate_header_names"))
    except Exception:
        return UNKNOWN


# ------------------------------------------------------------------------------------ recording


@dataclass
class QuotaCtx:
    mode: str
    decision: Decision
    session: str
    applied: bool
    model: str = ""


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None, model: str = "",
                tracker: Optional[HeadroomTracker] = None, now: Optional[float] = None,
                policy: Optional[Policy] = None) -> tuple:
    """Returns `(body, ctx)`. `ctx` is None when the layer is off: nothing read, nothing recorded.

    `shadow` records the decision and never changes `body`. `on` changes `body` only for a
    `soft_stop` decision that `plan_soft_stop` allows; `delay` and `downgrade` need the handler, so in
    `on` they are recorded as `needs_handler` and the body is returned untouched."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return body, None
    with lk.timed() as t:
        try:
            tr = tracker if tracker is not None else TRACKER
            dec = decide(tr.snapshot(model, now), request_class(headers), is_urgent(headers),
                         policy or policy_from_env(env))
            new_body, plan = body, None
            if mode == "on" and dec.action == "soft_stop":
                plan = plan_soft_stop(body, provider=provider)
                new_body = apply_soft_stop(body, plan) if plan.apply else body
        except Exception as exc:                     # a layer fault must never reach the request
            dec, plan, new_body = Decision("none", "error:" + type(exc).__name__), None, body
    applied = new_body is not body
    if applied:
        action = "apply"
    elif plan is not None and plan.reason in _THINKING_SKIPS:
        action = "skip:" + plan.reason      # counted under its own name, as `budget` counts it
    elif dec.action == "none":
        action = "skip:" + dec.reason
    else:
        action = "shadow"
    detail = dict(dec.detail)
    detail.update(decision=dec.action, level=dec.level, delay_s=dec.delay_s)
    if mode == "on" and dec.action in ("delay", "downgrade"):
        detail["needs_handler"] = True
    if plan is not None and not plan.apply:
        detail["soft_stop_skip"] = plan.reason
    lk.emit(sink, lk.LayerEvent(LAYER, mode, action, applied, session=session, reason=dec.reason,
                                overhead_ms=t.ms, detail=detail))
    return new_body, QuotaCtx(mode, dec, session, applied, model)


def post_usage(ctx: Optional[QuotaCtx], usage: Optional[Mapping[str, Any]], *,
               record_event: Callable, model: str = "", sink: Any = None) -> bool:
    """Write ONE `quota` ledger row for a request, when there is something to say: a decision other
    than `none`, or a waste verdict of `abort` or `watch`. `usage` may carry `quota_waste` (a
    `WasteResult.to_dict()` the stream watcher left). Returns True when a row was written.

    The row has `tokens_avoided=0` on purpose: nothing was avoided, the request ran as sent. It
    records what the layer would have done, and why. Never raises."""
    try:
        if ctx is None:
            return False
        u = usage if isinstance(usage, Mapping) else {}
        waste = u.get("quota_waste") if isinstance(u.get("quota_waste"), Mapping) else None
        noteworthy_waste = bool(waste and waste.get("status") in ("abort", "watch"))
        if ctx.decision.action == "none" and not noteworthy_waste:
            return False
        detail = {"decision": ctx.decision.action, "reason": ctx.decision.reason,
                  "level": ctx.decision.level, "delay_s": ctx.decision.delay_s,
                  "applied": ctx.applied, "mode": ctx.mode, **ctx.decision.detail}
        if waste is not None:
            detail["waste"] = dict(waste)
        record_event(LAYER, tokens_avoided=0, tokens_spent=0, model=model or ctx.model or None,
                     request_id=u.get("request_id"), session=ctx.session,
                     basis="shadow_decision", detail=detail)
        return True
    except Exception:
        lk.emit(sink, lk.LayerEvent(LAYER, getattr(ctx, "mode", "off"), "record_error", False))
        return False
