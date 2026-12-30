"""GET/PUT /api/v1/features through the real gateway app.

What these pin: the route is answered locally (never proxied by the catch-all), token-gated, and
a state change needs BOTH the token and the custom admin header (CSRF); a successful PUT changes
what `layer_kit.layer_mode` answers on the very next call and what `/api/v1/layers` reports; and
every refusal carries a code and writes nothing. The token gate itself is also listed in
`test_auth.GATED`.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import httpx  # noqa: E402
import pytest  # noqa: E402

import features as F  # noqa: E402
import layer_kit  # noqa: E402

ADMIN = {"x-cheaper-admin": "1"}


@pytest.fixture()
def rig(monkeypatch, auth_headers, tmp_path):
    import app as app_module
    from fastapi.testclient import TestClient

    class R:
        pass

    r = R()
    r.hits = []

    def handler(request):
        r.hits.append(str(request.url))
        return httpx.Response(200, json={"proxied": True})

    monkeypatch.setattr(app_module, "_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    store = tmp_path / "features.json"
    monkeypatch.setenv(F.STORE_ENV, str(store))
    for k in list(os.environ):
        if k.startswith("CHEAPER_LAYER") or k == "CHEAPER_LAYERS_DISABLE":
            monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(F, "CACHE_TTL_S", 0.0)
    F._CACHE.update(path=None, at=0.0, overrides={}, error=None)
    r.store, r.client, r.headers = store, TestClient(app_module.app), auth_headers
    r.get = lambda: r.client.get("/api/v1/features", headers=auth_headers)
    r.put = lambda fid, body, extra=ADMIN, headers=None: r.client.put(
        f"/api/v1/features/{fid}", content=json.dumps(body),
        headers={**(auth_headers if headers is None else headers), "content-type": "application/json",
                 **extra})
    return r


def test_it_is_answered_locally_and_never_proxied(rig):
    assert rig.get().status_code == 200
    assert rig.put("hoist", {"state": "shadow"}).status_code == 200
    assert rig.hits == [], "the catch-all must not see these routes"


def test_the_listing_needs_the_token(rig):
    assert rig.client.get("/api/v1/features").status_code == 401
    assert rig.client.get("/api/v1/features", headers={"x-cheaper-token": "0" * 64}).status_code == 401


def test_a_change_needs_the_token_and_the_admin_header(rig):
    assert rig.put("hoist", {"state": "on"}, headers={}).status_code == 401           # no token
    no_hdr = rig.put("hoist", {"state": "on"}, extra={})
    assert no_hdr.status_code == 403 and no_hdr.json()["error"] == "missing_admin_header"
    wrong = rig.put("hoist", {"state": "on"}, extra={"x-cheaper-admin": "0"})
    assert wrong.status_code == 403
    assert not rig.store.exists() and layer_kit.layer_mode("hoist") == "off"


def test_the_query_token_alone_cannot_change_state_from_a_page(rig, gw_token):
    r = rig.client.put("/api/v1/features/hoist?token=" + gw_token, content='{"state":"on"}',
                       headers={"content-type": "application/json"})
    assert r.status_code == 403                                                        # no admin header
    assert layer_kit.layer_mode("hoist") == "off"


def test_the_listing_shape_and_defaults(rig):
    j = rig.get().json()
    # `profile` is the savings-profile object (docs/feature-toggles/2026-12-22-savings-profiles.md); its own keys are
    # pinned in test_profiles_api.py. This is the one deliberate change to this pin.
    # `code_sha` (spec 002 patch A1) says which code answered.
    assert set(j) == {"features", "store", "kill_switch", "profile", "code_sha"}
    rows = {f["id"]: f for f in j["features"]}
    assert set(rows) == {f.id for f in F.FEATURES}
    assert {i: f["state"] for i, f in rows.items() if f["state"] != "off"} == {"tool_diet": "shadow", "idle_thread_advisor": "on", "rule_compact": "on", "script_runner": "on"}   # owner, 2026-12-24 and -29
    # Derived (the old assertion named six layers): editable means live and wired, and the original six are among them.
    assert {i for i, f in rows.items() if f["editable"]} == {f.id for f in F.FEATURES if f.live and f.wired}
    assert {"hoist", "delta", "budget", "prefetch", "tool_subset", "nonllm_compress"} <= {i for i, f in rows.items() if f["editable"]}
    assert j["kill_switch"] is False and j["store"]["error"] is None


def test_a_put_changes_the_next_layer_mode_the_listing_and_the_layers_route(rig):
    r = rig.put("hoist", {"state": "shadow"})
    assert r.status_code == 200
    row = r.json()
    assert (row["id"], row["state"], row["source"]) == ("hoist", "shadow", "override")
    assert layer_kit.layer_mode("hoist") == "shadow"
    assert {f["id"]: f["state"] for f in rig.get().json()["features"]}["hoist"] == "shadow"
    assert rig.client.get("/api/v1/layers", headers=rig.headers).json()["modes"]["hoist"] == "shadow"


def test_null_returns_to_the_environment(rig, monkeypatch):
    monkeypatch.setenv("CHEAPER_LAYER_DELTA", "shadow")
    assert rig.put("delta", {"state": "on"}).json()["state"] == "on"
    back = rig.put("delta", {"state": None})
    assert back.status_code == 200 and back.json()["state"] == "shadow" and back.json()["source"] == "env"


@pytest.mark.parametrize("fid,body,code,err", [
    ("nope", {"state": "on"}, 404, "unknown_feature"),
    ("hoist", {"state": "maybe"}, 400, "bad_state"),
    ("hoist", {"state": 1}, 400, "bad_state"),
    ("trim", {"state": "on"}, 409, "needs_restart"),
    ("grok_effort", {"state": "on"}, 409, "needs_restart"),
    ("cascade", {"state": "on"}, 409, "not_wired"),
    ("cheap_validate", {"state": "on"}, 409, "not_wired"),
    ("multi_probe", {"state": "shadow"}, 409, "not_wired"),
])
def test_refusals_have_a_status_and_a_code_and_write_nothing(rig, fid, body, code, err):
    r = rig.put(fid, body)
    assert r.status_code == code and r.json()["error"] == err
    assert not rig.store.exists()


@pytest.mark.parametrize("raw", ["not json", "[]", "{}", '{"mode":"on"}'])
def test_a_malformed_body_is_a_400(rig, raw):
    r = rig.client.put("/api/v1/features/hoist", content=raw,
                       headers={**rig.headers, **ADMIN, "content-type": "application/json"})
    assert r.status_code == 400 and r.json()["error"] == "bad_json"


def test_the_kill_switch_beats_a_put_and_the_listing_says_so(rig, monkeypatch):
    rig.put("hoist", {"state": "on"})
    monkeypatch.setenv("CHEAPER_LAYERS_DISABLE", "1")
    row = {f["id"]: f for f in rig.get().json()["features"]}["hoist"]
    assert row["state"] == "off" and row["locked_by"] == "CHEAPER_LAYERS_DISABLE"
    assert row["editable"] is False
    assert rig.get().json()["kill_switch"] is True


def test_no_layer_acts_on_a_request_because_of_a_listing_call(rig):
    rig.get()
    assert [layer_kit.layer_mode(n) for n in layer_kit.LAYERS] == ["shadow" if n == "tool_diet" else "off" for n in layer_kit.LAYERS]
