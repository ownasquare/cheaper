# Tasks: Savings in the menu bar, an honest desktop view, and evidence per feature

Spec: [spec.md](spec.md). Contracts C1 to C7 and lanes A to E: [plan.md](plan.md). `GW` = `cli/assets/gateway`. No source has been changed yet.

**Who**: `spec-implementer`, medium effort, *high* where marked; `test-runner` only runs what is written. **Why**: the spec's brief.
**Rules for every task**: write the failing test first and keep its red output; commit source, test and document together and push at once; read the commit back on `origin/dev`; run the selected tests at that commit
through heavy-run. Seeded data only. **Do not start, install, download or build an Electron app** until the coordinator allows it. `[P]` = may run beside others of its phase.

## Phase 0: test data

- [ ] **T001** Seed that has everything the screens must show. Files: `tests/e2e/seed.js`, `tests/e2e/seed_evidence.py` (new), `GW/tests/test_seed_evidence.py` (new).
  - Do: add dated `call_attr`, `layer_events` and switch-history rows through the gateway's own writers: four tools, all levels, a dearer answer, unknown choice, unknown price, a changed level, and one feature for each verdict
    family. The seeded page carries the words "test data" (a flag that only the seed sets).
  - Test: the attribution route returns at least one feature per family; removing one seeded group turns the test red.
  - Done when: the existing e2e specs still pass with the larger seed, or their changed pictures were looked at.
- [ ] **T002** [P] Table of hand-made answers. Files: `cli/test/fixtures/chosen_model_cases.json` (new), `docs/savings/how-savings-are-counted.md` (new).
  - Do: the twelve calls of SC-001 with every price and step written out. A second person works out three of them again.
  - Done when: both agree to the cent and the document explains the rule in plain words.

## Phase 1: records and calculation

- [ ] **T010** (FR-012 to FR-014, SC-008) *high* Lane A: hooks and columns. Needs: T002. Files: `GW/app/attribution.py`, `GW/app/attribution_schema.py`, `GW/app/attribution_writer.py`, `GW/tests/test_effort_capture.py` (new),
  `docs/attribution/2026-12-21-attribution-capture.md`.
  - Test: every body shape and level; `unset`, `other` and NULL differ; a hook that raises changes no byte; a database without the columns still records; a planted text in every client field is found in no table; time over
    2,000 calls.
  - Done when: all pass, and each named check was seen to fail on a planted fault.
- [ ] **T011** (FR-012, FR-013, FR-015, SC-002) *high* Lane A: patch for `GW/app/app.py`. Needs: T010; check 007's patches to the same lines first. Files: the patch, `GW/tests/test_effort_capture.py`, `docs/attribution/2026-12-24-level-capture-seam.md` (new).
  - Test through the real routes with a stand-in provider: Claude `output_config.effort=xhigh`, Codex `reasoning_effort=xhigh`, Grok with and without a level, bypass, fallback. `decide` gives the same answer for the policy parity
    set before and after.
  - Done when: **the router's owner** applied it, and 40 of 40 levelled Claude requests of the audit's run are stored right.
- [ ] **T012** (FR-002 to FR-005) *high* Lane B: chosen model from chat files. Needs: T002. Files: `cli/src/peek/counterfactual.js`, `cli/src/peek/emit.js`, `cli/test/chosen_model.test.js` (new), the existing tests that pin the
  ceiling, `docs/savings/how-savings-are-counted.md`.
  - Test: the user switches from Opus to Sonnet; a helper before the first main turn; a tool without helper marks; old rows unchanged after a second scan.
  - Done when: the shared table passes and no shipped code writes `tx_session_ceiling`.
- [ ] **T013** (FR-002, FR-007) Lane B: the savings line. Needs: T012. Files: patch for `cli/src/peek/tagline.js`, `cli/test/tagline.test.js`.
  - Test: the line's amount equals T012's for the same chat; nothing when no claim is possible. Done when: **the owner of the savings line** applied it (board rule 2, with its commit gate).
- [ ] **T014** (FR-001, FR-003, FR-005, FR-009 to FR-011, SC-001, SC-003) *high* Lane B: one figure. Needs: T010, T012. Files: `GW/app/reporting.py`, `GW/app/savings_api.py` (new; the route), one registration line in the T011 patch,
  `GW/tests/test_chosen_model.py` (new), `GW/tests/test_one_savings_figure.py` (new), `docs/savings/how-savings-are-counted.md`.
  - Test: C3 for each state; the shared table; the same figure through C3, `/api/v1/reports/periods` and `cheaper report`; a loss is subtracted; two bases never added.
  - Done when: they pass and the time on 100,000 seeded calls is written down (`proposed` limit: 500 ms).
- [ ] **T015** (FR-006, FR-007, SC-009) Lane B: other readers. Needs: T014. Files: `cli/src/monitor.js`, `cli/src/reports.js`, `cli/src/report.js`, `GW/app/report.html`, `GW/app/metrics.py` (deprecated marks only),
  `cli/test/no_ceiling_claims.test.js` (new; it lists `dashboard.html` as pending until T031).
  - Done when: the search finds its planted phrase and nothing else outside the pending file.
- [ ] **T016** (FR-016, FR-019) *high* Lane B: chosen and used. Needs: T010, T014. Files: `GW/app/reporting.py`, `GW/app/attribution_logs.py`, `GW/app/analytics.py`, `GW/app/savings_api.py`, `GW/tests/test_usage_match.py` (new),
  `docs/dashboard/2026-12-20-gateway-analytics-route.md`.
  - Test: C4 groups and filters; version 1 rows read "not recorded"; harness reaches history rows; answers without the parameter are unchanged byte for byte; levels in `/analytics/v1` come from the call record.
  - Done when: the audit's request mix gives the expected groups.

## Phase 2: feature rows

- [ ] **T020** (FR-029) *high* Lane C: the four that may be unable to record. Files: `GW/tests/test_attribution_booking.py`, then either `GW/app/attribution_classes.py` or the module at fault.
  - Do: make each of `loop_unroll`, `partial_eval`, `substring_hoist`, `pre_inject` act on a fitting request and look for its row. Correct whichever is wrong.
  - Done when: the class table agrees with what happened for all four, and the audit's note is updated.
- [ ] **T021** (FR-025 to FR-030, SC-004) *high* Lane C: C5. Needs: T010, T020. Files: `GW/app/attribution_fold.py`, `GW/app/attribution_features.py`, `GW/app/attribution_report.py`, `GW/tests/test_feature_evidence_rows.py` (new),
  `docs/attribution/2026-12-21-attribution-api.md`.
  - Test: one row per registered feature, none missing; last time acted is not last time seen; tokens net of added ones, below zero kept; the summary adds up to the registry; `measured` is 0 without an evidence record and 1 with a
    made-up one.
  - Done when: they pass and the verdict policy's own tests are unchanged and green.

## Phase 3: screens (one writer for `dashboard.html`)

- [ ] **T030** Turn-taking. Files: `docs/alignment/2026-12-20-thread-alignment-board.md` (own row only). Agree on the order for `GW/app/dashboard.html` with 002 (T058, T062, T074), 005 (T043), 006 (T051: it names `renderer/index.html`, which no window loads, so its line belongs in this dashboard) and 007 (T051). Done when: the row names the order.
- [ ] **T031** (FR-006, FR-007, FR-008, FR-011, FR-020 to FR-022) *high* Dashboard tab and shared parts. Needs: T014, T030. Files: `GW/app/dashboard.html`, `cli/test/chosen_used_dashboard.test.js` (new), `cli/test/html.test.js`,
  `cli/test/no_ceiling_claims.test.js`.
  - Test: money format table of C6; each state of FR-022; tiles read C3; removed parts are gone. Done when: also looked at in light and dark at three widths.
- [ ] **T032** (FR-017 to FR-019) *high* Reports, Logs, Monitor. Needs: T016, T031. Files: as T031, plus `docs/dashboard/2026-12-24-chosen-and-used.md` (new).
  - Test: a level change is marked; "not recorded" is never "none"; a row opens Logs with its filter; all Logs columns are visible at 1280.
- [ ] **T033** (FR-025 to FR-033) *high* Features tab. Needs: T021, T032. Files: `GW/app/dashboard.html`, `cli/test/features_layout.test.js` (new), `cli/test/attribution_dashboard_*.test.js`, `docs/attribution/2026-12-21-dashboard.md`.
  - Test: closed groups draw no rows; search opens the right group; a refused switch goes back with its reason; a feature that only watches shows no saving; deep links still open the right row.
- [ ] **T034** (SC-005 to SC-007, FR-023, FR-040) Browser proof. Needs: T001, T033. Files: `tests/e2e/evidence-008.spec.js` (new), `tests/e2e/visual.spec.js` and its pictures.
  - Do: real gateway, seeded store, no made-up answers. Light, dark, 1280, 768, 375. Heights, overflow, contrast, axe, keyboard, LCP, click time, layout shift.
  - Done when: it passes, each picture was opened and looked at, and what was seen is written in `docs/dashboard/2026-12-24-chosen-and-used.md`.

## Phase 4: menu bar (cheaper-desktop)

- [ ] **T040** [P] (FR-008, FR-011, FR-035 to FR-037) The module. Needs: C3's shape, not its code; 005 T004 for the old branch. Files: `src/tray-savings.js` (new), `scripts/test-tray-savings.js` (new), `scripts/fixtures/savings_*.json` (new),
  `package.json` (`test`).
  - Test: every line of the C6 table; port taken by another program; bad token; old gateway; slow answer; one request at a time; no request in sleep; battery interval; a new day.
  - Done when: plain Node passes. No Electron needed.
- [ ] **T041** (FR-034, FR-036, FR-038, FR-039) Wire it. Needs: T014, T040, and 005 T029, T031, T033, T034. If 005 T030 waits for the owner's certificate, agree on the board to go before it. Files: `main.js` (tray and menu lines), `scripts/test-tray-savings.js`, `scripts/test-tray.js`, `docs/desktop/tray.md`.
  - Test with the stand-in Electron of `scripts/lib/main-harness.js`: title set on macOS, tooltip on Windows; left click opens the window and shows no menu; period and hidden state survive a restart; menu rows for three periods; no
    `loadFile(`.
  - Done when: `npm test` passes there, apart from tests that need Electron itself, which are named.
- [ ] **T042** (SC-005, definition of done 2) Real proof on a Mac. Needs: T034, T041, 005 T029 and T030 (which needs the owner's Apple certificate), **and the coordinator's word that Electron may be started**. Files: `docs/desktop/<date>-savings-in-menu-bar.md`, small pictures.
  - Do: the locally built app with its own home folder and seeded store: menu bar in light and dark with saved, estimated, loss and `$—`; left and right click; each tab in the window; switch a feature.
  - Done when: a person who did not write the code looked at each picture and wrote what they saw. If the app cannot be started, report this task as **open**, not as done.

## Phase 5: close

- [ ] **T050** Run it all once at one commit: the tests in the spec's table, their importers and nearest neighbours, price, period and policy parity gates. `test-runner`. A failure goes back to an implementer.
- [ ] **T051** Update [audit.md](audit.md) with an "after" column, the board row, both changelogs (words for 005 T050, including why lifetime savings may drop). List what is not verified.
- [ ] **T052** Compare the code with the spec (`speckit-converge`) and add what is missing as new tasks.

## Order

T001 and T002 first. Then lane A (T010, T011) beside T012, T020 and T040. T013 to T016 follow T012 and T010. T021 follows T010 and T020. Screens T030 to T034 in a row. T041 and T042 last.
**Smallest useful result**: T002, T010 to T012, T014, T040, T041: the right figure in the menu bar.

## Requirements without a task

None. FR-024 is held by a test that exists in cheaper-desktop (`scripts/test-features.js`) and is looked at in T042.
