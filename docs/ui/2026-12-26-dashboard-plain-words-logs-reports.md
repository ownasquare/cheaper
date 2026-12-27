# Plain words and fitting tables in the dashboard (spec 009, T022, T062, T023)

Written 2026-12-26 by lane A (second part). Spec: `specs/009-ui-clutter-fixes/` (FR-013 to FR-015, FR-020, FR-021, FR-030 to FR-038, FR-082, FR-083). Part one (info icon, basis line) is `2026-12-26-info-icon-and-basis-line.md`; the sentences themselves are `2026-12-26-plain-reasons.md` and `docs/cli/plain-words.md`.

The owner's words (voice, 2026-12-26): "there's a lot of slop AI text that never supposed to be generated, or any log files that show like slop that no one's going to be able to understand." The Logs tab showed `classified opus (v3)` and `retry storm · no figure claimed: non 2xx` cut off mid-word, and its Source cell wrapped onto three lines.

## T022. Logs, Monitor and Peek say plain things

| Place | Before | Now |
|---|---|---|
| Copy of the sentences | none | `dashboard.html` carries the text between `/* PLAIN_BEGIN */` and `/* PLAIN_END */`, byte for byte the same as `cli/src/plain_reasons.js`. `cli/test/plain_reasons.test.js` compares the two (and `report.html` once T063 copies it). A change to that part is one commit with all copies, by lane A |
| Logs, Why | raw reason joined with the classifier and the "no price" code, cut at 210 px | one whole plain sentence (`plainReason(row).short`) that wraps. An info icon (`data-pop`, the shared handler) opens every rule that applied, one plain sentence each; it is drawn only when there is more than the sentence itself |
| Logs, dollar cells | `No figure is claimed: non 2xx` | the sentence of FR-034 (`No price: the call did not succeed.`, `No comparison: ...`, else `No price for this call.`) |
| Logs, Source | icon and name on two or three lines | one line |
| Logs, When | `12/26/2026, 16:02:31` | `Dec 26, 16:02`; the full time is the tooltip |
| Logs, model pair | one line, names cut at 24 characters | two lines (baseline, then the served model), names whole, wrapping if very long |
| Logs width | the table needed 1,334 px; it was cut at 1440 | **From 1300 px up** the table fits (FR-013 now says 1300; the first guess of 1200 was tried in a browser: the table needs about 1,060 px of panel, a 1,200 px window gives 920). Below that each call is a card with labelled values (labels are read from the header cells). No minimum width, no sideways swipe hint |
| Monitor, Tier | `unknown`, `passthrough` | `kept`, `not recorded` (`plainValue`); the other sizes stay |
| Monitor, Reason | raw text, first 70 characters | `plainReason(...).short`; the tooltip is the sentence plus the other rules |
| Peek, reason line | raw text, first 90 characters | `plainReason({reason}).short`; no tier, so no sentence names a size (Peek is a what-if view) |

The raw text is unchanged in CSV, JSON, `--json` and `/api/v1/*` (FR-025). The search still searches it on the server.

Why a sentence may name a size only with the row's `tier`: a stored reason is cut after 300 characters and its outcome stands last, so only the call's own `tier` says what was chosen (analysis R1). The page passes `tier` through; Monitor passes the row's `tier`; Peek has none.

### Tests that prove it
- `cli/test/plain_reasons.test.js`: byte comparison of the page copy; a planted change is caught.
- `cli/test/html.test.js` (T022 block at the end): every one of the 116 entries of the real list shown through the page's own copy and cell builders gives the same sentence as the source, none holds a raw piece; the Why cell and its icon; a planted tag stays text; the dollar-cell sentences; Monitor `kept` / `not recorded`; Peek; the 1300 px rule. The Peek drivers now carry the copy (`plainCopy`).
- `tests/e2e/fit.spec.js` (new): at 390, 940, 1280 and 1440 px no Logs cell is cut, nothing scrolls sideways, Why, Basis, Grain and Source are visible, Source is one line; the detector is run on a planted 600 px cell and must catch it.
- `tests/e2e/journey.spec.js`: the Why cell is a whole plain sentence, its icon opens and Esc closes it; the Monitor feed.
- `tests/e2e/compliance.spec.js`: a dash explains itself with a "No price" or "No comparison" sentence.

### What it affects
`dashboard.html` only on the page side; `plain_reasons.js` and its test (lane A owns them from here). Pixel baselines of the Logs tab change and stay red until T060 renews them (they are not renewed here).

## T062. Logs: heading, column icon, footer notices

| Place | Before | Now |
|---|---|---|
| Heading | "Audit register", note "every call, priced at its own day and billing SKU" | "Every recorded call", note "each at the price of its own day" (FR-083) |
| Column help | tooltips on `Basis` and `Grain` beginning "Non-hideable: ...", a long one on `Reasoning` | none on the header cells (their texts are unchanged: three tests name them; `Basis` and `Grain` keep the class `locked`). One info icon beside the heading (`data-pop="logsColsInfo"`) opens twelve sentences, Basis and Grain first, one per column |
| Tokens cell tooltip | "fresh in ... cache write 5m ..." | "new ... answer ... read from the cache ... written to the cache, 5 minutes ... 1 hour ...". The old closing sentence about how cache reads and writes are billed stays as it was |
| Footer | "N row(s) were quarantined from the fold ...", "N segment(s) end in a partial line ...", "NEWER Cheaper", the 20,000 cap in a sentence of its own | the sentences of FR-082, made by `plainStoreNotices` from the counts the register sends (`fold.quarantined`, `read.unreadable`, `read.corrupt`, `read.bad`, `read.future_schema`, `read.partial_tail`, `count_capped`/`truncated`, and the absence of `/api/v1`). A count of 0 gives no sentence, so the footer is empty when nothing is missing. It stays visible (a missing record changes what the figures mean). "Lines that do not parse" (`read.bad`) had no notice before |

Tests: `cli/test/html.test.js` (footer driver: each count, none without a count, the old words gone; the heading, the twelve sentences in order, no "Non-hideable", the cache words); `tests/e2e/journey.spec.js` (the icon opens twelve sentences and Esc closes it; the footer with counts injected through the real route, empty without them).

## T023. Reports: accordion sections, fitting periods table, years on the axis

| Place | Before | Now |
|---|---|---|
| Structure | eight panels, all open, in a column of about 3,900 px at 390 px | every block is an accordion section (contract C2: the heading is a button with `aria-expanded` and `aria-controls`, a chevron, one shared click handler `button.acc-t[data-acc]`). **Savings by period** is open, the rest closed. They are drawn while closed, so nothing waits for a first press, and `@media print` shows every closed body (`.acc-b[hidden]{display:block !important}`), so paper drops nothing. The state is not remembered between visits. Height with every section open: 2,206 px at 1440, 3,910 px at 390 (limit 4,000 px at 1280, FR-019) |
| Savings by period | 8 columns, last one "Window (local)", cut at 940 and 1440; swipe hint | 7 columns. The window's bounds stand under the period's name (`12/26/2026, 00:00 → 12/27/2026, 00:00`; Lifetime: "all recorded history"). Below 761 px each period is a card with the header words beside each value (`data-label`). No minimum width, no swipe hint. The notes under the periods and the row of old chats keep their words; they change in T063 |
| Composition | size and group codes as stored | `plainValue`: `passthrough` reads "kept"; `(unclassified)`, `(unknown)`, `(none)` and an empty value read "not recorded" (FR-036). A long key wraps instead of ending in an ellipsis; two columns are 86 px wide on a phone, the by-tool name column 112 px, so no label is cut |
| Trend axis | `MM/DD`, no year; a month showed `12` | the year at the first label and wherever it changes (`11/22 2025`, `08/31 2026`, `11/30`); a month always reads `Dec 2026`; one bucket names its year; undated calls stay off the axis |
| Feature impact | every wired feature, a collapsed "Not measurable" group | an accordion section, closed at first, with the info icon beside its heading (an icon cannot sit inside a button). Only features with at least one call seen are listed; **Show all (N)** (below the table) brings the rest, "Show only features with calls" takes them away again |

Tests: `cli/test/html.test.js` (the eight sections and which is open, ids kept, print rule; the seven headers, the bounds line, data labels, the legacy row; the axis with two years, months, one bucket and undated calls; Composition words), `cli/test/attribution_dashboard_surfaces.test.js` (Feature impact: closed section, hidden feature, Show all), `tests/e2e/fit.spec.js` (Reports at 390, 940, 1280, 1440 with every section open: no cut cell, bounds visible and whole, no sideways scroll, at most 4,000 px at 1280, and a planted wide cell is caught), `tests/e2e/journey.spec.js` (the sections by keyboard; Composition and axis words; the older Reports journeys press their section first), `tests/e2e/attribution.spec.js` (Feature impact is closed, then opens).

### Not done in T023 (belongs to later tasks)
The notes under the periods and the legacy row's wording (T063); `report.html` (T063); the printed report's own sections.

### Size
The served page is 466.9 KB (limit 480) and its code 319.4 KB (limit 340): measured on the served page of the sandbox gateway after T023.

### Test record after the first run
The first run (heavy-run on the FMP, 399 tests in the 17 files named in the report) found: the copied text declared an inner `num()` that the page tests refuse as a second `num()` (now `plainNum`); the Why icon needed a fixed id prefix for `ui_pattern.test.js`; the ladder's data labels must come after `class` so older tests that read `<td class="num"...>` still match; and `attribution-flag-off.snapshot.json` was already stale since T020 (the three info panels gained `tabindex`, `role` and `aria-label`; the snapshot was rewritten only after checking that those attributes are the sole difference).
