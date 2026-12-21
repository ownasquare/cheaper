# Dashboard Account tab (Cheaper desktop paid tier)

Branch `wt/desktop-account-ui` (from `origin/dev` @ `53727da`), 2026-12-20. Companion to
`cheaper-desktop` branch `fix/desktop-paid-tier`, whose
`docs/paid-tier/2026-12-20-desktop-paid-tier.md` holds the bridge, the assumed Own a Square
API contract and the decisions behind it.

## What changed

`cli/assets/gateway/app/dashboard.html` gains, **only inside the Cheaper desktop app**:

| Piece | Where | Behaviour |
| --- | --- | --- |
| Account tab | `<a data-tab="account" id="accountTab" hidden>` + `#tab-account` pane | Email, plan, renewal date, Sign in / Upgrade to Saver / Manage plan / Refresh subscription / Sign out; the savings-vs-fee card |
| Tier badge + Upgrade pill | top nav, `#tierBadge`, `#upgradeBtn` | Badge shows the plan (amber when paid, a check mark for 10 s after an upgrade); Upgrade only for a signed-in free user |
| Pitch line | `#pitchLine` above the basis line | Free + signed in + a measured saving: "Adaptive routing could have saved you $X a month (estimate)." plus "A $19 Saver plan would have paid for itself." **only when X >= 19** |
| Fee card | `#feeCard` | Estimated monthly savings, plan fee, net. An absent figure is an explanation, never `$0.00`; a free plan's net is a dash |

Everything is driven by `window.cheaper.account() / subscription() / upgrade() / onChanged()`,
which the desktop preload attaches to every page its window loads. The page never sees a
token: the bridge returns `{enabled, signedIn, email, tier, expiresAt, ...}` and a
comparison computed in the desktop's main process (`computeComparison`, unit-tested there).
Monthly savings = `peek.json` `annualizedSaved / 12` (the desktop writes all-history peek totals
to `~/.cheaper/peek.json`; the gateway already serves it as `/peek`).

## Why it is built this way

* **Dormant by default.** In a plain browser (`cheaper dashboard`) there is no bridge:
  `acctBridge()` returns null and nothing touches the DOM. In the desktop app the bridge
  reports `enabled:false` until `CHEAPER_PAID_TIER=1` / `CHEAPER_ACCOUNT_API` is set (the Own a
  Square backend does not exist yet), and the tab stays out of `TABS`, so `#account` falls
  back to Dashboard like any unknown hash. Author CSS beats the UA `[hidden]` rule
  (`.navpill{display:inline-flex}`), hence the explicit `[hidden]{display:none !important}` set.
* **No gateway route.** The gateway is a local HTTP server; letting it read the desktop's
  keychain session would widen the reach of a refresh token. The bridge already crosses the
  boundary without the secret.
* **Print** drops the pane, badge and pitch: an email address is not report content.
* **No payment code.** Upgrade opens the Own a Square checkout in the user's own browser.

## Tests

* `cli/test/html.test.js` (account block): hidden-by-default structure; no card/processor/token
  names in the page; print rule; the single guarded bridge read; body/button/fee/pitch rendering
  for signed-out, free, paid, disabled; markup in an email is escaped; absent vs zero; a mount
  test driving `renderAccountUi/refreshAccount/initAccountUi` against a stub bridge and fake DOM
  (cold-start `#account` re-route, celebration revert, disabled removes the tab, a rejecting
  bridge never throws, only known `data-act` values dispatch).
* `tests/e2e/account.spec.js` (Playwright, real gateway, stub bridge via `addInitScript`): plain
  browser shows nothing; disabled bridge same; free and paid tabs; Upgrade/Manage reach the
  bridge; zero savings shows `$0.00` with no pitch; print; axe WCAG 2.1 A/AA in the project's theme.
* Real Electron: `cheaper-desktop/scripts/verify-account-electron.js` (manual).
