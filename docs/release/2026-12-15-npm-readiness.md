# npm release readiness: `cheaper` (checked 2026-12-15, not published)

Status: **NOT_VALIDATED for publish**. Nothing was published and the version was not
bumped. The user decides when to release. This file records what was checked against the
packed tarball, what blocks a publish today, and the checklist for the next version.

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

- [ ] The lanes are merged on `origin/dev` and named in the CHANGELOG:
  - [ ] **Desktop app** (`wt/desktop-app`)
  - [ ] **CLI ASCII report** (`wt/terminal-report`, `cli/src/peek/render.js`)
  - [ ] **Providers**: router and pricing coverage (`wt/provider-coverage`, `wt/catalog-refresh`)
  - [ ] **Harnesses**: adapters, landed on `origin/dev` as `8c9df97`; coverage (`wt/harness-coverage`)
  - [ ] **Dashboard proof**: this lane, `wt/dashboard-proof`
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
      `npx playwright test -c tests/e2e/acceptance/acceptance.config.js`
      (through heavy-run; set `CHEAPER_ACCEPT_CHANNEL=chrome` if Playwright's Chromium
      revision is not downloaded). Inspect every screenshot in
      `.playwright-shots/acceptance/`.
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
