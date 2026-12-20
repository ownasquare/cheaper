"""Mistral capability fingerprints, lifecycle dates, per-harness score cells and plan billing.

Pure stdlib plus this package's own `router` and `pricing`. No network, no FastAPI. NOT wired
into `app.py`: nothing in the gateway calls this module yet (see docs/model-catalog/
2026-12-20-mistral-routing.md, "Practical reach").

WHAT THIS IS, AND IS NOT
------------------------
`router.decide()` already routes the mistral family: `pricing.ROUTE_TARGETS["mistral"]` maps the
three tiers to catalogue ids, the vendor guard refuses cross-vendor substitution, and the dollar
ceiling prices every comparison from the catalogue. NONE of that is repeated or changed here.
This module holds only what the router and the catalogue have no concept of: which reasoning
levels a Mistral model accepts, the vendor's deprecation calendar, a benchmark score that is
valid only for one (model, harness) pair, and whether a flat-rate plan makes per-token cost moot.

Prices are NOT stored here. They live in `cli/src/peek/models.js` and reach Python through
`model_prices.json`; two copies of a price table is how this product drifted before.
`catalog_gaps()` and `suggested_route_blockers()` report which ids the catalogue cannot price.

PROVENANCE (read 2026-12-20 on docs.mistral.ai; the page is named per field below)
-----------------------------------------------------------------------------------
Read: /models/mistral-large-4-0 (id, 1M context, GA), /inference/conversations/reasoning
(`reasoning_effort`; Large 4 accepts low/medium/high, defaults to high, "does not accept none,
minimal, xhigh, or max"), /models/mistral-5-flash and /models/mistral-5-nano (ids, 1M context,
Public Preview), /models/mistral-medium-3-5-26-04 (256K context, deprecated since 2026-10-31,
"Use Mistral Large 4"), /models/devstral-2-25-12 (deprecated 2026-05-22), /models/codestral-25-08
(deprecated 2026-11-30), the deprecation table on /models/ (retirement dates), and
/vibe/code/cli/configuration (Medium 3.5 "isn't built in and isn't included in Free or Pro
plans").

NOT FOUND on any Mistral page, and therefore never asserted as fact here:
  * the effort levels, default and parameter of Mistral 5 Flash and Mistral 5 Nano (the
    reasoning page does not list them) -- their fingerprints carry `unverified=("efforts", ...)`
    and every rule answers "no claim";
  * Medium 3.5's COMPLETE accepted level set and default (the page shows "high" and "none");
  * a Vibe Pro price, and which models a Vibe plan includes;
  * every benchmark number (they are third-party or Mistral's own eval, not a docs.mistral.ai
    fact) -- each `HarnessCell` is labelled `verified=False`.

THE CONSENT RULE (inherited from router.py)
-------------------------------------------
`allow_upgrade_above_requested = False` means the router never spends more than the caller
agreed to, and reasoning effort is spend. The caller's own level is therefore a CEILING and this
module never raises it. It does not lower it either: the only evidence offered for a cheaper
level is a third-party number for a level set the vendor has not documented. So `advise_effort`
is a VALIDATOR -- it keeps a level the model accepts, and it refuses to endorse one the vendor
says it rejects (notably `max`, which Large 4 does not accept) -- not an optimiser.
"""

from __future__ import annotations

import re
import warnings
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Optional

import router as R

try:
    import pricing  # type: ignore
    _PRICING = True
except Exception:  # pragma: no cover - import-order safety
    _PRICING = False

FAMILY = "mistral"
READ_ON = "2026-12-20"

# The request field for reasoning effort. VERIFIED for Mistral Large 4 and Medium 3.5
# (docs.mistral.ai/inference/conversations/reasoning); not documented for the 5-series.
WIRE_FIELD = "reasoning_effort"


# --- fingerprints -----------------------------------------------------------------------

@dataclass(frozen=True)
class Fingerprint:
    id: str
    aliases: tuple
    # Effort levels the model accepts. EMPTY = none documented (NOT the same as "no knob").
    efforts: tuple
    # The effort the vendor applies when the request carries none. None when not documented.
    default_effort: Optional[str]
    context_tokens: int
    # "ga" | "public_preview" | "deprecated", as the vendor page labels it.
    status: str
    # Levels the vendor page says the model does NOT accept.
    rejects: tuple = ()
    # Attribute names NOT confirmed against a vendor page. Read these before trusting a field.
    unverified: tuple = ()


# Floating aliases (`mistral-large`, `mistral-medium-latest`, `codestral-latest`) are deliberately
# NOT mapped: they move to a newer model without notice, so a fingerprint keyed on them would
# silently describe a different model later. This matches the catalogue-refresh branch's choice.
FINGERPRINTS = {
    "mistral-large-4-0": Fingerprint(
        id="mistral-large-4-0", aliases=("mistral-large-4",),
        efforts=("low", "medium", "high"), default_effort="high",
        context_tokens=1_000_000, status="ga",
        rejects=("none", "minimal", "xhigh", "max")),
    "mistral-5-flash": Fingerprint(
        id="mistral-5-flash", aliases=("mistral-5-0-flash",),
        efforts=(), default_effort=None, context_tokens=1_000_000,
        status="public_preview", unverified=("efforts", "default_effort")),
    "mistral-5-nano": Fingerprint(
        id="mistral-5-nano", aliases=("mistral-5-0-nano",),
        efforts=(), default_effort=None, context_tokens=1_000_000,
        status="public_preview", unverified=("efforts", "default_effort")),
    # Deprecated since 2026-10-31 (the vendor says "Use Mistral Large 4"), but still the
    # catalogue's sonnet-tier route target, so a caller can still be served it. Only "high" and
    # "none" appear on the page; whether that is the whole set is not stated.
    "mistral-medium-3.5": Fingerprint(
        id="mistral-medium-3.5", aliases=("mistral-medium-3-5", "mistral-medium-3-5-26-04"),
        efforts=("high", "none"), default_effort=None, context_tokens=256_000,
        status="deprecated", unverified=("efforts", "default_effort")),
}

_PROVIDER_PREFIX = re.compile(r"^[a-z0-9_-]+/")


def _canon(model_id) -> str:
    return _PROVIDER_PREFIX.sub("", str(model_id or "").strip().lower())


_FP_INDEX = {}
for _fp in FINGERPRINTS.values():
    for _name in (_fp.id, *_fp.aliases):
        _FP_INDEX[_name] = _fp


def fingerprint_for(model_id) -> Optional[Fingerprint]:
    """The fingerprint for EXACTLY this model id or a listed alias, or None.

    Exact on purpose: a prefix match would hand `mistral-large-4-0-preview` or a future
    `mistral-5-flash-xl` the flagship's table. Only a vendor prefix (`mistralai/`) is stripped.
    """
    return _FP_INDEX.get(_canon(model_id))


def catalog_gaps() -> list:
    """Fingerprinted ids the price catalogue cannot price or files outside the mistral family.

    Not an error by itself: the 5-series ids are absent until a reviewed catalogue refresh adds
    them. It answers "does every fingerprint have a price" against the live catalogue instead of
    assuming it, and the parity test reports it.
    """
    if not _PRICING:
        return list(FINGERPRINTS)
    gaps = []
    for mid in FINGERPRINTS:
        entry = pricing.resolve_model(mid)
        if entry is None or entry.get("family") != FAMILY \
                or pricing.detect_family(mid) != FAMILY:
            gaps.append(mid)
    return gaps


# --- lifecycle --------------------------------------------------------------------------

@dataclass(frozen=True)
class Deprecation:
    id: str
    # Every id (catalogue id, versioned API id) this notice covers.
    ids: tuple
    deprecated_on: date
    # Retirement date as the vendor's table prints it; None when the page prints none.
    # Whether that day is the first retired day or the last live one is not stated, so
    # `lifecycle` treats it as the first retired day and the boundary day is never pinned.
    retires_on: Optional[date]
    # The model the vendor page names. None when it names none.
    replacement: Optional[str]
    source: str


DEPRECATIONS = (
    Deprecation(
        id="devstral-2", ids=("devstral-2", "devstral-2512"),
        deprecated_on=date(2026, 5, 22), retires_on=date(2026, 7, 31),
        # The vendor names Medium 3.5 here, and Medium 3.5 has itself been deprecated since.
        replacement="mistral-medium-3.5",
        source="docs.mistral.ai/models/devstral-2-25-12"),
    Deprecation(
        id="codestral-2508", ids=("codestral", "codestral-2508"),
        deprecated_on=date(2026, 11, 30), retires_on=date(2026, 12, 31),
        replacement=None, source="docs.mistral.ai/models/codestral-25-08"),
    Deprecation(
        id="mistral-large-3", ids=("mistral-large-3", "mistral-large-2512"),
        deprecated_on=date(2026, 10, 31), retires_on=date(2027, 4, 30),
        replacement="mistral-large-4", source="docs.mistral.ai/models/ (deprecation table)"),
    Deprecation(
        id="mistral-medium-3.5",
        ids=("mistral-medium-3.5", "mistral-medium-3-5", "mistral-medium-3-5-26-04"),
        deprecated_on=date(2026, 10, 31), retires_on=None,
        replacement="mistral-large-4",
        source="docs.mistral.ai/models/mistral-medium-3-5-26-04"),
)

_DEP_INDEX = {}
for _dep in DEPRECATIONS:
    for _name in _dep.ids:
        _DEP_INDEX[_name] = _dep


def deprecation_for(model_id) -> Optional[Deprecation]:
    return _DEP_INDEX.get(_canon(model_id))


def _as_date(today) -> date:
    if today is None:
        return datetime.now(timezone.utc).date()
    if isinstance(today, datetime):
        return today.date()
    if isinstance(today, date):
        return today
    return date.fromisoformat(str(today))


def lifecycle(model_id, today=None) -> str:
    """"current" | "deprecated" | "retired" | "unknown", as of `today` (a date, or ISO text).

    "unknown" means this module holds no record of the id -- not that it is safe. Tests pass an
    explicit `today` so no result depends on the clock.
    """
    d = _as_date(today)
    dep = deprecation_for(model_id)
    if dep is not None:
        if dep.retires_on is not None and d >= dep.retires_on:
            return "retired"
        if d >= dep.deprecated_on:
            return "deprecated"
        return "current"
    return "current" if fingerprint_for(model_id) is not None else "unknown"


def warn_if_deprecated(model_id, today=None) -> Optional[Deprecation]:
    """Emit a `DeprecationWarning` when `model_id` is deprecated or retired as of `today`.

    Returns the record either way it applies, so a caller can log it. A current or unknown id
    warns about nothing: an unrecognised id is not evidence of deprecation.
    """
    state = lifecycle(model_id, today)
    if state not in ("deprecated", "retired"):
        return None
    dep = deprecation_for(model_id)
    when = dep.retires_on.isoformat() if dep.retires_on else "no date given"
    repl = dep.replacement or "none named by the vendor"
    warnings.warn(
        f"{_canon(model_id)} is {state} (deprecated {dep.deprecated_on.isoformat()}, "
        f"retirement {when}); vendor-named replacement: {repl}",
        DeprecationWarning, stacklevel=2)
    return dep


# --- reasoning effort -------------------------------------------------------------------

def caller_effort(body: dict) -> Optional[str]:
    """The effort the caller wrote in `reasoning_effort`, lower-cased, or None.

    Only the top-level field: it is the only spelling Mistral documents. Unlike the xAI route
    there is no nested `reasoning.effort` form here to read.
    """
    if not isinstance(body, dict):
        return None
    v = body.get(WIRE_FIELD)
    if isinstance(v, str) and v.strip():
        return v.strip().lower()
    return None


@dataclass(frozen=True)
class EffortAdvice:
    # The level to keep, or None for "make no claim".
    effort: Optional[str]
    reason: str
    requested: Optional[str]


def advise_effort(model_id, *, requested: Optional[str]) -> EffortAdvice:
    """Validate a reasoning effort for `model_id`. Pure. Never raises and never lowers a level.

    0. No fingerprint: no claim.
    1. A model whose accepted level set is not verified (the 5-series, Medium 3.5): no claim.
       Guessing here would call a real level invalid, or recommend one the API refuses.
    2. A level the vendor page says the model does NOT accept (Large 4 and `max`): no claim,
       and the reason says so. The caller's value is left alone; this module does not rewrite it.
    3. A level the model does not list: no claim, left alone.
    4. A listed level: kept as the caller's own.
    5. No level requested: the vendor default, reported (not injected -- it is what the vendor
       applies anyway).
    """
    fp = fingerprint_for(model_id)
    if fp is None:
        return EffortAdvice(None, "no fingerprint for this model -- no effort claim", requested)
    if "efforts" in fp.unverified or not fp.efforts:
        return EffortAdvice(
            None, f"{fp.id}: accepted effort levels are not documented -- no effort claim",
            requested)
    if requested is None:
        return EffortAdvice(
            fp.default_effort, f"vendor default '{fp.default_effort}' applies", requested)
    if requested in fp.rejects:
        return EffortAdvice(
            None, f"{fp.id} does not accept '{requested}' (vendor reasoning docs) -- left alone",
            requested)
    if requested not in fp.efforts:
        return EffortAdvice(
            None, f"requested effort '{requested}' is not one {fp.id} accepts -- left alone",
            requested)
    return EffortAdvice(requested, f"keeping the caller's own '{requested}'", requested)


# --- harness cells ----------------------------------------------------------------------

@dataclass(frozen=True)
class HarnessCell:
    model: str
    harness: str
    score: float
    benchmark: str
    # The effort the score was reported at, when the source says; None when it does not.
    effort: Optional[str]
    source: str
    verified: bool


# Harness keys follow the gateway's own vocabulary (`claude-code`, `codex`, `grok`, ...). The CLI
# has no Vibe adapter, so `vibe-cli` is introduced here and nowhere else.
_HARNESS_ALIASES = {"vibe": "vibe-cli", "mistral-vibe": "vibe-cli"}

_BRIEF = "owner brief 2026-12-20; not published on docs.mistral.ai"

# A SCORE IS A PROPERTY OF A (MODEL, HARNESS) PAIR. The brief reports one model at 43 in Claude
# Code and 28.3 in Vibe CLI, so a number measured in one harness must never be used for another.
# `harness_score` therefore answers only for a pair it holds and returns None otherwise -- never
# a neighbouring harness's number, never a sibling model's.
HARNESS_CELLS = {
    ("mistral-5-flash", "claude-code"): HarnessCell(
        "mistral-5-flash", "claude-code", 43.0, "Terminal-Bench 4.1", "max", _BRIEF, False),
    ("mistral-5-flash", "vibe-cli"): HarnessCell(
        "mistral-5-flash", "vibe-cli", 28.3, "Terminal-Bench 4.1", None, _BRIEF, False),
}


def harness_score(model_id, harness) -> Optional[HarnessCell]:
    fp = fingerprint_for(model_id)
    h = str(harness or "").strip().lower()
    h = _HARNESS_ALIASES.get(h, h)
    if fp is None or not h:
        return None
    return HARNESS_CELLS.get((fp.id, h))


# --- flat-rate plan billing -------------------------------------------------------------

@dataclass(frozen=True)
class BillingBasis:
    api_cost_applies: bool
    reason: str


# UNVERIFIED. The brief says a Vibe Pro plan includes these two; the vendor pages read name Free,
# Pro and Teams plans and give no price or model list. The one thing they do say is the opposite
# case: Medium 3.5 is NOT included in Free or Pro. Flat membership here is a hypothesis, and the
# default below is that per-token cost APPLIES, so a wrong list can only under-claim a saving.
VIBE_PLAN_MODELS = ("mistral-5-flash", "mistral-5-nano")


def billing_basis(model_id, *, surface, vibe_plan_active: bool) -> BillingBasis:
    """Whether per-token API cost is the right basis for a call. Pure; not wired to any ledger.

    False only when the operator says a Vibe plan is active AND the call ran on the Vibe surface
    AND the model is on the (unverified) plan list. Anything else keeps API cost.
    """
    fp = fingerprint_for(model_id)
    on_vibe = str(surface or "").strip().lower() in ("vibe", "vibe-cli")
    if vibe_plan_active and on_vibe and fp is not None and fp.id in VIBE_PLAN_MODELS:
        return BillingBasis(
            False, f"{fp.id} on the Vibe surface under an active plan (plan list unverified)")
    return BillingBasis(True, "per-token API cost applies")


# --- suggested route map ----------------------------------------------------------------

# A REVERSIBLE DEFAULT, NOT ACTIVE. Nothing reads this; an operator opts in by pinning ids with
# ROUTER_MODEL_* / OPENAI_MODEL_*. Tiers follow price and vendor status together: the cheapest
# model fills haiku, the dearer preview model sonnet, and the GA flagship opus, because a
# correctness-critical request should not be floored on a Public Preview model. The vendor's own
# claim that Nano or Flash outperforms Large 4 is NOT used to re-rank them: it is Mistral's eval.
SUGGESTED_ROUTE_MAP = {
    "haiku": "mistral-5-nano",
    "sonnet": "mistral-5-flash",
    "opus": "mistral-large-4-0",
}


def suggested_route_blockers() -> list:
    """Ids in `SUGGESTED_ROUTE_MAP` the router cannot price.

    This is what makes the map unsafe to activate today. `decide()`'s dollar ceiling returns
    "no ceiling" for an unpriceable model (`_unit_cost` is None), so a caller who named a
    cheaper model could be served a dearer unpriced one with the money invariant silently off.
    """
    return [mid for mid in SUGGESTED_ROUTE_MAP.values() if R._unit_cost(mid) is None]
