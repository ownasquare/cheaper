"""admin_cors: opt-in cross-origin access to the Features API, for the web admin page. DEFAULT OFF.

WHY
---
`GET/PUT /api/v1/features` is the switchboard behind the dashboard's Features tab, the desktop panel and the web
admin page (cheaper-web `web/admin.html`). The gateway sends no CORS headers anywhere, on purpose: a page on another
origin must not be able to read the dashboard or flip a switch. The web admin page lives on another origin (cheaper.app)
and needs exactly that, for exactly these two routes, and only for an operator who asks for it.

THE RULE
--------
Nothing happens unless `CHEAPER_ADMIN_ORIGINS` names at least one origin (comma separated, exact, no wildcard). With it
unset `install()` adds no middleware at all: zero overhead and zero new surface. With it set:
  * only the two real routes are touched, by exact path AND method: `GET`/`HEAD /api/v1/features` and
    `PUT /api/v1/features/<id>` (id: one segment of `[a-z0-9_-]`, 1 to 80 characters). Every other path or method under
    the prefix (`GET /api/v1/features/<id>`, `POST`, `DELETE`, `/api/v1/features/x/y`, a trailing slash) is NOT one of
    those routes: it falls through to the `/{path:path}` catch-all, which proxies upstream with no token, so it must never
    become readable cross-origin. Those requests are left untouched. Every other route behaves as before;
  * only an `Origin` that equals a listed origin exactly (byte for byte: no trimming, no case folding, one Origin header)
    gets CORS headers; any other origin gets none, so the browser blocks it as before. Accepted list entries:
    `https://host[:port]`, and `http://localhost` or `http://127.0.0.1` for local development. A `*`, `null`, a path, a
    query, a userinfo part or plain http on another host is dropped from the list;
  * a preflight (OPTIONS with Access-Control-Request-Method) from a listed origin, for the one method its route serves,
    is answered here with 204: `GET` + `x-cheaper-token` on the list route, `PUT` + `x-cheaper-token, x-cheaper-admin,
    content-type` on an item, cached for 10 minutes. Any other preflight goes to the app untouched (405, no CORS);
  * no credentials: Access-Control-Allow-Credentials is never sent, so the browser will not attach (or expose) the
    dashboard session cookie. The caller must send the token itself, as a header, the same as any API client;
  * `Vary: Origin` is on every answer of the two routes, listed origin or not, so no cache reuses one origin's answer
    for another;
  * the existing guards still apply to the real request: the token (`require_token`) and, for a PUT, the
    `x-cheaper-admin: 1` header. This module widens who may READ the answer, never who may be believed.
  * app.py installs this INSIDE TrustedHostMiddleware, so a request with an untrusted Host (DNS rebinding, a wrong
    address) gets the Host guard's 400 and never a CORS answer.
Chrome's Private Network Access preflight (`Access-Control-Request-Private-Network: true`) is answered with
`Access-Control-Allow-Private-Network: true` only on a preflight this module answers, i.e. only for a listed origin.
Security review and residual risks: docs/feature-toggles/2026-12-21-admin-cors.md.
"""
from __future__ import annotations

import os
import re
from typing import Any, Mapping, Optional

ENV = "CHEAPER_ADMIN_ORIGINS"
PREFIX = "/api/v1/features"
MAX_AGE = "600"
_ORIGIN = re.compile(r"^(https://[a-z0-9]([a-z0-9.-]*[a-z0-9])?(:\d{1,5})?|http://(localhost|127\.0\.0\.1)(:\d{1,5})?)$")
_ITEM = re.compile(r"^/api/v1/features/[a-z0-9_-]{1,80}$")
# (methods an actual request may use, the method a preflight may ask for, the request headers it may send)
_LIST_ROUTE = (("GET", "HEAD"), "GET", "x-cheaper-token")
_ITEM_ROUTE = (("PUT",), "PUT", "x-cheaper-token, x-cheaper-admin, content-type")


def parse_origins(value: Optional[str]) -> frozenset:
    """The exact origins a value names. Anything that is not a plain origin is dropped, never repaired."""
    out = set()
    for part in str(value or "").split(","):
        o = part.strip().lower()
        if o and _ORIGIN.match(o):
            out.add(o)
    return frozenset(out)


def _headers(scope: Mapping, name: bytes) -> list:
    out = []
    for k, v in scope.get("headers") or ():
        if k.lower() == name:
            try:
                out.append(v.decode("latin-1"))
            except Exception:
                out.append("")
    return out


def _header(scope: Mapping, name: bytes) -> Optional[str]:
    vals = _headers(scope, name)
    return vals[0] if vals else None


def _route(path: str):
    """The CORS rule for the exact route a path names, or None. Matches only what the app's two routes match."""
    if path == PREFIX:
        return _LIST_ROUTE
    if _ITEM.match(path):
        return _ITEM_ROUTE
    return None


class AdminCORS:
    """Pure ASGI middleware: touches only the two features routes and grants only to a listed origin."""

    def __init__(self, app: Any, origins: frozenset) -> None:
        self.app = app
        self.origins = frozenset(origins)

    async def __call__(self, scope: Mapping, receive: Any, send: Any) -> None:
        route = _route(scope.get("path") or "") if scope.get("type") == "http" else None
        if route is None:
            return await self.app(scope, receive, send)
        methods, preflight_method, allow_headers = route
        method = scope.get("method") or ""
        origins = _headers(scope, b"origin")
        # Exact, single value. A browser sends exactly one, already serialised; anything else is not a listed origin.
        origin = origins[0] if len(origins) == 1 and origins[0] in self.origins else None
        extra = [(b"vary", b"Origin")]
        if origin is not None:
            requested = _header(scope, b"access-control-request-method")
            if method == "OPTIONS" and requested is not None:
                if requested == preflight_method:
                    headers = extra + [
                        (b"access-control-allow-origin", origin.encode("latin-1")),
                        (b"access-control-allow-methods", preflight_method.encode()),
                        (b"access-control-allow-headers", allow_headers.encode()),
                        (b"access-control-max-age", MAX_AGE.encode()), (b"content-length", b"0")]
                    if (_header(scope, b"access-control-request-private-network") or "").lower() == "true":
                        headers.append((b"access-control-allow-private-network", b"true"))
                    await send({"type": "http.response.start", "status": 204, "headers": headers})
                    await send({"type": "http.response.body", "body": b""})
                    return
            elif method in methods:
                extra.append((b"access-control-allow-origin", origin.encode("latin-1")))

        async def send_with_headers(message: dict) -> None:
            if message.get("type") == "http.response.start":
                message = dict(message)
                message["headers"] = list(message.get("headers") or []) + extra
            await send(message)

        await self.app(scope, receive, send_with_headers)


def install(app: Any, environ: Optional[Mapping[str, str]] = None) -> bool:
    """Add the middleware to a Starlette/FastAPI app when `CHEAPER_ADMIN_ORIGINS` lists an origin. Returns True
    when it was added. With the variable unset or holding nothing valid, nothing is added at all.

    Call it BEFORE adding TrustedHostMiddleware: Starlette makes the last-added middleware the outermost, and the Host
    guard must run first so an untrusted Host never receives a CORS answer."""
    origins = parse_origins((environ if environ is not None else os.environ).get(ENV))
    if not origins:
        return False
    app.add_middleware(AdminCORS, origins=origins)
    return True
