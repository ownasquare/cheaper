"""Layer: predictive system-prompt compression by task class, built as a SHADOW SCORER. It never writes `system`.

WHAT THE SPEC ASKED FOR (docs/infra-savings/2026-12-21-split-set-spec.md section 5)
    Track how relevant each system-prompt segment is to the current task class, give a low-relevance segment an
    extra compression pass, never touch a segment the user marked required, and stay advisory to the existing layers.

WHY NOTHING IS REWRITTEN (evidence: docs/infra-savings/2026-12-21-split-set-prompt-compress.md)
    * `system` heads the cached prefix and, on models with preserved thinking, every thinking block's prefix. The provider
      wants it identical for the life of a conversation; a change after thinking exists is a 400 on Fable 5.2 and
      Mythos 5.x and a possible 400 on Fable 5.1, Opus 5.5, Sonnet 5.5 and Haiku 5.5.
    * Relevance "across turns" is known only after turns, so a verdict lands mid-session: one switch rewrites the whole
      prefix and breaks even after hundreds to thousands of calls against a median session of 203.
    * The gateway authors no `system` text, no segment delimiter exists and no "required" marker exists.

WHAT IS BUILT
    1. Segments are the `system` blocks `cache_prefix.analyze` already yields (a string is one segment). FAIL-CLOSED:
       a segment is REQUIRED unless its 12-hex digest is declared compressible (header `x-cheaper-compressible`,
       proposed, or the `compressible` argument); a block carrying `cache_control` is always required.
    2. `Tracker`: per session and (task class, segment), bounded and in memory only: digests and small integers.
    3. `plan` / `pre_forward`: for a non-critical class, list the declared segments that were low relevance for a run
       of turns of that class (`would_compress`), with the cache cost of the switch that would be. `pre_forward`
       returns the caller's own body object in every mode. Counters and events hold counts and digests, never text.
    4. Pure economics: `read_multiplier`, `prefix_check_risk`, `switch_penalty`, `breakeven_calls`,
       `session_saving_share` (the arithmetic of section 5 of the doc).

SWITCHES (spec section 8)
    CHEAPER_LAYER_PROMPT_COMPRESS  off | shadow | on   default off; `on` behaves as `shadow`
    CHEAPER_LAYERS_DISABLE         1                   forces every layer off
    x-cheaper-layers-off           all | prompt_compress[,<name>]   per request, wins over the environment
    x-cheaper-literal              any truthy value: leave the request alone (proposed marker, not in code on dev)
The name is not in `layer_kit.LAYERS` (that edit breaks three pinned tests and the doc recommends not registering),
so `layer_mode` reads the same switches and the tests pin it equal to `layer_kit.layer_mode`.
"""

from __future__ import annotations

import hashlib
import math
import re
import threading
from collections import OrderedDict, deque
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Optional

import cache_prefix as cp
import layer_kit as lk
import layers
import task_class as tc

LAYER = "prompt_compress"
ENV_NAME = lk.ENV_PREFIX + LAYER.upper()
LITERAL_HEADER = "x-cheaper-literal"
COMPRESSIBLE_HEADER = "x-cheaper-compressible"
LOW = 10                    # relevance (0-100) at or below which a turn counts as low for a segment
MIN_TURNS = 6               # consecutive low turns of one class before a segment is "stably low"
WINDOW = 12                 # turns kept per (class, segment)
MAX_SESSIONS = 500
MAX_KEYS = 64               # (class, segment) pairs kept per session
MAX_DECLARED = 64
MAX_JUDGE_CHARS = 150_000   # a larger segment is required: its vocabulary is not read
HORIZON_CALLS = 203         # median calls per session (step-one measurement, section 3.4)

# Step-one figures (docs/infra-savings/2026-12-21-step-one-traffic-measurement.md 3.2 and 3.4).
MEAN_PROMPT = 339_466
MEDIAN_PROMPT = 256_116
READ_TOKEN_SHARE = 0.9819   # cache reads, share of input tokens
READ_SPEND_SHARE = 0.6884   # cache reads, share of TOTAL spend
MEDIAN_CALLS = 203

# Provider pricing page, read 2026-12-21: 5-minute write 1.25, 1-hour write 2; read 0.1 of base except where listed.
WRITE_5M, WRITE_1H, DEFAULT_READ = 1.25, 2.0, 0.1
_READ_RULES = (
    (re.compile(r"(?:fable|mythos)-5-[12](?!\d)"), 0.025),
    (re.compile(r"(?:opus|sonnet)-5-5(?!\d)"), 0.05),
)
# Prefix-check page: models with preserved thinking and what a changed `system` does there.
_PREFIX_RULES = (
    (re.compile(r"(?:fable|mythos)-5-2(?!\d)|mythos-5-1(?!\d)"), "400"),
    (re.compile(r"fable-5-1(?!\d)|(?:opus|sonnet|haiku)-5-5(?!\d)"), "possible_400"),
)

COUNTERS = layers.Counters()
_TRUTHY = lk._TRUTHY


# ------------------------------------------------------------------------------------ economics

def read_multiplier(model: Any) -> float:
    m = str(model or "").lower()
    for rgx, v in _READ_RULES:
        if rgx.search(m):
            return v
    return DEFAULT_READ


def prefix_check_risk(model: Any, has_thinking_blocks: bool) -> Optional[str]:
    """"400", "possible_400" or None: what a changed `system` does to a request that sends thinking back."""
    if not has_thinking_blocks:
        return None
    m = str(model or "").lower()
    for rgx, level in _PREFIX_RULES:
        if rgx.search(m):
            return level
    return None


def switch_penalty(prefix_tokens: int, r: float, w: float = WRITE_5M) -> float:
    """Base-token equivalents lost once: everything from the changed block on is written, not read."""
    return max(0, int(prefix_tokens)) * (w - r)


def gain_per_call(d_tokens: int, r: float) -> float:
    return max(0, int(d_tokens)) * r


def breakeven_calls(prefix_tokens: int, d_tokens: int, r: float, w: float = WRITE_5M) -> Optional[int]:
    g = gain_per_call(d_tokens, r)
    if g <= 0:
        return None
    return int(math.ceil(switch_penalty(prefix_tokens, r, w) / g))


def session_saving_share(d_tokens: int, n_calls: int = MEDIAN_CALLS, *, mean_prompt: float = MEAN_PROMPT,
                         read_token_share: float = READ_TOKEN_SHARE,
                         read_spend_share: float = READ_SPEND_SHARE,
                         r: float = DEFAULT_READ, w: float = WRITE_5M) -> float:
    """CEILING of the share of total spend saved by removing `d_tokens` from the head before call 1 and replaying
    that for `n_calls`: the steady-state read share, times the one-time write instead of a read. Not a forecast."""
    if d_tokens <= 0 or n_calls <= 0 or mean_prompt <= 0 or read_token_share <= 0 or r <= 0:
        return 0.0
    steady = d_tokens * read_spend_share / (read_token_share * mean_prompt)
    return steady * (w + (n_calls - 1) * r) / (n_calls * r)


# --------------------------------------------------------------------------------- mode switch

def layer_mode(headers: Any = None, env: Optional[Mapping[str, str]] = None) -> str:
    """`off`, `shadow` or `on`; same rules as `layer_kit.layer_mode`: fail-closed, the global switch and the
    per-request header win over the environment, a typo is `off`."""
    env = lk._default_env() if env is None else env
    if str(env.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in _TRUTHY:
        return "off"
    kill = lk.header(headers, lk.KILL_HEADER)
    if kill is not None:
        names = {p.strip().lower() for p in kill.split(",") if p.strip()}
        if names & {"all", "1", "true", "yes", LAYER}:
            return "off"
    raw = str(env.get(ENV_NAME, "off")).strip().lower()
    return raw if raw in lk.MODES else "off"


# ----------------------------------------------------------------------------------- relevance

_WORD = re.compile(r"[a-z][a-z0-9_]{3,}")
_STOP = frozenset(("that this with from have will your what when which there their about would could should "
                   "please into been were they them than then also only does just like make more most some "
                   "such very here each every other these those using used").split())
_HEX12 = re.compile(r"^[0-9a-f]{12}$")


def digest(text: str) -> str:
    return hashlib.blake2b(text.encode("utf-8", "replace"), digest_size=6).hexdigest()


def vocab(text: str, cap: int = 6000) -> frozenset:
    """Distinct content words (4+ letters, no stop words). Long text keeps its head and tail, as `task_class` does."""
    if len(text) > cap:
        text = text[:cap * 2 // 3] + " " + text[-(cap // 3):]
    return frozenset(w for w in _WORD.findall(text.lower()) if w not in _STOP)


def relevance(seg_vocab: frozenset, turn_vocab: frozenset) -> int:
    """0-100: the share of the turn's content words that the segment also holds. A turn with no content words
    scores 100: with nothing to judge by, the answer errs toward keeping."""
    n = len(turn_vocab)
    if not n:
        return 100
    return (100 * len(turn_vocab & seg_vocab) + n // 2) // n


# ---------------------------------------------------------------------------------- tracker

class Tracker:
    """Per-session memory of relevance, bounded and in memory only. It stores digests, class names and integers 0-100."""

    def __init__(self, max_sessions: int = MAX_SESSIONS, max_keys: int = MAX_KEYS, window: int = WINDOW) -> None:
        self.max_sessions, self.max_keys, self.window = int(max_sessions), int(max_keys), int(window)
        self._s: "OrderedDict[str, dict]" = OrderedDict()
        self._lock = threading.Lock()

    def _state(self, session: str) -> dict:
        st = self._s.get(session)
        if st is None:
            st = {"obs": OrderedDict(), "last": frozenset()}
            self._s[session] = st
        self._s.move_to_end(session)
        while len(self._s) > self.max_sessions:
            self._s.popitem(last=False)
        return st

    def observe(self, session: str, cls: str, dig: str, score: Any) -> bool:
        """Record one turn's score. False, and nothing stored, for a bad class, digest or score."""
        ok = (isinstance(session, str) and session and cls in tc.CLASSES and isinstance(dig, str)
              and _HEX12.match(dig) and isinstance(score, int) and not isinstance(score, bool) and 0 <= score <= 100)
        if not ok:
            return False
        with self._lock:
            obs = self._state(session)["obs"]
            d = obs.get((cls, dig))
            if d is None:
                d = obs[(cls, dig)] = deque(maxlen=self.window)
                while len(obs) > self.max_keys:
                    obs.popitem(last=False)
            else:
                obs.move_to_end((cls, dig))
            d.append(score)
        return True

    def stably_low(self, session: str, cls: str, dig: str, low: int = LOW, min_turns: int = MIN_TURNS) -> bool:
        with self._lock:
            st = self._s.get(session)
            d = st["obs"].get((cls, dig)) if st else None
            recent = list(d)[-min_turns:] if d else []
        return len(recent) >= min_turns and max(recent) <= low

    def last_set(self, session: str) -> frozenset:
        with self._lock:
            st = self._s.get(session)
            return st["last"] if st else frozenset()

    def commit_set(self, session: str, digests: Iterable[str]) -> None:
        if not isinstance(session, str) or not session:
            return
        with self._lock:
            self._state(session)["last"] = frozenset(digests)

    def __len__(self) -> int:
        return len(self._s)


DEFAULT = Tracker()



# ------------------------------------------------------------------------------------- plan

@dataclass(frozen=True)
class Plan:
    reason: str                          # "ok" or the skip reason
    task_class: str = tc.DEFAULT
    n_segments: int = 0
    n_required: int = 0
    system_tokens: int = 0
    would_compress: tuple = ()           # ((digest, est_tokens), ...): declared, not required, stably low here
    ceiling_tokens: int = 0              # their sum: the whole segment removed; a compression pass saves less
    harmed: int = 0                      # would-compress segments that are relevant to THIS turn (score above LOW)
    first_call: bool = False             # no assistant turn yet: the only moment a change costs no cache
    risk: Optional[str] = None           # "400" | "possible_400" | None (thinking is already in the history)
    read_mult: float = DEFAULT_READ
    changed: bool = False                # the would-compress set differs from the last judged request's
    penalty_eq: float = 0.0
    gain_eq: float = 0.0
    breakeven: Optional[int] = None
    verdict: str = "none"
    scores: tuple = ()                   # ((class, digest, score), ...) for the tracker


def _declared(headers: Any, compressible: Optional[Iterable[str]]) -> frozenset:
    items = list(compressible or ())
    raw = lk.header(headers, COMPRESSIBLE_HEADER)
    if raw:
        items += raw.split(",")
    out: set = set()
    for x in items[:MAX_DECLARED * 4]:
        x = str(x).strip().lower()
        if _HEX12.match(x):
            out.add(x)
        if len(out) >= MAX_DECLARED:
            break
    return frozenset(out)


def _views(body: dict, an: "cp.Analysis", declared: frozenset) -> list:
    """(index in `an.segs`, digest, est tokens, text, required) for every `system` block."""
    out = []
    sysv = body.get("system")
    for k, s in enumerate(an.segs):
        if s.kind != "system":
            continue
        text, pinned = "", True
        if isinstance(sysv, str):
            text, pinned = sysv, False
        elif isinstance(sysv, list) and s.i < len(sysv):
            b = sysv[s.i]
            if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str):
                text, pinned = b["text"], "cache_control" in b
        dig = digest(text)
        required = pinned or dig not in declared or not text.strip() or len(text) > MAX_JUDGE_CHARS
        out.append((k, dig, lk.est_tokens(len(text)), text, required))
    return out


def plan(body: Any, *, session: str = "", headers: Any = None, compressible: Optional[Iterable[str]] = None,
         tracker: Optional[Tracker] = None, analysis: Any = None, provider: str = "anthropic") -> Plan:
    """Pure: reads the tracker, writes nothing. The turn is judged against history that has not seen it."""
    trk = DEFAULT if tracker is None else tracker       # `tracker or DEFAULT` would drop an EMPTY tracker (it has __len__)
    if provider != "anthropic":
        return Plan("provider")
    if not lk.is_anthropic_messages(body):
        return Plan("shape")
    if not isinstance(session, str) or not session:
        return Plan("no_session")
    if str(lk.header(headers, LITERAL_HEADER) or "").strip().lower() in _TRUTHY:
        return Plan("literal")
    an = cp.analyze(body) if analysis is None else analysis
    views = _views(body, an, _declared(headers, compressible))
    if not views:
        return Plan("no_system")
    stats = dict(n_segments=len(views), n_required=sum(1 for v in views if v[4]),
                 system_tokens=sum(v[2] for v in views))
    cls = tc.classify(body)
    if lk.last_user_has_tool_result(body):
        return Plan("tool_result_turn", cls.name, **stats)
    if lk.last_user_index(body) is None:
        return Plan("no_user_turn", cls.name, **stats)
    if cls.name in tc.CRITICAL:
        return Plan("critical_class", cls.name, **stats)
    if cls.name not in tc.CLASSES:
        return Plan("class_default", cls.name, **stats)
    turn_v = vocab(lk.last_user_text(body))
    scores, would = [], []
    for k, dig, tokens, text, required in views:
        if required:
            continue                         # a required segment is never scored, so it can never be marked
        scores.append((cls.name, dig, relevance(vocab(text, MAX_JUDGE_CHARS), turn_v)))
        if trk.stably_low(session, cls.name, dig):
            would.append((dig, tokens, k))
    score_by = {d: s for _, d, s in scores}
    harmed = sum(1 for d, _, _ in would if score_by.get(d, 0) > LOW)
    cur, prev = frozenset(d for d, _, _ in would), trk.last_set(session)
    changed = cur != prev
    first_call = not any(isinstance(m, dict) and m.get("role") == "assistant" for m in body["messages"])
    r, risk, ceiling = read_multiplier(an.model), prefix_check_risk(an.model, an.has_thinking_blocks), \
        sum(t for _, t, _ in would)
    penalty, be = 0.0, None
    if changed and not first_call:           # before the first call there is no cache to lose
        pos = [k for k, dig, *_ in views if dig in (cur ^ prev)] or [views[0][0]]
        prefix = lk.est_tokens(sum(s.chars for s in an.segs[min(pos):]))
        penalty, be = switch_penalty(prefix, r), breakeven_calls(prefix, ceiling, r)
    if not would:
        verdict = "none"
    elif risk:
        verdict = "blocked_prefix_check"
    elif first_call:
        verdict = "pin_candidate"
    elif not changed:
        verdict = "held"
    elif be is not None and be <= HORIZON_CALLS:
        verdict = "switch_pays_within_horizon"
    else:
        verdict = "switch_over_horizon"
    return Plan("ok", cls.name, would_compress=tuple((d, t) for d, t, _ in would), ceiling_tokens=ceiling,
                harmed=harmed, first_call=first_call, risk=risk, read_mult=r, changed=changed, penalty_eq=penalty,
                gain_eq=gain_per_call(ceiling, r), breakeven=be, verdict=verdict, scores=tuple(scores), **stats)


# ----------------------------------------------------------------------------------- the seam

@dataclass
class Ctx:
    mode: str
    plan: Plan
    session: str


def _bucket(n: int, edges: tuple) -> str:
    return next(("le%d" % e for e in edges if n <= e), "gt%d" % edges[-1])


def _tally(p: Plan) -> None:
    COUNTERS.bump("plan." + p.reason)
    if p.n_segments:
        COUNTERS.bump("seen")
        COUNTERS.bump("segments", p.n_segments)
        COUNTERS.bump("required", p.n_required)
        COUNTERS.bump("blocks." + _bucket(p.n_segments, (1, 3, 7)))
        COUNTERS.bump("sys_tokens." + _bucket(p.system_tokens, (1000, 4000, 16000)))
    if p.reason != "ok":
        return
    COUNTERS.bump("verdict." + p.verdict)
    if p.risk:
        COUNTERS.bump("prefix_risk." + p.risk)
    if p.would_compress:
        COUNTERS.bump("would_requests")
        COUNTERS.bump("would_segments", len(p.would_compress))
        COUNTERS.bump("harmed_segments", p.harmed)
        COUNTERS.bump("ceiling_token_requests", p.ceiling_tokens)
        COUNTERS.bump("gain_eq_sum", int(round(p.gain_eq)))
    if p.changed:
        COUNTERS.bump("set_changes")
        COUNTERS.bump("penalty_eq_sum", int(round(p.penalty_eq)))


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None, tracker: Optional[Tracker] = None,
                compressible: Optional[Iterable[str]] = None, analysis: Any = None) -> tuple:
    """Returns `(body, ctx)`; `body` is ALWAYS the caller's own object. ctx is None when the layer is off."""
    mode = layer_mode(headers, env)
    if mode == "off":
        return body, None
    trk = DEFAULT if tracker is None else tracker
    with lk.timed() as t:
        try:
            p = plan(body, session=session, headers=headers, compressible=compressible, tracker=trk,
                     analysis=analysis, provider=provider)
            if p.reason == "ok":
                for c, d, s in p.scores:
                    trk.observe(session, c, d, s)
                trk.commit_set(session, (d for d, _ in p.would_compress))
        except Exception as exc:             # a layer fault must never reach the request
            p = Plan("error:" + type(exc).__name__)
            COUNTERS.bump("error")
    _tally(p)
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, "shadow" if p.reason == "ok" else "skip:" + p.reason, False, session=session,
        reason=p.reason, overhead_ms=t.ms,
        detail={"task_class": p.task_class, "segments": p.n_segments, "required": p.n_required,
                "system_tokens": p.system_tokens, "would_compress": [d for d, _ in p.would_compress],
                "ceiling_tokens": p.ceiling_tokens, "verdict": p.verdict, "risk": p.risk, "harmed": p.harmed,
                "changed": p.changed, "breakeven_calls": p.breakeven, "first_call": p.first_call,
                "on_is_shadow": mode == "on"}))
    return body, Ctx(mode, p, session)


# ---------------------------------------------------------------------------------- report

def _ratio(n: int, d: int) -> Optional[float]:
    return None if not d else round(n / d, 4)


def report(snapshot: Optional[Mapping[str, int]] = None) -> dict:
    """What the traffic showed, from counters only. A saving is claimed NOWHERE: nothing is changed."""
    snap = dict(COUNTERS.snapshot() if snapshot is None else snapshot)

    def g(k: str) -> int:
        return int(snap.get(k, 0))

    def group(prefix: str) -> dict:
        return {k[len(prefix):]: v for k, v in snap.items() if k.startswith(prefix)}

    plans = group("plan.")
    total = sum(plans.values())
    gain, pen = g("gain_eq_sum"), g("penalty_eq_sum")
    return {
        "reach": {"plans": plans, "total": total, "judged_share": _ratio(plans.get("ok", 0), total),
                  "tool_result_turn_share": _ratio(plans.get("tool_result_turn", 0), total),
                  "no_session_share": _ratio(plans.get("no_session", 0), total)},
        "system": {"requests": g("seen"), "blocks": group("blocks."), "tokens": group("sys_tokens."),
                   "required_share": _ratio(g("required"), g("segments"))},
        "economics": {"would_compress_requests": g("would_requests"),
                      "would_segments": g("would_segments"), "harmed_segments": g("harmed_segments"),
                      "harm_rate": _ratio(g("harmed_segments"), g("would_segments")),
                      "ceiling_token_requests": g("ceiling_token_requests"), "set_changes": g("set_changes"),
                      "gain_eq": gain, "penalty_eq": pen, "net_eq": gain - pen,
                      "pays": None if not (gain or pen) else gain > pen},
        "verdicts": group("verdict."), "prefix_risk": group("prefix_risk."), "errors": g("error"),
        "claim": "no saving is claimed: the layer changes nothing",
    }
