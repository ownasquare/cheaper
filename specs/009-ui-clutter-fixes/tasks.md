# Tasks: Plain words and calm screens

**Input**: [spec.md](spec.md), [plan.md](plan.md). **Date**: 2026-12-26.

**Format**: `[ID] [P?] (requirements) title. Files. Test. Done when.` `[P]` means: no file shared with a task of another lane that may run at the same time. Inside one lane tasks run in the order written.

**Owner tier**: *Impl* = `spec-implementer` (Sonnet, medium; high where marked). *Run* = `test-runner` (Haiku, low): runs what is written, reports, never diagnoses or edits. A red result goes back to *Impl*.

## Rules for every implementer

1. **Land first.** When source, test and document of a task are written: commit with explicit paths, fetch, merge `origin/dev`, push `<branch>:dev`, read back `git log origin/dev -1`. Only then run tests, at that commit. A fix is a new commit. No force-push, no `git add -A`, no stash.
2. **History.** `dev` of cheaper-app was rewritten on 2026-12-24. Never merge or push a branch cut before that.
3. **Worktree.** Sparse, under `/Volumes/General-Cache/worktrees/ownasquare/<repo>/<task>`, from a fresh `origin/dev`; check first that the path is free. No `node_modules` inside. cheaper-web and cheaper-desktop: never use the shared checkout (it is on `feat/vendor-expansion` and the frozen `fix/desktop-paid-tier`). Remove the worktree and branch, without force, when the lane is done.
4. **Tests.** Through `heavy-run.py`, one job at a time, named files only. Never a whole suite, never Cypress. Exit 75 or 70: report, do not repeat.
5. **Red first.** Show the new test failing on the parent commit. If that was not possible, say "red not shown".
6. **Not yours**: the list "Must not be touched" in the spec. A commit that stages `tagline.js` is blocked by a hook.
7. **Words.** No new claims, prices or figures. Made-up numbers in fixtures and pictures. No e-mail address, account or spend figure: cheaper-app is public.
8. **Board.** Keep your row in `docs/alignment/2026-12-20-thread-alignment-board.md` current.
9. **Electron** is not installed with scripts, started or built on this Mac.

## Partition and order

```
T001, T002 > lane A: T020 > T021 > T022 > T023 > T024 > T025 > T026 > T027 ──┐
(no wait)  > lane B: T010 > T011 > T012 > T013 > T014 > T015 ────────────────┤
T002       > lane C: T030 > T031 > T032 > T033 > T034 > T035 > T036 > T037 ──┼──> T060 > T061 > T090 > T091
(no wait)  > lane D: T040 > T041 > T042 > T043 (after T002) > T044 ──────────┘
```

| Lane | One writer for | Needs from another lane |
|---|---|---|
| A | `dashboard.html`, `report.html`, `cli/test/html.test.js`, its snapshot, `tests/e2e/`; from T022 on also `cli/test/plain_reasons.test.js` | T001 (turn), T002 (tokens), T011 before T022 |
| B | `cli/src/*`, `render-changelog.js`, the corpus, `cli/test/plain_reasons.test.js` until T011 is on `dev` | nothing |
| C | all of cheaper-web | T002 before T030; T015 before T034 |
| D | all of cheaper-desktop | T002 before T043 |

Lanes A, B, C, D run at the same time. T010 to T015 may start before T001. 005 T004 and T029 are done here (T040, T044): mark them in 005's list in the same commit.

---

## Phase 0. Before anything

- [ ] **T001** (all of B in the spec) Book the turn in `dashboard.html`. *Impl.* Files: the board. Do: one row for this spec with the four lanes; ask the writers of 002, 005 T043, 006, 007 and 008 for the turn; write that 008 T031 to T033 start from the result. Test: `git log origin/dev -1` on the board file. Done when: the row is on `origin/dev`, and
  no other row claims the file. If one does, lanes B, C, D go on and lane A waits; no second copy of the page.
- [ ] **T002** (FR-005) Token file and its first check. *Impl.* Files: new `docs/design/ui-tokens.json`, `docs/design/ui-tokens.md`, `cli/test/ui_tokens.test.js`. Do: contract C3 with states, sizes, both themes, name map, pairs with their contrast; the page `ui-tokens.md` also describes C1 and C2 with one example each. Test: `ui_tokens.test.js`: every role has two values; every listed pair
  reaches its ratio (computed); the dashboard's four theme blocks give the file's values; a planted wrong value fails. Done when: green. A real difference stands in a short list inside the test, with the value T020 must put in; T020 empties the list.

## Lane B. Plain words

- [ ] **T010** (FR-037) The list of real reasons. *Impl, high.* Files: new `cli/assets/gateway/tests/test_reason_corpus.py`, `cli/test/fixtures/reason_corpus.json`, `docs/ui/2026-12-26-plain-reasons.md`. Do: plan C4. Every writer in the spec is imported, none is edited. Test: itself: the list is current; every string that feeds a reason has an entry; a branch planted
  in a copied source text is caught; at least one entry for each of the 16 rows of FR-032, all codes of `store.REASONS`, the five of `metrics.py`, all classes of `skip_reasons.json`. Done when: green, with the number of entries and the ones marked `from: source` printed.
- [ ] **T011** (FR-030 to FR-036) The function. *Impl, high.* Files: new `cli/src/plain_reasons.js`, `cli/test/plain_reasons.test.js`; the document of T010. Test: every entry of the list gives its own text; forbidden words 0; `short` at most 90 characters; rows 1 to 16 in order (a hard request passed on unchanged reads "Kept"; "no risk/planning/repo-wide cue" reads "Nothing hard"; a provider comparison never says "Same model"); unknown,
  empty, very long, HTML and exception text; planted raw text is caught. Done when: green, and a reviewer has read each sentence beside the branch that writes it.
- [ ] **T012** (FR-040, FR-041, FR-025) `logs` and `monitor`. *Impl.* Files: `cli/src/logs.js`, `cli/src/monitor.js`, new `cli/test/plain_cli_output.test.js`, new `cli/test/raw_reason_kept.test.js`, `cli/test/monitor.test.js`, `docs/cli/` page. Test: terminal output holds the plain sentence and none of the forbidden words; `--json` and CSV are byte for byte as before; also run
  `peek.test.js` and `brand_cli_cells.test.js`. Done when: green; a row without a reason prints "No reason was recorded."
- [ ] **T013** (FR-042) `attribution`. *Impl.* Files: `cli/src/attribution_detail.js`, `cli/src/attribution_render.js`, their existing tests, `cli/test/plain_cli_output.test.js`. Test: 98 codes give four texts; counts of one class are added. Done when: green; no code with an underscore in the output.
- [ ] **T014** (FR-043) Start messages. *Impl.* Files: `cli/src/gateway.js` (messages only), `cli/src/launch.js` (messages only), `cli/test/plain_cli_output.test.js`. Test: for a gateway that exits, one that is late and an engine that is down: one sentence, a next step, then the path; a file made of random log lines never appears. Done when: green, plus the existing tests that import both files.
- [ ] **T015** (FR-055, generator) Changelog sections. *Impl.* Files: `scripts/render-changelog.js`, `cli/test/render_changelog.test.js`, `docs/changelog/` page. Do: one `<details>` per version, the first one open, version and date in its header. Test: the output holds exactly one open section; "Unreleased" is still left out; `--check` finds a change. Done when: green. The page itself is written in T034.

## Lane A. The dashboard (one writer, in this order)

- [ ] **T020** (FR-001 to FR-003, FR-005, FR-026) Shared parts. *Impl, high.* Files: `dashboard.html`; new `cli/test/ui_pattern.test.js`, `tests/e2e/ui-pattern.spec.js`; `docs/design/ui-tokens.md`. Do: C1 (target size, panel, Esc, focus), C2, print rule for closed sections, token values, bar class (confirm N4's cause in a browser first). Test: each icon has a name, a panel and 24 px; Enter,
  Space, Esc, focus back; open after three refreshes with the same scroll position; a planted icon without a name is caught; spent and saved bar share a base line. Done when: green on the seven existing icons.
- [ ] **T021** (FR-010 to FR-012) Basis line, and the count in the printed report. *Impl, high.* Files: `dashboard.html`, `report.html` (`measurementNarrative` uses `examined_calls`), new `cli/test/report_basis_counts.test.js`, `cli/test/html.test.js` (basis cases of both pages), `tests/e2e/liveness.spec.js`, `visual.spec.js`, `perf.spec.js`. Do: C5. The length check in `visual.spec.js` and `html.test.js` ("over 40 characters") becomes "is exactly one of the five texts". Tests that look for the acknowledgement press the icon and ask for `toBeVisible`. Test: five states on five tabs; one
  line at 390 px; 3 of 4 calls printed as "3 of 4" on both pages and never "4 of 4", no clause without counts; both layout-shift tests. Done when: green; `reserveBasisLine` is gone from page and tests.
- [ ] **T022** (FR-013, FR-030, FR-038) Logs, Monitor, Peek words and Logs width. Needs T011. *Impl, high.* Files: `dashboard.html` (copy between markers, `whyText`, `auditCost`, `renderRecent`, `renderPeek`, `harnessCell`, table styles), `cli/test/html.test.js`, `cli/test/plain_reasons.test.js` (byte comparison), new `tests/e2e/fit.spec.js`, `journey.spec.js`, `compliance.spec.js`. Test: every entry of the list
  shown through the page's own copy; Why uncut and Basis and Grain visible at 390, 940, 1280, 1440; a planted 600 px cell is caught; `esc()` still guards (security spec). Done when: green; the print tests at `html.test.js:4282` follow the new widths.
- [ ] **T023** (FR-014, FR-015, FR-020, FR-021) Reports. *Impl.* Files: `dashboard.html`, `cli/test/html.test.js`, `fit.spec.js`, `journey.spec.js`, `compliance.spec.js`, `attribution.spec.js`. Test: nothing cut at four widths; the bounds and one "Partly covered" mark visible; two years, months, one bucket and undated calls on the axis; Feature impact hides rows without calls and "Show all" brings them; first section open; height at most
  4,000 px. Done when: green; every text that moved is still in the page, word for word.
- [ ] **T024** (FR-016 to FR-019, FR-036) Features. *Impl, high.* Files: `dashboard.html`, new `cli/test/features_groups.test.js`, new `tests/e2e/features-tab.spec.js`, `cli/test/html.test.js`, `cli/test/fixtures/attribution-flag-off.snapshot.json`, `attribution.spec.js`, `cli/test/attribution_dashboard_*.test.js`. Do: C5. The number of groups and rows comes from the data, never from this
  file. Test: a list whose groups alternate gives one accordion each; 177 rows show 25; search by keyboard; `#features?f=<id>` opens a closed group; late evidence moves nothing; heights; the stand-down codes read as four texts. Done when: green; the switches work as before.
- [ ] **T025** (FR-021 to FR-024) Dashboard tab, header, access page. *Impl.* Files: `dashboard.html`, `cli/test/html.test.js`, `cli/test/dashboard_brand.test.js`, `cli/test/layer_savings_panel.test.js`, `cli/test/profile_dashboard.test.js`, `liveness.spec.js`, `analytics.spec.js`, `analytics-real.spec.js`, `a11y.spec.js`, `ui-pattern.spec.js`. Test: the cards of `#statCards` and their order unchanged ("Total
  routed" is read by the acceptance run); readiness absent without scores; "paid plans" 0 times; on a phone the Saved card is on the first screen; the Monitor line visible, its command in the panel. Done when: green.
- [ ] **T026** (FR-004, FR-006, FR-025, FR-027) Sweep. *Impl.* Files: `dashboard.html`, `ui-pattern.spec.js`, `perf.spec.js` (read only). Test: visible paragraphs over 160 characters 0, with a planted one caught; rows with more than two text buttons 0 outside the exceptions; Logs hint reads "model or chat" and the search still finds raw text; size limits not raised. Done when: green.
- [ ] **T027** (documents) *Impl.* Files: `docs/ui/2026-12-26-dashboard-calm-screens.md`, `docs/cli/` page where it describes the tabs. Test: none by machine (document only); the reviewer opens each link. Done when: the page says what moved where, why, and which tests prove it. Give the turn back on the board.

## Lane C. Website

- [ ] **T030** (FR-005, FR-050 to FR-053) Tokens, header, footer. *Impl, high.* Files: new `scripts/sync-chrome.mjs`, `web/js/site-config.js`, `web/js/info.js`, `vendor/ui-tokens.json`; `web/style.css`, `web/js/theme.js`, the 23 pages (markers only); new `tests/unit/chrome-sync.test.mjs`, `tests/unit/ui-tokens.test.mjs`, `tests/e2e/nav.spec.js`; `layout-contract.spec.js`, `docs/` page. Test: 23 of 23 equal, a planted
  change caught, `../` right in `compare/`; phone menu by keyboard; everything visible without JavaScript; both switches off give 0 links, on give one named icon; theme button on the home page styled. Done when: green; no other lane C task runs before this one is on `dev`.
- [ ] **T031** (FR-054) Trackers. *Impl.* Files: the tracker pages, `web/js/trackers.js`, `web/js/tracker-widgets.js`, `web/style.css`, new `tests/e2e/calm-pages.spec.js`, `vendor-trackers.spec.js`. Test: calculator first; one open section; Qwen title once; 42 inputs named and a planted nameless one caught; settings absent, not faded; slider parts 3 to 1 in both themes. Done when: green.
- [ ] **T032** (FR-055, FR-056) Method and comparison pages. *Impl.* Files: `web/method.html`, `web/compare/*.html`, `web/style.css`, `tests/support/public-phrases.js`, `tests/unit/public-copy.test.mjs`, `calm-pages.spec.js`, `feature-evidence-pages.spec.js`. Test: `#feature-grades` and `#corrections` open their section; the editor's sentence 0 times on three pages; no word broken at 390 px; marks have text. Done when: green.
- [ ] **T033** (FR-057) Tools, download, love, pricing, admin. *Impl.* Files: `web/supported-tools.html`, `post-download.html`, `love.html`, `pricing.html`, `admin.html`, their scripts, `web/style.css`, `calm-pages.spec.js`, `pricing.spec.js`, `docs-tool-list.spec.js`. Test: button and command never overlap at 390 and 1440; one star and one sponsor button; no "Your number" card without a number, and still no made-up number; prices unchanged. Done when: green.
- [ ] **T034** (FR-055) Changelog page. Needs T015. *Impl.* Files: `web/changelog.html`, `calm-pages.spec.js`. Do: run `render-changelog.js --page <worktree>/web/changelog.html`; never without `--page`. Test: `--check --page` exits 0; first section open; a link to a version opens it. Done when: green. The newest entry stays 0.4.2 until 005 T050.
- [ ] **T035** (FR-058, FR-059) Account pages. *Impl.* Files: `workers/account/src/page-*.mjs`, `page-parts.mjs`, `style-tokens.mjs`, `style.mjs`, `workers/account/tests/pages-markup.test.mjs`, `pages-design.test.mjs`. Test: notice word for word, visible, before the button and after the fields; no plan words; primary button is the accent. Done when: green. No plan or usage is added (G2).
- [ ] **T036** (documents) *Impl.* Files: `docs/` page for header, switches and info icon; `README.md`. Test: `--check` of T030. Done when: it says who may switch `account` on and when.
- [ ] **T037** *Run.* The lane's tests, named, at the final commit; then the pictures of FR-080 for the changed pages. Files: none. Test: the spec files named in T030 to T035, each by path. Done when: counts, failed names and picture paths are reported; nothing is deployed.

## Lane D. Desktop

- [ ] **T040** (FR-074; 005 T004) Rescue branch. *Impl.* Files: none in the tree; `docs/release/provenance-0.5.0.md` in cheaper-app if 005 has it, else the board row. Do: list the three commits' files; look for secrets, addresses and spend figures (the repository is public: stop and report if one is found); push `wt/tray-savings` as `rescue/tray-savings-2026-12-15`, no merge. Test: `git ls-remote
  origin` shows `1c32e1b`. Done when: shown, and the decision with its reason is written down.
- [ ] **T041** (FR-071) Delete `renderer/`. *Impl.* Files: `renderer/*`, `package.json`, `scripts/test-analytics.js`, `scripts/test-features.js`, `scripts/test-brand.js`, `README.md`, docs that name it. Test: the three scripts; `loadFile` proof still there and fails when a `loadFile` call is planted; `src/analytics.js`, `src/features.js` and the bridge still tested; nothing in the repository names `renderer/`. Done when: green.
- [ ] **T042** (FR-070) Error page. *Impl.* Files: new `src/start-error.js`, `main.js`, `src/brand.js`, new `scripts/test-start-error.js`, `scripts/test-brand.js`, `package.json` (test line). Test: five facts, five sentences; an unknown fact gives the last row; log text, a token or a path with a user name never on the page (the path is shown with `~`); Retry works. Done when: green; the pinned digest of the old page still holds.
- [ ] **T043** (FR-072, FR-005) Welcome panel and colours. Needs T002. *Impl.* Files: `src/account/welcome.js`, `src/brand.js` (colour values), `docs/brand/ui-tokens.json`, `scripts/test-account-welcome.js`, `scripts/test-brand.js`. Test: panel in the flow; script hash and exact-page trust still hold; contrast of each pair; copied tokens equal the source. Done when: green; seen in the pictures of T061.
- [ ] **T044** (FR-073; 005 T029) Current Electron. *Impl, high.* Files: 005 T029. Test: 005 T029. Done when: 005 T029, unchanged; versions are looked up on that day. If 005 has already started it, this task is closed with a pointer.

## Phase 6. Together

- [ ] **T060** (SC-002 to SC-008, FR-027) The dashboard as a whole. *Run*, then *Impl* for the baselines. Files: `tests/e2e/visual.spec.js` (Features tab added), its `-snapshots`, `cli/test/plain_reasons.test.js`. Test: every spec file named in lane A, at the lane's last commit in all projects; look at every picture; only then renew the baselines, once. Measure LCP, INP and CLS with the seeded store. Done when: all named tests green, each renewed
  picture has a line saying what was seen, the three figures are written down (a missing one as `unverified`).
- [ ] **T061** (FR-080) Pictures. *Run* takes them, a fresh reader judges them. Files: `docs/ui/2026-12-26-picture-review.md`; the picture files stay outside the repository. Do: dashboard five tabs at 390, 940, 1440; five website pages of each kind at 390 and 1440; desktop welcome, waiting and error page from GitHub's machines or as plain HTML in a browser. Light and dark. Test: the list in the file is complete
  against FR-080. Done when: every fault found is fixed or listed with an owner.
- [ ] **T090** (FR-081; evidence for 005 T063) Close the review. *Impl.* Files: `docs/ui/2026-12-24-ui-clutter-review.md`, `specs/009-ui-clutter-fixes/spec.md` (status line) and this list. Test: 30 review IDs and N1 to N13 each have a status and a commit that is on `origin/dev`. Done when: shown by a script in the commit message; nothing says "released".
- [ ] **T091** Clean up. *Impl.* Files: none. Do: remove worktrees and branches without force, stop what was started, board rows to "done", write what was not verified. Test: `git worktree list` in three repositories. Done when: none of this work's paths is left.

---

## Which task meets which requirement

| Requirement | Task | Requirement | Task |
|---|---|---|---|
| FR-001, 002, 003 | T020, T030 | FR-040, 041 | T012 |
| FR-004, 006 | T026, T030 to T033 | FR-042 | T013 |
| FR-005 | T002, T020, T030, T043 | FR-043 | T014 |
| FR-010, 011, 012 | T021 | FR-050 to 053 | T030 |
| FR-013 | T022 | FR-054 | T031 |
| FR-014, 015 | T023 | FR-055 | T015, T032, T034 |
| FR-016 to 019 | T024 (Reports height: T023) | FR-056 | T032 |
| FR-020 | T023 | FR-057 | T033 |
| FR-021 | T023, T025 | FR-058, 059 | T035 |
| FR-022, 023, 024 | T025 | FR-070 | T042 |
| FR-025 | T012, T026 | FR-071 | T041 |
| FR-026 | T020 | FR-072 | T043 |
| FR-027 | T026, T060 | FR-073 | T044 |
| FR-030 to 036 | T011, T022, T024 | FR-074 | T040 |
| FR-037 | T010 | FR-080 | T037, T061 |
| FR-038 | T022 | FR-081 | T090 |

33 tasks: 2 first, 6 in lane B, 8 in lane A, 8 in lane C, 5 in lane D, 4 together.
