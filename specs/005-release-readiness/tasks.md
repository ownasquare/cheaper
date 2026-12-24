# Tasks: Cheaper release readiness

**Input**: [spec.md](spec.md), [plan.md](plan.md). Goal, why, where and definition of done: spec.md, "The brief" and "Definition of done".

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
  - Test: `git ls-remote origin` shows commit `1c32e1b`. Document: a line in the board's row for this spec. Tell 008's thread.
  - Done when: it is on `origin`. Do not merge it and do not remove its worktree.
- [ ] **T005** (FR-001) Three green runs. Needs: T001 to T003. `test-runner`: start the CI workflow again on the same commit until there are three results.
  - Done when: three run ids, all green, no step skipped. A red one goes back to an implementer with the test's name.

## Phase 1: honest features

- [ ] **T010** [P] (FR-008) *high* Common run for all connected features. Files: `GW/tests/test_every_feature_conformance.py` (new), `GW/tests/fixtures/conformance_conversation.json`
  (new, made up), `docs/release/feature-conformance.md`.
  - Do: plan.md, Phase 1, first point. Use `scripts/scorecard/strict_provider.py` as it is.
  - Test: planted features that change a byte in shadow, that raise, and that damage a request are each caught. The count checked equals the registry's connected count.
  - Done when: the document lists each feature as acted, stood down with the reason, or nothing to do; each failure has its own follow-up line.
- [ ] **T011** [P] (FR-006, FR-007) Release gate. Files: `GW/tests/test_release_feature_gate.py` (new), `docs/release/feature-exceptions.json` (new, holding `tool_diet` with the
  owner's decision), `docs/release/feature-gate.md`.
  - Until 007 exists, "has a pass" reads an empty list, so every compressing feature must be off. Take the list of such features from 007 when it lands; before that,
    every connected feature whose record does not say lossless, `tool_diet` included.
  - Test: a planted feature that is on without evidence fails the gate. Done when: green on `dev`, with `tool_diet` named as the only exception.
- [ ] **T012** (FR-006) Default of `tool_diet`. Needs: T011 and 007's verdict, or the start of Phase 6. Files: `GW/app/layer_catalog.py` or `GW/app/features.py` (where the default is
  written), its test, `docs/tool-diet/2026-12-21-tool-diet-design.md`.
  - If 007 passed it: leave it on and move the exception to evidence. If not: `shadow`, and tell the owner in one sentence.
  - Test: `test_features.py`, `test_tool_diet*.py`, `test_layer_kit.py`. Done when: the gate passes with no exception left.
- [ ] **T013** (FR-005) First real Claude conversation on the candidate. Needs: 002 T082's own needs; T022. **This is 002's task**, listed here so that it is not
  forgotten. The owner agrees first, as 002 asks.
  - Test: SC-003. Done when: `docs/scorecard/<date>-first-real-run.md` names the candidate commit, with yes or no answers and no usage figure.
- [ ] **T014** [P] (FR-031) One real client run per "routes" tool that is free to run on this Mac. Files: `scripts/harness-proof/run.mjs` (new), `docs/harnesses/2026-12-24-client-runs.md`,
  `cli/src/harnesses.js` (a `tested` field), `cli/test/harness_coverage.test.js`.
  - Candidates by our matrix: Copilot CLI, OpenCode, Pi, Continue, Aider, Zed, Cline, Qwen Code. Use only what is installed; install and sign in to nothing.
    Stand-in provider only, temporary home, no real key.
  - Test: the recorded request of each reached the gateway. Done when: each tool is "tested" with a date and version, or "not run" with the reason.

## Phase 2: npm candidate

- [ ] **T020** [P] (FR-009, FR-011, FR-012) Package facts. Files: `cli/package.json`, `cli/package-lock.json` if present, `GW/requirements.txt`, `requirements-dev.txt` (new, at the root),
  `.github/workflows/ci.yml` (the install line; after T003), `.github/workflows/publish-cli.yml` (the wrong name only), `cli/test/release_package.test.js` (new), `docs/release/npm-package.md`.
  - Version 0.5.0; repository `github.com/ownasquare/cheaper`, homepage `cheaper.app`; `pytest` out of what users install; pinned versions.
  - Test: packs the package and checks the file list against rules: no tests, no fixture, no key-shaped file, nothing outside `files`, all catalog modules present.
  - Done when: the test is green, and fails if `pytest` or a test file is put back.
- [ ] **T021** (FR-010) Take in the refreshed catalog. Needs: 006. Files: none here if 006 landed on `dev`. Test: `node cli/scripts/sync-prices.js --check` and 006's own tests at
  the candidate. Done when: the packed `model_prices.json` carries 006's date. If 006 is late, use plan.md, "Risks".
- [ ] **T022** (FR-011) *high* Packed-file test on three systems. Needs: T020. Files: `scripts/release/packed-smoke.mjs` (new), `scripts/release/test/packed-smoke.test.mjs` (new),
  `.github/workflows/packed-smoke.yml` (new, started by hand, no secret, no publish), `docs/release/packed-smoke.md`.
  - Two runs each: empty home, and upgrade from the published 0.4.2 with settings and history. Check processes, files and ports after uninstall.
  - Test: a package with a missing module is caught. Done when: three systems with Node 16 and a current Node have a result, and the document gives the run ids. Whatever fails
    gets its own task.

## Phase 3: desktop (cheaper-desktop)

- [ ] **T030** [P] (FR-018) Local builds are not revoked. Needs: T004. Files: `buildResources/adhoc-sign.js` (from the rescued branch), `package.json` (`afterPack`; take turns with T032),
  `scripts/test-signing.js` (new), `SIGNING.md`.
  - Test: on a real local build `codesign --verify --deep --strict` passes and `spctl` does not say "revoked".
  - Also find out, by reading only, whether the published 0.4.1 Mac file is revoked: its download needs the owner's yes, so ask the coordinator.
  - Done when: a local build starts on this Mac.
- [ ] **T031** [P] (FR-013) Icon. Files: `assets/trayTemplate.png`, `assets/trayTemplate@2x.png`, `assets/tray.ico`, `assets/tray.png`, `scripts/make-tray-icons.js` (new, from the brand registry's
  mark), `scripts/verify-bundle.js`, `scripts/test-tray.js` (new), `main.js` (icon lines), `assets/README.md`.
  - Test: the build check fails for a missing, empty or fully transparent picture; with a broken picture the app has a text title.
  - Done when: pictures of both Mac themes, in the built app, were looked at.
- [ ] **T032** (FR-015) *high* Own runtime. Needs: T020 (pinned list), T030. Files: `scripts/fetch-runtime.js` (new, with digests), `package.json` (`extraResources`), `src/gateway-deps.js`, `main.js`
  (`py()`), `scripts/verify-bundle.js`, `buildResources/adhoc-sign.js`, `.github/workflows/release.yml`, `scripts/test-first-run.js` (new), `docs/desktop/bundled-runtime.md`.
  - First step: a one-hour trial with the smallest app, signed and started. If that fails, stop and report with the output.
  - Fetching the runtime is a download: name file, source and size to the coordinator before the first one.
  - Test: with a search path that holds no Python, the packaged app's gateway answers `/healthz`, and no `pip` process starts. The digest check refuses a changed file.
  - Done when: both hold, and the size added per platform is written down.
- [ ] **T033** (FR-014) Click opens the app. Needs: T031. Files: `main.js` (`refreshMenu`, icon events), `scripts/test-tray.js`, `docs/desktop/tray.md`.
  - Do: plan.md, "Click". Test: with the recording Electron stand-in, a click calls `showWindow('user')` and no menu; a right click shows the menu.
  - Done when: also seen in a built app on this Mac, left and right.
- [ ] **T034** (FR-016, FR-026) First window. Needs: T033. Files: `src/account/welcome.js`, `src/account/index.js`, `src/account/state.js`, `main.js`, `scripts/test-account-welcome.js`,
  `scripts/test-account-skip.js`, `scripts/test-first-run.js`, `docs/account/2026-12-21-desktop-account.md`.
  - Do: plan.md, "First window". Keep every property those tests pin today (Skip never dead-ends, no request when skipped).
  - Test: with the account address empty, one window, one choice, then the dashboard, and no network call but to the local gateway. With the stand-in account service:
    all three choices.
  - Done when: `npm test` passes and `npm run smoke:welcome` was run in a real window, light and dark.
- [ ] **T035** (FR-013 to FR-019, SC-004, SC-005) Build and install on the owner's Mac. Needs: T030 to T034, T022; 008's desktop work. Files: `docs/desktop/<date>-local-install.md`.
  - Do: build from the exact commits, install in place, start, read back version, commit and the gateway's health. For SC-004 use a new macOS user or a virtual machine without
    Python and Node; if neither is possible, say "not verified".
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
  - Done when: a free user sees no difference from today, shown by the existing tests unchanged.

## Phase 5: website (cheaper-web)

- [ ] **T050** [P] (FR-030) Release notes. Files: cheaper-app `CHANGELOG.md`, `docs/CHANGELOG.md` if it is the same text; then cheaper-web `web/changelog.html` made by `scripts/render-changelog.js`.
  - Do: turn `## Unreleased` into the 0.5.0 entry, written for users: what they can use, that most saving features are off and not proven. The date is filled in at release.
  - Test: `node scripts/render-changelog.js --check`. Done when: it passes with the real heading form.
- [ ] **T051** [P] (FR-027) Support data. Files: cheaper-app `scripts/export-support.js` (new), `cli/test/export_support.test.js` (new), `docs/harnesses/support-data.md`.
  - Out: each tool with state, protocol, source and whether tested; each company and model with state from the catalog (006's fields once they exist).
  - Test: every tool in `harnesses.js` is in it once. Done when: the file is made the same twice.
- [ ] **T060** (FR-027, FR-029) Pages tell the same. Needs: T051; T014 for "tested". Files: `web/data/support.json`, `web/supported-tools.html`, `web/index.html`, `web/docs.html`, `web/js/trackers.js`,
  `scripts/sync-support.mjs`, `tests/unit/claims.test.mjs`, `docs/vendor-expansion/`.
  - Do: Codex and Cursor leave the "connect" lists; the missing tools appear with their true state.
  - Test: a tool or model named on a page and not in the data fails, and so does a wrong state. Done when: `npm run test:unit` and the layout tests pass at the existing widths, light and
    dark, and pictures were looked at.
- [ ] **T061** (FR-028) Header links by one setting. Needs: T060. Files: the header of every page in `web/`, `web/js/site-config.js` (new), `web/pricing.html`, `web/privacy.html`,
  `tests/e2e/nav.spec.js` (new), `docs/pricing/`.
  - Test: with the setting off there is no link to a page that is not live; with it on, each link answers. A production build with blanks on the privacy page fails.
  - Done when: both states pass on phone, tablet and desktop widths.
- [ ] **T062** (FR-029) Pricing copy. Needs: T041, T061. Files: `web/pricing.html`, `tests/e2e/pricing.spec.js`, `docs/pricing/2026-12-20-phase-one-waitlist.md`.
  - Do: name only benefits that work, from the contract's list; keep the waitlist until payments open.
  - Test: the copy test fails on "saves more" or a percentage without a source. Done when: the existing 48 pricing tests still pass.

## Phase 6: candidate (coordinator)

- [ ] **T070** (FR-032) Internal AI, reading only. [P] Files: `docs/internal-ai/2026-12-24-what-exists.md`. Say what `/local/v1`, `query_rewrite` and the optional triage call do
  today, what a free local model could do, and what it would cost in memory. No design. Test: N/A, a document. Done when: owner question 1 can be answered from one page.
- [ ] **T071** (FR-033, FR-036) Freeze. Needs: Phases 0, 1, 2, 3 and 5; the second history rewrite done or dropped. Files: `docs/release/0.5.0-candidate.md`, `scripts/release/public-scan.mjs` (new) with its
  test.
  - Test: the scan finds a planted spend figure, email address and account id. Done when: the record is complete by plan.md, Phase 6, and three CI runs are green on that commit.
- [ ] **T072** (FR-034) Rehearse. Needs: T071. Do: in the clean clones, the deploy script's checks only: `scripts/cheaper-deploy.sh` stopped before the first confirmation, `scripts/test-promote.sh`,
  `scripts/test-deploy-preflight.sh`, `wrangler deploy --dry-run`.
  - Done when: no refusal is left but the owner's own steps, and nothing was pushed or uploaded.
- [ ] **T073** One page for the owner: `docs/release/0.5.0-owner-steps.md`. Needs: T072. Each step in plain words: what it does, the exact command, what "good" looks like, the way back.
  - Test: a fresh reader follows it on paper without a question. Done when: status is `CANDIDATE_READY`.

## Phase 7: **Owner** only, in this order

- [ ] **T090 Owner** Answer the five questions, or let the defaults stand.
- [ ] **T091 Owner** Optional, any time: Apple and Windows signing accounts; secrets by name as in cheaper-desktop `SIGNING.md`.
- [ ] **T092 Owner** Optional, if accounts ship: the account runbook, staging, then production. Fill in the privacy page.
- [ ] **T093 Owner** Promote the branches, deploy the website, upload installers (only signed ones as the normal download), publish npm last.
- [ ] **T094** After each owner step an agent reads back what is live: `scripts/verify-live.js`, the npm version and digest, one install on a clean computer. Result in
  `docs/release/0.5.0-postcheck.md`. Done when: SC-008 holds; only then is it `PRODUCTION_ACCEPTED`.
- [ ] **T095 Owner** Optional, later: open payments, after T042 has run in the provider's test mode.

## Order

```text
T001 ─► T002, T003 ─► T005            T004 at once
Phase 0 done ─► T010, T011, T014, T020, T030, T031, T040, T041, T050, T051, T070 together
T020 ─► T022 ─► T013                  T011 + 007 ─► T012        006 ─► T021
T030, T020 ─► T032                    T031 ─► T033 ─► T034 ─► T043 (also needs T041)
T041 ─► T042, T062                    T051 ─► T060 ─► T061 ─► T062
T032, T034, 008 ─► T035
all but Phase 4 ─► T071 ─► T072 ─► T073 ─► the owner
```

One writer at a time: `ci.yml` (T001, T003, T020); cheaper-desktop `main.js` and `package.json` (T030, T031, T032, T033, T034, then 008's tasks in turn); cheaper-web page
headers (T061). T030 and T031 may start together only if `package.json` and `main.js` stay in their own task.

## Which task meets which requirement

| Requirement | Task | Requirement | Task | Requirement | Task |
|---|---|---|---|---|---|
| FR-001 | T003, T005 | FR-013 | T031 | FR-025 | T042 |
| FR-002 | T001, T002 | FR-014 | T033 | FR-026 | T034, T040 |
| FR-003 | T003 | FR-015 | T032 | FR-027 | T051, T060 |
| FR-004 | T004 | FR-016 | T034 | FR-028 | T061 |
| FR-005 | T013 | FR-017 | T035 | FR-029 | T060, T062 |
| FR-006 | T011, T012 | FR-018 | T030, T035, T091 | FR-030 | T050 |
| FR-007 | T011 | FR-019 | T034, T035 | FR-031 | T014 |
| FR-008 | T010 | FR-020 | T041, T043 | FR-032 | T070 |
| FR-009 | T020, T050 | FR-021 | T042 | FR-033 | T071 |
| FR-010 | T021 | FR-022 | T043 | FR-034 | T072 |
| FR-011 | T022 | FR-023 | T041, T062 | FR-035 | T094 |
| FR-012 | T020 | FR-024 | T042 | FR-036 | T071 |
