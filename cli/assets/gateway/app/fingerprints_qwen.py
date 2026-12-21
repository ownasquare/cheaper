"""Qwen (Alibaba) capability fingerprints, price book, Coding Plan rules and effort presets.

PURE DATA AND PURE HELPERS. No router import, no pricing import, no network, no clock, no
state. `router.decide_qwen()` is the only caller that turns these into a routing decision;
this module answers "what is this model", "what does each provider charge for it right
now" and "may this request use the Coding Plan". Every input that moves (provider quotes,
Coding Plan usage, the retry number) is an ARGUMENT, which is what makes the parity tests
exact.

TWO SHAPES AT ONCE, BECAUSE `dev` HAS BOTH. It exposes the names `router._build_fingerprint`
reads (`VENDOR`, the pattern lists, `CUE_ONLY_GROUPS`) and the ladder
(`RUNGS`, `RUNG_TO_TIER`, `TIER_TO_RUNG`), exactly as `fingerprints_codex.py` does, so Qwen
is registered in the vendor registry and `decide(vendor="qwen")` works. It also carries a
price book, a Coding Plan and effort presets, like `fingerprints_meta.py`, because those do
not fit a tier -> model map; `router.decide_qwen()` is their entry point.

PROVENANCE -- READ BEFORE TRUSTING A NUMBER. Every price, benchmark and plan limit below
was transcribed from the owner-supplied spec "Cheaper Router v2 -- Qwen Capability-Matched
Routing" (pasted 2026-12-20). NONE of it was independently checked: this repository has no
Qwen price feed and no Terminal-Bench harness, and nothing here fetched a provider page.
`AS_OF` / `PROVENANCE` are exported so a report can say so. Where the spec contradicts
itself the contradiction is recorded rather than resolved:

  * qwen3.8-27b has two prices, $0.06/$1.96 (OpenRouter) and $0.50/$3.00 ("list"). Both
    are kept as separate (provider, model) rows; that is the point of the price book.
  * The spec says the 27B "scores higher on Terminal-Bench 2.1" than the closed models.
    Its own table gives 79.775% for the 27B and 86.1% for a *Flash-Next variant*, which is
    a different model, so the table does not support the sentence and no capability claim
    is made from it. An open-weight model is only ever kept on the model the caller named.
  * The Coding Plan's covered-model list is not given, only an exclusion list (Qwen4 Max
    and 3.8 Max). Everything else is treated as covered. That is an ASSUMPTION.
  * Qwen3.8 Max Prime has no benchmark. Its Coding Plan exclusion is inferred from the
    "3.8 Max" family name, not stated.

WHY THESE PRICES ARE NOT IN `model_prices.json`. That file is generated from
`cli/src/peek/models.js`, which says open-weight families (Llama, Qwen, self-hosted
Mistral) are absent on purpose: "the same weights cost 3-12x more on one host than another
-- so pricing them against any one host would invent a number". It is also parity-checked
against `classify.js`. The price book here is keyed on (provider, model), and a live quote
passed to `price_book()` replaces the bundled row for that key. The bundled rows are a
dated fallback, and the route says which basis it used.

TWO RUNGS CARRY THREE TIERS. Qwen has nothing above Qwen4 Max. The spec routes "work the
Claude router would send to Sonnet or Opus" to it and says it is not a substitute for Opus
on jointly constrained multi-file refactors (Terminal-Bench 4.1: 45-49% against the 66% the
spec quotes for Claude Fable 5.2). So `TIER_TARGET` sends haiku to qwen3.8-flash and BOTH
sonnet and opus to qwen4-max, and a hard request served there says it is the top of the
ladder and not an Opus substitute:

    rung    canonical tier    model            note
    flash   haiku             qwen3.8-flash    classification, triage, boilerplate
    max     sonnet AND opus   qwen4-max        the top of the Qwen ladder

The rung is the vendor's name for the canonical tier (`Decision.rung`); it does not say
which same-tier model was picked (an open-weight model the caller named keeps rung `flash`).

WHAT THIS DOES NOT CLAIM. `router.py`'s header records that the regex cascade is a coin
flip at ranking difficulty (AUC 0.517 / 0.499) and that adding patterns was measured not to
help, so the pattern lists below are COPIES of the Claude lists with nothing added -- risk
vocabulary for the downgrade veto, not a difficulty model. No Qwen traffic corpus exists in
this repository, so no ranking gain is claimed.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Mapping, Optional

import fingerprints_claude as _claude

VENDOR = "qwen"
AS_OF = "2026-12-20"
PROVENANCE = ("owner-supplied spec paste (Cheaper Router v2 - Qwen); not verified against "
              "a provider price page or a benchmark harness")

# Ladder, lowest to highest capability. Rank = index; router.py compares canonical tiers,
# never these strings, and resolves a rung to a tier before any comparison.
RUNGS = ("flash", "max")
RUNG_TO_TIER = {"flash": "haiku", "max": "opus"}
TIER_TO_RUNG = {"haiku": "flash", "sonnet": "max", "opus": "max"}

# canonical tier -> the CLOSED model the router may choose for it. Open-weight models are
# never chosen from this map: they are kept when the caller named one (see MODELS).
TIER_TARGET = {"haiku": "qwen3.8-flash", "sonnet": "qwen4-max", "opus": "qwen4-max"}

# --- effort ---------------------------------------------------------------------------
# Qwen's named presets, lowest to highest. The spec gives the 27B exactly this set (plus a
# `thinking` preset that is a mode, not a rung, and is deliberately not ranked here). The
# API models are described as a continuous 1-100 dial; a preset is only a LABEL for a
# point on it and no number is mapped, because the spec gives none. Effort is EMITTED,
# never applied: nothing rewrites the request's own parameters.
EFFORT_LEVELS = ("none", "low", "medium", "xhigh", "max")

# `high` is not a Qwen preset. It is read as `xhigh`, the nearest preset at or above
# `medium` -- an ASSUMPTION, recorded because it decides whether a caller who says "high"
# caps the Qwen4 Max default (xhigh) or not.
EFFORT_ALIASES = {"minimal": "none", "off": "none", "disabled": "none", "false": "none",
                  "0": "none", "high": "xhigh", "extra": "xhigh", "maximum": "max"}

# Qwen's failure mode on hard work is token bloat, not under-thinking (spec), so each
# model's default is the preset it is documented at (`ModelFP.default_effort`) and a retry
# steps DOWN from it, never up. There is deliberately no task-class -> effort table: the
# spec sets the default per MODEL (27B medium, Qwen4 Max xhigh), not per kind of work.

# `task_kind` is an explicit hint, never inferred: the router's own header measured that a
# regex cannot tell how hard a request is, and "classification" is not a vocabulary it
# has. Only `classification` permits no-reasoning on the 27B.
TASK_KINDS = ("classification", "bulk", "implementation")

# --- models ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ModelFP:
    """One Qwen model as the spec describes it (unverified; see PROVENANCE)."""
    id: str
    tier: str                    # the router's own tier: the ceiling this model is read as
    spec_rank: int               # the spec's own "Tier Rank" column
    open_weight: bool
    context_tokens: int
    plan_covered: bool           # False = excluded from the Coding Plan (spec; see above)
    efforts: tuple = ()          # presets the model accepts; () = no effort control
    default_effort: Optional[str] = None
    never_select: bool = False   # the router must not choose it for a new task
    evidence: str = ""           # the spec's benchmark text, verbatim and unverified


MODELS = {m.id: m for m in (
    ModelFP("qwen4-max", "opus", 1, False, 1_000_000, False,
            ("low", "medium", "xhigh"), "xhigh",
            evidence="spec: Terminal-Bench 4.1 45.15-49.49% (xhigh, mini-swe-agent), "
                     "$3.90/test, 34.66M tokens/test, 1h15m"),
    ModelFP("qwen3.8-max-0902", "opus", 2, False, 1_000_000, False,
            ("low", "medium", "xhigh"), "medium", never_select=True,
            evidence="spec: Terminal-Bench 4.1 26.97-37.88%, $12.15/test, 39.16M "
                     "tokens/test, 2h23m -- 'a losing configuration'"),
    ModelFP("qwen3.8-max-prime", "opus", 3, False, 1_000_000, False,
            ("low", "medium", "xhigh"), "medium", never_select=True,
            evidence="spec: not independently measured"),
    ModelFP("qwen3.8-flash", "haiku", 4, False, 1_000_000, True,
            evidence="spec: not measured on 4.1; 86.1% on TB 2.1 is for a Flash-Next variant"),
    ModelFP("qwen3.8-27b", "haiku", 5, True, 1_020_000, True,
            ("none", "low", "medium", "xhigh", "max"), "medium",
            evidence="spec: 5.56% on 4.1 mini-swe; 79.775% on TB 2.1; index 49 with no "
                     "reasoning, 53.7 at low"),
    ModelFP("qwen3-coder-next", "haiku", 6, True, 262_000, True,
            evidence="spec: not measured"),
    ModelFP("qwen3-coder-flash", "haiku", 7, True, 1_000_000, True,
            evidence="spec: not measured"),
    ModelFP("qwen3-coder-480b-a35b", "sonnet", 8, True, 262_000, True,
            evidence="spec: 31.3% vendor-reported, unverified harness"),
    ModelFP("qwen4-35b-a3b", "haiku", 9, True, 1_050_000, True,
            evidence="spec: not measured"),
)}
# The tier each model is READ as (`ModelFP.tier`) is this module's judgement from the spec's
# tier ranks and prices, not a published claim: it is the ceiling a caller naming the model
# is held to.

_PREFIX_RE = re.compile(r"^[a-z0-9_-]+/")
_QWEN_ID_RE = re.compile(r"qwen|qwq", re.IGNORECASE)


def canonical_id(model_id) -> Optional[str]:
    """The table key for a model id, or None when it is not one of the nine.

    Lower-cases and drops a `provider/` prefix (`qwen/qwen3.8-27b`, the way OpenRouter
    spells it), the same normalisation the catalog's own `canonical` applies.
    """
    m = str(model_id or "").lower().strip()
    m = _PREFIX_RE.sub("", m)
    return m if m in MODELS else None


def is_qwen_id(model_id) -> bool:
    """True when the id looks like a Qwen model, listed or not (same test as pricing.py)."""
    return bool(_QWEN_ID_RE.search(str(model_id or "")))


# --- patterns -------------------------------------------------------------------------
# COPIES of the Claude lists with nothing added (see the header). Copies, not aliases: a
# later `.append` here must never mutate the Claude lists.
STRONG_PATTERNS = list(_claude.STRONG_PATTERNS)
WEAK_GROUPS = {g: list(ps) for g, ps in _claude.WEAK_GROUPS.items()}
RISK_CUE_PATTERN = _claude.RISK_CUE_PATTERN
SONNET_PATTERNS = list(_claude.SONNET_PATTERNS)
MULTISTEP_PATTERNS = list(_claude.MULTISTEP_PATTERNS)
CUE_ONLY_GROUPS: frozenset = frozenset()

# --- price book -----------------------------------------------------------------------


@dataclass(frozen=True)
class Quote:
    """$ per million tokens for one model at one provider."""
    provider: str
    model: str
    in_per_m: float
    out_per_m: float
    source: str = "bundled-spec"     # "bundled-spec" | "live"

    def cost(self, in_tok: float, out_tok: float) -> float:
        return (in_tok / 1e6) * self.in_per_m + (out_tok / 1e6) * self.out_per_m


# Rows the spec prices. A provider the spec does not name is "unspecified" and a
# first-party closed-model price is "first-party"; neither is a claim about WHO sells it.
# The 27B's two rows are the spec's own pair.
BUNDLED_QUOTES = (
    Quote("first-party", "qwen4-max", 1.43, 4.28),
    Quote("first-party", "qwen3.8-max-0902", 2.00, 6.00),
    Quote("first-party", "qwen3.8-max-prime", 4.00, 12.00),
    Quote("first-party", "qwen3.8-flash", 0.15, 0.47),
    Quote("openrouter", "qwen3.8-27b", 0.06, 1.96),
    Quote("list", "qwen3.8-27b", 0.50, 3.00),
    Quote("unspecified", "qwen3-coder-next", 0.12, 0.80),
    Quote("unspecified", "qwen3-coder-flash", 0.20, 0.97),
    Quote("unspecified", "qwen3-coder-480b-a35b", 0.30, 1.00),
    Quote("unspecified", "qwen4-35b-a3b", 0.02, 0.15),
)

# The same fixed basket router.py ranks on (1M in / 1M out), so a provider comparison does
# not depend on how long one request happens to be. A caller may pass its own.
DEFAULT_BASKET = (1_000_000, 1_000_000)


def _valid_rate(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0


def price_book(quotes: Optional[Mapping] = None) -> tuple[dict, tuple]:
    """(model -> list of Quote, ignored): the bundled rows with live quotes laid over them.

    `quotes` maps (provider, model) -> (in_per_m, out_per_m). A live quote REPLACES the
    bundled row of the same key and may add a provider the bundle has never heard of --
    that is what "re-price on every request" means in a module with no network. A
    malformed quote is IGNORED and reported in `ignored`, never raised: one bad entry from
    a price feed must not turn every request into a 500, and must not silently become a $0
    price either.
    """
    rows: dict = {(q.provider, q.model): q for q in BUNDLED_QUOTES}
    ignored = []
    for key, val in (quotes or {}).items():
        try:
            provider, model = key
            rate_in, rate_out = val
        except (TypeError, ValueError):
            ignored.append(repr(key))
            continue
        model = canonical_id(model)
        if not (model and isinstance(provider, str) and provider
                and _valid_rate(rate_in) and _valid_rate(rate_out)):
            ignored.append(repr(key))
            continue
        rows[(provider, model)] = Quote(provider, model, float(rate_in), float(rate_out), "live")
    book: dict = {}
    for q in rows.values():
        book.setdefault(q.model, []).append(q)
    for lst in book.values():
        lst.sort(key=lambda q: q.provider)      # a deterministic tie-break
    return book, tuple(ignored)


def cheapest_quote(model: str, book: dict, basket=DEFAULT_BASKET):
    """(best Quote or None, compared) for one model: every provider, cheapest first.

    `compared` is a tuple of (provider, cost) so a route can show its working.
    """
    in_tok, out_tok = basket
    qs = book.get(model) or []
    ranked = sorted(((q.cost(in_tok, out_tok), q.provider, q) for q in qs),
                    key=lambda t: (t[0], t[1]))
    if not ranked:
        return None, ()
    return ranked[0][2], tuple((p, c) for c, p, _ in ranked)


def unit_cost(model: str, book: dict, basket=DEFAULT_BASKET) -> Optional[float]:
    """The cheapest provider's basket cost for a model, or None when it has no price."""
    best, compared = cheapest_quote(model, book, basket)
    return compared[0][1] if best is not None else None


# --- the Coding Plan ------------------------------------------------------------------
# A flat-rate subscription, and a routing CONSTRAINT rather than a model: it has its own
# quota, it only works inside three harnesses, and it forbids direct API calls (all spec).
CODING_PLAN_LIMITS = {"five_hour": 6_000, "week": 45_000, "month": 90_000}
CODING_PLAN_PRICE_PER_MONTH = 50
CODING_PLAN_HARNESSES = ("claude-code", "codex", "cline")


@dataclass(frozen=True)
class CodingPlan:
    """One Coding Plan request's context. The CALLER owns the counters and the window
    rollover: this module reads them and decides nothing about time."""
    harness: Optional[str] = None
    used_five_hour: int = 0
    used_week: int = 0
    used_month: int = 0


def plan_refusals(plan: CodingPlan, model_id: str) -> list:
    """Every reason a Coding Plan request cannot go to `model_id`; [] means it may.

    All reasons are returned, not the first: an operator fixing the harness should learn
    in the same message that the model is excluded too.
    """
    out = []
    harness = (plan.harness or "").strip().lower()
    if harness not in CODING_PLAN_HARNESSES:
        out.append(f"Coding Plan bans direct API calls: harness {plan.harness!r} is not one "
                   f"of {', '.join(CODING_PLAN_HARNESSES)}")
    m = MODELS.get(model_id)
    if m is not None and not m.plan_covered:
        out.append(f"{model_id} is excluded from the Coding Plan (Qwen4 Max and 3.8 Max "
                   f"are not covered)")
    for window, used in (("five_hour", plan.used_five_hour), ("week", plan.used_week),
                         ("month", plan.used_month)):
        limit = CODING_PLAN_LIMITS[window]
        if used >= limit:
            out.append(f"Coding Plan {window} quota exhausted ({used}/{limit} requests)")
    return out


# --- harness advice -------------------------------------------------------------------
# Qwen Code burns 141k-182k tokens per solved task with ~20k tokens of startup overhead
# (spec, Terminal-Bench evidence, unverified). Advisory only: the request still routes.
QWEN_CODE_HARNESS = "qwen-code"
QWEN_CODE_NOTE = ("harness 'qwen-code' used ~141k-182k tokens per solved task with ~20k "
                  "startup overhead (spec, unverified): prefer a third-party harness with "
                  "proven cache behaviour for open-weight Qwen")


# --- effort ---------------------------------------------------------------------------

def normalize_effort(value) -> Optional[str]:
    """A Qwen preset, or None when the caller said nothing usable.

    None and `none` are different on purpose: None is "no ceiling was set", `none` is
    "the caller asked for no reasoning", and only the second can trigger the 27B override.
    """
    if value is None:
        return None
    t = str(value).strip().lower()
    t = EFFORT_ALIASES.get(t, t)
    return t if t in EFFORT_LEVELS else None


def requested_effort(body: dict) -> Optional[str]:
    """The effort preset the caller asked for, read from the same fields app.py reads."""
    if not isinstance(body, dict):
        return None
    if body.get("reasoning_effort"):
        return normalize_effort(body["reasoning_effort"])
    r = body.get("reasoning")
    if isinstance(r, dict) and r.get("effort"):
        return normalize_effort(r["effort"])
    th = body.get("thinking")
    if isinstance(th, dict) and (th.get("type") == "enabled" or th.get("budget_tokens")):
        bt = th.get("budget_tokens") or 0
        return "xhigh" if bt >= 8000 else "medium" if bt >= 2000 else "low"
    return None


def _ord(level: str) -> int:
    return EFFORT_LEVELS.index(level)


def effort_for(model_id: str, requested: Optional[str], attempt: int = 0,
               task_kind: Optional[str] = None) -> tuple[Optional[str], tuple]:
    """(effort, notes) for the chosen model.

    Order matters and is the reverse of how a reader might expect: retry step-down first,
    then the caller's ceiling, then the one spec-mandated OVERRIDE. The override is the
    only place the emitted effort may exceed the caller's -- a caller who asked for no
    reasoning on a 27B and is not doing classification is served `low` -- and it is logged
    in `notes`, because it is the single exception to "never spend more than asked".
    """
    m = MODELS.get(model_id)
    if m is None or not m.efforts:
        return None, ()
    notes = []
    levels = [lv for lv in EFFORT_LEVELS if lv in m.efforts]
    floor_level = next(lv for lv in levels if lv != "none")      # lowest real reasoning step
    eff = m.default_effort
    if attempt and attempt > 0:
        live = [lv for lv in levels if lv != "none"]
        stepped = live[max(live.index(eff) - int(attempt), 0)]
        if stepped != eff:
            notes.append(f"retry {int(attempt)}: effort stepped down {eff} -> {stepped} "
                         f"(Qwen fails by token bloat on hard tasks, not by under-thinking)")
        eff = stepped
    if requested is not None and requested != "none" and _ord(eff) > _ord(requested):
        capped = [lv for lv in levels if lv != "none" and _ord(lv) <= _ord(requested)]
        eff2 = capped[-1] if capped else floor_level
        notes.append(f"effort capped to the caller's own '{requested}' -> {eff2}")
        eff = eff2
    if requested == "none":
        if "none" in levels and task_kind == "classification":
            eff = "none"
        else:
            if "none" in levels:
                notes.append(f"no-reasoning override: {model_id} at 'none' scores below its "
                             f"'low' preset (spec: index 49 vs 53.7), so anything beyond "
                             f"classification is served '{floor_level}'")
            else:
                notes.append(f"{model_id} has no no-reasoning preset: served '{floor_level}'")
            eff = floor_level
    return eff, tuple(notes)
