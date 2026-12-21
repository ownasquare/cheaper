"""app.py wiring for the Gemini route: `OPENAI_COMPAT_FAMILY=google` -> `decide_gemini`.

No network: the upstream is an httpx MockTransport. Run:
`pytest cli/assets/gateway/tests/test_app_gemini_wiring.py`.

WHAT THESE TESTS DO AND DO NOT PROVE. They drive the real `/v1/chat/completions` handler and
pin what the gateway sends upstream and what it records. They do NOT prove any Google host
accepts the model ids `decide_gemini` emits (the Gemini 4 ids are the owner's spec figures,
unverified; `ROUTER_GEMINI_MODEL_MAP` exists because hosts spell them differently), that
`xhigh` exists on the OpenAI-compatible endpoint (effort is never written into the request),
or anything about real savings.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import httpx  # noqa: E402
import pytest  # noqa: E402

import fingerprints_gemini as G  # noqa: E402

TRIVIAL = "hi"
IMPLEMENT = "Implement pagination for the endpoint and write tests."
HARD = "Find the race condition in this worker and prove that the fix is correct."


def chat(text, model=G.NEON, **extra):
    b = {"model": model, "messages": [{"role": "user", "content": text}]}
    b.update(extra)
    return b


@pytest.fixture()
def gemini_gateway(monkeypatch):
    import app as app_module
    from fastapi.testclient import TestClient
    seen = {"calls": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["calls"] += 1
        seen["raw"] = request.content
        seen["body"] = json.loads(request.content.decode())
        return httpx.Response(200, json={
            "id": "c1", "object": "chat.completion", "choices": [],
            "model": seen["body"].get("model"),
            "usage": {"prompt_tokens": 3, "completion_tokens": 2}})

    recorded = []
    monkeypatch.setattr(app_module, "_client",
                        httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(app_module, "OPENAI_COMPAT_FAMILY", "google")
    monkeypatch.setattr(app_module, "GEMINI_MODEL_MAP", {})
    monkeypatch.setattr(app_module, "GEMINI_CTX",
                        G.GeminiContext(state=G.AccountState(), at="2026-12-21"))
    monkeypatch.setattr(app_module.METRICS, "record", lambda **kw: recorded.append(kw))
    return app_module, TestClient(app_module.app), seen, recorded


def post(client, body, **headers):
    return client.post("/v1/chat/completions", content=json.dumps(body),
                       headers={"content-type": "application/json", **headers})


# --- routing: what the gateway sends upstream ---------------------------------------------

def test_a_trivial_request_naming_neon_is_served_hydrogen(gemini_gateway):
    _, client, seen, recorded = gemini_gateway
    r = post(client, chat(TRIVIAL, G.NEON))
    assert r.status_code == 200
    assert seen["body"]["model"] == G.HYDROGEN
    assert r.headers["x-router-model"] == G.HYDROGEN
    assert r.headers["x-router-tier"] == "sonnet"
    assert r.headers["x-router-original-model"] == G.NEON
    assert recorded[0]["model"] == G.HYDROGEN and recorded[0]["original_model"] == G.NEON


def test_a_hard_request_naming_neon_keeps_neon(gemini_gateway):
    _, client, seen, _ = gemini_gateway
    r = post(client, chat(HARD, G.NEON))
    assert seen["body"]["model"] == G.NEON
    assert r.headers["x-router-tier"] == "opus"


def test_the_spend_ceiling_holds_through_the_gateway(gemini_gateway):
    """A caller who named Hydrogen is never served Neon or Carbon, however hard the question."""
    _, client, seen, _ = gemini_gateway
    r = post(client, chat(HARD, G.HYDROGEN))
    assert seen["body"]["model"] == G.HYDROGEN
    assert r.headers["x-router-tier"] == "passthrough"
    assert "upgrades disabled" in r.headers["x-router-reason"]


def test_the_retired_argon_alias_resolves_and_is_recorded_as_asked(gemini_gateway):
    _, client, seen, recorded = gemini_gateway
    r = post(client, chat(TRIVIAL, G.ARGON))
    assert seen["body"]["model"] in (G.HYDROGEN, G.CARBON, G.NEON)
    assert r.headers["x-router-original-model"] == G.ARGON
    assert recorded[0]["original_model"] == G.ARGON


# --- passthrough: the caller's own model is kept ------------------------------------------

@pytest.mark.parametrize("model", ["claude-opus-5", "gpt-5.6-sol", "qwen4-max",
                                   "some-random-model"])
def test_another_vendors_or_unknown_model_is_a_passthrough_never_regemini(gemini_gateway, model):
    """THE VENDOR GUARD, through the gateway: a Claude or OpenAI request on a google-family
    gateway is forwarded untouched, never answered by a Gemini model."""
    _, client, seen, recorded = gemini_gateway
    body = chat(IMPLEMENT, model)
    r = post(client, body)
    assert seen["body"] == body            # the caller's own model, nothing else touched
    assert r.headers["x-router-tier"] == "passthrough"
    assert recorded and recorded[0]["tier"] == "passthrough" and recorded[0]["model"] == model


def test_antigravity_without_a_plan_is_a_passthrough(gemini_gateway, monkeypatch):
    app_module, client, seen, _ = gemini_gateway
    monkeypatch.setattr(app_module, "GEMINI_CTX",
                        G.GeminiContext(credential="antigravity", state=G.AccountState(),
                                        at="2026-12-21"))
    body = chat(TRIVIAL, G.NEON)
    r = post(client, body)
    assert seen["body"] == body
    assert r.headers["x-router-tier"] == "passthrough" and "no known plan" in r.headers["x-router-reason"]


def test_the_bypass_header_still_skips_routing_entirely(gemini_gateway):
    _, client, seen, _ = gemini_gateway
    raw = json.dumps(chat(TRIVIAL, G.NEON))
    client.post("/v1/chat/completions", content=raw,
                headers={"content-type": "application/json", "x-router-bypass": "1"})
    assert seen["raw"] == raw.encode()


# --- effort: emitted by the router, never written into the request ------------------------

def test_no_effort_field_is_added_to_the_request(gemini_gateway):
    _, client, seen, _ = gemini_gateway
    post(client, chat(HARD, G.NEON))        # decide_gemini advises effort 'medium' here
    assert not ({"reasoning_effort", "reasoning", "thinking", "thinking_level"} & set(seen["body"]))


def test_the_callers_own_effort_is_left_alone_and_recorded_as_theirs(gemini_gateway):
    app_module, client, seen, recorded = gemini_gateway
    body = chat(HARD, G.NEON, reasoning_effort="xhigh")
    post(client, body)
    assert seen["body"]["reasoning_effort"] == "xhigh"           # forwarded untouched
    # The ledger records what the CALLER asked for, in the gateway's own effort vocabulary
    # (the same value it records for every other family), never Cheaper's advice.
    assert recorded[0]["requested_effort"] == app_module._extract_effort(body)
    assert recorded[0]["requested_effort"] is not None


def test_only_the_model_field_differs_from_what_the_caller_sent(gemini_gateway):
    _, client, seen, _ = gemini_gateway
    body = chat(TRIVIAL, G.NEON, temperature=0.2, stream=False)
    post(client, body)
    sent = dict(seen["body"])
    assert sent.pop("model") == G.HYDROGEN
    expected = dict(body)
    expected.pop("model")
    assert sent == expected


# --- the operator's model-id map -----------------------------------------------------------

def test_the_model_map_renames_what_goes_upstream_and_what_is_recorded(gemini_gateway, monkeypatch):
    app_module, client, seen, recorded = gemini_gateway
    monkeypatch.setattr(app_module, "GEMINI_MODEL_MAP", {G.HYDROGEN: "models/hydrogen-x"})
    r = post(client, chat(TRIVIAL, G.NEON))
    assert seen["body"]["model"] == "models/hydrogen-x"
    assert r.headers["x-router-model"] == "models/hydrogen-x"
    assert recorded[0]["model"] == "models/hydrogen-x" and recorded[0]["tier"] == "sonnet"
    assert recorded[0]["original_model"] == G.NEON


def test_the_model_map_does_not_touch_a_passthrough(gemini_gateway, monkeypatch):
    """A passthrough keeps the caller's id even when it is a key of the map: the map renames
    what the router CHOSE, not what the caller asked to keep."""
    app_module, client, seen, _ = gemini_gateway
    monkeypatch.setattr(app_module, "GEMINI_MODEL_MAP", {G.HYDROGEN: "renamed"})
    post(client, chat(HARD, G.HYDROGEN))                     # a ceiling passthrough
    assert seen["body"]["model"] == G.HYDROGEN


@pytest.mark.parametrize("value,expect_map,expect_warn", [
    ("", {}, 0),
    ('{"gemini-4-neon": "models/neon"}', {"gemini-4-neon": "models/neon"}, 0),
    ('{"gemini-pro-orchestrator": "orch"}', {"gemini-pro-orchestrator": "orch"}, 0),
    ("not json", {}, 1),
    ('["a"]', {}, 1),
    ('{"gpt-5": "x"}', {}, 1),                          # not an id the router can emit
    ('{"gemini-4-neon": 7}', {}, 1),                    # value must be a string
    ('{"gemini-4-neon": "  "}', {}, 1),
    ('{"gemini-4-neon": "ok\\n\\u0000bad"}', {"gemini-4-neon": "okbad"}, 0),   # sanitised
])
def test_the_model_map_env_is_parsed_defensively(value, expect_map, expect_warn):
    import app as app_module
    got, warns = app_module._gemini_model_map_from_env({"ROUTER_GEMINI_MODEL_MAP": value})
    assert got == expect_map and len(warns) == expect_warn


# --- the deployment context from the environment -------------------------------------------

def test_the_context_defaults_to_the_api_credential_and_reads_the_environment():
    import app as app_module
    st = G.AccountState()
    d = app_module._gemini_context_from_env({}, st)
    assert (d.credential, d.plan, d.api_fallback_available) == ("api", None, False)
    assert d.state is st
    c = app_module._gemini_context_from_env({
        "ROUTER_GEMINI_CREDENTIAL": " Antigravity ", "ROUTER_GEMINI_PLAN": "PRO",
        "ROUTER_GEMINI_API_FALLBACK": "true"}, st)
    assert (c.credential, c.plan, c.api_fallback_available) == ("antigravity", "pro", True)


def test_a_mistyped_credential_or_plan_routes_nothing(gemini_gateway, monkeypatch):
    """The context is not validated at startup on purpose: decide_gemini passes the request
    through, with a reason, so a typo can never route anything."""
    import app as app_module
    _, client, seen, _ = gemini_gateway
    for env in ({"ROUTER_GEMINI_CREDENTIAL": "oauth"},
                {"ROUTER_GEMINI_CREDENTIAL": "antigravity", "ROUTER_GEMINI_PLAN": "platinum"}):
        monkeypatch.setattr(app_module, "GEMINI_CTX",
                            app_module._gemini_context_from_env(env, G.AccountState()))
        body = chat(TRIVIAL, G.NEON)
        r = post(client, body)
        assert seen["body"] == body and r.headers["x-router-tier"] == "passthrough"


# --- gating ----------------------------------------------------------------------------------

def test_other_families_never_reach_decide_gemini(gemini_gateway, monkeypatch):
    app_module, client, seen, _ = gemini_gateway
    monkeypatch.setattr(app_module, "OPENAI_COMPAT_FAMILY", "openai")

    def boom(*a, **k):
        raise AssertionError("decide_gemini must not run on a non-Google gateway")
    monkeypatch.setattr(app_module.fingerprints_gemini, "decide_gemini", boom)
    r = post(client, chat(IMPLEMENT, "gpt-5.6-sol"))
    assert r.status_code == 200 and seen["calls"] == 1


def test_google_is_an_accepted_explicit_family_and_a_typo_still_fails_loudly(monkeypatch):
    import app as app_module
    monkeypatch.setenv("OPENAI_COMPAT_FAMILY", "google")
    assert app_module._compatible_family() == "google"
    for other in ("qwen", "moonshot"):                          # the other families are not clobbered
        monkeypatch.setenv("OPENAI_COMPAT_FAMILY", other)
        assert app_module._compatible_family() == other
    monkeypatch.setenv("OPENAI_COMPAT_FAMILY", "googel")
    with pytest.raises(ValueError) as e:
        app_module._compatible_family()
    assert "google" in str(e.value)


def test_google_is_never_inferred_from_the_upstream_url(monkeypatch):
    """Gemini is reachable through more than one host; guessing the family from a URL would
    route unrelated traffic."""
    import app as app_module
    monkeypatch.delenv("OPENAI_COMPAT_FAMILY", raising=False)
    for url in ("https://generativelanguage.googleapis.com/v1beta/openai", "https://openrouter.ai/api"):
        monkeypatch.setattr(app_module, "OPENAI_UPSTREAM", url)
        assert app_module._compatible_family() == "openai"


def test_tier_pins_are_refused_on_the_google_route_and_only_there():
    """`decide_gemini` chooses its own models, so a pin would be silently ignored."""
    import app as app_module
    app_module._refuse_gemini_pins(False, {"haiku"})    # any other route: untouched
    app_module._refuse_gemini_pins(True, set())         # google with no pins: fine
    with pytest.raises(ValueError) as e:
        app_module._refuse_gemini_pins(True, {"haiku"})
    assert "ROUTER_GEMINI_MODEL_MAP" in str(e.value)
