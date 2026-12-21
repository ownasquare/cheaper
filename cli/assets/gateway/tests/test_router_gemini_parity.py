"""Parity gate for the Gemini / Antigravity routing layer (fingerprints_gemini.py).

WHAT THIS PROVES, AND WHAT IT DOES NOT. These tests pin the POLICY TABLE: given a task
class, a plan, a credential path and a date, the router returns the model, thinking level
and cost the spec's section 6 prescribes. The corpora below are small hand-written lists
whose expected class is stated next to each item. They prove the table is wired the way
the spec says; they say NOTHING about how often a real request lands in the right class --
the classifier is a short regex list over vocabulary and the Claude cascade it borrows
from measured at AUC ~0.5 against real difficulty (router.py header).

Every "never" assertion has a non-empty companion (it also asserts the thing it is
guarding against was reachable at all), so a corpus that classified nothing cannot pass.

The spec's numbers are the owner's, post-date the author's training data, and are not
independently verified. The one cross-check against another source in this repo is the
Flash price step, pinned here to `pricing.cost_of_model`.
"""

import inspect
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import fingerprints_gemini as G  # noqa: E402
import pricing  # noqa: E402
import router as R  # noqa: E402
from fingerprints_gemini import (  # noqa: E402
    AccountState, GeminiContext, decide_gemini)
from router import RouterConfig, decide, decide_for_vendor  # noqa: E402

CFG = RouterConfig()
AT = "2026-12-20"  # the spec's "today": after the Dec 1 Carbon change, before the Jan 1 Flash one


def body(text="hi", model=G.NEON, effort=None):
    b = {"model": model, "messages": [{"role": "user", "content": text}]}
    if effort:
        b["reasoning_effort"] = effort
    return b


def ctx(**kw):
    kw.setdefault("at", AT)
    return GeminiContext(**kw)


def pro(**kw):
    return ctx(credential="antigravity", plan="pro", **kw)


# (text, expected class). Class is stated, not derived, so a classifier change shows up.
CORPUS = [
    ("What does the timeout key in this config file default to?", G.TRIAGE),
    ("Rewrite this sentence to sound more formal.", G.TRIAGE),
    ("Add pagination to this REST endpoint and refactor the tests to match.", G.IMPLEMENT),
    ("Implement the endpoint and write tests, then integrate it with the client.",
     G.IMPLEMENT),
    ("Rename this helper across the entire codebase and update every call site.",
     G.REPO_ITERATION),
    ("Apply this lint fix to all files in the repo and re-read each module after.",
     G.REPO_ITERATION),
    ("Design the sharding and replication model for this datastore and weigh the "
     "trade-offs.", G.PLAN),
    ("Plan the migration to the new billing architecture.", G.PLAN),
    ("Find the race condition in this worker and prove that the fix is correct.", G.HARD),
    ("Diagnose this deadlock; it is a subtle lock-free ABA problem.", G.HARD),
]


def test_corpus_classes_are_what_they_say():
    got = [(G.classify_task(t, CFG)[0], want) for t, want in CORPUS]
    assert len(got) >= 10
    assert [(g, w) for g, w in got if g != w] == []


# --- (1) Carbon xhigh -> Neon xhigh, with a logged reason ----------------------------
def test_carbon_xhigh_is_redirected_to_neon_xhigh_with_a_reason():
    m, e, why = G.clamp_effort(G.CARBON, "xhigh")
    assert (m, e) == (G.NEON, "xhigh")
    assert why and "Carbon tops out at high" in why

    hard = "Find the race condition in this worker and prove that the fix is correct."
    d = decide_gemini(body(hard, model=G.CARBON, effort="xhigh"), CFG, ctx())
    assert d.model == G.NEON and d.effort == "xhigh"
    assert any("redirected to Neon xhigh" in c for c in d.corrections)

    # A trivial task is routed DOWN instead (Hydrogen low), and the redirect is still
    # reported: the correction is about the request, not the destination.
    easy = decide_gemini(body("hi", model=G.CARBON, effort="xhigh"), CFG, ctx())
    assert easy.model == G.HYDROGEN
    assert any("redirected to Neon xhigh" in c for c in easy.corrections)


def test_no_decision_anywhere_is_carbon_at_xhigh():
    seen = 0
    for text, _ in CORPUS:
        for requested in (G.CARBON, G.NEON, G.HELIUM, G.HYDROGEN):
            for effort in (None, "high", "xhigh", "max"):
                for c in (ctx(), pro(), ctx(credential="antigravity", plan="free")):
                    d = decide_gemini(body(text, requested, effort), CFG, c)
                    seen += 1
                    assert not (d.model == G.CARBON and d.effort in ("xhigh", "max")), d
    assert seen == len(CORPUS) * 4 * 4 * 3


def test_a_demoted_neon_xhigh_keeps_carbon_off_xhigh_too():
    st = AccountState(xhigh_demoted={G.NEON})
    m, e, why = G.clamp_effort(G.CARBON, "xhigh", st)
    assert (m, e) == (G.CARBON, "high") and "demoted" in why


# --- (2) Antigravity Carbon is 3x the API price --------------------------------------
def test_antigravity_carbon_costs_three_times_api():
    api = G.cost_of(G.CARBON, 1e6, 1e6, "api", AT)
    ag = G.cost_of(G.CARBON, 1e6, 1e6, "antigravity", AT)
    assert api == pytest.approx(4 + 20)
    assert ag == pytest.approx(3 * api)
    r = G.effective_rates(G.CARBON, "antigravity", AT)
    assert (r["in"], r["out"], r["weight"]) == (12.0, 60.0, 3.0)


def test_the_carbon_3x_weight_is_dated_and_other_models_are_1x():
    assert G.quota_weight(G.CARBON, "antigravity", "2026-11-30") == 1.0
    assert G.quota_weight(G.CARBON, "antigravity", "2026-12-01") == 3.0
    assert G.effective_rates(G.CARBON, "api", "2026-11-30")["in"] == 2.0  # pre-doubling
    for m in (G.NEON, G.HELIUM, G.HYDROGEN, G.FLASH):
        assert G.quota_weight(m, "antigravity", AT) == 1.0
    assert G.quota_weight(G.CARBON, "api", AT) == 1.0  # the weight is an Antigravity fact


def test_decision_carries_the_weighted_rates():
    d = decide_gemini(body("Design the sharding model and weigh the trade-offs.",
                           model=G.CARBON), RouterConfig(allow_upgrade_above_requested=True),
                      pro())
    assert d.model == G.CARBON and d.quota_weight == 3.0
    assert d.effective_rates["in"] == 12.0


def test_the_ceiling_prices_carbon_at_the_antigravity_weight():
    # Same request, same Neon caller: on the API Carbon ($24) is dearer than Neon ($18)
    # so it must NOT be served; the guard has to be measuring the weighted price on AG.
    plan_text = "Design the sharding model and weigh the trade-offs."
    d_ag = decide_gemini(body(plan_text, G.NEON), CFG, pro())
    d_api = decide_gemini(body(plan_text, G.NEON), CFG, ctx())
    assert d_ag.passthrough and d_api.passthrough
    assert "costs $72" in d_ag.reason and "costs $24" in d_api.reason


# --- (3) Flash only ever serves triage-class tasks -----------------------------------
def test_flash_is_a_target_only_for_triage_class_tasks():
    flash_classes, flash_hits = set(), 0
    for text, want in CORPUS:
        d = decide_gemini(body(text, G.NEON), CFG, ctx(flash_solver=True))
        if d.model == G.FLASH:
            flash_hits += 1
            flash_classes.add(d.task_class)
    assert flash_hits >= 1, "corpus never reached Flash: the assertion below is vacuous"
    assert flash_classes == {G.TRIAGE}


def test_flash_is_never_a_target_by_default():
    # Spec 3.5: Flash is a routing input, not a solver. Off unless asked.
    assert all(decide_gemini(body(t, G.NEON), CFG, ctx()).model != G.FLASH
               for t, _ in CORPUS)


def test_flash_solver_reverts_to_hydrogen_once_the_price_doubles():
    t = "What does the timeout key in this config file default to?"
    assert decide_gemini(body(t), CFG, ctx(flash_solver=True, at="2026-12-31")).model == G.FLASH
    after = decide_gemini(body(t), CFG, ctx(flash_solver=True, at="2027-01-01"))
    assert after.model == G.HYDROGEN and "flash-price-doubling" in after.reason


# --- (4) Helium over Hydrogen for repo iteration -------------------------------------
def test_helium_is_preferred_to_hydrogen_for_repo_iteration():
    repo = [t for t, w in CORPUS if w == G.REPO_ITERATION]
    other = [t for t, w in CORPUS if w == G.IMPLEMENT]
    assert len(repo) >= 2 and len(other) >= 2
    for t in repo:
        # The caller asks for xhigh: the route may serve it, never exceed it.
        d = decide_gemini(body(t, G.NEON, "xhigh"), CFG, ctx())
        assert (d.model, d.effort) == (G.HELIUM, "xhigh"), t
    for t in other:
        assert decide_gemini(body(t, G.NEON), CFG, ctx()).model == G.HYDROGEN


def test_repo_iteration_falls_back_to_hydrogen_where_the_plan_lacks_helium():
    t = "Rename this helper across the entire codebase."
    d = decide_gemini(body(t, G.HYDROGEN), CFG, ctx(credential="antigravity", plan="free"))
    assert d.model == G.HYDROGEN and "gemini-helium not on plan 'free'" in d.reason


# --- (5) Orchestrator bypasses the effort axis ---------------------------------------
def test_orchestrator_never_gets_an_effort():
    d = decide_gemini(body("Build the feature end to end.", G.ORCHESTRATOR, "high"),
                      RouterConfig(allow_upgrade_above_requested=True), pro())
    assert d.model == G.ORCHESTRATOR and d.effort is None
    assert any("not adjustable" in c for c in d.corrections)
    assert G.clamp_effort(G.ORCHESTRATOR, "xhigh")[:2] == (G.ORCHESTRATOR, None)


def test_orchestrator_handoff_400_falls_back_to_sequential_carbon_then_hydrogen():
    st = AccountState()
    G.record_orchestrator_handoff_400(st)
    d = decide_gemini(body("Build it.", G.ORCHESTRATOR),
                      RouterConfig(allow_upgrade_above_requested=True), pro(state=st))
    assert d.steps == ((G.CARBON, "high"), (G.HYDROGEN, "high"))
    assert d.model == G.CARBON and "sequential" in d.reason


def test_orchestrator_needs_a_pro_or_ultra_antigravity_credential():
    for c in (ctx(), ctx(credential="antigravity", plan="free")):
        d = decide_gemini(body("Build it.", G.ORCHESTRATOR), CFG, c)
        assert d.passthrough and "Orchestrator needs" in d.reason


# --- (6) Argon resolves to Carbon -----------------------------------------------------
def test_argon_resolves_to_carbon():
    assert G.resolve_model_id("gemini-4-argon")[0] == G.CARBON
    assert G.resolve_model_id("models/GEMINI-4-ARGON")[0] == G.CARBON
    assert G.resolve_model_id("gemini-4-neon") == (G.NEON, None)
    d = decide_gemini(body("Design the sharding model.", "gemini-4-argon"),
                      RouterConfig(allow_upgrade_above_requested=True), ctx())
    assert d.model == G.CARBON
    assert any("retired 2026-11-30" in c for c in d.corrections)
    assert "gemini-4-argon" not in d.model


# --- (7) The Flash Jan 1 2027 price event is dated in the cost model ------------------
def test_flash_price_doubling_is_a_dated_event_and_the_rate_flips_on_it():
    ev = [e for e in G.PRICE_EVENTS if e["id"] == "flash-price-doubling"]
    assert len(ev) == 1 and ev[0]["effective"] == "2027-01-01" and ev[0]["model"] == G.FLASH
    assert ev[0] in G.upcoming_price_events(AT)
    assert G.effective_rates(G.FLASH, "api", "2026-12-31")["in"] == 0.75
    assert G.effective_rates(G.FLASH, "api", "2027-01-01")["in"] == 1.5
    assert G.upcoming_price_events("2027-01-01") == []


def test_the_module_stores_no_price_table_and_every_event_is_a_real_catalog_change():
    # Prices live in the catalog (models.js -> model_prices.json), as in fingerprints_grok.
    assert all("schedule" not in spec and "in" not in spec for spec in G.MODELS.values())
    # Each dated PRICE_EVENT must correspond to an actual change in what the catalog quotes.
    day_before = {"flash-price-doubling": "2026-12-31", "carbon-api-price-doubling": "2026-11-30",
                  "flash-intro-window-opens": "2026-08-31"}
    checked = 0
    for ev in G.PRICE_EVENTS:
        if ev["id"] not in day_before:
            continue  # the Antigravity 3x weight is not a catalog price; tested separately
        before = G.effective_rates(ev["model"], "api", day_before[ev["id"]])
        after = G.effective_rates(ev["model"], "api", ev["effective"])
        assert before and after and before["in"] != after["in"], ev
        checked += 1
    assert checked == 3


@pytest.mark.parametrize("day", ["2026-08-31", "2026-09-01", "2026-12-31", "2027-01-01"])
def test_flash_rate_is_whatever_the_catalog_says_that_day(day):
    theirs = pricing.cost_of_model(G.FLASH, 1e6, 1e6, at=day)
    assert theirs is not None and G.cost_of(G.FLASH, 1e6, 1e6, "api", day) == pytest.approx(theirs)
    assert theirs == pytest.approx({"2026-08-31": 9.0, "2026-09-01": 4.5,
                                    "2026-12-31": 4.5, "2027-01-01": 9.0}[day])


def test_catalog_carries_the_four_new_ids_quarantined_and_leaves_route_targets_alone():
    for mid, tier in ((G.CARBON, "opus"), (G.NEON, "opus"),
                      (G.HELIUM, "sonnet"), (G.HYDROGEN, "sonnet")):
        assert pricing.model_tier(mid) == tier and pricing.detect_family(mid) == "google"
        assert pricing.cost_of_model(mid, 1e6, 1e6, at=AT) is not None
    # routingEligible: false means the cascade can never pick one as a route target.
    assert [pricing.representative_for("google", t) for t in ("haiku", "sonnet", "opus")] \
        == ["gemini-2.5-flash-lite", "gemini-3.6-flash", "gemini-3.1-pro"]
    # the catalog resolves the retired Argon id to Carbon's price
    assert pricing.cost_of_model("gemini-4-argon", 1e6, 0, at=AT) == pytest.approx(4.0)


def test_decision_tier_is_the_catalog_tier_not_a_private_band():
    hard = "Find the race condition in this worker and prove that the fix is correct."
    d = decide_gemini(body(hard, G.NEON), CFG, ctx())
    assert d.model == G.NEON and d.tier == pricing.model_tier(G.NEON) == "opus"
    flash = decide_gemini(body("What is the default timeout?", G.NEON), CFG,
                          ctx(flash_solver=True, at="2026-12-31"))
    assert flash.model == G.FLASH and flash.tier == pricing.model_tier(G.FLASH) == "sonnet"


def test_an_unweighted_model_on_antigravity_is_not_assumed_to_be_1x():
    assert G.effective_rates("gemini-2.5-pro", "api", AT) is not None
    assert G.effective_rates("gemini-2.5-pro", "antigravity", AT) is None


# --- failure modes (spec section 7) ---------------------------------------------------
def test_xhigh_400_retries_at_high_and_a_persistent_one_demotes_xhigh():
    st = AccountState()
    first = decide_gemini(body("Prove that this queue is lock-free.", G.NEON, "xhigh"),
                          CFG, ctx(state=st))
    assert (first.model, first.effort) == (G.NEON, "xhigh")
    r1 = G.retry_without_xhigh(first, 400, st)
    assert r1.effort == "high" and G.NEON not in st.xhigh_demoted
    r2 = G.retry_without_xhigh(first, 400, st)
    assert G.NEON in st.xhigh_demoted and "demoted" in r2.reason
    later = decide_gemini(body("Prove that this queue is lock-free.", G.NEON, "xhigh"),
                          CFG, ctx(state=st))
    assert later.effort == "high" and "clamped to 'high'" in later.reason
    assert G.retry_without_xhigh(first, 500, st) is None  # only a 400 is this error


def test_context_over_the_antigravity_cap_moves_to_the_api_or_passes_through():
    t = "Rename this helper across the entire codebase."
    big = 600_000
    no_api = decide_gemini(body(t, G.NEON), CFG, pro(est_input_tokens=big))
    assert no_api.passthrough and "512000" in no_api.reason
    with_api = decide_gemini(body(t, G.NEON), CFG,
                             pro(est_input_tokens=big, api_fallback_available=True))
    assert with_api.model == G.HELIUM and with_api.credential == "api"
    assert decide_gemini(body(t, G.NEON), CFG, pro(est_input_tokens=1000)).credential == \
        "antigravity"


def test_carbon_weekly_meter_near_exhaustion_prefers_neon_xhigh():
    plan_text = "Design the sharding model and weigh the trade-offs."
    up = RouterConfig(allow_upgrade_above_requested=True)
    fresh = decide_gemini(body(plan_text, G.CARBON), up, pro(carbon_weekly_used_frac=0.2))
    hot = decide_gemini(body(plan_text, G.CARBON), up, pro(carbon_weekly_used_frac=0.9))
    assert (fresh.model, hot.model) == (G.CARBON, G.NEON)
    assert hot.effort == "xhigh" and "3x quota weight" in hot.reason


def test_plan_gating_is_not_inferred():
    d = decide_gemini(body("hi"), CFG, GeminiContext(credential="antigravity", at=AT))
    assert d.passthrough and "no known plan" in d.reason
    free = decide_gemini(body("Prove that this is correct, subtle race condition.",
                              G.HYDROGEN), CFG, ctx(credential="antigravity", plan="free"))
    assert free.model == G.HYDROGEN  # the only model the plan can reach


# --- the router-level invariants carry over -------------------------------------------
def test_requested_model_is_a_spend_ceiling_by_default():
    hard = "Find the race condition in this worker and prove the fix."
    capped = decide_gemini(body(hard, G.HYDROGEN), CFG, ctx())
    assert capped.passthrough and capped.model == G.HYDROGEN
    assert "upgrades disabled" in capped.reason
    opted = decide_gemini(body(hard, G.HYDROGEN),
                          RouterConfig(allow_upgrade_above_requested=True), ctx())
    assert (opted.model, opted.effort) == (G.NEON, "xhigh")


def test_an_unpriceable_requested_model_gets_no_route():
    d = decide_gemini(body("hi", "gemini-9-unheard-of"), CFG, ctx())
    assert d.passthrough and "no provable price" in d.reason


HARD = "Find the race condition in this worker and prove that the fix is correct."


def test_effort_never_exceeds_the_callers_ceiling():
    # Owner decision 2026-12-20: "cap at caller effort". The ceiling is the effort the caller
    # sent, else the default of the model they named. Neon's default is medium, so hard work
    # from a Neon caller who sent no effort is served at medium, not the spec's xhigh.
    d = decide_gemini(body(HARD, G.NEON), CFG, ctx())
    assert (d.model, d.effort) == (G.NEON, "medium")
    assert f"effort capped from 'xhigh' to {G.NEON}'s default 'medium'" in d.reason
    # ...and the caller who WANTS xhigh gets it: the route serves up to the request.
    asked = decide_gemini(body(HARD, G.NEON, "xhigh"), CFG, ctx())
    assert (asked.model, asked.effort) == (G.NEON, "xhigh")
    # Asking for less is honoured too.
    low = decide_gemini(body(HARD, G.NEON, "low"), CFG, ctx())
    assert (low.model, low.effort) == (G.NEON, "low")


def test_no_decision_ever_serves_more_effort_than_the_ceiling():
    # Property over the whole corpus x requested model x requested effort x plan: with
    # upgrades off, the served effort is never above the caller's effort, or (none sent)
    # the named model's default. A model with no default and no request gets no effort.
    rank = G._EFFORT_RANK
    seen = served = 0
    for text, _ in CORPUS:
        for requested in (G.CARBON, G.NEON, G.HELIUM, G.HYDROGEN):
            for effort in (None, "low", "medium", "high", "xhigh"):
                for c in (ctx(), pro(), ctx(credential="antigravity", plan="free")):
                    d = decide_gemini(body(text, requested, effort), CFG, c)
                    seen += 1
                    if d.passthrough or d.effort is None:
                        continue
                    served += 1
                    # Carbon+xhigh is redirected to Neon xhigh BEFORE the ceiling is read,
                    # so the ceiling is the post-redirect request.
                    req_model, req_eff, _ = G.clamp_effort(requested, effort)
                    ceiling = req_eff or G.MODELS[req_model]["default_effort"]
                    assert ceiling is not None, (text, requested, effort, d)
                    assert rank[d.effort] <= rank[ceiling], (text, requested, effort, d)
    assert seen == len(CORPUS) * 4 * 5 * 3 and served > 100


def test_a_model_with_no_default_effort_and_no_request_gets_no_effort():
    # Hydrogen has no default effort, so there is no provable ceiling: effort is left unset
    # rather than guessed. The model choice (Helium, same price) is unaffected.
    t = "Rename this helper across the entire codebase."
    d = decide_gemini(body(t, G.HYDROGEN), CFG, ctx())
    assert d.model == G.HELIUM and d.effort is None
    assert "no default effort and the caller sent none" in d.reason


def test_allow_upgrade_lifts_the_effort_ceiling_with_the_model_ceiling():
    up = RouterConfig(allow_upgrade_above_requested=True)
    d = decide_gemini(body(HARD, G.NEON), up, ctx())
    assert (d.model, d.effort) == (G.NEON, "xhigh")


def test_effort_is_also_capped_by_what_the_caller_asked_for():
    d = decide_gemini(body("Rename this across the entire codebase.", G.NEON, "medium"),
                      CFG, ctx())
    assert d.model == G.HELIUM and d.effort == "medium"
    assert "effort capped" in d.reason


@pytest.mark.parametrize("model", ["claude-opus-5", "claude-haiku-5-5", "gpt-5.6-sol", "qwen4-max",
                                   "grok-4.3"])
def test_another_vendors_model_is_never_rerouted_to_gemini(model):
    # VENDOR GUARD. Before it, the catalog priced a Claude or OpenAI id, the spend ceiling
    # passed, and the caller was silently served a Gemini model.
    d = decide_gemini(body("Implement pagination for the endpoint and write tests.", model),
                      CFG, ctx())
    assert d.passthrough and d.model == model
    assert "never re-routed to Gemini" in d.reason


def test_the_vendor_guard_leaves_gemini_ids_aliases_and_the_orchestrator_alone():
    text = "Implement pagination for the endpoint and write tests."
    for m in (G.NEON, G.CARBON, G.ARGON, "gemini-2.5-pro"):
        assert not decide_gemini(body(text, m), CFG, ctx()).passthrough, m
    orch = decide_gemini(body(text, G.ORCHESTRATOR), CFG, pro())
    assert orch.model == G.ORCHESTRATOR and not orch.passthrough


# --- the dispatch seam ----------------------------------------------------------------
def test_dispatch_sends_gemini_here_and_everything_else_to_decide():
    g = decide_for_vendor(body("hi", G.NEON), CFG, gemini_ctx=ctx())
    assert isinstance(g, G.GeminiDecision)
    for model in ("claude-opus-5", "claude-sonnet-5", "gpt-4o", "grok-4.3"):
        b = body("Add pagination to this endpoint and update the unit tests.", model)
        assert decide_for_vendor(b, CFG) == decide(b, CFG)
        assert not isinstance(decide_for_vendor(b, CFG), G.GeminiDecision)


def test_decide_itself_still_passes_a_gemini_request_through():
    # decide() is the Claude cascade; its vendor guard must keep refusing substitution.
    d = decide(body("hi", G.NEON), CFG)
    assert d.tier is None and "cross-vendor substitution refused" in d.reason


def test_decide_is_untouched_by_the_gemini_layer():
    src = inspect.getsource(R.decide)
    assert "gemini" not in src.lower() and "fingerprints" not in src


def test_gemini_decision_satisfies_the_decision_contract():
    d = decide_gemini(body("What is the default timeout?", G.NEON), CFG, ctx())
    assert isinstance(d, R.Decision) and d.tier in ("haiku", "sonnet", "opus")
    assert d.model and d.reason
    p = decide_gemini(body("hi", G.NEON), CFG, GeminiContext(credential="antigravity"))
    assert p.tier is None and p.passthrough


def test_native_contents_shape_is_read_like_messages():
    native = {"model": G.NEON, "contents": [
        {"role": "user", "parts": [{"text": "Rename this across the entire codebase."}]}]}
    assert decide_gemini(native, CFG, ctx()).task_class == G.REPO_ITERATION


def test_every_unspecified_assumption_is_listed():
    assert len(G.UNSPECIFIED) >= 4
