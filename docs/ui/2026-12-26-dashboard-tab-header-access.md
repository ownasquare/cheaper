# Dashboard tab, header and access notice (spec 009 T025)

Date 2026-12-26. Requirements FR-021 to FR-024 of `specs/009-ui-clutter-fixes/spec.md`; contract C2 (accordion) and C5. Only `cli/assets/gateway/app/dashboard.html` changed on the product side; `app.py`, `auth.py` and every API are untouched.

## What changed

| Place | Before | Now |
|---|---|---|
| Top row of counts (`#countsRow`) | "Requests intercepted", "Models changed", "Reasoning-reduction opportunities" in a row above the cards | Gone. "Requests intercepted" was the same number as the "Total routed" card. The number of changed models stands in the heading of "Where routing moved a model" ("3 models changed"); the third count stands in the panel behind that heading's info icon (`renderHeadFigures`). |
| `#statCards` | five cards | Unchanged: Total routed, Downgrade rate, Saved, Spent, Savings %, same order and labels. Two to a row below 760 px. |
| Panels under the cards | four open panels | Accordion sections (the `acc-t` pattern of Reports): "Savings breakdown" open; "What the figures above cover", "Where routing moved a model", "Savings over time" closed. All are drawn while closed and all print open. Opening "Savings over time" redraws the chart, which is sized from its element's width (0 while closed). |
| "Tier migration readiness" | a card for everybody; without a paid plan it said "included with paid plans" | In the page only when it has scores to show; otherwise hidden and silent. The words "paid plans" are no longer anywhere in the page. The plan check stays (fails closed); it just says nothing. |
| Monitor, Active sessions | a 6-line scope note | One visible line, "Only chats sent through this gateway appear here.", with an info icon; the reason, the client names and the `export ANTHROPIC_BASE_URL=...` command (filled with this gateway's address) are in its panel. |
| Header | "Light" / "Dark", "GitHub", "Love" pills | Three icons with a tooltip on hover and focus and the same text as the accessible name: theme (the sun or moon of the theme it offers), star (Cheaper on GitHub), heart (Support Cheaper). |
| Phone header | brand, four rows of tabs, controls | Brand and the three icons on one row, the tabs on one row that scrolls sideways with a soft edge on each side as the cue, the connection state last (109 px high at 390 px wide, measured; it was four rows). |
| `#authWall` | title and two paragraphs and the command | Title with an info icon, the command, and the explanation (the token file and why, and "Nothing is sent anywhere") word for word in the panel. |

Not done here, on purpose: the other long texts of the Dashboard tab (the legend of "What the figures above cover", the note of "Where routing moved a model", the chart caption) belong to T065 (FR-085, FR-086); the page a visitor without access meets first is inside `app.py` (G6, owner step).

## Why

The owner's words, 2026-12-26: "make sure that we're following our application development guidelines" and "a lot of slop AI text". The mandate asks for icons with tooltips instead of many buttons, accordions with only the first section open, and long text behind an info icon. On a phone the first screen was four rows of header and cards that stood one under another.

## Tests

- `cli/test/html.test.js` (new T025 block, 6 tests; two older readiness tests and the Monitor test changed): no counts row and the cards' labels and order; the heading note and the icon panel; the four sections and which is open, and the redraw of the chart; "paid plans" 0 times; the header icons, the theme button's name and tip, the phone rules; the notice for a lost access.
- `tests/e2e/ui-pattern.spec.js` (new describe): the header icons by keyboard, the phone (390 and 320 px: tabs on one row, two cards to a row, the Saved card on the first screen, nothing sideways), the Dashboard tab's sections and the heading icon. Changed: `liveness.spec.js` (open the chart's section; the Monitor line and its panel), `analytics.spec.js` and `analytics-real.spec.js` (the readiness card is hidden).
- Page size, measured in a browser on the sandbox gateway: page 479.0 KB of 480, code 331.7 KB of 340. The limits are not raised; room was found by deleting dead CSS and shortening comments in the tab's own markup.

## What ran (2026-12-26, at `12a24248`)

- heavy-run on FMP, `node --test` over 17 files (the two new/changed groups, the attribution dashboard tests, `html.test.js`, `profile_dashboard`, `layer_savings_panel`, `dashboard_brand`, `ui_pattern`, `plain_reasons`, `account-dashboard-gate`, `ui_tokens`, `brand_drift`, `layer_display_bases`, `report_basis_counts`): 400 tests, 400 pass, exit 0.
- heavy-run on FMP, `test_dashboard_contrast.py`: 11 passed, exit 0.
- `features_groups.test.js` against the parent page (`ATTR_DASHBOARD_HTML`): 11 of 11 red. Other new tests: red not shown.
- **Not run**: every Playwright spec named above (this Mac's lane was held and its line and the FMP line were not empty when checked). They are written and `node --check` clean only. Pixel baselines stay red until T060.
- Seen in a real browser (sandbox gateway, light and dark, 390 and 1440 px): see the report of the lane.
