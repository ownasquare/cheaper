"""admin_cors security review (2026-12-21): each test pins a defect found by attacking the module, or a guard it must keep.

Defects these caught on the code as first written (see docs/feature-toggles/2026-12-21-admin-cors.md, "Security review"):
  * CORS was granted on EVERY path under /api/v1/features/ and for every method. Anything that is not the two real routes
    (GET /api/v1/features, PUT /api/v1/features/<id>) falls through to the `/{path:path}` catch-all, which proxies upstream
    with no token. A listed origin could read that proxy: GET, POST, DELETE /api/v1/features/<id>, /api/v1/features/x/y.
  * The middleware sat OUTSIDE TrustedHostMiddleware, so a preflight with an untrusted Host was answered (204, with the
    private-network allowance) and the Host guard's 400 carried Access-Control-Allow-Origin.
  * `Vary: Origin` was sent only to a listed origin, so a cache could reuse an answer across origins.
  * The Origin was trimmed and lower-cased before matching; the match is now exact.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import admin_cors as ac
from test_admin_cors import ALLOWED, call, mw

A = "https://cheaper.app"


def test_only_the_two_real_routes_get_cors_every_other_shape_under_the_prefix_is_untouched():
    # PUT /api/v1/features/profile is the savings-profile route: one segment of [a-z0-9_-], so it matches the item route.
    granted = [("GET", "/api/v1/features"), ("PUT", "/api/v1/features/lstrip_collapse"), ("PUT", "/api/v1/features/profile")]
    for method, path in granted:
        inner, _, h = call(mw(), method, path, headers=[("origin", A)])
        assert inner is True and h.get("access-control-allow-origin") == A, (method, path)
    # HEAD: the app answers 405 on the list route (FastAPI does not add HEAD), so it gets nothing either.
    refused = [("HEAD", "/api/v1/features"), ("GET", "/api/v1/features/hoist"), ("POST", "/api/v1/features/hoist"), ("DELETE", "/api/v1/features/hoist"),
               ("GET", "/api/v1/features/profile"), ("POST", "/api/v1/features/profile"), ("DELETE", "/api/v1/features/profile"),
               ("PATCH", "/api/v1/features/hoist"), ("PUT", "/api/v1/features"), ("POST", "/api/v1/features"),
               ("GET", "/api/v1/features/"), ("PUT", "/api/v1/features/"), ("GET", "/api/v1/features/x/y"),
               ("PUT", "/api/v1/features/x/y"), ("GET", "/api/v1/features/../metrics"), ("PUT", "/api/v1/features/a b"),
               ("GET", "/api/v1/features-evil"), ("GET", "//api/v1/features")]
    for method, path in refused:
        inner, _, h = call(mw(), method, path, headers=[("origin", A)])
        assert inner is True and "access-control-allow-origin" not in h, (method, path)


def test_a_preflight_is_answered_only_for_the_method_its_route_serves():
    def pf(path, method):
        return call(mw(), "OPTIONS", path, headers=[("origin", A), ("access-control-request-method", method)])

    inner, status, h = pf("/api/v1/features", "GET")
    assert inner is False and status == 204 and h["access-control-allow-methods"] == "GET"
    assert h["access-control-allow-headers"] == "x-cheaper-token"
    inner, status, h = pf("/api/v1/features/hoist", "PUT")
    assert inner is False and status == 204 and h["access-control-allow-methods"] == "PUT"
    assert h["access-control-allow-headers"] == "x-cheaper-token, x-cheaper-admin, content-type"
    inner, status, h = pf("/api/v1/features/profile", "PUT")          # the savings-profile route, same rule as any item
    assert inner is False and status == 204 and h["access-control-allow-methods"] == "PUT"
    assert h["access-control-allow-headers"] == "x-cheaper-token, x-cheaper-admin, content-type"
    inner, status, h = pf("/api/v1/features/profile", "GET")           # and still no GET on it
    assert inner is True and "access-control-allow-origin" not in h
    for path, method in (("/api/v1/features/hoist", "GET"), ("/api/v1/features/hoist", "DELETE"), ("/api/v1/features/hoist", "POST"),
                         ("/api/v1/features", "PUT"), ("/api/v1/features/x/y", "GET"), ("/api/v1/features/", "PUT")):
        inner, status, h = pf(path, method)
        assert inner is True and "access-control-allow-origin" not in h, (path, method)
        assert "access-control-allow-private-network" not in h, (path, method)


def test_vary_origin_is_on_every_answer_of_the_two_routes_whatever_the_origin():
    for hdrs in ([("origin", A)], [("origin", "https://evil.example")], []):
        _, _, h = call(mw(), "GET", "/api/v1/features", headers=hdrs)
        assert h.get("vary") == "Origin", hdrs
    _, _, h = call(mw(), "GET", "/metrics", headers=[("origin", A)])
    assert "vary" not in h                                  # other routes are never touched


def test_the_origin_must_match_exactly_no_trim_no_case_fold_no_lookalikes():
    near = ["HTTPS://CHEAPER.APP", " https://cheaper.app ", A + "/", A + ":443", "http://cheaper.app", "https://cheaper.app.evil.com",
            "https://user@cheaper.app", A + ", https://evil.example", "null", "*", "https://cheaper.app\u200b", "https://xn--cheaper-.app"]
    for o in near:
        inner, _, h = call(mw(), "GET", "/api/v1/features", headers=[("origin", o)])
        assert inner is True and "access-control-allow-origin" not in h, repr(o)
        inner, _, h = call(mw(), "OPTIONS", "/api/v1/features", headers=[("origin", o), ("access-control-request-method", "GET")])
        assert inner is True and "access-control-allow-origin" not in h, repr(o)
    _, _, h = call(mw(), "GET", "/api/v1/features", headers=[("origin", A)])
    assert h["access-control-allow-origin"] == A           # positive control


def test_two_origin_lines_are_refused_rather_than_trusting_either():
    raw = []
    for first, second in ((A, "https://evil.example"), ("https://evil.example", A)):
        inner, _, h = call(mw(), "GET", "/api/v1/features", headers=[("origin", first), ("origin", second)])
        raw.append(h)
        assert inner is True and "access-control-allow-origin" not in h
    assert len(raw) == 2


def test_credentials_are_never_allowed_and_private_network_only_for_a_listed_origin():
    for o in (A, "https://evil.example"):
        for method, path, extra in (("OPTIONS", "/api/v1/features/hoist", [("access-control-request-method", "PUT")]),
                                    ("PUT", "/api/v1/features/hoist", []), ("GET", "/api/v1/features", [])):
            _, _, h = call(mw(), method, path, headers=[("origin", o), ("access-control-request-private-network", "true")] + extra)
            assert "access-control-allow-credentials" not in h
            if o != A:
                assert "access-control-allow-private-network" not in h and "access-control-allow-origin" not in h


def test_every_feature_the_gateway_lists_has_an_id_the_item_route_pattern_accepts():
    """The item pattern is deliberately narrow. If a new layer's id fell outside it, its web toggle would silently stop
    working (the PUT would get no CORS answer), so the catalog and the pattern are pinned together here."""
    import features
    ids = [f["id"] for f in features.describe()["features"]]
    assert len(ids) >= 100, len(ids)                         # the catalog really loaded
    bad = [i for i in ids if not ac._ITEM.match(ac.PREFIX + "/" + i)]
    assert bad == []


def test_null_and_wildcards_in_the_env_list_are_dropped():
    assert ac.parse_origins("null, *, https://*.cheaper.app, file://, https://cheaper.app") == frozenset(ALLOWED)


# ---------------------------------------------------------------------------------------------------------------------
# The real app.py, imported in a child process with CHEAPER_ADMIN_ORIGINS present at import (install() reads it then).
# The child inherits this suite's isolated env from conftest and adds only the origin list and a local stub upstream, so
# nothing reaches a real provider and nothing touches ~/.cheaper.
# ---------------------------------------------------------------------------------------------------------------------
_CHILD = r'''
import http.server, json, os, sys, threading
class Up(http.server.BaseHTTPRequestHandler):
    def _reply(self):
        body = b'{"stub_upstream": true}'
        self.send_response(200); self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body))); self.end_headers(); self.wfile.write(body)
    do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = _reply
    def log_message(self, *a): pass
up = http.server.HTTPServer(("127.0.0.1", 0), Up)
threading.Thread(target=up.serve_forever, daemon=True).start()
os.environ["ANTHROPIC_UPSTREAM_URL"] = "http://127.0.0.1:%d" % up.server_port
sys.path.insert(0, sys.argv[1])
import app as appmod, auth
from fastapi.testclient import TestClient
c = TestClient(appmod.app)
tok = auth.ensure_token()
A = "https://cheaper.app"
def h(r):
    return {"status": r.status_code, "acao": r.headers.get("access-control-allow-origin"),
            "pna": r.headers.get("access-control-allow-private-network"), "stub": "stub_upstream" in r.text}
pf = {"origin": A, "access-control-request-method": "PUT", "access-control-request-private-network": "true"}
fid = next(f["id"] for f in c.get("/api/v1/features", headers={"x-cheaper-token": tok}).json()["features"] if f.get("editable"))
c.cookies.set(auth.COOKIE_NAME, tok)
cookie_put = h(c.put("/api/v1/features/" + fid, content='{"state": "shadow"}', headers={"origin": A, "x-cheaper-admin": "1"}))
c.cookies.clear()
print("RESULT " + json.dumps({
    "stack": [m.cls.__name__ for m in appmod.app.user_middleware],
    "preflight_ok": h(c.options("/api/v1/features/" + fid, headers=pf)),
    "preflight_bad_host": h(c.options("/api/v1/features/" + fid, headers={**pf, "host": "evil.example"})),
    "get_bad_host": h(c.get("/api/v1/features", headers={"origin": A, "host": "evil.example", "x-cheaper-token": tok})),
    "get_ok": h(c.get("/api/v1/features", headers={"origin": A, "x-cheaper-token": tok})),
    "get_no_token": h(c.get("/api/v1/features", headers={"origin": A})),
    "cookie_put": cookie_put,
    "proxy_get_item": h(c.get("/api/v1/features/" + fid, headers={"origin": A})),
    "proxy_post_item": h(c.post("/api/v1/features/" + fid, content=b"{}", headers={"origin": A})),
    "proxy_subpath": h(c.get("/api/v1/features/x/y", headers={"origin": A})),
}))
'''


def _run_real_app(tmp_path: Path) -> dict:
    env = dict(os.environ)
    env[ac.ENV] = A
    env["CHEAPER_FEATURES_FILE"] = str(tmp_path / "features.json")
    env.pop("CHEAPER_ALLOWED_HOSTS", None)
    app_dir = str(Path(__file__).resolve().parent.parent / "app")
    proc = subprocess.run([sys.executable, "-c", _CHILD, app_dir], env=env, capture_output=True, text=True, timeout=180)
    assert proc.returncode == 0, proc.stderr[-2000:]
    lines = [ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT ")]
    assert len(lines) == 1, proc.stdout[-2000:]
    return json.loads(lines[0][len("RESULT "):])


def test_real_app_host_guard_runs_before_cors_and_the_catch_all_proxy_is_never_cors_readable(tmp_path):
    r = _run_real_app(tmp_path)
    # Positive controls: the feature works for the listed origin on a trusted Host.
    assert r["preflight_ok"]["status"] == 204 and r["preflight_ok"]["acao"] == A and r["preflight_ok"]["pna"] == "true"
    assert r["get_ok"]["status"] == 200 and r["get_ok"]["acao"] == A
    assert r["get_no_token"]["status"] == 401                # CORS never stands in for the token
    assert r["cookie_put"]["status"] == 401                  # the origin-bound cookie is refused from a listed origin
    # An untrusted Host gets the Host guard's 400 and no CORS answer at all (rebinding / wrong address).
    for k in ("preflight_bad_host", "get_bad_host"):
        assert r[k]["status"] == 400 and r[k]["acao"] is None and r[k]["pna"] is None, (k, r[k])
    # Paths and methods the two routes do not serve reach the upstream proxy (the stub answers): never CORS-readable.
    for k in ("proxy_get_item", "proxy_post_item", "proxy_subpath"):
        assert r[k]["stub"] is True, (k, r[k])              # proves the request really hit the catch-all
        assert r[k]["acao"] is None, (k, r[k])
    # The structural reason for the Host result: TrustedHostMiddleware is OUTSIDE AdminCORS (outermost listed first).
    assert r["stack"].index("TrustedHostMiddleware") < r["stack"].index("AdminCORS"), r["stack"]
