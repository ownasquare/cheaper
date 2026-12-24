"""admin_cors: opt-in cross-origin access to /api/v1/features only, default off, exact origins, no credentials."""
from __future__ import annotations

import asyncio

import admin_cors as ac

ALLOWED = frozenset({"https://cheaper.app"})


def call(mw, method="GET", path="/api/v1/features", headers=()):
    """Run one request through the middleware; return (inner_called, status, {header: value})."""
    seen = {"inner": False}

    async def inner(scope, receive, send):
        seen["inner"] = True
        await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": b"{}"})

    out = {}

    async def send(message):
        if message["type"] == "http.response.start":
            out["status"] = message["status"]
            out["headers"] = {k.decode(): v.decode() for k, v in message["headers"]}

    async def receive():
        return {"type": "http.request", "body": b""}

    scope = {"type": "http", "method": method, "path": path,
             "headers": [(k.lower().encode(), v.encode()) for k, v in headers]}
    asyncio.run(ac.AdminCORS(inner, mw.origins)(scope, receive, send))
    return seen["inner"], out.get("status"), out.get("headers", {})


def mw():
    return ac.AdminCORS(None, ALLOWED)


def test_the_default_adds_nothing_at_all():
    class Fake:
        added = []

        def add_middleware(self, *a, **k):
            self.added.append((a, k))

    app = Fake()
    assert ac.install(app, {}) is False and app.added == []
    assert ac.install(app, {ac.ENV: "*, http://evil.com"}) is False and app.added == []
    assert ac.install(app, {ac.ENV: "https://cheaper.app"}) is True and len(app.added) == 1


def test_only_plain_exact_origins_are_accepted():
    got = ac.parse_origins("https://cheaper.app, *, http://evil.com, https://a.b:8443, http://localhost:3000, https://x/y, HTTPS://Cheaper.App")
    assert got == {"https://cheaper.app", "https://a.b:8443", "http://localhost:3000"}


def test_a_listed_origin_gets_a_preflight_answer_with_no_credentials():
    # PUT is preflighted on an item route, the only route that serves PUT (security review 2026-12-21).
    inner, status, h = call(mw(), "OPTIONS", path="/api/v1/features/lstrip_collapse", headers=[("origin", "https://cheaper.app"),
                                                      ("access-control-request-method", "PUT"),
                                                      ("access-control-request-private-network", "true")])
    assert inner is False and status == 204
    assert h["access-control-allow-origin"] == "https://cheaper.app" and h["vary"] == "Origin"
    assert "x-cheaper-admin" in h["access-control-allow-headers"] and "PUT" in h["access-control-allow-methods"]
    assert h["access-control-allow-private-network"] == "true"
    assert "access-control-allow-credentials" not in h


def test_a_listed_origin_gets_headers_on_the_real_response_and_the_app_still_runs():
    inner, status, h = call(mw(), "GET", headers=[("origin", "https://cheaper.app")])
    assert inner is True and status == 200 and h["access-control-allow-origin"] == "https://cheaper.app"


def test_an_unlisted_origin_and_a_missing_origin_are_left_untouched():
    for hdrs in ([("origin", "https://evil.example")], []):
        inner, status, h = call(mw(), "GET", headers=hdrs)
        assert inner is True and status == 200 and "access-control-allow-origin" not in h
    inner, status, h = call(mw(), "OPTIONS", headers=[("origin", "https://evil.example"), ("access-control-request-method", "PUT")])
    assert inner is True and "access-control-allow-origin" not in h


def test_other_routes_are_never_touched_even_for_a_listed_origin():
    for path in ("/metrics", "/api/v1/layers", "/api/v1/featuresX", "/dashboard"):
        inner, status, h = call(mw(), "GET", path=path, headers=[("origin", "https://cheaper.app")])
        assert inner is True and "access-control-allow-origin" not in h, path
    # An item route is CORS-readable only for the PUT it serves; a GET there falls to the upstream proxy (security review).
    inner, status, h = call(mw(), "PUT", path="/api/v1/features/lstrip_collapse", headers=[("origin", "https://cheaper.app")])
    assert h["access-control-allow-origin"] == "https://cheaper.app"
    inner, status, h = call(mw(), "GET", path="/api/v1/features/lstrip_collapse", headers=[("origin", "https://cheaper.app")])
    assert "access-control-allow-origin" not in h
