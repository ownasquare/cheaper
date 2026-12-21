"""OpenAI / Codex fingerprints: the vendor-specific half of the routing cascade.

Sits beside `fingerprints_claude.py` and exposes the same names, so router.py can build a
fingerprint from either module with one function. Pure data, standard library only.

WHAT THIS MODULE IS, AND WHAT IT IS NOT
=======================================
It is the vocabulary and the ladder for requests routed to the OpenAI-compatible route
(`/v1/chat/completions` with OPENAI_COMPAT_FAMILY == "openai"). It is NOT a claim that the
vocabulary predicts difficulty. router.py's header records a replay over ~47,000 real calls
and two transcript replays (AUC 0.517 / 0.499): the regex cascade is a coin flip at
ranking requests by difficulty, and adding patterns was measured not to improve that. The
Codex additions below are therefore justified ONLY as risk vocabulary for the downgrade
veto (a hard match stops the router cutting a correctness-critical request to a cheap
model) and as moderate signals for the mid band. Nothing here has been replayed against
OpenAI traffic: there is no such corpus in this repository, so no ranking gain is claimed
and "near-zero incidental rate" is an unmeasured expectation, not a finding.

THE LADDER, AND WHY FIVE RUNGS COLLAPSE ONTO THREE MODELS
=========================================================
The spec names five rungs -- mini, low, medium, high, codex. The price catalog
(`model_prices.json`, generated from cli/src/peek/models.js) holds NO codex model at all:
`gpt-5.2-codex`, `gpt-5.1-codex-high|medium|low` resolve to no tier and no price, which
would silently switch the dollar ceiling OFF for them. `-high`, `-medium` and `-low` are
also reasoning-effort levels (the spec's own section 3 says effort is orthogonal to the
model), not API model ids; sending them upstream as `model` would be rejected.

So the rungs are a LABEL over the catalog's three route targets, and the effort axis
carries the rest of the resolution:

    rung     canonical tier   openai route target (catalog)    note
    mini     haiku            gpt-5.6-luna                      utility / pre-filter
    low      haiku            gpt-5.6-luna                      RESERVED: no distinct priced model
    medium   sonnet           gpt-5.4
    high     opus             gpt-5.6-sol
    codex    opus             gpt-5.6-sol                       RESERVED: no distinct priced model

`rung_for()` in router.py only ever EMITS mini / medium / high. `low` and `codex` stay in
the ladder so a catalog that later gains a priced codex model can claim them by editing
RUNG_TO_TIER and the route targets, with no change to the dispatch layer. Do NOT add a
codex model id to the catalog here by hand: the catalog is generated.
"""

from __future__ import annotations

import fingerprints_claude as _claude

VENDOR = "openai"

# Ladder, lowest to highest capability. Rank = index (router.py compares ranks, never the
# strings).
RUNGS = ("mini", "low", "medium", "high", "codex")

# rung -> the canonical three-tier name every other layer speaks (metrics, headers,
# pricing.model_tier, classify.js, the OPENAI_MODELS map).
RUNG_TO_TIER = {
    "mini": "haiku",
    "low": "haiku",
    "medium": "sonnet",
    "high": "opus",
    "codex": "opus",
}

# canonical tier -> the rung the router EMITS for it.
TIER_TO_RUNG = {"haiku": "mini", "sonnet": "medium", "opus": "high"}

# Strengths / failure modes from the spec, kept as data so the dashboard and the docs can
# read one source. They are descriptive only; no code branches on them.
RUNG_NOTES = {
    "mini": ("fast classification, keyword extraction, cheap pre-filter",
             "not a completion model for real work"),
    "low": ("triage, classification, simple completions, format conversion",
            "fails on anything needing multi-step reasoning"),
    "medium": ("routine feature work, boilerplate, migrations, docs",
               "struggles with cross-module invariants, concurrency"),
    "high": ("structured implementation, test generation, API contract work",
             "weaker on novel architecture and unfamiliar domains"),
    "codex": ("long multi-file refactors, repo archaeology, cross-module debugging",
              "over-explores simple tasks, verbose diffs, slow on narrow edits"),
}

# Reasoning effort is chosen per TASK CLASS, not per model (spec section 3). The class is
# the content tier the cascade reached, so the mapping is one line:
EFFORT_BY_TIER = {"haiku": "low", "sonnet": "medium", "opus": "high"}

# --- patterns ------------------------------------------------------------------------
# Start from the shared base. Copies, not aliases: a later `.append` on this module must
# never mutate the Claude lists.
STRONG_PATTERNS = list(_claude.STRONG_PATTERNS)
WEAK_GROUPS = {g: list(ps) for g, ps in _claude.WEAK_GROUPS.items()}
RISK_CUE_PATTERN = _claude.RISK_CUE_PATTERN
SONNET_PATTERNS = list(_claude.SONNET_PATTERNS)
MULTISTEP_PATTERNS = list(_claude.MULTISTEP_PATTERNS)

# --- Codex additions (spec section 5) ------------------------------------------------
# HARD band. `race condition` and `deadlock` are already in the shared base, so only the
# three terms the base lacks are added. Each is multiword or a term of art: nobody writes
# "TOCTOU" or "undefined behavior" in passing. (That is an EXPECTATION about incidental
# rate, not a measurement -- no OpenAI traffic corpus exists in this repository.)
STRONG_PATTERNS += [
    r"\bmemory[- ]safety\b", r"\bundefined behaviou?r\b",
    r"\btoctou\b", r"\btime[- ]of[- ]check\b",
]

# WEAK groups for this vendor's traffic (concurrency / security / data / infra). The
# vendor-neutral perf vocabulary (query plan, index, N+1, cache invalidation, latency,
# throughput, benchmark) is NOT repeated here: it lives in the shared SONNET_PATTERNS this
# module copied above, so both vendors get exactly one definition of it.
#
# THESE GROUPS ARE CUE-ONLY, A DELIBERATE NARROWING OF THE SPEC'S "cue OR two domains".
# async / token / secret / schema / migration / index / deploy / container / pipeline are
# the everyday nouns of coding traffic, which is ALL of Codex traffic. As corroborating
# domains, "deploy the schema migration" (data + infra) would classify as an auto-escalate
# request on two words the author used to describe a routine task -- the same
# 80-96%-incidental failure router.py's header measured for `proof`, `thread` and
# `security`. So they escalate only when the noun sits within the co-occurrence window of
# a risk cue ("audit how the auth token is stored"), and they never count toward
# `min_hard_domains`. The shared groups keep the full two-domain rule.
WEAK_GROUPS["async"] = [r"\basync(?:hronous(?:ly)?)?\b"]
WEAK_GROUPS["secrets"] = [r"\btokens?\b", r"\bsecrets?\b", r"\binjection\b"]
WEAK_GROUPS["data"] = [r"\bschemas?\b", r"\bmigrations?\b", r"\bindex(?:es)?\b"]
WEAK_GROUPS["infra"] = [r"\bdeploy(?:s|ed|ing|ments?)?\b", r"\bcontainers?\b",
                        r"\bpipelines?\b"]

# Weak groups that fire ONLY next to a risk cue and never count as an independent domain
# toward `min_hard_domains`.
CUE_ONLY_GROUPS: frozenset = frozenset({"async", "secrets", "data", "infra"})
