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

## The CLI: `cheaper login`, `logout`, `whoami` (design 8, errata D2)

Code: `cli/src/account/{config,help,pkce,client,loopback,store,index}.js`, three `case` lines and one help hook in
`cli/bin/cheaper.js`, and a call in `cli/src/uninstall.js`. CommonJS, Node >= 16 (`https.request`, `crypto.webcrypto`, no
global `fetch`).

| Rule | How it is kept | Test |
| --- | --- | --- |
| Closed until a base exists | `PACKAGED_BASE` is `''`. All three commands print "Cheaper accounts are not open yet. Everything works without one." and exit 0, with no network call, no child process and no file written. `--help` lists none of them and is byte-identical to a build that never heard of accounts | `account-config`, `account-bin` |
| The base cannot be redirected | `CHEAPER_ACCOUNT_BASE` is honoured only when it is exactly `https://account.cheaper.app` or `http://127.0.0.1:<port>` / `http://localhost:<port>`. Userinfo, paths, queries, fragments, other hosts or ports mean "closed", not "fall back". `CHEAPER_ACCOUNT=0` is a kill switch | `account-config` (33 hostile values) |
| No password anywhere | There is no password argument and no prompt; `login` never reads stdin. Any argument except `--no-browser` is refused **without echoing it** | `account-cli`, `account-bin` |
| PKCE S256, loopback | Client id `cheaper-cli`. One-shot `127.0.0.1` listener on an OS-chosen port; only `GET /callback` (compared on the raw request target, so `/%2e%2e/callback` is a 404); Host must be its own; `state` compared in constant time; first valid callback wins, then the port is closed; ten-minute lapse; the URL is never logged | `account-loopback`, `account-config` |
| Token only in the OS store | `store.js` talks to macOS `security -i`, Linux `secret-tool` or Windows PowerShell DPAPI through a child process that receives the secret **on stdin only**, never argv and never env. Every save and delete is read back. No file fallback, no `~/.cheaper/config.json`, no `dash.token` | `account-store`, `account-bin` e2e (shim logs argv, env and stdin of every call) |
| No OS store, no session | `login` stops before opening a browser ("This computer has no OS keychain ... Nothing was saved.", exit 1). A store that exists but refuses or lies about the write makes `login` **revoke the just-issued token** and exit 1 | `account-cli`, `account-bin` |
| Stable device | The non-secret `dev_` id is kept in `~/.cheaper/account/cli-state.json` (0700 dir, 0600 file, atomic, never through a symlink) and presented as `device.id` on the next sign-in. The client sends no label and no hostname | `account-cli`, `account-client`, `account-contract` |
| Lenient client | It validates only the fields it uses and ignores the rest (`plan`, `entitlements`, anything). Every sentence shown is the contract's fixed sentence for the error **code**; a server `message` is never echoed | `account-client` |
| `logout` | Best-effort 3-second revoke, then delete; works offline (exit 0, says where to revoke on the web). Never sends a stored token to an origin the client would not accept | `account-cli` |
| `whoami` | Local state only: email and "Email confirmed". No plan, tier or price. `--verify` is the one call to `GET /api/v1/me`; a 401 clears the stored sign-in (exit 1), a network failure keeps it (exit 1) | `account-cli`, `account-no-socket` |
| Uninstall | `cheaper uninstall` and `--purge` (also the synchronous programmatic purge the desktop uses) revoke best effort for 3 seconds when a sign-in exists and a base is in force, then delete the credential. A scoped `uninstall <component>` leaves it alone. Silent and offline otherwise | `account-uninstall` |
| Zero network | Measured with a socket spy preloaded into the real bin (positive control for connect, http, DNS, UDP and fetch): `install --all` opens **no** socket, with or without a base and with corrupt account files; `whoami` opens none; `peek --tagline` opens exactly one, a loopback connect to the local gateway on 8787 (peek's own health probe), never the account | `account-no-socket` |

`login` order: closed-base check, argument check, OS-store check, "already signed in" check, then PKCE, listener,
browser (or the printed address with `--no-browser`), token exchange, save-and-read-back, then the device id file.
Where the design said "`login` revokes the just-issued token when there is no OS store", the no-store case is
detected **before** the browser step (nothing is issued, so nothing needs revoking); the revoke path is the
store-exists-but-fails case.

Browser launch: `cli/src/account/opener.js`, not the shared `openurl.js`. That helper gives Windows `cmd /c start "" <url>`, and
`cmd` cuts the address at the first `&`; the authorize address has several, so a Windows sign-in would have opened an address with
no state or challenge. The account opener uses `rundll32 url.dll,FileProtocolHandler <url>` (one argument, no shell), `open` on macOS,
`xdg-open` elsewhere, and reports a missing launcher through a callback so the address is printed instead of crashing on an
unhandled `error` event. Tested with an injected `spawn` (`account-opener.test.js`); not run on Windows.

Windows: the DPAPI path (`ConvertFrom-SecureString`, an encrypted blob under `~/.cheaper/account/cli-credential.dpapi`,
bound to the Windows user) is implemented and tested with a fake PowerShell; it was **not run on Windows**. If PowerShell is
missing the CLI persists nothing.

Owner smoke test, per OS, at release time: `node scripts/account_keychain_smoke.js` (a real save, read, delete and read of
a throwaway item; prints PASS/FAIL per step, never a token). Until it has been run on an OS, that OS is `unverified`.

## Gateway isolation, G6 (design 10, errata D1)

`cli/assets/gateway/tests/test_no_account_in_gateway.py`. It scans every `*.py` under `cli/assets/gateway` outside `tests/`
(417 files, about 72,000 lines today) for exact account-specific patterns: an import of an account module
(`import account`, `from account`, `cheaper_account`, `account_client`), the literals `account.cheaper.app`, `chd_`,
`entitlement.json`, `.cheaper/account` and `cheaper-account`. For `*.html` and `*.js` under `app/` only the four literals apply; the
Account tab's bridge identifiers (`acctBridge`, `account(`, `subscription(`, `upgrade(`) are an explicit allowlist.
There is **no loose "account" word pattern** (it matches 20 files today, all meaning a provider account). A route check
asserts no decorator path in the gateway is account-shaped (`/login`, `/api/v1/me`, `/api/v1/token`, ...). The per-pattern match
counts are asserted to be zero, with a non-empty companion (more than 300 files and 50,000 lines scanned, named files present).
Calibration: planted fixtures under `tests/fixtures/` that every pattern must flag, a clean sample of real gateway vocabulary that
must flag nothing, a violation planted in a copy of the real tree that must produce exactly one hit, and one planted in a served
page. `tests/test_features.py` (every `Feature.tier` is `None`) is run with it.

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

### Linux CI, and what it taught (2026-12-21)

The first CLI commit (`52b31a4a`, merged as `37d7e5e3`) turned the Linux `CI` run red on four of this lane's own tests, read from
the run log with `gh run view 50978820257 --log-failed` and compared with the parent's run (`0332080a`, red only on the
pre-existing `layer_display_bases` test): the real-bin `uninstall` tests ran a FULL uninstall in an empty HOME, and on a Linux host
with no user systemd the `autostart` row cannot deregister (`systemctl --user is-enabled` answers "not-found"), so the whole command
exits 1 whatever this work does (`install.test.js` stubs `disable()` for the same reason). Fix forward: the real-bin tests name one
component (`uninstall --purge hook`, `uninstall cli`), and the all-components path is exercised on macOS only. The Windows
`CI (Windows)` workflow runs only the launcher and parity gates, not this node suite, so Windows portability of these tests
is by construction (platform guards on file modes and symlinks, relaxed refused-connection bounds, forward slashes in
`NODE_OPTIONS`), not by a run.

### CLI (final)

* 20 files, 409 tests, 409 pass, on heavy-run `--remote-only` (the ten `account-*` CLI files, the dashboard gate, and the importers
  and siblings of the files edited: `cli_help`, `install`, `autostart`, `tool_diet`, `gateway`, `freshness`, `uninstall_residue`,
  `stop_trippin`, `maintenance`). Dev Linux CI for the fix commit `97575809`: 1276 tests, 1274 pass, 1 fail, and that one is
  `every ledger basis a second-wave layer module on this tree writes has a display row and fits the ledger`
  (`layer_display_bases.test.js`), which fails identically at the control commits 89eb63d and `0332080a`: not this work.
* Mutation list (`node scripts/account_mutation_check.js --group cli`): **60 mutants, 60 killed, 0 survived**, each by the NAMED test.
  The control (unmutated copy, 125 tests) is green first.
  * `config.js` C1 packaged base filled, C2 loopback regex unanchored, C3 production base by prefix, C4 kill switch removed,
    C5 revoke timeout 30 s, C6 platform not mapped to the enum.
  * `pkce.js` P1 SHA-1, P2 `safeEqual` always true, P3 8-byte state.
  * `loopback.js` L1 state not checked, L2 path by prefix, L3 Host not checked, L4 not closed after the first callback, L5 code shape
    not checked, L6 no timeout, L7 any `error=` accepted.
  * `store.js` S1 save not read back, S2 clear not read back, S3 secret in argv, S4 secret in env, S5 a store claimed on an unsupported
    OS, S6 user name not escaped, S7 token shape not checked on read, S8 a plaintext file fallback.
  * `client.js` K1 Origin sent, K2 server message echoed, K3 no timeout, K4 revoke 401 not success, K5 device label sent, K6 extra field
    surfaced, K7 token shape not checked, K8 no body cap, K9 stored device id not sent, K10 unknown code echoed.
  * `index.js` I1 argument check removed, I2 no-store check removed, I3 failed save not revoked, I4 `whoami` always asks the server,
    I5 `logout` skips the delete, I6 revoke to an unvalidated origin, I7 closed-base check removed from `login`, I8 device id not kept,
    I9 token printed, I10 control characters not stripped, I11 `uninstallSignOut` ignores the base, I12 `clearCredentialSync` ignores the
    base, I13 a credential for another base accepted, I14 timeout branch removed.
  * `opener.js` O1 Windows through `cmd /c start`, O2 launcher error not handled, O3 attached launcher, O4 shared opener used.
  * wiring B1 help always lists the entries, B2 `whoami` case removed, U1 uninstall sign-out removed, U2 sign-out on scoped uninstalls,
    U3 purge path leaves the credential, Z1 spy records nothing, Z2 `install` opens a socket, Z3 `uninstall` opens a socket.
  * Equivalent mutant, replaced: `bytes || 32` in `pkce.js` (`generate()` always passes 32) was P3's first form and could not be killed;
    it now mutates the state size. L6 first "survived" by hanging the listener test until the runner's 240 s limit; the two
    listener-lifetime tests now carry their own 8 s timeout so a hang fails by name.
* Measured by the socket spy (positive controls for connect, http, DNS, UDP, fetch): `install --all` 0 sockets; `whoami` 0;
  `uninstall --purge` with no sign-in or no base 0, with a sign-in exactly 1 (the revoke); `peek --tagline` loopback connects only,
  one to 127.0.0.1:8787 with nothing listening there.
  **Errata D2 said `peek --tagline` opens no socket; it opens the one loopback probe of the local gateway that `peek` has always made
  (`cli/src/peek/tagline.js` health check). Nothing leaves the machine and the account is never contacted.**

### Gateway isolation G6 (this document's other half)

The test file, fixtures and mutation script are written and a stand-in run (`importlib`, every test function called by hand with a temp
directory for `tmp_path`) passed, but **no pytest run of `test_no_account_in_gateway.py` completed**: `heavy-run --local` waited about
56 minutes for room (this Mac's load stayed above 28) and exited 75, `NOT RUN`. The remote hosts have no pytest. Until it is run once,
treat G6 as written, not run: `heavy-run.py --local --reason acct-g6 -- python3 -m pytest cli/assets/gateway/tests/test_no_account_in_gateway.py
cli/assets/gateway/tests/test_features.py cli/assets/gateway/tests/test_dashboard_contrast.py`, then
`python3 scripts/account_g6_mutation_check.py` for its 11 mutants (also never run).

## App Development Mandate pillars

| Pillar | What this change does | Measured |
| --- | --- | --- |
| Speed (UI) | The billing gate is a pure function of one boolean; no extra request, no layout work. The Account tab paints with the rows it has, and the gated panel is simply not rendered | unverified: nothing measured |
| Reliability (UI) | Fail closed: a bridge that predates `upgradeAvailable`, or sends a lookalike (`"true"`, `1`), shows no billing UI instead of a broken one. Hidden elements carry no plan text | pinned by `account-dashboard-gate.test.js` (23 tests, 25 of 25 mutants killed) |
| Convenience | A signed-in user always has Manage account and Sign out; a skipped user is never nagged | N/A for prefill: nothing is known about a skipped user |
| Consistency | Same `esc()` for the email as every other dashboard string; the existing Account tab, bridge calls and print rule are unchanged; light and dark contrast tokens untouched (`test_dashboard_contrast.py` re-run) | contrast per theme not re-measured here: unverified |
| Speed (CLI service side) | `whoami` is local (zero requests); `login` makes one request after the browser step; every request has a hard timeout (8 s, revoke 3 s) | timings asserted in tests (revoke bounded at about 3 s); real-network latency unverified |
| Reliability (CLI) | Every failure ends in one fixed sentence and a non-zero exit where the user asked for something that did not happen; logout and uninstall work offline; a store that lies is caught by the read-back | covered by tests, no real Windows or real keychain run |
| Consistency (CLI) | One contract, vendored and pinned by sha256; messages are the contract's own sentences | drift tests |
| Redundancy | The account is on no critical path: nothing in the gateway, install, peek or uninstall requires it (spy-measured) | measured: zero sockets for `install --all`; one loopback probe for `peek --tagline` |

## What was not verified

* `tests/e2e/account.spec.js` was updated but **not run** (Playwright is not run from this lane).
* The dashboard was not rendered in a real browser or in the desktop window (D3: unverified, not run).
* The CLI was never run against a real account service (none is deployed) or a real browser. The fake service implements the
  contract's native routes; `/authorize` and the Connect page belong to cheaper-web.
* The OS credential tools: a real `security -i` accepted the exact `add-generic-password -U -a "..." -s "cheaper-account" -w "..."`
  form on this Mac, **by accident**: a probe meant to be side-effect free created one throwaway item (fake value, account
  `a b`) in the login keychain, which was found and deleted straight away (verified gone). That proves the write syntax
  and the quoting. It does **not** prove the read-back (`find-generic-password -w` of a stored secret) end to end, nor `secret-tool`
  on Linux, nor DPAPI on Windows. `scripts/account_keychain_smoke.js` is the owner's per-OS check; until it passes on an OS, that OS is
  `unverified`.
* Windows: no Windows machine was used; `cli/test/helpers/fake-keychain.js` emulates the PowerShell side only.
* `tests/e2e/account.spec.js` (Playwright) and any real-window or real-browser rendering of the dashboard.
* `cli_help.test.js` has one failing test, `README's Commands section documents every command in HELP` (README lacks a
  `maintenance` row). It also fails at the control commit 1838524 (no account code), same test name and message. It belongs to the
  maintenance lane; this lane does not edit `README.md`.
