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
    "haiku": "claude-haiku-4-5",
    "sonnet": "claude-sonnet-5",
    "opus": "claude-opus-5",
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


# --- Category signals -------------------------------------------------------
# Word-boundary regexes so "auth" doesn't fire on "author", etc.
#
# FIRST-MATCH-WINS IS GONE, and tightening the patterns is NOT the fix. Measured on the
# author's real traffic: dropping the four most-suspected patterns
# (contract/lock/financial/architecture) recovered 1.28% of spend, because
# `_content_tier` returned on the FIRST match and escalated traffic matched several
# patterns at once -- the false positives were mutually REDUNDANT, which made every
# individual pattern look free to keep and the whole set impossible to tune. Reaching
# 31.6% needed 17 of 39 patterns deleted.
#
# So the patterns are split by how much weight one match can carry:
#
#   STRONG -- multiword or unambiguous technical terms. One match is enough. These are
#   the terms whose incidental rate is near zero: nobody writes "SQL injection" or "ABA
#   problem" in passing.
#
#   WEAK -- bare domain words with measured incidental rates of 80-96% (proof 96.0%,
#   thread 89.4%, diagnos 86.8%, security 80.2%). One match means almost nothing. They
#   escalate only with corroboration: either K independent DOMAINS fire, or the word
#   appears within `cooccurrence_window` characters of a risk cue (the "domain noun +
#   risk verb" shape). A bare word on its own no longer escalates anything.
#
# Grouping is by domain so that "thread" + "lock" (both concurrency) counts ONCE, not
# twice -- corroboration has to be independent to mean anything.
_STRONG_PATTERNS = [
    # concurrency
    r"\brace condition\b", r"\bdeadlock\b", r"\bmutex\b", r"\bsemaphore\b",
    r"\baba problem\b", r"\block[- ]free\b", r"\bmemory[- ]order",
    # security
    r"\bsql injection\b", r"\bxss\b", r"\bcsrf\b", r"\bvulnerab", r"\bexploit\b",
    r"\bsanitiz",
    # verification
    r"\bprove that\b", r"\bprovably\b", r"\bformal(?:ly)? (?:correct|verif)",
    # irreversible / high-stakes
    r"\bproduction outage\b", r"\birreversible\b", r"\bdistributed system",
    r"\bdosage\b",
]

_WEAK_GROUPS = {
    "concurrency": [r"\bconcurren(?:t|cy)\b", r"\bthread(?:s|ing|-safe)?\b",
                    r"\block(?:s|ing)?\b", r"\batomic(?:s|ity)?\b"],
    "security": [r"\bsecurity\b", r"\bcrypto(?:graph)?",
                 r"\bauth(?:entication|orization)\b"],
    "verification": [r"\bproof\b", r"\binvariant\b"],
    "legal": [r"\blegal(?:ly)?\b", r"\bcontract\b", r"\bliab(?:le|ility)\b", r"\bregulat"],
    "money": [r"\bfinanc(?:e|ial)\b", r"\btax(?:es|ation)?\b"],
    "medical": [r"\bmedical\b", r"\bdiagnos"],
    "architecture": [r"\barchitect(?:ure|ing)?\b", r"\bconsensus\b", r"\bsharding\b"],
}

# The "risk verb" half of the co-occurrence rule: what someone is DOING to the domain
# noun that makes being wrong expensive.
_RISK_CUE_PATTERN = (
    r"\b(?:audit|review|safe|unsafe|secure|insecure|correct|incorrect|verify|"
    r"guarantee|ensure|prevent|harden|threat|attack|breach|corrupt|leak|bypass|"
    r"race|fail|break|bug|risk|violat|compliance|exploit|inject|escalat|privileg)\w*"
)

_SONNET_PATTERNS = [
    r"\brefactor\b", r"\bimplement\b", r"\bpaginat", r"\bendpoint\b", r"\bmigrat",
    r"\bsummar(?:ize|y)\b", r"\banalyz", r"\bdebug\b", r"\bwrite tests?\b",
    r"\bunit test", r"\bintegrat(?:e|ion)\b", r"\balgorithm\b", r"\boptimi[sz]e\b",
]

# Multi-step / dense signals that nudge from haiku up to sonnet.
_MULTISTEP_PATTERNS = [
    r"\bstep \d\b", r"\bfirst,.*then\b", r"\band then\b", r"\bafterwards?\b",
]

_STRONG_RES = [re.compile(p, re.I) for p in _STRONG_PATTERNS]
_WEAK_RES = {g: [re.compile(p, re.I) for p in ps] for g, ps in _WEAK_GROUPS.items()}
_RISK_CUE_RE = re.compile(_RISK_CUE_PATTERN, re.I)
_SONNET_RES = [re.compile(p, re.I) for p in _SONNET_PATTERNS]
_MULTISTEP_RES = [re.compile(p, re.I) for p in _MULTISTEP_PATTERNS]

_CODE_FENCE = re.compile(r"```")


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


def _risk_cue_near(text: str, rgx, window: int) -> bool:
    """True when a risk cue sits within `window` chars of a match of `rgx`.

    The matched term itself is excluded from the scan (the two flanks are searched
    separately), so a domain word can never corroborate itself.
    """
    for m in rgx.finditer(text):
        lo = max(0, m.start() - window)
        hi = min(len(text), m.end() + window)
        if _RISK_CUE_RE.search(text[lo:m.start()]) or _RISK_CUE_RE.search(text[m.end():hi]):
            return True
    return False


def _hard_signals(text: str, cfg: RouterConfig) -> list[str]:
    """EVERY auto-escalate signal in the text, not the first one.

    Collecting all of them is what makes the pattern set tunable at all: under
    first-match-wins the function returned as soon as anything matched, so a redundant
    false positive was invisible in any measurement and deleting it changed nothing.
    """
    sigs: list[str] = []
    for rgx in _STRONG_RES:
        if rgx.search(text):
            sigs.append(f"unambiguous risk term /{rgx.pattern}/")

    # One hit per DOMAIN: two words from the same domain are one signal, not two.
    domains: list[tuple[str, "re.Pattern[str]"]] = []
    for group, rs in _WEAK_RES.items():
        for r in rs:
            if r.search(text):
                domains.append((group, r))
                break

    if len(domains) >= cfg.min_hard_domains:
        sigs.append("independent risk domains: " + "+".join(g for g, _ in domains))
    else:
        # Too few domains to corroborate each other, so fall back to the other form of
        # corroboration: the domain noun has to be near a risk verb.
        for group, r in domains:
            if _risk_cue_near(text, r, cfg.cooccurrence_window):
                sigs.append(f"{group} term /{r.pattern}/ next to a risk cue")
    return sigs


def _moderate_signals(text: str, cfg: RouterConfig) -> list[str]:
    """Every mid-tier signal in the text. Same all-signals rule as `_hard_signals`."""
    sigs = [f"/{r.pattern}/" for r in _SONNET_RES if r.search(text)]
    if len(text) >= cfg.long_request_chars:
        sigs.append(f"long/dense request ({len(text)} chars)")
    if _CODE_FENCE.search(text):
        sigs.append("contains code block")
    if any(r.search(text) for r in _MULTISTEP_RES):
        sigs.append("multi-step request")
    return sigs


def _content_tier(text: str, cfg: RouterConfig) -> tuple[str, str, bool]:
    """Tier implied by the request content alone (ignoring the requested model).

    Returns (tier, reason, hard). `hard` marks an auto-escalate classification and is
    what arms the quality floor in `decide()`; it is deliberately NOT the same thing as
    "tier == opus", because the requested-model ceiling can cap an auto-escalate request
    down to a lower tier while the floor still has to stop the dollar ceiling cutting
    further.
    """
    hard = _hard_signals(text, cfg)
    if hard:
        return "opus", "auto-escalate: " + "; ".join(hard[:3]), True
    mod = _moderate_signals(text, cfg)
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
           models: Optional[dict] = None) -> Decision:
    """Choose the tier for this request and resolve it to a concrete model id.

    triage_tier: optional override from a live cheap-model triage pass (app.py may
    supply it in "triage" mode); when given it replaces the heuristic content tier.
    models: tier -> model-id map to resolve against (defaults to cfg.models). Pass a
    provider-specific map (e.g. OpenAI model ids) when routing a non-Anthropic client.
    NOTE that this map also decides WHICH VENDOR this call may be answered by: a request
    naming a model from a different vendor than the map serves is passed through
    untouched rather than substituted. See the vendor guard below.
    """
    model_map = models or cfg.models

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
                   f"'{served_family}' -- cross-vendor substitution refused, passthrough")

    text = routable_text(body)
    if triage_tier in TIERS:
        tier, reason = triage_tier, "cheap-model triage verdict"
        # A live model saying "opus" means the same thing the hard patterns mean, and
        # it is strictly better evidence than a regex, so it arms the same floor.
        hard = triage_tier == "opus"
    else:
        tier, reason, hard = _content_tier(text, cfg)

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
                                       f"quality floor -- passthrough")

    return Decision(tier=tier, model=model_map[tier], reason=reason)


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
               provider_health, now) -> MetaRoute:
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

    provider = select_provider(model, provider_health, now)
    if provider is None:
        return _meta_passthrough(
            body, f"{reason}; no usable provider is known for {model} -- passthrough")
    return MetaRoute(Decision(tier=tier, model=model, reason=reason),
                     provider=provider, effort=_meta_effort_for(model))


def decide_meta(body: dict, cfg: RouterConfig, triage_tier: Optional[str] = None,
                provider_health=None, now: Optional[float] = None) -> MetaRoute:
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
        return _meta_core(body, cfg, triage_tier, None, None, provider_health, now)
    fp = MODEL_FINGERPRINTS[key]
    return _meta_core(body, cfg, triage_tier, fp.router_tier, _meta_unit_cost(key),
                      provider_health, now)


def meta_fallback_route(body: dict, cfg: RouterConfig, *, meta_fallback: bool = False,
                        quota_exhausted: bool = False,
                        triage_tier: Optional[str] = None, provider_health=None,
                        now: Optional[float] = None, log=None) -> MetaRoute:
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
                       provider_health, now)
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
                      models: Optional[dict] = None, gemini_ctx=None,
                      kimi_ctx=None) -> Decision:
    """Dispatch on the REQUESTED model's vendor; fall through to `decide()` otherwise.

    The family test is `pricing.detect_family`, the same one the vendor guard uses, so
    the dispatcher and the guard cannot disagree about who a model belongs to. The import
    of the Gemini module is lazy: it imports this module, so a top-level import here
    would be a cycle.

    A request naming a Kimi K2-series model RAISES `fingerprints_kimi.DeprecationError`
    from here, by design (the K2 series is a hard block, not a passthrough). Nothing in
    app.py calls this dispatcher yet; the first caller must catch it and answer with
    `err.http_status` and `err.to_error_body()` rather than let it surface as a 500."""
    fam = detect_family(body.get("model")) if _PRICING else None
    if fam == "google":
        from fingerprints_gemini import decide_gemini  # noqa: WPS433 - deliberate (cycle)
        return decide_gemini(body, cfg, gemini_ctx)
    if fam == "moonshot":
        from fingerprints_kimi import decide_kimi  # noqa: WPS433 - deliberate (cycle)
        return decide_kimi(body, cfg, kimi_ctx)
    return decide(body, cfg, triage_tier=triage_tier, models=models)
