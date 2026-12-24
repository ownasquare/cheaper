"""Parity gate for the Meta (Llama / Muse) route: `router.decide_meta()` and
`router.meta_fallback_route()` against the complexity rubric and the Meta fingerprint table.

WHAT IS AND IS NOT BEING CLAIMED. Every Meta price below comes from the owner-supplied
spec (see `fingerprints_meta.PROVENANCE`) and was not checked against a provider page.
These tests prove the ROUTING LOGIC is consistent with that table. They do not prove the
table is true.

THE SIXTEEN CASES. The table `CASES` is sixteen rows, one per assertion family the spec
lists: hard -> Wonder (3), moderate -> Ember (2), light + tools -> Maverick (4), light
bulk -> Scout (5), a legacy 3.3-70B caller never being selected (1), and the case where
the tier ceiling and the dollar ceiling disagree (1). The prompts are rubric examples
whose tier is IDENTICAL on origin/dev and on the router-rubric-parity branch (checked by
running `_content_tier` on both); the rubric examples whose tier moves between those two
branches (`fp-sanitizer`, and the four strict xfails) are deliberately not used, so this
file does not change meaning when that branch lands.

THE CALLER IS A WONDER CALLER for the classification rows, exactly as the rubric test uses
an Opus caller: the requested-model ceiling would otherwise cap the verdict and the test
would be measuring the ceiling instead of the cascade.
"""

import dataclasses
import inspect
import logging
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import fingerprints_meta as FM  # noqa: E402
import pricing  # noqa: E402
import router as R  # noqa: E402
from router import RouterConfig, decide, decide_meta, meta_fallback_route  # noqa: E402

CFG = RouterConfig()
NOW = 1_800_000_000.0

WONDER = "meta/muse-wonder-full"
EMBER = "meta/muse-ember-1.1"
SPARK = "meta/muse-spark-open"
MAVERICK = "meta/llama-4-maverick"
SCOUT = "meta/llama-4-scout"
LEGACY = "meta/llama-3.3-70b"


def body(text, model=WONDER, tools=False, system=None):
    b = {"model": model, "messages": [{"role": "user", "content": text}]}
    if tools:
        b["tools"] = [{"name": "run_tests", "input_schema": {"type": "object"}}]
    if system is not None:
        b["system"] = system
    return b


def H(healthy=True, age=3600.0):
    return FM.ProviderHealth(healthy=healthy, checked_at=NOW - age)


# (id, text, caller model, has tools, expected model or None for passthrough)
CASES = [
    # --- hard -> Wonder ----------------------------------------------------------
    ("hard-contract", "Is this contract clause enforceable and what are the risks?",
     WONDER, False, WONDER),
    ("hard-deadlock-proof",
     "Diagnose this deadlock between two locks and prove the fix is correct.",
     WONDER, False, WONDER),
    ("hard-sql-injection", "Is this endpoint vulnerable to SQL injection?",
     WONDER, False, WONDER),
    # --- moderate -> Ember -------------------------------------------------------
    ("mod-pagination", "Add pagination to this REST endpoint and update the tests.",
     WONDER, False, EMBER),
    ("mod-refactor", "Refactor this module and add unit tests for the endpoint.",
     WONDER, False, EMBER),
    # --- light + tool use -> Maverick -------------------------------------------
    ("tools-capital", "What's the capital of Australia?", WONDER, True, MAVERICK),
    ("tools-fibonacci", "Write a Python function that returns the nth Fibonacci number.",
     WONDER, True, MAVERICK),
    ("tools-lock-file", "Where is the lock file for this package manager?",
     WONDER, True, MAVERICK),
    ("tools-contract-doc", "Update the API contract doc for the new field.",
     WONDER, True, MAVERICK),
    # --- light bulk (no tools) -> Scout -----------------------------------------
    ("bulk-formal", "Rewrite this sentence to sound more formal: the meeting is moved.",
     WONDER, False, SCOUT),
    ("bulk-bullets", "Turn these bullet points into a short paragraph.",
     WONDER, False, SCOUT),
    ("bulk-architecture", "Explain the architecture of this file in two sentences.",
     WONDER, False, SCOUT),
    ("bulk-cryptocurrency", "What does this cryptocurrency ticker symbol stand for?",
     WONDER, False, SCOUT),
    ("bulk-diagnose-test", "Diagnose why this unit test is flaky.", WONDER, False, SCOUT),
    # --- legacy 3.3-70B is recognised but never SELECTED -------------------------
    ("legacy-caller", "Turn these bullet points into a short paragraph.",
     LEGACY, False, SCOUT),
    # --- tier ceiling and dollar ceiling disagree --------------------------------
    # Ember is $0.42 on the basket and Maverick $1.25: the tier cap alone would route
    # an Ember caller to Maverick and RAISE their bill.
    ("ceiling-disagree", "What's the capital of Australia?", EMBER, True, None),
]


def test_the_case_table_is_sixteen_rows():
    assert len(CASES) == 16
    assert len({c[0] for c in CASES}) == 16


@pytest.mark.parametrize(
    "text,caller,tools,expected",
    [pytest.param(t, c, tl, e, id=i) for i, t, c, tl, e in CASES])
def test_decide_meta_routes_the_rubric_cases(text, caller, tools, expected):
    r = decide_meta(body(text, caller, tools), CFG, now=NOW)
    if expected is None:
        assert r.tier is None, r.reason
        assert r.model == caller          # passthrough keeps the caller's own model
        assert r.provider is None
    else:
        assert r.model == expected, r.reason
        assert r.tier is not None and r.provider is not None
    assert r.model != LEGACY or expected is None


# --- fingerprint table ------------------------------------------------------------

def test_the_table_has_the_seven_models_in_rank_order():
    ranked = sorted(FM.MODEL_FINGERPRINTS.values(), key=lambda f: f.tier_rank)
    assert [f.model_id for f in ranked] == [
        WONDER, EMBER, SPARK, "meta/muse-glimmer-1.5", MAVERICK, SCOUT, LEGACY]
    assert [f.tier_rank for f in ranked] == [1, 2, 3, 4, 5, 6, 7]
    for key, fp in FM.MODEL_FINGERPRINTS.items():
        assert fp.model_id == key
        assert fp.input_price > 0 and fp.output_price > 0 and fp.context_window > 0
        assert fp.router_tier in R.TIERS


def test_only_four_models_are_route_targets():
    assert FM.route_target_ids() == {WONDER, EMBER, MAVERICK, SCOUT}
    roles = {k: f.role for k, f in FM.MODEL_FINGERPRINTS.items()}
    assert {k for k, r in roles.items() if r == FM.ROLE_TARGET} == FM.route_target_ids()
    assert roles[LEGACY] == FM.ROLE_LEGACY
    for tier in R.TIERS:
        for tools in (False, True):
            assert FM.route_target(tier, tools) in FM.route_target_ids()


def test_no_request_is_ever_routed_to_a_legacy_or_fingerprint_only_model():
    texts = [c[1] for c in CASES] + ["", "hi", "Prove that this lock-free queue is safe."]
    for caller in FM.MODEL_FINGERPRINTS:
        for text in texts:
            for tools in (False, True):
                for cfg in (CFG, RouterConfig(allow_upgrade_above_requested=True),
                            RouterConfig(min_tier="sonnet")):
                    r = decide_meta(body(text, caller, tools), cfg, now=NOW)
                    if r.tier is not None:
                        assert r.model in FM.route_target_ids(), (caller, text, r.reason)


def test_there_is_no_effort_ladder_for_meta():
    assert FM.effort_for(WONDER) == "max"
    for key, fp in FM.MODEL_FINGERPRINTS.items():
        if key != WONDER:
            assert fp.effort_levels == () and FM.effort_for(key) is None, key
    assert FM.MODEL_FINGERPRINTS[WONDER].effort_levels == ("max",)
    assert decide_meta(body("Is this endpoint vulnerable to SQL injection?"),
                       CFG, now=NOW).effort == "max"
    assert decide_meta(body("Add pagination to this REST endpoint."),
                       CFG, now=NOW).effort is None


def test_meta_prices_stay_out_of_the_shared_catalog():
    # pricing.py asserts llama-4-maverick is unpriceable and decide() relies on it; the
    # fingerprint table is the Meta route's own price sheet instead.
    for key in FM.MODEL_FINGERPRINTS:
        assert not pricing.is_priceable(key), key
        assert pricing.cost_of_model(key, 1e6, 1e6) is None, key
    assert not pricing.is_priceable("llama-4-maverick")


@pytest.mark.parametrize("model_id,key", [
    ("meta/muse-ember-1.1", EMBER), ("muse-ember-1.1", EMBER),
    ("Meta/Muse-Wonder-Full", WONDER),
    ("meta-llama/Llama-4-Maverick-17B-128E-Instruct", MAVERICK),
    ("llama-4-scout:free", SCOUT), ("llama-3.3-70b", LEGACY),
    ("muse-ember-2", None), ("muse-ember", None), ("gpt-5", None),
    ("claude-opus-5", None), ("", None), (None, None),
])
def test_resolve_meta_model(model_id, key):
    assert FM.resolve_meta_model(model_id) == key


def test_unit_cost_ordering_is_the_reason_the_dollar_ceiling_exists():
    c = {k: FM.unit_cost(k) for k in (WONDER, EMBER, MAVERICK, SCOUT)}
    assert c[SCOUT] < c[EMBER] < c[MAVERICK] < c[WONDER]
    assert FM.unit_cost("gpt-5") is None


# --- ceilings, floors, guards -----------------------------------------------------

def test_a_cheap_caller_with_hard_content_is_not_upgraded_to_wonder():
    r = decide_meta(body("Is this endpoint vulnerable to SQL injection?", SCOUT),
                    CFG, now=NOW)
    assert r.model != WONDER and r.model == SCOUT
    assert "capped to requested 'haiku'" in r.reason


def test_an_ember_caller_with_hard_content_stays_on_ember():
    r = decide_meta(body("Is this endpoint vulnerable to SQL injection?", EMBER),
                    CFG, now=NOW)
    assert r.model == EMBER


def test_upgrades_only_happen_when_explicitly_allowed():
    up = RouterConfig(allow_upgrade_above_requested=True)
    r = decide_meta(body("Is this endpoint vulnerable to SQL injection?", SCOUT), up,
                    now=NOW)
    assert r.model == WONDER


def test_the_dollar_ceiling_lets_a_cheaper_caller_keep_a_cheaper_route():
    # Spark ($5.50) caller, light tool-using content: Maverick $1.25 is genuinely cheaper.
    r = decide_meta(body("What's the capital of Australia?", SPARK, tools=True), CFG,
                    now=NOW)
    assert r.model == MAVERICK


def test_min_tier_raises_a_light_request():
    r = decide_meta(body("What's the capital of Australia?"),
                    RouterConfig(min_tier="sonnet"), now=NOW)
    assert r.model == EMBER and "raised to min_tier" in r.reason


def test_a_triage_verdict_replaces_the_heuristic():
    r = decide_meta(body("What's the capital of Australia?"), CFG, triage_tier="sonnet",
                    now=NOW)
    assert r.model == EMBER and "triage" in r.reason


def test_another_vendors_model_is_refused_not_substituted():
    r = decide_meta(body("What's the capital of Australia?", "claude-opus-5"), CFG, now=NOW)
    assert r.tier is None and r.model == "claude-opus-5"
    assert "cross-vendor substitution refused" in r.reason


def test_an_unrecognised_model_passes_through_while_upgrades_are_disabled():
    r = decide_meta(body("Is this endpoint vulnerable to SQL injection?", "gizmo-1"),
                    CFG, now=NOW)
    assert r.tier is None and r.model == "gizmo-1"
    ok = decide_meta(body("Is this endpoint vulnerable to SQL injection?", "gizmo-1"),
                     RouterConfig(allow_upgrade_above_requested=True), now=NOW)
    assert ok.model == WONDER


def test_only_the_latest_human_turn_is_routable():
    sys_prompt = "You must prevent every deadlock and SQL injection. " * 120
    r = decide_meta(body("hi", WONDER, system=sys_prompt), CFG, now=NOW)
    assert r.model == SCOUT
    code = "\n".join(l for l in inspect.getsource(R._meta_core).splitlines()
                     if not l.strip().startswith("#"))
    assert "routable_text(body)" in code and "extract_text(" not in code


def test_the_provider_is_not_on_the_caller_facing_decision():
    r = decide_meta(body("Add pagination to this REST endpoint."), CFG, now=NOW)
    assert "provider" not in {f.name for f in dataclasses.fields(R.Decision)}
    assert r.provider is not None and r.provider.provider == "meta-api"


def test_decide_itself_was_not_touched():
    src = inspect.getsource(decide)
    assert "decide_meta" not in src and "fingerprints_meta" not in src
    # `vendor` is the Router v2 dispatch parameter (selects the fingerprint; defaults to
    # anthropic, so every existing call is unchanged). The Meta work still adds NOTHING to
    # decide(): the source check above is what pins that, and this list pins the rest.
    # `bias_tier` is the success_bias seam (2026-12-21, the owner lifted board hard rule 1 for it): keyword-only,
    # default None, and None is a no-op (tests/test_success_bias_seam.py). It is not Meta's.
    params = inspect.signature(decide).parameters
    assert list(params) == ["body", "cfg", "triage_tier", "models", "vendor", "bias_tier"]
    assert params["bias_tier"].kind is inspect.Parameter.KEYWORD_ONLY and params["bias_tier"].default is None


# --- providers --------------------------------------------------------------------

def test_providers_rank_fully_quoted_before_input_only_quotes():
    assert [q.provider for q in FM.rank_providers(SCOUT)] == [
        "openrouter", "architect-inference", "deepinfra"]
    assert [q.provider for q in FM.rank_providers(MAVERICK)] == ["aws-bedrock", "upend"]


def test_with_no_health_data_the_cheapest_priced_provider_is_used():
    c = FM.select_provider(MAVERICK, None, NOW)
    assert c.provider == "aws-bedrock" and c.health == "unknown" and c.input_price == 0.240


def test_the_cheapest_healthy_provider_wins():
    health = {"aws-bedrock": H(True), "upend": H(True)}
    assert FM.select_provider(MAVERICK, health, NOW).provider == "aws-bedrock"
    assert FM.select_provider(MAVERICK, health, NOW).health == "fresh"


def test_an_unhealthy_top_provider_falls_to_the_next_in_rank_order():
    health = {"aws-bedrock": H(False), "upend": H(True)}
    c = FM.select_provider(MAVERICK, health, NOW)
    assert c.provider == "upend" and c.rank == 1


def test_a_stale_top_provider_falls_to_a_fresh_healthy_one():
    health = {"aws-bedrock": H(True, age=FM.HEALTH_MAX_AGE_S + 1), "upend": H(True)}
    assert FM.select_provider(MAVERICK, health, NOW).provider == "upend"


def test_when_nothing_is_fresh_the_first_not_known_unhealthy_provider_is_used():
    old = FM.HEALTH_MAX_AGE_S + 1
    health = {"aws-bedrock": H(True, age=old), "upend": H(True, age=old)}
    c = FM.select_provider(MAVERICK, health, NOW)
    assert c.provider == "aws-bedrock" and c.health == "stale"


def test_a_healthy_deepinfra_beats_an_unhealthy_scout_leader():
    health = {"openrouter": H(False), "deepinfra": H(True)}
    assert FM.select_provider(SCOUT, health, NOW).provider == "deepinfra"


def test_health_can_be_keyed_per_model():
    health = {(MAVERICK, "aws-bedrock"): H(False), "upend": H(True)}
    assert FM.select_provider(MAVERICK, health, NOW).provider == "upend"


def test_no_provider_when_all_are_known_unhealthy_means_passthrough():
    health = {"aws-bedrock": H(False), "upend": H(False)}
    assert FM.select_provider(MAVERICK, health, NOW) is None
    r = decide_meta(body("What's the capital of Australia?", WONDER, tools=True), CFG,
                    provider_health=health, now=NOW)
    assert r.tier is None and "no usable provider" in r.reason


def test_a_model_with_no_providers_yields_none():
    assert FM.select_provider("meta/muse-glimmer-1.5", None, NOW) is None
    assert FM.select_provider("not-a-model", None, NOW) is None


# --- meta_fallback ----------------------------------------------------------------

def _fb(text, model, tools=False, **kw):
    log = []
    kw.setdefault("meta_fallback", True)
    kw.setdefault("quota_exhausted", True)
    r = meta_fallback_route(body(text, model, tools), CFG, now=NOW, log=log.append, **kw)
    return r, log


def test_meta_fallback_defaults_to_off():
    r = meta_fallback_route(body("Is this endpoint vulnerable to SQL injection?",
                                 "claude-opus-5"), CFG, quota_exhausted=True, now=NOW)
    assert r.tier is None and r.substitution is None and "is off" in r.reason


def test_meta_fallback_needs_quota_to_actually_be_exhausted():
    r, log = _fb("Is this endpoint vulnerable to SQL injection?", "claude-opus-5",
                 quota_exhausted=False)
    assert r.tier is None and log == [] and "not exhausted" in r.reason


def test_a_hard_claude_request_overflows_to_wonder_and_is_logged():
    r, log = _fb("Is this endpoint vulnerable to SQL injection?", "claude-opus-5")
    assert r.model == WONDER and r.tier == "opus" and r.provider.provider == "meta-api"
    assert len(log) == 1 and log[0] is r.substitution
    rec = r.substitution
    assert (rec["event"], rec["from_model"], rec["from_family"], rec["to_model"]) == (
        "meta_fallback", "claude-opus-5", "anthropic", WONDER)
    assert rec["to_unit_cost"] < rec["from_unit_cost"]
    assert "meta_fallback: quota exhausted" in r.reason


def test_a_moderate_claude_request_overflows_to_ember():
    r, _ = _fb("Add pagination to this REST endpoint and update the tests.",
               "claude-sonnet-5")
    assert r.model == EMBER


def test_a_light_claude_request_splits_on_tools():
    assert _fb("What's the capital of Australia?", "claude-haiku-4-5")[0].model == SCOUT
    assert _fb("What's the capital of Australia?", "claude-haiku-4-5",
               tools=True)[0].model == MAVERICK


def test_the_fallback_cannot_exceed_the_callers_own_tier():
    r, _ = _fb("Is this endpoint vulnerable to SQL injection?", "claude-haiku-4-5")
    assert r.model == SCOUT and r.model != WONDER


def test_the_fallback_declines_what_it_cannot_place():
    r, log = _fb("hi", "gizmo-1")
    assert r.tier is None and log == [] and "no known tier" in r.reason
    r, log = _fb("hi", EMBER)
    assert r.tier is None and log == [] and "already a Meta model" in r.reason


def test_the_fallback_logs_through_the_logger_when_no_sink_is_given(caplog):
    with caplog.at_level(logging.WARNING, logger="cheaper.meta_fallback"):
        meta_fallback_route(body("Add pagination to this REST endpoint.", "claude-sonnet-5"),
                            CFG, meta_fallback=True, quota_exhausted=True, now=NOW)
    assert any("meta_fallback" in m for m in caplog.messages)


def test_app_py_wires_the_meta_route_behind_the_meta_gateway_switch():
    # Wired in test_app_meta_wiring.py's subject. What this pins is the SHAPE: every use of
    # the Meta route in app.py is gated on META_GW (off unless ROUTER_META_UPSTREAMS is set)
    # and the fallback passes meta_fallback=True only from the callback that
    # `_meta_fallback_for` builds when META_GW.fallback is on.
    app_src = open(os.path.join(os.path.dirname(__file__), "..", "app", "app.py")).read()
    assert app_src.count("decide_meta(") == 2           # /v1/messages and /v1/chat/completions
    assert app_src.count("META_GW.enabled and fingerprints_meta.resolve_meta_model") == 2
    assert "if not (META_GW.fallback and META_GW.any_usable(api)):" in app_src
    assert app_src.count("meta_fallback=True") == 1
