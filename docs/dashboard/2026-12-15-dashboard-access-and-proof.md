# Dashboard access, and proof that Cheaper works (2026-12-15)

Lane: `wt/dashboard-proof`. Question asked: "How do I know Cheaper actually works, and why isn't
the dashboard working?"

## Why the dashboard looked broken

**Observed.** In a throwaway HOME on General-Cache, the tarball was packed and installed and the
following ran: `cheaper install gateway cli`, then `cheaper dashboard --once` with `open` shimmed.
- The URL `cheaper dashboard` opened carried the token and returned 200.
- The bare `http://localhost:<port>/dashboard` returned 401, the "needs its local token" page.

**Read in the code.** The bare URL is what users actually click:
- the end-of-chat "See logs" link (`cli/src/peek/tagline.js`);
- the green URL `cheaper dashboard` prints;
- the `Monitor:` line from `cheaper gateway start`;
- any bookmark.

The token survived only in a session cookie, so even a user who had once opened the dashboard
landed on the wall after restarting the browser.

**Inferred, not reproduced on the owner's own browser.** That wall is the "dashboard isn't working"
the user saw. A check of the owner's live gateway on 8787 was queued twice in heavy-run, and the
first attempt timed out in the queue without running (see the handoff).

## Decision: local use needs no token

Owner decision, relayed to this lane by the parent session on 2026-12-15: "We don't need a login
token for the cheaper app. We can use it without logging in." This lane did not hear it directly.

### Implementation (`cli/assets/gateway/app/auth.py`)

`local_request()` lets a request through with no token only when ALL of these hold:

| Condition | Stops |
| --- | --- |
| The TCP peer is loopback (127/8, `::1`, `::ffff:127.x`) | another machine, when someone binds with `CHEAPER_HOST`; a client relayed by a local proxy (uvicorn rewrites the peer from `X-Forwarded-For` on a loopback hop) |
| The Host header is `localhost`, `127.0.0.1` or `::1` | DNS rebinding: a page on `evil.example` re-pointed at 127.0.0.1 still sends `Host: evil.example` |
| Origin is absent or exactly `http(s)://<Host>` | a page on another `localhost:<port>`, `null` origins, and above all `/ws`, which CORS does not protect |

Everything else needs the token exactly as before.

| Change | Effect |
| --- | --- |
| `CHEAPER_REQUIRE_TOKEN=1` | turns local access off, for Macs shared with other user accounts |
| Local loads no longer receive the `cheaper_token` cookie, and any old one is deleted | cookies ignore the port, so that cookie was the copy of the secret every `localhost` server the user visited received |
| `/healthz` reports `local_no_token` | the CLI can tell which mode a gateway is in |
| `cheaper dashboard` (`cli/src/launch.js`) opens the bare URL when the gateway reports `local_no_token: true` | the secret no longer lands in browser history; older or token-required gateways still get the tokened URL |

The gateway still binds to `127.0.0.1` by default (`cli/src/gateway.js`, `CHEAPER_HOST`).

**Cost of the decision, stated plainly:** any account or process on this Mac can now read the
usage record over loopback. That is the hole the token originally closed.

**Routes.** Every token-gated route is a read-only GET. The `/v1/*` proxy routes were already open
and are unchanged.

## How to know it works: the acceptance test

`tests/e2e/acceptance/` (its own config, `*.accept.js`, outside the default suite):

1. `npm pack` the CLI and install the tarball into a throwaway prefix and HOME. The child
   environment comes from an allowlist, never the caller's.
2. `cheaper install gateway cli --harness claude-code`, then `cheaper gateway start` pointed at
   `recording-upstream.js`. Setup refuses to send traffic unless `/healthz` names that upstream.
   No paid calls are made.
3. Send six calls at three requested tiers in one session. The upstream records the model it
   received and the usage it billed.
4. Expected spend, counterfactual and savings are priced by the test from `model_prices.json` and
   the upstream's record, never from the product. They are compared with:
   - `/metrics` (whole ledger and session-scoped), including `counts.priced == 6` and
     `unpriced_total == 0`;
   - `cheaper peek --tagline --session <id>` (exact, with no "about");
   - the dashboard the product opened, at the Saved, Spent and Total routed cards, plus Logs and
     Monitor row counts and the Reports ladder, in desktop/mobile × light/dark. Screenshots of
     every tab go under `$CHEAPER_ACCEPT_ROOT`.
5. The bare link loads with no token and no 401s, and stores no token cookie. Requests are still
   refused for:
   - a foreign `Origin` (`localhost:3000`, `evil.example`, `null`);
   - a rebinding `Host` (400 or 401);
   - a proxied `X-Forwarded-For` client.
6. `CHEAPER_ACCEPT_MUTATE=1` shifts the expected saving by one cent; the figure checks must then fail.

Run it, through heavy-run:

```
CHEAPER_ACCEPT_ROOT=<external dir> CHEAPER_ACCEPT_CHANNEL=chrome NODE_PATH=<playwright deps> \
  npx playwright test -c tests/e2e/acceptance/acceptance.config.js
```

The gateway unit tests in `cli/assets/gateway/tests/test_auth_local.py` cover each local-access
condition in both directions. The verification job also breaks the peer, Host and Origin checks
one at a time in a temp copy and requires the tests to go red. The existing default Playwright
suite now runs its gateway with `CHEAPER_REQUIRE_TOKEN=1`, so `security.spec.js` and the a11y and
capture specs keep proving the token path.

## Files

- `cli/assets/gateway/app/auth.py`, `cli/assets/gateway/app/app.py` (the `/dashboard` cookie and
  `/healthz` hunks only)
- `cli/src/launch.js`
- `cli/assets/gateway/tests/test_auth_local.py`, `cli/test/launch_open_url.test.js`
- `tests/e2e/acceptance/*`, `playwright.config.js`
- `CHANGELOG.md`, `docs/release/2026-12-15-npm-readiness.md`

## Results and open items

Recorded in the verify-and-reap proof for this branch and in
`beladed-workspace-docs/handoffs/2026-12-15-claude-dashboard-proof.handoff.mdc`. These stay open
until the owner acts:
- The owner's running gateway on 8787 is the old build. The wall stays until the merged build is
  installed and the gateway restarted (`cheaper install gateway` then `cheaper gateway restart`).
- `cli/src/gateway.js:693` still opens a tokened URL, which is harmless. That file belongs to the
  gateway lane.

## Ported to current dev, 2026-12-22

Landed on current `origin/dev`. Routes added after the original lane (`/analytics/v1`,
`/api/v1/layers*`, `/api/v1/features*`, `/api/v1/attribution/*`) use `require_token`, so the same
local rule covers them. The web admin page calls from another origin and still needs the token
(`test_auth_local.py`).

Not ported: the clean-install acceptance run (`tests/e2e/acceptance/`) and the npm readiness notes
from the same branch. Where this document cites them, they are not on `dev`.

Limit: a tunnel or proxy that rewrites `Host` to a loopback name and sends no `X-Forwarded-For`
looks local. Set `CHEAPER_REQUIRE_TOKEN=1` before exposing a gateway that way.
