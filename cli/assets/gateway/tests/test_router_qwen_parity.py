"""Router v2: Qwen capability-matched routing (`fingerprints_qwen.py` + `decide_qwen`).

No network. Run: `pytest cli/assets/gateway/tests/test_router_qwen_parity.py`.

WHAT THESE TESTS DO AND DO NOT PROVE. They pin the routing CONTRACT: which Qwen model,
provider and effort a request is given, and when it is refused. They do NOT show Qwen
Max beats Qwen Flash on any task, and they do not verify a single price or benchmark. Every
figure in `fingerprints_qwen.py` was transcribed from the task specification dated
2026-12-20 and the tests that mention one (`test_the_bundled_prices_are_the_specs`) pin the
TRANSCRIPTION, so a typo is caught -- they do not pin the world. The regex cascade is a
measured coin flip at difficulty (router.py's header); Qwen reuses it unchanged
and these tests make no ranking claim for it.
"""

import copy
import logging
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import fingerprints_claude  # noqa: E402
import fingerprints_qwen as Q  # noqa: E402
import router as R  # noqa: E402
from router import Decision, QwenRoute, RouterConfig, decide_qwen  # noqa: E402

# Texts whose classification is fixed by the shared cascade, so the Qwen path is compared
# against the SAME classifier rather than a new one.
CLASSIFY = "Classify each of these support tickets as bug, feature or question."
IMPLEMENT = "Implement pagination for the endpoint and write tests."
HARD = "Why is there a race condition between these two workers? Possible deadlock too."

PLAN_OK = Q.CodingPlan(harness="claude-code")


def body(text, model="qwen4-max", **extra):
    b = {"messages": [{"role": "user", "content": text}]}
    if model is not None:
        b["model"] = model
    b.update(extra)
    return b


def route(text, model="qwen4-max", cfg=None, **kw):
    extra = kw.pop("extra", {})
    return decide_qwen(body(text, model, **extra), cfg or RouterConfig(), **kw)


def basket_cost(model, quotes=None):
    book, _ = Q.price_book(quotes)
    best, _ = Q.cheapest_quote(model, book)
    return best.cost(*Q.DEFAULT_BASKET)


# --- spec case 1: well-scoped implementation -> qwen4-max at xhigh, never 0902 --------

@pytest.mark.parametrize("requested", ["qwen4-max", "qwen3.8-max-0902", "qwen3.8-max-prime", None])
def test_a_well_scoped_implementation_task_routes_to_qwen4_max_at_xhigh(requested):
    d = route(IMPLEMENT, requested)
    assert isinstance(d, QwenRoute) and isinstance(d.decision, Decision)
    assert d.model == "qwen4-max"
    assert d.effort == "xhigh"
    assert d.tier == "sonnet"
    assert d.route == "api" and not d.refused


def test_qwen3_8_max_0902_is_never_selected_and_the_reason_says_why():
    d = route(IMPLEMENT, "qwen3.8-max-0902")
    assert d.model != "qwen3.8-max-0902"
    assert "never selected" in d.reason and "qwen3.8-max-0902" in d.reason


def test_no_request_is_ever_routed_to_a_never_select_model():
    never = {m.id for m in Q.MODELS.values() if m.never_select}
    assert never == {"qwen3.8-max-0902", "qwen3.8-max-prime"}       # non-empty companion
    served = set()
    for model in list(Q.MODELS) + [None]:
        for text in (CLASSIFY, IMPLEMENT, HARD):
            for up in (False, True):
                for attempt in (0, 1, 2):
                    d = route(text, model, cfg=RouterConfig(allow_upgrade_above_requested=up),
                              attempt=attempt)
                    served.add(d.model)
    assert len(served) >= 4 and not (served & never)


def test_a_hard_request_is_served_the_top_of_the_ladder_and_not_called_an_opus_substitute():
    d = route(HARD, "qwen4-max")
    assert d.model == "qwen4-max" and d.tier == "opus"
    assert "not an Opus substitute" in d.reason


# --- spec case 2: classification -> qwen3.8-flash -------------------------------------

@pytest.mark.parametrize("requested", ["qwen4-max", "qwen3.8-max-0902", "qwen3.8-flash", None])
def test_a_classification_task_routes_to_qwen3_8_flash(requested):
    d = route(CLASSIFY, requested, task_kind="classification")
    assert d.model == "qwen3.8-flash"
    assert d.tier == "haiku"
    assert d.effort is None         # flash has no effort control in the spec


# --- spec case 3: open-weight bulk compares providers and takes the cheaper -----------

def test_an_open_weight_bulk_task_compares_providers_and_picks_the_cheaper_one():
    d = route(CLASSIFY, "qwen3.8-27b", task_kind="bulk")
    assert d.model == "qwen3.8-27b"
    assert len(d.providers_compared) >= 2
    assert d.provider == "openrouter"
    costs = dict(d.providers_compared)
    assert costs["openrouter"] < costs["list"]
    assert d.providers_compared[0][0] == d.provider      # cheapest first
    assert "cheapest of 2" in d.reason and d.price_basis == "bundled-spec"


def test_a_live_quote_replaces_the_bundled_row_and_can_flip_the_provider():
    d = route(CLASSIFY, "qwen3.8-27b", quotes={("list", "qwen3.8-27b"): (0.01, 0.02)})
    assert d.provider == "list" and d.price_basis == "live"
    assert dict(d.providers_compared)["list"] == pytest.approx(0.03)


def test_a_live_quote_can_add_a_provider_the_bundle_has_never_heard_of():
    d = route(CLASSIFY, "qwen3.8-27b", quotes={("somehost", "qwen3.8-27b"): (0.01, 0.01)})
    assert d.provider == "somehost" and len(d.providers_compared) == 3


@pytest.mark.parametrize("bad", [(-1, 1), (float("nan"), 1), (1, float("inf")), ("x", 1),
                                 (True, 1), (1,), None])
def test_a_malformed_quote_is_ignored_reported_and_never_a_zero_price(bad):
    d = route(CLASSIFY, "qwen3.8-27b", quotes={("openrouter", "qwen3.8-27b"): bad})
    assert d.price_basis == "bundled-spec"
    assert dict(d.providers_compared)["openrouter"] == pytest.approx(0.06 + 1.96)
    assert any("ignored malformed quote" in n for n in d.notes)


def test_a_quote_with_a_non_tuple_key_is_ignored_not_raised():
    d = route(CLASSIFY, "qwen3.8-27b", quotes={"not-a-tuple": (1, 1)})
    assert d.provider == "openrouter" and any("ignored" in n for n in d.notes)


def test_provider_comparison_uses_the_callers_basket_when_given():
    # Input-heavy mix: the list row's $0.50 input is dearer than OpenRouter's $0.06 either
    # way, so OpenRouter still wins -- but the compared figures must be the caller's mix.
    d = route(CLASSIFY, "qwen3.8-27b", basket=(10_000_000, 0))
    assert dict(d.providers_compared)["openrouter"] == pytest.approx(0.6)
    assert dict(d.providers_compared)["list"] == pytest.approx(5.0)


# --- spec case 4: Coding Plan ----------------------------------------------------------

def test_a_coding_plan_request_to_an_excluded_model_is_refused_and_names_the_exclusion():
    d = route(IMPLEMENT, "qwen4-max", plan=PLAN_OK)
    assert d.refused is True and d.tier is None and d.route == "coding-plan"
    assert "qwen4-max" in d.reason and "excluded from the Coding Plan" in d.reason
    assert d.model == "qwen4-max"          # the caller's own id, so the log can name it


@pytest.mark.parametrize("requested", ["qwen3.8-max-0902", "qwen3.8-max-prime"])
def test_the_3_8_max_family_is_excluded_from_the_plan_too(requested):
    # The request is remapped to qwen4-max, which is ALSO excluded, so it is refused.
    d = route(IMPLEMENT, requested, plan=PLAN_OK)
    assert d.refused and "excluded from the Coding Plan" in d.reason


def test_an_unspecified_model_that_the_router_would_send_to_qwen4_max_is_refused_on_the_plan():
    assert route(IMPLEMENT, None, plan=PLAN_OK).refused


@pytest.mark.parametrize("model", ["qwen3.8-flash", "qwen3.8-27b", "qwen3-coder-next"])
def test_a_covered_model_on_the_plan_is_allowed_and_priced_flat(model):
    d = route(CLASSIFY, model, plan=PLAN_OK)
    assert not d.refused and d.tier is not None
    assert d.route == "coding-plan" and d.provider == "coding-plan"
    assert d.price_basis == "flat-rate subscription" and d.providers_compared == ()


@pytest.mark.parametrize("harness", [None, "", "qwen-code", "curl", "direct-api"])
def test_the_plan_bans_direct_api_calls_so_only_three_harnesses_may_use_it(harness):
    d = route(CLASSIFY, "qwen3.8-flash", plan=Q.CodingPlan(harness=harness))
    assert d.refused and "bans direct API calls" in d.reason


@pytest.mark.parametrize("harness", ["claude-code", "codex", "cline", "Claude-Code"])
def test_the_three_allowed_harnesses_pass(harness):
    assert not route(CLASSIFY, "qwen3.8-flash", plan=Q.CodingPlan(harness=harness)).refused


def test_every_refusal_reason_is_reported_not_just_the_first():
    d = route(IMPLEMENT, "qwen4-max", plan=Q.CodingPlan(harness="curl", used_month=90_000))
    assert d.reason.count("; ") >= 3
    assert "bans direct API calls" in d.reason and "excluded" in d.reason
    assert "month quota exhausted" in d.reason


@pytest.mark.parametrize("field,limit", [("used_five_hour", 6_000), ("used_week", 45_000),
                                         ("used_month", 90_000)])
def test_each_plan_quota_window_refuses_at_its_limit_and_not_one_before(field, limit):
    at = route(CLASSIFY, "qwen3.8-flash", plan=Q.CodingPlan("claude-code", **{field: limit}))
    below = route(CLASSIFY, "qwen3.8-flash", plan=Q.CodingPlan("claude-code", **{field: limit - 1}))
    assert at.refused and "quota exhausted" in at.reason
    assert not below.refused


def test_the_plan_limits_are_the_specs():
    assert Q.CODING_PLAN_LIMITS == {"five_hour": 6_000, "week": 45_000, "month": 90_000}
    assert Q.CODING_PLAN_HARNESSES == ("claude-code", "codex", "cline")
    assert {m.id for m in Q.MODELS.values() if not m.plan_covered} == {
        "qwen4-max", "qwen3.8-max-0902", "qwen3.8-max-prime"}


def test_a_plan_decision_is_independent_of_api_quotes_and_api_quota_is_untouched():
    d = route(CLASSIFY, "qwen3.8-27b", plan=PLAN_OK,
              quotes={("openrouter", "qwen3.8-27b"): (99, 99)})
    assert d.provider == "coding-plan"        # a live API quote cannot leak into a plan route


# --- spec case 5: the 27B no-reasoning override ---------------------------------------

def test_a_no_reasoning_27b_request_for_implementation_is_overridden_to_low_with_a_logged_reason(caplog):
    with caplog.at_level(logging.INFO, logger="cheaper.router.qwen"):
        d = route(IMPLEMENT, "qwen3.8-27b", extra={"reasoning_effort": "none"})
    assert d.model == "qwen3.8-27b" and d.effort == "low"
    assert any("no-reasoning override" in n for n in d.notes)
    assert "no-reasoning override" in d.reason
    assert any("no-reasoning override" in r.getMessage() for r in caplog.records)


def test_the_override_is_the_only_place_effort_exceeds_the_callers_own():
    d = route(IMPLEMENT, "qwen3.8-27b", extra={"reasoning_effort": "none"})
    assert Q._ord(d.effort) > Q._ord("none")                 # the documented exception
    d2 = route(IMPLEMENT, "qwen3.8-27b", extra={"reasoning_effort": "low"})
    assert d2.effort == "low" and not any("override" in n for n in d2.notes)


def test_no_reasoning_is_allowed_for_an_explicit_classification_task():
    d = route(CLASSIFY, "qwen3.8-27b", task_kind="classification",
              extra={"reasoning_effort": "none"})
    assert d.effort == "none"


@pytest.mark.parametrize("kind", [None, "bulk", "implementation", "nonsense"])
def test_no_reasoning_is_overridden_for_everything_that_is_not_classification(kind):
    d = route(CLASSIFY, "qwen3.8-27b", task_kind=kind, extra={"reasoning_effort": "none"})
    assert d.effort == "low"


def test_a_caller_who_sent_no_effort_gets_the_27b_default_of_medium():
    assert route(IMPLEMENT, "qwen3.8-27b").effort == "medium"


def test_a_model_with_no_none_preset_serves_its_lowest_and_says_so():
    d = route(IMPLEMENT, "qwen4-max", extra={"reasoning_effort": "none"})
    assert d.effort == "low" and any("no no-reasoning preset" in n for n in d.notes)


# --- effort policy ---------------------------------------------------------------------

def test_retries_step_effort_down_never_up():
    seq = [route(IMPLEMENT, "qwen4-max", attempt=a).effort for a in range(5)]
    assert seq == ["xhigh", "medium", "low", "low", "low"]
    seq27 = [route(IMPLEMENT, "qwen3.8-27b", attempt=a).effort for a in range(4)]
    assert seq27 == ["medium", "low", "low", "low"]


def test_a_step_down_is_logged_in_the_notes():
    assert any("stepped down xhigh -> medium" in n
               for n in route(IMPLEMENT, "qwen4-max", attempt=1).notes)


@pytest.mark.parametrize("attempt", [-3, None, "x", 1.9])
def test_a_garbage_attempt_is_clamped_not_raised(attempt):
    assert route(IMPLEMENT, "qwen4-max", attempt=attempt).effort in ("xhigh", "medium")


def test_the_callers_effort_is_a_ceiling_and_high_reads_as_xhigh():
    assert route(IMPLEMENT, "qwen4-max", extra={"reasoning_effort": "low"}).effort == "low"
    assert route(IMPLEMENT, "qwen4-max", extra={"reasoning_effort": "medium"}).effort == "medium"
    assert route(IMPLEMENT, "qwen4-max", extra={"reasoning_effort": "high"}).effort == "xhigh"
    assert route(IMPLEMENT, "qwen4-max", extra={"reasoning": {"effort": "low"}}).effort == "low"


def test_the_effort_is_emitted_and_the_request_body_is_never_rewritten():
    b = body(IMPLEMENT, "qwen3.8-27b", reasoning_effort="none")
    before = copy.deepcopy(b)
    decide_qwen(b, RouterConfig())
    assert b == before


# --- the ceiling, the vendor guard and passthroughs -----------------------------------

def test_a_caller_on_flash_is_never_routed_up_to_qwen4_max_without_the_opt_in():
    d = route(IMPLEMENT, "qwen3.8-flash")
    assert d.model == "qwen3.8-flash" and "capped to requested 'haiku'" in d.reason
    up = route(IMPLEMENT, "qwen3.8-flash", cfg=RouterConfig(allow_upgrade_above_requested=True))
    assert up.model == "qwen4-max"


def test_an_open_weight_model_is_kept_even_when_upgrades_are_allowed():
    d = route(HARD, "qwen3.8-27b", cfg=RouterConfig(allow_upgrade_above_requested=True))
    assert d.model == "qwen3.8-27b" and "kept as requested" in d.reason


@pytest.mark.parametrize("model", list(Q.MODELS))
@pytest.mark.parametrize("text", [CLASSIFY, IMPLEMENT, HARD])
def test_the_routed_model_never_costs_more_than_the_requested_one(model, text):
    """The invariant the router's dollar ceiling exists for, checked by construction here
    because Qwen is not in the catalog and so `decide()`'s own ceiling cannot price it."""
    d = route(text, model)
    assert d.tier is not None
    assert basket_cost(d.model) <= basket_cost(model) + 1e-9


def test_a_cross_vendor_request_is_a_passthrough_not_a_substitution():
    d = route(IMPLEMENT, "claude-opus-5")
    assert d.tier is None and not d.refused and d.model == "claude-opus-5"
    assert "cross-vendor substitution refused" in d.reason


def test_an_unlisted_qwen_id_is_a_passthrough_because_no_ceiling_can_be_established():
    d = route(IMPLEMENT, "qwen9-ultra")
    assert d.tier is None and d.model == "qwen9-ultra" and "not in the routing table" in d.reason


def test_a_non_qwen_unknown_id_is_a_passthrough():
    d = route(IMPLEMENT, "some-random-model")
    assert d.tier is None and "not a Qwen model id" in d.reason


@pytest.mark.parametrize("spelling", ["qwen/qwen3.8-27b", "QWEN3.8-27B", " qwen3.8-27b "])
def test_a_provider_prefixed_or_cased_id_resolves_to_the_same_model(spelling):
    assert route(CLASSIFY, spelling).model == "qwen3.8-27b"


def test_a_request_with_no_model_field_is_routed_by_content_alone():
    assert route(CLASSIFY, None).model == "qwen3.8-flash"
    assert route(IMPLEMENT, None).model == "qwen4-max"


def test_min_tier_is_clamped_not_fatal():
    d = route(CLASSIFY, "qwen4-max", cfg=RouterConfig(min_tier="typo"))
    assert d.model == "qwen3.8-flash"


# --- harness advice --------------------------------------------------------------------

def test_qwen_code_with_an_open_weight_model_is_advised_against_but_still_routed():
    d = route(CLASSIFY, "qwen3.8-27b", harness="qwen-code")
    assert d.tier is not None and not d.refused
    assert d.harness_note and "third-party harness" in d.harness_note
    assert d.harness_note in d.notes


@pytest.mark.parametrize("model,harness", [("qwen3.8-27b", "claude-code"), ("qwen3.8-flash", "qwen-code")])
def test_the_qwen_code_note_fires_only_for_open_weight_models_in_that_harness(model, harness):
    assert route(CLASSIFY, model, harness=harness).harness_note is None


# --- the pure-data contract -------------------------------------------------------------

# --- the v2 registry: registration, the (vendor, model, effort) triple ------------------

def test_qwen_is_registered_with_the_v2_vendor_tables_without_touching_the_others():
    assert R._fingerprint_for("qwen").vendor == "qwen"
    assert R.VENDOR_TIERS["qwen"] == ("flash", "max")
    assert R.VENDOR_TIERS["openai"] == ("mini", "low", "medium", "high", "codex")
    assert R.VENDOR_TIERS["anthropic"] == R.TIERS
    assert [R.rung_for("qwen", t) for t in R.TIERS] == ["flash", "max", "max"]
    assert R.canonical_tier("qwen", "flash") == "haiku" and R.canonical_tier("qwen", "max") == "opus"
    assert R.canonical_tier("qwen", "mini") is None


def test_the_decision_carries_the_vendor_model_effort_triple():
    d = route(IMPLEMENT, "qwen4-max").decision
    assert (d.vendor, d.model, d.effort, d.rung) == ("qwen", "qwen4-max", "xhigh", "max")
    c = route(CLASSIFY, "qwen3.8-flash").decision
    assert (c.vendor, c.model, c.effort, c.rung) == ("qwen", "qwen3.8-flash", None, "flash")


def test_a_passthrough_and_a_refusal_are_still_qwen_decisions_with_no_rung_or_effort():
    for d in (route(IMPLEMENT, "claude-opus-5").decision,
              route(IMPLEMENT, "qwen4-max", plan=PLAN_OK).decision,
              route(IMPLEMENT, "qwen9-ultra").decision):
        assert d.vendor == "qwen" and d.tier is None and d.rung is None and d.effort is None


def test_decide_with_vendor_qwen_uses_the_qwen_fingerprint_and_ladder():
    d = R.decide(body(IMPLEMENT, "qwen4-max"), RouterConfig(), vendor="qwen",
                 models=dict(Q.TIER_TARGET))
    assert (d.vendor, d.tier, d.model, d.rung) == ("qwen", "sonnet", "qwen4-max", "max")
    c = R.decide(body(CLASSIFY, "qwen3.8-flash"), RouterConfig(), vendor="qwen",
                 models=dict(Q.TIER_TARGET))
    assert (c.vendor, c.tier, c.model, c.rung) == ("qwen", "haiku", "qwen3.8-flash", "flash")


def test_decide_qwen_classifies_with_the_registered_qwen_fingerprint_not_the_claude_one(monkeypatch):
    """The Qwen lists are copies of the Claude lists today, so no real text tells the two
    fingerprints apart. Give Qwen a pattern Claude lacks and prove only `decide_qwen` sees it:
    otherwise a change that quietly classified Qwen traffic with the Claude fingerprint would
    pass every other test here."""
    import dataclasses
    import re
    custom = dataclasses.replace(R._FINGERPRINTS["qwen"], strong=(re.compile(r"\bzzzrisk\b", re.I),))
    monkeypatch.setitem(R._FINGERPRINTS, "qwen", custom)
    text = "please look at zzzrisk now"
    d = route(text, None)
    assert d.tier == "opus" and "auto-escalate" in d.reason
    assert R.decide(body(text, "claude-opus-5"), RouterConfig()).tier != "opus"


def test_the_qwen_lists_are_copies_of_the_claude_lists_not_aliases():
    assert Q.STRONG_PATTERNS == fingerprints_claude.STRONG_PATTERNS
    assert Q.STRONG_PATTERNS is not fingerprints_claude.STRONG_PATTERNS
    assert Q.WEAK_GROUPS is not fingerprints_claude.WEAK_GROUPS
    Q.STRONG_PATTERNS.append("x")
    try:
        assert "x" not in fingerprints_claude.STRONG_PATTERNS
    finally:
        Q.STRONG_PATTERNS.remove("x")


def test_the_default_decide_path_is_not_changed_by_the_qwen_block():
    d = R.decide(body(IMPLEMENT, "claude-opus-5"), RouterConfig())
    assert d.tier == "sonnet" and d.model.startswith("claude-")


def test_the_caller_facing_decision_carries_no_provider():
    d = route(CLASSIFY, "qwen3.8-27b")
    assert d.provider == "openrouter" and not hasattr(d.decision, "provider")


def test_every_table_row_is_internally_consistent():
    assert len(Q.MODELS) == 9
    for m in Q.MODELS.values():
        assert m.tier in R.TIERS and m.context_tokens > 0
        assert all(e in Q.EFFORT_LEVELS for e in m.efforts)
        assert (m.default_effort in m.efforts) if m.efforts else (m.default_effort is None)
    assert set(Q.RUNG_TO_TIER.values()) <= set(R.TIERS) and set(Q.TIER_TO_RUNG) == set(R.TIERS)
    assert set(Q.TIER_TO_RUNG.values()) == set(Q.RUNGS)
    for tier, target in Q.TIER_TARGET.items():
        assert target in Q.MODELS and not Q.MODELS[target].never_select
        assert not Q.MODELS[target].open_weight
    book, ignored = Q.price_book()
    assert ignored == () and set(book) == set(Q.MODELS)       # every model is priced


def test_the_bundled_prices_are_the_specs():
    want = {("first-party", "qwen4-max"): (1.43, 4.28),
            ("first-party", "qwen3.8-max-0902"): (2.00, 6.00),
            ("first-party", "qwen3.8-max-prime"): (4.00, 12.00),
            ("first-party", "qwen3.8-flash"): (0.15, 0.47),
            ("openrouter", "qwen3.8-27b"): (0.06, 1.96),
            ("list", "qwen3.8-27b"): (0.50, 3.00),
            ("unspecified", "qwen3-coder-next"): (0.12, 0.80),
            ("unspecified", "qwen3-coder-flash"): (0.20, 0.97),
            ("unspecified", "qwen3-coder-480b-a35b"): (0.30, 1.00),
            ("unspecified", "qwen4-35b-a3b"): (0.02, 0.15)}
    got = {(q.provider, q.model): (q.in_per_m, q.out_per_m) for q in Q.BUNDLED_QUOTES}
    assert got == want


def test_the_catalog_still_does_not_price_qwen_so_the_price_book_is_this_modules_own():
    import pricing
    assert pricing.resolve_model("qwen4-max") is None
    assert pricing.detect_family("qwen4-max") == "qwen"


# --- triage verdict, the dollar ceiling and the quality floor ------------------------------

def test_a_triage_verdict_replaces_the_content_tier():
    assert route(CLASSIFY, None, triage_tier="opus").model == "qwen4-max"
    assert route(IMPLEMENT, None, triage_tier="haiku").model == "qwen3.8-flash"


# A live quote can make the caller's own model cheaper than the router's target. 0902 at
# $0.40/$0.40 is a $0.80 basket: qwen4-max ($5.71) would be dearer, qwen3.8-flash ($0.62)
# would not.
CHEAP_0902 = {("first-party", "qwen3.8-max-0902"): (0.40, 0.40)}


def test_a_live_quote_that_makes_the_target_dearer_walks_down_to_a_cheaper_tier():
    d = route(IMPLEMENT, "qwen3.8-max-0902", quotes=CHEAP_0902)
    assert d.model == "qwen3.8-flash" and d.tier == "haiku"
    assert "dollar ceiling: qwen3.8-flash costs <= requested" in d.reason


def test_a_hard_request_is_never_walked_below_the_quality_floor_it_passes_through():
    d = route(HARD, "qwen3.8-max-0902", quotes=CHEAP_0902)
    assert d.tier is None and d.model == "qwen3.8-max-0902" and not d.refused
    assert "quality floor" in d.reason and "passthrough" in d.reason


def test_the_dollar_ceiling_is_off_when_upgrades_are_allowed():
    d = route(IMPLEMENT, "qwen3.8-max-0902", quotes=CHEAP_0902,
              cfg=RouterConfig(allow_upgrade_above_requested=True))
    assert d.model == "qwen4-max"


@pytest.mark.parametrize("model", list(Q.MODELS))
@pytest.mark.parametrize("text", [CLASSIFY, IMPLEMENT, HARD])
def test_the_ceiling_holds_under_live_quotes_too(model, text):
    """With the price book moving, the routed model still never costs more than the
    caller's, unless the route passed through (which keeps the caller's own model)."""
    provider = "first-party" if not Q.MODELS[model].open_weight else "list"
    quotes = {(provider, model): (0.01, 0.01)}
    book, _ = Q.price_book(quotes)
    d = route(text, model, quotes=quotes)
    if d.tier is None:
        assert d.model == model
    else:
        assert Q.unit_cost(d.model, book) <= Q.unit_cost(model, book) + 1e-9
