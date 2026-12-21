"""Moonshot / Kimi K3 capability fingerprints, model selection, and the K2 hard block.

Pure stdlib plus this package's own `router` and `pricing`. No network, no FastAPI.

WHAT THIS IS, AND IS NOT
------------------------
This is the Kimi counterpart of `fingerprints_grok.py` and follows the same contract: a
pure per-model fingerprint table, pure rules, the caller's choices treated as ceilings, and
NO price copies. Prices live in `cli/src/peek/models.js` and reach Python through
`model_prices.json`; this module reads them through `pricing` and carries only what the
catalogue cannot (effort levels, context, benchmark provenance, provider quotes).

It is a SELECTION LIBRARY. It is NOT wired into `app.py`: nothing calls it at request time,
and `OPENAI_COMPAT_FAMILY` still rejects `moonshot`. Serving Kimi as an UPSTREAM needs a
decision this change does not make -- the catalogue's route-target contract requires a
haiku-class model per family (a slot may only fall back to a LOWER tier), and Kimi publishes
no small model. Labelling K3.1 Pro `haiku` to satisfy that check would mislabel it for every
ceiling in the product. See docs/model-catalog/2026-12-20-kimi-routing.md.

`router.py` is NOT changed by this branch. `router.decide_for_vendor` (the Gemini dispatcher that
landed on `origin/dev`) is the seam that would reach `decide_kimi` on `detect_family == moonshot`,
but it is part of the router decide path, which the thread alignment board gives to a single
owner (hard rule 1): other threads submit a patch and do not merge one. The 13-line patch and its
tests are in docs/model-catalog/2026-12-20-kimi-decide-for-vendor.patch. Until it is applied,
nothing dispatches here, and like Gemini, Meta and Mistral nothing in `app.py` calls the
dispatcher either, so this module is reachable from code and tests and not from a live request.

THE K2 SERIES IS A HARD BLOCK, NOT A WARNING
--------------------------------------------
Moonshot closed the K2 series to new accounts on 2026-10-31 and plans to retire it "by the
end of December 2026" (platform.kimi.ai/docs/pricing/chat-k3, read 2026-12-20; the page
gives no day). One reseller notice dated 2026-12-18 says kimi-k2.5/k2.6/k2.7-code are
ALREADY retired; that is a third party and unverified. The block therefore does NOT depend
on today's date: any id matching the K2 pattern raises `DeprecationError`, listed or not.
It is raised from `fingerprint_for`, `select_model` and `decide_kimi`, and would propagate out
of `router.decide_for_vendor` once the dispatcher patch is applied; it is never raised from
`router.decide()`, so a route that only calls `decide()` cannot turn it into a 500. The first
caller of the dispatcher must catch it (`http_status`, `to_error_body()`); today there is none.

CONSENT RULES (inherited from router.py)
----------------------------------------
`allow_upgrade_above_requested = False` means the router never spends more than the caller
agreed to. K3 costs 1.5x K3.1 Pro, and effort is billed output, so: the caller's effort is a
CEILING, a model the caller NAMED is never upgraded unless upgrades are allowed (K3 is then
ADVICE, reported and not applied), and a caller who named K3 can be moved DOWN to K3.1 Pro.

THE DATA THIS MODULE REFUSES TO INVENT
--------------------------------------
Every score carries its benchmark, harness and source, and is `None` where the brief gives
none. The brief gives Terminal-Bench 4.1 numbers for Claude Code and Vals only; the Kimi Code
56.7% is a DIFFERENT benchmark (FrontierHarness pass rate) whose model attribution is
ambiguous, and mini-swe-agent has a cost and no score. `SPEC_CONFLICTS` lists, as data, every
place the brief and the vendor's own page disagree or the brief contradicts itself.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Optional

import router as R

try:
    import pricing  # type: ignore
    _PRICING = True
except Exception:  # pragma: no cover - import-order safety
    _PRICING = False

FAMILY = "moonshot"
READ_ON = "2026-12-20"             # the day the vendor page and the web were read

# --- the K2 hard block -----------------------------------------------------------------

NEW_ACCOUNTS_CLOSED = "2026-10-31"        # vendor page, read 2026-12-20
RETIREMENT_PLANNED = "2026-12-31"         # the brief; the vendor says only "end of December 2026"
SUCCESSOR = "kimi-k3.1-pro"

_PROVIDER_PREFIX = re.compile(r"^[a-z0-9_-]+/")
# `kimi-k2` followed by anything that is not another digit: k2, k2.5, k2.7-code,
# k2-thinking, k2.8-anything. Matching the SERIES, not the four ids the brief lists.
_K2_RE = re.compile(r"^kimi-k2(?![0-9])")
_KIMI_RE = re.compile(r"^(kimi|moonshot)")


class DeprecationError(Exception):
    """A request named a retired / retiring Kimi K2-series model. Never routable."""

    http_status = 410

    def __init__(self, model_id, *, successor=SUCCESSOR, retirement=RETIREMENT_PLANNED):
        self.model_id = str(model_id)
        self.successor = successor
        self.retirement = retirement
        super().__init__(
            f"{self.model_id} is a Kimi K2-series model: closed to new accounts "
            f"{NEW_ACCOUNTS_CLOSED}, retirement planned by {retirement} (Moonshot says "
            f"'end of December 2026'). Use {successor}.")

    def to_error_body(self) -> dict:
        """A clean client error for a route that catches this (nothing does yet)."""
        return {"error": {"type": "model_retired", "message": str(self),
                          "model": self.model_id, "successor": self.successor}}


def _normalise(model_id) -> str:
    m = _PROVIDER_PREFIX.sub("", str(model_id or "").strip().lower())
    return m[: -len("-latest")] if m.endswith("-latest") else m


def is_kimi_id(model_id) -> bool:
    """True for any id the Kimi vendor would own (`kimi-*`, `moonshot*`, `moonshotai/...`)."""
    raw = str(model_id or "").strip().lower()
    return bool(_KIMI_RE.match(_normalise(raw)) or raw.startswith("moonshotai/"))


def is_k2_id(model_id) -> bool:
    return bool(_K2_RE.match(_normalise(model_id)))


# --- benchmark provenance --------------------------------------------------------------

@dataclass(frozen=True)
class Score:
    harness: str                       # claude-code | kimi-code | mini-swe-agent | vals
    benchmark: str
    score: Optional[float]             # percent, or None when nothing is reported
    cost_per_task_usd: Optional[float] = None
    source: str = "the brief; not independently verified"
    note: str = ""


@dataclass(frozen=True)
class Fingerprint:
    id: str
    tier_rank: int                     # 1 flagship coder, 2 reasoning; 0 = retired series
    context_tokens: int
    max_output_tokens: Optional[int]
    efforts: tuple                     # Kimi's own levels; there is no level above "max"
    status: str                        # "current" | "retiring"
    routable: bool
    successor: Optional[str] = None
    scores: tuple = ()
    unverified: tuple = ()


EFFORTS = ("low", "high", "max")
DEFAULT_EFFORT = "high"

_K3_COMMON_UNVERIFIED = ("max_output_tokens", "pricing_cache_rate")

FINGERPRINTS = {
    "kimi-k3.1-pro": Fingerprint(
        id="kimi-k3.1-pro", tier_rank=1, context_tokens=1_048_576,
        max_output_tokens=1_048_576, efforts=EFFORTS, status="current", routable=True,
        scores=(
            Score("claude-code", "terminal-bench-4.1", 59.70,
                  note="max reasoning; 60.91 on TB 4.0 in the same harness"),
            Score("vals", "terminal-bench-4.1", 64.14,
                  note="Moonshot's own Vals configuration, max reasoning; a 4.4-point spread "
                       "over Claude Code on the same benchmark version is the harness effect"),
            Score("kimi-code", "terminal-bench-4.1", None,
                  note="no TB 4.1 figure in the brief. The 56.7% FrontierHarness pass rate is "
                       "a different benchmark, see HARNESS_PROFILES"),
            Score("mini-swe-agent", "terminal-bench-4.1", None, cost_per_task_usd=3.90,
                  note="the brief gives a cost (~$3.90/task) and no score"),
        ),
        unverified=_K3_COMMON_UNVERIFIED + ("scores", "agents_last_exam_cli_44.2")),
    "kimi-k3": Fingerprint(
        id="kimi-k3", tier_rank=2, context_tokens=1_048_576, max_output_tokens=1_048_576,
        efforts=EFFORTS, status="current", routable=True,
        scores=(
            Score("claude-code", "terminal-bench-4.1", 23.03,
                  note="max reasoning; wide harness variance. Not a coding-tuned model"),
        ),
        unverified=_K3_COMMON_UNVERIFIED + ("scores", "price")),
}

# The retiring series is catalogued only so migration tooling can name it. `fingerprint_for`
# never returns these; it raises. `legacy_fingerprint` is the one way to read them.
_LEGACY = {
    mid: Fingerprint(id=mid, tier_rank=0, context_tokens=262_144,
                     max_output_tokens=262_144 if mid != "kimi-k2.6" else 236_000,
                     efforts=(), status="retiring", routable=False, successor=SUCCESSOR)
    for mid in ("kimi-k2.7-code", "kimi-k2.7-code-highspeed", "kimi-k2.6", "kimi-k2.5")
}

MODEL_FINGERPRINTS = {**FINGERPRINTS, **_LEGACY}


def fingerprint_for(model_id) -> Optional[Fingerprint]:
    """The fingerprint for EXACTLY this current Kimi id, or None. Raises for the K2 series.

    Exact on purpose, like fingerprints_grok: `kimi-k3.1-pro-highspeed` is a different SKU
    (reported at $4/$20 by third parties, absent from the brief) and gets no entry rather
    than the flagship's. Only a vendor prefix (`moonshotai/`) and `-latest` are stripped.
    """
    m = _normalise(model_id)
    if _K2_RE.match(m):
        raise DeprecationError(model_id)
    return FINGERPRINTS.get(m)


def legacy_fingerprint(model_id) -> Optional[Fingerprint]:
    """Read a K2-series entry for migration reporting. Never use this to route."""
    return _LEGACY.get(_normalise(model_id))


def catalog_gaps() -> list:
    """Current fingerprinted ids the price catalogue cannot price, or files outside moonshot."""
    if not _PRICING:
        return list(FINGERPRINTS)
    return [mid for mid in FINGERPRINTS
            if (pricing.resolve_model(mid) or {}).get("family") != FAMILY
            or pricing.detect_family(mid) != FAMILY]


# --- harness (Rule 4) ------------------------------------------------------------------

HARNESS_PROFILES = {
    "kimi-code": {
        "license": "MIT", "efforts": EFFORTS, "subagents": ("coder", "explore", "plan"),
        "acp": ("zed", "jetbrains"),
        "frontier_harness_pass_rate": 56.7, "median_cost_per_task_usd": 3.65,
        "note": "mid-pack on an independent harness ranking. The brief attributes its 88% "
                "cache rate to K3, so the 56.7% is NOT a K3.1 Pro figure. Harness-model fit "
                "is not uniform: ranks 4th for one model and 12th for another."},
    "claude-code": {"note": "Anthropic-compatible tooling; the team-standard choice"},
    "mini-swe-agent": {"note": "benchmark-comparable measurement"},
}

_HARNESS_BY_PREFERENCE = {
    "native": "kimi-code", "anthropic-compatible": "claude-code", "benchmark": "mini-swe-agent"}


@dataclass(frozen=True)
class HarnessAdvice:
    harness: str
    scores: tuple
    reason: str


def harness_scores(model_id) -> dict:
    """harness -> tuple[Score] for a current model. Empty dict for an unknown one."""
    fp = fingerprint_for(model_id)
    out: dict = {}
    for s in (fp.scores if fp else ()):
        out.setdefault(s.harness, []).append(s)
    return {h: tuple(v) for h, v in out.items()}


def recommend_harness(model_id, prefer: str = "native") -> HarnessAdvice:
    """Name the harness for `prefer` and attach its recorded scores. A recommendation, not a
    ranking: the score gap between harnesses is the reason it is an input at all."""
    if prefer not in _HARNESS_BY_PREFERENCE:
        raise ValueError(f"prefer must be one of {sorted(_HARNESS_BY_PREFERENCE)}")
    h = _HARNESS_BY_PREFERENCE[prefer]
    return HarnessAdvice(h, harness_scores(model_id).get(h, ()),
                         f"{prefer} integration -> {h}")


# --- providers (Rule 5) ----------------------------------------------------------------

MIN_PROVIDER_UPTIME = 0.99


@dataclass(frozen=True)
class Provider:
    id: str
    in_rate: float                     # $ per 1M input tokens
    out_rate: float
    uptime: Optional[float] = None     # fraction; None = no measurement recorded
    reference: bool = False            # the vendor's own list price
    source: str = "the brief; not independently verified"


PROVIDERS = {
    "kimi-k3.1-pro": (Provider("moonshot", 2.0, 10.0, reference=True),),
    "kimi-k3": (Provider("moonshot", 3.0, 15.0, reference=True),
                Provider("sail", 1.5, 10.0)),
}
# K2.7 Code only, kept so a migration report can say what the legacy spread was.
LEGACY_PROVIDERS = {
    "kimi-k2.7-code": (Provider("moonshot", 0.95, 4.0, reference=True),
                       Provider("cloudflare", 0.38, 1.60)),
}


def _basket(p: Provider) -> float:
    return p.in_rate + p.out_rate      # the router's own fixed 1M-in / 1M-out basket


@dataclass(frozen=True)
class ProviderChoice:
    provider: Provider
    qualified: bool                    # False = fell back to the reference rate
    reason: str


def cheapest_provider(model_id, min_uptime: float = MIN_PROVIDER_UPTIME) -> ProviderChoice:
    """Cheapest provider whose RECORDED uptime meets the bar; else the vendor reference.

    A provider with no recorded uptime is never selected as "meeting the bar": an absent
    measurement is not a pass. No provider here has one yet, so today this returns the
    reference rate and says why.
    """
    fp = fingerprint_for(model_id)          # raises DeprecationError for K2
    quotes = PROVIDERS.get(fp.id if fp else _normalise(model_id), ())
    if not quotes:
        raise KeyError(f"no provider quotes recorded for {model_id}")
    ok = [p for p in quotes if p.uptime is not None and p.uptime >= min_uptime]
    if ok:
        best = min(ok, key=_basket)
        return ProviderChoice(best, True, f"cheapest with recorded uptime >= {min_uptime}")
    ref = next(p for p in quotes if p.reference)
    return ProviderChoice(ref, False,
                          f"no provider has a recorded uptime >= {min_uptime}; reference rate")


def legacy_cheapest_provider(model_id) -> Provider:
    """Price-only cheapest quote for a retiring model. Reporting, never routing."""
    quotes = LEGACY_PROVIDERS.get(_normalise(model_id))
    if not quotes:
        raise KeyError(f"no legacy provider quotes for {model_id}")
    return min(quotes, key=_basket)


# --- membership (Rule 7) ---------------------------------------------------------------

# ONLY the two tiers the brief names. The vendor page read on 2026-12-20 names none, so any
# other name (a tier above Allegretto, say) is unranked and gates NOTHING rather than being
# assumed below the bar.
MEMBERSHIP_ORDER = ("moderato", "allegretto")
K3_MIN_MEMBERSHIP = "moderato"
FULL_CONTEXT_MIN_MEMBERSHIP = "allegretto"


def membership_allows(membership, needed: str) -> Optional[bool]:
    """True/False when `membership` is a tier this module ranks, None when it makes no claim."""
    m = str(membership or "").strip().lower()
    if m not in MEMBERSHIP_ORDER:
        return None
    return MEMBERSHIP_ORDER.index(m) >= MEMBERSHIP_ORDER.index(needed)


# --- effort (Rule 3) -------------------------------------------------------------------

# Kimi has low / high / max and nothing above max. The brief maps Cheaper's low -> low,
# "medium-high" -> high, "xhigh" -> max. THIS REPO'S AXIS HAS NEITHER NAME: it is
# none/low/medium/high everywhere (metrics.normalize_effort, app._extract_effort), and
# both collapse `max`/`xhigh` into `high`. So the native level is kept here, as data, and
# the shared axis is not widened (a test pins the metrics mirror).
KIMI_TO_CHEAPER_AXIS = {"low": "low", "high": "medium-high (repo: medium/high)",
                        "max": "xhigh (repo: collapses to high)"}
_EFFORT_ALIASES = {"low": "low", "medium": "high", "high": "high",
                   "max": "max", "maximum": "max", "xhigh": "max", "extra": "max"}

WIRE_FIELD = "reasoning_effort"   # UNVERIFIED for Kimi; nothing writes it (no injection here)


def caller_effort(body: dict) -> Optional[str]:
    """The RAW effort the caller wrote, lower-cased, before any normalisation.

    Raw on purpose: `metrics.normalize_effort()` folds `max` into `high`, which would make
    the K3 max-effort trigger unreachable.
    """
    if not isinstance(body, dict):
        return None
    v = body.get("reasoning_effort")
    if isinstance(v, str) and v.strip():
        return v.strip().lower()
    r = body.get("reasoning")
    if isinstance(r, dict) and isinstance(r.get("effort"), str) and r["effort"].strip():
        return r["effort"].strip().lower()
    return None


@dataclass(frozen=True)
class EffortAdvice:
    effort: Optional[str]              # low | high | max, or None for "make no claim"
    reason: str
    requested: Optional[str]


def advise_effort(*, requested: Optional[str], hard: bool = False,
                  allow_upgrade: bool = False) -> EffortAdvice:
    """Kimi effort for a request. Pure.

    1. The caller's effort is a CEILING. `medium` has no Kimi level and is read as `high`
       (the brief's "medium-high"); `xhigh` and friends are read as `max`.
    2. With none, the default is `high`: the brief's level for standard coding.
    3. `low` is NEVER advised, only honoured when asked. The one effort-vs-spend measurement
       in this repo (Grok, fingerprints_grok) found low costs MORE tokens; nothing here
       measures Kimi, so no saving is assumed.
    4. `max` is never advised on the router's own say-so. It is kept when the caller asked
       for it, and raised to only when upgrades are allowed AND the request is hard.
    """
    req = None
    if requested is not None:
        req = _EFFORT_ALIASES.get(requested)
        if req is None:
            return EffortAdvice(None, f"requested effort '{requested}' is not one Kimi "
                                      f"accepts -- left alone", requested)
    ceiling = req or DEFAULT_EFFORT
    if hard and allow_upgrade and ceiling != "max":
        return EffortAdvice("max", "auto-escalate signal and upgrades allowed", requested)
    why = f"keeping {'requested' if req else 'default'} '{ceiling}'"
    if requested is not None and requested != req:
        why += f" (Kimi has no '{requested}'; read as '{req}')"
    return EffortAdvice(ceiling, why, requested)


# --- model selection (Rules 1, 2, 7) ---------------------------------------------------

# THE BRIEF'S NUMBER, KEPT AS GIVEN AND FLAGGED. 262,144 is the retired K2 series' window.
# The vendor page says ALL K3-series models have 1,048,576 tokens, so context above 262,144
# cannot be something only K3 can serve. It is implemented because the brief's test
# requirement states it literally; whether it is the policy anyone wants is SPEC_CONFLICTS[0].
K3_CONTEXT_THRESHOLD = 262_144

# Batch. The brief says no K3-series batch discount exists; the vendor page says
# kimi-k3.1-pro and kimi-k3 are batch-billed at 60% of standard. What the ROUTER does is the
# same either way -- it never routes through batch and never assumes the saving.
BATCH_DISCOUNT_ASSUMED = 0.0
BATCH_BILLED_FRACTION_REPORTED = 0.60

SPEC_CONFLICTS = (
    "K3 trigger: the brief routes to K3 above 262,144 tokens of context, but the vendor page "
    "gives every K3-series model 1,048,576 tokens, so K3.1 Pro serves that context itself. "
    "262,144 is the retired K2 window. Implemented literally and flagged.",
    "K3 trigger: 'max effort' is available on K3.1 Pro as well, so it is not a K3-only "
    "capability; and K3 scores 23.03% on Terminal-Bench 4.1 in Claude Code against 59.70% for "
    "K3.1 Pro, so max-effort CODING routed to K3 gets the weaker coder.",
    "Rule 6: the brief says K3-series has no batch discount; the vendor page says "
    "kimi-k3.1-pro and kimi-k3 are billed at 60% of standard on batch. Router behaviour is "
    "unchanged (never batch, never assume the saving).",
    "Retirement: the brief says 2026-12-31; the vendor page says only 'end of December 2026'; "
    "a reseller notice dated 2026-12-18 says already retired. The block ignores the date.",
    "Catalogue: `kimi-k3.1-pro-highspeed` ($4/$20 per third parties) is absent from the brief "
    "and is not fingerprinted.",
    "Prices for K3 and K3.1 Pro were NOT read from the vendor page (its price tables were "
    "empty in the fetched text). They rest on third-party aggregators plus the brief.",
)


def estimate_context_tokens(body: dict) -> int:
    """A ~chars/4 ESTIMATE of the request's text. Pass the real count to `select_model`
    when the caller knows it: this ignores images, tool schemas and tokenizer effects.

    Uses `router.extract_text` (the WHOLE conversation) on purpose. That accessor is marked
    "not for routing" because classifying a long history by its vocabulary ratchets the tier
    up; the SIZE of a conversation is a property of all of it, and nothing here classifies."""
    return math.ceil(len(R.extract_text(body)) / 4)


@dataclass(frozen=True)
class Selection:
    model: Optional[str]               # the Kimi id to use; None = no claim (passthrough)
    effort: Optional[str]
    k3_triggers: tuple                 # which of ("context", "max-effort") fired, after gating
    k3_advised: bool                   # K3 was wanted but NOT applied (consent rule)
    reasons: tuple
    context_tokens: int


def select_model(body: dict, cfg: Optional["R.RouterConfig"] = None, *,
                 context_tokens: Optional[int] = None, membership: Optional[str] = None,
                 allow_upgrade: Optional[bool] = None) -> Selection:
    """Pick kimi-k3.1-pro or kimi-k3 for `body`. Raises DeprecationError for any K2 id.

    kimi-k3.1-pro is the default for everything. kimi-k3 is wanted only when the request's
    context exceeds K3_CONTEXT_THRESHOLD or the effort resolves to `max`, and then only if
    the caller's own choice allows it:

      * caller named kimi-k3 and no trigger fired  -> moved DOWN to kimi-k3.1-pro;
      * caller named kimi-k3.1-pro, trigger fired  -> stays; K3 is `k3_advised` unless
        `allow_upgrade` (default: cfg.allow_upgrade_above_requested);
      * caller named no model                      -> no ceiling, K3 applied;
      * caller named another vendor's model        -> no claim, passthrough (the vendor
        guard's principle: this product routes down within a vendor, never across);
      * a Kimi id this module does not know        -> no claim.

    Membership (Rule 7), only when given and recognised: below Moderato there is no K3; below
    Allegretto the 1M window is unavailable so the context trigger does not count.
    """
    cfg = cfg or R.RouterConfig()
    if allow_upgrade is None:
        allow_upgrade = cfg.allow_upgrade_above_requested
    named = body.get("model") if isinstance(body, dict) else None
    ctx = context_tokens if context_tokens is not None else estimate_context_tokens(body)

    reasons: list = []
    named_fp = fingerprint_for(named) if named else None         # raises for K2
    if named and named_fp is None:
        owner = pricing.detect_family(named) if _PRICING else None
        what = "an unrecognised Kimi model" if is_kimi_id(named) else f"a '{owner}' model" \
            if owner else "an unrecognised model"
        return Selection(None, None, (), False,
                         (f"requested model is {what} -- no claim, passthrough",), ctx)

    text = R.routable_text(body)
    hard = bool(R._hard_signals(text, cfg))
    eff = advise_effort(requested=caller_effort(body), hard=hard, allow_upgrade=allow_upgrade)
    reasons.append(eff.reason)

    triggers = []
    if ctx > K3_CONTEXT_THRESHOLD:
        if membership_allows(membership, FULL_CONTEXT_MIN_MEMBERSHIP) is False:
            reasons.append(f"context {ctx} > {K3_CONTEXT_THRESHOLD} but membership "
                           f"'{membership}' is below {FULL_CONTEXT_MIN_MEMBERSHIP}: the 1M "
                           f"window is inaccessible, context trigger not counted")
        else:
            triggers.append("context")
    if eff.effort == "max":
        triggers.append("max-effort")
    if triggers and membership_allows(membership, K3_MIN_MEMBERSHIP) is False:
        reasons.append(f"membership '{membership}' is below {K3_MIN_MEMBERSHIP}: no K3")
        triggers = []

    wants_k3 = bool(triggers)
    if wants_k3 and named_fp is not None and named_fp.id == "kimi-k3.1-pro" and not allow_upgrade:
        reasons.append(f"K3 advised ({'+'.join(triggers)}) but the caller named kimi-k3.1-pro "
                       f"and upgrades are disabled -- kept")
        return Selection("kimi-k3.1-pro", eff.effort, tuple(triggers), True,
                         tuple(reasons), ctx)
    if wants_k3:
        reasons.append(f"kimi-k3: {'+'.join(triggers)}")
        return Selection("kimi-k3", eff.effort, tuple(triggers), False, tuple(reasons), ctx)
    if named_fp is not None and named_fp.id == "kimi-k3":
        reasons.append("kimi-k3 named but no K3 trigger -- moved down to kimi-k3.1-pro")
    else:
        reasons.append("kimi-k3.1-pro: default for coding and agentic work")
    return Selection("kimi-k3.1-pro", eff.effort, (), False, tuple(reasons), ctx)


# --- the dispatcher entry --------------------------------------------------------------

@dataclass(frozen=True)
class KimiContext:
    """What the caller knows that the request body cannot say."""
    membership: Optional[str] = None           # a Kimi Code tier, if the caller is on one
    context_tokens: Optional[int] = None       # the real count, when known (else ~chars/4)
    harness_preference: str = "native"         # native | anthropic-compatible | benchmark


@dataclass
class KimiDecision(R.Decision):
    """A `Decision` (tier None => passthrough) plus the Kimi-specific report.

    `tier` is the catalogue's PRICE class for the chosen model (kimi-k3.1-pro = sonnet,
    kimi-k3 = opus), not a claim about coding quality. `model` is only ever a current Kimi
    id or, for a passthrough, the caller's own id unchanged.
    """
    effort: Optional[str] = None               # low | high | max
    k3_triggers: tuple = ()
    k3_advised: bool = False                   # K3 wanted, withheld by the consent rule
    harness: Optional[str] = None
    provider: Optional[str] = None
    context_tokens: int = 0

    @property
    def passthrough(self) -> bool:
        return self.tier is None


def decide_kimi(body: dict, cfg: "R.RouterConfig",
                ctx: Optional[KimiContext] = None) -> KimiDecision:
    """Route a request that names a Kimi model. Raises DeprecationError for any K2 id.

    The seam is `router.decide_for_vendor` on `detect_family == moonshot`, supplied as a patch
    (see the module docstring); until it is applied, call this directly.
    A request naming a Kimi id this module does not know (e.g. `-highspeed`) is a passthrough
    with the caller's id untouched. Reports a harness and a provider alongside the model
    because the brief makes both routing inputs; neither changes the model chosen.
    """
    ctx = ctx or KimiContext()
    sel = select_model(body, cfg, context_tokens=ctx.context_tokens,
                       membership=ctx.membership)
    reason = "; ".join(sel.reasons)
    if sel.model is None:
        return KimiDecision(tier=None, model=str((body or {}).get("model") or ""),
                            reason=reason, context_tokens=sel.context_tokens)
    entry = pricing.resolve_model(sel.model) if _PRICING else None
    return KimiDecision(
        tier=(entry or {}).get("tier"), model=sel.model, reason=reason, effort=sel.effort,
        k3_triggers=sel.k3_triggers, k3_advised=sel.k3_advised,
        harness=recommend_harness(sel.model, ctx.harness_preference).harness,
        provider=cheapest_provider(sel.model).provider.id,
        context_tokens=sel.context_tokens)
