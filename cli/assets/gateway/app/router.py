"""Pure-Python routing core for the model-router gateway.

No network or framework imports live here so the routing decision is fully
unit-testable. `decide()` looks at the request text and returns which tier a
request should run on, plus a short reason. `app.py` forwards the request upstream.

Design mirrors the adaptive-model-router skill, with two corrections that an
empirical replay over ~47,000 real calls forced (see the block comments below):

- Cheapest tier by default.
- Auto-escalate categories (concurrency, security, proofs, ...) are a DOWNGRADE VETO,
  not an upgrade trigger. Under the shipped default (`allow_upgrade_above_requested
  = False`) the router never spends more than the caller asked for; what the hard
  categories buy you is that the router will not cut a correctness-critical request
  down to a cheap model to satisfy a money invariant. See `allow_upgrade_above_requested`
  and the quality-floor block in `decide()`.
- A "needs more info on a correctness-critical task" case is treated as hard, not simple.

WHAT THE ROUTER DOES NOT DO -- measured, not assumed. Replaying this classifier over
the author's own transcripts (817 human turns, difficulty proxied by the total output
tokens the turn really consumed) gives an AUC of 0.517: the tier cascade is a coin flip
at predicting how hard a request is, and the shipped sonnet band was actively INVERTED
(median work 37k for sonnet-routed turns vs 59k for haiku-routed ones). Twenty
alternative pattern designs were measured; the best scored 0.551. So the honest claim
is: this classifier picks up unambiguous risk vocabulary, and it is NOT a difficulty
oracle. Real difficulty prediction needs the live triage pass (`ROUTER_MODE=triage`),
which asks a cheap model instead of a regex. Do not add patterns here expecting the
ranking to improve -- that was tried and measured, and it does not.

BECAUSE IT IS NOT AN ORACLE, EVERY REASON STRING MUST BE A REPORT AND NEVER A VERDICT.
A second replay (752 human turns, 70 sessions) put the cascade at AUC 0.499 against a
>20k-output-token cutoff, 0.538 against a median split, Spearman +0.103 -- consistent
with the 0.517 above and with the same conclusion. A classifier that weak is still
worth shipping as a cheap DOWNGRADE gate, but it has no standing to characterise a
request, and the terminal branch of `_content_tier` was doing exactly that. See the
block comment there for what was changed, what was measured before rejecting the two
proposed alternatives, and why the fall-through stays haiku.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

import fingerprints_claude
import fingerprints_codex
import fingerprints_deepseek

# Real-dollar pricing, so the requested-model ceiling can be enforced in money rather
# than in capability rank. Guarded: the router still works without it, minus the
# dollar ceiling. `representative_for` is the catalog's own tier -> model id answer;
# see `_catalog_models`.
#
# THE IMPORT LIST GREW BY TWO, DELIBERATELY. It used to say "keep these the ONLY things
# router.py imports from pricing", and that restraint is what kept `requested_tier()`
# guessing a tier from a substring while the answer sat one import away:
#   * `model_tier`    the catalog's own capability tier for an id. pricing.py's docstring
#                     already describes it as the step-for-step port of
#                     classify.js::modelTier -- so the ceiling and `peek`'s estimate of
#                     the ceiling are now literally the same function, twice.
#   * `detect_family` which vendor an id belongs to, for the vendor guard in `decide()`.
# Both are pure, catalog-backed and side-effect free. What must still NOT be imported is
# anything that prices a specific CALL: this module ranks models on a fixed basket and
# has no business knowing a request's token counts.
try:
    from pricing import (  # type: ignore
        cost_of_model, representative_for, model_tier, detect_family,
    )
    _PRICING = True
except Exception:  # pragma: no cover - import-order safety
    _PRICING = False

# A fixed basket for comparing two models' unit cost. Same rationale as the CLI's
# CEILING_BASKET: ranking on the live request's own token mix would make the decision
# depend on the request, so a long prompt could unlock an escalation a short one can't.
_RANK_BASKET = dict(in_tok=1_000_000, out_tok=1_000_000)


def _unit_cost(model_id) -> Optional[float]:
    if not _PRICING or not model_id:
        return None
    try:
        return cost_of_model(str(model_id), **_RANK_BASKET)
    except Exception:
        return None

# Tier ordering: index is the rank (higher = more capable).
TIERS = ("haiku", "sonnet", "opus")


def _rank(tier: str) -> int:
    return TIERS.index(tier)


# --- Tier -> concrete model id ----------------------------------------------
# RESOLVED FROM THE CATALOG, never hardcoded. Hardcoding produced a live quality
# collapse: the sonnet tier was pinned to `claude-sonnet-4-5` ($3/$15 = $18 on the
# ranking basket) while `claude-sonnet-5` ships a launch promo at $2/$10 = $12. So for
# every request naming `claude-sonnet-5`, the dollar ceiling below found cand_cost $18 >
# req_cost $12, walked DOWN, and served `claude-haiku-4-5` ($6) -- for 100% of that
# caller's traffic, INCLUDING requests this file's own classifier had just called
# auto-escalate.
#
# Two independent things had to change, and BOTH are load-bearing:
#   1. these ids come from the same catalog the CLI prices with, so the tier's model and
#      a caller naming that same model are quoted from ONE price sheet and therefore
#      move together across a promotional boundary. That is what makes the fix
#      date-independent: on 2026-08-31 both sides read $12, on 2026-09-01 both read $18,
#      and the comparison is `<=` either way. A fix that merely swapped in today's
#      cheaper id would silently re-break when the promo lapsed.
#   2. the quality floor in `decide()`, so that even a mis-set ROUTER_MODEL_SONNET
#      cannot resurrect the collapse -- it produces a passthrough instead.
#
# The stale opus id (`claude-opus-4-6`) was COST-NEUTRAL, not part of the collapse:
# it and `claude-opus-5` both price $5/$25. It is fixed here for staleness only.
_FALLBACK_MODELS = {
    "haiku": "claude-haiku-5-5",
    "sonnet": "claude-sonnet-5-5",
    "opus": "claude-opus-5-5",
}


def _catalog_models() -> dict:
    """tier -> model id, from the price catalog; literals only if pricing is missing.

    Re-read on every RouterConfig() construction rather than snapshotted at import, so
    a catalog refresh (`node cli/scripts/sync-prices.js`) reaches the router without a
    code change. When pricing is unavailable the dollar ceiling is disabled too, so the
    fallback literals cannot participate in a price comparison at all.
    """
    out = dict(_FALLBACK_MODELS)
    if not _PRICING:
        return out
    for tier in TIERS:
        try:
            mid = representative_for("anthropic", tier)
        except Exception:
            mid = None
        if mid:
            out[tier] = mid
    return out


# --- Category signals: one FINGERPRINT per vendor -----------------------------------
# The pattern lists, and the long block comment explaining the STRONG / WEAK split and why
# first-match-wins is gone, live in `fingerprints_claude.py` (moved verbatim) and, for the
# OpenAI-compatible route, `fingerprints_codex.py`. What stays HERE is the vendor-agnostic
# machinery: the co-occurrence window, the thresholds, the floor and the ceilings.


@dataclass(frozen=True)
class Fingerprint:
    """One vendor's compiled vocabulary. Built once at import by `_build_fingerprint`."""
    vendor: str
    strong: tuple
    weak: dict
    risk_cue: "re.Pattern[str]"
    moderate: tuple
    multistep: tuple
    # Weak groups that fire only beside a risk cue and never corroborate each other.
    cue_only: frozenset = frozenset()


def _build_fingerprint(mod) -> Fingerprint:
    return Fingerprint(
        vendor=mod.VENDOR,
        strong=tuple(re.compile(p, re.I) for p in mod.STRONG_PATTERNS),
        weak={g: [re.compile(p, re.I) for p in ps] for g, ps in mod.WEAK_GROUPS.items()},
        risk_cue=re.compile(mod.RISK_CUE_PATTERN, re.I),
        moderate=tuple(re.compile(p, re.I) for p in mod.SONNET_PATTERNS),
        multistep=tuple(re.compile(p, re.I) for p in mod.MULTISTEP_PATTERNS),
        cue_only=frozenset(getattr(mod, "CUE_ONLY_GROUPS", ())),
    )


_CLAUDE_FP = _build_fingerprint(fingerprints_claude)
_CODEX_FP = _build_fingerprint(fingerprints_codex)
_DEEPSEEK_FP = _build_fingerprint(fingerprints_deepseek)
_FINGERPRINTS = {"anthropic": _CLAUDE_FP, "openai": _CODEX_FP, "deepseek": _DEEPSEEK_FP}


def _fingerprint_for(vendor: Optional[str]) -> Fingerprint:
    """The vendor's fingerprint; anything without one (xai, mistral, None) gets
    the Claude vocabulary, which is what every vendor was routed on before dispatch."""
    return _FINGERPRINTS.get(vendor or "anthropic", _CLAUDE_FP)


# Legacy private names. `cli/scripts/check-policy-parity.js` introspects exactly these off
# the imported module (and warns "sources: 0 from router.py" if they vanish), and the
# pattern tests import them; they are the CLAUDE lists, unchanged.
_STRONG_PATTERNS = fingerprints_claude.STRONG_PATTERNS
_WEAK_GROUPS = fingerprints_claude.WEAK_GROUPS
_RISK_CUE_PATTERN = fingerprints_claude.RISK_CUE_PATTERN
_SONNET_PATTERNS = fingerprints_claude.SONNET_PATTERNS
_MULTISTEP_PATTERNS = fingerprints_claude.MULTISTEP_PATTERNS
_STRONG_RES = list(_CLAUDE_FP.strong)
_WEAK_RES = _CLAUDE_FP.weak
_RISK_CUE_RE = _CLAUDE_FP.risk_cue
_SONNET_RES = list(_CLAUDE_FP.moderate)
_MULTISTEP_RES = list(_CLAUDE_FP.multistep)

# --- Vendor ladders -----------------------------------------------------------------
# `TIERS` above is the CANONICAL three-tier vocabulary every other layer speaks (metrics,
# `x-router-tier`, pricing.model_tier, the OPENAI_MODELS map, classify.js). VENDOR_TIERS is
# the vendor's own ladder. decide() compares RANKS, never strings, and a vendor rung
# resolves to a canonical tier before any comparison -- so adding a rung can never make
# `_rank()` raise. See fingerprints_codex.py for why five OpenAI rungs sit on three models.
VENDOR_TIERS = {
    "anthropic": TIERS,
    "openai": fingerprints_codex.RUNGS,
    "deepseek": fingerprints_deepseek.RUNGS,
}
_RUNG_TO_TIER = {
    "anthropic": {t: t for t in TIERS},
    "openai": fingerprints_codex.RUNG_TO_TIER,
    "deepseek": fingerprints_deepseek.RUNG_TO_TIER,
}
_TIER_TO_RUNG = {
    "anthropic": {t: t for t in TIERS},
    "openai": fingerprints_codex.TIER_TO_RUNG,
    "deepseek": fingerprints_deepseek.TIER_TO_RUNG,
}


def model_fingerprint(model_id: Optional[str]) -> Optional[dict]:
    """The DeepSeek MODEL_FINGERPRINTS entry for an id starting `deepseek-` (legacy aliases
    resolved), or None. Prefix dispatch only: it does not change which vendor classifies a
    request -- that is `decide(vendor=...)`, set by app.py from the route's family."""
    return fingerprints_deepseek.fingerprint_for_model(model_id)


def canonical_tier(vendor: Optional[str], rung: Optional[str]) -> Optional[str]:
    """Vendor rung -> canonical tier, or None for a rung the vendor does not have."""
    return _RUNG_TO_TIER.get(vendor or "anthropic", _RUNG_TO_TIER["anthropic"]).get(rung)


def rung_for(vendor: Optional[str], tier: Optional[str]) -> Optional[str]:
    """Canonical tier -> the rung emitted for it (None for a passthrough)."""
    if tier is None:
        return None
    return _TIER_TO_RUNG.get(vendor or "anthropic", _TIER_TO_RUNG["anthropic"]).get(tier)


# --- Reasoning effort: a first-class axis, EMITTED and never applied ------------------
_EFFORT_ORDER = ("low", "medium", "high")
_EFFORT_BY_TIER = fingerprints_codex.EFFORT_BY_TIER
_EFFORT_ALIASES = {"minimal": "none", "off": "none", "disabled": "none", "false": "none",
                   "0": "none", "max": "high", "maximum": "high", "xhigh": "high",
                   "extra": "high"}


def requested_effort(body: dict) -> str:
    """none|low|medium|high: the effort the CALLER asked for.

    A deliberate mirror of app.py `_extract_effort` + metrics.normalize_effort, which
    router.py cannot import (metrics opens SQLite and imports periods; this module has no
    framework or storage imports). test_codex_routing.py pins the two to the same answer.
    """
    if not isinstance(body, dict):
        return "none"

    def norm(v) -> str:
        if v is None:
            return "none"
        t = str(v).strip().lower()
        t = _EFFORT_ALIASES.get(t, t)
        return t if t in ("none",) + _EFFORT_ORDER else "none"

    if body.get("reasoning_effort"):
        return norm(body["reasoning_effort"])
    r = body.get("reasoning")
    if isinstance(r, dict) and r.get("effort"):
        return norm(r["effort"])
    th = body.get("thinking")
    if isinstance(th, dict) and (th.get("type") == "enabled" or th.get("budget_tokens")):
        bt = th.get("budget_tokens") or 0
        return "high" if bt >= 8000 else "medium" if bt >= 2000 else "low"
    return "none"


def choose_effort(content_tier: str, requested: str) -> str:
    """Effort for a task of this content tier, never ABOVE what the caller requested.

    The same no-upgrade rule as the tier ceiling: reasoning effort is billed output, so an
    emitted effort above the caller's own would be a spend they did not agree to. A caller
    who sent no effort at all has set no ceiling, and the task-class effort stands.
    """
    eff = _EFFORT_BY_TIER.get(content_tier, "low")
    if requested in _EFFORT_ORDER and _EFFORT_ORDER.index(eff) > _EFFORT_ORDER.index(requested):
        return requested
    return eff




@dataclass
class RouterConfig:
    # Concrete model ids each tier maps to. Defaults resolve from the price catalog
    # (see `_catalog_models`); app.py lets ROUTER_MODEL_* override them.
    models: dict = field(default_factory=_catalog_models)
    # If True, the router may pick a tier ABOVE what the client requested
    # (full adaptive behavior). If False (default), the requested model is a
    # ceiling — the router only ever downgrades or matches, never spends more
    # than the caller asked for. Safe default: no surprise cost increases.
    #
    # THE DEFAULT STAYS FALSE, AND THAT IS A POSITION, NOT AN OVERSIGHT.
    # Under it, every one of the auto-escalate patterns is dead AS AN ESCALATION for a
    # caller who did not already ask for the top tier: 0 upgrades are reachable. The
    # product used to advertise auto-escalation it could not perform. Two honest
    # resolutions existed and this file takes the first:
    #
    #   (a) keep the default and stop advertising escalation. Spending a caller's money
    #       above what they asked for is exactly the harm this flag exists to prevent,
    #       and the classifier that would trigger the spend is a measured coin flip
    #       (AUC 0.517) -- escalating on it is close to escalating at random, so it
    #       would raise the bill without buying reliability. What the hard categories
    #       DO earn under this default is the quality floor in `decide()`: they veto a
    #       downgrade. That is fully inside the caller's consent, because the caller
    #       already agreed to pay for the model they named.
    #   (b) allow escalation inside an explicit dollar cap. Rejected: a cap is a second
    #       knob that still spends money the caller did not agree to, and it would be
    #       driven by the same coin-flip classifier.
    #
    # Operators who genuinely want full adaptive behaviour set this True (ROUTER_ALLOW_UPGRADE),
    # which is an explicit, informed opt-in. Nothing here advertises it as the default.
    allow_upgrade_above_requested: bool = False
    # Text length (chars) above which a request is nudged to at least sonnet.
    long_request_chars: int = 4000
    # Floor tier — never route below this.
    min_tier: str = "haiku"
    # --- tuning knobs for the scored classifier (see _content_tier) ------------
    # How many INDEPENDENT weak domains must fire before they escalate together.
    min_hard_domains: int = 2
    # How many independent moderate signals before the sonnet band fires. The shipped
    # value was effectively 1 (any single match), and that band measured ANTI-predictive
    # -- sonnet-routed turns did LESS work than haiku-routed ones. At 2 the ordering
    # comes back the right way up (measured: sonnet median work 90k vs haiku 54k).
    min_moderate_signals: int = 2
    # Character window for the "domain noun + risk verb" co-occurrence rule.
    cooccurrence_window: int = 120


@dataclass
class Decision:
    # tier is None for a PASSTHROUGH: Cheaper declined to route and the caller's own
    # model is used unchanged. That happens when no configured model is provably
    # cheaper than what was requested, when the requested model is unrecognized, or
    # when the only way to get under the caller's price was to breach the quality floor.
    tier: Optional[str]
    model: str
    reason: str
    # --- the (vendor, model, effort) triple (Router v2). All defaulted so every existing
    # three-field construction keeps working. `effort` is EMITTED, never applied: app.py
    # does not rewrite the request's reasoning parameters, and `rung` is the vendor's own
    # name for `tier` (None on a passthrough).
    vendor: str = "anthropic"
    rung: Optional[str] = None
    effort: Optional[str] = None


def _risk_cue_near(text: str, rgx, window: int, cue_re=None) -> bool:
    """True when a risk cue sits within `window` chars of a match of `rgx`.

    The matched term itself is excluded from the scan (the two flanks are searched
    separately), so a domain word can never corroborate itself.
    """
    cue = cue_re or _RISK_CUE_RE
    for m in rgx.finditer(text):
        lo = max(0, m.start() - window)
        hi = min(len(text), m.end() + window)
        if cue.search(text[lo:m.start()]) or cue.search(text[m.end():hi]):
            return True
    return False


def _hard_signals(text: str, cfg: RouterConfig, fp: Optional[Fingerprint] = None) -> list[str]:
    """EVERY auto-escalate signal in the text, not the first one.

    Collecting all of them is what makes the pattern set tunable at all: under
    first-match-wins the function returned as soon as anything matched, so a redundant
    false positive was invisible in any measurement and deleting it changed nothing.
    """
    fp = fp or _CLAUDE_FP
    sigs: list[str] = []
    for rgx in fp.strong:
        if rgx.search(text):
            sigs.append(f"unambiguous risk term /{rgx.pattern}/")

    # One hit per DOMAIN: two words from the same domain are one signal, not two.
    domains: list[tuple[str, "re.Pattern[str]"]] = []
    for group, rs in fp.weak.items():
        for r in rs:
            if r.search(text):
                domains.append((group, r))
                break

    # A cue-only group (a vendor's very common vocabulary) never corroborates another
    # domain: it can only escalate by sitting next to a risk cue.
    corroborating = [(g, r) for g, r in domains if g not in fp.cue_only]
    if len(corroborating) >= cfg.min_hard_domains:
        sigs.append("independent risk domains: " + "+".join(g for g, _ in corroborating))
        rest = [(g, r) for g, r in domains if g in fp.cue_only]
    else:
        # Too few domains to corroborate each other, so fall back to the other form of
        # corroboration: the domain noun has to be near a risk verb.
        rest = domains
    for group, r in rest:
        if _risk_cue_near(text, r, cfg.cooccurrence_window, fp.risk_cue):
            sigs.append(f"{group} term /{r.pattern}/ next to a risk cue")
    return sigs


def _moderate_signals(text: str, cfg: RouterConfig, fp: Optional[Fingerprint] = None) -> list[str]:
    """Every mid-tier signal in the text. Same all-signals rule as `_hard_signals`.

    `text` IS THE CURRENT HUMAN USER TURN AND NOTHING ELSE (decide() -> routable_text() ->
    _content_tier() -> here), so the length rule below measures what the USER typed and a
    long harness system prompt cannot make haiku unreachable (rubric, section 2).

    THERE IS NO CODE-FENCE SIGNAL, ON PURPOSE. A bare ``` used to append "contains code
    block" here. A fence says the message contains code, not that the task is hard -- "fix
    this typo" inside a fence is rubric Tier 1 -- and as one of only two signals it bought
    the mid tier for text that did not need it. Do not re-add it, and do not stand in a
    replacement for the delimiter: a code signal, if ever wanted, must be tied to a verb
    ("debug", "why does this crash"), not to the formatting (rubric, "Classify the task,
    not the formatting").
    """
    fp = fp or _CLAUDE_FP
    sigs = [f"/{r.pattern}/" for r in fp.moderate if r.search(text)]
    if len(text) >= cfg.long_request_chars:
        sigs.append(f"long/dense request ({len(text)} chars)")
    if any(r.search(text) for r in fp.multistep):
        sigs.append("multi-step request")
    return sigs


def _content_tier(text: str, cfg: RouterConfig,
                  fp: Optional[Fingerprint] = None) -> tuple[str, str, bool]:
    """Tier implied by the request content alone (ignoring the requested model).

    Returns (tier, reason, hard). `hard` marks an auto-escalate classification and is
    what arms the quality floor in `decide()`; it is deliberately NOT the same thing as
    "tier == opus", because the requested-model ceiling can cap an auto-escalate request
    down to a lower tier while the floor still has to stop the dollar ceiling cutting
    further.
    """
    hard = _hard_signals(text, cfg, fp)
    if hard:
        return "opus", "auto-escalate: " + "; ".join(hard[:3]), True
    mod = _moderate_signals(text, cfg, fp)
    if len(mod) >= cfg.min_moderate_signals:
        return "sonnet", "moderate task signals: " + "; ".join(mod[:3]), False

    # --- THE TERMINAL BRANCH: A DEFAULT, NOT A FINDING -------------------------
    # This branch used to answer "simple/short request", and NOTHING above it ever
    # tested for simplicity or for shortness. Haiku is what a request gets for failing
    # to use the escalation vocabulary; the reason string turned that absence of
    # evidence into a positive claim about the request.
    #
    # IT IS FALSIFIABLE WITHOUT A CORPUS, INSIDE ONE CALL OF THIS FUNCTION. A 50,000
    # character request with no other signal collects exactly one moderate signal --
    # literally the string "long/dense request (50000 chars)" -- which is one short of
    # `min_moderate_signals`, so it lands here and was described as "short". The
    # function contradicted its own previous line. Pinned by
    # test_the_fallthrough_reason_does_not_claim_a_check_that_never_ran.
    #
    # WHAT THE REPLACEMENT SAYS is only what was actually done: no escalation signal
    # matched, and how close the moderate band came to firing. Both halves are readable
    # off the code path that produced them, and the near-miss count is the diagnostic an
    # operator tuning `min_moderate_signals` actually needs (a ledger full of "0/2" is a
    # vocabulary problem; one full of "1/2" is a threshold problem).
    #
    # THE DEFAULT ITSELF STAYS HAIKU, AND THAT IS MEASURED, NOT ASSUMED. The proposal
    # this replaces was to INVERT the fall-through -- sonnet by default, haiku only on
    # positive evidence of simplicity. Replayed over a snapshot of real traffic (752
    # human turns, 70 sessions; difficulty proxied as ever by the output tokens the turn
    # really consumed):
    #
    #                     saved     AUC@>20k   AUC@median   Spearman rho
    #     shipped        62.14%       0.499       0.538         +0.103
    #     inverted       47.73%       0.498       0.530         +0.081
    #
    # A SNAPSHOT, NOT A CONSTANT, and quoted that way on purpose: the corpus is live and
    # grows as the author works, so re-running does not reproduce the third decimal. A
    # re-run four turns later read 62.12 / 0.500 / 0.537 / +0.101 for the shipped row and
    # 47.73 / 0.499 / 0.528 / +0.078 for the inverted one -- every figure inside 0.01,
    # the inverted saving identical to the cent, and the ordering unchanged. That
    # stability is what the conclusion rests on; do not treat these digits as a fixture
    # to assert against.
    #
    # Inverting costs 14.41 points of realized saving and moves all three difficulty
    # readings the WRONG WAY. It is a large, permanent bill increase bought with a
    # ranking that got worse -- which is what "spend more on a signal that does not
    # discriminate" looks like when you actually price it.
    #
    # THE "EXPENSIVE HAIKU TURNS" STATISTIC IS THE BASE RATE, NOT A HAIKU DEFECT. The
    # observation that a large share of haiku-routed turns went on to drive very large
    # outputs is TRUE and is not evidence of mis-routing, because the same is true of
    # every other band. On the same snapshot, share of turns exceeding 20k output tokens:
    #
    #     corpus-wide 79.1%  |  haiku 79.2%  |  sonnet 80.0%  |  opus 78.7%
    #
    # The haiku band is not enriched for expensive work; it is exactly average. A
    # statistic like that only indicts the cheap band if the base rate sits well below
    # it, so it must always be quoted against the base rate and never on its own.
    #
    # AND THERE ARE NO MISSING LEXICAL SIGNALS TO ADD. The other proposal was to find the
    # difficulty vocabulary this list lacks. That was done empirically rather than by
    # imagination: over the haiku-routed turns, every token appearing in >= 25 turns and
    # >= 10 distinct sessions was ranked by its lift for the expensive half. The result
    # is stopwords and this corpus's own proper nouns -- the highest-lift token of all is
    # the author's personal workflow noun, and everything above lift 2.0 is a word like
    # "into"/"which"/"that". That is the signature of a size effect wearing a vocabulary
    # costume, so size was measured directly on the same turns:
    #
    #                        AUC@>20k   AUC@median   rho
    #     tier cascade         0.499       0.538     +0.103
    #     raw char length      0.530       0.568     +0.146
    #     raw word count       0.559       0.591     +0.181
    #
    # Raw word count beats this entire cascade and is still barely off chance, and no
    # `long_request_chars` cut converts it into money: sweeping 4000 -> 300 moved saving
    # by at most -2.3 points and AUC@median by at most +0.009 (peak 0.547 at 500 chars,
    # for -0.74 points of saving), while dropping to 300 collapsed rho to +0.026. Adding
    # patterns mined from that list would be fitting one user's nouns and calling it a
    # difficulty model. The honest answer is the one already at the top of this file:
    # real difficulty prediction needs the live triage pass, not more regex.
    return ("haiku",
            f"no escalation signal matched "
            f"({len(mod)}/{cfg.min_moderate_signals} moderate)", False)


def extract_text(body: dict) -> str:
    """ALL text in an Anthropic Messages API body: system prompt + every message.

    NOT FOR ROUTING -- use `routable_text()`. This is the whole-conversation accessor,
    kept because it is the honest answer to "what text is in this body". Routing on it
    is what produced the ratchet documented on `routable_text`; there are currently no
    routing callers left.
    """
    parts: list[str] = []
    sys = body.get("system")
    if isinstance(sys, str):
        parts.append(sys)
    elif isinstance(sys, list):
        for b in sys:
            if isinstance(b, dict) and isinstance(b.get("text"), str):
                parts.append(b["text"])
    for msg in body.get("messages", []) or []:
        if not isinstance(msg, dict):
            continue
        parts.extend(_block_text(msg.get("content")))
    return "\n".join(parts)


def _block_text(content) -> list[str]:
    """Top-level text of one message's content. Shared by both extractors."""
    if isinstance(content, str):
        return [content]
    out: list[str] = []
    if isinstance(content, list):
        for b in content:
            if isinstance(b, dict) and isinstance(b.get("text"), str):
                out.append(b["text"])
    return out


def _is_tool_echo(msg: dict) -> bool:
    """True when a user message is purely the transport for tool results.

    In the Anthropic Messages API a tool result comes back as a *user* message whose
    content is `tool_result` blocks. That is the agent loop's plumbing, not a new human
    request, so it is not a turn boundary. A message that mixes a tool_result with real
    text IS a turn (the human interjected mid-loop), and an empty content list is
    skipped rather than treated as a boundary.
    """
    c = msg.get("content")
    if not isinstance(c, list):
        return False
    if not c:
        return True
    return all(isinstance(b, dict) and b.get("type") == "tool_result" for b in c)


def routable_text(body: dict) -> str:
    """The text the routing decision is allowed to see: the CURRENT user turn.

    THE RATCHET THIS REPLACES. `decide()` used to route on `extract_text(body)`, which
    joins the system prompt and EVERY message in the conversation, and every rule in
    `_content_tier` is a positive-match escalation with no decay. The tier was therefore
    monotonically non-decreasing in conversation length: one matching word anywhere in
    history pinned every later turn to the most expensive tier forever. Measured over
    ~47,000 real calls, 89.9% of them routed opus and the router saved 2.03%; scoping
    the text to the current turn took the same traffic to 28.7% saved, and that was
    before any other change in this file.

    TWO RULES, both load-bearing:

    1. THE SYSTEM PROMPT IS NEVER ROUTABLE. A client's system prompt is static, so any
       word in it applies to 100% of that client's traffic. Letting it reach the
       classifier means one unlucky sentence in a harness preamble pins every request
       that client will ever make. There is no version of that which is correct.

    2. THE UNIT IS THE LATEST HUMAN USER TURN. In a tool-use loop the last message is a
       `tool_result`, not a user request, so "the last message" is the wrong unit --
       it would classify plumbing. Scanning back to the last non-echo user message
       gives the human's actual request, and it does so IDEMPOTENTLY: every hop of the
       same agentic turn recomputes the identical window and therefore the identical
       tier. That is how a stateless gateway "decides once per user turn" without
       holding per-turn state, and it also stops the model from swapping mid-tool-loop.

       The trailing assistant/tool messages of the in-flight turn are deliberately
       EXCLUDED. Block extraction only reads top-level `text` blocks, so tool_result
       payloads were never visible anyway; what "everything after the user turn" would
       actually add is the ASSISTANT's own prose -- model-generated text feeding back
       into the router. That is the ratchet again at turn scale: one chatty sentence
       from a cheap model would pin the remaining hops of a 100-hop turn to the top
       tier. Measured, including it re-escalated 66.2% of calls to opus versus the
       human turn alone.

    Falls back to the last message of any kind when a body carries no human turn (an
    assistant-prefill or an all-echo body), and to "" for an empty body -- which
    classifies as haiku, the cheap default.
    """
    msgs = body.get("messages")
    if not isinstance(msgs, list):
        return ""
    idx = None
    for i in range(len(msgs) - 1, -1, -1):
        m = msgs[i]
        if isinstance(m, dict) and m.get("role") == "user" and not _is_tool_echo(m):
            idx = i
            break
    if idx is None:
        for i in range(len(msgs) - 1, -1, -1):
            if isinstance(msgs[i], dict):
                idx = i
                break
    if idx is None:
        return ""
    return "\n".join(_block_text(msgs[idx].get("content")))


def requested_tier(body: dict, cfg: RouterConfig) -> Optional[str]:
    """Map the client's requested model id/alias back to a tier, if recognizable.

    THE CATALOG ANSWERS THIS, NOT A SUBSTRING. This function used to recognise a model
    only when its id CONTAINED 'haiku' / 'sonnet' / 'opus', or exactly equalled one of the
    configured ids. MEASURED over the 89 ids `cli/scripts/check-policy-parity.js` drives,
    that returned None for 62 of them (69.7%) -- every OpenAI, Google, Mistral, xAI and
    DeepSeek model in the catalog, plus claude-fable-5 / claude-mythos-5 / claude-mythos.

    None here is not a harmless "don't know": it means NO REQUESTED-MODEL CEILING IS
    APPLIED, and the ceiling is the entire content of `allow_upgrade_above_requested =
    False`. The invariant therefore did not hold for those 62 ids, and the dollar ceiling
    could not cover for it whenever the requested model is also unpriceable, because an
    unpriceable model yields no ceiling either. Both holes open together, on exactly the
    ids most likely to be a model newer than the catalog. Measured example, before this
    change: `{"model": "claude-tiny-9"}` asking a deadlock question was served
    `claude-opus-5` -- an UPGRADE, with upgrades disabled, for a caller whose model name
    literally says "tiny".

    So the order is now:
      1. `pricing.model_tier()` -- catalog first, then unambiguous name signals, then
         fail closed. It is the same function `classify.js::modelTier` is a port of, so
         the ceiling the gateway applies and the ceiling `peek` estimates cannot drift.
      2. the operator's own tier -> id map. An id an operator has DECLARED to be their
         sonnet tier is sonnet even when the catalog has never heard of it; that
         declaration outranks anything recoverable from the name. Kept from the previous
         implementation, and it is why this takes `cfg` rather than being a thin alias.
      3. None. Fail CLOSED -- "we hold no capability claim for this id".

    The old substring test survives ONLY as the no-pricing fallback. When `pricing` fails
    to import, the dollar ceiling is disabled too (see `_unit_cost`), so dropping the
    substring test as well would leave a request with NO ceiling of any kind; a degraded
    Anthropic-only ceiling is strictly better than none. That branch is unreachable in
    every shipped configuration and both parity gates run with pricing present, so it
    cannot mask a divergence.
    """
    raw = body.get("model") or ""
    m = str(raw).lower()
    if not m:
        return None
    if _PRICING:
        tier = model_tier(raw)
        if tier:
            return tier
    else:  # pragma: no cover - only when pricing failed to import
        if "haiku" in m:
            return "haiku"
        if "sonnet" in m:
            return "sonnet"
        if "opus" in m:
            return "opus"
    # Reverse-map exact configured ids.
    for tier, mid in cfg.models.items():
        if m == str(mid).lower():
            return tier
    return None


def _map_family(model_map: dict) -> Optional[str]:
    """The single vendor a tier -> id map serves, or None when it does not have one.

    None covers two distinct cases and both must fall through to "no vendor claim": a map
    naming a model no family pattern recognises, and a map an operator has deliberately
    MIXED across vendors (an explicit opt-in to cross-vendor serving, and therefore not
    something to refuse on their behalf).
    """
    if not _PRICING:
        return None
    fam = None
    for tier in TIERS:
        f = detect_family(model_map.get(tier))
        if not f:
            return None
        if fam is None:
            fam = f
        elif fam != f:
            return None
    return fam


def decide(body: dict, cfg: RouterConfig, triage_tier: Optional[str] = None,
           models: Optional[dict] = None, vendor: Optional[str] = None, *,
           bias_tier: Optional[str] = None) -> Decision:
    """Choose the tier for this request and resolve it to a concrete model id.

    bias_tier: ADVISORY, from success_bias.py (docs/infra-savings/2026-12-20-success-bias.md).
    Default None, and None is an early no-op: the decision is byte-identical to a call without
    it. When it names the tier exactly ONE step below the content tier, and the content tier
    came from the heuristic cascade (no triage verdict) and is NOT an auto-escalate
    classification, `decide` takes it as the content tier. Every ceiling and floor below still
    applies after it, effort is fixed before it, and it can never raise a tier or move two steps.

    triage_tier: optional override from a live cheap-model triage pass (app.py may
    supply it in "triage" mode); when given it replaces the heuristic content tier.
    models: tier -> model-id map to resolve against (defaults to cfg.models). Pass a
    provider-specific map (e.g. OpenAI model ids) when routing a non-Anthropic client.
    NOTE that this map also decides WHICH VENDOR this call may be answered by: a request
    naming a model from a different vendor than the map serves is passed through
    untouched rather than substituted. See the vendor guard below.
    vendor: whose FINGERPRINT classifies the text ("anthropic" -- the default, so every
    existing caller is unchanged -- or "openai"). It selects vocabulary and the ladder the
    Decision's `rung` is named from; it does NOT choose the model map and does not relax
    the vendor guard, which is decided by `models` and the requested model alone.
    The returned Decision carries the (vendor, model, effort) triple: `effort` is the
    task-class reasoning effort, capped at the caller's own and emitted, never applied.
    """
    model_map = models or cfg.models
    vendor = vendor or "anthropic"
    fp = _fingerprint_for(vendor)
    req_effort = requested_effort(body)

    # An unknown min_tier is CLAMPED, not fatal. `_rank()` raises ValueError on a tier
    # name it does not know, and `cfg.min_tier` comes straight from the ROUTER_MIN_TIER
    # environment variable with no validation (app.py) -- so a typo turned every single
    # request into a 500 from inside the routing core, with the traceback pointing at
    # TIERS.index rather than at the operator's config. Clamping to the cheap default is
    # the survivable reading and it is what classify.js already did, so this also closes
    # a cross-runtime divergence: peek estimated a working router while the gateway was
    # returning errors.
    min_tier = cfg.min_tier if cfg.min_tier in TIERS else TIERS[0]

    # --- THE VENDOR GUARD -----------------------------------------------------
    # Cheaper routes DOWN within one vendor's lineup. It does not answer a request that
    # named vendor X with vendor Y's model.
    #
    # WHY THIS IS A CORRECTNESS RULE AND NOT A PRICING ONE. Every other rule below trades
    # dollars against capability, and the caller consented to that trade by pointing their
    # base URL at this gateway. Swapping the VENDOR is a different thing: the caller
    # receives a model from a company they did not name, with different training,
    # different tool-use semantics, a different context window and a different data
    # agreement. No amount of saving makes that the request they sent.
    #
    # WHAT IT ACTUALLY DID, on the wire, before this guard existed:
    #   * app.py's /v1/messages resolves against the ANTHROPIC map for every caller,
    #     rewrites body["model"], and forwards to api.anthropic.com. A client sending
    #     `grok-4.3` was answered by `claude-haiku-4-5` -- and the call SUCCEEDED, where
    #     an untouched passthrough would have been rejected upstream as an unknown model.
    #     A silent success is the worst possible signal: nothing in the response tells a
    #     benchmark harness it just measured Claude instead of Grok.
    #   * /v1/chat/completions is the mirror image and was worse, because the OLD
    #     `requested_tier()` recognised the substring: `claude-opus-5` mapped to tier
    #     'opus' and was served OPENAI_MODELS['opus'] against api.openai.com.
    #
    # The CLI already refused to do this on the estimate side -- cli/src/peek/pricing.js
    # picks ROUTE_TARGET_BY_TIER[family] for the row's own family, its header says "never
    # to a different vendor", and `estimateCall never routes across vendors` is a test.
    # So the two runtimes disagreed about whether the product substitutes vendors at all.
    # It does not, now, on either side.
    #
    # The guard is deliberately narrow: it fires only when BOTH families are known and
    # they differ. An unrecognised model id, or an operator's deliberately mixed map,
    # yields no vendor claim and falls through unchanged. It is also NOT disabled by
    # allow_upgrade_above_requested -- an operator who opted into paying more did not
    # thereby opt into being answered by a different company's model.
    req_family = detect_family(body.get("model")) if _PRICING else None
    served_family = _map_family(model_map)
    if req_family and served_family and req_family != served_family:
        return Decision(
            tier=None, model=(body.get("model") or ""),
            reason=f"requested model is a '{req_family}' model and this route map serves "
                   f"'{served_family}' -- cross-vendor substitution refused, passthrough",
            vendor=vendor, rung=None,
            effort=choose_effort(_content_tier(routable_text(body), cfg, fp)[0], req_effort))

    text = routable_text(body)
    if triage_tier in TIERS:
        tier, reason = triage_tier, "cheap-model triage verdict"
        # A live model saying "opus" means the same thing the hard patterns mean, and
        # it is strictly better evidence than a regex, so it arms the same floor.
        hard = triage_tier == "opus"
    else:
        tier, reason, hard = _content_tier(text, cfg, fp)
    # The task's own class, BEFORE any ceiling lowers `tier`: effort follows the work, and
    # `choose_effort` applies the caller's effort ceiling separately.
    effort = choose_effort(tier, req_effort)
    # --- ADVISORY success bias (see `bias_tier` above) ------------------------
    # Placed after `effort` (effort follows the work, not the money) and before the floor:
    # `hard` is False whenever this fires, so `floor` below is `min_tier` exactly as it was,
    # and min_tier, the requested-model cap and the dollar ceiling all still run after it.
    if (bias_tier is not None and bias_tier in TIERS and not hard
            and triage_tier not in TIERS and _rank(tier) - _rank(bias_tier) == 1):
        reason = f"{reason}; success_bias advice: one step down to '{bias_tier}'"
        tier = bias_tier

    # --- The QUALITY floor ----------------------------------------------------
    # The tier below which this request must not be served, no matter what the money
    # says. Only an auto-escalate classification raises it above min_tier: for
    # everything else a downgrade is the entire point of the product.
    floor = tier if hard else min_tier

    # Apply the requested-model ceiling unless upgrades are explicitly allowed.
    req = requested_tier(body, cfg)
    if req is not None and not cfg.allow_upgrade_above_requested:
        if _rank(tier) > _rank(req):
            reason = f"{reason}; capped to requested '{req}' (upgrades disabled)"
            tier = req
        # NOTE: the floor is deliberately NOT lowered to `req` here, and it does not need
        # to be. A caller who explicitly names a cheap model has CONSENTED to that
        # model's quality, and the cap above already delivers that consent by moving
        # `tier`. Lowering the floor as well would be a no-op: the walk-down below only
        # runs while rank(floor) < rank(tier), and after a cap rank(tier) <= rank(req) <
        # rank(floor), so the slice is empty either way and the outcome is a passthrough.
        # (Checked exhaustively over all reachable content/requested/min_tier/hard
        # states: 0 of 72 differ.) An earlier draft did lower it; that line survived
        # mutation testing untouched, which is what exposed it as dead. Pinned by
        # test_a_cheap_requested_model_with_hard_content_passes_through.

    # Enforce the floor.
    if _rank(tier) < _rank(min_tier):
        tier = min_tier
        reason = f"{reason}; raised to min_tier '{min_tier}'"
    if _rank(floor) < _rank(min_tier):
        floor = min_tier

    # --- The DOLLAR ceiling ---------------------------------------------------
    # The tier cap above only fires when requested_tier() recognized the caller's
    # model. It USED TO return None for anything without a haiku/sonnet/opus substring
    # that was not an exact configured id -- so a request naming `gpt-4o-mini` with
    # security-flavoured text got NO ceiling at all and was escalated to the opus
    # model, directly violating allow_upgrade_above_requested=False and INCREASING
    # the caller's cost. The invariant was always about money; tier rank was only
    # ever standing in for it, and it stands in badly now that capability rank and
    # price rank disagree across the catalog.
    #
    # requested_tier() now consults the catalog, so the tier cap covers 62 more ids and
    # this ceiling is no longer the only thing standing between an unrecognised id and an
    # upgrade. THAT IS NOT A REASON TO WEAKEN IT. The two ceilings fail on DIFFERENT ids:
    # the tier cap fails on a model the catalog and the name signals both miss, and the
    # dollar ceiling fails on a model with no published price. `claude-tiny-9` is the
    # first (before this change) and `llama-4-maverick` is the second, and only having
    # both means a request has to defeat two independent checks to get an upgrade nobody
    # asked for.
    #
    # THE WALK-DOWN STOPS AT THE QUALITY FLOOR. It used to walk all the way to haiku,
    # which is how a caller on `claude-sonnet-5` got served haiku for 100% of their
    # traffic including their security and concurrency questions. Buying a money
    # invariant with a quality breach is the one trade this product must never make: a
    # confidently wrong answer on a security or concurrency request costs more than any
    # routing saves. When the floor blocks every cheaper tier, PASSTHROUGH is the
    # honest outcome -- the caller keeps their own model, and Cheaper claims nothing.
    req_cost = _unit_cost(body.get("model"))
    if req_cost is not None and not cfg.allow_upgrade_above_requested:
        cand_cost = _unit_cost(model_map.get(tier))
        if cand_cost is not None and cand_cost > req_cost:
            # Walk DOWN the tiers until one is genuinely no more expensive, never
            # below `floor`. (When floor == tier this slice is empty by construction.)
            for t in TIERS[_rank(floor):_rank(tier)][::-1]:
                c = _unit_cost(model_map.get(t))
                if c is not None and c <= req_cost:
                    reason = f"{reason}; dollar ceiling: {model_map[t]} costs <= requested"
                    tier = t
                    break
            else:
                # Nothing configured is both cheaper AND at or above the quality floor.
                # Passing through is the honest move: routing here would either raise
                # the bill while claiming to lower it, or lower it by answering a
                # correctness-critical request on a model we just said was too weak.
                return Decision(tier=None, model=(body.get("model") or ""),
                                reason=f"{reason}; no configured model is both cheaper "
                                       f"than requested and at/above the '{floor}' "
                                       f"quality floor -- passthrough",
                                vendor=vendor, rung=None, effort=effort)

    return Decision(tier=tier, model=model_map[tier], reason=reason,
                    vendor=vendor, rung=rung_for(vendor, tier), effort=effort)


# =============================================================================
# META (Llama / Muse) ROUTE -- ADDITIVE. `decide()` above is not modified.
#
# WHY A SEPARATE ENTRY POINT AND NOT A BRANCH INSIDE `decide()`. `decide()` is the one
# function `cli/scripts/check-policy-parity.js` compares against the CLI's port, and its
# vendor handling is a GUARD (refuse a cross-vendor substitution), not a dispatch table:
# there is no claude/codex/grok/gemini branch to extend. Routing Meta traffic inside it
# would also need `detect_family` to recognise `meta/muse-*` (its meta pattern only knows
# "llama") and Meta prices in `model_prices.json` -- which `pricing.py` asserts must stay
# unpriceable -- and both are lock-step changes with the JS side. So Meta gets its own
# function that REUSES the shared classifier (`_content_tier`, `routable_text`) and
# applies the same two invariants, with the Meta price sheet in `fingerprints_meta.py`:
#
#   * allow_upgrade_above_requested=False is a CEILING. Tier cap first, then a dollar
#     cap. Price rank and tier rank disagree for Meta (on the 1M/1M basket Ember is
#     $0.42, Scout $0.40, Maverick $1.25), so an Ember caller with light tool-using
#     content would PAY MORE on Maverick; that case passes through. The tier cap alone
#     would have routed it.
#   * the quality floor: a hard classification is never walked down to a cheap model.
#
# NO EFFORT DIAL. Llama has none and Wonder is fixed at "max", so no effort is invented
# (`MetaRoute.effort`). The provider is chosen per request from an injected health table
# and lives on `MetaRoute.provider`, NOT on the caller-facing `Decision`: the spec says
# the provider is invisible to the caller (section 4) and also that it is returned
# (section 6); the reading kept here is "returned internally, never forwarded to the
# caller".
#
# `meta_fallback_route` IS THE ONLY CROSS-VENDOR PATH, and it is opt-in. The vendor guard
# above calls silent cross-vendor substitution the worst failure mode, and this does not
# overturn it: the flag defaults False, a substitution is never silent (it returns a
# `substitution` record and logs it), and nothing in `app.py` calls it -- the gateway has
# no Meta upstream or quota signal yet.
# =============================================================================
import json as _json  # noqa: E402
import logging as _logging  # noqa: E402
import time as _time  # noqa: E402

from fingerprints_meta import (  # noqa: E402
    MODEL_FINGERPRINTS, ProviderChoice, effort_for as _meta_effort_for,
    resolve_meta_model, route_target as _meta_route_target, select_provider,
    unit_cost as _meta_unit_cost,
)

_META_LOG = _logging.getLogger("cheaper.meta_fallback")


@dataclass
class MetaRoute:
    """A Meta routing result. `decision` is the caller-facing part and carries no
    provider; `provider` is internal and is what the forwarder would dial."""
    decision: Decision
    provider: Optional[ProviderChoice] = None
    effort: Optional[str] = None
    substitution: Optional[dict] = None

    @property
    def tier(self) -> Optional[str]:
        return self.decision.tier

    @property
    def model(self) -> str:
        return self.decision.model

    @property
    def reason(self) -> str:
        return self.decision.reason


def _body_has_tools(body: dict) -> bool:
    return bool(body.get("tools") or body.get("functions"))


def _meta_passthrough(body: dict, reason: str) -> MetaRoute:
    return MetaRoute(Decision(tier=None, model=(body.get("model") or ""), reason=reason))


def _meta_core(body: dict, cfg: RouterConfig, triage_tier: Optional[str],
               req_tier: Optional[str], req_cost: Optional[float],
               provider_health, now, usable=None) -> MetaRoute:
    """Tier -> Meta model under a requested-model ceiling (tier and dollars).

    `req_tier` / `req_cost` are the CALLER'S model's tier and unit cost, however the
    caller got them (a Meta fingerprint for `decide_meta`, the shared catalog for a
    fallback from another vendor). None means "no ceiling known".
    """
    min_tier = cfg.min_tier if cfg.min_tier in TIERS else TIERS[0]
    text = routable_text(body)
    if triage_tier in TIERS:
        tier, reason = triage_tier, "cheap-model triage verdict"
        hard = triage_tier == "opus"
    else:
        tier, reason, hard = _content_tier(text, cfg)
    floor = tier if hard else min_tier
    tools = _body_has_tools(body)

    if req_tier is not None and not cfg.allow_upgrade_above_requested:
        if _rank(tier) > _rank(req_tier):
            reason = f"{reason}; capped to requested '{req_tier}' (upgrades disabled)"
            tier = req_tier
    if _rank(tier) < _rank(min_tier):
        tier = min_tier
        reason = f"{reason}; raised to min_tier '{min_tier}'"
    if _rank(floor) < _rank(min_tier):
        floor = min_tier

    model = _meta_route_target(tier, tools)
    if req_cost is not None and not cfg.allow_upgrade_above_requested:
        cand_cost = _meta_unit_cost(model)
        if cand_cost is not None and cand_cost > req_cost:
            for t in TIERS[_rank(floor):_rank(tier)][::-1]:
                m = _meta_route_target(t, tools)
                c = _meta_unit_cost(m)
                if c is not None and c <= req_cost:
                    reason = f"{reason}; dollar ceiling: {m} costs <= requested"
                    tier, model = t, m
                    break
            else:
                return _meta_passthrough(
                    body, f"{reason}; no Meta route is both cheaper than requested "
                          f"and at/above the '{floor}' quality floor -- passthrough")

    provider = select_provider(model, provider_health, now, usable=usable)
    if provider is None:
        return _meta_passthrough(
            body, f"{reason}; no usable provider is known for {model} -- passthrough")
    return MetaRoute(Decision(tier=tier, model=model, reason=reason),
                     provider=provider, effort=_meta_effort_for(model))


def decide_meta(body: dict, cfg: RouterConfig, triage_tier: Optional[str] = None,
                provider_health=None, now: Optional[float] = None,
                usable=None) -> MetaRoute:
    """Choose a Meta model (and provider) for a request that names a Meta model.

    A request naming another vendor's model is refused, like `decide()`'s vendor guard;
    `meta_fallback_route` is the explicit, opt-in way across. A model this table cannot
    place is passed through while upgrades are disabled, because with no tier and no
    price there is no ceiling to hold -- `decide()` once upgraded `claude-tiny-9` for
    exactly that reason.
    """
    raw = body.get("model")
    key = resolve_meta_model(raw)
    if key is None:
        fam = detect_family(raw) if _PRICING else None
        if fam and fam != "meta":
            return _meta_passthrough(
                body, f"requested model is a '{fam}' model and this is the Meta route "
                      f"-- cross-vendor substitution refused, passthrough")
        if not cfg.allow_upgrade_above_requested:
            return _meta_passthrough(
                body, "requested model is not a recognised Meta model, so no ceiling "
                      "can be applied and upgrades are disabled -- passthrough")
        return _meta_core(body, cfg, triage_tier, None, None, provider_health, now,
                          usable)
    fp = MODEL_FINGERPRINTS[key]
    return _meta_core(body, cfg, triage_tier, fp.router_tier, _meta_unit_cost(key),
                      provider_health, now, usable)


def meta_fallback_route(body: dict, cfg: RouterConfig, *, meta_fallback: bool = False,
                        quota_exhausted: bool = False,
                        triage_tier: Optional[str] = None, provider_health=None,
                        now: Optional[float] = None, log=None,
                        usable=None) -> MetaRoute:
    """Substitute the Meta equivalent for ANOTHER vendor's model on quota exhaustion.

    Opt-in twice over: `meta_fallback` must be True (default False) AND the caller must
    report `quota_exhausted`. Anything else returns a passthrough `MetaRoute` whose
    reason says why, so a decline is as visible as a substitution. A substitution is
    never silent: it sets `.substitution` and is logged for cost reconciliation (through
    `log(record)` if given, else the `cheaper.meta_fallback` logger).

    The caller's own tier and dollar price are the ceiling, so the overflow can only be
    equal-or-cheaper, and a hard request is still not walked below its quality floor.
    The spec's "do not route hard tasks to Meta on first attempt" is the
    `quota_exhausted` gate: the frontier tiers have to be gone first.
    """
    raw = body.get("model")
    if not meta_fallback:
        return _meta_passthrough(body, "meta_fallback is off -- passthrough")
    if not quota_exhausted:
        return _meta_passthrough(
            body, "meta_fallback is on but quota is not exhausted -- passthrough")
    fam = detect_family(raw) if _PRICING else None
    if resolve_meta_model(raw) is not None or fam == "meta":
        return _meta_passthrough(
            body, "requested model is already a Meta model -- nothing to substitute")
    req_tier = requested_tier(body, cfg)
    if req_tier is None and not cfg.allow_upgrade_above_requested:
        return _meta_passthrough(
            body, "meta_fallback declined: the requested model has no known tier, so no "
                  "equivalent Meta tier or ceiling can be chosen -- passthrough")
    route = _meta_core(body, cfg, triage_tier, req_tier, _unit_cost(raw),
                       provider_health, now, usable)
    if route.tier is None:
        route.decision.reason = f"meta_fallback declined: {route.decision.reason}"
        return route
    record = {
        "event": "meta_fallback",
        "at": _time.time() if now is None else now,
        "from_model": raw, "from_family": fam or "unknown",
        "to_model": route.model, "to_provider": route.provider.provider,
        "tier": route.tier,
        "from_unit_cost": _unit_cost(raw), "to_unit_cost": _meta_unit_cost(route.model),
        "reason": route.reason,
    }
    route.substitution = record
    route.decision.reason = (f"{route.reason}; meta_fallback: quota exhausted on "
                             f"{fam or 'requested vendor'}, substituted {route.model}")
    if log is not None:
        log(record)
    else:
        _META_LOG.warning("meta_fallback %s", _json.dumps(record, sort_keys=True))
    return route


# --- VENDOR DISPATCH -----------------------------------------------------------------
# A THIN, ADDITIVE SEAM FOR GEMINI. `decide()` above is untouched on purpose: it is the
# Claude cascade, `test_router_rubric_parity.py` asserts on its source text, and its vendor
# guard (which passes a Gemini-named request through when the route map serves another
# vendor) is the behaviour every caller of `decide()` relies on. This is NOT a table over
# every vendor: Meta has its own entry (`decide_meta`, above) and xai is routed by
# `decide()` itself with `fingerprints_grok` advising effort. Only Google is dispatched here.
#
# NOT YET REACHABLE FROM THE WIRE: app.py has no Google-facing route and calls `decide()`
# directly, so nothing forwards to Google today. This function is the entry a future
# route calls. It is exercised by test_router_gemini_parity.py, not by traffic.
def decide_for_vendor(body: dict, cfg: RouterConfig, triage_tier: Optional[str] = None,
                      models: Optional[dict] = None, gemini_ctx=None) -> Decision:
    """Dispatch on the REQUESTED model's vendor; fall through to `decide()` otherwise.

    The family test is `pricing.detect_family`, the same one the vendor guard uses, so
    the dispatcher and the guard cannot disagree about who a model belongs to. The import
    of the Gemini module is lazy: it imports this module, so a top-level import here
    would be a cycle."""
    fam = detect_family(body.get("model")) if _PRICING else None
    if fam == "google":
        from fingerprints_gemini import decide_gemini  # noqa: WPS433 - deliberate (cycle)
        return decide_gemini(body, cfg, gemini_ctx)
    return decide(body, cfg, triage_tier=triage_tier, models=models)


# =============================================================================
# QWEN ROUTE -- ADDITIVE. `decide()` above is not modified.
#
# Same shape as the Meta route: its own entry point that REUSES the shared classifier
# (`_content_tier`, `routable_text`) and applies the same two invariants, with the Qwen
# price book in `fingerprints_qwen.py`. Qwen is not in `model_prices.json` on purpose
# (open weights have no single list price; see that module), so `decide()`'s own dollar
# ceiling cannot price it.
#
#   * allow_upgrade_above_requested=False is a CEILING. Tier cap first, then a dollar cap
#     computed from the price book WITH any live quotes, because a live quote can make the
#     router's target dearer than the caller's own model (a caller on qwen3.8-max-0902 whose
#     provider quotes it below qwen4-max); that case walks down or passes through.
#   * the quality floor: a hard classification is never walked down to a cheap model.
#
# WHAT IS DIFFERENT FROM META, AND WHY.
#   - An open-weight model is KEPT, never swapped for a closed one (different hosting, data
#     agreement and price basis), and a closed one is never moved onto open weights: the
#     only open-weight decision is WHICH PROVIDER serves it.
#   - The Coding Plan is a routing CONSTRAINT with its own quota, an excluded-model list and
#     a harness allow-list. A request it cannot serve is `refused`, which is NOT a
#     passthrough: a passthrough means "forward the caller's own model", a refusal means
#     "do not send this request". A dispatcher must not forward a refused route.
#   - Effort has named presets (see `effort_for`); it is EMITTED and never applied.
#
# THE v2 REGISTRY TOO. `dev` now has both conventions: `fingerprints_claude/codex` behind a
# `Fingerprint` registry and `decide(vendor=...)`, and standalone routes (Meta, Gemini). Qwen
# is in both: registered in the vendor tables below (so `decide(vendor="qwen")` and
# `rung_for("qwen", ...)` work and `_fingerprint_for("qwen")` is not the Claude fallback),
# and `decide_qwen` carries the (vendor, model, effort) triple on its Decision. It does not
# edit `decide()` or any of its callers, so the decide-path owner's rule (alignment board,
# hard rule 1) is untouched.
#
# `decide_qwen` IS NOT CALLED FROM app.py. The gateway has no Qwen upstream, and where the
# live quotes, the Coding Plan counters and the retry number come from is a separate
# change. Until then this is a tested decision function and nothing in a request path moves.
# =============================================================================
import logging as _logging  # noqa: E402

import fingerprints_qwen as _fq  # noqa: E402

_QWEN_LOG = _logging.getLogger("cheaper.router.qwen")

# Register Qwen in the v2 vendor tables WITHOUT editing their literals (Codex's lines are
# untouched, and another vendor adding its own line below cannot conflict with this one).
# After this, `_fingerprint_for("qwen")` is Qwen's own fingerprint rather than the silent
# Claude fallback, `rung_for("qwen", tier)` / `canonical_tier("qwen", rung)` answer, and
# `decide(body, cfg, vendor="qwen", models=...)` classifies with it. `decide_qwen` below is
# the richer entry: the same classifier plus the price book, the Coding Plan and the effort
# presets, returning the Decision's (vendor, model, effort) triple filled in.
_FINGERPRINTS["qwen"] = _build_fingerprint(_fq)
VENDOR_TIERS["qwen"] = _fq.RUNGS
_RUNG_TO_TIER["qwen"] = _fq.RUNG_TO_TIER
_TIER_TO_RUNG["qwen"] = _fq.TIER_TO_RUNG


@dataclass
class QwenRoute:
    """A Qwen routing result. `decision` is the caller-facing part and carries no provider;
    `provider` is internal and is what the forwarder would dial (on the Coding Plan it is
    the literal "coding-plan")."""
    decision: Decision
    provider: Optional[str] = None
    route: str = "api"                 # "api" | "coding-plan"
    refused: bool = False              # True = do NOT forward; see the block comment
    price_basis: str = ""              # "live" | "bundled-spec" | "flat-rate subscription" | "unpriced"
    providers_compared: tuple = ()     # ((provider, basket $), ...) cheapest first
    notes: tuple = ()                  # every override / cap / ignored input, as logged
    harness_note: Optional[str] = None

    @property
    def tier(self) -> Optional[str]:
        return self.decision.tier

    @property
    def model(self) -> str:
        return self.decision.model

    @property
    def reason(self) -> str:
        return self.decision.reason

    @property
    def effort(self) -> Optional[str]:
        """The emitted effort preset; it lives on the Decision, the v2 triple's third part."""
        return self.decision.effort


def decide_qwen(body: dict, cfg: RouterConfig, triage_tier: Optional[str] = None, *,
                quotes: Optional[dict] = None, plan=None, harness: Optional[str] = None,
                task_kind: Optional[str] = None, attempt: int = 0,
                basket: Optional[tuple] = None) -> QwenRoute:
    """Choose the Qwen model, provider and effort for a request that names a Qwen model.

    Pure: every moving input is an argument.
      quotes     {(provider, model): (in $/M, out $/M)}, laid over the bundled spec table.
                 Pass fresh ones on every call -- the bundled rows are a dated fallback.
      plan       a `fingerprints_qwen.CodingPlan` when the request would go through the
                 subscription; None for the metered API.
      harness    the client harness, used for advice only (the plan reads `plan.harness`).
      task_kind  "classification" | "bulk" | "implementation" | None. Explicit and never
                 inferred -- see `fingerprints_qwen.TASK_KINDS`.
      attempt    0 for a first try, n for the n-th retry: effort steps DOWN, never up.
      basket     (in tokens, out tokens) used to compare providers; the router's fixed
                 1M/1M basket by default.

    A request naming another vendor's model is refused like `decide()`'s vendor guard, and
    a Qwen id this table cannot place is passed through, because with no tier and no price
    there is no ceiling to hold -- `decide()` once upgraded `claude-tiny-9` for exactly that
    reason.
    """
    Q = _fq
    raw = str(body.get("model") or "")
    req_id = Q.canonical_id(raw)
    kind = task_kind if task_kind in Q.TASK_KINDS else None
    try:
        attempt = max(int(attempt or 0), 0)
    except (TypeError, ValueError):
        attempt = 0
    route_kind = "coding-plan" if plan is not None else "api"

    def passthrough(why: str) -> QwenRoute:
        return QwenRoute(Decision(tier=None, model=raw, reason=why, vendor="qwen",
                                  rung=None, effort=None), route=route_kind)

    # --- the vendor guard, for Qwen's own entry point ---------------------------------
    if raw and req_id is None:
        fam = detect_family(raw) if _PRICING else None
        if fam and fam != "qwen":
            return passthrough(f"requested model is a '{fam}' model and this is the Qwen "
                               f"route -- cross-vendor substitution refused, passthrough")
        if Q.is_qwen_id(raw):
            return passthrough(f"'{raw}' is a Qwen model id not in the routing table: no "
                               f"ceiling can be established, passthrough")
        return passthrough(f"'{raw}' is not a Qwen model id -- passthrough")

    min_tier = cfg.min_tier if cfg.min_tier in TIERS else TIERS[0]
    text = routable_text(body)
    if triage_tier in TIERS:
        tier, reason = triage_tier, "cheap-model triage verdict"
        hard = triage_tier == "opus"
    else:
        tier, reason, hard = _content_tier(text, cfg, _fingerprint_for("qwen"))
    floor = tier if hard else min_tier

    # --- the requested-model ceiling: tier ---------------------------------------------
    req = Q.MODELS[req_id] if req_id else None
    if req is not None and not cfg.allow_upgrade_above_requested:
        if _rank(tier) > _rank(req.tier):
            reason = f"{reason}; capped to requested '{req.tier}' (upgrades disabled)"
            tier = req.tier
    if _rank(tier) < _rank(min_tier):
        tier = min_tier
        reason = f"{reason}; raised to min_tier '{min_tier}'"
    if _rank(floor) < _rank(min_tier):
        floor = min_tier

    # --- which model -------------------------------------------------------------------
    if req is not None and req.open_weight:
        model = req.id
        reason = f"{reason}; open-weight {model} kept as requested (provider chosen by price)"
    else:
        model = Q.TIER_TARGET[tier]
        if req is not None and req.never_select:
            reason = f"{reason}; {req.id} is never selected for new tasks ({req.evidence})"
        if hard and tier == "opus":
            reason = (f"{reason}; served on {model}, the top of the Qwen ladder -- not an "
                      f"Opus substitute for jointly constrained multi-file refactors (spec)")

    # --- the requested-model ceiling: dollars, from the price book with live quotes ------
    book, ignored = Q.price_book(quotes)
    basket = basket or Q.DEFAULT_BASKET
    if req is not None and model != req.id and not cfg.allow_upgrade_above_requested:
        req_cost = Q.unit_cost(req.id, book, basket)
        cand_cost = Q.unit_cost(model, book, basket)
        if req_cost is not None and cand_cost is not None and cand_cost > req_cost + 1e-12:
            for t in TIERS[_rank(floor):_rank(tier)][::-1]:
                m = Q.TIER_TARGET[t]
                c = Q.unit_cost(m, book, basket)
                if c is not None and c <= req_cost + 1e-12:
                    reason = f"{reason}; dollar ceiling: {m} costs <= requested"
                    tier, model = t, m
                    break
            else:
                return passthrough(f"{reason}; no Qwen route is both cheaper than requested "
                                   f"and at/above the '{floor}' quality floor -- passthrough")

    # --- route: the Coding Plan, or the metered API --------------------------------------
    notes: list = []
    compared: tuple = ()
    if plan is not None:
        refusals = Q.plan_refusals(plan, model)
        if refusals:
            for r in refusals:
                _QWEN_LOG.info("qwen coding-plan refusal: %s", r)
            return QwenRoute(
                Decision(tier=None, model=raw or model,
                         reason=f"{reason}; refused: " + "; ".join(refusals),
                         vendor="qwen", rung=None, effort=None),
                route="coding-plan", refused=True, notes=tuple(refusals))
        route, provider, basis = "coding-plan", "coding-plan", "flat-rate subscription"
    else:
        best, compared = Q.cheapest_quote(model, book, basket)
        route, provider = "api", (best.provider if best else None)
        basis = best.source if best else "unpriced"
        if ignored:
            notes.append("ignored malformed quote(s): " + ", ".join(ignored))
        if len(compared) > 1:
            shown = ", ".join(f"{p} ${c:.2f}" for p, c in compared)
            reason = f"{reason}; provider {provider} is cheapest of {len(compared)} ({shown})"

    # --- effort --------------------------------------------------------------------------
    effort, effort_notes = Q.effort_for(model, Q.requested_effort(body), attempt, kind)
    notes.extend(effort_notes)

    h = (harness or (plan.harness if plan is not None else None) or "").strip().lower()
    harness_note = (Q.QWEN_CODE_NOTE
                    if h == Q.QWEN_CODE_HARNESS and Q.MODELS[model].open_weight else None)
    if harness_note:
        notes.append(harness_note)

    for n in notes:
        _QWEN_LOG.info("qwen routing: %s", n)
    if notes:
        reason = f"{reason}; " + "; ".join(notes)

    return QwenRoute(Decision(tier=tier, model=model, reason=reason, vendor="qwen",
                              rung=rung_for("qwen", tier), effort=effort),
                     provider=provider, route=route, price_basis=basis,
                     providers_compared=compared, notes=tuple(notes),
                     harness_note=harness_note)
