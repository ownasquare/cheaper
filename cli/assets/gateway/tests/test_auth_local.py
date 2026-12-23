"""Local use needs no token; everything else still does.

Owner decision, 2026-12-15: "We don't need a login token for the cheaper app. We can
use it without logging in." auth.local_request() lets a request through with no token
only when ALL of these hold: the TCP peer is loopback, the Host header names a loopback
host, and the Origin is absent or this page's own. These tests pin each condition in
both directions, so dropping any one of them turns a test red.

The existing test_auth.py client connects as peer "testclient" with Host "testserver",
which is neither loopback nor a loopback name, so every test there still exercises the
token path unchanged.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import httpx  # noqa: E402
import pytest  # noqa: E402

GATED = ["/metrics", "/peek", "/logs", "/report", "/dashboard", "/api/v1/logs"]


def _client(monkeypatch, peer, base="http://localhost:8787"):
    import app as app_module

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"id": "msg_1", "type": "message",
                                         "role": "assistant", "content": [],
                                         "model": "claude-haiku-4-5"})

    # monkeypatch, so the stub upstream is undone after each test and later test files
    # see the module exactly as they would without this one.
    monkeypatch.setattr(app_module, "_client",
                        httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    from fastapi.testclient import TestClient
    return TestClient(app_module.app, base_url=base, client=(peer, 51234))


@pytest.fixture()
def local(monkeypatch):
    monkeypatch.delenv("CHEAPER_REQUIRE_TOKEN", raising=False)
    return _client(monkeypatch, "127.0.0.1")


@pytest.mark.parametrize("path", GATED)
def test_a_local_request_needs_no_token(local, path):
    r = local.get(path)
    assert r.status_code == 200, f"{path} answered {r.status_code} to a local caller"


def test_the_local_dashboard_is_the_real_page_not_the_wall(local):
    r = local.get("/dashboard")
    assert r.status_code == 200
    assert 'id="statCards"' in r.text
    assert "needs its local token</h1>" not in r.text


def test_a_local_dashboard_load_issues_no_token_cookie(local, gw_token):
    # Even when the opener still appends ?token= (cheaper dashboard does), a local load
    # must not plant the secret in a cookie the browser would send to every localhost port.
    r = local.get("/dashboard?token=" + gw_token)
    assert r.status_code == 200
    set_cookie = r.headers.get("set-cookie", "")
    assert gw_token not in set_cookie


@pytest.mark.parametrize("peer", ["::1", "127.0.0.2", "::ffff:127.0.0.1"])
def test_every_loopback_peer_form_counts_as_local(monkeypatch, peer):
    monkeypatch.delenv("CHEAPER_REQUIRE_TOKEN", raising=False)
    assert _client(monkeypatch, peer).get("/metrics").status_code == 200


@pytest.mark.parametrize("peer", ["192.168.1.20", "10.0.0.5", "8.8.8.8", "testclient"])
def test_a_non_loopback_peer_still_needs_the_token(monkeypatch, peer, gw_token):
    monkeypatch.delenv("CHEAPER_REQUIRE_TOKEN", raising=False)
    c = _client(monkeypatch, peer)
    assert c.get("/metrics").status_code == 401
    assert c.get("/dashboard").status_code == 401
    assert c.get("/metrics", headers={"x-cheaper-token": gw_token}).status_code == 200


@pytest.mark.parametrize("origin", ["http://localhost:3000", "http://127.0.0.1:8787",
                                   "http://evil.example", "null", "https://localhost:9999"])
def test_a_foreign_origin_is_refused_on_a_local_request(local, origin):
    # http://127.0.0.1:8787 is foreign here on purpose: the page was loaded as
    # localhost:8787, so its own origin is exactly http://localhost:8787.
    assert local.get("/metrics", headers={"origin": origin}).status_code == 401


def test_the_pages_own_origin_is_accepted(local):
    assert local.get("/metrics", headers={"origin": "http://localhost:8787"}).status_code == 200


def test_a_rebinding_host_is_refused_even_from_a_loopback_peer(monkeypatch):
    # DNS rebinding: evil.example re-pointed at 127.0.0.1. The peer is loopback, the Host
    # is not. Allow every Host at the middleware so auth.local_request itself is tested.
    import auth
    monkeypatch.delenv("CHEAPER_REQUIRE_TOKEN", raising=False)

    class Req:
        client = type("C", (), {"host": "127.0.0.1"})()
        headers = {"host": "evil.example:8787"}

    assert auth.local_request(Req()) is False
    Req.headers = {"host": "localhost:8787"}
    assert auth.local_request(Req()) is True
    # And through the real app: the default host allowlist refuses it outright.
    r = _client(monkeypatch, "127.0.0.1", base="http://evil.example:8787").get("/metrics")
    assert r.status_code in (400, 401)


def test_require_token_everywhere_turns_local_access_off(monkeypatch, gw_token):
    monkeypatch.setenv("CHEAPER_REQUIRE_TOKEN", "1")
    c = _client(monkeypatch, "127.0.0.1")
    assert c.get("/metrics").status_code == 401
    assert c.get("/dashboard").status_code == 401
    assert c.get("/metrics", headers={"x-cheaper-token": gw_token}).status_code == 200
    assert c.get("/healthz").json()["local_no_token"] is False


def test_healthz_reports_the_local_mode(local):
    j = local.get("/healthz").json()
    assert j["local_no_token"] is True
    assert isinstance(j["auth_required"], bool)


def test_a_local_websocket_needs_no_token(local):
    with local.websocket_connect("/ws", headers={"host": "localhost:8787", "origin": "http://localhost:8787"}) as ws:
        assert ws.receive_json()["type"] == "metrics"


def test_a_local_websocket_from_another_origin_is_refused(local):
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect) as ei:
        with local.websocket_connect("/ws", headers={"host": "localhost:8787", "origin": "http://localhost:3000"}) as ws:
            ws.receive_json()
    assert ei.value.code == 1008


def test_the_web_admin_origin_still_needs_the_token_on_a_local_request(local, gw_token):
    # admin_cors lets a configured web origin call these routes from the same machine. That request is loopback
    # peer and loopback Host, so only the Origin test stops it from being served with no token.
    headers = {"Origin": "https://admin.cheaper.app"}
    assert local.get("/api/v1/features", headers=headers).status_code == 401
    assert local.get("/api/v1/features", headers={**headers, "x-cheaper-token": gw_token}).status_code == 200


@pytest.mark.parametrize("path", ["/dashboard", "/report"])
def test_the_token_free_pages_cannot_be_framed(local, path):
    r = local.get(path)
    assert r.status_code == 200
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["x-frame-options"] == "DENY"
