"""app.py wiring for the Qwen route: `OPENAI_COMPAT_FAMILY=qwen` -> `decide_qwen`.

No network: the upstream is an httpx MockTransport. Run:
`pytest cli/assets/gateway/tests/test_app_qwen_wiring.py`.

WHAT THESE TESTS DO AND DO NOT PROVE. They drive the real `/v1/chat/completions` handler and
pin what the gateway sends upstream and what it records. They do NOT prove any Qwen host
accepts the model ids `decide_qwen` emits (they come from the task spec and are unverified;
`ROUTER_QWEN_MODEL_MAP` exists because hosts spell them differently), and they make no claim
about savings: Qwen is unpriced in the catalog, so the ledger makes no dollar claim for it.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import httpx  # noqa: E402
import pytest  # noqa: E402

import router as R  # noqa: E402

CLASSIFY = "Classify each of these support tickets as bug, feature or question."
IMPLEMENT = "Implement pagination for the endpoint and write tests."


def chat(text, model="qwen4-max", **extra):
    b = {"model": model, "messages": [{"role": "user", "content": text}]}
    b.update(extra)
    return b


@pytest.fixture()
def qwen_gateway(monkeypatch):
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
    monkeypatch.setattr(app_module, "OPENAI_COMPAT_FAMILY", "qwen")
    monkeypatch.setattr(app_module, "QWEN_MODEL_MAP", {})
    monkeypatch.setattr(app_module.METRICS, "record", lambda **kw: recorded.append(kw))
    return app_module, TestClient(app_module.app), seen, recorded


def post(client, body, **headers):
    return client.post("/v1/chat/completions", content=json.dumps(body),
                       headers={"content-type": "application/json", **headers})


# --- routing: what the gateway sends upstream ---------------------------------------------

def test_a_classification_request_naming_qwen4_max_is_served_flash(qwen_gateway):
    _, client, seen, _ = qwen_gateway
    r = post(client, chat(CLASSIFY, "qwen4-max"))
    assert r.status_code == 200
    assert seen["body"]["model"] == "qwen3.8-flash"
    assert r.headers["x-router-model"] == "qwen3.8-flash"
    assert r.headers["x-router-tier"] == "haiku"
    assert r.headers["x-router-original-model"] == "qwen4-max"


def test_an_implementation_request_naming_0902_is_served_qwen4_max(qwen_gateway):
    _, client, seen, _ = qwen_gateway
    r = post(client, chat(IMPLEMENT, "qwen3.8-max-0902"))
    assert seen["body"]["model"] == "qwen4-max"
    assert r.headers["x-router-tier"] == "sonnet"
    assert "never selected" in r.headers["x-router-reason"]


def test_the_upgrade_ceiling_holds_through_the_gateway(qwen_gateway):
    _, client, seen, _ = qwen_gateway
    post(client, chat(IMPLEMENT, "qwen3.8-flash"))
    assert seen["body"]["model"] == "qwen3.8-flash"        # never routed up unasked


def test_an_open_weight_model_the_caller_named_is_kept(qwen_gateway):
    _, client, seen, _ = qwen_gateway
    post(client, chat(IMPLEMENT, "qwen3.8-27b"))
    assert seen["body"]["model"] == "qwen3.8-27b"


# --- passthrough: the caller's own model is kept ------------------------------------------

@pytest.mark.parametrize("model", ["claude-opus-5", "qwen9-ultra", "some-random-model"])
def test_a_passthrough_keeps_the_callers_own_request(qwen_gateway, model):
    _, client, seen, recorded = qwen_gateway
    body = chat(IMPLEMENT, model)
    r = post(client, body)
    assert seen["body"] == body            # the caller's own model, nothing else touched
    assert r.headers["x-router-tier"] == "passthrough"
    assert recorded and recorded[0]["tier"] == "passthrough" and recorded[0]["model"] == model


def test_the_bypass_header_still_skips_routing_entirely(qwen_gateway):
    _, client, seen, _ = qwen_gateway
    raw = json.dumps(chat(CLASSIFY, "qwen4-max"))
    client.post("/v1/chat/completions", content=raw,
                headers={"content-type": "application/json", "x-router-bypass": "1"})
    assert seen["raw"] == raw.encode()


# --- effort: emitted by the router, never written into the request ------------------------

def test_no_effort_field_is_added_to_the_request(qwen_gateway):
    _, client, seen, _ = qwen_gateway
    post(client, chat(IMPLEMENT, "qwen4-max"))
    assert not ({"reasoning_effort", "reasoning", "thinking"} & set(seen["body"]))


def test_the_callers_own_effort_is_left_alone_and_recorded_as_theirs(qwen_gateway):
    _, client, seen, recorded = qwen_gateway
    post(client, chat(IMPLEMENT, "qwen4-max", reasoning_effort="low"))
    assert seen["body"]["reasoning_effort"] == "low"
    assert recorded[0]["requested_effort"] == "low"


def test_only_the_model_field_differs_from_what_the_caller_sent(qwen_gateway):
    _, client, seen, _ = qwen_gateway
    body = chat(CLASSIFY, "qwen4-max", temperature=0.2, stream=False)
    post(client, body)
    sent = dict(seen["body"])
    assert sent.pop("model") == "qwen3.8-flash"
    expected = dict(body)
    expected.pop("model")
    assert sent == expected


# --- the operator's model-id map -----------------------------------------------------------

def test_the_model_map_renames_what_goes_upstream_and_what_is_recorded(qwen_gateway, monkeypatch):
    app_module, client, seen, recorded = qwen_gateway
    monkeypatch.setattr(app_module, "QWEN_MODEL_MAP", {"qwen3.8-flash": "qwen/qwen3.8-flash"})
    r = post(client, chat(CLASSIFY, "qwen4-max"))
    assert seen["body"]["model"] == "qwen/qwen3.8-flash"
    assert r.headers["x-router-model"] == "qwen/qwen3.8-flash"
    assert recorded[0]["model"] == "qwen/qwen3.8-flash" and recorded[0]["tier"] == "haiku"
    assert recorded[0]["original_model"] == "qwen4-max"


def test_the_model_map_does_not_touch_a_passthrough(qwen_gateway, monkeypatch):
    """A passthrough keeps the caller's id even when it is a key of the map: the map renames
    what the router CHOSE, not what the caller asked to keep."""
    app_module, client, seen, _ = qwen_gateway
    monkeypatch.setattr(app_module, "QWEN_MODEL_MAP", {"qwen4-max": "renamed"})
    keep = R.QwenRoute(R.Decision(tier=None, model="qwen4-max", reason="kept", vendor="qwen"))
    monkeypatch.setattr(app_module, "decide_qwen", lambda body, cfg: keep)
    post(client, chat(IMPLEMENT, "qwen4-max"))
    assert seen["body"]["model"] == "qwen4-max"


@pytest.mark.parametrize("value,expect_map,expect_warn", [
    ("", {}, 0),
    ('{"qwen3.8-flash": "qwen/qwen3.8-flash"}', {"qwen3.8-flash": "qwen/qwen3.8-flash"}, 0),
    ("not json", {}, 1),
    ('["a"]', {}, 1),
    ('{"gpt-5": "x"}', {}, 1),                          # not an id the router can emit
    ('{"qwen3.8-flash": 7}', {}, 1),                    # value must be a string
    ('{"qwen3.8-flash": "  "}', {}, 1),
    ('{"qwen3.8-flash": "ok\\n\\u0000bad"}', {"qwen3.8-flash": "okbad"}, 0),   # sanitised
])
def test_the_model_map_env_is_parsed_defensively(value, expect_map, expect_warn):
    import app as app_module
    got, warns = app_module._qwen_model_map_from_env({"ROUTER_QWEN_MODEL_MAP": value})
    assert got == expect_map and len(warns) == expect_warn


# --- refusal and gating ----------------------------------------------------------------------

def test_a_refused_route_is_never_forwarded(qwen_gateway, monkeypatch):
    app_module, client, seen, _ = qwen_gateway
    refused = R.QwenRoute(R.Decision(tier=None, model="qwen4-max",
                                     reason="qwen4-max is excluded from the Coding Plan",
                                     vendor="qwen"), route="coding-plan", refused=True)
    monkeypatch.setattr(app_module, "decide_qwen", lambda body, cfg: refused)
    r = post(client, chat(IMPLEMENT, "qwen4-max"))
    assert r.status_code == 403 and seen["calls"] == 0
    err = r.json()["error"]
    assert err["type"] == "cheaper_route_refused" and "excluded" in err["message"]


def test_other_families_never_reach_decide_qwen(qwen_gateway, monkeypatch):
    app_module, client, seen, _ = qwen_gateway
    monkeypatch.setattr(app_module, "OPENAI_COMPAT_FAMILY", "openai")

    def boom(*a, **k):
        raise AssertionError("decide_qwen must not run on a non-Qwen gateway")
    monkeypatch.setattr(app_module, "decide_qwen", boom)
    r = post(client, chat(IMPLEMENT, "gpt-5.6-sol"))
    assert r.status_code == 200 and seen["calls"] == 1


def test_qwen_is_an_accepted_explicit_family_and_a_typo_still_fails_loudly(monkeypatch):
    import app as app_module
    monkeypatch.setenv("OPENAI_COMPAT_FAMILY", "qwen")
    assert app_module._compatible_family() == "qwen"
    monkeypatch.setenv("OPENAI_COMPAT_FAMILY", "moonshot")      # Kimi's family is not clobbered
    assert app_module._compatible_family() == "moonshot"
    monkeypatch.setenv("OPENAI_COMPAT_FAMILY", "qwen9")
    with pytest.raises(ValueError) as e:
        app_module._compatible_family()
    assert "qwen" in str(e.value)


def test_qwen_is_never_inferred_from_the_upstream_url(monkeypatch):
    """Qwen has many hosts; guessing the family from a URL would route unrelated traffic."""
    import app as app_module
    monkeypatch.delenv("OPENAI_COMPAT_FAMILY", raising=False)
    for url in ("https://dashscope.aliyuncs.com/compatible-mode", "https://openrouter.ai/api"):
        monkeypatch.setattr(app_module, "OPENAI_UPSTREAM", url)
        assert app_module._compatible_family() == "openai"
    monkeypatch.setattr(app_module, "OPENAI_UPSTREAM", "https://api.moonshot.ai")
    assert app_module._compatible_family() == "moonshot"        # Kimi's inference is unchanged


def test_tier_pins_are_refused_on_the_qwen_route_and_only_there():
    """`decide_qwen` chooses its own models, so a pin would be silently ignored."""
    import app as app_module
    app_module._refuse_qwen_pins(False, {"haiku"})      # any other route: untouched
    app_module._refuse_qwen_pins(True, set())           # qwen with no pins: fine
    with pytest.raises(ValueError) as e:
        app_module._refuse_qwen_pins(True, {"haiku"})
    assert "ROUTER_QWEN_MODEL_MAP" in str(e.value)
