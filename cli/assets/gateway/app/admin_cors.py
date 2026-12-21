"""admin_cors: opt-in cross-origin access to the Features API, for the web admin page. DEFAULT OFF.

WHY
---
`GET/PUT /api/v1/features` is the switchboard behind the dashboard's Features tab, the desktop panel and the web
admin page (cheaper-web `web/admin.html`). The gateway sends no CORS headers anywhere, on purpose: a page on another
origin must not be able to read the dashboard or flip a switch. The web admin page lives on another origin (cheaper.app)
and needs exactly that, for exactly this one route, and only for an operator who asks for it.

THE RULE
--------
Nothing happens unless `CHEAPER_ADMIN_ORIGINS` names at least one origin (comma separated, exact, no wildcard). With it
unset `install()` adds no middleware at all: zero overhead and zero new surface. With it set:
  * only paths under /api/v1/features are touched; every other route behaves as before;
  * only an `Origin` that equals a listed origin exactly gets CORS headers; any other origin gets none, so the browser
    blocks it as before. Accepted forms: `https://host[:port]`, and `http://localhost` or `http://127.0.0.1` for local
    development. A `*`, a path, a query, a userinfo part or plain http on another host is dropped from the list;
  * a preflight (OPTIONS with Access-Control-Request-Method) from a listed origin is answered here with 204, allowing GET and
    PUT and the headers `x-cheaper-token`, `x-cheaper-admin` and `content-type`, cached for 10 minutes. It carries no
    credentials: Access-Control-Allow-Credentials is never sent, so the browser will not attach the dashboard session
    cookie to a cross-origin request. The caller must send the token itself, as a header, the same as any API client;
  * the existing guards still apply to the real request: the token (`require_token`) and, for a PUT, the
    `x-cheaper-admin: 1` header. This module widens who may READ the answer, never who may be believed.
Chrome's Private Network Access preflight (`Access-Control-Request-Private-Network`) is answered for a listed origin.
"""
from __future__ import annotations

import os
import re
from typing import Any, Mapping, Optional

ENV = "CHEAPER_ADMIN_ORIGINS"
PREFIX = "/api/v1/features"
ALLOW_METHODS = "GET, PUT, OPTIONS"
ALLOW_HEADERS = "x-cheaper-token, x-cheaper-admin, content-type"
MAX_AGE = "600"
_ORIGIN = re.compile(r"^(https://[a-z0-9]([a-z0-9.-]*[a-z0-9])?(:\d{1,5})?|http://(localhost|127\.0\.0\.1)(:\d{1,5})?)$")


def parse_origins(value: Optional[str]) -> frozenset:
    """The exact origins a value names. Anything that is not a plain origin is dropped, never repaired."""
    out = set()
    for part in str(value or "").split(","):
        o = part.strip().lower()
        if o and _ORIGIN.match(o):
            out.add(o)
    return frozenset(out)


def _header(scope: Mapping, name: bytes) -> Optional[str]:
    for k, v in scope.get("headers") or ():
        if k.lower() == name:
            try:
                return v.decode("latin-1")
            except Exception:
                return None
    return None


def _on_features(path: str) -> bool:
    return path == PREFIX or path.startswith(PREFIX + "/")


class AdminCORS:
    """Pure ASGI middleware: touches only /api/v1/features and only for a listed origin."""

    def __init__(self, app: Any, origins: frozenset) -> None:
        self.app = app
        self.origins = frozenset(origins)

    def _cors_headers(self, origin: str) -> list:
        return [(b"access-control-allow-origin", origin.encode("latin-1")), (b"vary", b"Origin")]

    async def __call__(self, scope: Mapping, receive: Any, send: Any) -> None:
        if scope.get("type") != "http" or not _on_features(scope.get("path") or ""):
            return await self.app(scope, receive, send)
        origin = (_header(scope, b"origin") or "").strip().lower()
        if origin not in self.origins:
            return await self.app(scope, receive, send)       # not listed: untouched, the browser blocks it
        if scope.get("method") == "OPTIONS" and _header(scope, b"access-control-request-method"):
            headers = self._cors_headers(origin) + [
                (b"access-control-allow-methods", ALLOW_METHODS.encode()),
                (b"access-control-allow-headers", ALLOW_HEADERS.encode()),
                (b"access-control-max-age", MAX_AGE.encode()), (b"content-length", b"0")]
            if (_header(scope, b"access-control-request-private-network") or "").lower() == "true":
                headers.append((b"access-control-allow-private-network", b"true"))
            await send({"type": "http.response.start", "status": 204, "headers": headers})
            await send({"type": "http.response.body", "body": b""})
            return

        async def send_with_cors(message: dict) -> None:
            if message.get("type") == "http.response.start":
                message = dict(message)
                message["headers"] = list(message.get("headers") or []) + self._cors_headers(origin)
            await send(message)

        await self.app(scope, receive, send_with_cors)


def install(app: Any, environ: Optional[Mapping[str, str]] = None) -> bool:
    """Add the middleware to a Starlette/FastAPI app when `CHEAPER_ADMIN_ORIGINS` lists an origin. Returns True
    when it was added. With the variable unset or holding nothing valid, nothing is added at all."""
    origins = parse_origins((environ if environ is not None else os.environ).get(ENV))
    if not origins:
        return False
    app.add_middleware(AdminCORS, origins=origins)
    return True
