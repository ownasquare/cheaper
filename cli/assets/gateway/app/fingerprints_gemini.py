"""Gemini / Antigravity capability fingerprints and the Gemini routing decision.

Pure Python, no network, no file I/O, no global mutable state: every input that changes
the answer (credential path, Antigravity plan, quota-meter reading, date, per-account
error history) is an EXPLICIT argument, so the decision is unit-testable and nothing is
inferred about the caller's account.

WHERE THE FACTS COME FROM. Every number in `MODELS`, `PLAN_MODELS` and `PRICE_*` below was
supplied by the owner in "Cheaper Router v2 -- Gemini / Antigravity Capability-Matched
Routing" (2026-12-20). They post-date the author's training data and were NOT independently
verified against Google's documentation. The ONE fact cross-checked against another source
in this repo is the Gemini 3.8 Flash price step (0.75/3.75 -> 1.50/7.50 on 2027-01-01),
which `model_prices.json` also carries; a test pins the two together. Anything the spec
did not state is listed in `UNSPECIFIED` rather than guessed silently.

THIS IS THE FIRST VENDOR FINGERPRINT MODULE. The spec describes `fingerprints_claude.py`,
`fingerprints_codex.py` and `fingerprints_grok.py` as siblings; none exists on any ref of
this repository (checked: `git ls-tree` over every remote branch). Claude routing lives in
`router.py` as the haiku/sonnet/opus cascade. So this module defines the shape rather than
following one, and `router.decide_for_vendor` is the only seam into it.

BAND IS NOT A CATALOG TIER. `GeminiDecision.tier` is a coarse capability band (opus /
sonnet / haiku) so the object satisfies the `Decision` contract that metrics consumers
read. It is NOT `pricing.model_tier()`, which catalogues `*-flash` as 'sonnet' by price.
This module does not re-tier the catalog; the band exists only here.

EVERY REASON STRING IS A REPORT, NEVER A VERDICT. The task classifier below is a short
regex list over the latest user turn. The repo's own measurement of the Claude cascade
(router.py header: AUC ~0.5 against real difficulty) is the honest prior for any such
classifier. It picks up unambiguous vocabulary and nothing more, so a caller that has a
better signal (a live Flash-Low triage pass) passes it as `GeminiContext.task_class`.
"""

from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass, field
from typing import Optional

import router as _router
from router import Decision, RouterConfig

try:  # catalog price for Gemini ids this module has no fingerprint for
    from pricing import cost_of_model as _catalog_cost  # type: ignore
except Exception:  # pragma: no cover - import-order safety
    _catalog_cost = None

# ---------------------------------------------------------------------------
# Model ids
# ---------------------------------------------------------------------------
CARBON = "gemini-4-carbon"
NEON = "gemini-4-neon"
HELIUM = "gemini-helium"
HYDROGEN = "gemini-4-hydrogen"
FLASH = "gemini-3.8-flash"
ORCHESTRATOR = "gemini-pro-orchestrator"
ARGON = "gemini-4-argon"

# Retirement alias map. Argon requests have been served by Carbon since 2026-11-30.
RETIRED_ALIASES = {ARGON: CARBON}
ARGON_RETIRED_ON = "2026-11-30"

# Effort axis. `minimal` is SDK-only (no CLI equivalent) and is accepted on input only.
EFFORTS = ("low", "medium", "high", "xhigh")
_EFFORT_RANK = {"minimal": 0, "low": 1, "medium": 2, "high": 3, "xhigh": 4, "max": 5}
_EFFORT_ALIASES = {
    "minimal": "minimal", "low": "low", "medium": "medium", "med": "medium",
    "high": "high", "xhigh": "xhigh", "x-high": "xhigh", "extra": "xhigh",
    "extra_high": "xhigh", "extra-high": "xhigh", "extrahigh": "xhigh", "max": "max",
}

_BEGINNING = "0000-01-01"

# name -> capability. `schedule` is [(effective_from, in_per_M, out_per_M)] ascending;
# `weight` is the Antigravity quota multiplier schedule [(effective_from, multiplier)].
MODELS: dict = {
    CARBON: dict(
        rank=1, band="opus", role="planner",
        schedule=[(_BEGINNING, 2.0, 10.0), ("2026-12-01", 4.0, 20.0)],
        weight=[(_BEGINNING, 1.0), ("2026-12-01", 3.0)],
        efforts=("low", "medium", "high"), default_effort="medium",
        ctx_api=1_000_000, ctx_antigravity=None,
    ),
    NEON: dict(
        rank=2, band="opus", role="default workhorse",
        schedule=[(_BEGINNING, 3.0, 15.0)], weight=[(_BEGINNING, 1.0)],
        efforts=("low", "medium", "high", "xhigh"), default_effort="medium",
        ctx_api=1_000_000, ctx_antigravity=512_000,
    ),
    HELIUM: dict(
        rank=3, band="sonnet", role="efficiency",
        schedule=[(_BEGINNING, 1.5, 7.5)], weight=[(_BEGINNING, 1.0)],
        efforts=("low", "medium", "high", "xhigh"), default_effort="high",
        ctx_api=1_000_000, ctx_antigravity=512_000,
    ),
    HYDROGEN: dict(
        rank=4, band="sonnet", role="executor",
        schedule=[(_BEGINNING, 1.5, 7.5)], weight=[(_BEGINNING, 1.0)],
        efforts=("low", "medium", "high", "xhigh"), default_effort=None,
        ctx_api=1_000_000, ctx_antigravity=512_000,
    ),
    FLASH: dict(
        # Mirrors the catalog's own window for this id (model_prices.json): introductory
        # rate 2026-09-01 .. 2026-12-31, list price outside it. test_router_gemini_parity
        # pins this schedule to pricing.cost_of_model so the two cannot drift.
        rank=5, band="haiku", role="triage",
        schedule=[(_BEGINNING, 1.5, 7.5), ("2026-09-01", 0.75, 3.75),
                  ("2027-01-01", 1.5, 7.5)],
        weight=[(_BEGINNING, 1.0)],
        efforts=("low",), default_effort="low",
        ctx_api=1_000_000, ctx_antigravity=None,
    ),
}

# Dated cost facts, listed so a reader (and a test) can see every cliff in one place.
PRICE_EVENTS = (
    dict(id="carbon-api-price-doubling", model=CARBON, effective="2026-12-01",
         detail="Carbon API price $2/$10 -> $4/$20 per 1M"),
    dict(id="carbon-antigravity-3x-quota", model=CARBON, effective="2026-12-01",
         detail="Carbon quota weight inside Antigravity 1x -> 3x (effective $12/$60)"),
    dict(id="flash-intro-window-opens", model=FLASH, effective="2026-09-01",
         detail="Gemini 3.8 Flash introductory $0.75/$3.75 per 1M"),
    dict(id="flash-price-doubling", model=FLASH, effective="2027-01-01",
         detail="Gemini 3.8 Flash price doubles to $1.50/$7.50 per 1M; Flash as a "
                "SOLVER stops being cheaper than Hydrogen from this date"),
)

# Antigravity plan -> models the plan can reach. Free / AI Plus is the spec's "Hydrogen
# only"; Pro and Ultra list "everything". `api` credentials are not plan-gated.
PLAN_MODELS = {
    "free": frozenset({HYDROGEN}),
    "plus": frozenset({HYDROGEN}),
    "pro": frozenset({CARBON, NEON, HELIUM, HYDROGEN, FLASH, ORCHESTRATOR}),
    "ultra": frozenset({CARBON, NEON, HELIUM, HYDROGEN, FLASH, ORCHESTRATOR}),
}
PLANS = tuple(PLAN_MODELS)

# Facts the spec did not state that this module had to decide. Surfaced, not buried.
UNSPECIFIED = (
    "Helium and Flash availability on Pro/Ultra is assumed (spec: 'everything'); Free/Plus "
    "are Hydrogen-only per spec.",
    "Hydrogen has no stated default thinking level; Carbon's Antigravity context cap and "
    "Flash's are unstated, so no cap is enforced for them.",
    "carbon_guard_frac (0.85) and xhigh demote_after (2) are tuning defaults chosen here.",
    "Orchestrator unit cost is planner+executor on one basket: a conservative upper bound.",
)

# ---------------------------------------------------------------------------
# Task classes and the routing table (spec section 6)
# ---------------------------------------------------------------------------
TRIAGE, IMPLEMENT, REPO_ITERATION, PLAN, HARD, ORCHESTRATE = (
    "triage", "implement", "repo_iteration", "plan", "hard", "orchestrate")
TASK_CLASSES = (TRIAGE, IMPLEMENT, REPO_ITERATION, PLAN, HARD, ORCHESTRATE)

# class -> ordered [(model, effort)] preference. The first entry the account can reach
# (plan, credential, demotions) is served; later entries are the stated fallbacks.
ROUTE_TABLE = {
    TRIAGE: [(HYDROGEN, "low")],
    IMPLEMENT: [(HYDROGEN, "medium")],
    REPO_ITERATION: [(HELIUM, "xhigh"), (HYDROGEN, "xhigh")],
    PLAN: [(CARBON, "high"), (NEON, "xhigh"), (HYDROGEN, "xhigh")],
    HARD: [(NEON, "xhigh"), (CARBON, "high"), (HYDROGEN, "xhigh")],
}

_PLANNING = re.compile(
    r"\b(?:design|architect(?:ure|ing)?|roadmap|trade-?offs?|decompos\w*|"
    r"plan (?:the|a|an|for|out)|migration plan)\b", re.I)
_DEPTH = re.compile(
    r"\b(?:prove|provably|formal(?:ly)?|root[- ]cause|race condition|deadlock\w*|"
    r"memory[- ]order|aba problem|lock[- ]free|subtle)\b", re.I)
_REPO_WIDE = re.compile(
    r"\b(?:across|throughout|entire|whole|every|all)\b[^.\n]{0,40}\b"
    r"(?:repo(?:sitory)?|codebase|files|modules|services|packages)\b|"
    r"\b(?:repo|codebase)[- ]wide\b|\bre-?read\b", re.I)


# ---------------------------------------------------------------------------
# Inputs: context, per-account state, decision
# ---------------------------------------------------------------------------
@dataclass
class AccountState:
    """Per-account error history. The CALLER owns persistence; this module only reads
    and updates the object it is handed. `xhigh_demoted` is the 'fingerprint update'
    the spec asks for after a persistent THINKING_LEVEL_XHIGH 400."""
    xhigh_400_counts: dict = field(default_factory=dict)
    xhigh_demoted: set = field(default_factory=set)
    orchestrator_handoff_failed: bool = False
    demote_after: int = 2


@dataclass
class GeminiContext:
    credential: str = "api"               # "api" | "antigravity" -- tracked per request
    plan: Optional[str] = None            # required when credential == "antigravity"
    task_class: Optional[str] = None      # a better signal than the regex, e.g. Flash-Low
    est_input_tokens: Optional[int] = None
    api_fallback_available: bool = False  # an API-key credential exists for long context
    carbon_weekly_used_frac: Optional[float] = None
    carbon_guard_frac: float = 0.85
    flash_solver: bool = False            # OFF: spec says Flash is a routing input
    orchestrator_planner: str = CARBON
    at: Optional[str] = None              # YYYY-MM-DD; default today
    state: Optional[AccountState] = None


@dataclass
class GeminiDecision(Decision):
    """A `Decision` (tier None => passthrough) plus the Gemini-specific report.

    When `tier` is None Cheaper claims no routing saving, but `model` may still be a
    CORRECTED id (an Argon alias, a Carbon-xhigh redirect): see `corrections`."""
    effort: Optional[str] = None
    credential: str = "api"
    task_class: Optional[str] = None
    corrections: tuple = ()
    steps: tuple = ()                     # ((model, effort), ...) when sequential
    effective_rates: Optional[dict] = None
    quota_weight: float = 1.0

    @property
    def passthrough(self) -> bool:
        return self.tier is None


# ---------------------------------------------------------------------------
# Model ids, effort, price
# ---------------------------------------------------------------------------
def _today() -> str:
    return _dt.date.today().isoformat()


def resolve_model_id(model_id) -> tuple[str, Optional[str]]:
    """Canonical id plus a note when a retirement alias fired. `models/` prefixes (the
    Google API form) and case are normalised. Unknown ids come back unchanged."""
    raw = str(model_id or "").strip()
    m = raw.lower()
    if m.startswith("models/"):
        m = m[len("models/"):]
    if m in RETIRED_ALIASES:
        return RETIRED_ALIASES[m], (
            f"'{m}' was retired {ARGON_RETIRED_ON}; Google serves it as "
            f"'{RETIRED_ALIASES[m]}'")
    return (m if m else raw), None


def normalize_effort(value) -> Optional[str]:
    if value is None:
        return None
    return _EFFORT_ALIASES.get(str(value).strip().lower().replace(" ", "_"))


def requested_effort(body: dict) -> Optional[str]:
    """The thinking level the caller asked for (OpenAI-style, Google SDK or CLI form).
    Measure-only: nothing here rewrites the request."""
    if not isinstance(body, dict):
        return None
    cands = [body.get("reasoning_effort"), body.get("thinking_level"),
             body.get("thinkingLevel")]
    r = body.get("reasoning")
    if isinstance(r, dict):
        cands.append(r.get("effort"))
    for key in ("generationConfig", "generation_config"):
        gc = body.get(key)
        if isinstance(gc, dict):
            tc = gc.get("thinkingConfig") or gc.get("thinking_config")
            if isinstance(tc, dict):
                cands += [tc.get("thinkingLevel"), tc.get("thinking_level")]
    for c in cands:
        e = normalize_effort(c)
        if e:
            return e
    return None


def _scheduled(schedule, at: str):
    cur = schedule[0]
    for row in schedule:
        if at >= row[0]:
            cur = row
    return cur


def quota_weight(model: str, credential: str, at: Optional[str] = None) -> float:
    """Antigravity quota multiplier. 1.0 on the API and for every model without a stated
    weight. Carbon is 3x from 2026-12-01 -- the highest-severity Gemini cost fact."""
    spec = MODELS.get(model)
    if credential != "antigravity" or not spec:
        return 1.0
    return float(_scheduled(spec["weight"], at or _today())[1])


def effective_rates(model: str, credential: str = "api",
                    at: Optional[str] = None) -> Optional[dict]:
    """{'in','out','weight','basis'} in quota-equivalent dollars per 1M tokens, or None
    when the model has no fingerprint here. Inside Antigravity the API price is
    multiplied by the quota weight, so Carbon reads $12/$60, not $4/$20."""
    spec = MODELS.get(model)
    if not spec:
        return None
    at = at or _today()
    _, pin, pout = _scheduled(spec["schedule"], at)
    w = quota_weight(model, credential, at)
    return dict(**{"in": pin * w, "out": pout * w}, weight=w,
                basis=f"api ${pin}/${pout} x quota weight {w} ({credential}, {at})")


def cost_of(model: str, in_tok: float = 0.0, out_tok: float = 0.0,
            credential: str = "api", at: Optional[str] = None) -> Optional[float]:
    r = effective_rates(model, credential, at)
    if r is None:
        return None
    return (in_tok / 1e6) * r["in"] + (out_tok / 1e6) * r["out"]


def upcoming_price_events(at: Optional[str] = None) -> list:
    at = at or _today()
    return [e for e in PRICE_EVENTS if e["effective"] > at]


_BASKET = dict(in_tok=1_000_000, out_tok=1_000_000)


def _unit_cost(model: str, credential: str, at: str) -> Optional[float]:
    """Cost on the same fixed basket router.py ranks with (never the live request)."""
    if model == ORCHESTRATOR:
        return None  # priced as its two legs by the caller
    c = cost_of(model, credential=credential, at=at, **_BASKET)
    if c is not None:
        return c
    if credential == "api" and _catalog_cost is not None:
        try:  # a Gemini id this module has no fingerprint for: use the catalog
            return _catalog_cost(model, at=at, **_BASKET)
        except Exception:
            return None
    return None  # antigravity weight unknown for an unfingerprinted id: no claim


# ---------------------------------------------------------------------------
# Capability, clamping and account state
# ---------------------------------------------------------------------------
def max_effort(model: str, state: Optional[AccountState] = None) -> Optional[str]:
    spec = MODELS.get(model)
    if not spec:
        return None
    efforts = spec["efforts"]
    if state and model in state.xhigh_demoted:
        efforts = tuple(e for e in efforts if e != "xhigh")
    return efforts[-1]


def clamp_effort(model: str, effort: Optional[str],
                 state: Optional[AccountState] = None) -> tuple:
    """(model, effort, correction-or-None). Enforces the per-model ceilings:

    * Carbon has no xhigh: an xhigh/max request is REDIRECTED to Neon xhigh.
    * Orchestrator has no effort control: the axis is bypassed (effort None).
    * Flash is effectively low only.
    * A model whose xhigh the account demoted is capped at high.
    * `minimal` is SDK-only; it passes through for models that accept `low`.
    """
    if model == ORCHESTRATOR:
        if effort:
            return model, None, ("Orchestrator effort is not adjustable; "
                                 f"requested effort '{effort}' ignored")
        return model, None, None
    spec = MODELS.get(model)
    if not spec or effort is None:
        return model, effort, None
    rank = _EFFORT_RANK.get(effort)
    if rank is None:
        return model, effort, None
    if model == CARBON and rank >= _EFFORT_RANK["xhigh"]:
        if state and NEON in state.xhigh_demoted:
            return model, "high", (f"Carbon has no '{effort}' and Neon's xhigh is "
                                   "demoted for this account; kept Carbon at high")
        return NEON, "xhigh", (f"Carbon tops out at high; '{effort}' redirected to "
                               "Neon xhigh (the model that has it)")
    ceiling = max_effort(model, state)
    if rank > _EFFORT_RANK[ceiling]:
        why = ("xhigh demoted for this account after repeated 400s"
               if state and model in state.xhigh_demoted
               else f"{model} publishes no '{effort}'")
        return model, ceiling, f"effort '{effort}' clamped to '{ceiling}': {why}"
    return model, effort, None


def record_xhigh_400(state: AccountState, model: str) -> bool:
    """Count one THINKING_LEVEL_XHIGH 400. Returns True when this crossed the demote
    threshold, i.e. the model's xhigh is now off for the account."""
    n = state.xhigh_400_counts.get(model, 0) + 1
    state.xhigh_400_counts[model] = n
    if n >= state.demote_after and model not in state.xhigh_demoted:
        state.xhigh_demoted.add(model)
        return True
    return False


def record_orchestrator_handoff_400(state: AccountState) -> None:
    state.orchestrator_handoff_failed = True


def retry_without_xhigh(decision: GeminiDecision, status: int,
                        state: AccountState) -> Optional[GeminiDecision]:
    """On a 400 for an xhigh call: log (in the reason), retry at High, count it. Returns
    the retry decision, or None when this error is not an xhigh 400."""
    if status != 400 or decision.effort != "xhigh" or decision.passthrough:
        return None
    demoted = record_xhigh_400(state, decision.model)
    note = (f"THINKING_LEVEL_XHIGH 400 on {decision.model}; retrying at high"
            + ("; xhigh now demoted for this account" if demoted else ""))
    return GeminiDecision(
        tier=decision.tier, model=decision.model, reason=f"{decision.reason}; {note}",
        effort="high", credential=decision.credential, task_class=decision.task_class,
        corrections=decision.corrections + (note,), effective_rates=decision.effective_rates,
        quota_weight=decision.quota_weight)


def _reachable(model: str, ctx: GeminiContext) -> bool:
    if ctx.credential != "antigravity":
        return True
    return model in PLAN_MODELS.get(ctx.plan or "", frozenset())


# ---------------------------------------------------------------------------
# Task classification (a report, not a verdict)
# ---------------------------------------------------------------------------
def gemini_text(body: dict) -> str:
    """The latest human user turn, in either the `messages` shape the gateway already
    normalises to or Google's native `contents/parts` shape."""
    if body.get("messages"):
        return _router.routable_text(body)
    for item in reversed(body.get("contents") or []):
        if isinstance(item, dict) and item.get("role", "user") == "user":
            return "\n".join(str(p.get("text", "")) for p in item.get("parts") or []
                             if isinstance(p, dict))
    return ""


def classify_task(text: str, cfg: RouterConfig) -> tuple[str, str]:
    """(task_class, report). Reuses the Claude router's hard-signal detector so the two
    vendors agree on what 'correctness-critical' vocabulary is."""
    _, content_reason, hard = _router._content_tier(text, cfg)
    depth = _DEPTH.search(text)
    planning = _PLANNING.search(text)
    if hard and depth:
        return HARD, f"risk vocabulary + depth cue /{depth.group(0)}/ ({content_reason})"
    if planning:
        return PLAN, f"planning cue /{planning.group(0)}/"
    if hard:
        return HARD, f"risk vocabulary ({content_reason})"
    wide = _REPO_WIDE.search(text)
    if wide:
        return REPO_ITERATION, f"repo-wide cue /{wide.group(0)[:40]}/"
    tier, reason, _ = _router._content_tier(text, cfg)
    if tier == "haiku":
        return TRIAGE, f"no risk/planning/repo-wide cue ({reason})"
    return IMPLEMENT, f"moderate signals ({reason})"


# ---------------------------------------------------------------------------
# The decision
# ---------------------------------------------------------------------------
def _passthrough(body: dict, model: str, reason: str, ctx: GeminiContext,
                 corrections=(), task_class=None, effort=None) -> GeminiDecision:
    return GeminiDecision(
        tier=None, model=model or (body.get("model") or ""), reason=reason,
        effort=effort, credential=ctx.credential, task_class=task_class,
        corrections=tuple(corrections))


def _served(model, effort, reason, ctx, at, task_class, corrections, steps=()):
    return GeminiDecision(
        tier=MODELS[model]["band"] if model in MODELS else "opus", model=model,
        reason=reason, effort=effort, credential=ctx.credential, task_class=task_class,
        corrections=tuple(corrections), steps=tuple(steps),
        effective_rates=effective_rates(model, ctx.credential, at),
        quota_weight=quota_weight(model, ctx.credential, at))


def _candidates(task_class, ctx, at):
    """Ordered (model, effort, note) the class prefers, after the cost guard and the
    Flash-solver rule. Reachability and effort demotion are applied by the caller."""
    cands = [(m, e, None) for m, e in ROUTE_TABLE[task_class]]
    if task_class == TRIAGE and ctx.flash_solver:
        fl = _unit_cost(FLASH, ctx.credential, at)
        hy = _unit_cost(HYDROGEN, ctx.credential, at)
        if fl is not None and hy is not None and fl < hy:
            cands.insert(0, (FLASH, "low",
                             f"Flash solver on a triage-class task: ${fl:g} vs Hydrogen "
                             f"${hy:g} per 1M/1M basket at {at}"))
        else:
            cands[0] = (cands[0][0], cands[0][1],
                        f"Flash solver requested but not cheaper than Hydrogen at {at} "
                        "(see flash-price-doubling event)")
    if (task_class == PLAN and ctx.credential == "antigravity"
            and ctx.carbon_weekly_used_frac is not None
            and ctx.carbon_weekly_used_frac >= ctx.carbon_guard_frac):
        cands = [(NEON, "xhigh",
                  f"Carbon weekly meter at {ctx.carbon_weekly_used_frac:.0%} >= "
                  f"{ctx.carbon_guard_frac:.0%} guard (3x quota weight): Neon xhigh "
                  "preferred over Carbon"),
                 *[c for c in cands if c[0] != NEON]]
    return cands


def decide_gemini(body: dict, cfg: RouterConfig,
                  ctx: Optional[GeminiContext] = None) -> GeminiDecision:
    """Choose model + thinking level for a request that names a Gemini model.

    Invariants kept from router.decide(): the requested model is a spend CEILING unless
    `cfg.allow_upgrade_above_requested`; an unprovable ceiling is a passthrough; the only
    text read is the latest user turn."""
    ctx = ctx or GeminiContext()
    at = ctx.at or _today()
    state = ctx.state
    requested, alias_note = resolve_model_id(body.get("model"))
    corrections = [alias_note] if alias_note else []
    req_eff = requested_effort(body)

    if ctx.credential not in ("api", "antigravity"):
        return _passthrough(body, requested, f"unknown credential path "
                            f"'{ctx.credential}' -- passthrough", ctx, corrections)
    if ctx.credential == "antigravity" and ctx.plan not in PLAN_MODELS:
        return _passthrough(
            body, requested, "Antigravity credential with no known plan: the routable "
            "set is not inferred -- passthrough", ctx, corrections)

    # Normalise the REQUEST first, so a passthrough still forwards a valid one.
    requested, req_eff, c = clamp_effort(requested, req_eff, state)
    if c:
        corrections.append(c)

    # --- task class -----------------------------------------------------------------
    text = gemini_text(body)
    explicit_orch = requested == ORCHESTRATOR
    if ctx.task_class in TASK_CLASSES:
        task_class, why = ctx.task_class, "caller-supplied task class (e.g. a triage pass)"
    elif explicit_orch:
        task_class, why = ORCHESTRATE, "request names the Orchestrator"
    else:
        task_class, why = classify_task(text, cfg)
    base = f"{task_class}: {why}"

    # --- requested-model spend ceiling ---------------------------------------------
    req_cost = None
    if requested == ORCHESTRATOR:
        planner, _, _ = clamp_effort(resolve_model_id(ctx.orchestrator_planner)[0], "high")
        legs = [_unit_cost(planner, ctx.credential, at),
                _unit_cost(HYDROGEN, ctx.credential, at)]
        req_cost = None if None in legs else sum(legs)
    else:
        req_cost = _unit_cost(requested, ctx.credential, at)
    ceiling_on = not cfg.allow_upgrade_above_requested
    if ceiling_on and req_cost is None:
        return _passthrough(
            body, requested, f"{base}; requested model has no provable price on the "
            f"'{ctx.credential}' path, so no ceiling can be applied -- passthrough",
            ctx, corrections, task_class, req_eff)

    # --- Orchestrator ---------------------------------------------------------------
    if task_class == ORCHESTRATE:
        if ctx.credential != "antigravity" or ORCHESTRATOR not in PLAN_MODELS[ctx.plan]:
            return _passthrough(
                body, requested, f"{base}; Orchestrator needs an Antigravity Pro/Ultra "
                "credential -- passthrough", ctx, corrections, task_class)
        planner = resolve_model_id(ctx.orchestrator_planner)[0]
        if planner not in (CARBON, NEON):
            planner = CARBON
        if state and state.orchestrator_handoff_failed:
            steps = ((planner, "high"), (HYDROGEN, "high"))
            return _served(planner, "high",
                           f"{base}; Orchestrator plan->execute handoff 400 recorded, "
                           f"falling back to sequential {planner} high then Hydrogen high",
                           ctx, at, task_class, corrections, steps)
        # Effort is never set on the Orchestrator.
        return _served(ORCHESTRATOR, None, f"{base}; planner={planner}, effort not set "
                       "(not adjustable)", ctx, at, task_class, corrections)

    # --- walk the class's preference list -------------------------------------------
    skipped = []
    for model, effort, note in _candidates(task_class, ctx, at):
        if not _reachable(model, ctx):
            skipped.append(f"{model} not on plan '{ctx.plan}'")
            continue
        m2, e2, c = clamp_effort(model, effort, state)
        if m2 != model and not _reachable(m2, ctx):
            skipped.append(f"{m2} not on plan '{ctx.plan}'")
            continue
        model, effort = m2, e2
        reasons = [base] + ([note] if note else []) + skipped
        if c:
            reasons.append(c)
        # effort is also a no-upgrade ceiling against what the caller asked for
        if (ceiling_on and req_eff and effort
                and _EFFORT_RANK.get(effort, 0) > _EFFORT_RANK.get(req_eff, 9)):
            reasons.append(f"effort capped from '{effort}' to requested '{req_eff}' "
                           "(upgrades disabled)")
            effort = req_eff
            model, effort, _ = clamp_effort(model, effort, state)
        # context cap on Antigravity
        cap = MODELS[model]["ctx_antigravity"] if ctx.credential == "antigravity" else None
        if cap and ctx.est_input_tokens and ctx.est_input_tokens > cap:
            if ctx.api_fallback_available:
                reasons.append(f"~{ctx.est_input_tokens} input tokens exceed the {cap} "
                               "Antigravity cap; serving on the API credential")
                ctx = GeminiContext(**{**ctx.__dict__, "credential": "api"})
            else:
                return _passthrough(
                    body, requested, f"{'; '.join(reasons)}; ~{ctx.est_input_tokens} input "
                    f"tokens exceed the {cap} Antigravity cap and no API credential is "
                    "available -- passthrough", ctx, corrections, task_class, req_eff)
        cand_cost = _unit_cost(model, ctx.credential, at)
        if ceiling_on and cand_cost is not None and cand_cost > req_cost:
            return _passthrough(
                body, requested, f"{'; '.join(reasons)}; {model} costs ${cand_cost:g} > "
                f"requested {requested} ${req_cost:g} per 1M/1M basket on "
                f"'{ctx.credential}' -- passthrough (upgrades disabled)",
                ctx, corrections, task_class, req_eff)
        return _served(model, effort, "; ".join(reasons), ctx, at, task_class, corrections)
    return _passthrough(body, requested, f"{base}; nothing on plan '{ctx.plan}' serves "
                        f"this class ({'; '.join(skipped)}) -- passthrough",
                        ctx, corrections, task_class, req_eff)
