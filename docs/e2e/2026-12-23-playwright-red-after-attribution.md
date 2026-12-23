# The 156 Playwright failures on `dev` (2026-12-21 to 2026-12-23)

**Branch:** `wt/pw-red` · **Before:** run 51290628187 at `3b225976` (156 failed, 611 passed, 44 skipped) · **After:** run 51341804914 at
`b97f302b` (0 failed, 767 passed, 44 skipped; the whole CI job is green)

## What it was not

The suspected cause was the dashboard work of the afternoon of 2026-12-22: local use without a token (`b4ff4d6b`) and the
savings-profile switch (`e969f59f`). **It was not.** Only three `dev` runs had reached the Playwright step since the breakage.
The first of them, 51140527937 at `612697c3`, contains neither commit (`git merge-base --is-ancestor` exits 1 for both) and
fails the **same 156 test names** as 51260593213 at `6caa0b51` and 51290628187 at `3b225976`.

Everything traces to two bodies of work that reached `dev` in the night of 2026-12-21: feature evidence ("attribution") and the
brand registry. Nobody saw it because every run in between stopped earlier: the CLI step, then the gateway pytest step, was
red, so the Playwright step was skipped. `tests/e2e/attribution.spec.js` had landed "written and syntax-checked, NOT RUN"
(`docs/attribution/2026-12-21-dashboard.md`).

## The groups

| Failures | Cause | Introduced by | Fix |
|---|---|---|---|
| 135: `networkidle` timeouts on `#reports` and `#monitor`, and tab navigation logging HTTP 400 | the evidence routes refused the page's own `?token=` | `f01ffadc` (routes), reached `dev` with `a2bc54df` | **product** |
| 5: `security.spec.js` "never contains the secret" | the inlined brand registry carried a 64-hex build hash | `919539ac` | **product** |
| 5: `attribution.spec.js` "moves nothing" | the summary above the list took no space until its data landed; on a phone the space kept in each row was also 15 px short | `0df81a59` | **product** |
| 5: `attribution.spec.js` "the action icon sends the existing PUT" | the locator matches two buttons | `0df81a59` | **test** |
| 6: `perf.spec.js` page size | first-party growth and comments, not a library | `6e926868`, the merge of `0df81a59` and `919539ac` | **test** |

### 1. Every evidence panel was a 400 for anyone holding a token (product)

The page authenticates every call by adding `?token=` (`dashboard.html`, `api()`). `attribution_api.parse()` refuses any query
parameter outside a closed list and `token` was not on it, so `/features`, `/chats` and `/timeline` answered
`400 bad_param`. Users saw no Feature impact, no Chats and no verdicts. The gateway tests all sent the header, and the browser spec
answered the routes itself, so neither could see it. Local use without a token (`b4ff4d6b`) later hid it for most people:
with no token there is no parameter.

* **Fix:** `token` belongs to the auth layer, which has already checked it, so the route grammar ignores it. A wrong token is still
  a 401 and a misspelled parameter is still a 400.
* **Test:** `test_attribution_api.py`, "every route accepts the token as a query parameter".
* **Why a 400 read as a timeout:** see "Unread bodies" below.

### 2. A 64-hex literal in the served page (product)

`brand.data_json()` inlined the whole registry, including `coreSha256`. It is not a secret, but no page reads it, and a 64-hex
string in a page is exactly what a leaked `dash.token` looks like, so the test's rule is worth keeping whole. The inlined copy
now leaves that key out. `/healthz` and `/api/v1/brand` still carry it.

* **Test:** `test_brand_routes.py`, three tests: `/dashboard` and `/report` have no 64-hex literal; the exported
  report does not carry the brand hash (it prints its own row digest and price-catalog digest on purpose); the inlined copy differs from the registry by that key only.

### 3. The feature list jumped when the evidence arrived (product)

Two boxes were too short while the page waited for the answer.

* **The summary above the list** (`#evSummary`) was hidden until its data landed, then pushed every row down: 100 px on a desktop, 140 px on
  a tablet, 258 px on a phone. It now holds its height while the first answer is awaited: the same sentence and the same eight controls,
  laid out but invisible (so nothing can take focus or be read aloud), under one grey bar. Every count in the placeholder is 0.
* **The strip inside each row, on a phone.** The space kept for it was 150 px at every width up to 760 px, and CI measured 165 px for
  the first row at 390 px wide. That one was hidden behind the first: only once the summary stood still did the test show row 1 moving by 15 px while
  row 0 did not. One number cannot fit: the strip wraps more as the page narrows, so the space kept now follows it in steps.

| Page width | Tallest strip in the fixture (56 widths measured, macOS fonts) | Kept before | Kept now |
|---|---|---|---|
| 660 to 760 px | 92 px | 150 px | 92 px |
| 540 to 640 px | 131 px | 150 px | 132 px |
| 380 to 520 px | 177 px | 150 px | 180 px |
| 340 to 375 px | 219 px | 150 px | 220 px |
| 320 px | 244 px | 150 px | 220 px |

A wrong turn, so nobody repeats it: the 15 px was first put down to the summary's sentence wrapping one line further than its placeholder.
Commit `17cb21bd` sized the summary for the longest possible sentence, and CI reported the same 15 px (run 51331829011). It is reverted.
The test now lists how far every row moved, which tells the two boxes apart.

In the same measurement the summary's placeholder and its loaded form had the same height at 55 of the 56 widths (17 px apart at 340 px).

A second sweep with the steps in place found no row or summary moving more than 1 px from 360 px up, except one row by 9 px at 520 px, where
the step began 10 px too late. That step was then moved from 510 to 530 px.

* **Cost:** a short strip on a phone has more empty space under it than before.
* **Limit:** these are typical heights, not guarantees. A page under 340 px, a longer reason in a row, or a note that appears only sometimes
  ("Still reading the ledger", "stale") can still move the rows below it by a line. A first fetch that fails gives the space back.
* **Test:** `attribution_dashboard_gating.test.js` (the skeleton and the summary) and the browser test itself, in five projects.

### 4. A locator that matches two buttons (test)

Each row has the Off / Shadow / On control, and the evidence strip adds an action icon that sends the same change. Both carry
`data-feature` and `data-state`, so `button[data-feature][data-state="off"]` matches two. The test is about the icon, so it now
looks inside `.ev-acts`. The page is right as it is.

### 5. The page size limit (test)

The limit exists to notice a vendored library. It was 400 KB on the raw page, set when the page was about 100 KB.

| | raw page as served |
|---|---|
| `5ec1dcd1`, 2026-12-21 | 345 KB with the first brand data |
| `6e926868`, 2026-12-21 | 414 KB: feature evidence added 68 KB |
| `3b225976`, 2026-12-23 | 440 KB: brand runtime, profile switch |

Of the 440 KB, about 145 KB is comments and indentation. No library was added. The page is served over loopback, and its speed has its own
limits (DOMContentLoaded 1.5 s, load 3 s), which pass.

The single number is replaced, not just raised:

* **Code, 340 KB** (comments and indentation removed; 295 KB today). This is the library guard. It has 45 KB of room; the old
  one started with 300 KB of room, so this is the stricter of the two. A 130 KB slice of a real minified library takes it to
  425 KB.
* **No external script, stylesheet or `@import`**, in the markup and in the browser's own resource list. New.
* **Whole page, 480 KB** as decoded by the browser. This one is raised, for the reasons above.

## What kept the step from running: one timing test (test)

CI runs Playwright only when the gateway pytest step passes. `test_partial_eval.py` "p95 overhead is far under the critical path
budget" times one cold pass over the largest block allowed and compared it with the 200 ms product budget on every machine. The shared
runner took 240 and 269 ms (runs 51319363086 and 51320718882), and the same test failed on `dev` in runs 51290602882, 51255817237,
51224792513 and 51170593341. The repository already has a rule for this, `ci_budget.latency_budget_ms()` (2.5 times the budget when
`CI` is set, the product budget everywhere else, since `8dd73478`); this test had been missed. It uses it now. The first
assertion, the p95 of 15 ordinary requests, keeps the plain 200 ms.

## Unread bodies: why a 400 looked like a timeout

The gateway log shows one attribution request per page load, not a loop, so polling was not the reason. `attrGetJson()` throws on a bad
status without reading the answer's body, and Chromium does not report a request as finished until its body is read, so `networkidle`
never comes. Measured in a headless Chromium against the test gateway, four seconds after the answer:

| Answer | Body read by the page | Still counted as in flight |
|---|---|---|
| 400 | no | yes |
| 400 | yes | no |
| 200 | no | yes |

So a panel whose route answers an error shows up in this suite as a timeout, not as an error. When a whole group of tests times out in
`waitForLoadState('networkidle')`, look for a 4xx or 5xx in the gateway log first.
