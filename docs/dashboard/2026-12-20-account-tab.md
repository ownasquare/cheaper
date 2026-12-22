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
| Pitch line | `#pitchLine` above the basis line | Free + signed in + a measured saving: "Adaptive routing could have saved you $X a month (estimate)." plus "That is what routing already saves on the free plan, not what Saver adds." and, only if the bridge supplies a price, "Saver is $19 a month." **There is no "pays for itself" claim:** the figure is what the free plan already saves, so crediting it to Saver would overstate the paid plan, and `cheaper-web`'s pricing page says the same. A legacy `paysForItself` field from an older desktop is ignored. There is no default price in the page, because the billing contract belongs to `cheaper-web` |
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

## Verification (2026-12-20)

| Layer | Result |
| --- | --- |
| `cli/test/html.test.js` | 144/144 (15 account tests). 13 dashboard mutants, each killed by a named test; baseline 14 account tests passing. |
| Real Electron + this dashboard + the real gateway, stubbed keychain and Own a Square | 14/14: bridge present on the remote gateway page; `cheaper://account` routes to the tab; badge Free; Upgrade opens the checkout with the account id and no token; fee card shows $40.00/month for $480/yr of peek savings. Screenshots inspected. |
| `tests/e2e/account.spec.js` (Playwright 1.60.0 against Chromium 1223, real gateway, stub bridge) | 18/18 in `desktop-dark` and `desktop-light`. |

A defect the real run found, fixed on the desktop side (`cheaper-desktop` 455bee8): a scan of zero
calls rendered "$0.00" estimated savings under this page's own "No dollar figure is claimed"
banner. Zero calls is now "no figure".

**Pre-existing, not caused by this change:** `tests/e2e/a11y.spec.js` fails in `desktop-light` on all
four existing tabs (`color-contrast`, `#provenance > b:nth-child(2)`, the red "catalog is over 45
days old" text). A control run at the unmodified base `53727da` fails identically (same rule, same
node, 4/4 tabs); it depends on the date (the catalog is dated 2026-09-09). The Account spec scopes
its axe scan to its own elements and asserts `color-contrast` was evaluated on them.

**Not verified:** the Own a Square API (assumed; another session is settling the contract), a
packaged app, real keychain access, and the other Playwright projects (tablet/mobile) for the new spec.

## Update 2026-12-21: the billing gate (optional Cheaper account, lane C)

The optional email account (`docs/account/2026-12-21-account-overview.md`) makes the Account tab reachable
by a signed-in user before billing exists. Billing belongs to `cheaper-web` (alignment board rule 3, Gate 1 is
holding), so the account service sends no plan, tier or entitlement, and this page must not offer an Upgrade
with nothing to buy.

**What changed in `cli/assets/gateway/app/dashboard.html`.** A new bridge-view field, `upgradeAvailable`
(named in the contract's `bridge_view` block), gates every billing-shaped piece. It must be the boolean `true`:
absent, `false`, `"true"` and `1` all mean hidden.

| Piece | `upgradeAvailable` absent or not `true` | `upgradeAvailable === true` |
| --- | --- | --- |
| Account tab rows | Email | Email, Plan, Renews (as before) |
| Account tab buttons, signed in | **Manage account** (bridge action `manage`, opens the account page), Sign out | Upgrade to Saver (free) or Manage plan (paid), Refresh subscription, Sign out (as before) |
| Tier badge (`#tierBadge`) | hidden | Plan name, amber when paid (as before) |
| Header Upgrade pill (`#upgradeBtn`) | hidden | signed-in free user (as before) |
| Pitch line (`#pitchLine`, carries a price) | hidden | signed-in free user with a saving (as before) |
| Savings-vs-fee panel (`#feePanel`) | hidden, and the card is not rendered | free (upgrade open) or paid (as before) |
| Signed out (skipped) | Not signed in. Free-tier analytics work without an account. + Sign in | same: nothing billing-shaped for a signed-out user even with the flag on |

An absent `tier` means free (`acctTier`). The page reads no `plan`, `entitlements` or `price`. The Account tab
note now reads "Your savings figures are computed on this computer from your local chat logs. Signing in tells
Cheaper who you are; your figures stay on this computer unless you turn on sync." and lives in its own
`#accountPrivacy` element in the Account panel, so it stays visible while `#feePanel` is hidden. The fee panel
keeps one sentence, "Payment happens in your browser; this app never sees card details.", and names no provider.

**Not edited here (release-time).** The "Nothing is sent anywhere" sentences (dashboard auth wall and the
gateway's 401 page in `app.py`) and `README.md` are true until an account can sync; they change in the release
that fills the base constant (checklist in the overview doc).

**Tests.** `cli/test/account-dashboard-gate.test.js` (pure helpers, the page's own `renderAccountUi` mounted
against a stub bridge, copy pins, contract `bridge_view` pin); `cli/test/html.test.js` account block (fixtures that
expect billing UI now carry `upgradeAvailable: true`); `tests/e2e/account.spec.js` (billing off, skipped, lookalike
values, plus the old tests with `upgradeAvailable: true`). Mutation results: overview doc.
