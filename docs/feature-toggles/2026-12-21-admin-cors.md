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
overhead, zero new surface. When it lists an origin, exactly two routes answer that origin (exact match, byte for byte) with
`Access-Control-Allow-Origin`: `GET /api/v1/features` and `PUT /api/v1/features/<id>`. A preflight is answered with 204 only for the method
its route serves (`GET` with `x-cheaper-token` on the list; `PUT` with `x-cheaper-token`, `x-cheaper-admin` and `content-type` on an
item); Chrome's private-network preflight is answered on those preflights only. Every answer of the two routes carries `Vary: Origin`. Any
other path or method under the prefix is left untouched (it is the upstream proxy). app.py installs this inside the Host guard. No credentials: the browser will not attach the dashboard cookie, so the page
must send the token itself, as a header. The token check and the `x-cheaper-admin: 1` header on a PUT still run on the real request: this
widens who may READ the answer, never who is believed. Accepted origins are `https://host[:port]`, and `http://localhost` or
`http://127.0.0.1` for development; a wildcard, a path, plain http on another host or anything else is dropped.

## Tests (`test_admin_cors.py`)

Default adds nothing; only exact origins parse; a listed origin gets a credential-free preflight and headers on the real response while the app
still runs; an unlisted or missing origin is untouched; other routes (`/metrics`, `/api/v1/layers`, `/api/v1/featuresX`, `/dashboard`) are never
touched. Hand-run green on the day of writing; pytest not run (the owner ordered implementation before tests).

## Known limits

It is a security-relevant opening. The independent review below was done on 2026-12-21; read its residual risks before anyone sets
`CHEAPER_ADMIN_ORIGINS` outside local development. The page must be served over HTTPS from a listed origin.

## Security review (independent, 2026-12-21)

Reviewer: a separate agent that did not write the module. Method: read `admin_cors.py`, `auth.py`, the features routes and the catch-all
proxy in `app.py`, and cheaper-web `web/js/admin-features.js` (at cheaper-web `origin/dev` ddf4333); then attacked the real app in a
sandbox (FastAPI TestClient, every `CHEAPER_*` path in a temp folder, `CHEAPER_ADMIN_ORIGINS` holding `https://cheaper.app` plus junk, and a
local stub standing in for the upstream provider so the catch-all could be observed), recording status codes and response headers. Every
result below was observed unless marked `unverified` or "reasoned".

### Defects found and fixed

1. **Medium: CORS reached the unauthenticated upstream proxy.** The old match was "any path under `/api/v1/features/`, any method". Only
   two routes exist (`GET /api/v1/features`, `PUT /api/v1/features/{id}`); everything else under the prefix (`GET`, `POST`, `DELETE` on
   `/api/v1/features/<id>`, `/api/v1/features/x/y`, a trailing slash) falls to the `/{path:path}` catch-all, which proxies upstream with no
   token. Observed: from the listed origin with no token, `GET`, `POST` and `DELETE /api/v1/features/hoist` and `GET /api/v1/features/x/y`
   reached the stub upstream (200) and carried `Access-Control-Allow-Origin: https://cheaper.app`; the preflight for `GET
   /api/v1/features/x/y` was answered 204. So a listed origin could use the gateway as a readable proxy. The proxy forwards only the
   caller's own provider headers (`_fwd_headers`, an allowlist) and adds no server-side credential, which is why this is medium and not
   high. Fix: CORS only for the exact route shapes and methods (`GET`/`HEAD` on the list path, `PUT` on one id segment `[a-z0-9_-]{1,80}`;
   all 196 current ids are `[a-z_]`), and a preflight only for the one method its route serves. After: all of the above get no CORS
   header; the preflight on `/x/y` and a `DELETE` preflight on an item are 405 with no CORS.
2. **Low: the preflight bypassed the Host guard.** `admin_cors.install(app)` ran after `TrustedHostMiddleware` was added, which made AdminCORS
   the outermost middleware. Observed: a preflight with `Host: evil.com` from the listed origin got 204 with `Access-Control-Allow-Origin`
   and `Access-Control-Allow-Private-Network: true`, and the Host guard's 400 on a real request carried `Access-Control-Allow-Origin`. A
   rebinding page's own Origin is not listed, so this was not directly exploitable, but it was a hole in the Host defence. Fix: app.py now
   installs AdminCORS before TrustedHostMiddleware, so the Host guard is outermost. After: both requests get 400 and no CORS header.
3. **Low: `Vary: Origin` only on a listed origin's answer.** A cache could store the answer given to one origin (or to no Origin) and serve
   it to another. Fix: `Vary: Origin` is now on every answer of the two routes. (The web page also fetches with `cache: "no-store"`.)
4. **Hardening: the Origin was trimmed and lower-cased before matching.** `HTTPS://CHEAPER.APP` and ` https://cheaper.app ` were granted.
   Browsers always send the exact serialisation, so this was not exploitable, but the match is now byte for byte, and a request carrying two
   `Origin` lines is refused instead of trusting the first.

Tests: `cli/assets/gateway/tests/test_admin_cors_security.py`. Six of its tests failed on the code as first written (route shapes,
preflight methods, Vary, exact origin, two Origin lines, and the real-app Host test, which failed with the preflight under `Host:
evil.example` answering 204) and pass after the fix. The real-app test imports the actual `app.py` in a child process with
`CHEAPER_ADMIN_ORIGINS` present at import and a local stub upstream. Two assertions in `test_admin_cors.py` changed with fix 1: the
preflight test now preflights `PUT` on an item route, and a `GET` on an item route must now get no CORS header (it used to assert it did).

### Threats considered, with the observed result after the fixes

| Threat | Result |
| --- | --- |
| Origin near-misses: trailing `/`, upper case, padding, `null`, `*`, `http://` vs `https://`, explicit `:443`, `cheaper.app.evil.com`, userinfo, two values in one header, two `Origin` lines, zero-width and punycode lookalikes | No CORS header. Only the exact listed origin is granted. |
| Env list: unset, empty, only `*`/`null`/wildcard/`file://`/paths/plain http on another host | Nothing installed (`install()` returns False); junk entries are dropped, valid ones kept. |
| Paths: `/api/v1/features-evil`, `/api/v1/featuresX`, `//api/v1/features`, `/api/v1/features/`, `..` segments, `/metrics`, `/api/v1/export`, `/dashboard`, `/healthz` | No CORS header. (`//api/v1/features` was checked at the middleware level; through TestClient the client itself rewrote that URL, so the end-to-end row is `unverified`.) |
| `Access-Control-Allow-Credentials` | Never sent, on any answer. |
| Preflight auth bypass | The preflight answers only CORS headers, never data; the real request still runs `require_token` (401 without it) and the `x-cheaper-admin: 1` check (403 without it). |
| CSRF without reading: a page on any origin triggering a change | `PUT` needs a preflight, which is never granted to an unlisted origin (405). There is no `POST`/`GET` setter on these routes; those methods go to the catch-all. The `cheaper_token` cookie is refused from any origin but the gateway's own: `PUT` with only the cookie and `x-cheaper-admin: 1` returns 401 from both a listed and an unlisted origin. |
| DNS rebinding (`Host: evil.com`, `Host: localhost.evil.com:8787`) | 400 from the Host guard, no CORS header, on preflight and real request. |
| Error bodies to an unlisted origin | Sent without CORS, so the browser does not expose them. A listed origin can read the 401/403 texts, which are static. |
| Header injection through Origin | Reasoned from the code, not executed (the test client refuses CR/LF in a header): the value echoed is always an entry of the parsed list, which only allows `[a-z0-9.:/-]`. |
| `HEAD /api/v1/features` | The app answers 405 (FastAPI adds no HEAD), and the first fix still attached CORS to that 405. HEAD is now left untouched like every other method the two routes do not serve. |
| A future feature id the item pattern would not accept | Pinned: a test asserts every id `features.describe()` lists (196 at this commit) matches `[a-z0-9_-]{1,80}`, so a new layer cannot silently lose its web toggle. |
| Other CORS or security middleware | None besides `TrustedHostMiddleware`; no `CORSMiddleware` in app.py. |
| Private Network Access | `Access-Control-Allow-Private-Network: true` only on a preflight this module answers (listed origin, right method, trusted Host). |
| cheaper-web `normalizeGate` (where the page sends the token) | Executed under node against 27 inputs: `localhost.evil.com`, `127.0.0.1@evil.com`, `localhost:8787@evil.com`, `evil.com#@localhost`, `[::1]`, `0.0.0.0`, decimal, hex, octal and short IPv4 forms, `https://`, paths, queries, port 0 and 99999, Unicode lookalikes, embedded newline, `javascript:`, `//localhost`, backslash, `127.0.0.1.nip.io`: all null. Only `http://localhost[:port]` and `http://127.0.0.1[:port]` pass, and the URL is rebuilt from the match. No change needed. |

### Residual risks, stated plainly

- **A bulk switch is now reachable from a listed origin (added 2026-12-22, owner decision 7 in `2026-12-22-savings-profiles.md`).**
  `PUT /api/v1/features/profile` matches the item route's pattern, so no change to this module was needed and none was made; a listed
  origin can apply a savings profile with the same token and `x-cheaper-admin: 1` as any single switch. Today a profile applies 0
  features (nothing has real-traffic evidence), so the new reach adds nothing yet; it widens what the next item would do the day a layer
  qualifies. It is the same residual risk as the one below, not a new class. `GET /api/v1/features/profile` is not granted.
- **An XSS (or any script injection, a compromised CDN script, a malicious extension) on a listed origin is a full compromise of the feature
  switchboard.** It runs as an allowed origin, so it can read and change every switch. On the cheaper.app admin page it can also read the
  dashboard token, which the page keeps in `sessionStorage` while connected.
- **The token is a long-lived bearer for the whole gateway, not only for features.** It does not expire and is not scoped. Anyone who
  learns it can, from a page in the victim's browser while the gateway runs, send blind requests with `?token=` (the query form is
  accepted on these routes too: `PUT ...?token=` with `x-cheaper-admin: 1` returned 200) and, from a listed origin, read the features
  answer. They cannot open `/ws` (that route refuses every foreign Origin) and they cannot reach the gateway from their own server (loopback
  bind). The only revocation is deleting `~/.cheaper/dash.token` and restarting; rotation is manual.
- With CORS on, the `x-cheaper-admin: 1` header stops being a cross-origin barrier for a listed origin (it was granted in the preflight). The
  barrier for that origin is the token alone.
- A listed `http://localhost:<port>` origin trusts every program that can serve on that port.
- With `CHEAPER_ALLOWED_HOSTS=*` (a deliberately exposed gateway) there is no Host guard at all, so fix 2 does not apply: a listed origin
  is then answered on any Host. Do not combine `CHEAPER_ADMIN_ORIGINS` with `CHEAPER_ALLOWED_HOSTS=*`.
- `GET /api/v1/features` includes the settings-file path, which reveals the user's home folder name to the listed origin.
- Pre-existing and outside this module: any page can send a blind simple request (`GET`, form `POST`) to the catch-all proxy, which then
  calls the upstream provider. It cannot read the answer and the proxy adds no credential. Observed during this review; not changed.

### Not verified

- Real-browser behaviour. Nothing here drove Chrome, Firefox or Safari. Chrome's Private Network Access preflight is being replaced by
  Local Network Access (a user permission prompt); whether current Chrome still sends the preflight is `unverified`. Mixed content from the
  https page to `http://localhost`/`http://127.0.0.1`: Chrome and Firefox treat loopback as potentially trustworthy; Safari's behaviour is
  `unverified`.
- `//api/v1/features` end to end over a real socket (see the table).
- During the first sandbox run, before the stub upstream was in place, one probe (`GET /api/v1/features-evil`) went to the real default
  upstream. It carried no token and no credential (the proxy forwards an allowlist of the caller's provider headers only, and strips
  `?token=`).
