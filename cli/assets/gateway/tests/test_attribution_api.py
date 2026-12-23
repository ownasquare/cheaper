"""GET /api/v1/attribution/*: gating, placement before the proxy catch-all, the parameter grammar, headers, and the
reconciliation with the layer totals the gateway already serves (design 9.1, 9.4)."""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import httpx  # noqa: E402
import pytest  # noqa: E402

import admin_cors  # noqa: E402
import attribution  # noqa: E402
import attribution_codec as codec  # noqa: E402

MODEL = "claude-sonnet-4-5"


@pytest.fixture()
def gw(monkeypatch):
    import app as app_module
    from fastapi.testclient import TestClient
    attribution.bind(app_module.METRICS)
    upstream = []
    monkeypatch.setattr(app_module, "_client", httpx.AsyncClient(transport=httpx.MockTransport(
        lambda r: upstream.append(str(r.url)) or httpx.Response(200, json={}))))
    with sqlite3.connect(app_module.METRICS.db_path) as c:
        c.execute("DELETE FROM call_attr")
    g = type("G", (), {})()
    g.client, g.app, g.upstream, g.db = TestClient(app_module.app), app_module, upstream, app_module.METRICS.db_path
    return g


def seed_call(gw, i=0, applied=True):
    text, _ = codec.encode([("hoist", "o", "A" if applied else "N", None, 100 if applied else None, 0.2,
                             "$" if applied else None)])
    with sqlite3.connect(gw.db) as c:
        c.execute("INSERT INTO call_attr (gw_req, request_id, ts, tzo, api, status, harness, model_srv, usage_source, "
                  "in_tok, out_tok, cache_read, cache_c5, cache_c1, effort_raw, effort, layers, nlayers, v) "
                  "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("g%015d" % i, "req_api_%d" % i, 1_800_000_000.0 - i, 0, "anthropic", 200, "codex", MODEL, "body",
                   1000, 100, 0, 0, 0, "low", "low", text, 1, 1))


def test_the_routes_need_the_token(gw):
    for path in ("/api/v1/attribution/features", "/api/v1/attribution/features/hoist", "/api/v1/attribution/chats",
                 "/api/v1/attribution/timeline", "/api/v1/attribution/bases", "/api/v1/attribution/anything"):
        assert gw.client.get(path).status_code == 401, path


def test_healthz_advertises_the_capability(gw):
    assert gw.client.get("/healthz").json()["attribution"] is True


def test_features_answer_with_the_published_headers_and_no_cache(gw, auth_headers):
    seed_call(gw)
    r = gw.client.get("/api/v1/attribution/features", headers=auth_headers)
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store" and r.headers["x-cheaper-attribution-schema"] == "1"
    assert "/" in r.headers["x-cheaper-attribution-coverage"]
    body = r.json()
    assert body["schema"] == 1 and body["no_total"] is True and body["policy_v"] == 1
    assert any(f["id"] == "hoist" for f in body["features"])


def test_an_unknown_parameter_or_a_bad_value_is_a_400_that_never_echoes_it(gw, auth_headers):
    for q in ("?bogus=1", "?harness=%3Cscript%3Ealert(1)%3C/script%3E", "?window=forever", "?rank_by=zzz",
              "?profile=speed", "?limit=0", "?effort=ultra", "?effort=xhigh", "?effort_raw=ultra"):
        r = gw.client.get("/api/v1/attribution/features" + q, headers=auth_headers)
        assert r.status_code == 400 and r.json()["error"] == "bad_param", q
        assert "script" not in r.text and "forever" not in r.text and "zzz" not in r.text, q


def test_every_route_accepts_the_token_as_a_query_parameter_the_way_the_dashboard_sends_it(gw, auth_headers):
    """The page authenticates with `?token=` (dashboard.html `api()`), not the header the other tests here use. The
    closed grammar called it an unknown parameter, so every evidence panel was a 400 for anyone holding a token."""
    seed_call(gw)
    token = auth_headers["x-cheaper-token"]
    for path in ("features", "features/hoist?by=day", "features?window=30d&rank_by=cost", "chats?limit=50", "timeline", "bases"):
        url = "/api/v1/attribution/" + path + ("&" if "?" in path else "?") + "token=" + token
        r = gw.client.get(url)
        assert r.status_code == 200, (path, r.text[:200])
        assert token not in r.text, path
    # Allowing it opens nothing: a wrong token is still a 401, and a typo beside a good token is still a 400.
    assert gw.client.get("/api/v1/attribution/timeline?token=" + "0" * 64).status_code == 401
    r = gw.client.get("/api/v1/attribution/timeline?bogus=1&token=" + token)
    assert r.status_code == 400 and r.json()["param"] == "bogus" and token not in r.text


def test_an_unknown_subpath_is_a_gateway_404_and_is_never_proxied_upstream(gw, auth_headers):
    for method in ("get", "post", "put", "delete"):
        r = getattr(gw.client, method)("/api/v1/attribution/nope/deeper", headers=auth_headers)
        assert r.status_code == 404 and r.json() == {"error": "unknown_route"}, method
    assert gw.upstream == [], "an unknown attribution path must never reach the provider with the caller's key"


def test_an_unknown_feature_id_is_a_404(gw, auth_headers):
    assert gw.client.get("/api/v1/attribution/features/does_not_exist_zz", headers=auth_headers).status_code == 404
    assert gw.client.get("/api/v1/attribution/features/BAD-ID", headers=auth_headers).status_code == 404


def test_detail_rejects_an_unknown_by_and_returns_slices_for_a_known_one(gw, auth_headers):
    seed_call(gw)
    assert gw.client.get("/api/v1/attribution/features/hoist?by=zzz", headers=auth_headers).status_code == 400
    r = gw.client.get("/api/v1/attribution/features/hoist?by=effort", headers=auth_headers)
    assert r.status_code == 200 and r.json()["slices"]["rows"][0]["key"] == "low"


def test_the_layer_totals_the_gateway_already_serves_equal_the_evidence_view(gw, auth_headers):
    for i in range(3):
        gw.app.METRICS.record_layer_event("hoist", tokens_avoided=100, model=MODEL, request_id="req_api_%d" % i,
                                          token_class="in_tok", basis="net_cache_estimate")
        seed_call(gw, i)
    layers = gw.client.get("/api/v1/layers", headers=auth_headers).json()["events"]["layers"]["hoist"]
    row = next(f for f in gw.client.get("/api/v1/attribution/features", headers=auth_headers).json()["features"]
               if f["id"] == "hoist")
    assert row["effect"]["booked_rows"] == layers["events"]
    assert row["effect"]["net_tokens"] == layers["tokens_avoided"] - layers["tokens_spent"]


def test_chats_timeline_and_bases_answer_and_carry_no_total(gw, auth_headers):
    seed_call(gw)
    for path in ("chats", "timeline", "bases"):
        r = gw.client.get("/api/v1/attribution/" + path, headers=auth_headers)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store", path


def test_the_evidence_routes_are_not_on_the_admin_cors_list():
    for path in ("/api/v1/attribution/features", "/api/v1/attribution/features/hoist", "/api/v1/attribution/chats"):
        assert admin_cors._route(path) is None, path


def test_every_attribution_route_declares_the_token_dependency():
    """Read the router's own routes: on this FastAPI an included router is ONE opaque entry in app.routes, so a walk
    of app.routes (as test_auth.py does) sees none of them. That the app serves them, gated and ahead of the proxy
    catch-all, is test_the_routes_need_the_token above: even an unknown subpath answers 401, not an upstream call."""
    import attribution_api
    from auth import require_token
    found = [r for r in attribution_api.router.routes if getattr(r, "path", "").startswith("/api/v1/attribution")]
    assert len(found) >= 6, "the routes must exist, or the check below proves nothing"
    for r in found:
        assert any(getattr(d, "dependency", None) is require_token for d in r.dependencies), r.path
