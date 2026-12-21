"""Serving Kimi (Moonshot) as an upstream: option C of docs/model-catalog/2026-12-20-kimi-upstream-design.md.

PART OF A PATCH, not of the Kimi branch. `chat_completions` is a caller of the router decide
path, which the thread alignment board gives to one owner (hard rule 1); these tests only pass
with docs/model-catalog/2026-12-20-kimi-upstream-app.patch applied, which is why they live in
the patch and not in the tree.

Every test replaces `app._client` with an httpx MockTransport that records what a real upstream
would have received. WHAT IS PROVEN: routing, the 410, credential pass-through, and that
`decide` is never reached on this route. WHAT IS NOT: that api.moonshot.ai accepts the request
(the wire format, `Authorization: Bearer`, and region are the owner's unverified assumptions).
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import httpx  # noqa: E402
import pytest  # noqa: E402

import fingerprints_kimi as K  # noqa: E402
from test_router_kimi_parity import LISTED_K2, UNLISTED_K2  # noqa: E402

CALLER_BEARER = "Bearer sk-moonshot-callers-own-key"
QUIET = "Turn these bullet points into a short paragraph."


def chat(model=None, text=QUIET, **kw):
    body = {"messages": [{"role": "user", "content": text}], "max_tokens": 16, **kw}
    if model is not None:
        body["model"] = model
    return body


@pytest.fixture()
def kimi_gateway(monkeypatch):
    import app as app_module
    seen = {"calls": []}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["calls"].append({"url": str(request.url),
                              "headers": {k.lower(): v for k, v in request.headers.items()},
                              "body": json.loads(request.content.decode() or "{}")})
        model = seen["calls"][-1]["body"].get("model")
        return httpx.Response(200, json={"id": "c1", "object": "chat.completion",
                                         "choices": [], "model": model,
                                         "usage": {"prompt_tokens": 1, "completion_tokens": 1}})

    monkeypatch.setattr(app_module, "_client",
                        httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(app_module, "OPENAI_COMPAT_FAMILY", "moonshot")
    monkeypatch.setattr(app_module, "OPENAI_UPSTREAM", "https://api.moonshot.ai")
    monkeypatch.setattr(app_module, "OPENAI_CHAT_URL", "https://api.moonshot.ai/v1/chat/completions")
    monkeypatch.setattr(app_module, "OPENAI_MODELS", {})
    monkeypatch.setattr(app_module, "OPENAI_PINNED", set())

    def never(*a, **k):                       # the route must not reach the tiered router
        raise AssertionError("decide() was called on the moonshot route")

    monkeypatch.setattr(app_module, "decide", never)
    from fastapi.testclient import TestClient
    return app_module, TestClient(app_module.app), seen


def post(client, body, **headers):
    return client.post("/v1/chat/completions",
                       headers={"authorization": CALLER_BEARER, **headers}, json=body)


# --- the family switch ------------------------------------------------------------------------

@pytest.mark.parametrize("upstream,family", [
    ("https://api.moonshot.ai", "moonshot"), ("https://api.moonshot.cn", "moonshot"),
    ("https://api.x.ai", "xai"), ("https://api.mistral.ai", "mistral"),
    ("https://api.deepseek.com", "deepseek"), ("https://api.openai.com", "openai"),
])
def test_the_family_is_detected_from_the_upstream_origin(monkeypatch, upstream, family):
    import app as app_module
    monkeypatch.delenv("OPENAI_COMPAT_FAMILY", raising=False)
    monkeypatch.setattr(app_module, "OPENAI_UPSTREAM", upstream)
    assert app_module._compatible_family() == family


def test_moonshot_is_accepted_explicitly_and_an_unknown_family_still_raises(monkeypatch):
    import app as app_module
    monkeypatch.setenv("OPENAI_COMPAT_FAMILY", "Moonshot")
    assert app_module._compatible_family() == "moonshot"
    monkeypatch.setenv("OPENAI_COMPAT_FAMILY", "kimi")
    with pytest.raises(ValueError, match="moonshot"):
        app_module._compatible_family()


def test_tier_pins_are_refused_on_the_moonshot_route_and_only_there():
    import app as app_module
    with pytest.raises(ValueError, match="do not apply to the moonshot route"):
        app_module._refuse_moonshot_pins(True, {"haiku"})
    app_module._refuse_moonshot_pins(True, set())          # nothing pinned: fine
    app_module._refuse_moonshot_pins(False, {"haiku"})     # other routes keep their pins


# --- what reaches Moonshot ----------------------------------------------------------------------

def test_a_nameless_request_is_served_k3_1_pro_and_never_reaches_decide(kimi_gateway):
    _, client, seen = kimi_gateway
    r = post(client, chat())
    assert r.status_code == 200
    call = seen["calls"][0]
    assert call["url"] == "https://api.moonshot.ai/v1/chat/completions"
    assert call["body"]["model"] == "kimi-k3.1-pro"
    assert r.headers["x-router-tier"] == "sonnet"            # the catalogue price class, not a haiku claim
    assert r.headers["x-router-model"] == "kimi-k3.1-pro"


def test_the_callers_own_key_is_forwarded_and_the_gateway_adds_none(kimi_gateway):
    _, client, seen = kimi_gateway
    post(client, chat("kimi-k3.1-pro"))
    assert seen["calls"][0]["headers"]["authorization"] == CALLER_BEARER


def test_k3_named_with_no_trigger_is_moved_down_to_k3_1_pro(kimi_gateway):
    _, client, seen = kimi_gateway
    r = post(client, chat("kimi-k3"))
    assert seen["calls"][0]["body"]["model"] == "kimi-k3.1-pro"
    assert r.headers["x-router-original-model"] == "kimi-k3"


def test_k3_1_pro_named_with_max_effort_stays_because_upgrades_are_off(kimi_gateway):
    _, client, seen = kimi_gateway
    r = post(client, chat("kimi-k3.1-pro", reasoning_effort="max"))
    assert seen["calls"][0]["body"]["model"] == "kimi-k3.1-pro"
    assert r.headers["x-router-tier"] == "sonnet"


@pytest.mark.parametrize("model", ["gpt-5.6-sol", "claude-opus-5", "grok-4.3"])
def test_another_vendors_model_is_a_passthrough_never_a_kimi_model(kimi_gateway, model):
    _, client, seen = kimi_gateway
    r = post(client, chat(model))
    assert seen["calls"][0]["body"]["model"] == model
    assert r.headers["x-router-tier"] == "passthrough"


def test_an_unknown_kimi_sku_is_a_passthrough_with_the_callers_id(kimi_gateway):
    _, client, seen = kimi_gateway
    r = post(client, chat("kimi-k3.1-pro-highspeed"))
    assert seen["calls"][0]["body"]["model"] == "kimi-k3.1-pro-highspeed"
    assert r.headers["x-router-tier"] == "passthrough"


def test_no_effort_is_written_into_the_request(kimi_gateway):
    _, client, seen = kimi_gateway
    post(client, chat("kimi-k3.1-pro"))
    assert "reasoning_effort" not in seen["calls"][0]["body"]


# --- the K2 hard block ---------------------------------------------------------------------------

@pytest.mark.parametrize("model", LISTED_K2 + UNLISTED_K2)
def test_every_k2_id_is_a_clean_410_and_never_forwarded(kimi_gateway, model):
    _, client, seen = kimi_gateway
    r = post(client, chat(model))
    assert r.status_code == 410
    err = r.json()["error"]
    assert err["type"] == "model_retired" and err["successor"] == "kimi-k3.1-pro"
    assert err["message"] and err["model"] == model
    assert seen["calls"] == []                       # the upstream was never called
    assert not any(h.startswith("x-router-") for h in r.headers)


def _rows(app_module, model):
    """Every decisions row whose requested model is `model`: (tier, model, status, in_tokens)."""
    from contextlib import closing
    with closing(app_module.METRICS._conn()) as c:
        return c.execute("SELECT tier, model, status, in_tokens FROM decisions "
                         "WHERE original_model = ?", (model,)).fetchall()


def test_a_410_is_counted_as_one_unpriced_row_per_refusal(kimi_gateway):
    app_module, client, seen = kimi_gateway
    model = "kimi-k2-count-me"
    assert _rows(app_module, model) == []
    assert post(client, chat(model)).status_code == 410
    assert _rows(app_module, model) == [("passthrough", model, 410, None)]
    post(client, chat(model))
    assert len(_rows(app_module, model)) == 2          # not deduplicated: each refusal is one
    assert seen["calls"] == []


def test_a_410_row_never_reaches_a_dollar_figure(kimi_gateway):
    import metrics
    app_module, client, _ = kimi_gateway
    assert metrics.row_is_priceable(410, "") == (False, "non_2xx")
    before = app_module.METRICS.summary()
    post(client, chat("kimi-k2-no-dollars"))
    after = app_module.METRICS.summary()
    assert isinstance(before.get("dollars"), dict) and before["dollars"]   # non-empty: not vacuous
    assert after["dollars"] == before["dollars"]


def test_a_metrics_failure_cannot_turn_the_410_into_a_500(kimi_gateway, monkeypatch):
    app_module, client, _ = kimi_gateway

    def boom(**kw):
        raise RuntimeError("metrics store unavailable")

    monkeypatch.setattr(app_module.METRICS, "record", boom)
    r = post(client, chat("kimi-k2.7-code"))
    assert r.status_code == 410 and r.json()["error"]["type"] == "model_retired"


def test_a_bypassed_k2_request_is_not_counted_as_a_refusal(kimi_gateway):
    app_module, client, _ = kimi_gateway
    model = "kimi-k2-bypass-uncounted"
    post(client, chat(model), **{"x-router-bypass": "true"})
    assert [r for r in _rows(app_module, model) if r[2] == 410] == []


def test_the_bypass_header_still_forwards_a_k2_request_untouched(kimi_gateway):
    _, client, seen = kimi_gateway
    r = post(client, chat("kimi-k2.7-code"), **{"x-router-bypass": "true"})
    assert r.status_code == 200
    assert seen["calls"][0]["body"]["model"] == "kimi-k2.7-code"


# --- /healthz and the other routes -----------------------------------------------------------------

def test_healthz_reports_moonshot_as_routable_with_an_empty_map(kimi_gateway):
    _, client, _ = kimi_gateway
    h = client.get("/healthz").json()
    assert h["openai_compat_family"] == "moonshot"
    assert "moonshot" in h["routable_families"]
    assert h["openai_models"] == {}


def test_the_other_compat_routes_still_go_through_decide(monkeypatch):
    import app as app_module

    def handler(request):
        return httpx.Response(200, json={"id": "c", "choices": [], "usage": {}})

    monkeypatch.setattr(app_module, "_client",
                        httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(app_module, "OPENAI_COMPAT_FAMILY", "openai")
    from fastapi.testclient import TestClient
    r = TestClient(app_module.app).post(
        "/v1/chat/completions", headers={"authorization": "Bearer t"},
        json=chat("gpt-4o", "whats 2+2"))
    assert r.status_code == 200 and r.headers["x-router-tier"] == "haiku"
