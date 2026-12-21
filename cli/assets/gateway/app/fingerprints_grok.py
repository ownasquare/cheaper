"""xAI / Grok Build capability fingerprints and reasoning-effort advice.

Pure stdlib plus this package's own `router` and `pricing`. No network, no FastAPI.

WHAT THIS IS, AND IS NOT
------------------------
`router.decide()` already routes the xai family: `pricing.ROUTE_TARGETS["xai"]` maps the
three tiers to catalogue ids, the vendor guard refuses cross-vendor substitution, and the
dollar ceiling prices every comparison from the catalogue. NONE of that is repeated here.
This module adds the one thing the router has no concept of -- REASONING EFFORT -- plus a
capability fingerprint per Grok model so the effort rules have something to key on.

Prices are NOT stored here. They live in `cli/src/peek/models.js` and reach Python through
`model_prices.json`; two copies of a price table is how this product drifted before. A
fingerprint carries only what the catalogue cannot: which effort levels a model accepts,
its default, and its context window.

PROVENANCE. Every attribute is either read from the vendor docs on 2026-12-20 or listed in
`Fingerprint.unverified`. Read: docs.grok.com/developers/models/grok-4.7.md (efforts, default,
500k context), docs.grok.com/developers/model-capabilities/text/reasoning (4.5 accepts
low/medium/high; "On grok-4.5, requests with xhigh are treated as high"; default high on
4.7/4.6/4.5), docs.grok.com/build/agents-window/models/cursor-composer-2-5 (no effort knob is
listed; 200k context). NOT read anywhere: grok-4.6's context window, grok-4.5's context
window, and whether `grok-build-0.1` accepts an effort at all. The chat-completions WIRE
NAME was confirmed LIVE on 2026-12-20; see `WIRE_FIELD`.

THE CONSENT RULE (inherited from router.py, and the reason this is conservative)
-------------------------------------------------------------------------------
`allow_upgrade_above_requested = False` means the router never spends more than the caller
agreed to. Effort is spend: it multiplies output tokens. So the caller's own effort is a
CEILING, advice may lower it and never raise it, and an effort the caller wrote is never
overwritten by the gateway (`inject_effort`). The classifier behind "lower it" is the same
regex classifier router.py documents as a measured coin flip (AUC ~0.5), so it is used only
as a downgrade gate, exactly like the tier cascade, and its reason strings report what was
matched rather than characterising the request.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

import router as R

try:
    import pricing  # type: ignore
    _PRICING = True
except Exception:  # pragma: no cover - import-order safety
    _PRICING = False

FAMILY = "xai"

# The field the gateway WRITES when it injects an effort. VERIFIED LIVE 2026-12-20 on BOTH
# api.grok.com and api.x.ai, POST /v1/chat/completions, model grok-4.7, with a key that
# returned 200 on /v1/models:
#   reasoning_effort="low"   -> HTTP 200, usage.completion_tokens_details.reasoning_tokens > 0
#   reasoning_effort="bogus" -> HTTP 400 {"code":"invalid-argument","error":"Invalid reasoning effort."}
# The 400 is the control: a field the server ignored would have returned 200. Only "low" was
# sent live; medium/high/xhigh acceptance rests on the vendor docs, not on a call. The docs
# also show a nested `reasoning.effort` on the Responses API, which this module does not use.
WIRE_FIELD = "reasoning_effort"

EFFORT_LEVELS = ("low", "medium", "high", "xhigh")


@dataclass(frozen=True)
class Fingerprint:
    id: str
    # Effort levels the model accepts. EMPTY = no effort knob (a fixed-effort model).
    efforts: tuple
    # The effort the vendor applies when the request carries none. None when there is no knob.
    default_effort: Optional[str]
    context_tokens: int
    # Vendor behaviour for a level the model does not list: grok-4.5 treats xhigh as high.
    effort_aliases: tuple = ()
    # Attribute names NOT confirmed against a vendor page. Read these before trusting a field.
    unverified: tuple = ()


FINGERPRINTS = {
    "grok-4.7": Fingerprint(
        id="grok-4.7", efforts=("low", "medium", "high", "xhigh"), default_effort="high",
        context_tokens=500_000),
    "grok-4.6": Fingerprint(
        id="grok-4.6", efforts=("low", "medium", "high", "xhigh"), default_effort="high",
        context_tokens=256_000, unverified=("context_tokens",)),
    "grok-4.5": Fingerprint(
        id="grok-4.5", efforts=("low", "medium", "high"), default_effort="high",
        context_tokens=256_000, effort_aliases=(("xhigh", "high"),),
        unverified=("context_tokens",)),
    # Composer 2.5 lists no effort control: a fixed-effort agentic model, not a reasoning
    # dial. It has no entry in `efforts`, so every rule below answers "no knob".
    "composer-2.5": Fingerprint(
        id="composer-2.5", efforts=(), default_effort=None, context_tokens=200_000),
}

_PROVIDER_PREFIX = re.compile(r"^[a-z0-9_-]+/")


def fingerprint_for(model_id) -> Optional[Fingerprint]:
    """The fingerprint for EXACTLY this model id, or None.

    Exact on purpose. `grok-4.7-build` and `grok-4.7-mini` are real ids in this repo's
    adapter fixtures and are different SKUs from `grok-4.7`; a prefix match would hand them
    the flagship's effort table and the gateway would inject a level they may not accept.
    Only a vendor prefix (`x-ai/`) and the vendor's own `-latest` alias are stripped.
    """
    m = _PROVIDER_PREFIX.sub("", str(model_id or "").strip().lower())
    if m.endswith("-latest"):
        m = m[: -len("-latest")]
    return FINGERPRINTS.get(m)


def catalog_gaps() -> list:
    """Fingerprinted ids the price catalogue cannot price or files outside the xai family.

    Not an error by itself: `grok-4.7` is absent until the catalogue refresh that adds it
    lands. It is the honest answer to "does every fingerprint have a price", asked of the
    live catalogue instead of assumed, and `tests/test_router_grok_parity.py` reports it.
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


# --- what the caller asked for ---------------------------------------------------

def caller_effort(body: dict) -> Optional[str]:
    """The effort the caller wrote, lower-cased, or None when the body names none.

    Reads the two spellings `app._extract_effort` reads. A `reasoning` object WITHOUT an
    `effort` key still counts as the caller having configured reasoning: see
    `inject_effort`, which then leaves the body alone rather than add a second spelling.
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


def signals(body: dict, cfg: R.RouterConfig) -> tuple:
    """(hard, quiet) for the current user turn, from the router's own classifier.

    hard  -- the router's auto-escalate classification fired (concurrency, security,
             proof, distributed systems ...). This is what stops an effort DOWNGRADE.
    quiet -- NO hard signal AND NO moderate signal, i.e. the haiku fall-through. It is an
             absence of vocabulary, not a finding that the task is small; see the block
             comment at the end of router._content_tier before reading more into it.
    """
    text = R.routable_text(body)
    hard = bool(R._hard_signals(text, cfg))
    quiet = (not hard) and not R._moderate_signals(text, cfg)
    return hard, quiet


# --- the effort rules -------------------------------------------------------------

@dataclass(frozen=True)
class EffortAdvice:
    # The recommended effort, or None for "make no claim" (unknown model, no knob, or a
    # value this module does not recognise).
    effort: Optional[str]
    reason: str
    requested: Optional[str]


def advise_effort(model_id, *, requested: Optional[str], hard: bool, quiet: bool,
                  allow_upgrade: bool = False) -> EffortAdvice:
    """Recommend a reasoning effort for `model_id`. Pure.

    The rules, in the order they bind:

    0. No fingerprint, or a model with no effort knob (Composer 2.5): no claim.
    1. LOW IS CONSENT, NEVER OPTIMISATION. Low is recommended only when the caller asked for
       it. Measured by the owner's VulcanBench on grok-4.7 (23 tasks): low spent 4.76M
       tokens/task against 2.85M at high, so lowering effort to "save money" costs money.
    2. The caller's effort is a CEILING; with none, the ceiling is the vendor default (high).
       grok-4.5's xhigh is first resolved to the high the vendor actually runs.
    3. XHIGH needs a hard signal. A caller-requested xhigh with no hard signal is advised
       down to high (+0.44 score for +38% tokens on the same benchmark). With a hard signal
       it stays. Raising a caller ABOVE what they asked for happens only when
       `allow_upgrade` is set and the request is hard.
    4. MEDIUM is advised only when the request is `quiet` and the ceiling is high (bounded
       work: the 0.41-point gap to high is the accepted trade). NOTE the supplied benchmark
       reports token spend for low and high only, so whether medium is CHEAPER than high is
       unverified; this rule trades a measured quality gap for an unmeasured saving.
    """
    fp = fingerprint_for(model_id)
    if fp is None:
        return EffortAdvice(None, "no fingerprint for this model -- no effort claim", requested)
    if not fp.efforts:
        return EffortAdvice(None, f"{fp.id} has no effort knob", requested)

    req = requested
    if req is not None:
        for src, dst in fp.effort_aliases:
            if req == src:
                req = dst
                break
        if req not in fp.efforts:
            return EffortAdvice(
                None, f"requested effort '{requested}' is not one {fp.id} accepts -- left alone",
                requested)
    if req == "low":
        return EffortAdvice("low", "low was explicitly requested -- caller consent", requested)

    ceiling = req or fp.default_effort
    target, why = ceiling, f"keeping {'requested' if req else 'default'} '{ceiling}'"

    if hard:
        if allow_upgrade and "xhigh" in fp.efforts and ceiling != "xhigh":
            target, why = "xhigh", "auto-escalate signal and upgrades allowed"
        elif ceiling == "xhigh":
            why = "xhigh kept: auto-escalate signal present"
    else:
        if ceiling == "xhigh":
            target, why = "high", "xhigh advised down: no auto-escalate signal"
        elif quiet and ceiling == "high" and "medium" in fp.efforts:
            target, why = "medium", "no escalation or moderate signal matched"
    if requested is not None and requested != req:
        why += f" (vendor treats '{requested}' as '{req}' on {fp.id})"
    return EffortAdvice(target, why, requested)


def inject_effort(body: dict, *, served_model, tier, cfg: R.RouterConfig,
                  enabled: bool, allow_upgrade: bool = False) -> tuple:
    """Return (body, advice, applied). Writes `WIRE_FIELD` ONLY when every guard holds.

    `body` is never mutated: a shallow copy is returned when a field is written and the
    same object otherwise. The guards, each of which keeps the gateway from changing
    something the caller did not delegate:

      * `enabled`   -- off unless the operator opted in (ROUTER_GROK_EFFORT_ROUTING).
      * `tier`      -- None means PASSTHROUGH: Cheaper declined to route, the call is the
                       caller's own and is forwarded untouched.
      * the served model has a fingerprint with an effort knob. The check is on the model
        the request will actually be sent to, not the one the caller named.
      * the caller wrote NO effort, and no `reasoning` object either. An explicit value is
        never overwritten, and a `reasoning` object is never given a second spelling.
      * the advice differs from the vendor default. Writing the default is a no-op that
        would still change the bytes sent upstream.
    """
    served = fingerprint_for(served_model)
    requested = caller_effort(body)
    hard, quiet = signals(body, cfg)
    advice = advise_effort(served_model, requested=requested, hard=hard, quiet=quiet,
                           allow_upgrade=allow_upgrade)
    if not enabled or tier is None or served is None or not served.efforts:
        return body, advice, False
    if requested is not None or "reasoning" in body or WIRE_FIELD in body:
        return body, advice, False
    if advice.effort is None or advice.effort == served.default_effort:
        return body, advice, False
    out = dict(body)
    out[WIRE_FIELD] = advice.effort
    return out, advice, True
