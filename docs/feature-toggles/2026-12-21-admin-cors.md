# admin_cors: opt-in cross-origin access to the Features API, for the web admin page

Written 2026-12-21 by the all-layers orchestrator thread. Files: `cli/assets/gateway/app/admin_cors.py`,
`cli/assets/gateway/tests/test_admin_cors.py`, two lines in `cli/assets/gateway/app/app.py` (`import admin_cors` and
`admin_cors.install(app)` next to the trusted-host setup). Not on the router decide path.

## Why it exists

The owner requires every layer to have a toggle in the desktop UI and in the web admin UI. The desktop app talks to the gateway
from its main process, so it needs nothing. The web admin page (`cheaper-web`, `web/admin.html`) runs in a browser on cheaper.app and
must call the local gateway at `http://localhost:8787`. The gateway sends no CORS headers anywhere, on purpose (a page on another origin
must not read the dashboard or flip a switch), so the browser would block every call. This module is the narrowest opening that works.

## What it does

`CHEAPER_ADMIN_ORIGINS` (comma separated, exact origins) is unset by default, and then `install()` adds no middleware at all: zero
overhead, zero new surface. When it lists an origin, requests under `/api/v1/features` from exactly that origin get
`Access-Control-Allow-Origin`; a preflight is answered with 204 for GET and PUT and the headers `x-cheaper-token`, `x-cheaper-admin` and
`content-type`; Chrome's private-network preflight is answered. No credentials: the browser will not attach the dashboard cookie, so the page
must send the token itself, as a header. The token check and the `x-cheaper-admin: 1` header on a PUT still run on the real request: this
widens who may READ the answer, never who is believed. Accepted origins are `https://host[:port]`, and `http://localhost` or
`http://127.0.0.1` for development; a wildcard, a path, plain http on another host or anything else is dropped.

## Tests (`test_admin_cors.py`)

Default adds nothing; only exact origins parse; a listed origin gets a credential-free preflight and headers on the real response while the app
still runs; an unlisted or missing origin is untouched; other routes (`/metrics`, `/api/v1/layers`, `/api/v1/featuresX`, `/dashboard`) are never
touched. Hand-run green on the day of writing; pytest not run (the owner ordered implementation before tests).

## Known limits and the review it still needs

It is a security-relevant opening. It has not had an independent review: the owner should have the allow-list semantics and the preflight
answer reviewed before anyone sets `CHEAPER_ADMIN_ORIGINS` outside local development. The page must be served over HTTPS from a listed origin.
