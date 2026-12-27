# Tasks: Cheaper release readiness

**Input**: [spec.md](spec.md), [plan.md](plan.md). Goal, why, where and definition of done: spec.md, "The brief" and "Definition of done".

**Corrected 2026-12-24** for newer decisions of the owner: T011, T012, T043 and T050. Reasons: spec.md, FR-006 and FR-022.

**Format**: `T001 [P] (requirement) title`. **[P]**: can run beside the other tasks of its phase once its *Needs* are done, because no other open
task edits its files. No task has been started.

**Who**: one `spec-implementer` (Sonnet, medium effort) per task; *high* where marked. A finished test that only has to be run goes to `test-runner`; a
failure comes back to the implementer. Tasks marked **Owner** are never done by an agent.

## Rules for every implementer

- Sparse worktree under `/Volumes/General-Cache/worktrees/ownasquare/<repo>/<task>`, cut from `origin/dev`. No branch older than the 2026-12-24 rewrite.
- Read the alignment board on `origin/dev` first. Use `git -C` and absolute paths; push as its own command; never force.
- Write the test and see it fail. Commit source, test and document together, land them on `origin/dev`, then run the tests at that commit and fix forward.
- Tests by blast radius through `heavy-run`, with explicit paths. Gateway tests run with an empty `CHEAPER_FEATURES_FILE`. Never Cypress.
- cheaper-app and cheaper-desktop are public: no spend figure, account id, email address or secret.
- **Do not start or build an Electron app on this Mac**, not even with `npm start` or a smoke script, until T030 has delivered a signed and notarized build. macOS called the
  pinned version malware. Use the plain-Node tests here and GitHub's machines for real windows.
- Never: npm publish, a deploy, a Cloudflare or payment-provider write, a move of `main`, a tag, a purchase, a new account.
- **Done** always includes: test passed at the landed commit, document written, worktree removed without force. Report what was not verified.

Paths without a repository name are in cheaper-app. `GW` stands for `cli/assets/gateway`.

## Phase 0: green base

- [ ] **T001** (FR-002) *high* Is `freq_reorder` slow, or is the runner? Files: `GW/tests/test_freq_reorder_spec.py`, `GW/app/freq_reorder.py` (only if slow),
  `GW/tests/conftest.py` or the pytest configuration for the `wallclock` marker, `.github/workflows/ci.yml`, `docs/ci/2026-12-24-wall-clock-tests.md`.
  - Do: plan.md, Phase 0, steps 1 and 2, for this test.
  - Test: the partner test fails when the module is given a planted quadratic loop.
  - Done when: both timings are in the document, the limit is still 200, and one CI run is green.
- [ ] **T002** (FR-002) The same for every other wall-clock assertion. Needs: T001. Files: the test files that `scripts/check-wallclock-tests.py` (new) lists,
  `GW/tests/test_wallclock_marker.py` (new), the same document.
  - Test: the check finds a planted unmarked assertion, and reports how many files it read; 0 files is a failure.
  - Done when: the check lists none unmarked. Expect 18 or more.
- [ ] **T003** (FR-001, FR-003) Every CI step reports. Needs: T001. Files: `.github/workflows/ci.yml`, `cli/test/ci_workflow.test.js` (new), `docs/ci/`.
  - Test: the workflow file is read; every step after the installs has the condition. Then one run on a branch with a gateway test broken on purpose shows a
    browser result. Delete that branch's change afterwards; never land it.
  - Done when: that run's id is in the document.
- [ ] **T004** [P] (FR-004) Rescue `wt/tray-savings` (cheaper-desktop). Files: none changed; push the branch as `rescue/tray-savings-2026-12-15`.
  - Check first: `git log origin/dev..wt/tray-savings` holds 3 commits and nothing credential-shaped or personal, because the repository is public.
  - Test: `git ls-remote origin` shows commit `1c32e1b`. Document: a new row for spec 005 on the alignment board, which has none yet. Tell 008's thread.
  - Status 2026-12-27 (spec 009 T040, not ticked): the three commits were read and hold nothing credential-shaped or personal, but the push was refused by this Mac's command guard (exit 77) and `ls-remote` on cheaper-desktop shows no `rescue/` branch. The owner or the coordinator runs `git push origin refs/heads/wt/tray-savings:refs/heads/rescue/tray-savings-2026-12-15` in cheaper-desktop.
  - Done when: it is on `origin`. Do not merge it and do not remove its worktree.
- [ ] **T005** (FR-001) Three green runs. Needs: T001 to T003. `test-runner`: start the CI workflow again on the same commit until there are three results.
  - Done when: three run ids, all green, no step skipped. A red one goes back to an implementer with the test's name.

## Phase 1: honest features

- [ ] **T010** [P] (FR-008) *high* Common run for all connected features. Files: `GW/tests/test_every_feature_conformance.py` (new), `GW/tests/fixtures/conformance_conversation.json`
  (new, made up), `docs/release/feature-conformance.md`.
  - Do: plan.md, Phase 1, first point. Use `scripts/scorecard/strict_provider.py` as it is.
  - Test: planted features that change a byte in shadow, that raise, and that damage a request are each caught. The count checked equals the registry's connected count.
  - Done when: the document lists each feature as acted, stood down with the reason, or nothing to do; each failure has its own follow-up line.
- [ ] **T011** [P] (FR-006, FR-007) Release gate. Files: `GW/tests/test_release_feature_gate.py` (new), `docs/release/feature-exceptions.json` (new, an empty
  list: `tool_diet` needs no exception since 2026-12-24), `docs/release/feature-gate.md`.
  - "Has a pass" means a valid proof record as 007 defines it. Until those records exist the list is empty, so every such feature must be off. Take the list of such features from 007 when it lands; before that,
    every connected feature whose record does not say lossless, `tool_diet` included.
  - Test: a planted feature that is on without evidence fails the gate. Done when: green on `dev` with no exception.
- [ ] **T012** (FR-006) Check that `tool_diet` only watches by default. Needs: T011. Files: none; the change landed on 2026-12-24 as `4d9df89b`, with its tests and document.
  - A pass from 007 does not switch it on: that needs a new decision of the owner.
  - Test: `test_features.py`, `test_tool_diet*.py`, `test_layer_kit.py`, run by `test-runner`. Done when: they pass at the candidate and the gate has no exception.
- [ ] **T013** (FR-005) First real Claude conversation on the candidate. Needs: 002 T082's own needs; T022. **This is 002's task**, listed here so that it is not
  forgotten. The owner agrees first, as 002 asks. It runs at the commit that T071 is about to freeze; T071 has it run again if that commit moved.
  - Test: SC-003. Done when: `docs/scorecard/<date>-first-real-run.md` names the candidate commit, with yes or no answers and no usage figure.
- [ ] **T014** (FR-031) One real client run per "routes" tool that is free to run on this Mac. Needs: T052. Files: `scripts/harness-proof/run.mjs` (new), `docs/harnesses/2026-12-24-client-runs.md`,
  `cli/src/harnesses.js` (a `tested` field), `cli/test/harness_coverage.test.js`.
  - Candidates by our matrix: Copilot CLI, OpenCode, Pi, Continue, Aider, Zed, Cline, Qwen Code. Use only what is installed; install and sign in to nothing.
    Stand-in provider only, temporary home, no real key.
  - Test: the recorded request of each reached the gateway. Done when: each tool is "tested" with a date and version, or "not run" with the reason.

## Phase 2: npm candidate

- [ ] **T020** [P] (FR-009, FR-011, FR-012) Package facts. Files: `cli/package.json`, `cli/package-lock.json` if present, `GW/requirements.txt`, `requirements-dev.txt` (new, at the root),
  `.github/workflows/ci.yml` (the install line; after T003), `.github/workflows/publish-cli.yml` (the wrong name only), `cli/test/release_package.test.js` (new), `docs/release/npm-package.md`.
  - Version 0.5.0; repository `github.com/ownasquare/cheaper`, homepage `cheaper.app`; `pytest` out of what users install. Also `GW/requirements-lock.txt`
    (new) and `GW/Dockerfile`. Which file is for whom: plan.md, Phase 2.
  - Test: packs the package and checks the file list against rules: no tests, no fixture, no key-shaped file, nothing outside `files`, all catalog modules present.
  - Done when: the test is green, and fails if `pytest` or a test file is put back.
- [ ] **T021** (FR-010) Take in the refreshed catalog. Needs: 006. Files: none here if 006 landed on `dev`. Test: `node cli/scripts/sync-prices.js --check` and 006's own tests at
  the candidate. Done when: the packed `model_prices.json` carries 006's date. If 006 is late, use plan.md, "Risks".
- [ ] **T022** (FR-011) *high* Packed-file test on three systems. Needs: T020. Files: `scripts/release/packed-smoke.mjs` (new), `scripts/release/test/packed-smoke.test.mjs` (new),
  `.github/workflows/packed-smoke.yml` (new; runs on a push to a branch named `candidate/*`, no secret, no publish), `docs/release/packed-smoke.md`.
  - Two runs each: empty home, and upgrade from the published 0.4.2 with settings and history. Check processes, files and ports after uninstall.
  - Test: a package with a missing module is caught. Done when: three systems with Node 16 and a current Node have a result, and the document gives the run ids. Whatever fails
    gets its own task.

## Phase 3: desktop (cheaper-desktop)

- [ ] **T029** (FR-040) *high* **First task of this phase, release blocker**: current Electron. Files: `package.json`, `package-lock.json`, `main.js`, `preload.js`, `src/**` (only what
  the change breaks), `scripts/check-electron-support.js` (new, with a saved copy of the schedule and its date), `scripts/fix-electron-signature.js` (remove if no longer
  needed), `.github/workflows/release.yml` (run the check), `docs/desktop/electron-upgrade.md`.
  - Do: plan.md, "Electron before anything else". Installing the package downloads Electron: install without its post-install script here, and let GitHub's machines fetch it.
  - Test: the check fails for 31 and for a version past its end date. All of `npm test`. On GitHub's three systems the app starts, answers `/healthz` and draws its first
    window.
  - Done when: that run is green and its id and pictures are in the document.
  - Status 2026-12-27 (spec 009 T044, not ticked): the code part landed in cheaper-desktop (`39e6096`, `14eb371`, `99cd916`: Electron 45.8.2, the support check with a saved schedule, Node 22, macOS 13 as the oldest system). Still open: the owner starts GitHub Actions, Release, Run workflow with `dry_run` checked (proves three installers build, not that the app starts), and the test above on three systems (the built app starts, answers `/healthz`, draws a window, with pictures) has no run yet.
- [ ] **T030** (FR-018, FR-040, SC-010) Signed, notarized, clean. Needs: T029, T032 and the **Owner**'s Apple certificate and secrets (T091). Files: `package.json`, `buildResources/notarize.js`,
  `buildResources/entitlements.mac*.plist`, `.github/workflows/release.yml`, `scripts/test-signing.js` (new), `SIGNING.md` (with the explanation from the rescued branch).
  - Do: with secrets present, a build that is not signed, notarized and stapled fails; today the step is skipped in silence.
  - Test: in CI, `codesign --verify --deep --strict`, `spctl` and `stapler validate`. Then a browser download on a Mac that never had the app (a new virtual machine counts; a
    new user on the same Mac does not), and a look for "revoked" in its security log.
  - Done when: SC-010 holds. Without the certificate the task is `BLOCKED: owner`, and Phase 3 goes on without it.
- [ ] **T031** (FR-013) Icon. Needs: T029. Files: `assets/trayTemplate.png`, `assets/trayTemplate@2x.png`, `assets/tray.ico`, `assets/tray.png`, `scripts/make-tray-icons.js` (new, from the brand registry's
  mark), `scripts/verify-bundle.js`, `scripts/test-tray.js` (new), `main.js` (icon lines), `assets/README.md`.
  - Test: the build check fails for a missing, empty or fully transparent picture; with a broken picture the app has a text title.
  - Done when: pictures of both Mac themes, from a build on GitHub's macOS machine, were looked at.
- [ ] **T032** (FR-015) *high* Own runtime. Needs: T020 (pinned list), T029. Files: `scripts/fetch-runtime.js` (new, with digests), `package.json` (`extraResources`), `src/gateway-deps.js`, `main.js`
  (`py()`), `scripts/verify-bundle.js`, `.github/workflows/release.yml`, `scripts/test-first-run.js` (new), `docs/desktop/bundled-runtime.md`.
  - First step: a one-hour trial with the smallest app, built and started on GitHub's macOS machine. If that fails, stop and report with the output.
  - Fetching the runtime is a download: name file, source and size to the coordinator before the first one.
  - Test: with a search path that holds no Python, the packaged app's gateway answers `/healthz`, and no `pip` process starts. The digest check refuses a changed file.
  - Done when: both hold, and the size added per platform is written down.
- [ ] **T033** (FR-014) Click opens the app. Needs: T031. Files: `main.js` (`refreshMenu`, icon events), `scripts/test-tray.js`, `docs/desktop/tray.md`.
  - Do: plan.md, "Click". Test: with the recording Electron stand-in, a click calls `showWindow('user')` and no menu; a right click shows the menu.
  - Done when: the test passes. Seeing it with a real mouse, left and right, is part of T035.
- [ ] **T034** (FR-016, FR-026) First window. Needs: T033. Files: `src/first-run.js` (new), `src/account/welcome.js`, `src/account/index.js`, `src/account/state.js`, `main.js`,
  `scripts/test-account-welcome.js`, `scripts/test-account-skip.js`, `scripts/test-account-removal.js`, `scripts/test-first-run.js`, `docs/account/2026-12-21-desktop-account.md`.
  - Do: plan.md, "First window". Only the two "exactly two page loads" pins named there change. Every other pin stays: Skip never dead-ends, no request when skipped,
    the packaged account address is empty, the account folder can be removed.
  - Test: with the account address empty, one window, one choice, then the dashboard, and no network call but to the local gateway. With the stand-in account service:
    all three choices.
  - Done when: `npm test` passes and `npm run smoke:welcome` was run on GitHub's macOS machine, light and dark.
- [ ] **T036** (FR-038, FR-018) *high* Installers for every system. Needs: T032, T034. Files: `.github/workflows/release.yml` (the cheaper-app commit as an input; a named switch that
  leaves the Mac out), `package.json` (Mac `.zip`), `scripts/check-workflows.js`, `scripts/release-smoke.js` (new), `docs/desktop/installers.md`.
  - Do: plan.md, "Installers for all systems". A run by hand publishes nothing; check that the release job is skipped before starting it.
  - Test: the smoke test fails on an installer that holds another command line version. Done when: one run by hand gave nine installers from named commits, each passed the smoke
    test on its own kind of machine, and the document says for each: size, digest, signed or not, what the user sees at first start.
- [ ] **T035** (FR-013 to FR-019, SC-004, SC-005) Install on the owner's Mac. Needs: T030, T036, T022; 008's desktop work. Files: `docs/desktop/<date>-local-install.md`.
  - Do: install the signed and notarized build only, start, read back version, commit and the gateway's health. For SC-004 use a virtual machine without Python and Node; if that is not
    possible, say "not verified".
  - Test: SC-004 and SC-005. Done when: the menu bar screenshot was looked at and shows the icon, and one click opened the window. The screenshot is cropped to Cheaper's own
    parts before it is stored.

## Phase 4: account and billing (cheaper-web first)

- [ ] **T040** [P] (FR-026) Account service, everything that needs no hosting. Files: `workers/account/wrangler.jsonc` (syntax only), `docs/account/2026-12-21-account-runbook.md` (what was found),
  `workers/account/tests/config.test.mjs`.
  - Do: the full account tests; both dry runs; start the Worker with a local database; one sign-up and sign-in from the desktop app against it.
  - Test: the results themselves. Done when: every command line in the runbook that can run without hosting is marked run or corrected.
- [ ] **T041** [P] (FR-020) **Written by `spec-author-max`, not by an implementer**: billing contract. Files: `docs/billing/billing-contract-v1.md`, `docs/billing/billing-contract-v1.json`,
  `tests/unit/billing-contract.test.mjs`.
  - Do: plan.md, "Billing contract first". What the plan adds is the owner's question 2: write the contract so that the list of benefits is data.
  - Test: every example in the JSON is valid and every state has a way back to free. Done when: a fresh reviewer has passed it, it is on `dev`, and board gate 1 says cleared
    with the commit.
- [ ] **T042** (FR-021, FR-024, FR-025) *high* Checkout, webhook and plan answer, test mode only. Needs: T041. Files: `workers/account/src/billing.mjs`, `workers/account/src/webhook.mjs`,
  `workers/account/src/entitlements.mjs`, `workers/account/src/router.mjs`, `workers/account/migrations/0003_billing.sql`, `workers/account/tests/billing-*.test.mjs`, `docs/billing/`.
  - Test: wrong signature, repeated, late and out-of-order messages, failed payment, cancel, refund, deleted account, a plan claimed by the app. All with made-up messages; no key.
  - Done when: all pass and the mutation run catches a removed signature check and a removed repeat check. A run in the provider's test mode waits for the owner's keys.
- [ ] **T043** [P] (FR-020, FR-022) The apps read the plan. Needs: T041, T034. Files: cheaper-desktop `src/account/contract.js`, `src/account/client.js`, `src/account/index.js`, tests; cheaper-app
  `cli/src/account/client.js`, `GW/app/dashboard.html`, `cli/test/account-dashboard-gate.test.js`, `tests/e2e/account.spec.js`.
  - Test: missing, unknown, expired and forged answers all mean free; offline keeps the last good answer for as long as the contract says; the pinned contract digest.
  - Done when *(changed 2026-12-24, FR-022)*: a free user, with or without an account, sees the profiles and no switch for a single feature, as 008 T035 builds it; everything else is as before.
    Tests that expect such a switch on the free plan are changed by 008 T035, each named in its commit; the other existing tests pass unchanged.

## Phase 5: website (cheaper-web)

- [ ] **T050** [P] (FR-030) Release notes. Files: cheaper-app `CHANGELOG.md`, `docs/CHANGELOG.md` if it is the same text; then cheaper-web `web/changelog.html` made by `scripts/render-changelog.js`.
  - Do: turn `## Unreleased` into the 0.5.0 entry, written for users: what they can use, that no saving feature acts by default and none is proven, and that the free plan has the
    profiles and no switches for single features (FR-022, if 008 T035 is in the release). The date is filled in at release.
  - Test: `node scripts/render-changelog.js --check`. Done when: it passes with the real heading form.
- [ ] **T051** [P] (FR-027) Support data. Files: cheaper-app `scripts/export-support.js` (new), `cli/test/export_support.test.js` (new), `docs/harnesses/support-data.md`.
  - Out: each tool with state, protocol, source and whether tested; each company and model with state from the catalog (006's fields once they exist).
  - Test: every tool in `harnesses.js` is in it once. Done when: the file is made the same twice.
- [ ] **T052** [P] (FR-039) Rows for the ten tools the site names and the CLI does not know (spec.md, "Website"). Files: `cli/src/harnesses.js`, `cli/test/harness_coverage.test.js`,
  `docs/harnesses/2026-12-15-harness-coverage-matrix.md`.
  - Do: read each tool's own documents for where it can be pointed. Give the source and date. No answer found means "not checked yet". Nothing is installed.
  - Test: each of the ten has a row, a source or that state. Done when: the coverage test passes and no row claims a route without a source.
- [ ] **T060** (FR-027, FR-029) Pages tell the same. Needs: T051, T052; T014 for "tested". Files: `web/data/support.json`, `web/supported-tools.html`, `web/index.html`, `web/docs.html`, `web/js/trackers.js`,
  `scripts/sync-support.mjs`, `tests/unit/claims.test.mjs`, `docs/vendor-expansion/`.
  - Do: Codex and Cursor leave the "connect" lists; the missing tools appear with their true state.
  - Test: a tool or model named on a page and not in the data fails, so does a wrong state, and so does a tool in the data that no page names. Done when: `npm run test:unit` and the layout tests pass at the existing widths, light and
    dark, and pictures were looked at.
- [ ] **T061** (FR-028) Header links by one setting. Needs: T060. Files: the header of every page in `web/`, `web/js/site-config.js` (new), `web/pricing.html`, `web/privacy.html`,
  `tests/e2e/nav.spec.js` (new), `docs/pricing/`.
  - Test: with the setting off there is no link to a page that is not live; with it on, each link answers. A production build with blanks on the privacy page fails.
  - Done when: both states pass on phone, tablet and desktop widths.
- [ ] **T062** (FR-029) Pricing copy. Needs: T041, T061. Files: `web/pricing.html`, `tests/e2e/pricing.spec.js`, `docs/pricing/2026-12-20-phase-one-waitlist.md`.
  - Do: name only benefits that work, from the contract's list; keep the waitlist until payments open.
  - Test: the copy test fails on "saves more" or a percentage without a source. Done when: the existing 48 pricing tests still pass.

- [ ] **T063** (FR-037) Interface gate. Needs: the interface review; T034, T061. Files: whatever its must-fix findings name, one repository per commit, in the order of the shared-file
  lines below; `docs/ui/2026-12-24-ui-clutter-review.md` (each finding's result).
  - Test: the finding's own check, else a picture before and after, light and dark, at phone, tablet and desktop width. Done when: SC-009's second half holds.

## Phase 6: candidate (coordinator)

- [ ] **T070** (FR-032) Internal AI, reading only. [P] Files: `docs/internal-ai/2026-12-24-what-exists.md`. Say what `/local/v1`, `query_rewrite` and the optional triage call do
  today, what a free local model could do, and what it would cost in memory. No design. Test: N/A, a document. Done when: owner question 1 can be answered from one page.
- [ ] **T071** (FR-033, FR-036) Freeze. Needs: Phases 0, 1, 2, 3 and 5 (the Mac app only if T030 is not blocked); the second history rewrite done or dropped. Files: `docs/release/0.5.0-candidate.md`, `scripts/release/public-scan.mjs` (new) with its
  test.
  - Test: the scan finds a planted spend figure, email address and account id. Done when: the record is complete by plan.md, Phase 6, and three CI runs are green on that commit.
- [ ] **T072** (FR-034) Rehearse. Needs: T071. Do: in the clean clones, the deploy script's checks only: `scripts/cheaper-deploy.sh` stopped before the first confirmation, `scripts/test-promote.sh`,
  `scripts/test-deploy-preflight.sh`, `wrangler deploy --dry-run`.
  - Done when: no refusal is left but the owner's own steps, and nothing was pushed or uploaded.
- [ ] **T073** One page for the owner: `docs/release/0.5.0-owner-steps.md`. Needs: T072. The order is the table in plan.md, Phase 6 and 7. Each step in plain words: what it does, the exact command, what "good" looks like, the way back.
  - Test: a fresh reader follows it on paper without a question. Done when: status is `CANDIDATE_READY`.

## Phase 7: **Owner** only, in this order

- [ ] **T090 Owner** Answer the five questions, or let the defaults stand.
- [ ] **T091 Owner** **As early as possible, it blocks the Mac app**: Apple Developer Program, Developer ID, notarization secrets, by name as in cheaper-desktop `SIGNING.md`. Windows
  signing too if wanted.
- [ ] **T092 Owner** Optional, if accounts ship: the account runbook, staging, then production. Fill in the privacy page.
- [ ] **T093 Owner** Steps 2 to 6 of the table in plan.md: promote, tag cheaper-app, website, tag cheaper-desktop, npm last. Each is confirmed with the owner right before it.
- [ ] **T094** After each owner step an agent reads back what is live: `scripts/verify-live.js`, the npm version and digest, one install on a clean computer. Result in
  `docs/release/0.5.0-postcheck.md`. Done when: SC-008 holds; only then is it `PRODUCTION_ACCEPTED`.
- [ ] **T095 Owner** Optional, later: open payments, after T042 has run in the provider's test mode.

## Order

```text
T001 ─► T002, T003 ─► T005            at once: T004; the owner's T091
Phase 0 done ─► T010, T011, T020, T029, T040, T041, T050, T051, T052, T070 together
T020 ─► T022 ─► T013                  T011 + 007 ─► T012        006 ─► T021
T029 ─► T031 ─► T033 ─► T034 ─► T043 (also needs T041)
T029, T020 ─► T032                    T032, T034 ─► T036
T032 + T091 ─► T030                   T030, T036, 008 ─► T035
T041 ─► T042, T062                    T052 ─► T014
T051, T052 ─► T060 ─► T061 ─► T062, T063
all but Phase 4 ─► T071 ─► T072 ─► T073 ─► the owner
```

One writer at a time: `ci.yml` (T001, T003, T020); cheaper-desktop `main.js` and `package.json` (T029, T031, T032, T033, T034, T036, T030, then 008's tasks in turn); cheaper-web page
headers (T061).

## Which task meets which requirement

| Requirement | Task | Requirement | Task | Requirement | Task |
|---|---|---|---|---|---|
| FR-001 | T003, T005 | FR-013 | T031 | FR-025 | T042 |
| FR-002 | T001, T002 | FR-014 | T033 | FR-026 | T034, T040 |
| FR-003 | T003 | FR-015 | T032 | FR-027 | T051, T060 |
| FR-004 | T004 | FR-016 | T034 | FR-028 | T061 |
| FR-005 | T013 | FR-017 | T035 | FR-029 | T060, T062 |
| FR-006 | T011, T012 | FR-018 | T030, T036, T091 | FR-030 | T050 |
| FR-007 | T011 | FR-019 | T034, T035 | FR-031 | T014 |
| FR-008 | T010 | FR-020 | T041, T043 | FR-032 | T070 |
| FR-009 | T020, T050 | FR-021 | T042 | FR-033 | T071 |
| FR-010 | T021 | FR-022 | T043; 008 T035 | FR-034 | T072 |
| FR-011 | T022 | FR-023 | T041, T062 | FR-035 | T094 |
| FR-012 | T020 | FR-024 | T042 | FR-036 | T071 |
| FR-037 | T063 | FR-038 | T036 | FR-039 | T052 |
| FR-040 | T029, T030 | | | | |
