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

## Round 2 fixes: the second reading test (spec 009 T079 to T081)

**Why.** A second reader who had never seen Cheaper scored Features 1, Monitor 2, Reports 2, Dashboard 3, Logs 3 and the printable report 2. The owner's words (voice): there is slop text and logs "that no one's going to be able to understand", and the screens must follow the application development mandate (long text behind an info icon, accessible icons with tooltips, no clutter). Each defect below was first seen in a real browser (the real gateway on the seeded sandbox, no real data) and again after the fix. T082 (figure wording) waits for the numbers audit and is not touched here.

**T079 Features.**
- The savings-profile explanation box was a 14 rem scroll box with 264 px of text, so its last lines were cut at the "Use a savings profile" row. It is now up to 20 rem with a gap below (264 of 264 px visible at 1440).
- A feature in Shadow read "On, but no calls have reached it yet." The gateway sentence now depends on the state: Shadow reads "Shadow: watching only, no calls have reached it yet." (`feature_verdict.py`, `_label`; test in `test_feature_verdict.py`). Every other state sentence in `_LABEL` was read: none else claims a state the row may not be in.
- "Needs restart" and "Not wired" are pills with a tip that shows on hover and keyboard focus and is the pill's accessible name: "Read at start-up: restart the gateway to change it." and "Nothing calls this feature yet, so switching it does nothing." The tip opens to the left so the last pill in a row is not cut off by the panel.
- The evidence icon's name and tip is now "Show the evidence for <feature>" (it already had an accessible name and a hover and focus tip).

**T080 Logs and Reports.**
- A Reasoning cell reading `none*` now has the footnote under the table (the terminal's sentence): "* No reasoning level was asked for, or none was captured." It appears only when a shown row has the asterisk.
- The register was 1137 px in a 1126 px box at 1440 px (the Reasoning column was cut). From 1300 px up its text is 0.76 rem; measured at 1300 and 1440: table and box both 1126 px.
- The generic fallback of `plain_reasons.js` no longer adds "The exact text is in the CSV and JSON export." as a detail, so a row with nothing more to say has no info icon (3 of 22 sandbox rows keep one). The sentence stays in the Logs column help. The three copies of the module are changed in one commit.
- The Reports trend axis shows the year on every label when its range spans more than one year (before, on the first label and where the year changes), and the red bar is keyed ("cost more than it saved") when any bar is negative.

**T081 Dashboard and Monitor.**
- Tokens card: the number, and "Reasoning tokens you could still save". Time card: "Reasoning time you could still save: 0.0s" (no "potential", no upper-case tag).
- "Savings over time" with too few points: one line, "Not enough history yet for a trend: at least 3 points are needed.", then the points. The 196 px box that reserved room for the chart is released while this message shows (`#sparkWrap:has(.spark-few)`).
- Monitor: the list is headed "Recent sessions" when no call is live in the last two minutes and "Active sessions" otherwise; "No chats have been recorded yet." is hidden while sessions are listed (the chat list reads another store, so the two used to contradict).
- "Savings by requested effort": the level `none` reads "no effort" with the tip "No reasoning effort was requested."
- Basis panel: the page's own zero-price sentence no longer says "register" ("..., so their prices are $0.00. That is the right figure, not a missing one."). The gateway's two long acknowledgements (`metrics.py` `_ACK_MIXED`, `_ACK_UNMEASURED`) are shown in plain words by `plainAck()`, and the exact original stays word for word under "Technical details" in the same panel. A sentence of another shape (and `_ACK_NONE`, already plain) is shown as before. No figure or claim was added.

**Size.** Limits not raised. Served page 479.71 KB of 480, code 339.98 KB of 340 (the spec's `codeOf`, measured on the sandbox). Paid for by deleting: the `.tag-potential` rule, the unused `.scrollhint` and `.cbar-pair` rules, the long cache tooltip's jargon, a repeated `freshness` reader and a repeated "no data yet" markup and chart legend (now one helper each), and the `PLAIN_GENERAL_DETAIL` text. Margins are 0.29 KB (page) and 0.02 KB (code): the next sentence added to the page needs a deletion first.

**Tests.** Three tests at the end of `cli/test/html.test.js`, one in `cli/test/plain_reasons.test.js` (the detail is now empty), one in `cli/assets/gateway/tests/test_feature_verdict.py`; the pinned lines of `html.test.js` and `tests/e2e/liveness.spec.js` read the new words. The browser specs have not run on this Mac.

**Not verified.** A trend that spans two years and a negative bar are covered by the source pin only (the sandbox data has neither). The hover tip of the evidence icon was not re-read after the rename (its mechanism was unchanged). Phone widths were not re-measured for the longer explanation box.

## Round 3 fixes: the third reading test and the numbers audit (spec 009 T082, T083)

**Why.** A third reader who had never seen Cheaper scored Dashboard 3, Reports 2, Logs 4, Monitor 3, Features 2 and the printable report 2. The biggest confusion was money and count figures that differ between screens without the screen saying why. A read-only audit of the same demo data found each difference to be by design, but unlabelled. Each sentence below was checked against the code that produces the figure (`metrics.py`, `reporting.py`, `report.html`), so it is true for any data and holds no demo number. No figure changed; `metrics.py`, `reporting.py` and `app.py` were not touched.

**T082 figure wording.**
- Downgrade rate: the card always says what the headline is a share of ("of all N recorded calls ran below the highest tier": `downgrade_rate` counts calls served on a non-top tier over every recorded call) and, beside it, the second rate over the calls that produced output ("moved to a cheaper model": `downgraded_output_bearing`, priced calls with a saving). The line was drawn only when the second rate existed; now the first always is.
- "3 models changed" is now "3 calls moved to a cheaper model": `models_changed` is incremented once per priced call whose saving is positive. The panel's long note says a call that cost more than the model you asked for counts as a negative saving, so a period can read lower than a shorter one inside it (the old "policy question" sentence is gone). The reasoning count reads "Calls sent to the smallest model that asked for medium or high reasoning" (`reasoning_opps`).
- "What the figures above cover": "Covers the N calls this gateway handled, not calls rebuilt from chat history. X could not be priced and are left out, not counted as zero." The five reason texts behind the icon are shorter and plainer.
- Reports tab: one line under the period table, "Days start at midnight in your browser’s zone (<zone>). The printable report uses UTC; the trend, the day the gateway noted." The printable report link carries no `tz`, so it is in UTC by design; the trend buckets on the `pday` each row froze when it was recorded (`reporting.report_trend`). The trend heading reads "one bar pair per day noted by the gateway". The tool and source headings read "only calls through this gateway"; the chart key reads "measured and estimated bars use separate scales".
- Time card: "saved, estimated from typical model speeds" (`time_saved_model` is the requested tier's typical latency minus the chosen tier's).
- Printable report: the lede says the totals add up only the periods that show dollars and that a period whose dollars are withheld is left out, so a total can differ from Lifetime on the Reports tab (`report.html`: the hero loop returns early for withheld and not-covered windows). "Not priced" reads "left out of both totals, from every source" (the dashboard counts only this gateway's calls). The legacy card reads "of N recorded calls".

**T083 reader leads.** See the table in the commit message and in the lane report. Fixed: Feature impact with no seen features now says so (it showed headings and "Show all (332)" and nothing else, reproduced in a real browser); the phone tab row fits at 390 px (it was 407 px in a 366 px row); every theme now sets its own `color-scheme` (an explicit light choice on a dark OS drew native checkboxes and scrollbars dark, which is the black square and black scrollbar); the printable report follows the theme chosen on the dashboard (same `cheaper-theme` key; print stays on paper colours); a Chats heading is not drawn when there is nothing under it; a Decision of "Not recorded" keeps its case; a session row reads "Session abcd1234". Not real: the yellow basis banner is one element outside the tab panes (one line, one icon, one panel text); the star, heart and feature-row icons have accessible names and tips on hover and focus.

**Checked in a real browser** (the real gateway on the seeded sandbox, closed upstream, no real data; `innerWidth` and `document.hidden` read first; every page loaded through a new query string). The words sweep's own reader (internal words, underscores, 160 characters) ran over all five tabs with every section and info panel open: 905 text blocks at 1440 px (one hit: the zone name `America/Los_Angeles` in my own note, now shown with a space) and 887 at 390 px, none over 160 characters, none with an internal word. Reproduced before the fix, then re-read after: the Feature impact table with headings and "Show all (332)" and no row; the tab row 407 px in a 366 px box (now 366 of 366); the savings-profile checkbox drawn as a black square on a light page when the OS is dark and light was chosen (with `color-scheme` forced to `normal` it is black, with the page's own value it is light); the printable report dark on a dark OS after light was chosen on the dashboard (now light, same saved choice). The sentences quoted above are the strings read from the page.

**Leads that were not changes.** The Trend bar over the day before the measured savings is the estimated basis (two bars per day, one per basis; the negative estimated bar sits on 12/25 in the sandbox). The sandbox rows are seeded in UTC (`tzo: 0`), so its Trend days differ from the browser's periods; the note now says which zone each uses. Hover values on the bars are the bars' `title` text; a focus value was not added (no room in the code budget). The yellow basis banner is one element above the tabs, one line plus one icon, its panel text exists once. The star, heart and feature-row icons have accessible names and a tip on hover and focus.

**Not done, with the reason.** The lock beside Basis and Grain in Logs keeps its sentence in `title` only (spec FR-083 pins it in seven tests and two specs; a keyboard tip needs about 220 bytes of code the page does not have). The generic sentence "No plain reason is available for this call." stays: it appears only when a call has neither a reason nor a decision, it is pinned in the three copies of `plain_reasons.js` and in `terminal_polish.test.js`, and a different sentence is the owner's choice. No card looks selected while the savings-profile switch is off (by design, commented in `spRender`: the default applies nothing until it is switched on); the status line says "Balanced (default)". The Features names are spec 008 T021.

**Size.** Limits not raised. Served page 479.65 KB of 480, code 339.98 KB of 340 (the spec's `codeOf`, measured on the sandbox; parent 479.72 and 339.99). Paid for by shortening the five unpriced-reason texts, the model-panel empty sentence, the Chats empty note and its CSS, and the tool, source and trend notes.

**Tests.** `cli/test/html.test.js` (7 new tests, 10 updated pins) and two pins of `tests/e2e/ui-pattern.spec.js`. Red not shown (the new strings are absent in the parent by construction). 246 of 246 in `html.test.js` and 241 of 241 over 19 related files at `8d6770ee` on FMP. The browser specs have not run on this Mac (syntax-checked only).

## Round 4: the first Linux browser run (commit 1416f2ee, run 52063984449)

GitHub's Linux run of the whole Playwright suite on `1416f2ee` had 50 failures (12 distinct tests across five projects). Each was reproduced in a real browser on the seeded sandbox gateway first (`innerWidth` and `document.hidden` read, every page loaded through a new query string), by evaluating the spec's own detector. Nine are tests whose premise was changed on purpose; three are product defects, and the table says which.

| Test | Class | Why |
|---|---|---|
| fit.spec `at 320 px Feature impact has no cut cell` | PRODUCT | A verdict chip is an inline flex row of icon, words and code; with `white-space:normal` its three parts still sat side by side and "Contributing · minor" measured 139 px in a 112 px cell. `flex-wrap:wrap` on the chip in the phone rule (stacked rows) lets the code drop to the next line: 112 of 112 for the three longest chips. |
| fit.spec `at 390 px ... chart labels read` (and 320) | TEST-STALE | The Trend is a Reports section that starts closed (contract C2), so its labels have no box and the count was 0. The test now opens the Trend first: 28 labels, the smallest 11.2 px. |
| journey.spec `period-over-period shows n on BOTH sides` | TEST-STALE | The counts were reworded in plain words ("5 measured, 14 estimated" on this and on the last period). The test reads that form on both sides. No count was lost. |
| journey.spec `the footer ... is empty without a count (FR-082)` | PRODUCT | The reasoning footnote had been put inside `#logsFooter`. It now has its own element, `#logsStar`, so the footer is empty without a count again (FR-082) and the footnote still shows. |
| liveness.spec `zero-token rows explained` | TEST-STALE | The sentence was reworded on purpose (round 2). It keeps its meaning: "their prices are $0.00. That is the right figure, not a missing one." The test pins those words and the 90-of-94 count. |
| paper.spec `the report at 390 / 1440 px` | PRODUCT | The scope note on the printable report used the internal word "withheld" (the detector's list). It now says "A period with no dollar figure is left out". 0 hits over 533 texts. |
| ui-pattern.spec `at 390 px the open tab is inside the tab row` | TEST-STALE | The row was made to fit at 390 px on purpose (366 of 366). The test still requires the row to scroll at 320 px and the open tab to be inside it at both widths, with the page at scroll 0. |
| words.spec `a 60-character model name and Hebrew and Chinese tool names` | TEST-STALE (seed) | The page names a tool from the row's `brand` and `harness` first, `source` only when they are absent, so a call made by Claude Code is labelled Claude Code. That is the right label. The test now removes both fields from the rows it rewrites. In the page, `harnessOfRow` with a source and no harness gives the raw name. |
| visual.spec `#reports`, `#logs`, `#monitor` text clipped | TEST-STALE | The 7, 12 and 5 cells it named are the header cells of the card layout: 1 px boxes read by a screen reader and never seen. The detector skips boxes of 1 px or less; any visible cut cell is still named. |

**Size.** Limits not raised. Served page 479.62 KB of 480 and code 339.95 KB of 340 (parent 479.65 and 339.98). Paid for by deleting `-webkit-overflow-scrolling:touch` from three rules (a no-op since iOS 13) and the unused print rule `.scrollhint` (no element of that class exists; its unit pin now says the class is absent).

**Tests.** `cli/test/html.test.js` (the footnote, the scroll-hint and the scope-note pins). Pixel baselines are not touched (T060).
