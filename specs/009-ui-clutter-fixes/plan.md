# Implementation Plan: Plain words and calm screens

**Date**: 2026-12-26 | **Spec**: [spec.md](spec.md) | **Tasks**: [tasks.md](tasks.md)

## Summary

Four lanes that share no file: **A** the dashboard, **B** plain words for browser and terminal, **C** the website, **D** the desktop app. First the contract (tokens, info icon, accordion), then the screens, then one round of pictures.
Nothing below the display layer changes: no route, no record, no decision, no export.

**Who, when, where, why**: the spec's brief. **Languages**: plain HTML, CSS and ES5 JavaScript in the dashboard (it has no build step), Node for the command line, Python only for one test, static HTML on the site, Electron's main process on the desktop.

## Constitution check

| Principle | How this plan meets it |
|---|---|
| I. Never break the harness | No request path is touched |
| II. The machine comes first | Closed groups put no rows in the page; size limits stay |
| III. Honest numbers | The basis line of FR-010 always visible, "about" where it stands today, one mark per period with a note, store notices and price warnings visible; the wrong counts of N2 and N26 are corrected |
| IV. Evidence before promotion | N/A: no feature changes state |
| V. The user is in control | The switches stay as they are; panels stay as the user left them |
| VI. Bounded storage | Nothing new is stored |
| VII. Content stays local | Reasons are mapped on the user's computer; nothing is sent |
| VIII. Test and document with source | Every task names both |

## Limits that shape the design

- `dashboard.html` is one file without outside scripts or styles (`perf.spec.js` checks it), at most 340 KB of code and 480 KB in all; it was 295 and 441 KB on 2026-12-23.
- Shared text can enter the page only through `app.py` (`__CHART_LIB__` and two others), and `app.py` is not ours. So the page holds a **copy** of the plain-reason function between markers, and a test compares it with the source. The page already does this with `claimState`. `report.html` gets the same copy.
- The account pages allow one named script and the desktop welcome allows one script by its hash. Both open their panel with `<details>`; that stays.
- `html.test.js` lifts single functions out of the page by name and runs them. A renamed or split function breaks its test: change both in one commit.
- `brand_registry.json` is locked by digest in three repositories. Colours therefore go into a new file.

## Contracts

### C1. Info icon

**Base**: the dashboard's `.info-btn` and `.info-pop` (`dashboard.html:688`). Do not invent another.

| Part | Rule |
|---|---|
| Place | directly after the label or the one-line text it explains |
| Button | `<button type="button" class="info-btn" aria-expanded aria-controls="<id>" aria-label="<what it explains, at least 8 characters>">i</button>`; the button's own box is 24 by 24 px, the circle inside may be drawn 20 px (`visual.spec.js:405` measures the box). Never inside a `<th>`: three tests compare the header's text |
| Panel | `<div class="info-pop" id="<id>" tabindex="0" role="group" aria-label="<same>" hidden>`; `max-height:14rem; overflow:auto`; opens in the flow under the label and covers nothing |
| Keys | Enter and Space (native), Esc closes and focuses the button. Tab reaches the panel |
| Text | short paragraphs, lists or a table; no action that exists only there, except "copy command" |
| Refresh | compare the new markup with the last one and write only on a difference, as `lsRender` does (`dashboard.html:4150`) |

One shared listener on the document handles Esc: it finds the open panel that holds the focus, or whose button has it, presses that button and focuses it. The eight existing click handlers stay (`#featuresInfoBtn`, `#spInfoBtn`, `#lsInfoBtn`, `data-info`, `data-ev-info`, `data-ev-sinfo`, `data-ev-iinfo`, `data-ev-cinfo`), so each keeps its own remembered state. New icons use one shared click handler (`data-pop`).

**Elsewhere**: website, `.finfo` and `.ftip` in `admin.html` move to `web/js/info.js` and `style.css` under the class names above, with `<details class="info">` as the version without script. Account pages: `info()` in `page-parts.mjs` stays. Desktop: `.info` in `welcome.js`, panel in the flow.

**Document pages**, where paragraphs may be longer than 160 characters: `method.html`, `privacy.html`, `docs.html`, the changelog, the printed report.

### C2. Accordion

**Base**: `.ev-sec`, `.ev-sec-h`, `.ev-sec-b` and the chevron (`attrSecHtml`, `dashboard.html:5464`): a button with `aria-expanded` and `aria-controls`, the whole header is the target. Header: title, count or one figure, chevron. First section open, the others closed.
A body that is long is drawn when it is opened for the first time. Paper (FR-087): on `beforeprint` the page draws the undrawn sections of Dashboard and Reports; `@media print` shows every `.ev-sec-b` there, and the panels marked `data-print` (basis line, price line, period marks). Features' closed groups stay closed on paper and keep name and count.
Website: `<details>` with the look of `.fgrp` in `admin.html`; it works without script. A link to a heading inside a closed section opens it (`web/js/info.js`, ten lines).

### C3. Tokens

One file, `docs/design/ui-tokens.json` in cheaper-app, described in `docs/design/ui-tokens.md`: for each role a light and a dark value, and the pairs that must reach 4.5 or 3 to 1. Roles: `bg`, `card`, `line`, `text`, `muted`, `accent`, `accent-hover`, `on-accent`, `bad`, `warn`, `focus`, `hover`, plus
sizes for the normal view (space 4 8 12 16 24 32 px, radius 8 12 px, target 24 px, panel 14rem, text .72 .82 .95 1.6 rem; a compact view would be a second column, G12) and states (default, hover, focus, pressed, selected, disabled, loading, error).

- `accent` is what dashboard (`--green`) and site (`--accent2` light, `--accent` dark, together `--on-accent-bg`) already share: `#047857` light, `#34d399` dark. `on-accent`: white, `#04130b` on dark (the dashboard's `#052e1b` changes to it if the contrast test agrees, else the file takes the dashboard's). `test_dashboard_contrast.py` reads the four theme blocks of the page and must stay green.
- `primary` button: `accent` filled. `neutral` button: `card` with a `line` edge. `ink` button (black, cream): marketing call-to-action only.
- Variable **names** stay as they are in each surface. The file maps role to name (`muted`: `--muted` in the dashboard, `--mut` on the site). No rename through 6,418 lines.
- cheaper-web and cheaper-desktop keep a byte copy (`vendor/ui-tokens.json`, `docs/brand/ui-tokens.json`) with its digest beside it; their tests compare their own CSS with the copy, and the digest with the number named in the test. The way `scripts/sync-brand.mjs` works is the model; that script is not changed.

### C4. Plain reasons

New `cli/src/plain_reasons.js`, no imports, ES5 text, exports:

- `plainReason(row) -> {short, details}`. Reads `reason`, `why`, `classifier_tier`, `tier`, `unpriced_reason`. First empties patterns and quoted user words with `/(term|cue|:|;) \/.*?(?:\/(?=;| next to|\)| \(|$)|$)/g` → `"$1 /"`, then looks for the texts of the table in the whole reason; it never prints a piece of it. Walks the table of FR-032 in order. The half after the comma is added only when `tier` has the value of the last column.
- `plainUnpriced(code)`, `plainStandDown(klass)`, `plainRankSkip(code)`, `plainPeriod(labels) -> {mark, sentences}`, `plainStoreNotices(counts) -> [string]`, `plainValue(text) -> string` (size and group values of FR-036). T011 writes all of them, so that no later task of lane B or A has to change the file's shape.
- `PLAIN_BEGIN`/`PLAIN_END` markers around the part that is copied into `dashboard.html` and `report.html`. Once the copies are in (T022, T063), a change to that part is one commit with all three files, by lane A.

**The list of real reasons.** `cli/assets/gateway/tests/test_reason_corpus.py` calls the real functions (`decide`, `decide_meta`, `decide_qwen`, the Gemini and Kimi deciders, `meta_fallback_route`, `retry_without_xhigh`, `_provider_decision`, `_low_stakes_decision`, `_namespace_passthrough`, and the text of Kimi's `DeprecationError`) with made-up requests, one per branch, and reads the codes from `store.REASONS`, `metrics.row_is_priceable` and
`skip_reasons.json`. It compares the result with the committed `cli/test/fixtures/reason_corpus.json` (`--write` renews it). A second check reads the source with `ast`, collects each string that feeds a reason, and fails when one has no entry. That is what catches a new branch. A branch that cannot be reached by a call is entered with
`"from": "source"` and named in the test's output. Each entry holds the reason as stored (cut at 300 characters) and the `tier` the call got, `passthrough` where it is None. `plain_reasons.test.js` then runs the list through the function and compares the size a sentence names with that `tier`. `classify.js` cannot be read from Python: the same JS test
calls its exported functions with made-up texts and collects the string literals that feed a `reason` there.

The review ran this table over 131,575 reasons, all but four from the real deciders (132 model ids, nine request texts, three settings for the smallest size, with and without the size advice, tools and plans): 22 of 22 rows reached, 0 contradictions, 4,872 reasons longer than 300 characters. The cut removed the outcome of rows 3, 4, 5, 8, 9a, 9b, 9c and 11.
A simpler rule, "empty everything between two slashes", lost the text of rows 4, 5, 9a and 13 in 4,458 cases: use the expression above. The number is a check of the table, not a test to copy; the list needs one entry per branch.

### C5. The dashboard's screens

- **Basis line**: `#basisLine` holds visible text, icon and panel. `renderBasisLine` keeps its name and its `target` argument goes away with `reserveBasisLine`, `WORST_ACK` and `WORST_BASIS`. `min-height` is one line. `render({})`, the call before the first answer, gives "Basis unknown. Waiting for the gateway."; an answer without `measurement` gives "Update and restart". So the element has its final height from the first paint and never gives a wrong instruction.
- **Logs table**: keep all header cells (three tests name them); one icon beside the heading explains the columns (FR-083). Widths: When as "Dec 26, 09:20" with the full time in the tooltip, model pair on two lines, Source on one line, Why at least 180 px and wrapping. Below 1200 px each row is a card through CSS (`display:grid`, label from `data-label`), so the markup and its tests stay one. This replaces
  the 900 px minimum width and the swipe hint for this table.
- **Periods table**: the window's bounds become a second line under the period; the last column goes; notes shrink to the mark plus icon (FR-084), the row of old chats to one sentence plus icon. Below 760 px cards, as in Logs. `compliance.spec.js:177` looks for `tr.rownote` and `regression.spec.js:127` reads the old row's visible words: both press the icon first and then ask for visibility.
- **Features**: `featuresHtml` first gathers rows by group name in order of first appearance, puts "On or active" before them and "Not wired yet" last. State on, shadow, or `action.applied > 0` in the chosen window makes a row active. Until evidence has arrived only the state counts; a feature that becomes active then moves only when
  the list is next built, so nothing jumps under the reader. A feature is in one accordion only. Rows of a closed group are not in the page; `attrRowExtra` runs when they are drawn. The search works on the data, not on the page.
- **Top row**: `#countsRow` goes. `#statCards` stays as it is (five tests count its cards).
- **Bar fault (N4)**: rename the bar's class to `spd`. First confirm the cause in a browser; if the bar still hangs, find the real one and correct the spec.

### C6. The website's header and footer

New `scripts/sync-chrome.mjs`: one template for header and footer, written between `<!-- CHROME:HEADER -->` and `<!-- CHROME:FOOTER -->` markers in each of the 23 pages, with `../` where a page is in a folder. `--check` exits 1 on a difference. HTML stays static. `web/theme.js` still adds the theme and heart buttons, and now the switched
links from `web/js/site-config.js` and the phone menu. Two pinned facts change with it, on purpose and in the same commit: `privacy-page.test.mjs:29` lists the scripts of the privacy page (it gains `js/site-config.js`, nothing else), and `layout-contract.spec.js:99` with `pricing.spec.js:377` expect the links as a strip that scrolls. `privacy-page.test.mjs:89` wants
`privacy.html">Privacy</a>` on every page: that link stays open in the footer.
`index.html` stays without `style.css` (its own comment at the footer, and `docs/responsive-layout/index-footer-side-by-side.md`, tell what a wrong rule did there). The script writes the few rules the header, footer and the two buttons need into its `<style>`, between markers; the footer layout tests must stay green. `changelog.html`: the markers of the release generator and of the header do not overlap.

### C7. The desktop error page

`src/start-error.js`: a pure function from known facts to `{reason, next}`:

| Fact | Reason | Next step |
|---|---|---|
| the process could not be started, `ENOENT` | Python is missing, so the gateway could not start. | Install Python 3, then press Retry. |
| `ensureDeps` returned an error | The parts the gateway needs could not be installed. | Check that this computer is online, then press Retry. |
| something answers on the port and is not Cheaper | Another program is already using the connection the gateway needs. | Quit that program, then press Retry. |
| our process ended | The gateway started and stopped again right away. | Press Retry. If it stops again, the log file behind the info icon says why. |
| none of these | The gateway is still starting. | Wait a moment, then press Retry. |

These are the sentences that landed (`22be276`); the file is their source, this table follows it.

`main.js` keeps the last fact and passes the two sentences; `brand.errorUrl` prints them and a `<details>` with the log's path. The old one-text form stays for a missing registry (its digest is pinned in `test-brand.js:56,187`). When 005 T032 bundles Python, the first row goes.

## Who edits what

One writer at a time per file; the order is in tasks.md.

| Lane | Files | Never beside |
|---|---|---|
| A | `dashboard.html`, `report.html`, `cli/test/html.test.js`, `cli/test/fixtures/attribution-flag-off.snapshot.json`, `tests/e2e/*` and its pictures; `cli/src/reports.js` and `savings.js` (`html.test.js` runs both); `plain_reasons.js` once its copy is in the page | 002, 005 T043, 006, 007, 008 T015, T017, T031 to T035: T001 books the turn |
| B | `cli/src/plain_reasons.js` until T022, `logs.js`, `monitor.js`, `attribution_detail.js`, `attribution_render.js`, `gateway.js`, `launch.js` and `autostart.js` (messages only), the corpus and its tests, `scripts/render-changelog.js` | 002 edits `gateway.js` and `autostart.js`, 008 T015 edits `monitor.js`: ask on the board |
| C | everything in cheaper-web | 005 T050, T060 to T062 |
| D | everything in cheaper-desktop | 005 T029 to T036 share `main.js` and `package.json` |

`report.html` is in lane A because its old test cases stand in `html.test.js`: page and cases change in one commit, so nobody inherits a red test.

## Test strategy

- **Select by reach**: each task lists its files' own tests, their importers and nearest neighbours. Never a whole suite, never Cypress.
- **Land first**: commit and push source, test and document to `origin/dev`, then run at that commit. The failing run comes from the parent commit: the implementer runs the new test there, or reports "red not shown".
- **Runner**: `/Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py -- <command>`, one job at a time, in the background. Exit 75 or 70: report, do not repeat.
- **Browser tests in cheaper-app**: as in `docs/release/2026-12-26-acceptance-run-port.md`: `NODE_PATH` at the external Playwright 1.60 folder, `--local` with a reason, `HEAVY_RUN_STATE` on the external volume, and `CHEAPER_E2E_PORT` plus `MOCK_ANTHROPIC_PORT` other than 8799 and 8798 (8799 was held by another process on 2026-12-26).
  Name the spec files and `--project`.
- **Tests that would pass for nothing**: `toHaveText` reads hidden text, so basis tests press the icon and then ask for `toBeVisible`; the overflow check skips `.table-wrap`, so `fit.spec.js` measures cells against their box; `visual.spec.js` does not know the Features tab, so it is added; every "nothing found" check also asserts
  how much it looked at; the dashboard's own blocks carry the class `panel`, so a rule about "text outside a panel" must name `.info-pop`, or it checks nothing.
- **Pictures**: 25 `-darwin` baselines change because the banner's height changes. They are renewed once, in T060, after each was looked at, and not before. Until then the pixel comparisons of the changed tabs are expected to be red and are named in each report.
- **Website**: `node --test` with named files; Playwright 1.62 from an external folder with named specs. **Desktop**: plain Node scripts; no Electron.

## Rollout and way back

1. Lanes B, C and D land in small commits at any time. Lane A lands in its booked turn.
2. After T060 the status is "on `dev`". No deploy, no publishing, no promotion.
3. A running gateway serves the copy under `~/.cheaper`, not the checkout. To see a change on `dev`: `cheaper install cli gateway` from a tree at that commit, then `cheaper gateway restart` (docs/release/2026-12-26-local-install-from-dev.md; the install also rewrites the savings line in other tools' files). Tests start their own gateway from the tree.
4. Way back: revert the task's commit. Token, chrome and corpus files are additions. No data to restore.

## Risks for the implementers

| Risk | Answer |
|---|---|
| A turn in `dashboard.html` is taken by another thread | Do lanes B, C and D; do not wait idle and do not start a second copy |
| `html.test.js` breaks in bulk | Its drivers lift named functions; keep names, add new functions to the lists (`BASIS_FNS`, `MONITOR_FNS`, `PEEK_FNS`, `AN_FNS`) |
| Evidence arriving late moves rows | `attribution.spec.js:80` measures it; keep the reserved chip slot for open rows |
| A closed Reports section breaks a journey test | `journey.spec.js:76` to `:104` open composition, trend and period comparison first: update them in the same commit |
| The generator writes into the shared checkout | `render-changelog.js` writes to `../cheaper-web` by default, which is on another branch: always pass `--page` with the worktree's file |

## Not checked while planning

Whether `on-accent` can be one value in all places; how the page looks with real, long model names; whether Windows terminals show the check marks; the time the `ast` check needs.
