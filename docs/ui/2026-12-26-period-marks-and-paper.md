# Period marks, paper, price line and small print (spec 009, lane A, part 4)

Date: 2026-12-26. Spec: `specs/009-ui-clutter-fixes` (FR-014, FR-034, FR-036, FR-038, FR-084 to FR-087), tasks T063,
T064 and T065. Display only: nothing the gateway records, prices, decides or exports changes, and `--json`, CSV and
`/api/v1/*` are the same bytes as before. No new claim, price or figure; everything that moved is still reachable, word
for word.

## What a person sees now

| Where | Was | Is |
|---|---|---|
| Reports, "Savings by period", a period with a note | the gateway's note, one `↳` line per note, under the row | **one mark** in its own row (for example "Amount withheld", "Partly covered", "Not covered") and an info icon. Behind the icon: one sentence per label (the table of FR-084, from `plainPeriod`), then "Details" and the gateway's own note, unchanged |
| a label this page does not know | the note | the mark "See note"; the gateway's note is the sentence (and is not said twice) |
| Reports, the row of old chats | "... chat-grain, dollars frozen as computed at the time, timestamps imprecise. Excluded from every period above AND from Lifetime; never added to either basis." | "$4.92 across 2 older chats, kept apart from every period and total." and an icon; the rest stands behind it with "chat-grain" said as "one figure for a whole chat" |
| Reports, heading note of "Savings by period" | "disjoint windows - ..." | "The periods do not overlap and add up to Lifetime." and, when a period withholds its dollars, "The periods do not overlap. Calls add up to Lifetime; amounts do not, because some are withheld." |
| every tab, price line | two sentences and a long limit | "Prices: public list prices of 2026-12-01, without discounts or flat-rate plans." and an icon. The old text stands behind it word for word. The two warnings stay visible: "This price list is more than 45 days old." and, without prices, "Prices could not be loaded: these figures are rough estimates, not dollars." |
| Dashboard, "Savings over time" caption | a paragraph under the chart | "Each point spans 1 hour." (and "No calls were recorded in the shaded part." when there is a gap) and an icon; the points, dates, peak, breaks and the long gap sentence stand behind it |
| Dashboard, "Where routing moved a model" | a long note under the chart | "Calls that ended on another model, by that model."; the long note is in the panel of the heading's icon, beside the "Reasoning-reduction opportunities" figure |
| Dashboard, "What the figures above cover" | labels such as "No published rate for that model" and a small print under each | the label of each group is the sentence of FR-034 (the same one Logs and the terminal print); the longer texts and the remedies are behind a new icon in the heading |
| Features, a feature the environment fixes | "Locked by CHEAPER_LAYERS_DISABLE" | "Fixed by an environment variable"; the variable's name is in the row's info panel |
| Features, every layer switched off | "The environment kill switch (CHEAPER_LAYERS_DISABLE) is set: ..." | "All features are switched off on this computer by an environment variable."; the name is in the panel of the tab's icon |
| Dashboard, "Token-saving layers" | the feature's id | the feature's name; the id only in the link |
| the evidence drawer | "Lab record", "Positive control", "Policy / instrumentation" and "Calibration" in "Evidence" | the same words in an eighth, closed last part, "Technical details" |

The stand-down rows of the drawer already read as the four texts of FR-036 and "Said nothing" (part 3).

## Paper (FR-087)

Printing drops no figure, warning or basis:

- the panels marked `data-print` (the basis explanation, the price line's panel, each period mark's panel, the old chats'
  panel) print under their line; every other info panel and every icon does not (`@media print` in `dashboard.html`);
- every accordion section prints open (the rule from part 2: `.acc-b[hidden]` is shown);
- the one section that is drawn when it is first opened, the chart "Savings over time", is opened and drawn on
  `beforeprint` and closed again on `afterprint`, because the chart takes its width from its element and that is 0 while
  the section is closed. The chart's width on paper is the screen's width: **not seen on paper** (see below);
- Features prints its counts and open rows; closed groups stay closed, as part 3 built them.

`report.html` (the printed report) has no icons at all. Each period's mark is a chip, its sentences stand under the chip
one line each, and the gateway's note is the line "Details" in the row below. It carries the same copy of
`plain_reasons.js` as the dashboard (between `PLAIN_BEGIN` and `PLAIN_END`, byte for byte; `cli/test/plain_reasons.test.js`
binds it now that the markers are there), group names go through `plainValue` ("kept", "not recorded"), and the tooltip
of "Not priced" names each code by its sentence, once.

## A refresh that changes nothing touches nothing (FR-002)

The period table, the price line and the chart's caption write the page only when their markup changed since the last
write (the element keeps the last markup in `_prev`), so a panel the reader has opened stays open and keeps its
scroll position across the five-second refresh. When the data really changes, the table is written again and its
panels close: not fixed here.

## The terminal (T064)

`cheaper reports` and `cheaper savings` print what the page shows (code: `periodLines` and `legacyLines` in
`cli/src/reports.js`, the words from `cli/src/plain_reasons.js`):

```
    ↳ Amount not shown
      More than a fifth of the tokens could not be priced, so no amount is given. The numbers of calls and tokens are exact.
      Details:
        <the gateway's own note, unchanged>
```

The terminal has no icon to press, so all of it is printed. Also: the heading note and the row of old chats as above;
Composition keys through `plainValue`; in `cheaper savings` "windows are half-open [from, to)" became "each period
includes its start and stops just before its end", the store notices are the sentences of `cheaper logs` made from the
counts (FR-082, including the quarantined records that `savings` never said), "N events across S segment(s)" became
"N records were read.", and "Full audit register + export" became "Every recorded call and the export". See
`docs/cli/plain-words.md`.

## Size of the page (FR-027)

`perf.spec.js` limits are not raised: 340 KB of code and 480 KB of page. Measured on the real served page (fetched from a sandbox
gateway started from this worktree, then measured with the same `codeOf` as `perf.spec.js`): **473.99 KB of 480 and
336.12 KB of 340** at the last commit; the parent (`0c0055b5`) served 479.05 KB and 331.73 KB. That leaves about 3.9 KB of code
for T026 and T066. Room was made by deleting stale narrative comments (about 8 KB), not by removing code or any text a
person sees. The labels in `UNPRICED_REASONS` (`r[1]`) are no longer read and are free bytes.

## Files

`cli/assets/gateway/app/dashboard.html`, `cli/assets/gateway/app/report.html`, `cli/src/reports.js`, `cli/src/savings.js`;
tests `cli/test/html.test.js`, `cli/test/print_paper.test.js` (new), `cli/test/reports.test.js`,
`cli/test/savings.test.js`, `cli/test/peek.test.js`; Playwright `tests/e2e/paper.spec.js` (new), `compliance.spec.js`,
`regression.spec.js`, `visual.spec.js`, `liveness.spec.js`.

## What proves what

- `html.test.js` "T063 ...": each of the nine labels gives its mark and its sentence behind the icon, a tenth gives
  "See note", two labels give the first mark and both sentences, the gateway's note is last and word for word, the old
  chats' row, an unchanged refresh, the heading note, and the printed report's chips, group names, tooltip and copy.
- `print_paper.test.js`: from the page's own print CSS, every closed section and every marked panel is on the paper, and
  deleting a rule is caught by the id of what it would drop (two planted mutations).
- `html.test.js` "T065 ...": the price line (date, 46 days, no prices, unchanged refresh), the chart caption, the model
  note, the layer link, the drawer's last part, and the unpriced labels being the sentences of FR-034 with the long
  texts behind the icon.
- `savings.test.js`, `reports.test.js`, `peek.test.js`: the terminal output of T064.
- `paper.spec.js` makes a PDF of each tab with `page.pdf()` and reads its words with `pdftotext`.

## Known limits and things that look odd

- **Paper (FR-087).** Only the marked panels print. The long texts behind the other icons do not: the remedies of the
  unpriced groups, the by-model note and the chart's details (the number of points, the peak, "buckets not plotted"). That
  follows the list of panels in FR-087 but strains its first sentence ("drop no figure, warning or basis"); it is the
  owner's call whether the chart details and the unpriced remedies should print too (add `data-print` to their panels).
- **Refresh.** An unchanged refresh leaves open panels alone. When the data really changes the table is written again and
  its panels close.
- **Empty panel.** In the two early states of "What the figures above cover" (an older gateway, no calls examined) the
  heading's icon opens an empty panel.
- **`report.html` still has developer words** the spec gives to T066: "disjoint windows - these partition history",
  "half-open [from, to) and disjoint from its neighbours" and "chat-grain figures are excluded" (seen in a browser).
- **`--json` unchanged** is known from the diff (no code of the JSON path was touched), and no test pins it for these two commands.
- **`N records were read.`** is the number of lines of records read before they are folded into calls (`readStats.rows`),
  so it is said as records, as FR-082 does.

## Not verified

- The Playwright specs (`paper.spec.js` and the changed lines of the others) were written and syntax-checked and **have
  not been run**: the heavy-run line was full and this Mac's lane was held. Pixel baselines stay red until T060.
- No real PDF was made or looked at: how the chart, the marks and the panels lay out on paper is unverified.
- The chart's new caption and icon are unit-tested only: the sandbox store has too few points to draw the chart.
- The Features row text "Fixed by an environment variable", the layers link label and the drawer's "Technical details" are
  unit-tested only (the attribution data is off in the sandbox).
- Windows and Linux terminals; the effect of a very long period label or model name on the marks row.
- Red first: 23 of the 24 new cases were run against the parent's sources and failed (several at the lift of a function
  that did not exist yet, not at an assertion). The one that passed, "every section that is closed on screen is on the
  paper", guards a rule that part 2 already had: red not shown.

## The real report, and the abbreviations (spec 009 T070 and T071, FR-093, FR-094)

- The dashboard link "Printable report & PDF" now points at `/api/v1/report.html` (`data-tokened` kept, so the token is added at
  run time as before). `/report` and `app.py` are untouched.
- In `report.html` an ISO stamp reads as a person writes it ("22 Nov 2025, 01:47 UTC") in the masthead, the scope line and the
  ladder footer (`plainStamps`); the Method & provenance table is the technical part and keeps the original stamps. The notes
  under a period (the gateway's own text) are shown with "did not return a 2xx status" as "did not succeed", "pday" as "day",
  "billing SKU" as "price list entry" and without backticks; the original note stands word for word in a collapsed "Technical
  details" in the same cell (`plainNoteWords`, `techOriginal`). The trend caption no longer says `pday`.
- Counts agree with their noun on both pages ("1 call", "2 calls", "1 window could not report a count"): `pl()` in the report, the
  same words written out in the dashboard. No "(s)" is left in either page's code (`html.test.js` checks it).
- Dashboard Reports: "events m | e" reads "events: measured | estimated"; "n=5 | 14" reads "5 measured, 14 estimated"; the visible
  label "withheld" reads "not shown", the mark "Amount withheld" reads "Amount not shown" (`plain_reasons.js` and both page copies in
  one commit), the KPI "Windows withheld" reads "Windows not shown". The long sentences keep "withheld" (the heading note of
  FR-086 and the panel behind "Why the withheld dollars cannot be added back").
- Tests: `cli/test/html.test.js` (4 new, about 40 pins updated), `plain_reasons.test.js`, `savings.test.js` (one line: the mark).
  Seen in a real browser over the seeded sandbox at 390 and 1440 px: 0 ISO stamps, 0 of the listed words outside Technical details, no cut cell.
- Not done here: the terminal still prints "withheld" and "call(s)" (lane K, FR-098).

## The PDF proof never ran: why, and what changed (2026-12-26)

The two cases of `tests/e2e/paper.spec.js` that make a real PDF with `page.pdf()` and read its words with Poppler's `pdftotext` (the
basis explanation, the price words, every dollar figure and every period mark's sentence must be on the paper) were **skipped in every
project** of GitHub's first full green run (62 skipped in all): the spec skips a case when `pdftotext` is missing, and the Linux
workflow installed Chromium and nothing for PDFs. So the strongest proof that a printed report holds what the screen shows had never
run anywhere. Two changes, so it cannot go quiet again:

- `.github/workflows/ci.yml` gets one step after "Install Playwright browser": `sudo apt-get update && sudo apt-get install -y
  poppler-utils`. `publish-cli.yml` gates `npm publish` on this workflow, so a failed install blocks a release; that is the gate doing its job.
- `paper.spec.js`: when `process.env.CI` is set and `pdftotext` is missing, the case now FAILS instead of skipping. Elsewhere (a
  laptop without Poppler) it still skips and says so. A skipped case is not a pass.

**What this does not prove yet:** the two cases have never run, so they may be red for a real reason (a figure or a sentence missing on
paper) or a test premise. The next Linux run is the first evidence either way; T063 stays open until it is read.
Tests that read nothing of this: no unit test pins the workflow (grep of `cli/test`, `tests`, `scripts` for the file name found only
comments). The spec was syntax-checked (`node --check`), not run.

## The first real run, and how the proof now reports (2026-12-27, writer W7)

GitHub run 52076379963 ran the two cases for the first time (everything else green: 1085 passed, 52 skipped). Both failed on
desktop-dark, desktop-light, tablet and a11y; mobile failed the first only.

- Case 1: the basis, the price words and "Prices: public list prices of" passed, then `expect(dollars(pdf)).toBeGreaterThanOrEqual(onScreen)`
  failed: **expected >= 109, received 19**.
- Case 2: failed at the closed-section check: "a line of the section acc-comp, which was closed on screen, is not on the paper:
  EVENTS: MEASURED | ESTIMATED".

**A local reproduction was tried once and refused.** `heavy-run.py --local --wait 120` answered `NOT RUN ... another heavy run holds the
slot here ... 22 ahead in line`, exit 75, so nothing below was run on this Mac.

**What was read, not run.** A likely cause of case 1 is a premise of the test, found by reading code: `fixtures.js` `dash.open(tab)` is
`page.goto(...)`, a fresh page load; `dashboard.html` `showTab()` (the hashchange handler) is what calls `loadLogs`, `loadReports`,
`refreshMonitor` and `refreshFeatures`. The old loop opened five tabs on five page loads and counted each, then printed the page that
was loaded last (Features), so the paper could only hold the figures of the tabs that load on a fresh page. The print CSS
(`.tabpane{display:block !important}`) shows every pane; it cannot print what was never loaded. 19 versus 109 fits that, but it is a
hypothesis, not proof. Case 2 has no explanation yet.

**What changed (no assertion weakened).** Case 1 now loads the page once and switches tabs by the hash, as a person does, reading each
tab when two reads 300 ms apart agree, so the print holds every tab's data. On any failure of either case the message carries a compact
diagnostic (under 3,000 characters) and the raw words are attached (`pdf-layout.txt`, `pdf-plain.txt`):

- number of pages, per page its dollar count and first 120 characters, and the dollar totals of both readings;
- the on-screen dollar count per tab (`on screen per tab: dashboard=.. reports=..`);
- for a missing line: whether its words appear in order within 400 characters in each reading, and the text around the first hit.
  `pdftotext -layout` keeps columns apart, so a header cell that wraps is not contiguous there; the plain reading settles that.

Reading the next run: one or two pages with a few dollars means the paper never held the tabs (instrument); several pages whose
per-page counts sum to the on-screen figure but a total below it means rows are clipped by the paper (product: print rules); a line
found in `plain` and not in `layout` means `-layout` is the instrument fault; a line whose words are in neither means the section does
not print. If case 1 now passes, the premise above was the cause.

The Playwright spec runs only on GitHub's Linux CI; this change was syntax-checked with `node --check` and has not run.

## The second run: what the printed report holds (2026-12-27)

GitHub run 52082576772 (commit `ad658ce1`): **1090 passed, 4 failed, 52 skipped.** Result of the diagnostics above, in numbers:

- **Case 1 passes in every project.** So the 19 against 109 was the test printing a page that had loaded only its last tab, as the
  reading of the code suggested: once every tab is loaded the paper holds at least as many dollar figures as the screens show.
  The printed report was not dropping figures it had.
- **What case 2's PDF shows about unopened tabs.** Case 2 loads only the Reports tab before printing, and its PDF has 8 pages and 48
  dollar figures (the same in both readings): pages 1 to 5 (Dashboard, Reports) hold them (5, 10, 14, 15 and 4), while pages 6 to 8
  (Logs, Monitor, Features) hold none because those tabs were never opened on that page. That is the same property as the product
  question at the end of this section, seen in the PDF itself.
- **Case 2 fails in four projects, and the diagnostic shows why, not that anything is missing.** The line the test looked for,
  "EVENTS: MEASURED | ESTIMATED", is read from the page at the screen's width, where it is one string. The PDF is paginated at A4
  width, narrower, so the table stacks and prints the same words as separate labelled cells: page 4 reads "SAVED (MEASURED) SAVED
  (ESTIMATED) ... EVENTS (MEASURED) EVENTS (ESTIMATED)". Both Poppler readings found `events`, `measured` and `estimated` in order
  (3 of 3 words). Nothing is missing; the exact string was a stale premise.

**The change (a stale premise, not a weaker test).** `onPaper(read, line)` in `paper.spec.js` accepts a line when it is on the paper word for
word, or when its words follow one another, in order, within twice the line's length plus 40 characters in the plain reading (a cell's
words stay together there). An empty line is never found. Words scattered over a page, a line that is not there and the wrong order all
still fail: a scratch check (`test_onpaper.js`, run before landing) extracted the real function and ran six cases, the real diagnostic text
and four negative controls; the first run found a flaw (an empty line passed, because every string includes the empty string), fixed in the same change.

**Open:** the next Linux run decides whether case 2 passes; T063 is ticked only on that result. **A product question this leaves**: the
tabs fill when they are opened, so printing from a page on which only the Dashboard tab was visited puts only what was loaded on the
paper. The test now models a person who has opened each tab; whether printing should load every tab first is a product decision, not
settled here.
