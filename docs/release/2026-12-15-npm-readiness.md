# npm release readiness: `cheaper` (checked 2026-12-15, not published)

Status: **NOT_VALIDATED for publish**. Nothing was published and the version was not
bumped. The user decides when to release. This file records what was checked against the
packed tarball, what blocks a publish today, and the checklist for the next version.

## Update 2026-12-26: the acceptance run now exists on `dev` and passes

This file and the acceptance run were written on 2026-12-15 on `wt/dashboard-proof`, were never run, and were
not ported when that branch's other work was (recovery ledger, 2026-12-22: "Not ported: its clean-install
acceptance run"). They are on `origin/dev` now. The tables below are still the 2026-12-15 observations: the
registry version, tarball size and file counts were **not re-checked** on 2026-12-26.

- **Result, `origin/dev` `2416edc1`, run through heavy-run on this Mac:** `9 passed, 15 skipped` in 24.6 s, exit 0. The 15
  skipped are by design (the data checks and the auth checks run in the `desktop-light` project only). The run
  installs the packed tarball into a throwaway HOME, starts the gateway against a recording upstream and checks
  the figures against `model_prices.json`.
- **It can fail.** With `CHEAPER_ACCEPT_MUTATE=1` (the expected saving shifted by a cent) the same commit gives
  `7 failed, 2 passed, 15 skipped`: the `/metrics` saving, the tagline line and the dashboard figures in all four
  projects fail; the tarball and routing checks, which read no dollar figure, pass.
- **Fixes the run needed against current `dev`** (each is the test catching up, none is a product defect found):
  `playwright` was not installed for this repo (it now comes from a dependency folder outside the checkout through
  `NODE_PATH`); the first call was over `claude-haiku-5-5`'s long-context threshold (100,000 tokens) so it is now
  90,000; the gateway's front door asks the provider `GET /api/hello` twice at start (cli/src/front_door.js), which
  the recording upstream now answers and the spec bounds at two; the gateway does not forward `x-session-id`
  (`app.py` `_FWD_EXACT`), so the spec asserts it does not reach the provider instead of asserting it does; a call is
  "kept" by tier, not by model id, because the router now serves the in-tier 5.5 version (`claude-opus-5` to
  `claude-opus-5-5`), and the two hard calls must keep their tier and no call may cost more than the model asked for;
  the teardown now waits for the gateway and watches for a late writer (the front door wrote `runtime.json` about a
  second after `gateway stop` returned) and fails if the sandbox survives.
- **One flake seen, not explained:** one run on a busy machine (6.5 minutes against 25 seconds) timed out waiting for
  the mobile dark-mode Logs table to show 6 rows; the same step passed in every other run. Cause **unverified**.
- **Not covered:** Windows and Linux, a published package, Node 16 and 18 (Node 20.19.4 only), a real provider.

## What was observed

All observations are from `npm pack` of `cli/` on branch `wt/dashboard-proof`. The branch was cut
from `origin/dev` `c35196e` and later merged with `8c9df97`, which includes harness-adapters.

| Check | Result | Evidence |
| --- | --- | --- |
| Registry `latest` | `0.4.2`, author `Beladed`, modified 2026-08-19 | `npm view cheaper` |
| Version on `dev` | `0.4.2`, the same as the registry | `cli/package.json` |
| Tarball | 72 files, 553,169 bytes packed, 1,684,686 bytes unpacked | `npm pack --dry-run --json` |
| `bin/cheaper.js` shipped | yes | pack file list |
| Gateway shipped | yes: 13 `assets/gateway/app/*` files (`*.py`, `dashboard.html`, `report.html`, `chart_primitives.js`, `model_prices.json`), plus `requirements.txt` and `.env.example` | pack file list |
| Plugin assets shipped | yes, 12 files under `assets/plugin` | pack file list |
| Tests, scripts, `.db`, tokens shipped | none | pack file list; also asserted by the acceptance test |
| README in package | **no**: `cli/` has no README, so the npm page shows no readme | pack file list |
| LICENSE in package | **no**: `license: MIT` is declared but no LICENSE file ships | pack file list |
| `repository` / `homepage` / `bugs` | **absent** from `cli/package.json` | file read |
| `engines.node >= 16` | no Node 18-only API found by grep (`fetch(`, `structuredClone`, `AbortSignal.timeout`, `findLast`, `toSorted`). Grep cannot prove compatibility; **unverified** on Node 16 | grep |
| Clean install from the tarball | see the acceptance run below | `tests/e2e/acceptance/` |

## What blocks a publish today

1. **The version is already taken.** `0.4.2` exists on the registry, so `npm publish` would
   be rejected. The next release needs a bump. Choose `0.5.0` if it includes the lanes
   listed below, since those add features.
2. **README and LICENSE are missing from the package.** Either copy the root `README.md` and
   `LICENSE` into `cli/` at release time, or add them to `files` through a prepack step. A
   package page with no readme is the first thing a new user sees.
3. **No `repository` field.** npm shows no source link, and provenance (`--provenance`)
   requires one.

## Checklist for the next version

Run every step against the exact commit being released, after the lanes below have landed
on `origin/dev`:

- [ ] The lanes are merged on `origin/dev` and named in the CHANGELOG (landed on `dev` on 2026-12-22 under spec 001
      per the recovery ledger; whether each is named in the CHANGELOG was not checked on 2026-12-26):
  - [x] **Desktop app** (`wt/desktop-app`), as `cheaper desktop` (`cli/src/desktop.js`)
  - [x] **CLI ASCII report** (`wt/terminal-report`), as `cheaper report` and `cheaper estimate`
  - [x] **Providers**: router and pricing coverage (`wt/provider-coverage`, `wt/catalog-refresh`)
  - [x] **Harnesses**: adapters (`8c9df97`) and coverage (`wt/harness-coverage`)
  - [x] **Dashboard proof**: local use needs no token (`wt/port-auth`, `0b5042a7`) and this acceptance run
- [ ] `cli/package.json` version is bumped on a release branch, not on `dev`, and is greater
      than the registry `latest`.
- [ ] README, LICENSE and `repository` / `homepage` / `bugs` are added (blockers 2 and 3).
- [ ] The `npm --prefix cli test` gates pass: `sync-prices --check`, `check-period-parity`,
      `check-policy-parity`, `node --test test/` and `--help`. Use blast-radius selection
      for day-to-day work; a release gets this one run.
- [ ] `python3 -m pytest cli/assets/gateway/tests -q` passes.
- [ ] **The acceptance test passes against the release commit.** It packs, installs into a
      clean HOME, routes traffic through a recording upstream, checks the numbers against
      `model_prices.json`, and renders the dashboard in light and dark at desktop and mobile
      widths:
      `playwright test -c tests/e2e/acceptance/acceptance.config.js`
      (through heavy-run, `--local`: it needs the python user-site and a local gateway; set
      `CHEAPER_ACCEPT_CHANNEL=chrome` if Playwright's Chromium revision is not downloaded; set
      `CHEAPER_ACCEPT_ROOT` to a folder outside the repo to keep the screenshots and failure traces).
      The screenshots go to `$CHEAPER_ACCEPT_SHOTS` (default: next to the sandbox, outside the repo),
      not into the checkout. Inspect every one. This checkout has no `node_modules`; on 2026-12-26 the
      run used `@playwright/test@1.60.0` from a folder outside the checkout through `NODE_PATH`.
- [ ] The acceptance test still fails when `CHEAPER_ACCEPT_MUTATE=1` is set, which proves
      the checks can fail.
- [ ] `npm pack --dry-run --json`: the file list matches this document; no tests, `.db`,
      tokens or `.env` files; the size is within 10% of 553 KB unless explained.
- [ ] `npm publish --dry-run` from the release commit.
- [ ] **Owner decision:** run `npm publish` (with `--provenance` if CI publishes).
- [ ] After publishing, in a clean HOME, run `npm i -g cheaper@<new>`,
      `cheaper --version`, `cheaper install gateway cli --harness claude-code` and
      `cheaper dashboard`. The dashboard must open with figures and no auth wall.
- [ ] Tag the commit and push the tag.

## Not checked here

- Windows and Linux installs. The acceptance run is macOS-only.
- Node 16 and 18 at runtime. Only the local Node 20 was exercised.
- `npm publish --dry-run`, because it needs registry auth context; not run.
