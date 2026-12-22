# Optional Cheaper account: the cheaper-app side (lane C)

Branch `claude/optional-account-b6d055`, 2026-12-21. Inputs: the design (`account-design-final.md`,
sections 7.6, 8, 10, 12, 13.4, 14, 16), the critic's errata (`account-build-errata.md`, sections A and D;
**it wins over the design**) and the contract
(`cheaper-web` `docs/account/account-contract-v1.json`, vendored byte for byte at
`cli/test/fixtures/account-contract-v1.json`, sha256
`85e959c877dea518c9b11b5ef0a6952cb6a6872192879fb86996887d00ae7b7f`, from cheaper-web `origin/dev` 085ca8d).

Cheaper keeps working with no account. The account only keeps a savings history (opt-in, counts only,
phase 2) and will unlock paid features later. Nothing in this repo requires one.

## The whole picture across the three repos

| Repo | What it owns | State in this build |
| --- | --- | --- |
| `cheaper-web` | The account Worker (`account.cheaper.app`), the contract JSON, the privacy page | Contract landed (085ca8d). Worker lane in progress. Nothing deployed. |
| `cheaper-desktop` | The first screen, loopback sign-in, safeStorage vault, the bridge view the dashboard reads, the tray row | Lane D. The packaged base constant is the empty string. |
| `cheaper-app` (this repo) | The dashboard billing gate and copy, the CLI `login`, `logout`, `whoami`, the gateway isolation test | This document. The packaged CLI base constant is the empty string. |

The gateway never sees an account token and has no account route, field or import (`Feature.tier` stays
`None`; `tests/test_features.py` asserts it). The G6 test (`cli/assets/gateway/tests/test_no_account_in_gateway.py`)
fails if that changes.

## What is visible when (invariant S10)

| Situation | Dashboard | CLI | Network |
| --- | --- | --- | --- |
| Packaged base empty (this build) | Account tab hidden (desktop bridge reports `enabled:false`), no pill, badge, pitch, plan or fee card | `login`, `logout`, `whoami` print "Cheaper accounts are not open yet. Everything works without one." and exit 0; help does not list them | none |
| Base filled, user skipped or signed out | Account tab: "Not signed in. Free-tier analytics work without an account." and Sign in | `whoami`: "Not signed in. Everything works without an account." | none |
| Base filled, signed in, `upgradeAvailable` absent (every build until web ratifies billing) | Email, **Manage account**, Sign out, the privacy sentence. No Plan row, badge, Upgrade pill, Upgrade button, Manage plan, price or fee card | `whoami`: email and verified state | `whoami --verify` calls `GET /api/v1/me` |
| `upgradeAvailable === true` | The billing pieces appear exactly as before this work | n/a | n/a |

`upgradeAvailable` is a UI capability flag in the contract's `bridge_view` block. It is absent in this build.

## Dashboard gate (design D1, errata A1/D3)

`cli/assets/gateway/app/dashboard.html` shows the Plan row, the header Upgrade pill, "Upgrade to Saver",
"Manage plan", the tier badge, the pitch line (it quotes a price) and the savings-vs-fee panel **only**
when the bridge view says `upgradeAvailable === true` (the boolean; `"true"` and `1` do not count). The page
works without `tier`, `plan` or `entitlements`: an absent tier means free (`acctTier`). The fee card and the
payment sentence moved into their own panel (`#feePanel`, hidden in the markup). The edited Account tab
sentence now sits in the Account panel (`#accountPrivacy`), so it stays visible while the fee panel is hidden.

Tests: `cli/test/account-dashboard-gate.test.js` (new) lifts the page's own functions and runs them; the
account block of `cli/test/html.test.js` keeps its old assertions with `upgradeAvailable: true` added to the
fixtures that expect billing UI. Playwright: `tests/e2e/account.spec.js` (not run, see below).

## Copy table (design 13.4, with the errata's timing)

| Where | Today | Status |
| --- | --- | --- |
| `dashboard.html` Account tab note | "Your savings figures are computed on this computer from your local chat logs. Signing in tells Cheaper who you are; your figures stay on this computer unless you turn on sync." | **Changed now.** True with and without an account. Pinned by `copy: the Account tab sentence`. The sentences it replaced ("never uploaded", "read-only fetch ... from Own a Square") are pinned absent. |
| `dashboard.html` fee panel | "Payment happens in your browser; this app never sees card details." | **Changed now**, inside the gated panel; names no provider. |
| `dashboard.html` auth wall | "Nothing is sent anywhere — the token never leaves this machine." | **Waits** (release time). True until an account can sync. |
| `cli/assets/gateway/app/app.py` 401 page | "Nothing is sent anywhere — the token never leaves this machine, and neither does any of the data behind it." | **Waits** (release time). Copy only, no logic, when it changes. |
| `README.md` ("100% local", "free, local, and MIT-licensed") | unchanged | **Waits** (release time). |
| `cli/src/peek/index.js`, `cli/src/peek/tagline.js` ("WITHOUT sending anything anywhere") | unchanged | **No edit, ever for this work**: still true for `peek`. Not touched (board rule 2). |

## Release-time checklist

Do these in the release that fills the base constants, not before. A test (`copy: the "Nothing is sent
anywhere" sentences are NOT edited yet`) fails if this list is deleted or the dashboard sentence is edited early.

1. Fill the packaged base constant in the desktop (`cheaper-desktop` `src/account/config.js`) and in the CLI
   (`cli/src/account/config.js`, `PACKAGED_BASE`). Only after cheaper-web has deployed the Worker and the
   owner has read back `/api/v1/health` and a full sign-up, authorize, token, me, revoke on staging then
   production.
2. Change the "Nothing is sent anywhere" sentences to the account-aware wording
   (`cli/assets/gateway/app/dashboard.html` auth wall and `cli/assets/gateway/app/app.py` 401 page):
   "This token never leaves this computer. The dashboard and the gateway send no usage data anywhere; the only
   exception is account sync, which is off unless you sign in and turn it on." Only in the release that ships
   sync; if sync is not in that release, leave the sentences alone (they are true). Update the pin in
   `cli/test/account-dashboard-gate.test.js` in the same commit.
3. `README.md`: add "with an optional account" where it says "100% local" and "free, local, and MIT-licensed",
   and say that usage leaves the computer only if the user signs in and turns sync on. `cli/test/cli_help.test.js`
   syncs the README Commands section with `--help`: add rows for `login`, `logout`, `whoami` in the same commit
   (they are in `--help` only when the base is non-empty, so the README rows are a release-time edit too).
4. Do not edit the tagline files (`cli/src/peek/tagline.js`, `cli/test/tagline.test.js`): the tagline gate stays
   disengaged; "WITHOUT sending anything anywhere" is still true for `peek`.
5. Link the privacy page (`https://cheaper.app/privacy`, cheaper-web) from the account pages; confirm the CLI
   prints no URL other than the account origin.
6. Real-window checks (cheaper-desktop): welcome buttons, Enter and Escape, deep link, second instance.
7. The owner's keychain smoke test on each OS the CLI claims: macOS `security -i`, Linux `secret-tool`, Windows
   DPAPI. See "What was not verified".
8. Re-vendor the contract if cheaper-web changed it: `git show origin/dev:docs/account/account-contract-v1.json`
   into `cli/test/fixtures/account-contract-v1.json`, then update the sha256 pin in
   `cli/test/account-contract.test.js` (the drift test fails until both move together).

## Mutation checks

`scripts/account_mutation_check.js` copies only the files a test reads into a temp directory, applies one
mutant, and requires the NAMED test to fail. The control (unmutated) must be green with a non-zero test count
first. Run it on a remote heavy-run host (node only):
`heavy-run.py --remote-only --reason acct-mutation -- node scripts/account_mutation_check.js`.
Results are recorded under "Results" below.

## Results

### Dashboard gate and copy (2026-12-21)

* `node --test cli/test/html.test.js cli/test/account-dashboard-gate.test.js cli/test/layer_display_bases.test.js cli/test/layer_savings_panel.test.js`
  on heavy-run `--remote-only`: 228 tests, 227 pass, 1 fail. The one failure is
  `every ledger basis a second-wave layer module on this tree writes has a display row and fits the ledger`
  (`cli/test/layer_display_bases.test.js`). **Control:** the same file at the detached base commit 89eb63d (no change
  of mine in it, `feePanel` count 0) fails the same test with the same two messages (`structured_output` basis has no
  row; `tool_result_cache` basis is 42 characters). Not caused by this work; it is in the second-wave layer ledger.
* `account-dashboard-gate.test.js` alone: 23 tests, 23 pass (the mutation control).
* Mutation list (`node scripts/account_mutation_check.js --group dashboard`): **25 mutants, 25 killed, 0 survived.**
  D1 gate opens for anything; D2 truthy instead of boolean; D3 upgradeOpen without the gate; D4 paidPlan without
  the gate; D5 pill un-hidden for any signed-in user; D6 pitch not gated; D7 fee panel always on; D8 panel hidden
  flag dropped; D9 disabled bridge leaves the panel; D10 panel CSS removed; D11 fee card rendered while hidden;
  D12 non-string tier counted as a plan; D13 Plan row always; D14 badge not gated; D15 Refresh not gated;
  D16 Manage account relabelled; D17 email not escaped; D18 a bridge_view key no longer read; D19 and D20 Account
  tab sentence changed or "never uploaded" restored; D21 provider named in the fee panel; D22 signed-out sentence
  changed; D23 the auth-wall sentence edited early; D24 release checklist deleted; D25 plan name left in the
  hidden badge. Each kills a named test (see the script).
* A defect the new test found in my own first version: the hidden badge still carried the plan name as text.
  Fixed (`badge.textContent` is emptied when the badge is hidden) and mutant D25 pins it.

## What was not verified

* `tests/e2e/account.spec.js` was updated but **not run** (Playwright is not run from this lane).
* The dashboard was not rendered in a real browser or in the desktop window (D3: unverified, not run).
