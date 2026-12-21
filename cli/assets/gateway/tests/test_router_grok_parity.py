"""xAI / Grok Build routing: fingerprints, effort advice, and the vendor guard around them.

Deterministic, no network. Every expectation below is either read from the vendor docs on
2026-12-20 (cited in fingerprints_grok.py) or is a property of this repo's own router, and
the test names say which. Where the owner's brief and the vendor docs disagree the docs win
and the disagreement is pinned here so it cannot silently flip back:

  * Composer 2.5 Fast is $3/$15 -- 6x standard $0.50/$2.50 -- not "double".
  * grok-4.5 treats a requested `xhigh` as `high`.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import httpx  # noqa: E402
import pytest  # noqa: E402

import fingerprints_grok as G  # noqa: E402
import pricing  # noqa: E402
import router as R  # noqa: E402
from router import RouterConfig, decide  # noqa: E402

HARD = "Diagnose this deadlock between two locks and prove the fix is correct."
QUIET = "Rename this variable."


def chat(text, model="grok-4.7", **extra):
    return {"model": model, "messages": [{"role": "user", "content": text}], **extra}


def advice(model, requested=None, hard=False, quiet=False, allow_upgrade=False):
    return G.advise_effort(model, requested=requested, hard=hard, quiet=quiet,
                           allow_upgrade=allow_upgrade)


# --- one worked example per model x effort level (the fingerprint table) -------------

@pytest.mark.parametrize("model,requested,hard,expect", [
    # grok-4.7: low / medium / high / xhigh
    ("grok-4.7", "low", False, "low"),
    ("grok-4.7", "medium", False, "medium"),
    ("grok-4.7", "high", False, "high"),
    ("grok-4.7", "xhigh", True, "xhigh"),
    # grok-4.6: the same four levels
    ("grok-4.6", "low", False, "low"),
    ("grok-4.6", "medium", False, "medium"),
    ("grok-4.6", "high", False, "high"),
    ("grok-4.6", "xhigh", True, "xhigh"),
    # grok-4.5: three levels, and xhigh is resolved to the high the vendor runs
    ("grok-4.5", "low", False, "low"),
    ("grok-4.5", "medium", False, "medium"),
    ("grok-4.5", "high", False, "high"),
    ("grok-4.5", "xhigh", True, "high"),
])
def test_each_model_effort_combination(model, requested, hard, expect):
    assert advice(model, requested=requested, hard=hard).effort == expect


def test_composer_has_no_effort_knob():
    a = advice("composer-2.5", requested="high", hard=True, quiet=False)
    assert a.effort is None and "no effort knob" in a.reason


# --- the rules -------------------------------------------------------------------------

def test_default_is_high_when_the_caller_names_nothing():
    assert advice("grok-4.7").effort == "high"


def test_a_quiet_request_with_no_effort_is_advised_medium():
    a = advice("grok-4.7", quiet=True)
    assert a.effort == "medium" and "no escalation or moderate signal" in a.reason


def test_xhigh_without_a_hard_signal_is_advised_down_to_high():
    a = advice("grok-4.7", requested="xhigh", hard=False)
    assert a.effort == "high" and "no auto-escalate signal" in a.reason


def test_xhigh_on_a_proof_class_request_stays():
    assert advice("grok-4.7", requested="xhigh", hard=True).effort == "xhigh"


def test_a_hard_request_is_not_raised_to_xhigh_under_the_default_consent_rule():
    assert advice("grok-4.7", hard=True).effort == "high"


def test_a_hard_request_is_raised_to_xhigh_only_when_upgrades_are_allowed():
    assert advice("grok-4.7", hard=True, allow_upgrade=True).effort == "xhigh"
    # grok-4.5 has no xhigh to raise to
    assert advice("grok-4.5", hard=True, allow_upgrade=True).effort == "high"


def test_low_is_never_chosen_by_the_router_only_by_the_caller():
    """Exhaustive over every input the rules branch on: with no requested effort, no model
    and no signal combination may yield 'low'. VulcanBench (owner's, grok-4.7, 23 tasks):
    low spent 4.76M tokens/task vs 2.85M at high -- lowering effort costs money."""
    for model in ("grok-4.7", "grok-4.6", "grok-4.5"):
        for hard in (False, True):
            for quiet in (False, True):
                for up in (False, True):
                    e = advice(model, hard=hard, quiet=quiet and not hard, allow_upgrade=up).effort
                    assert e != "low", (model, hard, quiet, up)
    assert advice("grok-4.7", requested="low").effort == "low"


def test_an_unrecognised_requested_effort_is_left_alone():
    # "none" is documented for grok-4.3 only; on 4.7 it is a 400, and not ours to rewrite.
    a = advice("grok-4.7", requested="none")
    assert a.effort is None and "left alone" in a.reason


@pytest.mark.parametrize("model", ["grok-build-0.1", "grok-4.7-build", "grok-4.7-mini",
                                   "grok-5", "totally-made-up", "", None])
def test_no_fingerprint_means_no_claim(model):
    """`grok-4.7-build` / `-mini` are different SKUs (see the adapter fixtures); only an
    exact id earns a fingerprint, so they must not inherit the flagship's effort table."""
    assert G.fingerprint_for(model) is None
    assert advice(model, quiet=True).effort is None


def test_vendor_alias_and_prefix_resolve_to_the_same_fingerprint():
    assert G.fingerprint_for("grok-4.7-latest") is G.fingerprint_for("grok-4.7")
    assert G.fingerprint_for("x-ai/grok-4.7") is G.fingerprint_for("grok-4.7")


# --- vendor guard + catalogue (the pieces the spec's section 4 and 5 depend on) ------------

def xai_map(**over):
    m = dict(pricing.ROUTE_TARGETS["xai"])
    m.update(over)
    return m


def test_cross_vendor_request_for_grok_against_the_anthropic_map_passes_through():
    d = decide(chat("hi", model="grok-4.7"), RouterConfig(),
               models=dict(pricing.ROUTE_TARGETS["anthropic"]))
    assert d.tier is None and d.model == "grok-4.7"
    assert "cross-vendor substitution refused" in d.reason


def test_composer_in_an_xai_map_does_not_switch_the_vendor_guard_off():
    """`detect_family('composer-2.5')` used to be None, which made `_map_family` return
    None for the whole map and silently disabled the guard for every request on it."""
    m = xai_map(haiku="composer-2.5")
    assert pricing.detect_family("composer-2.5") == "xai"
    assert R._map_family(m) == "xai"
    d = decide(chat("hi", model="claude-opus-5"), RouterConfig(), models=m)
    assert d.tier is None and d.model == "claude-opus-5"
    assert "cross-vendor substitution refused" in d.reason


def test_composer_is_vetoed_from_a_downgrade_on_a_hard_signal():
    """A caller who NAMES composer-2.5 with a concurrency/proof question: the auto-escalate
    classification arms the quality floor, nothing configured is both cheaper and at/above
    it, so the caller's own model is kept untouched."""
    d = decide(chat(HARD, model="composer-2.5"), RouterConfig(), models=xai_map())
    assert d.tier is None and d.model == "composer-2.5"
    assert "'opus' quality floor" in d.reason


def test_composer_is_catalogued_priced_and_not_routed_to():
    e = pricing.resolve_model("composer-2.5")
    assert e is not None and e["family"] == "xai" and e["routingEligible"] is False
    assert pricing.cost_of_model("composer-2.5", in_tok=1e6, out_tok=1e6) == pytest.approx(3.0)
    # The vendor page says Fast is $3/$15, i.e. 6x -- NOT the "doubles" in the brief.
    fast = pricing.cost_of_model("composer-2.5", in_tok=1e6, out_tok=1e6, speed="fast")
    assert fast == pytest.approx(18.0)
    for tier in ("haiku", "sonnet", "opus"):
        assert "composer-2.5" not in pricing.route_candidates_for("xai", tier)


def test_every_fingerprinted_model_is_priced_except_the_ones_named():
    """grok-4.7 lands with the catalogue refresh on wt/catalog-refresh, not here. Report it
    instead of passing silently, and fail on any OTHER gap."""
    gaps = set(G.catalog_gaps())
    if "grok-4.7" in gaps:
        pytest.skip("grok-4.7 not in this catalogue yet (lands with the 2026-12-15 refresh)")
    assert gaps == set()


# --- the injection guards, on the real function -------------------------------------------

def inject(body, **kw):
    kw.setdefault("served_model", "grok-4.7")
    kw.setdefault("tier", "haiku")
    kw.setdefault("enabled", True)
    return G.inject_effort(body, cfg=RouterConfig(), **kw)


def test_injection_writes_medium_for_a_quiet_request_and_does_not_mutate_the_input():
    b = chat(QUIET)
    out, adv, applied = inject(b)
    assert applied and out["reasoning_effort"] == "medium" and adv.effort == "medium"
    assert "reasoning_effort" not in b          # the caller's dict is untouched


def test_injection_is_off_by_default_in_the_sense_that_enabled_is_required():
    out, _, applied = inject(chat(QUIET), enabled=False)
    assert not applied and "reasoning_effort" not in out


# "high" on a QUIET request is the sharp case: advice would be "medium", differs from both the
# caller's value and the vendor default, so only the explicit-effort guard stands in the way.
@pytest.mark.parametrize("extra", [{"reasoning_effort": "high"},
                                   {"reasoning": {"effort": "low"}},
                                   {"reasoning": {"summary": "auto"}}])
def test_an_effort_the_caller_wrote_is_never_overwritten(extra):
    b = chat(QUIET, **extra)
    out, _, applied = inject(b)
    assert not applied and out == b


def test_a_passthrough_is_never_touched():
    out, _, applied = inject(chat(QUIET), tier=None)
    assert not applied and "reasoning_effort" not in out


def test_the_served_model_decides_not_the_requested_one():
    # Caller named grok-4.7, router serves grok-build-0.1: no fingerprint, no claim.
    out, adv, applied = inject(chat(QUIET, model="grok-4.7"), served_model="grok-build-0.1")
    assert not applied and adv.effort is None
    out, _, applied = inject(chat(QUIET), served_model="composer-2.5")
    assert not applied


def test_writing_the_vendor_default_is_skipped_as_a_no_op():
    out, adv, applied = inject(chat(HARD))      # hard -> high == the vendor default
    assert adv.effort == "high" and not applied and "reasoning_effort" not in out


# --- the wiring in app.py: measured before injected, header only when applied -----------------

@pytest.fixture()
def xai_gateway(monkeypatch):
    import app as app_module
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        import json
        seen["body"] = json.loads(request.content.decode())
        return httpx.Response(200, json={"id": "c1", "object": "chat.completion",
                                         "choices": [], "model": seen["body"].get("model"),
                                         "usage": {"prompt_tokens": 1, "completion_tokens": 1}})

    monkeypatch.setattr(app_module, "_client",
                        httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(app_module, "OPENAI_COMPAT_FAMILY", "xai")
    # Operator pins grok-4.7 into every tier: the only configuration where a fingerprinted
    # model is the SERVED model for a quiet request (see the note in the docs).
    pins = {"haiku": "grok-4.7", "sonnet": "grok-4.7", "opus": "grok-4.7"}
    monkeypatch.setattr(app_module, "OPENAI_MODELS", pins)
    monkeypatch.setattr(app_module, "OPENAI_PINNED", set(pins))
    from fastapi.testclient import TestClient
    return app_module, TestClient(app_module.app), seen


def test_app_injects_only_when_the_operator_opted_in(xai_gateway, monkeypatch):
    app_module, client, seen = xai_gateway
    monkeypatch.setattr(app_module, "GROK_EFFORT_ROUTING", False)
    r = client.post("/v1/chat/completions", json=chat(QUIET))
    assert r.status_code == 200 and "reasoning_effort" not in seen["body"]
    assert "x-router-effort" not in r.headers

    monkeypatch.setattr(app_module, "GROK_EFFORT_ROUTING", True)
    r = client.post("/v1/chat/completions", json=chat(QUIET))
    assert seen["body"]["reasoning_effort"] == "medium"
    assert r.headers["x-router-effort"] == "medium"


def test_app_leaves_the_callers_effort_alone_and_records_what_they_asked(xai_gateway, monkeypatch):
    app_module, client, seen = xai_gateway
    monkeypatch.setattr(app_module, "GROK_EFFORT_ROUTING", True)
    r = client.post("/v1/chat/completions", json=chat(QUIET, reasoning_effort="xhigh"))
    assert seen["body"]["reasoning_effort"] == "xhigh"
    assert "x-router-effort" not in r.headers


# --- the wire name, as observed against the real API --------------------------------------------

def test_wire_field_is_the_name_xai_accepted_live():
    """2026-12-20, grok-4.7, /v1/chat/completions on api.grok.com AND api.x.ai:
    reasoning_effort="low" -> HTTP 200 with reasoning tokens reported;
    reasoning_effort="bogus" -> HTTP 400 {"error": "Invalid reasoning effort."}.
    The 400 is what makes this a confirmation: a field the server ignored would be 200."""
    assert G.WIRE_FIELD == "reasoning_effort"


def test_the_measurement_path_reads_the_field_the_injection_path_writes():
    """`requested_effort` is recorded by app._extract_effort. If it did not read what
    inject_effort writes, an injected value would be invisible to the ledger (or, worse,
    the two would drift apart the day one of them is renamed)."""
    import app as app_module
    out, _, applied = inject(chat(QUIET))
    assert applied
    assert app_module._extract_effort(out) == out[G.WIRE_FIELD] == "medium"
