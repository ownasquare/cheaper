"""OpenAI (GPT / o-series / Codex) capability fingerprints, lifecycle status and effort validation.

Pure stdlib plus this package's own `pricing` and `fingerprints_grok.caller_effort`. No network,
no FastAPI. NOT wired into `app.py`: nothing in the gateway calls this module yet, exactly like
`fingerprints_mistral` (see docs/model-catalog/2026-12-20-openai-fingerprints.md, "Practical
reach").

NAME. This was first written as `fingerprints_codex.py`. `origin/dev` then gained a module of that
name (the vendor VOCABULARY and rung ladder `router.py` builds its classifier from), so this one is
`fingerprints_openai.py` to avoid the collision. They are different things: that module decides
which words escalate a request; this one records what each OpenAI model ACCEPTS. It does not import
or replace it, and it has not been compared with that module's own `choose_effort`.

WHAT THIS IS, AND IS NOT
------------------------
`router.decide()` already routes the openai family: `pricing.ROUTE_TARGETS["openai"]` maps the
three tiers to catalogue ids, the vendor guard refuses cross-vendor substitution, and the dollar
ceiling prices every comparison from the catalogue. NONE of that is repeated or changed here.
This module holds only what the router and the catalogue have no concept of:

  * which reasoning-effort levels each OpenAI model ACCEPTS and what it defaults to;
  * the vendor's lifecycle label (Deprecated / Shut down) for each id;
  * which ids the Chat Completions endpoint refuses outright (every Codex id), and the one
    documented capability gap on it (function calling on GPT-6 Astra).

WHY EFFORT NEEDS A VALIDATOR, NOT AN OPTIMISER. The router changes `body["model"]` and nothing
else, so a caller's `reasoning_effort` rides along to whatever model the router picked. The
OpenAI effort axis is NOT uniform: `none` is a real level that is the DEFAULT on gpt-5.4 /
gpt-5.2 / gpt-5.1 and is a 400 on gpt-6-astra; `minimal` exists only on gpt-5; `max` exists
only on the 5.6 and 6 families; gpt-5-pro accepts `high` and nothing else. Downgrading a
`gpt-5.6-sol` caller (accepts `max`) to `gpt-5.4-mini` (does not) can therefore turn a working
request into a rejected one. `advise_effort` keeps a level the served model accepts and, when
it does not, names the highest accepted level AT OR BELOW the caller's. It never raises a level
and never writes one the caller did not.

THE CONSENT RULE (inherited from router.py)
-------------------------------------------
`allow_upgrade_above_requested = False` means the router never spends more than the caller
agreed to, and reasoning effort is spend. The caller's level is a CEILING. This module offers no
"quiet request -> cheaper effort" rule: no OpenAI benchmark was read for this change, and the
classifier that would trigger it is the regex cascade router.py documents as a measured coin
flip. When no accepted level sits at or below the caller's (`none` on gpt-6-astra, `low` on
gpt-5.5-pro) the only fix would be to RAISE spend, so the advice is "unsupported" and the body
is left alone for the vendor to answer.

PROVENANCE (read 2026-12-20; every model page is https://developers.openai.com/api/docs/models/<id>)
------------------------------------------------------------------------------------------------
Read, per model, on its own page: the "Reasoning.effort supports" list, the default where the
page prints one ("<level> (default)"), context window, max output tokens, whether it is a
reasoning model, the status label, and for Codex ids the Chat Completions row ("Not supported").
Read on https://developers.openai.com/api/docs/guides/reasoning: the Chat Completions field is
`reasoning_effort`, the Responses field is `reasoning.effort`; `none` returns HTTP 400 on GPT-6
Astra; "Chat Completions does not support function calling with GPT-6 Astra or GPT-6.1 Sol".
(platform.openai.com redirected, 301, to developers.openai.com.)

NOT FOUND on the page that should state it, and therefore never asserted as fact (each is in
`Fingerprint.unverified`, and every rule answers "no claim" for it):
  * the effort list and default of gpt-5-mini, gpt-5-nano, o3, o4-mini, o3-mini, gpt-5.1-codex,
    gpt-5.1-codex-max, gpt-5.1-codex-mini, gpt-5-codex and codex-mini-latest;
  * the default of gpt-5, gpt-6-astra, gpt-5.3-codex and gpt-5.2-codex. The guide prints
    "defaults to medium" for gpt-6.3-astra and for gpt-5.5, and says "Defaults are also
    model-dependent rather than universal", so no default is borrowed from a sibling;
  * whether gpt-4o is a reasoning model;
  * a deprecation or shutdown DATE for any id. Only the status label was read.
Not fetched (so absent from `FINGERPRINTS`, and listed by `uncovered()`): gpt-5.4-pro,
gpt-5.2-pro, o1, o1-pro, o3-pro, gpt-4.1-nano, gpt-4o-mini, gpt-5.6 and the GPT-6.x ids other
than gpt-6-astra.

THE ORDER OF THE LEVELS IS INFERRED. `EFFORT_ORDER` ranks none < minimal < low < medium < high <
xhigh < max. The vendor prints the sets, not an ordering; "lower" in this module relies on the
names meaning what they say (the guide's own advice, "if Chat Completions rejects `max` ... try
`xhigh`", is the one place it is stated).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from fingerprints_grok import caller_effort  # same two spellings app._extract_effort reads

try:
    import pricing  # type: ignore
    _PRICING = True
except Exception:  # pragma: no cover - import-order safety
    _PRICING = False

FAMILY = "openai"
READ_ON = "2026-12-20"

# The Chat Completions request field. VERIFIED (reasoning guide). The Responses API spells it
# `reasoning.effort`; this gateway forwards /v1/chat/completions, and a nested `reasoning`
# object is deliberately never rewritten here.
WIRE_FIELD = "reasoning_effort"

EFFORT_ORDER = ("none", "minimal", "low", "medium", "high", "xhigh", "max")

STATUS_ACTIVE = "active"          # the model page carries no status label
STATUS_DEPRECATED = "deprecated"
STATUS_SHUT_DOWN = "shut_down"


@dataclass(frozen=True)
class Fingerprint:
    id: str
    # Levels the model accepts. EMPTY = none documented (NOT "no knob": see `reasoning`).
    efforts: tuple
    # The level the vendor applies when the request carries none; None = not printed.
    default_effort: Optional[str]
    context_tokens: int
    max_output_tokens: int
    # True/False as printed on the page; None = the page does not say.
    reasoning: Optional[bool]
    status: str
    # False = the page's Chat Completions row says "Not supported". True = not stated as such.
    chat_completions: bool = True
    # Request features Chat Completions cannot combine with this model (guide, GPT-6 Astra).
    chat_blocked_features: tuple = ()
    # Attribute names NOT stated on the model's page. Read these before trusting a field.
    unverified: tuple = ()


_L5 = ("none", "low", "medium", "high", "xhigh")
_L56 = ("none", "low", "medium", "high", "xhigh", "max")
_M = 1_050_000
_K400 = 400_000
_NO_EFFORT = ("efforts", "default_effort")


def _fp(id, efforts, default, ctx, out, reasoning, status=STATUS_ACTIVE, **kw):
    return Fingerprint(id=id, efforts=tuple(efforts), default_effort=default,
                       context_tokens=ctx, max_output_tokens=out, reasoning=reasoning,
                       status=status, **kw)


FINGERPRINTS = {f.id: f for f in (
    # --- GPT-5.x / 6 ---------------------------------------------------------------------
    _fp("gpt-5.6-sol", _L56, "medium", _M, 128_000, True),
    _fp("gpt-5.6-terra", _L56, "medium", _M, 128_000, True),
    _fp("gpt-5.6-luna", _L56, "medium", _M, 128_000, True),
    _fp("gpt-6-astra", ("low", "medium", "high", "xhigh", "max"), None, _M, 128_000, True,
        chat_blocked_features=("tools", "functions"), unverified=("default_effort",)),
    _fp("gpt-5.5", _L5, "medium", _M, 128_000, True),
    _fp("gpt-5.5-pro", ("medium", "high", "xhigh"), "high", _M, 128_000, True),
    _fp("gpt-5.4", _L5, "none", _M, 128_000, True),
    _fp("gpt-5.4-mini", _L5, "none", _K400, 128_000, True),
    _fp("gpt-5.4-nano", _L5, "none", _K400, 128_000, True, STATUS_DEPRECATED),
    _fp("gpt-5.2", _L5, "none", _K400, 128_000, True),
    _fp("gpt-5.1", ("none", "low", "medium", "high"), "none", _K400, 128_000, True,
        STATUS_DEPRECATED),
    _fp("gpt-5", ("minimal", "low", "medium", "high"), None, _K400, 128_000, True,
        STATUS_SHUT_DOWN, unverified=("default_effort",)),
    _fp("gpt-5-pro", ("high",), "high", _K400, 272_000, True, STATUS_SHUT_DOWN),
    _fp("gpt-5-mini", (), None, _K400, 128_000, True, STATUS_SHUT_DOWN, unverified=_NO_EFFORT),
    _fp("gpt-5-nano", (), None, _K400, 128_000, True, STATUS_SHUT_DOWN, unverified=_NO_EFFORT),
    # --- o-series ------------------------------------------------------------------------
    _fp("o3", (), None, 200_000, 100_000, True, STATUS_SHUT_DOWN, unverified=_NO_EFFORT),
    _fp("o4-mini", (), None, 200_000, 100_000, True, STATUS_SHUT_DOWN, unverified=_NO_EFFORT),
    _fp("o3-mini", (), None, 200_000, 100_000, True, STATUS_SHUT_DOWN, unverified=_NO_EFFORT),
    # --- non-reasoning -------------------------------------------------------------------
    _fp("gpt-4.1", (), None, 1_047_576, 32_768, False, STATUS_DEPRECATED),
    _fp("gpt-4.1-mini", (), None, 1_047_576, 32_768, False, STATUS_DEPRECATED),
    _fp("gpt-4o", (), None, 128_000, 16_384, None, STATUS_DEPRECATED,
        unverified=("reasoning",)),
    # --- Codex: every id's Chat Completions row says "Not supported" ---------------------
    _fp("gpt-5.3-codex", ("low", "medium", "high", "xhigh"), None, _K400, 128_000, True,
        STATUS_DEPRECATED, chat_completions=False, unverified=("default_effort",)),
    _fp("gpt-5.2-codex", ("low", "medium", "high", "xhigh"), None, _K400, 128_000, True,
        STATUS_SHUT_DOWN, chat_completions=False, unverified=("default_effort",)),
    _fp("gpt-5.1-codex", (), None, _K400, 128_000, True, STATUS_SHUT_DOWN,
        chat_completions=False, unverified=_NO_EFFORT),
    _fp("gpt-5.1-codex-max", (), None, _K400, 128_000, True, STATUS_SHUT_DOWN,
        chat_completions=False, unverified=_NO_EFFORT),
    _fp("gpt-5.1-codex-mini", (), None, _K400, 128_000, True, STATUS_SHUT_DOWN,
        chat_completions=False, unverified=_NO_EFFORT),
    _fp("gpt-5-codex", (), None, _K400, 128_000, True, STATUS_SHUT_DOWN,
        chat_completions=False, unverified=_NO_EFFORT),
    _fp("codex-mini-latest", (), None, 200_000, 100_000, True, STATUS_SHUT_DOWN,
        chat_completions=False, unverified=_NO_EFFORT),
)}

_PROVIDER_PREFIX = re.compile(r"^[a-z0-9_-]+/")


def fingerprint_for(model_id) -> Optional[Fingerprint]:
    """The fingerprint for EXACTLY this model id, or None.

    Exact on purpose: `gpt-5.4`, `gpt-5.4-mini` and `gpt-5.4-pro` are different SKUs with
    different effort tables, and `-latest` is NOT stripped because `codex-mini-latest` is a
    literal id. Only a vendor prefix (`openai/`) is removed.
    """
    m = _PROVIDER_PREFIX.sub("", str(model_id or "").strip().lower())
    return FINGERPRINTS.get(m)


# --- catalogue cross-checks --------------------------------------------------------------

def _catalog_openai_ids() -> list:
    # No blanket `except`: a wrong accessor name here once returned [] silently and made
    # `uncovered()` report "nothing missing" over a catalogue that had seven missing ids.
    if not _PRICING:
        return []
    return [e["id"] for e in pricing.CATALOG if e.get("family") == FAMILY]


def catalog_gaps() -> list:
    """Fingerprinted ids the price catalogue cannot price or does not file under openai.

    Not an error: the Codex ids and `codex-mini-latest` are absent from the catalogue because
    Chat Completions refuses them, so they are never route targets.
    """
    if not _PRICING:
        return list(FINGERPRINTS)
    gaps = []
    for mid in FINGERPRINTS:
        entry = pricing.resolve_model(mid)
        if entry is None or entry.get("family") != FAMILY:
            gaps.append(mid)
    return gaps


def uncovered() -> list:
    """Catalogue openai ids with no fingerprint here: the read this module has not done."""
    return [i for i in _catalog_openai_ids() if i not in FINGERPRINTS]


def route_target_lifecycle() -> list:
    """(id, status) for every id the router can serve on the openai map that the vendor labels
    Deprecated or Shut down. Reads `pricing.ROUTE_TARGETS` and `ROUTE_CANDIDATES`; ids with no
    fingerprint are skipped, not assumed active."""
    if not _PRICING:
        return []
    ids = list(pricing.ROUTE_TARGETS.get(FAMILY, {}).values())
    for cands in pricing.ROUTE_CANDIDATES.get(FAMILY, {}).values():
        ids += list(cands)
    out, seen = [], set()
    for i in ids:
        fp = fingerprint_for(i)
        if fp and fp.status != STATUS_ACTIVE and i not in seen:
            seen.add(i)
            out.append((i, fp.status))
    return out


# --- Chat Completions blockers -----------------------------------------------------------

def chat_blockers(model_id, body: dict) -> list:
    """Reasons the Chat Completions endpoint cannot serve `body` on `model_id`. Empty = none known.

    Both are VENDOR-DOCUMENTED: every Codex id's Chat Completions row says "Not supported", and
    the reasoning guide says Chat Completions does not support function calling on GPT-6 Astra.
    An unknown model has no known blocker, which is "no claim", not "fine".
    """
    fp = fingerprint_for(model_id)
    if fp is None:
        return []
    reasons = []
    if not fp.chat_completions:
        reasons.append(f"{fp.id}: the Chat Completions endpoint does not support this model")
    if isinstance(body, dict):
        for feat in fp.chat_blocked_features:
            if body.get(feat):
                reasons.append(f"{fp.id}: Chat Completions does not support `{feat}` on this model")
    return reasons


# --- effort validation -------------------------------------------------------------------

@dataclass(frozen=True)
class EffortAdvice:
    # The level to send, or None for "make no claim / do not change".
    effort: Optional[str]
    # keep | lower | unsupported | unknown | no_knob
    action: str
    reason: str
    requested: Optional[str]


def advise_effort(model_id, *, requested: Optional[str]) -> EffortAdvice:
    """Validate the caller's effort against the model it is about to be sent to. Pure.

    A caller who wrote NO effort gets no claim: this module never adds spend and never
    "optimises". Otherwise, in order:

    1. no fingerprint                       -> unknown: no claim.
    2. documented non-reasoning model       -> no_knob: no claim (whether the vendor ignores or
       rejects the field is not documented, so nothing is promised either way).
    3. no effort list documented            -> unknown: no claim.
    4. a level the model accepts            -> keep.
    5. otherwise the highest accepted level at or below the caller's -> lower.
    6. none at or below (it would raise)    -> unsupported: leave alone.
    """
    if requested is None:
        return EffortAdvice(None, "keep", "caller wrote no effort -- nothing to validate", None)
    fp = fingerprint_for(model_id)
    if fp is None:
        return EffortAdvice(None, "unknown", "no fingerprint for this model -- no effort claim",
                            requested)
    if fp.reasoning is False:
        return EffortAdvice(None, "no_knob", f"{fp.id} is documented as a non-reasoning model",
                            requested)
    if not fp.efforts:
        return EffortAdvice(None, "unknown",
                            f"{fp.id}: the accepted effort levels were not found on its page",
                            requested)
    if requested not in EFFORT_ORDER:
        return EffortAdvice(None, "unknown",
                            f"'{requested}' is not a level this module knows -- left alone",
                            requested)
    if requested in fp.efforts:
        return EffortAdvice(requested, "keep", f"{fp.id} accepts '{requested}'", requested)
    rank = EFFORT_ORDER.index(requested)
    below = [lv for lv in fp.efforts if lv in EFFORT_ORDER and EFFORT_ORDER.index(lv) < rank]
    if below:
        best = max(below, key=EFFORT_ORDER.index)
        return EffortAdvice(best, "lower",
                            f"{fp.id} does not accept '{requested}'; highest accepted level "
                            f"at or below it is '{best}'", requested)
    return EffortAdvice(None, "unsupported",
                        f"{fp.id} accepts only {'/'.join(fp.efforts)}; none is at or below "
                        f"'{requested}', and raising it is spend the caller did not agree to",
                        requested)


def adapt_effort(body: dict, *, served_model, tier, enabled: bool) -> tuple:
    """Return (body, advice, applied). Rewrites `reasoning_effort` ONLY when every guard holds.

    `body` is never mutated: a shallow copy is returned when the field is rewritten, the same
    object otherwise. The guards, each of which keeps the gateway from changing something the
    caller did not delegate:

      * `enabled`  -- off unless the operator opted in (no env flag exists yet: not wired).
      * `tier`     -- None means PASSTHROUGH: the call is the caller's own and untouched.
      * the caller wrote `reasoning_effort` itself. This function never ADDS the field, and a
        nested `reasoning` object (the Responses spelling) is never rewritten.
      * the advice is `lower`: the only action that changes bytes. `unsupported`, `unknown`
        and `no_knob` leave the body alone because acting on them needs evidence not read.
    """
    requested = caller_effort(body)
    advice = advise_effort(served_model, requested=requested)
    if not enabled or tier is None:
        return body, advice, False
    if not isinstance(body, dict) or not isinstance(body.get(WIRE_FIELD), str):
        return body, advice, False
    if advice.action != "lower" or advice.effort is None:
        return body, advice, False
    out = dict(body)
    out[WIRE_FIELD] = advice.effort
    return out, advice, True
