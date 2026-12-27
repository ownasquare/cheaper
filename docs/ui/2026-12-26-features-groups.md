# Features tab: groups, search, calm rows (spec 009 T024)

Date 2026-12-26. Requirements FR-016 to FR-019 and FR-036 of `specs/009-ui-clutter-fixes/spec.md`; design C5 and R14 of its plan and analysis.

## What changed

`cli/assets/gateway/app/dashboard.html`, the Features tab only. The Gateway, `app.py` and every API are untouched; `/api/v1/features` and `/api/v1/attribution/*` are byte for byte as before.

- **One accordion per group.** Rows with the same group name stand together, whatever their order in the data (`featPlan`). "On or active" is first and is the only one open: features whose switch is on or in shadow ("watch"), or that applied at least once in the chosen window. "Not wired yet" is last, if the data has a group of that name. Every feature stands in exactly one accordion, so the counts in the headers add up to the number of features; an active feature shows its group's name beside it and is not listed again in its group.
- **A closed group has no rows in the page.** Opening a group draws its rows in place (`featToggleGroup`); closing removes them. A group draws 25 rows, then "Show N more" draws the rest (`featShowMore`).
- **Which features are active is fixed when the list arrives** (`featUi.active`, set in `renderFeatures`). Evidence that arrives later changes nothing until the list is next built, so no row jumps under the reader.
- **Rows.** Name, group name (active rows), info icon, the Off / Shadow / On switch, and one evidence button. The line "state - default" is shown only when the setting was set here, by the environment or by a profile. In the evidence strip, "calls seen", risk, spend and p95 appear only when there is something to report, grades of "none" are left out, and a feature that is off with nothing seen shows only its evidence button (`ev-q`). Everything left out stands in the evidence drawer: the grades and the risk in the section "Evidence", the verdict's caveats in "Did it do anything?". The info panel starts with the feature's summary, then the proof; the variable name and the document path stand last under "Technical".
- **Search.** One field, `#featSearch`, filters by name, summary and id on the data. Groups with hits open and are the only ones listed; `#featFound` (a status line) says "N features found" or "Nothing found". "Show" stays visible; the other seven selects (Window, Rank by, Harness, Model, Reasoning level, Exact level, Sort) are behind "More filters", closed at first. Sort orders the rows inside each accordion. A reader who closes a group while a search is in force keeps it closed until the next search.
- **Links.** `#features?f=<id>` opens the group of that feature, shows enough rows to reach it (also past the 25th), and clears a search or a remembered Show filter that would hide it, saying so in `#featFound` ("The search or filter that hid that feature was cleared.").
- **Stand-down words (FR-036).** The drawer's outcome rows and the table of skips use the four sentences of `plainStandDown`: "Cheaper could not use it on this kind of request", "Nothing in the request for it to work on", "It failed and was skipped", "Other reason"; "Silent" reads "Said nothing". One sentence of the drawer that named "plumbing" now reads "Calls where Cheaper could not use it, where it failed, or where it said nothing are not counted as eligible." (same meaning).

Not touched: the switches (`featureControlHtml`, `setFeature`, the PUT), the savings profile box, `#evSummary`'s other behaviour, the evidence drawer's seven sections, the Reports "Feature impact" table.

## Why

The owner's words, 2026-12-26: "Fix everything that still needs fixing", and about the Features tab, the slop that repeats. The tab was one flat list of 332 rows (about 59,000 px at 1440 and 333,000 px at 390) with the same "Off. Turn on shadow to learn." line, four "none" chips and "calls seen 0" on every row. The mandate's AI-slop rule asks for accordions with only the first open, long text behind an info icon and tools behind a tooltip.

## Tests

- New `cli/test/features_groups.test.js` (11 tests): alternating groups give one accordion each; "On or active" first and only open; closed groups draw no rows; counts add up and no row twice; 177 rows show 25; keyboard search; `?f=` for a closed group, the 30th row, and against a search and a remembered filter; late evidence moves nothing; the Show filter and "More filters"; sort; the four stand-down texts.
- Changed: `cli/test/html.test.js` (groups, Technical, the refresh test uses an active row), `attribution_dashboard_gating/markup/surfaces.test.js` and `helpers/attr_dashboard_driver.js` (the page's plain words are in scope), `fixtures/attribution-flag-off.snapshot.json` (the feature list re-recorded; the layer panel and tab routing are unchanged).
- New `tests/e2e/features-tab.spec.js` (heights at 1280 and 390, keyboard, links, the PUT); changed `attribution.spec.js` (four rows are drawn, not five), `a11y.spec.js` and `smoke.spec.js` (Features added to their tab lists). Playwright specs: see the commit notes for whether they ran.

## Trade-offs and limits

- Speed: closed groups draw nothing, so the tab builds only the rows that are open; SC-005 (a group of 177 opens in under 200 ms) is checked by the unit test only in shape, in a browser by the spec.
- A reader's explicit open or close wins over the search; while a search is in force, groups open by default.
- If the data holds no group named "Not wired yet", nothing is moved last.
- Page size: see `2026-12-26-dashboard-tab-header-access.md` (page 479.0 KB of 480, code 331.7 KB of 340, measured after T025). The limits are not raised.

## What ran (2026-12-26, at `12a24248`)

- heavy-run on FMP, `node --test` over 17 files (the two new/changed groups, the attribution dashboard tests, `html.test.js`, `profile_dashboard`, `layer_savings_panel`, `dashboard_brand`, `ui_pattern`, `plain_reasons`, `account-dashboard-gate`, `ui_tokens`, `brand_drift`, `layer_display_bases`, `report_basis_counts`): 400 tests, 400 pass, exit 0.
- heavy-run on FMP, `test_dashboard_contrast.py`: 11 passed, exit 0.
- `features_groups.test.js` against the parent page (`ATTR_DASHBOARD_HTML`): 11 of 11 red. Other new tests: red not shown.
- **Not run**: every Playwright spec named above (this Mac's lane was held and its line and the FMP line were not empty when checked). They are written and `node --check` clean only. Pixel baselines stay red until T060.
- Seen in a real browser (sandbox gateway, light and dark, 390 and 1440 px): see the report of the lane.

## Plain words first in the Features popups (spec 009 T068, FR-091)

The first reading test found, in the "i" popups and the evidence drawer, names such as an environment variable, a request
header, a document path and a field name. `dashboard.html` now routes every such text through `techSplit()`: a name matching the
pattern `TECH_RE` (`CHEAPER_*`, `x-cheaper-*`, `docs/...`, file names, any word with an underscore) is taken out of the visible
sentence (a bracket that holds one goes; a sentence that is only a name goes), and the whole original text goes, word for word,
into a collapsed `<details class="tech"><summary>Technical details</summary>` at the end of the same popup (`techBlock()`).
Places: the intro of the tab, each feature row popup (summary, proof, the fixed-by line), the savings-profile popup, and the
verdict text in the evidence drawer. A locked feature reads "Fixed from outside this page, so it cannot be switched here."
Nothing is lost and no claim is added. Tests: `cli/test/html.test.js` (two new tests, one old pin changed from "Technical." to
the collapsed part), `tests/e2e/words.spec.js` (written, not run in Playwright). Read in a real browser over the seeded sandbox: 165
rows, 334 popups and drawers, 167 with a Technical details part, 0 names outside it.
The flag-off snapshot (`cli/test/fixtures/attribution-flag-off.snapshot.json`, field `features`) was re-recorded on 2026-12-26 for T068: its only change is the row popup (Technical details part).
It was re-recorded a second time on 2026-12-26 for T076, which moved every feature that is not connected into "Not wired yet" (`FEAT_UNWIRED`, pinned by `html.test.js`). The snapshot's third feature (`delta`, `wired: false`) therefore stands under "Not wired yet" instead of "Context size". The heading text is the only difference: the failing run (GitHub Actions, commits 29a3f992 and f42d1bb9) showed one differing token group, 3045 against 3046 characters, and the snapshot's inputs are unchanged. Three tests in `attribution_dashboard_markup.test.js` read it.
