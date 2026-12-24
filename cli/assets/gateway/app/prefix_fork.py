"""Layer: cross-session shared-prefix observer (spec section 3, "prefix forking"). SHADOW ONLY.

WHAT THE SPEC ASKED FOR, AND WHAT THE WIRE ALLOWS
-------------------------------------------------
The spec: cache a shared prefix once and "fork it by reference" to each agent. No provider
accepts a reference, and the provider's cache key is a hash of the PREFIX, not of a session, so
two sessions that send a byte-identical prefix already share one entry when a breakpoint lands
at the same place (docs/infra-savings/2026-12-21-layers-c-prefix-fork.md, sections 2 and 3).
Nothing here shrinks a request or changes one. This module only MEASURES the part that is left:
how often a live peer sent the same head, and whether the provider already shared it.

WHAT IT DOES
  * fingerprints the HEAD (tools, then system) from `cache_prefix.analyze`'s digests, which are
    position-aware and exclude `cache_control`, so moving a marker never changes the identity;
  * keeps a bounded, in-memory registry: head hash -> the parties (session, agent) that sent it
    recently, with model, cache knobs and where each marked a breakpoint. Counts, sizes and
    hashes only: no prompt text, nothing on disk;
  * classifies each first sighting of a head by a party against the live peers (see CLASSES);
  * reports the shared share and a NET estimate as a ceiling, a floor and a break-even hit rate.

IT NEVER CHANGES A BODY. `pre_forward` returns the caller's own object in every mode, `on`
included (`on` is counted as unsupported and behaves as `shadow`). A fault is counted and
swallowed. Kill switch: CHEAPER_LAYER_PREFIX_FORK=off|shadow, CHEAPER_LAYERS_DISABLE=1,
x-cheaper-layers-off: prefix_fork|all, once the name is in `layer_kit.LAYERS`.

THE NET ESTIMATE, AND WHY IT IS NOT A SAVING YET
  A head marker that hits turns a fresh head (1.0x) into a read (0.1x): gain 0.9 x head tokens.
  One that misses pays the 5-minute write premium for nothing: loss 0.25 x head tokens. Which
  happens depends on whether the peer's entry exists, and the gateway cannot see that. So the
  report gives the CEILING (every marker hits), the FLOOR (every marker misses) and the break-even
  hit rate 0.25 / (0.9 + 0.25) = 21.7%. `net_estimate(hit_rate)` needs a hit rate the caller
  names. Shadow events carry `est_tokens_avoided=None`; the figures live in `detail` and the
  report. Valuing them later: `record_layer_event` prices only `cache_read` and `in_tok`, so a
  write-to-read conversion goes in as fresh-input equivalents with token_class="in_tok".

THE SESSION KEY. The gateway reads `x-session-id`; Claude Code is documented to send
`x-claude-code-session-id` and, on spawned agents, `x-claude-code-agent-id`. `scope_from_headers`
reads all three. An empty scope is never a session: the observation is skipped as `no_session`.
"""

from __future__ import annotations

import hashlib
import threading
import time
from collections import Counter, OrderedDict, deque
from dataclasses import dataclass
from typing import Any, Mapping, Optional

import cache_prefix as cp
import layer_kit as lk

LAYER = "prefix_fork"

TTL_S = float(cp.TTL_SECONDS)       # a peer older than this has no live entry to read
# An entry is readable only after the provider's first response starts (prompt-caching page).
# That moment is not observable here, so a peer younger than this is "parallel", not "shared".
# An assumption, not a measurement: every event carries the real gap so a reader can re-bin it.
AVAILABLE_AFTER_S = 5.0
MAX_HEADS = 512                     # heads kept (LRU)
MAX_PARTIES = 16                    # parties kept per head (oldest dropped)
HIT_GAIN = 0.9                      # a read (0.1x) in place of a fresh head (1.0x)
MISS_COST = 0.25                    # the 5-minute write premium paid for nothing
BREAK_EVEN = MISS_COST / (HIT_GAIN + MISS_COST)
HEAD_READ_FRAC = 0.8                # est tokens run high (3.5 chars/token): count a read at 80%
OVERHEAD_KEEP = 1024                # per-call timings kept for the p95

# Classes of a party's FIRST sighting of a head inside the TTL. Every registered observation is
# exactly one of these; the report's shares are computed from them.
OWN_REPEAT = "own_repeat"                    # this party sent the head recently: hoist's job
FIRST = "first_of_head"                      # no live peer
OTHER_MODEL = "peer_other_model"             # a live peer, on a different model
OTHER_KNOBS = "peer_other_knobs"             # same model, different speed / thinking / effort
PARALLEL = "parallel_peer"                   # a live peer younger than AVAILABLE_AFTER_S
UNMARKED = "peer_unmarked"                   # the peer put no breakpoint in the head: no entry
MISMATCH = "layout_mismatch"                 # both marked the head, at different positions
CAPTURED = "already_captured"                # both marked the same position: provider shares it
CLIENT_BP = "client_has_breakpoints"         # peer marked, we did not, client has its own marks
WOULD_ALIGN = "would_align"                  # peer marked, client has none: a marker could hit
SHARED = frozenset({PARALLEL, UNMARKED, MISMATCH, CAPTURED, CLIENT_BP, WOULD_ALIGN})
CLASSES = (OWN_REPEAT, FIRST, OTHER_MODEL, OTHER_KNOBS) + tuple(sorted(SHARED))
SKIPS = ("provider", "shape", "no_head", "no_session", "below_min_cacheable")

EST_BASIS = ("ceiling: 0.9 x head tokens per would_align observation (a read at 0.1x in place of a "
             "fresh head at 1.0x), assuming the peer's entry exists; floor: -0.25 x head tokens "
             "(the 5-minute write premium paid for nothing); break-even hit rate 21.7%; head "
             "tokens are the 3.5 chars/token overestimate, not a count")


# ------------------------------------------------------------------------------ fingerprint


@dataclass(frozen=True)
class Fingerprint:
    head: str                  # 12 hex over the tools + system digests
    tools: str                 # 12 hex over the tools digests alone ("" when there are none)
    n_tools: int
    head_segments: int
    head_tokens: int           # an estimate (3.5 chars/token), deliberately high
    marks: tuple               # head segment indexes that carry a cache_control in the request
    knobs: str                 # 8 hex over model, speed, thinking, effort


def _hex(digests, n: int) -> str:
    return hashlib.blake2b(digests.tobytes(), digest_size=n).hexdigest() if len(digests) else ""


def _marks(body: dict, n_tools: int) -> tuple:
    """Head segment indexes whose block carries a cache_control, from the ORIGINAL body."""
    out = []
    tools = body.get("tools")
    if isinstance(tools, list):
        out += [i for i, t in enumerate(tools) if isinstance(t, dict) and "cache_control" in t]
    sysv = body.get("system")
    if isinstance(sysv, list):
        out += [n_tools + i for i, b in enumerate(sysv)
                if isinstance(b, dict) and "cache_control" in b]
    return tuple(out)


def _knobs(body: dict, model: str) -> str:
    th = body.get("thinking")
    oc = body.get("output_config")
    eff = oc.get("effort") if isinstance(oc, dict) else None
    key = repr((model, body.get("speed"), th if not isinstance(th, dict) else sorted(th.items()), eff))
    return hashlib.blake2b(key.encode("utf-8", "replace"), digest_size=4).hexdigest()


def fingerprint(body: Any, model: Optional[str] = None) -> Optional[Fingerprint]:
    """The head's identity, or None when the request has no tools and no system. Only the head
    is digested (not the messages), so the cost is the size of the head, not of the request."""
    if not isinstance(body, dict):
        return None
    head_body = {k: body[k] for k in ("tools", "system") if body.get(k)}
    if not head_body:
        return None
    an = cp.analyze(head_body)
    n_tools = sum(1 for s in an.segs if s.kind == "tool")
    chars = sum(s.chars for s in an.segs[:an.head_len])
    return Fingerprint(
        head=_hex(an.digests[:an.head_len], 6), tools=_hex(an.digests[:n_tools], 6), n_tools=n_tools,
        head_segments=an.head_len, head_tokens=lk.est_tokens(chars),
        marks=_marks(head_body, n_tools), knobs=_knobs(body, str(model or body.get("model") or "")))


def scope_from_headers(headers: Any) -> tuple:
    """(session, agent) from the request headers. `x-session-id` is what the gateway reads
    today; `x-claude-code-session-id` and `x-claude-code-agent-id` are what Claude Code is
    documented to send. Either may be empty."""
    session = lk.header(headers, "x-session-id") or lk.header(headers, "x-claude-code-session-id")
    return (session or "").strip(), (lk.header(headers, "x-claude-code-agent-id") or "").strip()


# ------------------------------------------------------------------------------ registry


@dataclass
class _Party:
    ts: float
    model: str
    knobs: str
    marks: tuple


class PrefixRegistry:
    """Bounded memory of who sent which head. Hashes, sizes and counts only."""

    def __init__(self, max_heads: int = MAX_HEADS, max_parties: int = MAX_PARTIES) -> None:
        self.max_heads, self.max_parties = max_heads, max_parties
        self._heads: "OrderedDict[str, OrderedDict[str, _Party]]" = OrderedDict()
        self._lock = threading.Lock()
        self.n: Counter = Counter()                  # class -> observations
        self.tokens: Counter = Counter()             # class -> head tokens
        self.skipped: Counter = Counter()            # skip reason -> requests
        self.outcomes: dict = {}                     # class -> Counter(read, not_read, unknown)
        self.counts: Counter = Counter()             # on_unsupported, error, ...
        self.overhead_ms: "deque[float]" = deque(maxlen=OVERHEAD_KEEP)

    def __len__(self) -> int:
        return len(self._heads)

    def classify(self, fp: Fingerprint, party: str, model: str, now: float,
                 client_breakpoints: int) -> tuple:
        """(class, detail) for one party's sighting of a head, and register it. One lock hold."""
        with self._lock:
            parties = self._heads.get(fp.head)
            if parties is None:
                parties = self._heads[fp.head] = OrderedDict()
            self._heads.move_to_end(fp.head)
            while len(self._heads) > self.max_heads:
                self._heads.popitem(last=False)
            for pid in [p for p, r in parties.items() if now - r.ts > TTL_S]:
                del parties[pid]
            mine = parties.get(party)
            cls, info = self._decide(fp, party, model, now, client_breakpoints, parties, mine)
            parties[party] = _Party(now, model, fp.knobs, fp.marks)
            parties.move_to_end(party)
            while len(parties) > self.max_parties:
                parties.popitem(last=False)
            return cls, info

    @staticmethod
    def _decide(fp, party, model, now, cb, parties, mine) -> tuple:
        if mine is not None:
            return OWN_REPEAT, {}
        others = {p: r for p, r in parties.items() if p != party}
        same = {p: r for p, r in others.items() if r.model == model and r.knobs == fp.knobs}
        info = {"peers": len(others)}
        if not same:
            # The nearer miss wins: a peer on this model with other knobs beats one on another model.
            if any(r.model == model for r in others.values()):
                return OTHER_KNOBS, info
            return (OTHER_MODEL if others else FIRST), info
        gaps = {p: now - r.ts for p, r in same.items()}
        info["peer_gap_s"] = round(min(gaps.values()), 2)
        ready = [same[p] for p, g in gaps.items() if g >= AVAILABLE_AFTER_S]
        if not ready:
            return PARALLEL, info
        peer_marks = set().union(*(set(r.marks) for r in ready))
        if not peer_marks:
            return UNMARKED, info
        mine_marks = set(fp.marks)
        if mine_marks & peer_marks:
            return CAPTURED, info
        if mine_marks:
            return MISMATCH, info
        return (CLIENT_BP if cb > 0 else WOULD_ALIGN), info

    def tally(self, cls: str, head_tokens: int) -> None:
        with self._lock:
            self.n[cls] += 1
            self.tokens[cls] += head_tokens

    def tally_outcome(self, cls: str, outcome: str) -> None:
        with self._lock:
            self.outcomes.setdefault(cls, Counter())[outcome] += 1

    # ------------------------------------------------------------------------ the report

    def report(self) -> dict:
        """Counts and shares only. `shared` is a live same-model, same-knobs peer (any of SHARED);
        its denominator is every first sighting (OWN_REPEAT is hoist's case and is left out)."""
        with self._lock:
            n, tok = dict(self.n), dict(self.tokens)
            outcomes = {c: dict(v) for c, v in self.outcomes.items()}
            skipped, counts = dict(self.skipped), dict(self.counts)
            timings = list(self.overhead_ms)
        first = [c for c in CLASSES if c != OWN_REPEAT]
        reg_n, reg_tok = sum(n.get(c, 0) for c in first), sum(tok.get(c, 0) for c in first)
        sh_n, sh_tok = sum(n.get(c, 0) for c in SHARED), sum(tok.get(c, 0) for c in SHARED)
        cap = outcomes.get(CAPTURED, {})
        cap_known = cap.get("read", 0) + cap.get("not_read", 0)
        align = tok.get(WOULD_ALIGN, 0)
        return {
            "layer": LAYER, "heads_tracked": len(self._heads), "first_sightings": reg_n,
            "by_class": {c: {"n": n.get(c, 0), "head_tokens": tok.get(c, 0)} for c in CLASSES},
            "skipped": skipped, "counts": counts, "outcomes": outcomes,
            "shared_share": round(sh_n / reg_n, 4) if reg_n else None,
            "shared_token_share": round(sh_tok / reg_tok, 4) if reg_tok else None,
            "provider_already_read_share_when_captured": (
                round(cap.get("read", 0) / cap_known, 4) if cap_known else None),
            "ceiling_tokens": int(round(HIT_GAIN * align)),
            "floor_tokens": -int(round(MISS_COST * align)),
            "break_even_hit_rate": round(BREAK_EVEN, 4),
            "net_estimate_tokens": None, "est_basis": EST_BASIS,
            "overhead_p95_ms": lk.p95(timings), "latency_budget_ms": lk.LATENCY_BUDGET_MS,
        }

    def net_estimate(self, hit_rate: Optional[float]) -> Optional[int]:
        """The NET estimate at a hit rate the caller names, in fresh-input-token equivalents:
        p x ceiling + (1 - p) x floor. None when no hit rate is given: it is never guessed."""
        if hit_rate is None or isinstance(hit_rate, bool) or not 0.0 <= hit_rate <= 1.0:
            return None
        with self._lock:
            align = self.tokens.get(WOULD_ALIGN, 0)
        return int(round(hit_rate * HIT_GAIN * align - (1.0 - hit_rate) * MISS_COST * align))


_DEFAULT: Optional[PrefixRegistry] = None


def default() -> PrefixRegistry:
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = PrefixRegistry()
    return _DEFAULT


# ------------------------------------------------------------------------------ the observer


@dataclass
class Ctx:
    mode: str
    session: str
    cls: str
    head_tokens: int


def _detail(fp: Fingerprint, cls: str, info: dict) -> dict:
    d = {"head": fp.head, "tools": fp.tools, "n_tools": fp.n_tools, "head_tokens": fp.head_tokens,
         "marks": list(fp.marks), **info}
    if cls == WOULD_ALIGN:
        d["hypothetical_tokens"] = int(round(HIT_GAIN * fp.head_tokens))
        d["hypothetical_floor_tokens"] = -int(round(MISS_COST * fp.head_tokens))
    return d


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                agent: str = "", model: Optional[str] = None, sink: Any = None,
                env: Optional[Mapping[str, str]] = None, now: Optional[float] = None,
                mode: Optional[str] = None,
                registry: Optional[PrefixRegistry] = None) -> tuple:
    """Observe one request. Returns `(body, ctx)` where `body` IS the caller's own object, in
    every mode. `mode` is read from the kill switches when not given (off until the name is in
    `layer_kit.LAYERS`); tests and a future seam may pass it. Never raises."""
    reg = default() if registry is None else registry
    try:
        mode = lk.layer_mode(LAYER, headers, env) if mode is None else mode
    except Exception:
        mode = "off"
    if mode not in ("shadow", "on"):
        return body, None
    if mode == "on":
        reg.counts["on_unsupported"] += 1            # no rewrite exists: behaves as shadow
    now = time.time() if now is None else now
    cls, reason, detail, sess, head_tokens = "", "", {}, "", 0
    with lk.timed() as t:
        try:
            if provider != "anthropic":
                reason = "provider"
            elif not lk.is_anthropic_messages(body):
                reason = "shape"
            else:
                hs, ha = scope_from_headers(headers)
                sess, ag = (session or hs), (agent or ha)
                mdl = str(model or body.get("model") or "")
                if not sess and not ag:
                    reason = "no_session"             # an empty scope is never a session
                else:
                    fp = fingerprint(body, mdl)
                    if fp is None:
                        reason = "no_head"
                    elif fp.head_tokens < cp.min_cacheable_tokens(mdl):
                        reason = "below_min_cacheable"
                    else:
                        cls, info = reg.classify(fp, sess + "|" + ag, mdl, now,
                                                 cp.count_breakpoints(body))
                        reg.tally(cls, fp.head_tokens)
                        detail, head_tokens = _detail(fp, cls, info), fp.head_tokens
        except Exception as exc:                      # a layer fault never reaches the request
            reason, cls = "error:" + type(exc).__name__, ""
            reg.counts["error"] += 1
    reg.overhead_ms.append(t.ms)
    if reason:
        reg.skipped[reason.split(":")[0]] += 1
    action = "shadow" if cls == WOULD_ALIGN else "skip:" + (cls or reason)
    lk.emit(sink, lk.LayerEvent(LAYER, mode, action, False, session=sess, reason=cls or reason,
                                overhead_ms=t.ms, detail=detail))
    return body, (Ctx(mode, sess, cls, head_tokens) if cls else None)


def post_usage(ctx: Optional[Ctx], usage: Any, *, sink: Any = None,
               registry: Optional[PrefixRegistry] = None) -> None:
    """Record whether the provider actually READ the head for an observed request. This is the
    number the store cannot give: of the requests that had a live peer, how many the provider
    already served from cache. Provider-reported usage only; a missing figure is `unknown`."""
    if ctx is None or not ctx.cls or not isinstance(usage, Mapping):
        return
    reg = default() if registry is None else registry
    try:
        def num(k: str) -> Optional[int]:
            v = usage.get(k)
            return v if isinstance(v, int) and not isinstance(v, bool) else None

        observed = {"cache_read": num("cache_read"), "cache_create_5m": num("cache_create_5m"),
                    "cache_create_1h": num("cache_create_1h"), "input_tokens": num("input_tokens")}
        rd = observed["cache_read"]
        outcome = ("unknown" if rd is None
                   else "read" if rd >= HEAD_READ_FRAC * ctx.head_tokens else "not_read")
        reg.tally_outcome(ctx.cls, outcome)
        lk.emit(sink, lk.LayerEvent(LAYER, ctx.mode, "observe", False, session=ctx.session,
                                    reason="usage", observed=observed,
                                    detail={"class": ctx.cls, "outcome": outcome,
                                            "head_tokens": ctx.head_tokens}))
    except Exception:
        reg.counts["record_error"] += 1


def report(registry: Optional[PrefixRegistry] = None) -> dict:
    return (default() if registry is None else registry).report()
