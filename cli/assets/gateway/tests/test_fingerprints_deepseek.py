"""DeepSeek fingerprints: peak-hour pricing, the effort dial, the Pro inversion and dispatch.

No network. Run: `pytest cli/assets/gateway/tests/test_fingerprints_deepseek.py`.

WHAT THESE TESTS DO AND DO NOT PROVE. They pin the data and pure functions in
fingerprints_deepseek.py and the additive dispatch in router.py: peak windows against frozen
datetimes, cache-aware pricing, the exact effort presets, that Pro can never read as a coding
upgrade over Flash, and that the Claude / Codex / xai paths did not move. They do NOT show the
prices or benchmark scores are current (those are the vendor's, fetched once on 2026-12-20) or
that DeepSeek vocabulary predicts difficulty (it has none of its own; see the module docstring).
"""

import datetime as dt
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import fingerprints_claude  # noqa: E402
import fingerprints_deepseek as D  # noqa: E402
import pricing  # noqa: E402
import router as R  # noqa: E402
from router import RouterConfig, decide  # noqa: E402

UTC = dt.timezone.utc
MON_0200 = dt.datetime(2026, 12, 21, 2, 0, tzinfo=UTC)    # Monday, not a holiday
SAT_0200 = dt.datetime(2026, 12, 19, 2, 0, tzinfo=UTC)    # Saturday
DEEPSEEK = dict(pricing.ROUTE_TARGETS["deepseek"])

SIMPLE = "Rename the variable foo to bar."
MODERATE = "Refactor this module and add unit tests for the endpoint."
HARD = "Why is there a race condition between these two workers? Possible deadlock too."


def body(text, model="deepseek-flash"):
    return {"model": model, "messages": [{"role": "user", "content": text}]}


# --- peak windows ----------------------------------------------------------------------

def test_monday_0200_utc_is_peak_and_saturday_0200_utc_is_not():
    assert D.is_peak_now(MON_0200) is True
    assert D.is_peak_now(SAT_0200) is False


@pytest.mark.parametrize("hour,minute,peak", [
    (0, 59, False), (1, 0, True), (3, 59, True), (4, 0, False), (5, 59, False),
    (6, 0, True), (9, 59, True), (10, 0, False), (23, 0, False),
])
def test_window_edges_are_start_inclusive_end_exclusive(hour, minute, peak):
    assert D.is_peak_now(dt.datetime(2026, 12, 21, hour, minute, tzinfo=UTC)) is peak


def test_weekdays_monday_to_friday_are_peak_and_sunday_is_not():
    got = [D.is_peak_now(dt.datetime(2026, 12, 21 + i, 2, tzinfo=UTC)) for i in range(7)]
    assert got == [True, True, True, True, True, False, False]


def test_a_chinese_public_holiday_weekday_is_off_peak():
    assert dt.date(2026, 10, 1).weekday() == 3          # a Thursday, so only the holiday explains it
    assert D.is_peak_now(dt.datetime(2026, 10, 1, 2, tzinfo=UTC)) is False
    assert D.is_peak_now(dt.datetime(2026, 10, 8, 2, tzinfo=UTC)) is True   # first day after


def test_an_aware_datetime_is_converted_to_utc_and_a_naive_one_is_taken_as_utc():
    beijing = dt.timezone(dt.timedelta(hours=8))
    assert D.is_peak_now(dt.datetime(2026, 12, 21, 10, 0, tzinfo=beijing)) is True    # 02:00 UTC
    assert D.is_peak_now(dt.datetime(2026, 12, 21, 2, 0)) is True                     # naive
    assert D.is_peak_now(dt.datetime(2026, 12, 21, 2, 0, tzinfo=dt.timezone(dt.timedelta(hours=-8)))) is False  # 10:00 UTC


def test_holiday_table_is_labelled_unverified_and_non_empty():
    assert D.HOLIDAYS_VERIFIED is False
    assert len(D.CHINESE_HOLIDAYS_2026) >= 7


def test_next_offpeak_returns_the_same_moment_off_peak_and_the_window_end_in_peak():
    assert D.next_offpeak(SAT_0200) == SAT_0200
    assert D.next_offpeak(MON_0200) == dt.datetime(2026, 12, 21, 4, 0, tzinfo=UTC)
    assert D.next_offpeak(dt.datetime(2026, 12, 21, 6, 30, tzinfo=UTC)) == dt.datetime(2026, 12, 21, 10, 0, tzinfo=UTC)


# --- pricing ---------------------------------------------------------------------------

def test_flash_offpeak_with_97_percent_cache_hits_is_under_five_cents_per_million():
    p = D.effective_price("deepseek-flash", SAT_0200, 0.97)
    assert p < 0.05
    assert p == pytest.approx(0.97 * 0.003 + 0.03 * 0.15)


def test_peak_is_exactly_double_off_peak_for_the_same_model_and_cache_ratio():
    for model in D.MODEL_FINGERPRINTS:
        for ratio in (0.0, 0.5, 0.97):
            assert D.effective_price(model, MON_0200, ratio) == pytest.approx(
                2 * D.effective_price(model, SAT_0200, ratio))


def test_a_cold_cache_pays_the_full_miss_rate_and_output_is_added_per_input_token():
    assert D.effective_price("deepseek-flash", MON_0200, 0.0) == pytest.approx(0.30)
    assert D.effective_price("deepseek-v4-pro", SAT_0200, 0.0) == pytest.approx(0.66)
    assert D.effective_price("deepseek-flash", MON_0200, 0.0, output_per_input=0.5) == pytest.approx(0.30 + 0.5 * 1.20)


def test_legacy_flash_ids_are_billed_as_flash_and_foreign_or_bad_inputs_raise():
    assert D.effective_price("deepseek-v4-flash", MON_0200, 0.5) == D.effective_price("deepseek-flash", MON_0200, 0.5)
    with pytest.raises(ValueError):
        D.effective_price("gpt-5.4", MON_0200)
    with pytest.raises(ValueError):
        D.effective_price("deepseek-flash", MON_0200, 1.2)


def test_a_session_under_80_percent_cache_hits_is_flagged_as_a_prompt_defect():
    assert D.cache_defect(0.79) is True
    assert D.cache_defect(0.80) is False
    assert D.cache_defect(0.97) is False


# --- the effort dial -------------------------------------------------------------------

def test_effort_presets_are_exact():
    assert D.EFFORT_PRESETS == {"low": 25, "medium": 50, "high": 75, "xhigh": 90, "max": 100}
    assert (D.DIAL_MIN, D.DIAL_MAX) == (1, 100)
    for entry in D.MODEL_FINGERPRINTS.values():
        assert entry["effort_presets"] == D.EFFORT_PRESETS
        assert entry["effort_presets"] is not D.EFFORT_PRESETS


def test_dial_for_maps_presets_and_treats_none_as_no_reasoning():
    assert [D.dial_for(e) for e in ("low", "medium", "high")] == [25, 50, 75]
    assert D.dial_for("none") is None and D.dial_for(None) is None
    assert D.dial_for("bogus") == D.DEFAULT_WORKHORSE_DIAL == 50


# --- the Pro inversion -----------------------------------------------------------------

def test_pro_ranks_above_flash_but_scores_below_it_on_every_harness_it_has_a_score_for():
    flash, pro = D.MODEL_FINGERPRINTS["deepseek-flash"], D.MODEL_FINGERPRINTS["deepseek-v4-pro"]
    assert pro["tier_rank"] == 1
    assert flash["tier_rank"] == 2
    scored = pro["tb4_1_score_by_harness"]
    assert len(scored) >= 1, "an empty score table would make the loop below vacuous"
    for harness, pro_score in scored.items():
        assert harness in flash["tb4_1_score_by_harness"], harness
        assert pro_score < flash["tb4_1_score_by_harness"][harness], harness


def test_pro_is_never_a_coding_upgrade_and_task_kinds_route_accordingly():
    assert D.CODING_UPGRADE_OVER_FLASH is False
    for kind in D.CODING_TASK_KINDS:
        assert D.preferred_model_for(kind) == "deepseek-flash"
    assert D.preferred_model_for("long_context_knowledge") == "deepseek-v4-pro"


def test_scores_are_harness_specific_and_never_borrowed_from_another_harness():
    assert D.score_for_harness("deepseek-flash", D.HARNESS_CLAUDE_CODE) == 61.1
    assert D.score_for_harness("deepseek-flash", D.HARNESS_MINI_SWE_AGENT) == 44.95
    assert D.score_for_harness("deepseek-v4-pro", D.HARNESS_CLAUDE_CODE) is None   # none published
    assert D.score_for_harness("gpt-5.4", D.HARNESS_CLAUDE_CODE) is None


# --- retry loop ------------------------------------------------------------------------

def test_a_tool_call_error_keeps_the_dial_and_pins_the_1214_build():
    p = D.retry_plan(D.TOOL_CALL_ERROR, "deepseek-flash", 50)
    assert p == {"model": "deepseek-flash", "dial": 50, "enforce_build": "1214"}


def test_a_reasoning_failure_adds_25_points_capped_at_100():
    assert D.retry_plan(D.REASONING_FAILURE, "deepseek-flash", 50)["dial"] == 75
    assert D.retry_plan(D.REASONING_FAILURE, "deepseek-flash", 90)["dial"] == 100
    assert D.retry_plan(D.REASONING_FAILURE, "deepseek-flash", None)["dial"] == 75


@pytest.mark.parametrize("kind", [D.TOOL_CALL_ERROR, D.REASONING_FAILURE])
def test_no_retry_ever_changes_the_model_flash_never_becomes_pro(kind):
    for dial in (1, 50, 100, None):
        assert D.retry_plan(kind, "deepseek-flash", dial)["model"] == "deepseek-flash"
        assert D.retry_plan(kind, "deepseek-v4-flash", dial)["model"] == "deepseek-flash"


def test_an_unknown_failure_kind_or_foreign_model_raises():
    with pytest.raises(ValueError):
        D.retry_plan("timeout", "deepseek-flash", 50)
    with pytest.raises(ValueError):
        D.retry_plan(D.TOOL_CALL_ERROR, "gpt-5.4", 50)


# --- data shape ------------------------------------------------------------------------

REQUIRED_KEYS = {
    "tier_rank", "peak_price_in", "peak_price_out", "offpeak_price_in", "offpeak_price_out",
    "cache_read_price", "context_window", "max_output", "tb4_1_score_by_harness",
    "cost_per_task_range", "effort_dial_min", "effort_dial_max", "effort_presets",
    "active_params", "total_params", "open_weights", "license", "peak_hours_utc",
    "offpeak_multiplier", "parallel_tool_calls", "swe_bench_published", "notes",
}


def test_every_fingerprint_carries_every_field_the_spec_names():
    assert set(D.MODEL_FINGERPRINTS) == {"deepseek-flash", "deepseek-v4-pro"}
    for model, entry in D.MODEL_FINGERPRINTS.items():
        assert REQUIRED_KEYS <= set(entry), (model, REQUIRED_KEYS - set(entry))
        assert entry["open_weights"] is True and entry["license"] == "MIT"
        assert entry["swe_bench_published"] is False
        assert entry["offpeak_multiplier"] == 0.5
        assert entry["offpeak_price_in"] == pytest.approx(entry["peak_price_in"] * 0.5)
        assert entry["offpeak_price_out"] == pytest.approx(entry["peak_price_out"] * 0.5)
        assert entry["cache_read_price_offpeak"] == pytest.approx(entry["cache_read_price"] * 0.5)


# --- dispatch --------------------------------------------------------------------------

def test_the_prefix_dispatch_resolves_deepseek_ids_and_aliases_and_nothing_else():
    assert D.canonical_model_id("deepseek-flash") == "deepseek-flash"
    assert D.canonical_model_id("DeepSeek-V4-Flash") == "deepseek-flash"
    assert D.canonical_model_id("deepseek-v4-flash-vision-exp") == "deepseek-flash"
    assert D.canonical_model_id("deepseek-v4-pro") == "deepseek-v4-pro"
    for other in ("deepseek-r1", "claude-opus-5", "gpt-5.4", "", None, 7):
        assert D.canonical_model_id(other) is None, other
    assert R.model_fingerprint("deepseek-flash") is D.MODEL_FINGERPRINTS["deepseek-flash"]
    assert R.model_fingerprint("grok-4.3") is None


def test_the_deepseek_ladder_resolves_every_rung_to_a_canonical_tier():
    assert R.VENDOR_TIERS["deepseek"] == ("flash", "pro")
    assert [R.canonical_tier("deepseek", r) for r in R.VENDOR_TIERS["deepseek"]] == ["haiku", "opus"]
    assert R.rung_for("deepseek", "haiku") == R.rung_for("deepseek", "sonnet") == "flash"
    assert R.rung_for("deepseek", "opus") == "flash"     # the router never emits Pro
    assert R.canonical_tier("deepseek", "mini") is None


CAPPED = D.cap_model_map(DEEPSEEK)


@pytest.mark.parametrize("text,tier", [(SIMPLE, "haiku"), (MODERATE, "sonnet"), (HARD, "opus")])
def test_a_deepseek_request_is_answered_with_a_deepseek_model_and_the_triple(text, tier):
    d = decide(body(text, "deepseek-v4-pro"), RouterConfig(), models=CAPPED, vendor="deepseek")
    assert d.tier == tier
    assert d.model == CAPPED[tier]
    assert pricing.detect_family(d.model) == "deepseek"
    assert (d.vendor, d.rung) == ("deepseek", "flash")
    assert d.effort == D.EFFORT_BY_TIER[tier]


# --- the cap: the router never escalates to Pro ------------------------------------------

def test_the_catalog_map_really_does_send_opus_to_pro_which_is_what_the_cap_exists_for():
    assert D.canonical_model_id(DEEPSEEK["opus"]) == "deepseek-v4-pro"   # guards the premise


def test_cap_model_map_replaces_unpinned_pro_with_the_maps_own_flash_id():
    assert CAPPED == {"haiku": DEEPSEEK["haiku"], "sonnet": DEEPSEEK["sonnet"],
                      "opus": DEEPSEEK["sonnet"]}
    assert all(D.canonical_model_id(m) == "deepseek-flash" for m in CAPPED.values())
    assert pricing.is_priceable(CAPPED["opus"]), "the dollar ceiling must stay on"
    assert D.cap_model_map({"opus": "deepseek-v4-pro"}) == {"opus": "deepseek-flash"}


def test_cap_model_map_honours_an_operator_pin_copies_and_ignores_other_vendors():
    pinned = D.cap_model_map(DEEPSEEK, pinned={"opus"})
    assert pinned["opus"] == "deepseek-v4-pro"
    other = {"haiku": "gpt-5-mini", "opus": "gpt-5.6-sol"}
    assert D.cap_model_map(other) == other
    src = dict(DEEPSEEK)
    D.cap_model_map(src)
    assert src == DEEPSEEK, "the input map must not be mutated"


def test_a_hard_request_is_served_flash_not_pro_whatever_the_caller_asked_for():
    d = decide(body(HARD, "deepseek-v4-pro"), RouterConfig(), models=CAPPED, vendor="deepseek")
    assert d.tier == "opus"                                        # classified hard...
    assert D.canonical_model_id(d.model) == "deepseek-flash"       # ...still served Flash
    assert d.rung == "flash"
    # a caller already on Flash is never moved up (the dollar ceiling holds it at Flash)
    d = decide(body(HARD, "deepseek-flash"), RouterConfig(), models=CAPPED, vendor="deepseek")
    assert D.canonical_model_id(d.model) == "deepseek-flash"


def test_every_tier_of_the_capped_map_resolves_to_flash_so_no_route_can_reach_pro():
    for text in (SIMPLE, MODERATE, HARD, "x", "Prove this lock-free queue has no ABA problem."):
        d = decide(body(text, "deepseek-v4-pro"), RouterConfig(), models=CAPPED, vendor="deepseek")
        assert d.model is not None and D.canonical_model_id(d.model) != "deepseek-v4-pro", text


def test_the_gateway_serves_the_capped_map_on_a_deepseek_route_and_the_plain_one_elsewhere(monkeypatch):
    import app as gateway
    monkeypatch.setattr(gateway, "OPENAI_COMPAT_FAMILY", "deepseek")
    monkeypatch.setattr(gateway, "OPENAI_PINNED", set())
    assert gateway._serve_cap(DEEPSEEK) == CAPPED
    monkeypatch.setattr(gateway, "OPENAI_PINNED", {"opus"})
    assert gateway._serve_cap(DEEPSEEK) == DEEPSEEK
    monkeypatch.setattr(gateway, "OPENAI_COMPAT_FAMILY", "openai")
    monkeypatch.setattr(gateway, "OPENAI_PINNED", set())
    assert gateway._serve_cap(DEEPSEEK) == DEEPSEEK


def test_deepseek_classification_is_identical_to_the_claude_vocabulary():
    for text in (SIMPLE, MODERATE, HARD, "Write a SQL injection fix plus tests.", "hi"):
        a = decide(body(text, "deepseek-v4-pro"), RouterConfig(), models=DEEPSEEK, vendor="deepseek")
        b = decide(body(text, "deepseek-v4-pro"), RouterConfig(), models=DEEPSEEK, vendor=None)
        assert a.tier == b.tier, text


def test_a_cross_vendor_request_to_a_deepseek_route_is_refused_not_substituted():
    d = decide(body(SIMPLE, "claude-opus-5"), RouterConfig(), models=DEEPSEEK, vendor="deepseek")
    assert d.tier is None and d.model == "claude-opus-5"
    assert "cross-vendor substitution refused" in d.reason


def test_other_vendors_did_not_move():
    assert R._fingerprint_for("deepseek") is R._DEEPSEEK_FP
    assert R._fingerprint_for("xai") is R._CLAUDE_FP
    assert R._fingerprint_for("openai") is R._CODEX_FP
    assert R._fingerprint_for(None) is R._CLAUDE_FP
    assert R.VENDOR_TIERS["anthropic"] == ("haiku", "sonnet", "opus")
    assert R.VENDOR_TIERS["openai"] == ("mini", "low", "medium", "high", "codex")
    d = decide(body(MODERATE, "claude-opus-5"), RouterConfig())
    assert (d.tier, d.vendor, d.rung, d.effort) == ("sonnet", "anthropic", "sonnet", "medium")


def test_deepseek_pattern_lists_are_copies_not_aliases_of_the_claude_lists():
    assert D.STRONG_PATTERNS == fingerprints_claude.STRONG_PATTERNS
    assert D.STRONG_PATTERNS is not fingerprints_claude.STRONG_PATTERNS
    assert D.SONNET_PATTERNS is not fingerprints_claude.SONNET_PATTERNS
    assert D.WEAK_GROUPS is not fingerprints_claude.WEAK_GROUPS
    for g in fingerprints_claude.WEAK_GROUPS:
        assert D.WEAK_GROUPS[g] is not fingerprints_claude.WEAK_GROUPS[g]
