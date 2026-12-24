"""OpenAI fingerprints: the table, the effort validator, the guards, the catalogue cross-checks.

Deterministic, no network. Every expectation is either a fact read from developers.openai.com on
2026-12-20 (the model page named in fingerprints_openai.py) or a property of this repo's own router
and catalogue; the test names say which. The module is NOT wired into app.py, so nothing here
exercises the HTTP path.

Every emptiness assertion has a non-empty companion, because the first draft of `uncovered()` read
a wrong catalogue attribute, returned [] and would have passed an `== []` check over a catalogue
that had seven uncovered ids.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import fingerprints_openai as C  # noqa: E402
import pricing  # noqa: E402


def chat(model="gpt-5.6-sol", **extra):
    return {"model": model, "messages": [{"role": "user", "content": "hi"}], **extra}


def adv(model, requested):
    return C.advise_effort(model, requested=requested)


# --- the table: facts as read from each model's own page ----------------------------------

@pytest.mark.parametrize("model,efforts,default,ctx,out", [
    ("gpt-5.6-sol", ("none", "low", "medium", "high", "xhigh", "max"), "medium", 1_050_000, 128_000),
    ("gpt-5.6-terra", ("none", "low", "medium", "high", "xhigh", "max"), "medium", 1_050_000, 128_000),
    ("gpt-5.6-luna", ("none", "low", "medium", "high", "xhigh", "max"), "medium", 1_050_000, 128_000),
    ("gpt-6-astra", ("low", "medium", "high", "xhigh", "max"), None, 1_050_000, 128_000),
    ("gpt-5.5", ("none", "low", "medium", "high", "xhigh"), "medium", 1_050_000, 128_000),
    ("gpt-5.5-pro", ("medium", "high", "xhigh"), "high", 1_050_000, 128_000),
    ("gpt-5.4", ("none", "low", "medium", "high", "xhigh"), "none", 1_050_000, 128_000),
    ("gpt-5.4-mini", ("none", "low", "medium", "high", "xhigh"), "none", 400_000, 128_000),
    ("gpt-5.2", ("none", "low", "medium", "high", "xhigh"), "none", 400_000, 128_000),
    ("gpt-5.1", ("none", "low", "medium", "high"), "none", 400_000, 128_000),
    ("gpt-5", ("minimal", "low", "medium", "high"), None, 400_000, 128_000),
    ("gpt-5-pro", ("high",), "high", 400_000, 272_000),
    ("gpt-5.3-codex", ("low", "medium", "high", "xhigh"), None, 400_000, 128_000),
])
def test_the_table_matches_the_pages_that_were_read(model, efforts, default, ctx, out):
    fp = C.fingerprint_for(model)
    assert fp is not None
    assert (fp.efforts, fp.default_effort, fp.context_tokens, fp.max_output_tokens) == \
        (efforts, default, ctx, out)


def test_defaults_are_not_borrowed_from_a_sibling():
    """The guide prints 'defaults to medium' for gpt-6.3-astra and gpt-5.5 and says 'Defaults are
    also model-dependent rather than universal'. gpt-6-astra's OWN page prints none, so it stays
    None and is declared unverified."""
    fp = C.fingerprint_for("gpt-6-astra")
    assert fp.default_effort is None and "default_effort" in fp.unverified


def test_undocumented_effort_lists_are_empty_and_labelled_unverified():
    undocumented = [i for i, f in C.FINGERPRINTS.items() if f.reasoning and not f.efforts]
    assert len(undocumented) >= 8, undocumented     # non-empty companion
    for i in undocumented:
        assert "efforts" in C.FINGERPRINTS[i].unverified, i


def test_non_reasoning_models_are_flagged_by_the_page_not_by_the_name():
    assert C.fingerprint_for("gpt-4.1").reasoning is False
    assert C.fingerprint_for("gpt-4.1-mini").reasoning is False
    # gpt-4o's page does not say; it must not be filled in.
    assert C.fingerprint_for("gpt-4o").reasoning is None
    assert "reasoning" in C.fingerprint_for("gpt-4o").unverified


def test_lookup_is_exact_and_strips_only_the_vendor_prefix():
    assert C.fingerprint_for("openai/gpt-5.4").id == "gpt-5.4"
    assert C.fingerprint_for("GPT-5.4").id == "gpt-5.4"
    assert C.fingerprint_for("gpt-5.4-pro") is None          # a different SKU, not fetched
    assert C.fingerprint_for("gpt-5.4-turbo") is None        # no prefix matching
    assert C.fingerprint_for("codex-mini-latest").id == "codex-mini-latest"   # -latest is literal
    assert C.fingerprint_for(None) is None and C.fingerprint_for("") is None


# --- the effort validator -----------------------------------------------------------------

@pytest.mark.parametrize("model,requested,action,expect", [
    # accepted -> keep
    ("gpt-5.6-sol", "max", "keep", "max"),
    ("gpt-5.6-sol", "none", "keep", "none"),
    ("gpt-5.4", "none", "keep", "none"),
    ("gpt-5.5-pro", "xhigh", "keep", "xhigh"),
    ("gpt-5-pro", "high", "keep", "high"),
    ("gpt-5", "minimal", "keep", "minimal"),
    # rejected by the served model -> the highest accepted level AT OR BELOW
    ("gpt-5.4-mini", "max", "lower", "xhigh"),
    ("gpt-5.2", "max", "lower", "xhigh"),
    ("gpt-5.1", "xhigh", "lower", "high"),
    ("gpt-5", "xhigh", "lower", "high"),
])
def test_each_model_effort_combination(model, requested, action, expect):
    a = adv(model, requested)
    assert (a.action, a.effort) == (action, expect), a.reason


@pytest.mark.parametrize("model,requested", [
    ("gpt-6-astra", "none"),       # the guide: `none` returns HTTP 400 on GPT-6 Astra
    ("gpt-5.5-pro", "low"),        # accepts medium/high/xhigh only
    ("gpt-5.5-pro", "none"),
    ("gpt-5-pro", "low"),          # accepts high only
    ("gpt-5-pro", "medium"),
    ("gpt-5", "none"),            # lists minimal/low/medium/high; none is below all of them
])
def test_a_level_below_everything_the_model_accepts_is_never_raised(model, requested):
    a = adv(model, requested)
    assert a.action == "unsupported" and a.effort is None, a.reason


def test_the_validator_never_returns_a_level_above_the_callers():
    checked = 0
    for mid, fp in C.FINGERPRINTS.items():
        for req in C.EFFORT_ORDER:
            a = adv(mid, req)
            if a.effort is not None:
                checked += 1
                assert C.EFFORT_ORDER.index(a.effort) <= C.EFFORT_ORDER.index(req), (mid, req)
    assert checked > 80, checked


def test_no_claim_cases_say_so():
    assert adv("gpt-5.4", None).effort is None and adv("gpt-5.4", None).action == "keep"
    assert adv("some-model-9", "high").action == "unknown"
    assert adv("gpt-5-mini", "high").action == "unknown"      # no effort list on its page
    assert adv("gpt-4.1", "high").action == "no_knob"
    assert adv("gpt-5.4", "turbo").action == "unknown"        # not a level this module knows


# --- adapt_effort: the guards -------------------------------------------------------------

def test_a_rejected_level_is_lowered_on_a_copy():
    b = chat("gpt-5.4-mini", reasoning_effort="max")
    out, a, applied = C.adapt_effort(b, served_model="gpt-5.4-mini", tier="haiku", enabled=True)
    assert applied and out["reasoning_effort"] == "xhigh" and a.action == "lower"
    assert b["reasoning_effort"] == "max", "the caller's body must never be mutated"
    assert out is not b


@pytest.mark.parametrize("name,kwargs", [
    ("disabled", dict(enabled=False, tier="haiku")),
    ("passthrough", dict(enabled=True, tier=None)),
])
def test_guards_that_leave_the_body_alone(name, kwargs):
    b = chat("gpt-5.4-mini", reasoning_effort="max")
    out, _a, applied = C.adapt_effort(b, served_model="gpt-5.4-mini", **kwargs)
    assert applied is False and out is b, name


def test_it_never_adds_an_effort_the_caller_did_not_write():
    b = chat("gpt-5.4-mini")
    out, a, applied = C.adapt_effort(b, served_model="gpt-5.4-mini", tier="haiku", enabled=True)
    assert applied is False and out is b and "reasoning_effort" not in out and a.effort is None


def test_a_nested_reasoning_object_is_never_rewritten():
    b = chat("gpt-5.4-mini", reasoning={"effort": "max"})
    out, a, applied = C.adapt_effort(b, served_model="gpt-5.4-mini", tier="haiku", enabled=True)
    assert applied is False and out is b
    assert a.action == "lower"            # the advice is still computed and reported


@pytest.mark.parametrize("served,eff", [
    ("gpt-5.6-sol", "max"),        # accepted: keep
    ("gpt-6-astra", "none"),       # unsupported: raising refused
    ("gpt-5-mini", "high"),        # unknown: not documented
    ("gpt-4.1", "high"),           # no knob
])
def test_only_the_lower_action_changes_bytes(served, eff):
    b = chat(served, reasoning_effort=eff)
    out, _a, applied = C.adapt_effort(b, served_model=served, tier="sonnet", enabled=True)
    assert applied is False and out is b


# --- Chat Completions blockers ------------------------------------------------------------

def test_every_codex_id_is_refused_on_chat_completions():
    codex = [i for i in C.FINGERPRINTS if "codex" in i]
    assert len(codex) == 7, codex
    for i in codex:
        assert C.chat_blockers(i, chat(i)), i


def test_gpt_6_astra_blocks_function_calling_only():
    assert C.chat_blockers("gpt-6-astra", chat("gpt-6-astra")) == []
    r = C.chat_blockers("gpt-6-astra", chat("gpt-6-astra", tools=[{"type": "function"}]))
    assert len(r) == 1 and "tools" in r[0]
    assert C.chat_blockers("gpt-5.6-sol", chat(tools=[{"type": "function"}])) == []
    assert C.chat_blockers("unknown-model", chat(tools=[{}])) == []


# --- lifecycle and the catalogue ----------------------------------------------------------

def test_no_shipped_openai_route_target_is_labelled_shut_down_by_the_vendor():
    """The shipped openai map must not route to an id the vendor has shut down. `gpt-5-mini`
    (Status: Shut down, read 2026-12-20) used to be the cheap target; dev now ships
    `gpt-5.6-luna`, so this is a guard, no longer a finding."""
    shipped = list(pricing.ROUTE_TARGETS["openai"].values())
    assert len(shipped) == 3 and "gpt-5-mini" not in shipped, shipped
    flagged = dict(C.route_target_lifecycle())
    assert not {i for i, s in flagged.items() if s == C.STATUS_SHUT_DOWN} & set(shipped), flagged


def test_lifecycle_check_still_flags_a_shut_down_target_when_one_is_routed(monkeypatch):
    """Positive control for the guard above: put the shut-down id back on the map and the
    same helper must name it, so a silent `[]` cannot pass as 'nothing is shut down'."""
    stale = {**pricing.ROUTE_TARGETS, "openai": {**pricing.ROUTE_TARGETS["openai"],
                                                  "haiku": "gpt-5-mini"}}
    monkeypatch.setattr(pricing, "ROUTE_TARGETS", stale)
    flagged = dict(C.route_target_lifecycle())
    assert flagged.get("gpt-5-mini") == C.STATUS_SHUT_DOWN, flagged


def test_every_fingerprint_id_is_openai_family():
    assert len(C.FINGERPRINTS) >= 28
    for mid in C.FINGERPRINTS:
        if mid != "codex-mini-latest":       # pricing.detect_family() has no pattern for it
            assert pricing.detect_family(mid) == "openai", mid


def test_catalog_gaps_are_exactly_the_codex_ids():
    gaps = C.catalog_gaps()
    assert gaps, "catalog_gaps() returned nothing"
    # gpt-5.3-codex joined the price list on 2026-12-24 (OpenAI publishes its price again).
    assert sorted(gaps) == sorted(i for i in C.FINGERPRINTS if "codex" in i and i != "gpt-5.3-codex")


def test_uncovered_reports_the_catalogue_ids_that_were_not_read():
    un = C.uncovered()
    assert len(un) >= 7, un
    assert set(un) >= {"gpt-5.4-pro", "gpt-5.2-pro", "o1", "o1-pro", "o3-pro",
                       "gpt-4.1-nano", "gpt-4o-mini"}
    assert not set(un) & set(C.FINGERPRINTS)
    catalog = [e["id"] for e in pricing.CATALOG if e["family"] == "openai"]
    assert len(catalog) >= 28 and set(catalog) <= set(C.FINGERPRINTS) | set(un)
