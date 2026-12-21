"""Meta (Llama / Muse) capability fingerprints and provider selection.

PURE DATA AND PURE HELPERS. No router import, no pricing import, no network, no clock
read except the optional default for `now`. `router.decide_meta()` is the only caller that
turns these into a routing decision; this module only answers "what is this model" and
"which provider serves it cheapest right now".

PROVENANCE -- READ BEFORE TRUSTING A NUMBER. Every price, benchmark and context figure
below comes from the owner-supplied spec "Cheaper Router v2 -- Meta Llama / Muse
Capability-Matched Routing" (pasted 2026-12-20). None of it was checked against a Meta or
provider price page, and `model_prices.json` deliberately does not carry it (see below).
`PROVENANCE`/`AS_OF` are exported so a report can say so. Where the spec contradicted
itself the resolution is recorded next to the figure and in
docs/meta-routing/2026-12-20-meta-router.md.

WHY THESE PRICES ARE NOT IN `model_prices.json`. `pricing.py` asserts that
`llama-4-maverick` is UNPRICEABLE, and `router.decide()` treats an unpriceable model as
"no dollar ceiling". Putting Meta rows in the shared catalog would flip that for every
existing caller and would need a lock-step change in `pricing.js`. The fingerprint table
is the Meta route's own price sheet instead, and `unit_cost()` ranks on the same fixed
1M-in / 1M-out basket the router uses everywhere else.

THERE IS NO EFFORT LADDER FOR META. Llama models are single-shot inference; Muse Wonder
ships a "max" variant that is a model id, not a dial. So `effort_levels` is empty for
every model except Wonder, where it is the single fixed value "max", and `effort_for()`
never invents a medium.

ROLES. Only four models are ever route TARGETS (Wonder, Ember, Maverick, Scout).
Spark, Glimmer and Llama 3.3 70B are fingerprints so that a request NAMING them can be
recognised and given a ceiling; the router never selects them.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Mapping, Optional

AS_OF = "2026-12-20"
PROVENANCE = ("owner-supplied spec paste (Cheaper Router v2 - Meta); not verified "
              "against a provider price page")

# Prices are USD per 1,000,000 tokens.
_BASKET_IN = 1_000_000
_BASKET_OUT = 1_000_000

# The spec asks for provider health "refreshed daily". 26h = one daily refresh plus a
# two-hour grace, so a refresh that runs a little late does not flap the whole table
# stale. This number is this module's choice, not the spec's.
HEALTH_MAX_AGE_S = 26 * 3600

ROLE_TARGET = "route_target"
ROLE_FINGERPRINT = "fingerprint_only"
ROLE_LEGACY = "legacy"


@dataclass(frozen=True)
class ProviderQuote:
    """One provider's price for one model. `output_price` is None when the spec quoted
    only the input side (it did for Upend, Architect Inference and DeepInfra's Scout
    row); such a quote cannot be ranked on money and is ordered after every fully quoted
    provider rather than guessed at."""
    provider: str
    input_price: float
    output_price: Optional[float] = None
    cache_read_price: Optional[float] = None  # the spec asks for it; it quotes none


@dataclass(frozen=True)
class MetaFingerprint:
    model_id: str
    tier_rank: int            # the spec's rank: 1 = most capable
    router_tier: str          # the router's own three-tier bucket (haiku|sonnet|opus)
    role: str
    input_price: float        # list price, per 1M tokens
    output_price: float
    context_window: int       # tokens; where the spec gave a range, the LOWER bound
    terminal_bench_score: Optional[float]
    coding_index: Optional[float]
    has_reasoning: bool
    has_tools: bool
    effort_levels: tuple
    open_weights: bool
    providers: tuple
    name_suffix: str          # canonical id after the vendor prefix, for matching
    agentic_score: Optional[float] = None
    notes: str = ""


MODEL_FINGERPRINTS: dict = {
    "meta/muse-wonder-full": MetaFingerprint(
        model_id="meta/muse-wonder-full", tier_rank=1, router_tier="opus",
        role=ROLE_TARGET, input_price=4.0, output_price=20.0, context_window=1_000_000,
        terminal_bench_score=56.57, coding_index=71.9, has_reasoning=True,
        has_tools=True, effort_levels=("max",), open_weights=False,
        providers=(ProviderQuote("meta-api", 4.0, 20.0),),
        name_suffix="muse-wonder-full",
        notes="Closed flagship. Hard-tier target only; effort fixed at max."),
    "meta/muse-ember-1.1": MetaFingerprint(
        model_id="meta/muse-ember-1.1", tier_rank=2, router_tier="sonnet",
        role=ROLE_TARGET, input_price=0.07, output_price=0.35, context_window=1_000_000,
        terminal_bench_score=None, coding_index=68.3, has_reasoning=False,
        has_tools=True, effort_levels=(), open_weights=False,
        providers=(ProviderQuote("meta-api", 0.07, 0.35),),
        name_suffix="muse-ember-1.1",
        notes="Value pick; default Meta route for structured implementation work."),
    "meta/muse-spark-open": MetaFingerprint(
        model_id="meta/muse-spark-open", tier_rank=3, router_tier="sonnet",
        role=ROLE_FINGERPRINT, input_price=1.25, output_price=4.25,
        context_window=1_000_000, terminal_bench_score=None, coding_index=54.6,
        has_reasoning=False, has_tools=True, effort_levels=(), open_weights=True,
        providers=(ProviderQuote("baseten", 1.25, 4.25),),
        name_suffix="muse-spark-open",
        notes="coding_index is the spec's ESTIMATE. The spec says other providers "
              "undercut Baseten but quotes no figure, so only Baseten is listed. "
              "Costs more than Ember, so it is never a cheaper route."),
    "meta/muse-glimmer-1.5": MetaFingerprint(
        model_id="meta/muse-glimmer-1.5", tier_rank=4, router_tier="haiku",
        role=ROLE_FINGERPRINT, input_price=0.30, output_price=1.20,
        context_window=1_000_000, terminal_bench_score=None, coding_index=None,
        has_reasoning=False, has_tools=True, effort_levels=(), open_weights=True,
        providers=(), name_suffix="muse-glimmer-1.5",
        notes="Triage/classification only (~106 tok/s). The spec names no provider."),
    "meta/llama-4-maverick": MetaFingerprint(
        model_id="meta/llama-4-maverick", tier_rank=5, router_tier="haiku",
        role=ROLE_TARGET, input_price=0.25, output_price=1.00, context_window=524_288,
        terminal_bench_score=51.7, coding_index=28.0, has_reasoning=False,
        has_tools=True, effort_levels=(), open_weights=True,
        providers=(
            # SPEC CONTRADICTION: the table says AWS is $0.25 in, section 4 says $0.240.
            # The per-provider figure (0.240) is used for the provider quote; the table
            # headline (0.25) stays the list price the ceiling compares on.
            ProviderQuote("aws-bedrock", 0.240, 1.00),
            ProviderQuote("upend", 0.525, None),
        ),
        name_suffix="llama-4-maverick",
        notes="Light tool-use target: mechanical edits, refactors, boilerplate. "
              "context_window is the lower bound of the spec's 524K-1M."),
    "meta/llama-4-scout": MetaFingerprint(
        model_id="meta/llama-4-scout", tier_rank=6, router_tier="haiku",
        role=ROLE_TARGET, input_price=0.10, output_price=0.30,
        context_window=1_310_720, terminal_bench_score=None, coding_index=None,
        has_reasoning=False, has_tools=True, effort_levels=(), open_weights=True,
        providers=(
            # SPEC CONTRADICTION: the table's $0.10/$0.30 is OpenRouter; section 4 also
            # quotes $0.085 (Architect Inference) and $0.18 (DeepInfra), input side only.
            ProviderQuote("openrouter", 0.10, 0.30),
            ProviderQuote("architect-inference", 0.085, None),
            ProviderQuote("deepinfra", 0.18, None),
        ),
        name_suffix="llama-4-scout", agentic_score=25.8,
        notes="Bulk extraction, summarisation, log triage. NEVER an implementation "
              "target. context_window is the lower bound of the spec's 1.31M-10M."),
    "meta/llama-3.3-70b": MetaFingerprint(
        model_id="meta/llama-3.3-70b", tier_rank=7, router_tier="haiku",
        role=ROLE_LEGACY, input_price=0.10, output_price=0.32, context_window=131_072,
        terminal_bench_score=None, coding_index=None, has_reasoning=False,
        has_tools=True, effort_levels=(), open_weights=True,
        providers=(ProviderQuote("deepinfra", 0.10, 0.32),),
        name_suffix="llama-3.3-70b",
        notes="Legacy. Kept so a request naming it is recognised; never selected."),
}

# --- Route targets -----------------------------------------------------------
# The router's three tiers map onto Meta models. The spec's seven ranks collapse here
# because the router only has three buckets; the light bucket is then split on whether
# the request carries tool definitions (spec: "light tool-use to llama-4-maverick, light
# bulk to llama-4-scout").
TIER_TARGETS = {"opus": "meta/muse-wonder-full", "sonnet": "meta/muse-ember-1.1"}
LIGHT_TOOLS_TARGET = "meta/llama-4-maverick"
LIGHT_BULK_TARGET = "meta/llama-4-scout"


def route_target(tier: str, has_tools: bool) -> str:
    """The Meta model a router tier resolves to. Raises KeyError for an unknown tier
    rather than guessing: a typo must not quietly route somewhere."""
    if tier == "haiku":
        return LIGHT_TOOLS_TARGET if has_tools else LIGHT_BULK_TARGET
    return TIER_TARGETS[tier]


def route_target_ids() -> frozenset:
    return frozenset(TIER_TARGETS.values()) | {LIGHT_TOOLS_TARGET, LIGHT_BULK_TARGET}


# --- Identity ----------------------------------------------------------------

def resolve_meta_model(model_id) -> Optional[str]:
    """Canonical fingerprint key for a model id, or None.

    Accepts the canonical `meta/muse-ember-1.1`, the bare `muse-ember-1.1`, and
    provider-style forms (`meta-llama/llama-4-maverick`, a trailing `:free`-style
    variant, or a `-17b-128e-instruct` qualifier on a Llama id). An id is matched on its
    WHOLE canonical suffix: `muse-ember-2` is not `muse-ember-1.1`, because attributing
    one model's price and capability to another is the failure this table exists to
    avoid.
    """
    s = str(model_id or "").strip().lower()
    if not s:
        return None
    s = s.split(":", 1)[0].rsplit("/", 1)[-1]
    for key, fp in MODEL_FINGERPRINTS.items():
        if s == fp.name_suffix or s.startswith(fp.name_suffix + "-"):
            return key
    return None


def effort_for(model_id: str) -> Optional[str]:
    """The effort a model is called with, or None for 'send no effort parameter'.

    Wonder is fixed at its only level; everything else has none. There is deliberately
    no code path that returns a medium.
    """
    fp = MODEL_FINGERPRINTS.get(model_id)
    if fp is None or not fp.effort_levels:
        return None
    return fp.effort_levels[-1]


def unit_cost(model_id) -> Optional[float]:
    """List-price cost on the fixed 1M-in / 1M-out basket, or None when unrecognised.
    Same basket as router._RANK_BASKET, so the two ceilings compare like with like."""
    key = resolve_meta_model(model_id)
    if key is None:
        return None
    fp = MODEL_FINGERPRINTS[key]
    return (fp.input_price * _BASKET_IN + fp.output_price * _BASKET_OUT) / 1_000_000


# --- Providers ---------------------------------------------------------------

@dataclass(frozen=True)
class ProviderHealth:
    healthy: bool
    checked_at: float                 # epoch seconds of the last health refresh
    uptime: Optional[float] = None    # fraction 0..1, informational


@dataclass(frozen=True)
class ProviderChoice:
    provider: str
    input_price: float
    output_price: Optional[float]
    health: str                       # "fresh" | "stale" | "unknown"
    rank: int                         # 0 = cheapest in rank order
    note: str = ""


def rank_providers(model_id: str) -> list:
    """Provider quotes cheapest-first. Fully quoted providers order by basket cost; a
    quote with no output price cannot be priced and so sorts AFTER every fully quoted one
    (by input price, then name), never ahead of it on a guess."""
    fp = MODEL_FINGERPRINTS.get(model_id)
    if fp is None:
        return []
    full = [q for q in fp.providers if q.output_price is not None]
    part = [q for q in fp.providers if q.output_price is None]
    full.sort(key=lambda q: (q.input_price + q.output_price, q.provider))
    part.sort(key=lambda q: (q.input_price, q.provider))
    return full + part


def _health_for(health: Optional[Mapping], model_id: str, provider: str):
    if not health:
        return None
    return health.get((model_id, provider)) or health.get(provider)


def select_provider(model_id: str, health: Optional[Mapping] = None,
                    now: Optional[float] = None,
                    max_age_s: float = HEALTH_MAX_AGE_S,
                    usable: Optional[Callable[[str, str], bool]] = None
                    ) -> Optional[ProviderChoice]:
    """The provider to serve `model_id`, chosen at REQUEST time, not config time.

    Walk the providers in rank order and take the first with a FRESH, HEALTHY record. A
    stale or missing record is not proof of health, so those providers are skipped while
    a fresh healthy one exists further down ("stale-health fallback to the next provider
    in rank order"). If none is fresh and healthy, fall back to the first provider NOT
    known to be unhealthy, reporting its health honestly as "stale"/"unknown". Returns
    None only when there is no provider at all or every provider is known unhealthy --
    the caller must then not route here.

    `health` maps provider id (or (model id, provider id)) to ProviderHealth; it is
    injected so this stays pure and a test never needs a clock or a network.

    `usable(model_id, provider)` narrows the candidates to providers the operator has
    actually configured for this model (an upstream URL, a key, a model-id mapping). The
    table lists every provider the spec priced; the gateway can only dial the ones it was
    given, so ranking an unreachable provider first would route nowhere.
    """
    ranked = rank_providers(model_id)
    if usable is not None:
        ranked = [q for q in ranked if usable(model_id, q.provider)]
    if not ranked:
        return None
    t = time.time() if now is None else now

    def state(q):
        h = _health_for(health, model_id, q.provider)
        if h is None:
            return "unknown", None
        return ("fresh" if (t - h.checked_at) <= max_age_s else "stale"), h

    def choice(i, q, st, note=""):
        return ProviderChoice(q.provider, q.input_price, q.output_price, st, i, note)

    for i, q in enumerate(ranked):
        st, h = state(q)
        if st == "fresh" and h.healthy:
            return choice(i, q, "fresh")
    for i, q in enumerate(ranked):
        st, h = state(q)
        if st == "fresh" and not h.healthy:
            continue                      # known unhealthy right now
        # A STALE "unhealthy" reading is older than a daily refresh, so it is no longer
        # evidence; the provider stays a last-resort candidate, reported as stale.
        return choice(i, q, st, "no fresh healthy provider; best effort")
    return None
