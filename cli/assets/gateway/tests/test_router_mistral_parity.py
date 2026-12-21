"""Mistral routing: fingerprints, lifecycle, harness cells, plan billing, and the vendor guard.

Deterministic, no network, no clock (every date is passed in). Every expectation is either read
from docs.mistral.ai on 2026-12-20 (cited in fingerprints_mistral.py) or is a property of this
repo's own router, and the test names say which. Where the owner's brief and the vendor docs
disagree the docs win and the disagreement is pinned here so it cannot silently flip back:

  * Mistral Large 4 does NOT accept `max` (it takes low/medium/high), so a "route max" rule
    would send a value the API refuses.
  * Mistral Medium 3.5 is itself DEPRECATED (2026-10-31) and names Large 4 as its replacement;
    it is not "the recommended replacement for agentic coding".
  * Devstral 2 is already RETIRED as of 2026-12-20 (2026-07-31), not merely deprecated.
  * Mistral 5 Flash / Nano effort levels are not on any Mistral page, so none is claimed.

The brief's five scenarios map to: (a) effort, (b) harness cells, (c) Nano for quiet traffic,
(d) deprecated ids, (e) plan billing.
"""

import os
import sys
import warnings

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import fingerprints_mistral as M  # noqa: E402
import pricing  # noqa: E402
import router as R  # noqa: E402
from router import RouterConfig, decide  # noqa: E402

TODAY = "2026-12-20"  # the day the docs were read; never the real clock

HARD = "Diagnose this deadlock between two locks and prove the fix is correct."
QUIET = "Rename this variable."
MODERATE = "Implement and refactor the pagination endpoint."


def chat(text, model="mistral-large-4-0", **extra):
    return {"model": model, "messages": [{"role": "user", "content": text}], **extra}


def advice(model, requested=None):
    return M.advise_effort(model, requested=requested)


# --- (a) reasoning effort ---------------------------------------------------------------

@pytest.mark.parametrize("requested", ["low", "medium", "high"])
def test_large_4_keeps_every_level_it_accepts(requested):
    a = advice("mistral-large-4-0", requested)
    assert a.effort == requested and "caller's own" in a.reason


def test_large_4_defaults_to_high_when_the_caller_names_nothing():
    assert advice("mistral-large-4-0").effort == "high"


@pytest.mark.parametrize("level", ["max", "xhigh", "minimal", "none"])
def test_large_4_does_not_endorse_a_level_the_vendor_says_it_rejects(level):
    """The vendor page: 'does not accept none, minimal, xhigh, or max'. The brief's 'route max'
    rule would send exactly such a value."""
    a = advice("mistral-large-4-0", level)
    assert a.effort is None
    assert "does not accept" in a.reason and a.requested == level


def test_an_unlisted_level_is_left_alone_not_rewritten():
    a = advice("mistral-large-4-0", "ultra")
    assert a.effort is None and "is not one" in a.reason


def test_max_is_never_recommended_for_any_fingerprinted_model():
    for mid in M.FINGERPRINTS:
        for req in (None, "low", "medium", "high", "max", "xhigh"):
            assert advice(mid, req).effort != "max", (mid, req)


@pytest.mark.parametrize("model", ["mistral-5-flash", "mistral-5-nano", "mistral-medium-3.5"])
def test_models_with_an_unverified_level_set_make_no_effort_claim(model):
    fp = M.fingerprint_for(model)
    assert "efforts" in fp.unverified
    for req in (None, "low", "high", "max"):
        a = advice(model, req)
        assert a.effort is None and "not documented" in a.reason


def test_flash_and_nano_carry_no_invented_effort_table():
    """The brief says Flash takes low/high/max. No Mistral page says so, so it is not here."""
    for mid in ("mistral-5-flash", "mistral-5-nano"):
        fp = M.fingerprint_for(mid)
        assert fp.efforts == () and fp.default_effort is None
        assert set(fp.unverified) >= {"efforts", "default_effort"}


def test_alias_and_prefix_resolve_but_floating_aliases_do_not():
    base = M.fingerprint_for("mistral-large-4-0")
    assert M.fingerprint_for("mistral-large-4") is base
    assert M.fingerprint_for("mistralai/mistral-large-4-0") is base
    assert M.fingerprint_for("MISTRAL-LARGE-4-0") is base
    # `mistral-large` and `*-latest` move to a newer model without notice.
    for floating in ("mistral-large", "mistral-large-latest", "mistral-medium-latest",
                     "mistral-large-4-0-preview"):
        assert M.fingerprint_for(floating) is None, floating


def test_caller_effort_reads_only_the_documented_top_level_field():
    assert M.caller_effort({"reasoning_effort": " HIGH "}) == "high"
    assert M.caller_effort({"reasoning": {"effort": "high"}}) is None
    assert M.caller_effort({"reasoning_effort": ""}) is None
    assert M.caller_effort(None) is None


# --- (b) harness cells ------------------------------------------------------------------

def test_the_same_model_has_a_different_score_in_each_harness():
    cc = M.harness_score("mistral-5-flash", "claude-code")
    vibe = M.harness_score("mistral-5-flash", "vibe-cli")
    assert cc.score == 43.0 and vibe.score == 28.3
    assert vibe.score != cc.score
    assert round(cc.score - vibe.score, 1) == 14.7


def test_vibe_does_not_inherit_the_claude_code_score():
    assert M.harness_score("mistral-5-flash", "vibe-cli").score != 43.0


def test_a_harness_with_no_cell_gets_no_score_not_a_neighbours():
    for h in ("codex", "grok", "opencode", "cursor", "", None):
        assert M.harness_score("mistral-5-flash", h) is None, h


def test_a_sibling_model_does_not_inherit_flashs_cell():
    assert M.harness_score("mistral-5-nano", "claude-code") is None
    assert M.harness_score("mistral-large-4-0", "vibe-cli") is None
    assert M.harness_score("not-a-model", "claude-code") is None


def test_vibe_spellings_resolve_to_one_cell():
    cell = M.harness_score("mistral-5-flash", "vibe-cli")
    assert M.harness_score("mistral-5-flash", "vibe") is cell
    assert M.harness_score("mistral-5-flash", "Mistral-Vibe") is cell


def test_every_cell_is_labelled_unverified_and_names_where_it_came_from():
    assert M.HARNESS_CELLS, "the cell table must not be empty"
    for (model, harness), cell in M.HARNESS_CELLS.items():
        assert (cell.model, cell.harness) == (model, harness)
        assert cell.verified is False
        assert "not published on docs.mistral.ai" in cell.source


# --- (c) quiet traffic goes to Nano, through the real router ----------------------------

def test_suggested_map_sends_quiet_work_to_nano_moderate_to_flash_hard_to_large_4():
    cfg = RouterConfig()
    m = dict(M.SUGGESTED_ROUTE_MAP)
    assert decide(chat(QUIET), cfg, models=m).model == "mistral-5-nano"
    assert decide(chat(MODERATE), cfg, models=m).model == "mistral-5-flash"
    assert decide(chat(HARD), cfg, models=m).model == "mistral-large-4-0"


def test_suggested_map_is_one_vendor_so_the_vendor_guard_can_read_it():
    assert R._map_family(dict(M.SUGGESTED_ROUTE_MAP)) == "mistral"


def test_a_cross_vendor_request_is_refused_not_ranked_against_mistral():
    """The brief's rule 'route Flash ahead of Kimi / DeepSeek' is a cross-vendor substitution.
    The vendor guard refuses it by design; it is not implemented as a ranking either."""
    for model in ("claude-opus-5", "deepseek-v4-pro", "grok-4.5"):
        d = decide(chat(QUIET, model=model), RouterConfig(), models=dict(M.SUGGESTED_ROUTE_MAP))
        assert d.tier is None and d.model == model, model
        assert "cross-vendor substitution refused" in d.reason


def test_a_hard_request_is_not_cut_to_nano_by_the_suggested_map():
    d = decide(chat(HARD, model="mistral-large-3"), RouterConfig(),
               models=dict(M.SUGGESTED_ROUTE_MAP))
    assert d.model != "mistral-5-nano"


def test_every_id_the_module_knows_belongs_to_the_mistral_vendor_guard():
    ids = set(M._FP_INDEX) | set(M._DEP_INDEX) | set(M.SUGGESTED_ROUTE_MAP.values())
    assert ids, "id set must not be empty"
    for mid in ids:
        assert pricing.detect_family(mid) == "mistral", mid


def test_suggested_map_blockers_are_exactly_the_ids_with_no_dollar_ceiling():
    """The invariant that makes the map unsafe to switch on today: an id the catalogue cannot
    price yields no dollar ceiling, so `decide()` could serve it as an upgrade."""
    blockers = set(M.suggested_route_blockers())
    for mid in M.SUGGESTED_ROUTE_MAP.values():
        priced = R._unit_cost(mid) is not None
        assert (mid in blockers) == (not priced), mid
    assert "mistral-5-flash" in blockers and "mistral-5-nano" in blockers


def test_every_fingerprinted_model_is_priced_except_the_ones_named():
    """Flash and Nano are not in the catalogue, and Large 4 lands with the catalogue refresh on
    wt/catalog-refresh. Report them instead of passing silently, and fail on any OTHER gap."""
    gaps = set(M.catalog_gaps())
    known = {"mistral-5-flash", "mistral-5-nano", "mistral-large-4-0"}
    assert gaps <= known, f"unexpected catalogue gap: {sorted(gaps - known)}"
    if gaps:
        pytest.skip(f"not priceable in this catalogue yet: {sorted(gaps)}")


# --- (d) deprecated and retired ids -----------------------------------------------------

@pytest.mark.parametrize("model", ["devstral-2", "devstral-2512", "codestral", "codestral-2508"])
def test_deprecated_ids_have_no_fingerprint(model):
    assert M.fingerprint_for(model) is None
    assert advice(model, "high").effort is None


@pytest.mark.parametrize("model", ["devstral-2", "devstral-2512", "codestral-2508", "codestral"])
def test_referencing_a_deprecated_id_raises_a_deprecation_warning(model):
    with pytest.warns(DeprecationWarning, match="deprecated|retired"):
        dep = M.warn_if_deprecated(model, TODAY)
    assert dep is not None


def test_devstral_2_is_already_retired_not_merely_deprecated():
    """Docs: deprecated 2026-05-22, retired 2026-07-31. The brief says 'deprecated since May'."""
    assert M.lifecycle("devstral-2", TODAY) == "retired"
    assert M.lifecycle("devstral-2", "2026-06-15") == "deprecated"
    assert M.lifecycle("devstral-2", "2026-05-01") == "current"


def test_codestral_25_08_is_deprecated_today_and_retired_after_its_date():
    """Docs: deprecated 2026-11-30, retirement 2026-12-31. The boundary day itself is not
    pinned: the vendor does not say whether it is the first retired day or the last live one."""
    assert M.lifecycle("codestral-2508", "2026-11-29") == "current"
    assert M.lifecycle("codestral-2508", TODAY) == "deprecated"
    assert M.lifecycle("codestral-2508", "2027-01-02") == "retired"


def test_medium_3_5_is_deprecated_and_points_at_large_4_not_the_other_way_round():
    """The brief calls Medium 3.5 'the recommended replacement for agentic coding'. The vendor
    page says it has been deprecated since 2026-10-31: 'Use Mistral Large 4'."""
    dep = M.deprecation_for("mistral-medium-3.5")
    assert dep.replacement == "mistral-large-4"
    assert dep.deprecated_on.isoformat() == "2026-10-31" and dep.retires_on is None
    assert M.lifecycle("mistral-medium-3-5-26-04", TODAY) == "deprecated"
    # and Devstral 2's named replacement is that now-deprecated model
    assert M.deprecation_for("devstral-2").replacement == "mistral-medium-3.5"


def test_large_3_is_deprecated_and_large_4_is_not():
    assert M.lifecycle("mistral-large-3", TODAY) == "deprecated"
    assert M.deprecation_for("mistral-large-2512") is M.deprecation_for("mistral-large-3")
    assert M.lifecycle("mistral-large-4-0", TODAY) == "current"


def test_current_and_unknown_ids_warn_about_nothing():
    for model in ("mistral-5-flash", "mistral-5-nano", "mistral-large-4-0", "ministral-3-8b",
                  "gpt-5-mini", ""):
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            assert M.warn_if_deprecated(model, TODAY) is None, model


def test_unknown_is_not_reported_as_current():
    assert M.lifecycle("ministral-3-8b", TODAY) == "unknown"
    assert M.lifecycle("mistral-5-flash", TODAY) == "current"


def test_lifecycle_accepts_a_date_or_iso_text():
    import datetime
    assert M.lifecycle("devstral-2", datetime.date(2026, 12, 20)) == "retired"
    assert M.lifecycle("devstral-2", datetime.datetime(2026, 12, 20, 9, 30)) == "retired"


# --- (e) flat-rate plan billing ---------------------------------------------------------

@pytest.mark.parametrize("model", ["mistral-5-flash", "mistral-5-nano"])
def test_an_active_vibe_plan_on_the_vibe_surface_suppresses_api_cost(model):
    b = M.billing_basis(model, surface="vibe", vibe_plan_active=True)
    assert b.api_cost_applies is False and "unverified" in b.reason


def test_the_same_call_off_the_vibe_surface_keeps_api_cost():
    for surface in ("api", "claude-code", "", None):
        assert M.billing_basis("mistral-5-flash", surface=surface,
                               vibe_plan_active=True).api_cost_applies is True, surface


def test_no_active_plan_keeps_api_cost():
    assert M.billing_basis("mistral-5-flash", surface="vibe",
                           vibe_plan_active=False).api_cost_applies is True


def test_medium_3_5_is_not_on_the_plan_list():
    """Docs: Medium 3.5 'isn't included in Free or Pro plans'."""
    assert M.billing_basis("mistral-medium-3.5", surface="vibe",
                           vibe_plan_active=True).api_cost_applies is True


def test_a_model_off_the_list_defaults_to_api_cost():
    for model in ("mistral-large-4-0", "ministral-3-8b", "claude-haiku-4-5", ""):
        assert M.billing_basis(model, surface="vibe",
                               vibe_plan_active=True).api_cost_applies is True, model


# --- shape of the tables ----------------------------------------------------------------

def test_no_alias_belongs_to_two_fingerprints_or_two_deprecations():
    seen = {}
    for fp in M.FINGERPRINTS.values():
        for name in (fp.id, *fp.aliases):
            assert seen.setdefault(name, fp.id) == fp.id, name
    seen = {}
    for dep in M.DEPRECATIONS:
        for name in dep.ids:
            assert seen.setdefault(name, dep.id) == dep.id, name


def test_a_deprecated_id_never_also_lives_in_the_fingerprint_table_as_current():
    for fp in M.FINGERPRINTS.values():
        if fp.status == "deprecated":
            assert M.deprecation_for(fp.id) is not None, fp.id


def test_the_module_stores_no_prices():
    """Prices live in models.js -> model_prices.json; a second copy is how this product drifted."""
    fields = set(M.Fingerprint.__dataclass_fields__)
    assert not fields & {"in", "out", "price", "cost", "cacheRead"}
    assert M.FINGERPRINTS, "fingerprint table must not be empty"
