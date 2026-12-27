# The dashboard, calm screens: what moved where, why, and which tests prove it

Spec 009 ("Plain words and calm screens"), lane A, tasks T020 to T027 and T062 to T066. This page is the overview; each part has its own note, linked below. The owner's words, 2026-12-26 (voice): fix everything that still needs fixing; follow the application development guidelines; there is slop AI text, and log lines no one can understand, that were never meant to be there. The rule behind it is the "AI SLOP Avoidance Rule" of `/Users/fortunevieyra/.claude/rules/app-development-mandate.md`: long text behind an info icon with a fixed-height scrollable panel, more than two buttons in a row become icons with tooltips, light and dark, named and reachable by keyboard.

No figure, price or claim was added. Everything that moved is still reachable, word for word, behind an icon.

## What moved where

| Part | What changed | Note | Proved by |
|---|---|---|---|
| T020, T021 | One info icon and one panel pattern (24 px icon, named, Enter, Space and Esc, panel up to 14rem, stays open while data refreshes); the basis banner is one line | [info-icon-and-basis-line](2026-12-26-info-icon-and-basis-line.md) | `cli/test/ui_pattern.test.js`, `tests/e2e/ui-pattern.spec.js` |
| T022, T062 | Logs, Monitor and Reports in plain words; the Why cell is one sentence, the other rules behind its icon; widths | [dashboard-plain-words-logs-reports](2026-12-26-dashboard-plain-words-logs-reports.md) | `cli/test/plain_reasons.test.js`, `tests/e2e/fit.spec.js`, `tests/e2e/journey.spec.js` |
| T023, T063 | Period marks (a mark and an icon on the row, the sentences behind it) and the printed paper | [period-marks-and-paper](2026-12-26-period-marks-and-paper.md) | `cli/test/print_paper.test.js`, `tests/e2e/paper.spec.js` |
| T024 | Features as 14 accordions with search | [features-groups](2026-12-26-features-groups.md) | `cli/test/features_groups.test.js`, `tests/e2e/features-tab.spec.js` |
| T025, T065 | The Dashboard tab, the icon header, the price line and the small print | [dashboard-tab-header-access](2026-12-26-dashboard-tab-header-access.md) | `cli/test/html.test.js`, `tests/e2e/ui-pattern.spec.js` |
| T064 | The same plain words in `cheaper reports` and `cheaper savings` | [plain-words (CLI)](../cli/plain-words.md) | `cli/test/savings.test.js` |
| T026 (this part) | The sweep, and the three follow-ups below | this page | see "Part 5" |
| T066 (this part) | Every display, and no internal words | this page | see "Part 5" |

## Part 5: the sweep (T026) and the words (T066)

### What was found by reading the page as a person would, and fixed

1. **The withheld footnote under the period table** was one block of 248 characters. It is now one line (the same sentence in short: "N window(s) above withhold their dollars, so that column does not add up.") with the whole original sentence, word for word, behind its icon (`#ladderWhyInfo`, prints on paper). `cli/src/reports.js` prints the same sentence as before.
2. **The Logs search hint** said "model, session, reason"; it now says "model or chat" (FR-025). The server still searches the raw text, so a word of the stored reason still finds its row.
3. **Developer words on screen:** "non-2xx" in a panel of the Dashboard tab ("A call that failed has no completion to bill, so there is nothing to price."), "instrumentation" in the Features summary panel ("Policy 1, measuring 1."), and in `report.html`: "disjoint windows - these partition history" (now "the windows do not overlap and together cover all history"), "half-open [from, to) and disjoint from its neighbours" (now "each window starts where the one before it ends and none overlaps"), "windows nest ... not disjoint" (now "the windows overlap - each one counts from its start"), "chat-grain figures are excluded" (now "figures counted per chat are left out"), "no disjoint period ladder" in the old-report banner, and the three tooltips "a chat-grain figure and a call-grain figure" (now "a per-chat figure and a per-call figure"). The meaning is the same in each; no claim is new.

### The three follow-ups

1. **The tab row.** On a 390 px screen the row scrolls sideways and the open tab could be cut at the edge ("Featu"). `tabIntoView()` centres the open tab inside the row, on load, on resize and on every switch. It scrolls the row only; the page does not move.
2. **An empty panel.** In the two early states (an older gateway that does not report which calls could be priced, and no call examined yet) the icon of "What the figures above cover" opened an empty panel. The icon and the panel are now hidden while there is nothing to say.
3. **A panel kept open.** When the data really changed, the period table was written again and every open panel closed. The panels that were open are opened again (same id, icon says "expanded"). An unchanged refresh still touches nothing.

### Words that stay, by name (G11, owner in the spec)

The word list is `cli/test/fixtures/internal_words.json`. Free places are named one by one in `tests/e2e/sweep-helpers.js` (`FREE_PLACES`): text in `<code>`, feature names (`.feat-name`), the summaries and proofs behind each feature's icon (written in `features.py`, G11), names of models, tools and chats, and the printed report's "Method & provenance" section (`#secProv`). That last one is written by `reporting.py` (the gateway's own method text: "billing SKU", `baseline_usd`, `from_inclusive=true`, `ingested_at`). It holds developer words and is not rewritten here, because its owner is lane 008 (T014 to T016). **Decision for the owner:** keep it as a named exception, or have 008 rewrite it in plain words and keep the exact text under "Technical details".

### Tests that prove it

- `cli/test/html.test.js` (six new tests): the withheld footnote is one short line and the whole sentence stands behind its icon; changed data keeps an open period panel open (and nothing is opened when none was); the icon of "What the figures above cover" is never shown with an empty panel; `tabIntoView` centres the tab and never moves the page; the Logs hint; `report.html` holds none of the developer words.
- `tests/e2e/sweep-helpers.js`: the readers. They run in the page and return how many texts they read.
- `tests/e2e/ui-pattern.spec.js`: the 160-character rule (planted in a block, a table cell and a note row: all three caught, the same text inside a panel is allowed; at 1440, 940, 390 and 320 px with every section open; at least 200 texts read), rows with more than two text buttons (choice groups named: `#baselineToggle`, `#dimToggle`, `#bucketToggle`, `.feat-ctl`, `#tabNav`; a planted third button is caught), the Logs search finds a word of the raw reason, the tab row, the empty panel.
- `tests/e2e/words.spec.js`: the word list over the five tabs as opened and with everything open, and over the printed report; a planted word is caught in each of the three states; 320 px, 200% zoom, forced colours and reduced motion; a 60-character model name and a Hebrew and a Chinese tool name.
- `tests/e2e/fit.spec.js`: 320 px added to the Logs width check.
- `tests/e2e/perf.spec.js` is read only: its limits (page 480 KB, code 340 KB) are not raised.

### What ran, and what did not

**Ran** (heavy-run on the FMP, at `9d2bbf4e`): 426 of 426 node tests over 18 files (`html`, `ui_pattern`, `print_paper`, `features_groups`, `plain_reasons`, `report_basis_counts`, `ui_tokens`, `dashboard_brand`, `brand_drift`, `profile_dashboard`, `layer_display_bases`, `layer_savings_panel`, `account-dashboard-gate` and the five `attribution_dashboard_*`), and 11 of 11 `test_dashboard_contrast.py`. Red first: not shown (the new tests were not run on the parent commit; the first run at `0941b3eb` failed 22, all of them the page drivers of `html.test.js` meeting code that used `querySelector`, fixed at `9d2bbf4e`).

**Ran by hand, in a real browser** (the real gateway on a seeded sandbox, closed upstream; innerWidth and `document.hidden` read first): the same readers as `sweep-helpers.js`, over the five tabs with every section and panel open: 1440 px light 1573 texts in both states, 320 px dark 909 texts, 940 px light 934 texts; 0 internal words, 0 visible texts over 160 characters (longest 157, on Monitor), no sideways scroll at 320 px; the printed report 569 texts, 0 words outside `#secProv`; the Logs table at 320 px 276 cells, none cut. The open tab was inside the tab row at 390 px on load and after two switches, the page at scroll 0. Page 476.32 KB of 480 and code 337.82 KB of 340 on the served page (limits not raised).

**Not run:** the Playwright specs (`words.spec.js`, the new tests of `ui-pattern.spec.js`, `fit.spec.js` at 320 px): the heavy-run line was full and this Mac's lane was held. They are syntax-checked only. Also not run: forced colours and reduced motion in a real browser, 200% zoom, the 60-character model name and the Hebrew and Chinese tool names (only written as tests), and the unchanged-data and changed-data refresh in a live page (covered by the unit test only).

## Rules this follows

FR-001 to FR-004, FR-006, FR-025, FR-027, FR-088, FR-089 of `specs/009-ui-clutter-fixes/spec.md`; the "Must not be touched" list (the decide path, `app.py` handlers, billing) is untouched.

## The printed report's "Method & provenance" reads in plain words (spec 009 lane A part 6)

**What.** `cli/assets/gateway/app/report.html` now shows three to six plain sentences in the section: how each call is priced (twice, at list price, on the model that answered and on the baseline), which price list is used and its date (and, when it is over 45 days old, that it should be checked), what "measured" and "estimated" mean and that they are never added together, that it is an estimate and not an invoice, and what it covers. The text the gateway wrote is unchanged and sits, word for word, under a disclosure called "Technical details" in the same section. It opens by itself when the page is printed, so a printed copy keeps the full method.

**Why.** The owner: "there's a lot of slop AI text that never supposed to be generated ... that's not supposed to be there." The section showed "billing SKU", `baseline_usd`, `from_inclusive` and `ingested_at`. This is display only: `reporting.py`, the JSON, the CSV and every API text give their consumers the same bytes as before.

**How it stays true.** `plainProvenance()` writes a sentence for a field only when that field has words the function was written against (priced twice and signed, measured and estimated, list-price, "List rates only", unpriceable). A field of another shape gets no sentence of its own and the page says "Details are in Technical details."; nothing is dropped and no figure or claim is added. The old page (no `report` block) writes the same sentences from its own text.

**Tests.** Five new tests at the end of `cli/test/html.test.js`: the visible part has 3 to 6 sentences and no word of `cli/test/fixtures/internal_words.json` (read against the real `_METHOD`, `_MEASUREMENT_BASIS`, `_PRICE_NOTE` and `_NOT_AN_INVOICE` text taken from `reporting.py`); the original text is in the page byte for byte; a planted unknown shape keeps its text and gets the pointer; the old page; the stale-list sentence. `tests/e2e/sweep-helpers.js` no longer frees the whole `#secProv`: only `details.tech` is free (the parts called Technical details, G11), so the sentences above it are swept with the rest of the printed report.

**Size.** The dashboard is not touched (it carries no copy of this text). No size limit on `report.html` was found in `cli/test` or `tests/e2e` (the perf budget reads the dashboard); none was changed.

## Size after the first reading-test fixes (spec 009 T068 to T071)

The limits of `tests/e2e/perf.spec.js` were not raised. To make room for the new words, dead code was removed from `dashboard.html`
(`pctSmart`, `costCell`, `savingsCell`, the `.period-grid` rule: each had no caller) and 31 trailing comments of 55 characters or more
(full-line comments stay). Served page and code, measured on the seeded sandbox with `codeOf` of that spec: 476.9 KB of 480 and 337.9 KB of 340.

## Second round of reading-test fixes: Monitor, baselines, phone, commands, counts (spec 009 T072, T073, T076)

**What.** `dashboard.html`:
- Monitor: a listed session no longer sits under "Nothing is routing". When the newest call is older than two minutes it reads
  "No session is live: the last call was 6m ago. The sessions below are listed by their last call." The status dot used to fade
  from red to amber (a `background` transition on `.dot`), which a reader (and a paused animation clock) catches as a red dot beside
  "connected"; the fade is gone, so the colour is the state's colour at once (amber for "connected, no traffic").
- Baselines: the Money card of "Savings breakdown" says in one sentence what it is compared with (`MONEY_HOW`), and, when the toggle is
  not "vs your model", that the Saved card above uses the model you asked for. No figure changed.
- Headings and cells: "Tokens in / out", "Saved $" (was a Greek delta), "Model asked for"; the two lock icons carry "This column cannot be
  hidden."; "TOKENS 0 POTENTIAL" reads "could be saved"; an unrecorded decision reads "Not recorded"; a date outside this year shows its
  year (`withYear`); both bar charts have a key (saved is green, spent is red).
- Phone (390 px): Feature impact and the Monitor feed become stacked rows (the ladder's pattern, `data-label` on each cell). Cause of
  the cut table: `#evImpact td:nth-child(5){min-width:170px}` beat the stacked rule; it now applies from 761 px. Chart labels are 11.2 px.
- Commands: each command printed in a screen is led in with "Type this in a terminal:". Gateway notes that carry a backticked command
  go through `termLead()`; the sentences of `plain_reasons.js` are unchanged, because the terminal prints them too.
- Counts (FR-099), read from the code: the gateway lists every feature (351 on the demo); `not_wired` is the verdict code of a feature
  nothing in the gateway calls (19), so the rest are wired (332). The old "Not wired yet 13" group held only those 19 that the layer
  catalogue named; every feature with `wired === false` is now in that group. One sentence, `plainFeatureCounts()` in
  `plain_reasons.js` (copied into the page and `report.html`), opens the Features summary and the first line of `cheaper features`.

**Tests.** Four tests at the end of `cli/test/html.test.js`, one at the end of `cli/test/attribution_render.test.js`; the pinned lines of
`html.test.js`, `dashboard_brand.test.js`, `journey.spec.js` and `liveness.spec.js` read the new words.

**Size.** Limits not raised. To make room, 39 trailing comments moved to their own line (full-line comments are not code) and the unused `whyText`.

## CI findings: the 42 failures of the first Linux browser run (spec 009 T078)

Run 52045556117 on `fcf6e98f`: 1007 passed, 42 failed, 62 skipped; 10 distinct tests. Each was classified by reading the error text, then the
premise was checked in a real browser (the real gateway on a seeded sandbox, plus a small proxy answering the attribution routes from
`tests/e2e/attribution-stubs.js`, the same stand-in the spec uses). The specs themselves were NOT run (no Playwright here): they are syntax-checked.

| Test | Class | Cause, as read | Fix |
|---|---|---|---|
| P1 `visual.spec.js:283` mobile `#reports` | PRODUCT | The header row of the stacked periods table is hidden by clipping, but its `tr` and `th` kept their natural width: 271 px past a 390 px window (reproduced on the sandbox with the spec's own measuring code: 4 elements). | `thead tr` is 1 px by 1 px, `thead th` absolute 1 px (ladder, Feature impact, feed, Logs). Reproduced red, then 0 elements on all five tabs. |
| P2 `attribution.spec.js:82` mobile | PRODUCT | The evidence strip's fixed slot (`min-height: 180px` at 530 px and below) was 10 px shorter than the tallest strip at 390 px (190 px). Read at 640, 540, 420, 380, 340, 320 px with the minimum off: 108, 145, 190, 190, 229, 229 px. | Minimums 150, 200, 240 px. Rows moved 0, 0, 0, 0 px at 390 and 320 when held evidence was released. (My own T076 sentence had made the waiting summary shorter than the real one, 17 px; the waiting text now has the same length.) |
| P3 `ui-pattern.spec.js:354` | TEST premise | The page draws what the gateway pushes over `/ws` and asks `/metrics` itself only after four failed connects; a stand-in socket that pushes nothing leaves "Basis unknown. Waiting for the gateway." for good. With a message pushed, the page leaves the waiting state and the icon is hidden (checked in a fresh tab). Not a product bug. | The stand-in socket pushes the real `/metrics` answer without `counts.unpriced`. |
| T1 `attribution.spec.js:64` | TEST | Only "On or active" is drawn (FR-016): four rows, four chips. | Expect 4 rows and 4 chips. |
| T2 `attribution.spec.js:162` | TEST | The window filter is behind "More filters". | Open it first. |
| T3 `attribution.spec.js:174` | TEST | Feature impact lists only features with a call seen (FR-020). | Expect 4, press "Show all", expect 5. |
| T4 `liveness.spec.js:290` | TEST | The information icon adds its letter. | `toContainText`, and the text without the icon's letter. |
| T5 `ui-pattern.spec.js:212` | TEST | The tooltip fades in; it was read at 0.16. | `expect.poll` until 1. |
| T6 `ui-pattern.spec.js:252` | TEST | The count is its own element (`h2note`) and the chevron a third. | Heading, count and state are read apart. |
| T7 `words.spec.js:105` | TEST | The register's rows name models `base`, `served`, `requested` and the tool `source`; the stub matched `model` and `tool` and changed nothing. | The stub changes those keys, and the test checks a tool name is on the page too. |

Not in the CI list but found while doing this: Feature impact on a phone was 491 px in a 332 px box and clipped (T073). It is stacked rows now.

**Length rule.** Read in a real browser with the words sweep's own reader: the count sentence of the Features summary is a block of its own (joined with the verdict counts it was 191 characters, over the 160 limit), and three other sentences that grew with their "Type this in a terminal" lead-in were cut to 160 or fewer (the Monitor note, the empty chart, the unpriced note).
