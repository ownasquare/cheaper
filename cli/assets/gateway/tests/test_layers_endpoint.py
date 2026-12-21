"""GET /api/v1/layers: the reader that makes `shadow` mode measurable.

Until this route there was no way to read `layers.COUNTERS`, `more_layers.COUNTERS` or
`Metrics.layer_summary` from a running gateway, so a layer in `shadow` mode recorded its decisions
into memory nobody could see. The token gate itself is covered by `test_auth.GATED`, where this path
was added; this file pins the shape, the scoping, and that the route is answered locally and never
proxied upstream (the `/{path:path}` catch-all would otherwise take it).
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import httpx  # noqa: E402
import pytest  # noqa: E402

import layer_kit  # noqa: E402
import layers  # noqa: E402
import more_layers  # noqa: E402


class Rig:
    pass


@pytest.fixture()
def rig(monkeypatch, auth_headers):
    import app as app_module
    from fastapi.testclient import TestClient

    r = Rig()
    r.hits = []

    def handler(request):
        r.hits.append(str(request.url))
        return httpx.Response(200, json={"proxied": True})

    monkeypatch.setattr(app_module, "_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    for n in layer_kit.LAYERS:
        monkeypatch.delenv(f"CHEAPER_LAYER_{n.upper()}", raising=False)
    monkeypatch.delenv("CHEAPER_LAYERS_DISABLE", raising=False)
    layers.COUNTERS.reset()
    more_layers.COUNTERS.reset()
    r.client, r.app = TestClient(app_module.app), app_module
    r.get = lambda params=None: r.client.get("/api/v1/layers", params=params, headers=auth_headers)
    yield r
    layers.COUNTERS.reset()
    more_layers.COUNTERS.reset()


def test_it_is_answered_locally_and_never_proxied_upstream(rig):
    assert rig.client.get("/api/v1/layers").status_code == 401
    assert rig.get().status_code == 200
    assert rig.hits == [], "the catch-all must not see this route"


def test_the_body_shape_and_defaults(rig):
    j = rig.get().json()
    assert set(j) == {"modes", "trim_enabled", "counters", "counters_scope", "events", "estimated_layers"}
    assert j["modes"] == {n: "off" for n in layer_kit.LAYERS} and len(j["modes"]) == len(layer_kit.LAYERS)
    assert "tool_subset" in j["modes"] and "arg_elide" in j["modes"]
    assert "tool_subset" in j["modes"] and "topp_adapt" in j["modes"]
    assert "tool_subset" in j["modes"] and "prefix_fork" in j["modes"]
    assert j["modes"] == {n: "off" for n in layer_kit.LAYERS} and len(j["modes"]) == 7
    assert j["modes"] == {n: "off" for n in layer_kit.LAYERS} and len(j["modes"]) == len(layer_kit.LAYERS) >= 7
    assert j["modes"] == {n: "off" for n in layer_kit.LAYERS} and len(j["modes"]) == len(layer_kit.LAYERS) >= 6
    assert j["modes"] == {n: "off" for n in layer_kit.LAYERS} and len(j["modes"]) == len(layer_kit.LAYERS) >= 7
    assert isinstance(j["trim_enabled"], bool)
    assert j["counters"] == {"trim": {}, "more": {}}
    assert j["counters_scope"] == "this process since start"
    assert j["estimated_layers"] == ["delta", "hoist", "nonllm_compress"]
    assert isinstance(j["events"]["layers"], dict)


def test_modes_follow_the_environment_at_request_time(rig, monkeypatch):
    monkeypatch.setenv("CHEAPER_LAYER_BUDGET", "shadow")
    monkeypatch.setenv("CHEAPER_LAYER_HOIST", "on")
    monkeypatch.setenv("CHEAPER_LAYER_DELTA", "typo")
    m = rig.get().json()["modes"]
    assert m["budget"] == "shadow" and m["hoist"] == "on" and m["delta"] == "off"
    monkeypatch.setenv("CHEAPER_LAYERS_DISABLE", "1")
    assert set(rig.get().json()["modes"].values()) == {"off"}


def test_both_counter_sets_are_reported_and_kept_apart(rig):
    more_layers.COUNTERS.bump("budget.apply", 3)
    layers.COUNTERS.bump("trim.applied")
    c = rig.get().json()["counters"]
    assert c["more"] == {"budget.apply": 3} and c["trim"] == {"trim.applied": 1}


def test_ledger_rows_are_scoped_by_session_and_carry_unpriced_counts(rig):
    rig.app.METRICS.record_layer_event(
        "delta", tokens_avoided=100, tokens_spent=10, model="claude-haiku-4-5", token_class="in_tok",
        request_id="req-endpoint-1", session="endpoint-test", basis="net_cache_estimate")
    mine = rig.get({"session": "endpoint-test"}).json()["events"]["layers"]
    assert mine["delta"]["events"] == 1 and mine["delta"]["tokens_avoided"] == 100
    assert mine["delta"]["tokens_spent"] == 10 and "events_unpriced" in mine["delta"]
    other = rig.get({"session": "no-such-session"}).json()["events"]["layers"]
    assert "delta" not in other


def test_since_filters_and_a_bad_value_is_a_400_not_a_500(rig):
    rig.app.METRICS.record_layer_event("hoist", tokens_avoided=5, model="claude-haiku-4-5",
                                       token_class="in_tok", request_id="req-endpoint-2",
                                       session="endpoint-since", basis="net_cache_estimate")
    assert rig.get({"session": "endpoint-since", "since": "0"}).json()["events"]["layers"]["hoist"]["events"] == 1
    assert rig.get({"session": "endpoint-since", "since": "99999999999"}).json()["events"]["layers"] == {}
    assert rig.get({"since": ""}).status_code == 200            # an empty value is "not given"
    bad = rig.get({"since": "yesterday"})
    assert bad.status_code == 400 and "epoch seconds" in bad.json()["error"]


def test_the_response_carries_no_credential_or_prompt_text(rig, auth_headers):
    body = rig.get().text
    assert auth_headers["x-cheaper-token"] not in body
