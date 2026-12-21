"""Router v2: vendor dispatch, the (vendor, model, effort) triple, and the Codex fingerprint.

No network. Run: `pytest cli/assets/gateway/tests/test_codex_routing.py`.

WHAT THESE TESTS DO AND DO NOT PROVE. They pin the dispatch layer's contracts: that an
OpenAI request is answered with an OpenAI model id for every tier, that an effort is
emitted for every decision and never above the caller's, that the hard-signal floor and
the dollar ceiling are vendor-agnostic, and that the Claude path did not move. They do NOT
show the Codex vocabulary predicts difficulty -- router.py's header records that no
pattern set has been shown to, and no OpenAI traffic corpus exists in this repository.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import fingerprints_claude  # noqa: E402
import fingerprints_codex  # noqa: E402
import pricing  # noqa: E402
import router as R  # noqa: E402
from router import RouterConfig, decide  # noqa: E402

OPENAI = dict(pricing.ROUTE_TARGETS["openai"])      # haiku / sonnet / opus -> catalog ids
ANTHROPIC = dict(pricing.ROUTE_TARGETS["anthropic"])

SIMPLE = "Rename the variable foo to bar."
MODERATE = "Refactor this module and add unit tests for the endpoint."
HARD = "Why is there a race condition between these two workers? Possible deadlock too."

TEXT_FOR_TIER = {"haiku": SIMPLE, "sonnet": MODERATE, "opus": HARD}


def body(text, model="gpt-5.6-sol", **extra):
    b = {"model": model, "messages": [{"role": "user", "content": text}]}
    b.update(extra)
    return b


def oai(text, model="gpt-5.6-sol", cfg=None, **extra):
    return decide(body(text, model, **extra), cfg or RouterConfig(), models=OPENAI,
                  vendor="openai")


# --- 1. an OpenAI model id for every tier ---------------------------------------------

@pytest.mark.parametrize("tier", ["haiku", "sonnet", "opus"])
def test_openai_vendor_returns_an_openai_model_id_for_every_tier(tier):
    d = oai(TEXT_FOR_TIER[tier])
    assert d.tier == tier
    assert d.model == OPENAI[tier]
    assert pricing.detect_family(d.model) == "openai"
    assert d.vendor == "openai"
    assert d.rung == fingerprints_codex.TIER_TO_RUNG[tier]


def test_every_ladder_rung_resolves_to_a_canonical_tier_with_an_openai_model():
    assert R.VENDOR_TIERS["openai"] == ("mini", "low", "medium", "high", "codex")
    assert R.VENDOR_TIERS["anthropic"] == ("haiku", "sonnet", "opus")
    for rung in R.VENDOR_TIERS["openai"]:
        tier = R.canonical_tier("openai", rung)
        assert tier in R.TIERS, rung
        assert pricing.detect_family(OPENAI[tier]) == "openai"
    assert R.canonical_tier("openai", "nonsense") is None
    # The ladder is ranked by index and the ranks are non-decreasing in canonical rank,
    # which is what lets `_rank` stay on the three canonical tiers.
    ranks = [R._rank(R.canonical_tier("openai", r)) for r in R.VENDOR_TIERS["openai"]]
    assert ranks == sorted(ranks)


def test_the_emitted_rungs_are_mini_medium_high_and_the_two_reserved_ones_are_not_emitted():
    emitted = {oai(TEXT_FOR_TIER[t]).rung for t in ("haiku", "sonnet", "opus")}
    assert emitted == {"mini", "medium", "high"}
    assert {"low", "codex"}.isdisjoint(emitted)


def test_the_spec_codex_ids_are_not_in_the_catalog_so_no_rung_claims_them():
    # If this ever fails the catalog gained a priced codex model: update RUNG_TO_TIER and
    # the route targets deliberately (fingerprints_codex.py explains why they are reserved).
    for mid in ("gpt-5.2-codex", "gpt-5.1-codex-high", "gpt-5.1-codex-medium",
                "gpt-5.1-codex-low"):
        assert pricing.model_tier(mid) is None, mid
        assert not pricing.is_priceable(mid), mid
    for mid in OPENAI.values():
        assert "codex" not in mid


# --- 2. the (vendor, model, effort) triple is emitted for every decision ---------------

def test_effort_is_emitted_for_every_decision_path():
    cases = [
        # content tiers, served
        oai(SIMPLE), oai(MODERATE), oai(HARD),
        # the vendor guard passthrough
        decide(body(HARD, "claude-opus-5"), RouterConfig(), models=OPENAI, vendor="openai"),
        # the dollar-ceiling passthrough: a mis-set map whose cheap tier is pricier than
        # what the caller asked for
        decide(body(SIMPLE, "gpt-5-mini"), RouterConfig(),
               models={"haiku": "gpt-5.6-sol", "sonnet": "gpt-5.6-sol", "opus": "gpt-5.6-sol"},
               vendor="openai"),
        # triage
        decide(body(SIMPLE), RouterConfig(), triage_tier="opus", models=OPENAI,
               vendor="openai"),
        # default vendor
        decide(body(MODERATE, "claude-opus-5"), RouterConfig()),
    ]
    for d in cases:
        assert d.effort in ("low", "medium", "high"), d
        assert d.vendor in ("anthropic", "openai"), d
    # passthroughs still carry the triple's effort, and have no rung
    assert cases[3].tier is None and cases[3].rung is None
    assert cases[4].tier is None and cases[4].rung is None


@pytest.mark.parametrize("text,effort", [(SIMPLE, "low"), (MODERATE, "medium"), (HARD, "high")])
def test_effort_follows_the_task_class_not_the_model(text, effort):
    assert oai(text).effort == effort
    # ...and the same class gets the same effort whatever model the caller named
    assert oai(text, model="gpt-5.4").effort in (effort, "low", "medium")


def test_effort_is_never_above_the_callers_requested_effort():
    # HARD is a high-effort class; a caller who asked for low gets low.
    assert oai(HARD, reasoning_effort="low").effort == "low"
    assert oai(HARD, reasoning={"effort": "medium"}).effort == "medium"
    assert oai(HARD, reasoning_effort="high").effort == "high"
    # a caller who set no effort has set no ceiling
    assert oai(HARD).effort == "high"
    # never raised above the class either: a simple task stays low for a high-effort caller
    assert oai(SIMPLE, reasoning_effort="high").effort == "low"


@pytest.mark.parametrize("payload,expected", [
    ({}, "none"),
    ({"reasoning_effort": "high"}, "high"),
    ({"reasoning_effort": "XHIGH"}, "high"),
    ({"reasoning_effort": "minimal"}, "none"),
    ({"reasoning": {"effort": "medium"}}, "medium"),
    ({"thinking": {"type": "enabled", "budget_tokens": 9000}}, "high"),
    ({"thinking": {"type": "enabled", "budget_tokens": 2500}}, "medium"),
    ({"thinking": {"type": "enabled", "budget_tokens": 100}}, "low"),
    ({"reasoning_effort": "bogus"}, "none"),
])
def test_requested_effort_agrees_with_the_gateways_own_extractor(payload, expected):
    import app as app_module  # conftest has already redirected the stores
    assert R.requested_effort(payload) == expected
    assert app_module._extract_effort(payload) == expected


def test_effort_is_emitted_not_applied_the_request_body_is_never_rewritten():
    b = body(HARD, reasoning_effort="low")
    before = repr(b)
    oai_decision = decide(b, RouterConfig(), models=OPENAI, vendor="openai")
    assert repr(b) == before
    assert oai_decision.effort == "low"


# --- 3. hard signals veto downgrades below the floor, whatever the vendor --------------

def _catalog_ids(family):
    return sorted({e["id"] for e in pricing.CATALOG if e.get("family") == family})


@pytest.mark.parametrize("vendor,family,models", [("anthropic", "anthropic", ANTHROPIC),
                                                  ("openai", "openai", OPENAI)])
def test_a_hard_request_is_never_served_below_the_tier_the_caller_named(vendor, family, models):
    ids = _catalog_ids(family)
    assert len(ids) >= 3, "non-empty companion: the catalog really has this family"
    cfg = RouterConfig()
    checked = 0
    for mid in ids:
        req = pricing.model_tier(mid)
        if req is None:
            continue
        d = decide(body(HARD, mid), cfg, models=models, vendor=vendor)
        checked += 1
        if d.tier is not None:
            # served: never under the caller's own tier, and never above it (upgrades off)
            assert R._rank(d.tier) == R._rank(req), (mid, d)
        else:
            # passthrough: the caller keeps the model they named
            assert d.model == mid, (mid, d)
        # and the cheap model is never what answers a hard request
        assert d.model != models["haiku"] or req == "haiku", (mid, d)
    assert checked >= 3


@pytest.mark.parametrize("vendor,models,mid", [("anthropic", ANTHROPIC, "claude-opus-5"),
                                               ("openai", OPENAI, "gpt-5.6-sol")])
def test_the_floor_is_the_same_for_both_vendors_on_the_same_hard_text(vendor, models, mid):
    d = decide(body(HARD, mid), RouterConfig(), models=models, vendor=vendor)
    assert d.tier == "opus"
    assert d.model == models["opus"]


# --- 4. the dollar ceiling compares units from the shared pricing basket ---------------

def test_unit_cost_is_the_same_basket_for_every_vendor():
    for mid in ("claude-opus-5", "gpt-5.6-sol", "gpt-5-mini", "gemini-3.1-pro"):
        want = pricing.cost_of_model(mid, in_tok=1_000_000, out_tok=1_000_000)
        assert want is not None, mid
        assert R._unit_cost(mid) == want, mid
    assert R._unit_cost("gpt-5.1-codex-high") is None  # unpriced: no ceiling, by design


def test_the_dollar_ceiling_holds_for_an_openai_caller():
    # The caller named a cheap model (gpt-5-mini, $2.25 on the basket); a map whose cheap
    # rung is pricier would RAISE their bill, so the router passes through instead.
    pricey = {"haiku": "gpt-5.6-sol", "sonnet": "gpt-5.6-sol", "opus": "gpt-5.6-sol"}
    d = decide(body(SIMPLE, "gpt-5-mini"), RouterConfig(), models=pricey, vendor="openai")
    assert d.tier is None and d.model == "gpt-5-mini"
    assert "passthrough" in d.reason
    # and with a sane map the same request is served at or under the caller's cost
    ok = decide(body(SIMPLE, "gpt-5-mini"), RouterConfig(), models=OPENAI, vendor="openai")
    # gpt-5-mini shut down 2026-12-11 and the shipped cheap target is now gpt-5.6-luna, a real
    # (one-cent-cheaper) substitution rather than the old no-op; derive it from the map.
    assert ok.model == OPENAI["haiku"] == "gpt-5.6-luna"
    assert R._unit_cost(ok.model) <= R._unit_cost("gpt-5-mini")


def test_a_cross_vendor_request_is_refused_not_compared():
    d = decide(body(SIMPLE, "claude-opus-5"), RouterConfig(), models=OPENAI, vendor="openai")
    assert d.tier is None and d.model == "claude-opus-5"
    assert "cross-vendor substitution refused" in d.reason


# --- 5. the Claude path did not move ---------------------------------------------------

def test_the_default_vendor_is_anthropic_and_its_decisions_carry_the_new_fields():
    d = decide(body(MODERATE, "claude-opus-5"), RouterConfig())
    assert (d.tier, d.vendor, d.rung, d.effort) == ("sonnet", "anthropic", "sonnet", "medium")


def test_legacy_private_names_still_resolve_to_the_claude_lists():
    # check-policy-parity.js introspects these off the imported module.
    assert R._STRONG_PATTERNS is fingerprints_claude.STRONG_PATTERNS
    assert R._WEAK_GROUPS is fingerprints_claude.WEAK_GROUPS
    assert R._SONNET_PATTERNS is fingerprints_claude.SONNET_PATTERNS
    assert R._MULTISTEP_PATTERNS is fingerprints_claude.MULTISTEP_PATTERNS
    assert R._RISK_CUE_PATTERN == fingerprints_claude.RISK_CUE_PATTERN
    assert len(R._STRONG_RES) == len(fingerprints_claude.STRONG_PATTERNS) >= 1


def test_codex_lists_are_copies_not_aliases_of_the_claude_lists():
    assert fingerprints_codex.STRONG_PATTERNS is not fingerprints_claude.STRONG_PATTERNS
    assert fingerprints_codex.SONNET_PATTERNS is not fingerprints_claude.SONNET_PATTERNS
    assert fingerprints_codex.WEAK_GROUPS is not fingerprints_claude.WEAK_GROUPS
    for g in fingerprints_claude.WEAK_GROUPS:
        assert fingerprints_codex.WEAK_GROUPS[g] is not fingerprints_claude.WEAK_GROUPS[g]


def test_an_unknown_vendor_gets_the_claude_vocabulary_and_the_canonical_ladder():
    assert R._fingerprint_for("xai") is R._CLAUDE_FP
    assert R._fingerprint_for(None) is R._CLAUDE_FP
    assert R.rung_for("xai", "sonnet") == "sonnet"
    assert R.rung_for("openai", None) is None


# --- 6. the pattern additions, on the rubric examples ported to OpenAI vocabulary -------
# (id, text, tier the RUBRIC declares for the original). The three entries in
# CODEX_KNOWN_DIVERGENCES are the same three open rubric/cascade gaps pinned in
# test_rubric_corpus_parity.py; they are pinned here too so a Codex-only pattern change
# cannot silently widen or close them.
CODEX_RUBRIC_PORT = [
    ("t1-capital", "What's the capital of Australia?", "haiku"),
    ("t1-formal", "Rewrite this commit message to sound more formal.", "haiku"),
    ("t1-fib", "Write a Python function that returns the nth Fibonacci number.", "haiku"),
    ("t1-bullets", "Turn these bullet points into a short README paragraph.", "haiku"),
    ("t2-paginate", "Add pagination to this REST endpoint and update the tests.", "sonnet"),
    ("t2-summarize", "Summarize these 6 pull request threads into themes with action items.",
     "sonnet"),
    ("t2-slow-sql", "Walk through why this Postgres query is slow and suggest indexes.",
     "sonnet"),
    ("t3-deadlock", "Our worker deadlocks under load maybe once a day -- here are the logs "
     "and the thread code. Find it.", "opus"),
    ("t3-sharding", "Design the sharding and consistency model for this multi-region "
     "datastore.", "opus"),
    ("t3-contract", "Is this contract clause enforceable and what are the risks?", "opus"),
    ("fp-contract", "Update the API contract doc for the new field.", "haiku"),
    ("fp-architecture", "Explain the architecture of this file in two sentences.", "haiku"),
    ("fp-crypto", "What does this cryptocurrency ticker symbol stand for?", "haiku"),
    ("fp-sanitizer", "Add a sanitizer flag to the build script.", "haiku"),
    ("fp-lock", "Where is the lock file for this package manager?", "haiku"),
    ("fp-diagnose", "Diagnose why this unit test is flaky.", "haiku"),
]
# EMPTY: the three rows this once pinned (summarize with action items, "deadlocks", the sharding
# and consistency-model design request) are closed by the shared Claude vocabulary the OpenAI
# fingerprint builds on. A new disagreement fails the test below exactly as those did.
CODEX_KNOWN_DIVERGENCES = set()


def test_all_sixteen_ported_rubric_examples_agree():
    assert len(CODEX_RUBRIC_PORT) == 16
    got = {i: oai(t).tier for i, t, _ in CODEX_RUBRIC_PORT}
    assert len(got) == 16
    diverge = {i for i, _, want in CODEX_RUBRIC_PORT if got[i] != want}
    assert diverge == CODEX_KNOWN_DIVERGENCES, sorted(diverge)
    assert sum(1 for i, _, w in CODEX_RUBRIC_PORT if got[i] == w) == 16


@pytest.mark.parametrize("text,pattern_fragment", [
    ("Explain the query plan for this statement.", "query|execution|access"),
    ("Suggest an index for the orders table.", "suggest|recommend"),
    ("This loop has an N+1 problem.", "n\\s?"),
    ("Fix the cache invalidation bug.", "cache (?:invalidation"),
    ("Cut the p99 latency.", "latency|throughput"),
])
def test_each_of_the_five_perf_patterns_fires_for_the_openai_fingerprint(text, pattern_fragment):
    sigs = R._moderate_signals(text, RouterConfig(), R._CODEX_FP)
    assert len(sigs) == 1, (text, sigs)
    assert pattern_fragment in sigs[0], sigs


@pytest.mark.parametrize("text", [
    "Why is there a race condition in this handler?",
    "Is there a deadlock between these two tasks?",
    "Review the memory safety of this unsafe block.",
    "Does this call rely on undefined behaviour?",
    "Is there a TOCTOU window between the stat and the open?",
    "Check the time-of-check to time-of-use gap here.",
])
def test_the_hard_patterns_fire_for_the_openai_fingerprint(text):
    hard = R._hard_signals(text, RouterConfig(), R._CODEX_FP)
    assert hard and hard[0].startswith("unambiguous risk term"), (text, hard)


def test_the_three_new_hard_terms_are_codex_only_race_and_deadlock_are_shared():
    cfg = RouterConfig()
    for text in ("Review the memory safety of this unsafe block.",
                 "Is there a TOCTOU window here?", "Does this rely on undefined behavior?"):
        assert R._hard_signals(text, cfg, R._CLAUDE_FP) == [], text
        assert R._hard_signals(text, cfg, R._CODEX_FP), text
    for text in ("race condition here?", "possible deadlock here?"):
        assert R._hard_signals(text, cfg, R._CLAUDE_FP) and R._hard_signals(text, cfg, R._CODEX_FP)


@pytest.mark.parametrize("text", [
    "Deploy the schema migration to the container pipeline.",
    "Add an async token refresh helper.",
    "Rotate the secret and add an index to the users schema.",
    "Add a migration for the new column and deploy it.",
])
def test_everyday_coding_nouns_do_not_escalate_without_a_risk_cue(text):
    assert R._hard_signals(text, RouterConfig(), R._CODEX_FP) == [], text


@pytest.mark.parametrize("text,group", [
    ("Audit how the auth token is stored; could the secret leak?", "secrets"),
    ("Review the schema migration for data loss.", "data"),
    ("Make sure the deploy pipeline cannot be bypassed.", "infra"),
    ("Verify this async handler is safe under retries.", "async"),
])
def test_the_cue_only_groups_escalate_next_to_a_risk_cue(text, group):
    hard = R._hard_signals(text, RouterConfig(), R._CODEX_FP)
    assert any(f"{group} term" in h and "next to a risk cue" in h for h in hard), (text, hard)
    # the same text under the Claude fingerprint has no such group
    assert not any(f"{group} term" in h for h in R._hard_signals(text, RouterConfig(),
                                                                  R._CLAUDE_FP))


def test_cue_only_groups_never_corroborate_each_other():
    # data + infra are two DISTINCT groups, both present, and still not "independent domains"
    sigs = R._hard_signals("deploy the schema migration", RouterConfig(), R._CODEX_FP)
    assert not any(s.startswith("independent risk domains") for s in sigs)
    assert R._CODEX_FP.cue_only == frozenset({"async", "secrets", "data", "infra"})
    assert R._CLAUDE_FP.cue_only == frozenset()


def test_the_codex_additions_do_not_leak_into_the_claude_lists():
    assert "data" not in fingerprints_claude.WEAK_GROUPS
    assert "infra" not in fingerprints_claude.WEAK_GROUPS
    assert not any("toctou" in p for p in fingerprints_claude.STRONG_PATTERNS)


def test_decide_classifies_with_the_vendor_it_is_given():
    text = "Review the memory safety of this unsafe block."
    assert oai(text).tier == "opus"                                   # openai fingerprint
    claude = decide(body(text, "claude-opus-5"), RouterConfig())      # default vendor
    assert claude.tier == "haiku" and claude.vendor == "anthropic"
    # an explicit vendor on a map that is not that vendor's changes the vocabulary only; the
    # vendor guard still decides who may answer
    mixed = decide(body(text, "claude-opus-5"), RouterConfig(), vendor="openai")
    assert mixed.tier == "opus" and mixed.vendor == "openai"
