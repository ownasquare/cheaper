"""Moonshot / Kimi K3: fingerprints, model selection, the K2 hard block, and the guard around them.

Deterministic, no network. Run: `pytest cli/assets/gateway/tests/test_router_kimi_parity.py`.

WHAT THESE TESTS PROVE, AND WHAT THEY DO NOT. They pin this repo's own contracts: that the K2
series is blocked by PATTERN (listed or not) from the Kimi lookup and never from `decide()`;
that kimi-k3.1-pro is the default and kimi-k3 is chosen only by the two triggers, subject to
the caller's consent; that the raw `max` effort reaches the trigger even though the shared
effort axis collapses it; that no score is invented where the brief gives none; and that the
catalogue, `detect_family` and the cross-vendor guard now cover Kimi ids. They do NOT show the
benchmark numbers or the K3.1 Pro / K3 prices are right: those come from the owner's brief and
third-party aggregators (the vendor's own price tables came back empty), which is why several
expectations below are labelled `brief` and sit next to the `SPEC_CONFLICTS` they disagree with.
"""

import copy
import inspect
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import fingerprints_kimi as K  # noqa: E402
import metrics  # noqa: E402
import pricing  # noqa: E402
import router as R  # noqa: E402
from router import RouterConfig, decide  # noqa: E402

SIMPLE = "Rename the variable foo to bar."
MODERATE = "Refactor this module and add unit tests for the endpoint."
HARD = "Why is there a race condition between these two workers? Possible deadlock too."


def chat(text=MODERATE, model=None, **extra):
    b = {"messages": [{"role": "user", "content": text}]}
    if model is not None:
        b["model"] = model
    b.update(extra)
    return b


def pick(text=MODERATE, model=None, **kw):
    ctx = kw.pop("context_tokens", None)
    sel_kw = {k: kw.pop(k) for k in ("membership", "allow_upgrade") if k in kw}
    return K.select_model(chat(text, model, **kw), RouterConfig(), context_tokens=ctx, **sel_kw)


# --- 1. the K2 series is a hard block --------------------------------------------------

LISTED_K2 = ["kimi-k2.7-code", "kimi-k2.7-code-highspeed", "kimi-k2.6", "kimi-k2.5"]
UNLISTED_K2 = ["kimi-k2.8-code", "kimi-k2-thinking", "kimi-k2", "kimi-k2.7-code-latest",
               "moonshotai/kimi-k2.7-code", "Kimi-K2.6"]


@pytest.mark.parametrize("model", LISTED_K2 + UNLISTED_K2)
def test_every_k2_id_raises_deprecation_error_from_the_lookup(model):
    with pytest.raises(K.DeprecationError):
        K.fingerprint_for(model)


@pytest.mark.parametrize("model", LISTED_K2 + UNLISTED_K2)
def test_every_k2_id_raises_from_select_model(model):
    with pytest.raises(K.DeprecationError):
        pick(model=model)


def test_an_unlisted_k2_id_is_blocked_by_pattern_not_by_a_list():
    assert "kimi-k2.8-code" not in K.MODEL_FINGERPRINTS      # not in any table...
    with pytest.raises(K.DeprecationError):                  # ...and still blocked
        K.fingerprint_for("kimi-k2.8-code")


@pytest.mark.parametrize("model", ["kimi-k3", "kimi-k3.1-pro", "kimi-k20", "kimi-k3.1-pro-highspeed"])
def test_the_block_does_not_swallow_neighbouring_ids(model):
    # k3 / k3.1 are current; `kimi-k20` is not the K2 series; the highspeed SKU is simply
    # unknown. None of them may raise.
    K.fingerprint_for(model)


def test_deprecation_error_names_the_successor_and_a_client_error_status():
    with pytest.raises(K.DeprecationError) as ei:
        K.fingerprint_for("kimi-k2.7-code")
    e = ei.value
    assert e.successor == "kimi-k3.1-pro" and e.http_status == 410
    assert "2026-10-31" in str(e) and "kimi-k3.1-pro" in str(e)
    body = e.to_error_body()["error"]
    assert body["type"] == "model_retired" and body["successor"] == "kimi-k3.1-pro"


def test_the_block_never_depends_on_todays_date():
    src = inspect.getsource(K)
    assert "datetime" not in src and "import time" not in src and "date.today" not in src


def test_decide_does_not_raise_for_a_k2_id():
    # The block lives in the Kimi lookup. An uncaught raise inside decide() would be a 500
    # on a route nobody taught about it (the failure the min_tier clamp comment warns of).
    d = decide(chat(model="kimi-k2.7-code"), RouterConfig())
    assert d.tier is None and "cross-vendor" in d.reason


def test_k2_entries_exist_only_as_legacy_migration_data():
    for mid in LISTED_K2:
        fp = K.legacy_fingerprint(mid)
        assert fp is not None and fp.routable is False and fp.status == "retiring"
        assert fp.successor == "kimi-k3.1-pro"
        assert K.MODEL_FINGERPRINTS[mid] is fp
    assert K.legacy_fingerprint("kimi-k3.1-pro") is None


# --- 2. model selection ----------------------------------------------------------------

def test_standard_coding_at_high_effort_selects_k3_1_pro():
    s = pick(MODERATE, reasoning_effort="high")
    assert s.model == "kimi-k3.1-pro" and s.effort == "high" and s.k3_triggers == ()


@pytest.mark.parametrize("text", [SIMPLE, MODERATE, HARD])
def test_default_is_k3_1_pro_with_high_effort_whatever_the_text(text):
    s = pick(text)
    assert (s.model, s.effort) == ("kimi-k3.1-pro", "high")


def test_k3_is_chosen_by_context_above_the_threshold_and_only_above_it():
    assert pick(context_tokens=K.K3_CONTEXT_THRESHOLD).model == "kimi-k3.1-pro"
    s = pick(context_tokens=K.K3_CONTEXT_THRESHOLD + 1)
    assert s.model == "kimi-k3" and s.k3_triggers == ("context",)


def test_the_threshold_is_the_briefs_262144_and_flagged_as_a_conflict():
    assert K.K3_CONTEXT_THRESHOLD == 262_144
    # Both K3 models carry the full window, so the threshold cannot be a K3-only capability.
    assert K.FINGERPRINTS["kimi-k3"].context_tokens == K.FINGERPRINTS["kimi-k3.1-pro"].context_tokens \
        == 1_048_576
    assert any("262,144" in c and "1,048,576" in c for c in K.SPEC_CONFLICTS)


def test_k3_is_chosen_when_max_effort_is_requested():
    s = pick(reasoning_effort="max")
    assert s.model == "kimi-k3" and s.effort == "max" and s.k3_triggers == ("max-effort",)


def test_the_raw_max_reaches_the_trigger_although_the_shared_axis_collapses_it():
    # The reason caller_effort reads the body itself: metrics.normalize_effort folds max -> high.
    body = chat(reasoning_effort="max")
    assert metrics.normalize_effort("max") == "high"
    assert K.caller_effort(body) == "max"


@pytest.mark.parametrize("spelling", ["max", "maximum", "xhigh", "extra", "MAX"])
def test_every_spelling_of_the_top_level_resolves_to_max(spelling):
    assert pick(reasoning_effort=spelling).effort == "max"


def test_the_nested_reasoning_object_is_read_too():
    assert pick(reasoning={"effort": "max"}).model == "kimi-k3"


@pytest.mark.parametrize("requested,expect", [("low", "low"), ("medium", "high"), ("high", "high")])
def test_effort_levels_resolve_to_kimis_own_three(requested, expect):
    assert pick(reasoning_effort=requested).effort == expect


def test_an_unrecognised_effort_is_left_alone_and_selection_still_works():
    s = pick(reasoning_effort="banana")
    assert s.effort is None and s.model == "kimi-k3.1-pro"


def test_low_is_honoured_but_never_advised():
    assert pick(reasoning_effort="low").effort == "low"
    assert pick(SIMPLE).effort == "high"            # a trivial request is NOT advised down


def test_no_trigger_means_no_k3_for_any_text_at_default_settings():
    for text in (SIMPLE, MODERATE, HARD):
        assert pick(text).model == "kimi-k3.1-pro"


# --- 3. the consent rules --------------------------------------------------------------

def test_a_caller_who_named_k3_1_pro_is_not_upgraded_by_default():
    s = pick(model="kimi-k3.1-pro", reasoning_effort="max")
    assert s.model == "kimi-k3.1-pro" and s.k3_advised is True and s.k3_triggers == ("max-effort",)
    assert any("upgrades are disabled" in r for r in s.reasons)


def test_the_same_request_is_upgraded_when_upgrades_are_allowed():
    s = pick(model="kimi-k3.1-pro", reasoning_effort="max", allow_upgrade=True)
    assert s.model == "kimi-k3" and s.k3_advised is False


def test_upgrade_permission_comes_from_the_router_config_by_default():
    cfg = RouterConfig(allow_upgrade_above_requested=True)
    s = K.select_model(chat(model="kimi-k3.1-pro", reasoning_effort="max"), cfg)
    assert s.model == "kimi-k3"


def test_a_caller_who_named_k3_is_moved_down_when_no_trigger_fired():
    s = pick(model="kimi-k3")
    assert s.model == "kimi-k3.1-pro" and any("moved down" in r for r in s.reasons)


def test_a_caller_who_named_k3_keeps_it_when_a_trigger_fired():
    assert pick(model="kimi-k3", reasoning_effort="max").model == "kimi-k3"
    assert pick(model="kimi-k3", context_tokens=300_000).model == "kimi-k3"


def test_a_hard_request_raises_effort_only_when_upgrades_are_allowed():
    assert pick(HARD).effort == "high"
    s = pick(HARD, allow_upgrade=True)
    assert s.effort == "max" and s.model == "kimi-k3"


def test_a_callers_low_is_raised_only_by_an_allowed_upgrade_on_a_hard_request():
    assert pick(HARD, reasoning_effort="low").effort == "low"
    assert pick(HARD, reasoning_effort="low", allow_upgrade=True).effort == "max"


def test_another_vendors_model_is_a_passthrough_not_a_substitution():
    s = pick(model="gpt-5.6-sol")
    assert s.model is None and "passthrough" in s.reasons[0] and "openai" in s.reasons[0]


def test_an_unrecognised_kimi_id_makes_no_claim():
    s = pick(model="kimi-k3.1-pro-highspeed")
    assert s.model is None and "unrecognised Kimi" in s.reasons[0]


def test_select_model_never_mutates_the_request():
    b = chat(reasoning_effort="max", model="kimi-k3")
    before = copy.deepcopy(b)
    K.select_model(b, RouterConfig())
    assert b == before


# --- 4. context estimate ---------------------------------------------------------------

def test_the_context_estimate_is_chars_over_four_and_drives_the_trigger():
    body = chat("a" * (4 * (K.K3_CONTEXT_THRESHOLD + 1)))
    assert K.estimate_context_tokens(body) == K.K3_CONTEXT_THRESHOLD + 1
    assert K.select_model(body, RouterConfig()).model == "kimi-k3"
    assert K.select_model(chat("a" * 400), RouterConfig()).context_tokens == 100


# --- 5. membership (Rule 7) ------------------------------------------------------------

def test_moderato_gets_k3_for_max_effort_but_not_the_one_million_window():
    assert pick(reasoning_effort="max", membership="moderato").model == "kimi-k3"
    s = pick(context_tokens=300_000, membership="moderato")
    assert s.model == "kimi-k3.1-pro" and s.k3_triggers == ()
    assert any("1M window is inaccessible" in r for r in s.reasons)


def test_allegretto_gets_k3_for_context():
    assert pick(context_tokens=300_000, membership="allegretto").model == "kimi-k3"


def test_an_unranked_membership_name_gates_nothing():
    # The brief names two tiers only and the vendor page names none: an unknown name must not
    # be assumed to sit below the bar.
    assert K.membership_allows("virtuoso", "allegretto") is None
    assert K.membership_allows(None, "moderato") is None
    assert pick(context_tokens=300_000, membership="virtuoso").model == "kimi-k3"


def test_membership_ordering():
    assert K.membership_allows("moderato", "moderato") is True
    assert K.membership_allows("moderato", "allegretto") is False
    assert K.membership_allows("allegretto", "allegretto") is True


# --- 6. per-harness scores: present, sourced, and never invented -----------------------

def test_k3_1_pro_has_an_entry_for_each_of_the_three_harnesses():
    by = K.harness_scores("kimi-k3.1-pro")
    assert {"claude-code", "kimi-code", "mini-swe-agent"} <= set(by)


def test_the_two_reported_terminal_bench_scores():
    by = K.harness_scores("kimi-k3.1-pro")
    assert by["claude-code"][0].score == 59.70 and by["claude-code"][0].benchmark == "terminal-bench-4.1"
    assert by["vals"][0].score == 64.14
    assert round(by["vals"][0].score - by["claude-code"][0].score, 2) == 4.44


def test_no_score_is_invented_where_the_brief_gives_none():
    by = K.harness_scores("kimi-k3.1-pro")
    assert by["kimi-code"][0].score is None
    assert by["mini-swe-agent"][0].score is None and by["mini-swe-agent"][0].cost_per_task_usd == 3.90


def test_the_kimi_code_frontier_harness_figure_is_not_a_k3_1_pro_terminal_bench_score():
    for fp in K.FINGERPRINTS.values():
        assert all(s.score != 56.7 for s in fp.scores)
    prof = K.HARNESS_PROFILES["kimi-code"]
    assert prof["frontier_harness_pass_rate"] == 56.7 and prof["median_cost_per_task_usd"] == 3.65


def test_every_score_names_its_benchmark_and_k3_is_the_weaker_coder():
    for fp in K.FINGERPRINTS.values():
        assert fp.scores and all(s.benchmark and s.harness for s in fp.scores)
    k3 = K.harness_scores("kimi-k3")["claude-code"][0].score
    assert k3 == 23.03 < K.harness_scores("kimi-k3.1-pro")["claude-code"][0].score


@pytest.mark.parametrize("prefer,harness", [("native", "kimi-code"),
                                            ("anthropic-compatible", "claude-code"),
                                            ("benchmark", "mini-swe-agent")])
def test_harness_recommendation_by_preference(prefer, harness):
    a = K.recommend_harness("kimi-k3.1-pro", prefer)
    assert a.harness == harness
    assert all(s.harness == harness for s in a.scores)


def test_an_unknown_harness_preference_is_refused():
    with pytest.raises(ValueError):
        K.recommend_harness("kimi-k3.1-pro", "vibes")


# --- 7. providers (Rule 5) -------------------------------------------------------------

def test_with_no_recorded_uptime_the_reference_rate_is_chosen_and_says_why():
    c = K.cheapest_provider("kimi-k3")
    assert c.provider.id == "moonshot" and c.qualified is False
    assert "no provider has a recorded uptime" in c.reason


def test_a_cheaper_provider_without_a_measurement_is_not_a_pass(monkeypatch):
    sail = next(p for p in K.PROVIDERS["kimi-k3"] if p.id == "sail")
    assert sail.in_rate < 3.0 and sail.uptime is None          # cheaper, and unmeasured
    assert K.cheapest_provider("kimi-k3").provider.id == "moonshot"


def test_the_cheapest_provider_that_meets_the_uptime_bar_wins(monkeypatch):
    quotes = tuple(K.Provider(p.id, p.in_rate, p.out_rate, 0.995 if p.id == "sail" else None,
                              p.reference) for p in K.PROVIDERS["kimi-k3"])
    monkeypatch.setitem(K.PROVIDERS, "kimi-k3", quotes)
    c = K.cheapest_provider("kimi-k3")
    assert c.provider.id == "sail" and c.qualified is True


def test_a_provider_below_the_bar_is_passed_over(monkeypatch):
    quotes = tuple(K.Provider(p.id, p.in_rate, p.out_rate, 0.98 if p.id == "sail" else None,
                              p.reference) for p in K.PROVIDERS["kimi-k3"])
    monkeypatch.setitem(K.PROVIDERS, "kimi-k3", quotes)
    assert K.cheapest_provider("kimi-k3").provider.id == "moonshot"


def test_the_legacy_k2_7_code_reference_prefers_cloudflare_pricing():
    p = K.legacy_cheapest_provider("kimi-k2.7-code")
    assert (p.id, p.in_rate, p.out_rate) == ("cloudflare", 0.38, 1.60)


def test_a_provider_quote_is_never_a_way_to_route_to_k2():
    with pytest.raises(K.DeprecationError):
        K.cheapest_provider("kimi-k2.7-code")


# --- 8. batch (Rule 6) -----------------------------------------------------------------

def test_the_router_never_assumes_a_batch_saving_and_the_conflict_is_recorded():
    assert K.BATCH_DISCOUNT_ASSUMED == 0.0
    assert K.BATCH_BILLED_FRACTION_REPORTED == 0.60
    assert any("batch" in c and "60%" in c for c in K.SPEC_CONFLICTS)


# --- 9. the catalogue, the family, and the vendor guard --------------------------------

def test_every_fingerprinted_id_is_priced_and_in_the_moonshot_family():
    assert K.catalog_gaps() == []


@pytest.mark.parametrize("model", ["kimi-k3.1-pro", "kimi-k3", "moonshotai/kimi-k3", "kimi-k2.7-code",
                                   "moonshot-v1-8k"])
def test_detect_family_recognises_kimi_ids(model):
    assert pricing.detect_family(model) == "moonshot"


def test_detect_family_does_not_claim_a_word_that_merely_contains_the_letters():
    assert pricing.detect_family("skimish") is None


def test_catalogue_rates_match_the_briefs_list_prices():
    pro, k3 = pricing.resolve_model("kimi-k3.1-pro"), pricing.resolve_model("kimi-k3")
    assert (pro["in"], pro["out"], pro["cacheRead"]) == (2, 10, 0.2)
    assert (k3["in"], k3["out"], k3["cacheRead"]) == (3, 15, 0.3)


def test_kimi_is_catalogued_but_quarantined_and_is_not_a_route_target():
    for mid in ("kimi-k3.1-pro", "kimi-k3"):
        assert pricing.resolve_model(mid)["routingEligible"] is False
    # No haiku-class Kimi model exists, so no honest three-tier route-target map does either.
    # If this goes red someone has wired Kimi as an upstream: that is a decision, not a fix.
    assert "moonshot" not in pricing.ROUTE_TARGETS
    assert pricing.resolve_model("kimi-k2.7-code") is None       # retiring series is unpriced


def test_the_dollar_ceiling_can_now_price_kimi_ids():
    assert R._unit_cost("kimi-k3.1-pro") == 12.0 and R._unit_cost("kimi-k3") == 18.0


@pytest.mark.parametrize("model", ["kimi-k3.1-pro", "kimi-k3"])
def test_a_kimi_request_on_the_anthropic_route_is_a_passthrough_not_answered_by_claude(model):
    d = decide(chat(model=model), RouterConfig())
    assert d.tier is None and d.model == model
    assert "'moonshot' model" in d.reason and "cross-vendor substitution refused" in d.reason


def test_a_kimi_request_on_the_openai_route_is_a_passthrough_too():
    openai = dict(pricing.ROUTE_TARGETS["openai"])
    d = decide(chat(model="kimi-k3.1-pro"), RouterConfig(), models=openai)
    assert d.tier is None and d.model == "kimi-k3.1-pro"


def test_the_claude_path_did_not_move():
    d = decide(chat(HARD, model="claude-opus-5"), RouterConfig())
    assert d.tier is not None and pricing.detect_family(d.model) == "anthropic"


# --- 10. the shared effort axis was not widened ----------------------------------------

def test_the_repos_effort_axis_still_has_no_max_or_xhigh_or_medium_high():
    assert set(metrics._EFFORT_RANK) == {"none", "low", "medium", "high"}
    assert metrics.normalize_effort("xhigh") == "high"
    assert set(K.EFFORTS) == {"low", "high", "max"}
    assert set(K.KIMI_TO_CHEAPER_AXIS) == set(K.EFFORTS)


def test_there_is_no_effort_above_max():
    assert K.EFFORTS[-1] == "max"
    assert K.advise_effort(requested="ultra").effort is None      # not synthesised, not mapped


# --- 11. unverified claims stay visible ------------------------------------------------

def test_the_unresolved_brief_conflicts_are_recorded_as_data():
    assert len(K.SPEC_CONFLICTS) >= 6
    assert any("highspeed" in c for c in K.SPEC_CONFLICTS)
    assert any("empty" in c for c in K.SPEC_CONFLICTS)             # the price tables caveat
    assert "scores" in K.FINGERPRINTS["kimi-k3.1-pro"].unverified


# --- 12. the dispatcher seam: router.decide_for_vendor -> decide_kimi -------------------

def vendor(text=MODERATE, model=None, **kw):
    ctx = kw.pop("kimi_ctx", None)
    return R.decide_for_vendor(chat(text, model, **kw), RouterConfig(), kimi_ctx=ctx)


def test_the_dispatcher_hands_a_kimi_request_to_decide_kimi():
    d = vendor(model="kimi-k3.1-pro", reasoning_effort="high")
    assert isinstance(d, K.KimiDecision)
    assert (d.model, d.tier, d.effort, d.passthrough) == ("kimi-k3.1-pro", "sonnet", "high", False)


def test_a_kimi_decision_reports_harness_and_provider_without_changing_the_model():
    d = vendor(model="kimi-k3.1-pro")
    assert d.harness == "kimi-code" and d.provider == "moonshot"
    d2 = vendor(model="kimi-k3.1-pro", kimi_ctx=K.KimiContext(harness_preference="benchmark"))
    assert d2.harness == "mini-swe-agent" and d2.model == d.model


def test_k3_carries_the_opus_price_class_and_its_triggers():
    d = vendor(model="kimi-k3", reasoning_effort="max")
    assert (d.model, d.tier, d.k3_triggers) == ("kimi-k3", "opus", ("max-effort",))


def test_an_advised_k3_is_reported_on_the_decision_and_not_applied():
    d = vendor(model="kimi-k3.1-pro", reasoning_effort="max")
    assert d.model == "kimi-k3.1-pro" and d.k3_advised is True


def test_the_context_comes_from_the_kimi_context_when_the_caller_knows_it():
    d = vendor(model="kimi-k3", kimi_ctx=K.KimiContext(context_tokens=500_000,
                                                       membership="allegretto"))
    assert d.model == "kimi-k3" and d.k3_triggers == ("context",) and d.context_tokens == 500_000


def test_a_request_naming_no_model_is_never_dispatched_to_kimi():
    # The dispatcher routes on the REQUESTED model's vendor, so a nameless request takes the
    # unchanged decide() path. select_model() on its own still treats it as "no ceiling".
    d = vendor()
    assert type(d) is R.Decision and not isinstance(d, K.KimiDecision)


@pytest.mark.parametrize("model", LISTED_K2 + UNLISTED_K2)
def test_the_dispatcher_raises_for_every_k2_id(model):
    with pytest.raises(K.DeprecationError):
        vendor(model=model)


def test_an_unknown_kimi_sku_through_the_dispatcher_is_a_passthrough_with_the_callers_id():
    d = vendor(model="kimi-k3.1-pro-highspeed")
    assert isinstance(d, K.KimiDecision) and d.passthrough
    assert d.model == "kimi-k3.1-pro-highspeed" and "unrecognised Kimi" in d.reason


def test_the_dispatcher_leaves_other_vendors_on_the_unchanged_path():
    d = vendor(HARD, model="claude-opus-5")
    assert type(d) is R.Decision                          # not a KimiDecision
    assert d == decide(chat(HARD, "claude-opus-5"), RouterConfig())


def test_the_dispatchers_family_test_is_the_vendor_guards():
    # The dispatcher and the guard must agree on who owns a model: both read detect_family.
    for m in ("kimi-k3.1-pro", "kimi-k3", "kimi-k2.7-code", "moonshotai/kimi-k3"):
        assert pricing.detect_family(m) == "moonshot"
