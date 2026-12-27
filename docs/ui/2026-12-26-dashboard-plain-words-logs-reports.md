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
