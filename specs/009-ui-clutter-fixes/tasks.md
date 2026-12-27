# Tasks: Plain words and calm screens

**Input**: [spec.md](spec.md), [plan.md](plan.md). **Date**: 2026-12-26.

**Format**: `[ID] [P?] (requirements) title. Files. Test. Done when.` `[P]` means: no file shared with a task of another lane that may run at the same time. Inside one lane tasks run in the order written.

**Owner tier**: *Impl* = `spec-implementer` (Sonnet, medium; high where marked). *Run* = `test-runner` (Haiku, low): runs what is written, reports, never diagnoses or edits. A red result goes back to *Impl*.

## Rules for every implementer

1. **Land first.** When source, test and document of a task are written: commit with explicit paths, fetch, merge `origin/dev`, push with `git push origin HEAD:refs/heads/dev` (the form `<branch>:dev` is refused on this Mac with exit 77), each as its own command, then read back with `git ls-remote origin refs/heads/dev`. Only then run tests, at that commit. A fix is a new commit. No force-push, no `git add -A`, no stash.
2. **History.** `dev` of cheaper-app was rewritten on 2026-12-24. Never merge or push a branch cut before that.
3. **Worktree.** Sparse, under `/Volumes/General-Cache/worktrees/ownasquare/<repo>/<task>`, from a fresh `origin/dev`; check first that the path is free. No `node_modules` inside. cheaper-web and cheaper-desktop: never use the shared checkout (it is on `feat/vendor-expansion` and the frozen `fix/desktop-paid-tier`). Remove the worktree and branch, without force, when the lane is done.
4. **Tests.** Through `heavy-run.py`, one job at a time, named files only. Never a whole suite, never Cypress. Exit 75 or 70: report, do not repeat.
5. **Red first.** Show the new test failing on the parent commit. If that was not possible, say "red not shown".
6. **Not yours**: the list "Must not be touched" in the spec. Nothing stops you: the commit hook only runs the tagline test, and a sparse worktree does not hold the hook. Read `git diff --cached --stat` before each commit.
7. **Words.** No new claims, prices or figures. Made-up numbers in fixtures and pictures. No e-mail address, account or spend figure: cheaper-app is public.
8. **Board.** Read it before the first edit. One row per lane in `docs/alignment/2026-12-20-thread-alignment-board.md`; a lane edits its own row only, as its own commit.
9. **Electron** is not installed with scripts, started or built on this Mac.
10. **This folder.** Nobody edits `specs/009-ui-clutter-fixes/` while the lanes run, with two exceptions: T011 may add a row to FR-032, T022 writes the width into FR-013. T090 ticks the boxes and names the commits.
11. **`plain_reasons.js`** belongs to lane B until T022 has put its copy into the page. From then on a change to the copied part is one commit with all copies, by lane A.

## Partition and order

```
T001, T002 > lane A: T020 > T021 > T022 > T062 > T023 > T063 > T064 > T024 > T025 > T065 > T026 > T066 > T027 ──┐
(no wait)  > lane B: T010 > T011 > T012 > T013 > T014 > T015 ────────────────────────────────────────────────────┤
T002       > lane C: T030 > T031 > T032 > T033 > T034 > T035 > T036 > T037 ──────────────────────────────────────┼──> T060 > T061 > T090 > T091
(no wait)  > lane D: T040 > T041 (landed) > T042 (landed) > T067 > T043 (after T002) > T044 (code landed) ───────┘
```

| Lane | One writer for | Needs from another lane |
|---|---|---|
| A | `dashboard.html`, `report.html`, `cli/test/html.test.js`, its snapshot, `tests/e2e/`, `cli/src/reports.js`, `cli/src/savings.js`; from T022 on also `cli/src/plain_reasons.js` and `cli/test/plain_reasons.test.js` | T001 (turn), T002 (tokens); T011 before T022; T013 before T064 (both write `docs/cli/plain-words.md` and `peek.test.js`); T014 before T066 (word list) |
| B | the other files of `cli/src/` named in its tasks, `render-changelog.js`, the corpus, `plain_reasons.js` and its test until T022 | nothing |
| C | all of cheaper-web | T002 before T030; T015 before T034 |
| D | all of cheaper-desktop | T002 before T043 |

Lanes A, B, C, D run at the same time. T010 to T015 may start before T001, except T012 and T014: `monitor.js`, `gateway.js` and `autostart.js` have other writers too, so they need the rows of T001. 005 T004 and T029 are done here (T040, T044): 005's list is in cheaper-app, so T090 marks them there.

---

## Phase 0. Before anything

- [ ] **T001** (all of B in the spec) Book the turns. *Impl.* Files: the board. Do: one row for each of the lanes A, B and C (lane D has its row since `070d145f`); ask there the writers of 002, 005 T043, 006, 007 and 008 for the turn in `dashboard.html`, and 008 (T015, T017) and 002 also for `report.html`, `reports.js`, `monitor.js`, `gateway.js`, `autostart.js`; write that
  008 T031 to T033 start from the result. Test: `git log origin/dev -1` on the board file. Done when: the rows are on `origin/dev`, and no other row claims the files. If one does, the other lanes go on and that lane waits; no second copy of the page.
- [ ] **T002** (FR-005) Token file and its first check. *Impl.* Files: new `docs/design/ui-tokens.json`, `docs/design/ui-tokens.md`, `cli/test/ui_tokens.test.js`. Do: contract C3 with states, sizes, both themes, name map, pairs with their contrast; the page `ui-tokens.md` also describes C1 and C2 with one example each. Test: `ui_tokens.test.js`: every role has two values; every listed pair
  reaches its ratio (computed); the dashboard's four theme blocks give the file's values; a planted wrong value fails. Done when: green. A real difference stands in a short list inside the test, with the value T020 must put in; T020 empties the list.

## Lane B. Plain words

- [ ] **T010** (FR-037) The list of real reasons. *Impl, high.* Files: new `cli/assets/gateway/tests/test_reason_corpus.py`, `cli/test/fixtures/reason_corpus.json`, `docs/ui/2026-12-26-plain-reasons.md`. Do: plan C4. Every writer in the spec is imported, none is edited; each entry has the reason as stored (cut at 300) and the call's `tier`. Test: itself: the list is current; every
  string that feeds a reason has an entry; a branch planted in a copied source text is caught; at least one entry for each of the 22 rows of FR-032, one cut reason for each of the rows 3, 4, 5, 8, 9a, 9b, 9c and 11, all codes of `store.REASONS`, the five of `metrics.py`, all classes of `skip_reasons.json`, the ranking codes, the nine period labels. Done when: green, with the
  number of entries and the ones marked `from: source` printed.
- [ ] **T011** (FR-030 to FR-037, FR-082, FR-084) The functions. *Impl, high.* Files: new `cli/src/plain_reasons.js`, `cli/test/plain_reasons.test.js`; the document of T010; `specs/009-ui-clutter-fixes/spec.md` only if a row is added. Do: all functions of plan C4, those for periods and store notices included. Test: every entry of the list gives its own text; forbidden words 0; `short` at
  most 90 characters; the 22 rows in order (a hard request passed on unchanged reads "Kept"; "no risk/planning/repo-wide cue" reads "Nothing hard"; a provider comparison never says "Same model"); **no sentence names another size than the entry's `tier`**, and without a `tier` none names a size; a planted wrong size is caught; a pattern or user words that hold a text of
  the table change nothing, while `risk/planning/repo-wide`, `simple/short` and `x/y` survive the emptying; the literals of `classify.js`; unknown, empty, 300 and more characters, HTML and exception text; planted raw text is caught. Done when: green, and a reviewer has read each sentence beside the branch that writes it and asked: is it a report, is it true for every case of this branch?
- [ ] **T012** (FR-036, FR-040, FR-041, FR-082, FR-083, FR-089, FR-025) `logs` and `monitor`. *Impl.* Files: `cli/src/logs.js`, `cli/src/monitor.js`, new `cli/test/plain_cli_output.test.js`, new `cli/test/fixtures/internal_words.json`, new `cli/test/raw_reason_kept.test.js`, `cli/test/monitor.test.js`, `cli/test/peek.test.js` (it pins "could NOT BE READ"), new `docs/cli/plain-words.md`. Test: terminal output
  holds the plain sentence and no word of the list; each store notice has its count and its sentence; the first line of `cheaper logs` is the one of FR-083; a kept call reads "kept" in `cheaper monitor`; `--json` and CSV are byte for byte as before; also run `brand_cli_cells.test.js`. Done when: green; a row without a reason prints "No reason was recorded."
- [ ] **T013** (FR-042, FR-036) `cheaper features`. *Impl.* Files: `cli/src/attribution_detail.js`, `cli/src/attribution_render.js`, `cli/test/attribution_render.test.js`, `attribution_cli.test.js`, `attribution.test.js`, `cli/test/plain_cli_output.test.js`, `docs/cli/plain-words.md`. Test: 98 stand-down codes give four texts and the five ranking codes five; counts of one class are added;
  apart from feature ids and the one bracket in `explain` no word with an underscore in the output; `--json` unchanged. Done when: green. The command `cheaper attribution` does not exist.
- [ ] **T014** (FR-043) Start messages. *Impl.* Files: `cli/src/gateway.js`, `cli/src/launch.js`, `cli/src/autostart.js` (messages only), `cli/test/plain_cli_output.test.js`, `cli/test/gateway.test.js` (it pins "exited immediately" and "front door is up"), `cli/test/autostart.test.js`. Test: for a gateway that exits, one that is late, an engine that is down and a log that cannot be
  protected: one sentence, a next step, then the path; a file made of random log lines never appears. Done when: green, plus the existing tests that import the three files.
- [ ] **T015** (FR-055, generator) Changelog sections. *Impl.* Files: `scripts/render-changelog.js`, `cli/test/render_changelog.test.js`, a new page in `docs/changelog/`. Do: one `<details>` per version, the first one open, version and date in its header. Test: the output holds exactly one open section; "Unreleased" is still left out; `--check` finds a change. Done when: green. The page itself is written in T034.

## Lane A. The dashboard (one writer, in this order)

- [ ] **T020** (FR-001 to FR-003, FR-005, FR-026) Shared parts. *Impl, high.* Files: `dashboard.html`; new `cli/test/ui_pattern.test.js`, `tests/e2e/ui-pattern.spec.js`; `cli/test/ui_tokens.test.js` (its list of differences becomes empty), `cli/assets/gateway/tests/test_dashboard_contrast.py` (run; changed only if a token name changes); `docs/design/ui-tokens.md`. Do: C1 (box of 24 px,
  panel, Esc, focus), C2, token values, bar class (confirm N4's cause in a browser first). Test: each icon has a name, a panel and a box of 24 px, and the test found at least the eight of today; Enter, Space, Esc, focus back; open after three refreshes with the same scroll position; a planted icon without a name is caught; spent and saved bar share a base line. Done
  when: green on the eight existing icons.
- [ ] **T021** (FR-010 to FR-012) Basis line, and the counts in the printed report. *Impl, high.* Files: `dashboard.html`, `report.html` (`measurementNarrative`), new `cli/test/report_basis_counts.test.js`, `cli/test/html.test.js` (basis cases of both pages, among them "8 of 8 priced calls"), `tests/e2e/liveness.spec.js`, `visual.spec.js`, `perf.spec.js`. Do: C5. The length check in
  `visual.spec.js` and `html.test.js` ("over 40 characters") becomes "is exactly the text of its row in FR-010", read from what is visible. Tests that look for the acknowledgement press the icon and ask for `toBeVisible`. Test: the six rows on five tabs; one line at 390 px in both font tests; 3 measured of 4 recorded calls read "Of all 4 recorded calls, 3 carried usage the provider reported." on both pages, and "4 of 4" is nowhere; an
  unmeasured basis with measured calls names none of them; no clause without counts; before the first answer no word of updating; both layout-shift tests. Done when: green; `reserveBasisLine` is gone from page and tests.
- [ ] **T022** (FR-013, FR-030, FR-036, FR-038) Logs, Monitor, Peek words and Logs width. Needs T011. *Impl, high.* Files: `dashboard.html` (copy between markers, `whyText`, `auditCost`, `renderRecent`, `renderPeek`, `harnessCell`, table styles), `cli/test/html.test.js`, `cli/test/plain_reasons.test.js` (byte comparison), new `tests/e2e/fit.spec.js`, `journey.spec.js`, `compliance.spec.js` (its title pattern "no figure is claimed" becomes the new sentences), `specs/009-ui-clutter-fixes/spec.md` (the width in FR-013). Test: every entry of the list
  shown through the page's own copy; a kept call reads "kept" in Monitor, one without a size "not recorded"; Why uncut and Basis and Grain visible at 390, 940, 1280, 1440; a planted 600 px cell is caught; `esc()` still guards (security spec). Done when: green; the print tests at `html.test.js:4282` follow the new widths.
- [ ] **T062** (FR-082, FR-083) Logs: notices, heading, columns. Needs T011. *Impl.* Files: `dashboard.html`, `cli/test/html.test.js`, `tests/e2e/fit.spec.js`, `journey.spec.js`, `docs/ui/2026-12-26-plain-reasons.md`. Test: each count of the footer gives its sentence, visible, and none without a count; header cells keep their exact texts; the one icon explains all twelve columns; no tooltip begins
  "Non-hideable", and Basis and Grain are still marked `locked`. Done when: green.
- [ ] **T023** (FR-014, FR-015, FR-020, FR-021, FR-036) Reports. *Impl.* Files: `dashboard.html`, `cli/test/html.test.js`, `fit.spec.js`, `journey.spec.js`, `attribution.spec.js`. Test: nothing cut at four widths; the bounds visible; two years, months, one bucket and undated calls on the axis; Composition shows "kept" and "not recorded" instead of codes; Feature impact hides rows without calls and "Show all" brings them; first section open; height at most
  4,000 px. Done when: green; every text that moved is still in the page, word for word. The notes under the periods stay as they are until T063.
- [ ] **T063** (FR-036, FR-038, FR-084, FR-087) Period marks and paper. Needs T011. *Impl, high.* Files: `dashboard.html`, `report.html` (chips, the names in its group tables, and the codes in the tooltip of "Not priced"), `cli/test/html.test.js`, new `tests/e2e/paper.spec.js`, `compliance.spec.js`, `regression.spec.js`, `fit.spec.js`. Do: `suppressionNotes()` stays untouched in its three copies. Test: each of the nine labels gives its mark
  and its sentence, a tenth, planted one gives "See note"; two labels give the first mark and both sentences; the gateway's note is behind the icon word for word; the row of old chats says that it is kept apart, visibly; a PDF of each tab made with `page.pdf()` holds the basis explanation, every mark's sentence and as many dollar figures as the page, and a section never
  opened on screen is in it. Done when: green.
- [ ] **T064** (FR-036, FR-082, FR-084) The same words in `cheaper reports` and `cheaper savings`. *Impl.* Files: `cli/src/reports.js`, `cli/src/savings.js`, `cli/test/html.test.js` (it runs both), `cli/test/reports.test.js`, `savings.test.js`, `peek.test.js`, `docs/cli/plain-words.md`. Test: marks, sentences and group names as in the page; store notices as in `cheaper logs`; "half-open", "disjoint" and "chat-grain" are gone; figures and
  `--json` unchanged. Done when: green.
- [ ] **T024** (FR-016 to FR-019, FR-036) Features. *Impl, high.* Files: `dashboard.html`, new `cli/test/features_groups.test.js`, new `tests/e2e/features-tab.spec.js`, `cli/test/html.test.js`, `cli/test/fixtures/attribution-flag-off.snapshot.json`, `attribution.spec.js`, `cli/test/attribution_dashboard_*.test.js`, `a11y.spec.js` and `smoke.spec.js` (their lists of tabs lack Features). Do: C5. The number of groups and rows comes from the data, never from this
  file. Test: a list whose groups alternate gives one accordion each; 177 rows show 25; search by keyboard; `#features?f=<id>` opens a closed group, also for the 30th row and against a remembered filter; the counts of all accordions add up to the number of features and no feature is there twice; late evidence moves nothing; heights; the stand-down codes read as four texts. Done when: green; the switches work as before.
- [ ] **T025** (FR-021 to FR-024) Dashboard tab, header, access page. *Impl.* Files: `dashboard.html`, `cli/test/html.test.js`, `cli/test/dashboard_brand.test.js`, `cli/test/layer_savings_panel.test.js`, `cli/test/profile_dashboard.test.js`, `liveness.spec.js`, `analytics.spec.js`, `analytics-real.spec.js`, `a11y.spec.js`, `ui-pattern.spec.js`. Test: the cards of `#statCards` and their order unchanged ("Total
  routed" is read by the acceptance run); readiness absent without scores; "paid plans" 0 times; on a phone the Saved card is on the first screen; the Monitor line visible, its command in the panel. Done when: green.
- [ ] **T065** (FR-085, FR-086, FR-034) Price line and small print. *Impl.* Files: `dashboard.html`, `cli/test/html.test.js`, `cli/test/attribution_dashboard_surfaces.test.js`, `cli/test/layer_savings_panel.test.js`, `visual.spec.js` (`expectProvenanceStated`), `liveness.spec.js`, `layer-savings.spec.js`, `attribution.spec.js`. Test: the price sentence with its date visible on five tabs, the rest after one press; a list
  of 46 days and missing prices each show their warning without a press; each place of the FR-086 table shows its text; the labels of "Calls we could not price" are the sentences of FR-034. Done when: green; nothing was lost that stood there before.
- [ ] **T026** (FR-004, FR-006, FR-025, FR-027) Sweep. *Impl.* Files: `dashboard.html`, `ui-pattern.spec.js`, `perf.spec.js` (read only). Test: visible texts over 160 characters 0 outside opened `.info-pop` panels, table cells and rows included, with a planted long sentence in a block, in a cell and in a note row each caught, and at least 200 texts read; rows with more than two text buttons 0 outside the exceptions; Logs hint reads "model or chat" and the search still finds raw text; size limits not raised. Done when: green.
- [ ] **T066** (FR-088, FR-089) Every display, and no internal words. *Impl.* Files: new `tests/e2e/words.spec.js`, `fit.spec.js`, `ui-pattern.spec.js`, `cli/test/fixtures/internal_words.json`, `dashboard.html` and `report.html` for what it finds. Test: the word list over everything visible on five tabs, first as opened, then with all sections and panels open, and over the printed report; the free places
  are named one by one in the test; at least 200 texts read; a planted word in each of the three states is caught. 320 px, 200% zoom, `forcedColors: 'active'`, `reducedMotion: 'reduce'`, a 60-character model name, a Hebrew and a Chinese tool name. Done when: green; a word that cannot go is in G11 with its owner, never quietly on the free list.
- [ ] **T027** (documents) *Impl.* Files: `docs/ui/2026-12-26-dashboard-calm-screens.md`. Test: none by machine (document only); the reviewer opens each link. Done when: the page says what moved where, why, and which tests prove it. Give the turn back on the board.

## Lane C. Website

- [ ] **T030** (FR-005, FR-050 to FR-053) Tokens, header, footer. *Impl, high.* Files: new `scripts/sync-chrome.mjs`, `web/js/site-config.js`, `web/js/info.js`, `vendor/ui-tokens.json`; `web/style.css`, `web/theme.js`, the 23 pages (markers only); new `tests/unit/chrome-sync.test.mjs`, `tests/unit/ui-tokens.test.mjs`, `tests/e2e/nav.spec.js`; `layout-contract.spec.js`, `pricing.spec.js` (`:377`), `responsive-overflow.spec.js` (its free strip `.navlinks` goes), `workers/account/tests/privacy-page.test.mjs` (`:29`, one script more);
  `workers/account/tests/mutation/page-mutations.mjs` if an anchor moves; run `vendor-trackers.spec.js`, `privacy-claims.test.mjs`, `waitlist-config.test.mjs`; a new page in `docs/responsive-layout/`. Test: 23 of 23 equal, a planted
  change caught, `../` right in `compare/`; phone menu by keyboard; everything visible without JavaScript; both switches off give 0 links in the header, on give one named icon; Pricing, Privacy and License are open in the footer of all pages, and every page can be reached by links from the home page; theme button on the home page styled. Done when: green; no other lane C task runs before this one is on `dev`.
- [ ] **T031** (FR-054) Trackers. *Impl.* Files: the tracker pages, `web/js/trackers.js`, `web/js/tracker-widgets.js`, `web/style.css`, new `tests/e2e/calm-pages.spec.js`, `vendor-trackers.spec.js`. Test: calculator first; one open section; Qwen title once; 42 inputs named and a planted nameless one caught; settings absent, not faded; slider parts 3 to 1 in both themes. Done when: green.
- [ ] **T032** (FR-055, FR-056) Method and comparison pages. *Impl.* Files: `web/method.html`, `web/compare/*.html`, `web/style.css`, `tests/support/public-phrases.js`, `tests/unit/public-copy.test.mjs`, `calm-pages.spec.js`, `feature-evidence-pages.spec.js`. Test: `#feature-grades` and `#corrections` open their section; the editor's sentence 0 times on three pages; no word broken at 390 px; marks have text. Done when: green.
- [ ] **T033** (FR-057) Tools, download, love, pricing, admin. *Impl.* Files: `web/supported-tools.html`, `post-download.html`, `love.html`, `pricing.html`, `admin.html`, their scripts, `web/style.css`, `calm-pages.spec.js`, `pricing.spec.js`, `docs-tool-list.spec.js`. Test: button and command never overlap at 390 and 1440; one star and one sponsor button; no "Your number" card without a number, and still no made-up number; prices unchanged. Done when: green.
- [ ] **T034** (FR-055) Changelog page. Needs T015. *Impl.* Files: `web/changelog.html`, `calm-pages.spec.js`. Do: run `render-changelog.js --page <worktree>/web/changelog.html`; never without `--page`. Test: `--check --page` exits 0; first section open; a link to a version opens it. Done when: green. The newest entry stays 0.4.2 until 005 T050.
- [ ] **T035** (FR-058, FR-059) Account pages. *Impl.* Files: `workers/account/src/pages.mjs` (the sign-up page), `page-account.mjs`, `page-parts.mjs`, `style-tokens.mjs`, `style-base.mjs`, `workers/account/tests/pages-markup.test.mjs`, `pages-design.test.mjs`, `tests/e2e/auth.spec.js`, `tests/mutation/page-mutations.mjs`. Test: notice word for word, on screen in the browser, after the password and the person
  check, directly before the button, not in a `<details>`, not hidden, not scrolling; the button's `aria-describedby` is the notice; a planted folded notice is caught; no plan words; primary button is the accent. Done when: green. No plan or usage is added (G2).
- [ ] **T036** (documents) *Impl.* Files: `docs/` page for header, switches and info icon; `README.md`. Test: `--check` of T030. Done when: it says who may switch `account` on and when.
- [ ] **T037** *Run.* The lane's tests, named, at the final commit; then the pictures of FR-080 for the changed pages. Files: none. Test: the spec files named in T030 to T035, each by path. Done when: counts, failed names and picture paths are reported; nothing is deployed.

## Lane D. Desktop

- [ ] **T040** (FR-074; 005 T004) Rescue branch. *Impl*, then the coordinator or the owner. Files: none in the tree; the lane's board row. Do: read **every** added line and message of the three commits (1,195 lines, 47 of them in the lock file; the repository is public and a push cannot be taken back); stop at a secret, an address, a home folder or any figure that is not plainly made up; push, no merge: `git push origin refs/heads/wt/tray-savings:refs/heads/rescue/tray-savings-2026-12-15`. *Read by the lane and again by the review, which checked the lock file by script (three test packages, all from the npm registry): nothing found.* **Blocked**: on 2026-12-26 this Mac's command guard refused the push twice (exit 77). Nobody gets around it; the coordinator or the owner pushes. Test: `git ls-remote origin` shows `1c32e1b`. Done when: shown, and the decision with its reason is written down.
- [ ] **T041** (FR-071) Delete `renderer/`. **Landed**: `39b5f66`, `5f02135`; the lane reports its tests green. *Impl.* Files: `renderer/*`, `package.json`, `scripts/test-analytics.js`, `scripts/test-features.js`, `scripts/test-brand.js`, one line on top of three dated documents, `docs/desktop/2026-12-26-renderer-removed.md`. Test: the three scripts; `loadFile` proof still there and fails when a
  `loadFile` call is planted; `src/analytics.js`, `src/features.js` and the bridge still tested. Done when: T090 has read the commit back.
- [ ] **T042** (FR-070) Error page. **Landed**: `22be276`; the lane reports its tests green; not seen in a real window. *Impl.* Files: `src/start-error.js`, `main.js`, `src/brand.js`, `scripts/test-start-error.js`, `scripts/test-brand.js`, `package.json` (test line). Test: five facts, five sentences; an unknown fact gives the last row; log text, a token or a path with a user name never on the
  page (the path is shown with `~`); Retry works. Done when: T061 has pictures of the page and T090 has read the commit back.
- [ ] **T067** (FR-090) The dialog that prints an exception. *Impl.* Files: `main.js` (`savePdfReport`), `scripts/test-start-error.js`. Test: a planted exception text is in no dialog; the sentence of FR-090 is. Done when: green.
- [ ] **T043** (FR-072, FR-005) Welcome panel and colours. Needs T002. *Impl.* Files: `src/account/welcome.js`, `src/brand.js` (colour values), `docs/brand/ui-tokens.json`, `scripts/test-account-welcome.js`, `scripts/test-brand.js`. Test: panel in the flow; script hash and exact-page trust still hold; contrast of each pair; copied tokens equal the source. Done when: green; seen in the pictures of T061.
- [ ] **T044** (FR-073; 005 T029) Current Electron. **Code landed**: gate and saved schedule (`39e6096`, `14eb371`), Electron 45.8.2 with its lock file, Node 22 in the workflow, macOS 13 as the oldest system (`99cd916`). *Impl, high.* Files: 005 T029. Do, still open: (1) the owner or the coordinator starts the release workflow on `dev` with `dry_run` on; that proves
  that three installers can be built, and with them electron-builder 24.13.3 (if Windows is red, try 26.18.0); (2) what the dry run does **not** do and 005 T029 asks for: on the three systems the built app starts, answers `/healthz` and draws its first window, with pictures. If the workflow has no such step, it is written here. Test: 005 T029. Done when: 005 T029,
  unchanged: the run's number and pictures are in `docs/desktop/electron-upgrade.md`. Until then nobody makes a release tag: the gate no longer stops one.

## Phase 6. Together

- [ ] **T060** (SC-002 to SC-008, FR-027) The dashboard as a whole. *Run*, then *Impl* for the baselines. Files: `tests/e2e/visual.spec.js` (Features tab added), its `-snapshots`, `cli/test/plain_reasons.test.js`. Test: every spec file named in lane A, at the lane's last commit in all projects; look at every picture; only then renew the baselines, once. Measure LCP, INP and CLS with the seeded store. Done when: all named tests green, each renewed
  picture has a line saying what was seen, the three figures are written down (a missing one as `unverified`).
- [ ] **T061** (FR-080) Pictures. *Run* takes them, a fresh reader who does not know Cheaper judges them and says of each sentence whether he understood it. Files: `docs/ui/2026-12-26-picture-review.md`; the picture files stay outside the repository. Do: dashboard five tabs at 390, 940, 1440; five website pages of each kind at 390 and 1440; desktop welcome, waiting and error page from GitHub's machines or as plain HTML in a browser. Light and dark. Test: the list in the file is complete
  against FR-080. Done when: every fault found is fixed or listed with an owner.
- [ ] **T090** (FR-081; evidence for 005 T063) Close the review. *Impl.* Files: `docs/ui/2026-12-24-ui-clutter-review.md`, `specs/009-ui-clutter-fixes/spec.md` (status line), this list, 005's list (T004, T029). Test: 30 review IDs and N1 to N28 each have a status and a commit that is on `origin/dev`. Done when: shown by a script in the commit message; nothing says "released".
- [ ] **T091** Clean up. *Impl.* Files: none. Do: remove worktrees and branches without force, stop what was started, board rows to "done", write what was not verified. Test: `git worktree list` in three repositories. Done when: none of this work's paths is left.

---

## Which task meets which requirement

| Requirement | Task | Requirement | Task |
|---|---|---|---|
| FR-001, 002, 003 | T020, T030 | FR-043 | T014 |
| FR-004, 006 | T026, T030 to T033 | FR-050 to 053 | T030 |
| FR-005 | T002, T020, T030, T043 | FR-054 | T031 |
| FR-010, 011, 012 | T021 | FR-055 | T015, T032, T034 |
| FR-013 | T022 | FR-056 | T032 |
| FR-014 | T023, T063 | FR-057 | T033 |
| FR-015 | T023 | FR-058, 059 | T035 |
| FR-016 to 019 | T024 (Reports height: T023) | FR-070 | T042 |
| FR-020 | T023 | FR-071 | T041 |
| FR-021 | T023, T025 | FR-072 | T043 |
| FR-022, 023, 024 | T025 | FR-073 | T044 |
| FR-025 | T012, T026 | FR-074 | T040 |
| FR-026 | T020 | FR-080 | T037, T061 |
| FR-027 | T026, T060 | FR-081 | T090 |
| FR-030 to 036 | T011 to T013, T022 to T024, T063 to T065 | FR-082 | T011, T012, T062, T064 |
| FR-037 | T010, T011 | FR-083 | T012, T062 |
| FR-038 | T022, T063 | FR-084 | T011, T063, T064 |
| FR-040, 041 | T012 | FR-085, 086 | T065 |
| FR-042 | T013 | FR-087 | T063 |
| FR-088 | T066 | FR-089 | T012, T066 |
| FR-090 | T067 | | |

39 tasks: 2 first, 6 in lane B, 13 in lane A, 8 in lane C, 6 in lane D, 4 together.


---

## Addendum 2026-12-26: fixes for the first reading test (round 1)

Findings: `docs/ui/2026-12-26-picture-review.md`. Requirements: FR-091 to FR-099 (spec.md, addendum). Two writers, disjoint files:
**W** (dashboard writer, one at a time): `dashboard.html`, `report.html`, `cli/src/plain_reasons.js` and its copies, `cli/test/html.test.js`,
`cli/test/plain_reasons.test.js`, `features_groups.test.js`, `tests/e2e/`, and the lines of `cli/test/plain_cli_output.test.js`,
`monitor.test.js` and `raw_reason_kept.test.js` that pin the old generic sentence (T069 only). **K** (CLI writer): `cli/src/features*`,
`attribution_render.js`, `attribution_detail.js`, `logs.js`, `reports.js`, `savings.js`, `monitor.js`, their tests and `docs/cli/`.
Rules 1 to 11 above apply. Verify in a real browser (the local heavy-run lane is often held), land first, no new claims.

- [ ] **T068** (FR-091) *W.* Features popups and drawer: plain first, internal text under "Technical details". Files: `dashboard.html`, `features_groups.test.js`, `html.test.js`, `tests/e2e/words.spec.js`. Done when: green; FR-091 test.
- [ ] **T069** (FR-092) *W.* Outcome-first fallback. Files: `plain_reasons.js` and its copies in `dashboard.html` and `report.html` (one commit), `plain_reasons.test.js`, `reason_corpus.json` and `test_reason_corpus.py` if a row is added, the pinned lines named above. Done when: green; no list view repeats the generic sentence.
- [ ] **T070** (FR-093) *W.* The printable report link and the real report's words. Files: `dashboard.html` (the link, `data-tokened` kept), `report.html`, `html.test.js`, `print_paper.test.js`, `tests/e2e/paper.spec.js`. Done when: green; checked in a real browser at 390 and 1440 px.
- [ ] **T071** (FR-094) *W.* Reports abbreviations. Files: `dashboard.html`, `report.html`, `html.test.js`, `plain_reasons.js` if a mark text changes (then T069's rule). Done when: green.
- [ ] **T072** (FR-095) *W.* Monitor consistency, baseline sentence, headings, key, years, "not recorded". Files: `dashboard.html`, `html.test.js`, `tests/e2e/journey.spec.js`. Done when: green; the Monitor and the cards seen together in a real browser.
- [ ] **T073** (FR-096) *W.* Phone: Feature impact, chart labels, Monitor feed. Files: `dashboard.html`, `html.test.js`, `tests/e2e/fit.spec.js`. Done when: green; measured at 390 px in a real browser.
- [ ] **T074** (FR-097) *K.* `cheaper features` summary first, `--all` for the list. Files: `cli/src/attribution_render.js`, `attribution_detail.js`, `cli/test/attribution_render.test.js`, `attribution_cli.test.js`, `plain_cli_output.test.js` (its own lines), `docs/cli/plain-words.md`. Done when: green; default output under 80 lines on the demo data.
- [ ] **T075** (FR-098) *K.* Terminal: zone named, footnote, no "call(s)", no backticks in sentences, model names whole. Files: `logs.js`, `reports.js`, `savings.js`, `monitor.js`, their tests, `docs/cli/plain-words.md`. Done when: green; the demo outputs re-captured and read.
- [ ] **T076** (FR-099) *W then K.* Command lead-ins and one set of feature counts. Files: `dashboard.html`, `html.test.js` (W); `attribution_render.js` and its test (K, after T074). Done when: green; the counts agree.
- [ ] **T077** (SC) *Run.* Reading test, round 2: the same reader brief on the fixed build plus the website and desktop pages; the scores in `docs/ui/2026-12-26-picture-review.md` are updated with the new results and what is still below 4. Done when: every screen scores at least 4, or the remaining items are listed with an owner.
