# Tasks: Savings in the menu bar, an honest desktop view, and evidence per feature

Spec: [spec.md](spec.md). Contracts C1 to C7 and lanes A to E: [plan.md](plan.md). `GW` = `cli/assets/gateway`. No source has been changed yet.

**Added 2026-12-24**: T035, and its mention in T061 and under Order. Reason: spec.md, FR-098. Later that day T017, with a line in T060, T070 and T073. Reason: spec.md, FR-041.
**Paid plan**: who has it comes from the billing contract of spec 005 (its T041 to T043), which does not exist yet. Until then everybody is on the free plan.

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

- [ ] **T017** (FR-041, SC-010) *high* Lane B: official prices and flat fees (added 2026-12-24). Needs: T014; 006 T014 (a price or none) and T017 (what kind of call it was). Files: `GW/app/savings_api.py`, `GW/app/reporting.py`, `cli/src/report.js`,
  `cli/src/reports.js`, `GW/tests/test_flat_fee.py`, `cli/test/flat_fee.test.js` (new), `docs/savings/how-savings-are-counted.md`, and contracts C3, C4 and C6 in [plan.md](plan.md), which this task changes; T013's patch for `cli/src/peek/tagline.js` gains the same rule.
  - Do: C3 gains one block, `flat`: `{"calls": 0, "tokens": 0, "tokens_on_cheaper_model": 0, "value_at_list_prices": null, "limit_left": null, "unknown_login": 0}`. `billed` and `estimated` hold only calls that are known to be paid per token. If a period has nothing else,
    `headline.saved` is null and `headline.status` is `flat_fee`. C4 gains `pays` per group (`metered`, `flat`, `unknown`), and `saved` is null unless it is `metered`.
  - How a call was paid: 002's `login_kind()`, kept with the call; until that has landed, one function with the same rule. The user's own word wins: `pays` (`metered` or `flat`) in `~/.cheaper/config.json`, the file that the savings line reads already.
  - `limit_left` stays null unless a provider documents a figure for the limit of the **plan**. The `anthropic-ratelimit-` headers that `quota_scheduler.py` keeps are limits of an API key; never show them as the plan's.
  - C6 gains one line: `flat`, 2.1M tokens used: title `2.1M tok`, tooltip `2.1M tokens used today, 0.8M on a cheaper model · value at API list prices $…`.
  - Test: key, subscription, unknown login and a chat file; the user's own word; a period with both kinds never adds them; a call without an official price is counted and in no total; the search of SC-010 with its planted fault.
  - Done when: the figures agree in the four places of FR-010, and the owner of the savings line applied the patch.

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

- [ ] **T030** Turn-taking. Files: `docs/alignment/2026-12-20-thread-alignment-board.md` (own row only). Agree on the order for `GW/app/dashboard.html` with 002 (T058, T062, T074), 005 (T043), 006 (T051) and 007 (T051). Done when: the row names the order.
- [ ] **T031** (FR-006, FR-007, FR-008, FR-011, FR-020 to FR-022) *high* Dashboard tab and shared parts. Needs: T014, T030. Files: `GW/app/dashboard.html`, `cli/test/chosen_used_dashboard.test.js` (new), `cli/test/html.test.js`,
  `cli/test/no_ceiling_claims.test.js`.
  - Test: money format table of C6; each state of FR-022; tiles read C3; removed parts are gone. Done when: also looked at in light and dark at three widths.
- [ ] **T032** (FR-017 to FR-019) *high* Reports, Logs, Monitor. Needs: T016, T031. Files: as T031, plus `docs/dashboard/2026-12-24-chosen-and-used.md` (new).
  - Test: a level change is marked; "not recorded" is never "none"; a row opens Logs with its filter; all Logs columns are visible at 1280.
- [ ] **T033** (FR-025 to FR-033) *high* Features tab. Needs: T021, T032. Files: `GW/app/dashboard.html`, `cli/test/features_layout.test.js` (new), `cli/test/attribution_dashboard_*.test.js`, `docs/attribution/2026-12-21-dashboard.md`.
  - Test: on arrival exactly one group is open, "On or active"; closed groups draw no rows; search opens the right group; a refused switch goes back with its reason; a feature that only watches shows no saving; deep links still open the right row.
- [ ] **T034** (SC-005 to SC-007, FR-023, FR-040) Browser proof. Needs: T001, T033. Files: `tests/e2e/evidence-008.spec.js` (new), `tests/e2e/visual.spec.js` and its pictures.
  - Do: real gateway, seeded store, no made-up answers. Light, dark, 1280, 768, 375. Heights, overflow, contrast, axe, keyboard, LCP, click time, layout shift.
  - Done when: it passes, each picture was opened and looked at, and what was seen is written in `docs/dashboard/2026-12-24-chosen-and-used.md`.

- [ ] **T035** (FR-098, SC-027) *high* The plan rule on the computer (added 2026-12-24). Needs: T033, 007 T010 and T011. Files: `GW/app/features.py` (in turn with 007 T013, 002 T073 and T061), a patch for `GW/app/app.py` (the answer of
  `PUT /api/v1/features/<id>`), `GW/app/dashboard.html`, `GW/tests/test_plan_rule.py`, `cli/test/plan_rule_dashboard.test.js` (new), the existing tests that expect a switch on the free plan (name each in the commit),
  `docs/feature-toggles/2026-12-21-features-tab.md`; then, as its own commit, cheaper-web `web/js/admin-features.js`, `web/admin.html`, `tests/unit/admin-features.test.mjs`, `docs/admin/2026-12-21-web-admin-features.md`.
  - Do: until T061 delivers a plan answer there is none, so every computer follows the free plan. The paid cases are tested with a made-up answer. The check sits in `features.set_state`, not in the route.
  - Test: the 48 cases; a refused `PUT` writes nothing, and a direct call of `set_state` is refused too (moving the check to the route turns this red); the free page holds no switch for a single feature, greyed out and hidden parts included; a stored `off` survives a profile change; "Follow my profile" removes only the choices it named; the switch that turns everything off works on both plans. Letting a stored
    `on` act on the free plan turns the test red.
  - Done when: they pass on `dev`, the router's owner applied the patch, and the free and the made-up paid page were looked at in light and dark. It belongs in 0.5.0 (question W5).

## Phase 4: menu bar (cheaper-desktop)

- [ ] **T040** [P] (FR-008, FR-011, FR-035 to FR-037) The module. Needs: C3's shape, not its code; 005 T004 for the old branch. Files: `src/tray-savings.js` (new), `scripts/test-tray-savings.js` (new), `scripts/fixtures/savings_*.json` (new),
  `package.json` (`test`).
  - Test: every line of the C6 table and T017's flat-fee line; port taken by another program; bad token; old gateway; slow answer; one request at a time; no request in sleep; battery interval; a new day.
  - Done when: plain Node passes. No Electron needed.
- [ ] **T041** (FR-034, FR-036, FR-038, FR-039) Wire it. Needs: T014, T040, and 005 T029, T031, T033, T034. If 005 T030 waits for the owner's certificate, agree on the board to go before it. Files: `main.js` (tray and menu lines), `scripts/test-tray-savings.js`, `scripts/test-tray.js`, `docs/desktop/tray.md`.
  - Test with the stand-in Electron of `scripts/lib/main-harness.js`: title set on macOS, tooltip on Windows; left click opens the window and shows no menu; period and hidden state survive a restart; menu rows for three periods; no
    `loadFile(`.
  - Done when: `npm test` passes there, apart from tests that need Electron itself, which are named.
- [ ] **T042** (SC-005, definition of done 2) Real proof on a Mac. Needs: T034, T041, 005 T029 and T030 (which needs the owner's Apple certificate), **and the coordinator's word that Electron may be started**. Files: `docs/desktop/<date>-savings-in-menu-bar.md`, small pictures.
  - Do: the locally built app with its own home folder and seeded store: menu bar in light and dark with saved, estimated, loss and `$—`; left and right click; each tab in the window; switch a feature.
  - Done when: a person who did not write the code looked at each picture and wrote what they saw. If the app cannot be started, report this task as **open**, not as done.

## Phase 5: close the part for the computer

- [ ] **T050** Run it all once at one commit: the tests in the spec's table, their importers and nearest neighbours, price, period and policy parity gates. `test-runner`. A failure goes back to an implementer.
- [ ] **T051** Update [audit.md](audit.md) with an "after" column, the board row, both changelogs (words for 005 T050, including why lifetime savings may drop). List what is not verified.
- [ ] **T052** Compare the code with the spec (`speckit-converge`) and add what is missing as new tasks.

## Phase 6: the account on the web, synced settings, reports on the web

Contract: [contracts/web-sync.md](contracts/web-sync.md) (S1 to S5). Everything runs against a **local** account service with made-up accounts. **Nobody deploys, creates a database or a secret, turns a service switch or sends mail**: those are
owner steps (T079). Not needed for 0.5.0.

- [ ] **T060** (FR-094, FR-068, FR-073 to FR-075) **Written by `spec-author-max`, not by an implementer**: the final contract. Needs: 005 T041. Repository: cheaper-web. Files: `docs/account/sync-contract-v1.md`,
  `docs/account/sync-contract-v1.json`, `docs/account/account-contract-v1.json` and `.md` (history payload taken out), `tests/unit/sync-contract.test.mjs` (new).
  - Do: routes, exact keys, value lists, limits, errors, how each row of `calls` was paid (`metered`, `flat`, `unknown`; FR-041 d, FR-074; the draft of S2 does not have this column yet) with its line in the consent text and the privacy page, consent text with version, the table "What each text must say" as data (a field that is in no row, or a row that a text does not name, turns the test red), examples for every state, the 15 conflict cases as `sync-conflicts.json`.
  - Done when: a fresh reviewer has passed privacy, conflict rules and plan rule, and it is on cheaper-web `dev`. T061 to T078 wait for it.
- [ ] **T061** (FR-062, FR-064, FR-066, FR-070, FR-098 g) *high* Lane F: local settings, and the yes or no about single features with its end time. Needs: T060, T035, 007 T010 and T011 (the lock). Files: `GW/app/features.py`, `GW/app/settings_local.py` (new), one line in a patch for `GW/app/app.py`,
  `GW/tests/test_settings_local.py` (new), `docs/feature-toggles/2026-12-24-settings-sync.md` (new).
  - Test: a batch is one write; a moved sequence number refuses it; edit times survive an old gateway; `source=sync` is not reported as a user's edit; the kill switch and environment win; files 0600.
- [ ] **T062** (FR-067, SC-021) *high* Lane F: no way round the proof. Needs: T061. Files: `GW/tests/test_sync_cannot_unlock.py` (new).
  - Test: for **every** registered feature without a valid record, a forged `on` through sync changes no byte that a stand-in provider receives; a refused wish stays refused after a made-up update. Taking the lock away turns it red.
- [ ] **T063** (FR-061, FR-063 to FR-066, FR-071, FR-072) *high* Lane F: the agent. Needs: T061. Files: `cli/src/account/sync/index.js`, `settings.js`, `lock.js` (new), `cli/src/account/client.js`, `cli/src/gateway.js`, `cli/bin/cheaper.js`,
  `cli/assets/gateway/app/stores.json`, `cli/src/uninstall.js`, `cli/test/sync_settings.test.js` (new).
  - Test: the 15 cases with false clocks; offline and back; gateway stopped; two programs at once; another account; first sign-in and Restore; waiting times after errors; no token in any log, argument or file.
  - Also find out by a real run whether the background service can read the CLI's stored sign-in on macOS without a prompt. If not, say so and let `cheaper sync` run by hand there.
- [ ] **T064** (FR-061, FR-063, FR-068, FR-090 to FR-092, FR-095) *high* Lane G: settings on the service. Needs: T060, 005 T042. Files: `workers/account/migrations/0004_sync.sql`, `src/settings.mjs`, `src/router.mjs`, `src/errors.mjs`, `src/sql.mjs`,
  `src/constants.mjs`, `tests/settings-*.test.mjs`, `tests/contract-drift.test.mjs`, `tests/sync-closed.test.mjs`.
  - Test: the same 15 cases; the same change twice; two changes at once; a free account; another account's ids; a revoked computer; unproven and unknown features; service switch off.
- [ ] **T065** [P] (FR-067) Feature list for the page. Needs: T060. Files: `scripts/export-features.js` (new), `cli/test/export_features.test.js` (new); cheaper-web `workers/account/src/feature-list.json` with its digest.
  - Test: a changed registry without a new export fails; the file holds id, name, one sentence, group, states and "may act", nothing else.
- [ ] **T066** (FR-060, FR-069, FR-086 to FR-089) *high* Lane G: Account and Features pages. Needs: T064, T065. Files: `workers/account/src/page-account.mjs`, `page-features.mjs` (new), `page-parts.mjs`, `static.mjs`, `live.mjs` (new), `style-*.mjs`, `http.mjs`
  (page policy), `tests/pages-*.test.mjs`, `tests/e2e/sync-pages.spec.js` (new); `web/admin.html` (one link, later).
  - Test: free and paid view; applied, waiting, refused; no script; keyboard; 360, 768, 1280; light and dark. Done when: the pictures were looked at.
- [ ] **T067** (FR-061, FR-071, FR-093, SC-026) *high* Lane H: the desktop runs the agent. Needs: T063, 005 T034 and T043, T041. Files: cheaper-desktop `src/account/index.js`, `src/account/contract.js`, `src/account/sync.js` (old history code taken out),
  `main.js` (start, wake, network), `scripts/test-account-*.js`, `docs/account/`.
  - Test: plain Node with the stand-in Electron. The removal and skip tests stay unchanged. **No Electron is started.**
- [ ] **T068** (FR-063, FR-069) Sync states on the dashboard. Needs: T063, T033. Files: `GW/app/dashboard.html`, `cli/test/sync_dashboard.test.js` (new). "Synced 14:05", "changed on the website" with Use mine, "waiting". Nothing shows without an account.
- [ ] **T069** (SC-020) Both directions, end to end. Needs: T064, T066, T067. Files: `tests/e2e/web-sync/run.mjs` (new), `docs/feature-toggles/2026-12-24-settings-sync.md`.
  - Do: local service, two stand-in computers, one browser: 20 changes each way, times written down.
- [ ] **T070** (FR-073 to FR-076, FR-079, FR-085, SC-022) *high* Agent: reports. Needs: T063, T016, T021. Files: `cli/src/account/sync/reports.js`, `consent.js` (new), `GW/app/savings_api.py` (hourly rows for one local day), `cli/test/sync_reports.test.js` (new),
  `GW/tests/test_report_days.py` (new).
  - Test: exact fields; `saved_u` is null unless the row was paid per token (FR-041); no machine figure in any request, also when the gateway has them; planted words found nowhere; unknown model becomes `other`; off by default; web can only turn off; the consent shown is the contract's text, word for word, amounts of money, computer id and call marks included; its version and date are stored and shown; no call marks with only one computer; changed consent text asks again; days sent again after `forget`; size and CPU written down.
- [ ] **T071** (FR-074, FR-075, FR-079, FR-083, FR-084, FR-090) *high* Service: receive and store, **with the deletion records in the same change** (review action 9). Needs: T060, T064. Files: `workers/account/src/deletions.mjs`, `src/sql.mjs`, `tests/deletions.test.mjs`, `workers/account/src/reports.mjs`, `src/report-crypto.mjs`, `tests/reports-schema.test.mjs`, `reports-access.test.mjs`, `reports-merge.test.mjs`,
  `reports-crypto.test.mjs` (new).
  - Test: one extra field refuses the whole request; lower `rev` ignored; two computers with copied chats; a copied computer; a removed computer frees its keys; a changed block does not decrypt; a device token cannot read. Restore, as in the existing test: rows put back after deleting one computer's reports are gone after the hourly run, the other computer's and later ones stay; the same for
    all reports; a record that cannot be written deletes nothing; a malformed record is ignored. Without the new record kind the test is red.
- [ ] **T072** (FR-082, FR-083, SC-024) Service: keep and delete. Needs: T071. Files: `src/purge.mjs`, `src/reports.mjs`, `src/account.mjs`, `tests/reports-retention.test.mjs`, `tests/reports-delete.test.mjs` (new), `docs/account/2026-12-24-privacy-requests-runbook.md` (how to delete one computer's reports for someone, and the restore steps, `REPORTS_OPEN` off and on again included).
  - Test: 400 made-up days; folding keeps every sum; delete one, all, account, each with its record written first; with `REPORTS_OPEN` off no report is shown or taken in; export holds the same sums.
- [ ] **T073** (FR-077, FR-078, FR-080, FR-081, FR-086 to FR-088, SC-023, SC-025) *high* Overview and Reports pages. Needs: T066, T071. Files: `src/page-overview.mjs`, `src/page-reports.mjs` (new), `src/static.mjs`, `tests/e2e/sync-pages.spec.js`,
  cheaper-app `cli/test/reports_web_parity.test.js` (new).
  - Test: the same store on both sides; a flat-fee computer leads with tokens and shows no "saved" amount (FR-041); each freshness state; one computer and all; loss, estimate, unknown price; free and paid. Load the data-visualisation guidance before drawing. Done when: phone pictures, light and dark, were looked at by
    someone who did not write the page.
- [ ] **T074** Measure. Needs: T072, T073. `test-runner`. Files: `docs/account/2026-12-24-sync-cost.md` (cheaper-web, new). A made-up year for 100 accounts on the local database: size, time of each page, bytes per day per computer. Compare with FR-085 and S2.
- [ ] **T075** (FR-096) Texts. Needs: T070. **Written by `spec-author`.** Files: cheaper-web `web/privacy.html`, `docs/account/2026-12-21-privacy-and-data.md`, `workers/account/tests/privacy-*.test.mjs`, the page texts in `workers/account/src/`; cheaper-app
  `GW/app/dashboard.html` and `GW/app/app.py` (the two "Nothing is sent anywhere" sentences), `README.md`.
  - Do: search all three repositories for claims that nothing leaves the computer, list each, and correct those that would be untrue for a user with sync. Rewrite the page's sync section from S2's table "What each text must say": "it sends no money amounts" and "for each day" go,
    because amounts of money and hours are sent; add the computer id, the call marks, the recovery history of up to 30 days, and that a deletion record can name one computer by its random id for 31 days. Check "What we never receive" against the marks, which are
    made from call ids. Prepared on a branch; it goes live only together with the opening.
  - Test: `privacy-*.test.mjs` compares the page with the same table; putting "no money amounts" back turns it red. Done when: spec, consent text and page name the same data.
- [ ] **T076** (FR-096) Legal review. Needs: T075. Files: cheaper-web `docs/legal/<date>-web-reports-review.md`. The owner names the reviewer; the owner's own review process may prepare it, and the document says plainly whether a lawyer took part. Points:
  legal basis and consent, times, backups, hosting provider and place, export and deletion, children, company name and contact. **Open findings keep `REPORTS_OPEN` off.**
- [ ] **T077** (FR-090 to FR-092) *high* Security review by someone who built none of it. Needs: T067, T071 to T073. Files: `docs/account/2026-12-24-sync-security-review.md` (cheaper-web, new). Another account's ids, stolen token, copied computer, forged plan, limits,
  logs, page policy. Every finding has a test or a reason.
- [ ] **T078** Close the web part: all tests of the spec's table at three named commits, 005's account tests, documents, audit's "after" column, list of what is not verified.
- [ ] **T079 Owner** (FR-097) Answer W1 to W5; the account runbook, staging, then production; `SETTINGS_SYNC_OPEN` first, `REPORTS_OPEN` only after T076. An agent reads back each step.

## Order

T001 and T002 first. Then lane A (T010, T011) beside T012, T020 and T040. T013 to T017 follow T012 and T010. T021 follows T010 and T020. Screens T030 to T035 in a row. T041 and T042 last.
**Smallest useful result**: T002, T010 to T012, T014, T040, T041: the right figure in the menu bar.

Phase 6: T060 first. Then T061 to T063 (cheaper-app) beside T064 to T066 (cheaper-web). T067 to T069 join them. T070 to T074 are the reports. T075 to T077 before any opening. If time is short, settings sync (T060 to T069) is useful alone.

## Requirements without a task

None. FR-024 is held by a test that exists in cheaper-desktop (`scripts/test-features.js`) and is looked at in T042.
