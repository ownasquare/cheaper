# Feature evidence on the dashboard (work package A4, screens S1 to S6)

2026-12-21, branch `wt/fe-dashboard-a4`. Source: `cli/assets/gateway/app/dashboard.html`. Spec: the final design,
section 10.1 (screens S1 to S6; S7, the Account tab, is untouched), with the design critic's renames applied
(`critic-changes.md`: family `working` is now `contributing`, codes `saving` and `modest` are `meaningful` and `minor`,
the ranking lens parameter is `rank_by`, grades gain `counted`, value ranges say "price range (estimator error is not
included)", and the stem "sav" never sits in a sentence that holds an estimate).

## What it does

Everything is hidden unless `GET /healthz` carries `"attribution": true` (the capability rule the analytics block uses).
A gateway without the flag is never asked for `/api/v1/attribution/*`, and a failed fetch leaves the Features tab exactly as
it was. Nothing in it changes a setting by itself.

| Screen | Where | What the reader gets |
|---|---|---|
| S1 | Dashboard, "Token-saving layers" | each layer name links to `#features?f=<id>`; `currentTab()` cuts the hash at `?` and `/`; the link scrolls to the row and opens its drawer |
| S2 | Features tab, summary | "Of N wired features: ..." (six families), an info icon, selects for window, rank by, harness, model, reasoning level (folded) and exact level (`effort_raw`), plus Show (filter) and Sort; choices kept in `localStorage` (`cheaper.ev.v1`) |
| S3 | each `.feat-row` | verdict chip (icon plus words plus code), one-line reason, calls seen, "estimated X% to Y% of API-equivalent spend", four grade marks with focusable tooltips, risk class, p95 ms, an Evidence icon, the recommended action as an icon (it is the existing Off/Shadow/On switch: `data-feature` and `data-state`, so the page's own handler sends the existing PUT), and an info icon for the full sentence and caveats |
| S4 | evidence drawer | seven accordion sections, only the first open: did it do anything, what it is worth, when it was on, where it worked (with the `unattributed` row), speed, skips, evidence |
| S5 | Reports tab, "Feature impact" | table with a 14-day on/shadow/off ribbon, exposure, fired rate with its 95% interval, estimated price range with grade, p95 overhead, verdict; a collapsed "Not measurable" group; rows expand into per-harness, per-model, per-effort breakdowns and a day bar chart; no total row |
| S6 | Monitor tab, "Chats" | start, end, duration, first response, harness (marked "inferred" unless confirmed), model classes, reasoning levels, calls, features on, estimated layer tokens; a tilde and an info icon on chats with inferred boundaries; no text of any kind |

Design rules kept (each is a test): existing tokens only; light and dark are separate contracts (contrast computed in all four
token layers); no chip is green unless the value grade is `measured` or `lab`; the waiting family is neutral grey; a chip is an
icon plus words; no row is dimmed with opacity; the fixed 150 x 24 px chip slot and a 58 px strip floor mean evidence that
arrives after the list moves nothing; markup is replaced only when it changed, and every toggle is made in place so the focused
control survives; a failed refresh keeps the last good figures and marks them stale; every server string goes through `esc()`;
ids are matched against `^[a-z0-9_]{1,40}$` before they reach an id, an attribute or a URL; only numbers reach a `style`
attribute; a lab-only result is never counted as "contributing".

## Files and seams

All new code is inside two blocks delimited `/* ATTRIBUTION:BEGIN */ ... /* ATTRIBUTION:END */` (one in the `<style>`, one in
the script, after the tab routing and outside the slice `html.test.js` lifts). The existing code changes in nine places, each
guarded so a lifted copy of the old function still runs: `lsRowHtml` (layer name cell), `featureRowHtml` (one extra string),
`renderFeatures` (one call), `currentTab` (the split), `showTab` (one call), the script's last lines (`attrInit();`), and three
hidden static containers (`#evSummary`, `#evImpact`, `#evChats`). The pinned lines `var TABS = [...]` and
`if (name === 'features') refreshFeatures();` are unchanged.

## What the page consumes

Features: the row keys of design 9.3 (`verdict`, `grade`, `exposure`, `action`, `effect`, `cost`, `lab`, `progress`), the envelope
(`policy_v`, `instr_v`, `coverage`, `thresholds`, `ranking.ids`), as in the canonical fixture. Timeline: `{features: [{id,
intervals: [{mode, from, to, source}]}]}`. Chats: `{chats: [{key_kind, start_ts, end_ts, duration_s, calls, first_headers_ms,
first_total_ms, harness, harness_basis, served_classes, efforts, features_on, est_layer_tokens}]}` (as `attribution_chats.py` in the
parent's worktree). Bases: a map `{basis: {label, kind}}` (optionally under `bases`).

Detail route `GET /features/{id}?by=harness|served|effort|day`, as the API work package's WIP writes it in
`attribution_report.feature_detail` (read in the parent's worktree, not yet on origin/dev: **verify when it lands**):
`slices: {rows: [{key, seen, applied, would_apply, ..., est_applied_tokens}], unattributed: {ledger_rows_without_call}}`,
`skip_reasons: [{reason, class, n}]`, `overhead_hist: {edges_ms, counts}`, `history: [{ts, state, source}]`. The page reads every
one of them defensively: a missing or differently shaped part shows "no breakdown" or nothing, never a wrong number, and the
remainder row is never invented as zero. An observational latency comparison (`latency: {applied: {p50_ms}, other: {p50_ms}}`)
is drawn only if the gateway sends it; the WIP detail route does not, so that line is **not exercised against a real answer**.

## Deviations from the design text, and why

* The filter "chips" are one Show select (and Sort another): more than two buttons in a row become icons, and seven toggle
  buttons are not icons.
* S5 has its own window, rank-by, harness, model and level selects (shared with the Features tab through the same saved choices):
  the Reports tab has no period or harness control to reuse.
* S5's expansion draws the day breakdown as plain bars rather than through `chart_primitives`, which has no bar helper.
* S5's export link is not drawn: the export route is P5 and there is no capability flag for it.
* The standing notice says "routing figures", not "routing savings" (the critic's stem rule).

## Tests

* `cli/test/attribution_dashboard_chip.test.js`, `_gating`, `_markup`, `_surfaces`, `_theme` (5 files, drivers in
  `cli/test/helpers/attr_dashboard_driver.js`, fixtures `attribution-features-dashboard.json` and the flag-off snapshot
  `attribution-flag-off.snapshot.json`, captured from the unmodified page before the blocks existed).
* `scripts/attribution_dashboard_mutation_check.py`: plants 19 defects, one at a time, and requires the named test to go red.
* `tests/e2e/attribution.spec.js` (+ `attribution-stubs.js`): Playwright against the real gateway page with `page.route()`
  stubs; run for `desktop-dark` and `desktop-light` only.
* Importers of `dashboard.html` re-run: `html.test.js`, `layer_savings_panel.test.js`, `account-dashboard-gate.test.js`,
  `layer_display_bases.test.js`.

## Results (what was run, 2026-12-21)

All through heavy-run (`--remote-only` on the FMP for the node tests and the mutation driver: they are light and need no
local dependency).

* Node: `attribution_dashboard_{chip,gating,markup,surfaces,theme}.test.js` plus the four importers of `dashboard.html`
  (`layer_savings_panel`, `layer_display_bases`, `account-dashboard-gate`, `html`): **267 tests, 266 pass, 1 fail**. The one
  failure is `layer_display_bases.test.js` "every ledger basis a second-wave layer module on this tree writes has a display
  row and fits the ledger" (the bases `population_mean_delta_forced_vs_control` of `structured_output` and
  `duplicate_result_chars_div_4_minus_pointer` of `tool_result_cache`, from layer modules merged by other lanes). It fails
  identically, by name and by both assertion messages, in a detached control worktree at origin/dev (`09d0c66b`, no
  ATTRIBUTION block, 10 tests, 9 pass): it is not caused by this change, and it is not fixed here (the layer lane owns
  `LS_BASES`, whose parity with `tagline.js` is pinned).
* Mutation driver (`scripts/attribution_dashboard_mutation_check.py`): control 39 ok, 0 not ok; **19 planted defects, 19 turned
  their named test red**. The first run caught a weak instrument: a planted "Total" row survived because stripping tags glued
  it to the previous word and `\btotal` missed it; the scan now splits at tags and that mutation is red.
* Found by reading the e2e spec against the page, fixed before it ran: the base list can be built before `/healthz` answers (so
  it had no strip containers; it is now rebuilt once when the flag arrives), the skeleton now shows as soon as the first fetch
  starts and matches the data strip's height (a chip line and two fixed lines, 92 px), and a drawer repaint keeps the focus of the
  chevron or select the reader is on.
* Playwright `tests/e2e/attribution.spec.js` (projects `desktop-dark` and `desktop-light` only): **written and syntax-checked, NOT
  RUN.** The first attempt failed in 7 s (`@playwright/test` not resolvable from a worktree without `node_modules`); the second
  waited in the local line for about two and a half hours behind other sessions' alone-jobs and ended with heavy-run exit 75
  ("the line did not move"). A remote host cannot run it (the FMP has no `fastapi`). To run it: from a checkout of this branch,
  `heavy-run --local --reason "<why>" --env NODE_PATH=/Volumes/Harness-Cache/dependencies/cheaper-app-e2e/node_modules -- /Volumes/Harness-Cache/dependencies/cheaper-app-e2e/node_modules/.bin/playwright test tests/e2e/attribution.spec.js --project=desktop-dark --project=desktop-light --reporter=list`.
  Screenshots land in the test output folder; open each one. **Update 2026-12-23:** it ran in CI, and two of its tests failed; causes and
  fixes are in `docs/e2e/2026-12-23-playwright-red-after-attribution.md`.
* What was looked at instead: the page, served by a loopback stub of the routes (`cli`'s real `dashboard.html`, the e2e stubs), in
  the built-in browser: the Features tab in dark and light at 1202 px (chips, summary, strips, tooltip, the open drawer), the same
  tab at 375 px (no horizontal overflow, strips wrap), the Reports "Feature impact" card and the Monitor "Chats" list. That found
  two layout defects, now fixed (impact table column floors, chat times no longer wrap). It is one reader's look, not an
  automated check: no axe scan, no keyboard run, no layout-shift measurement ran.

## Not verified

* Everything against the **real** attribution routes: they are not on origin/dev, so the page was built against the canonical
  fixture, the parent's WIP code and `page.route()` stubs. The detail-route shape above and the `bases` answer shape are read from
  WIP, not from a landed contract.
* The fixture was written before the design critic's renames; the page and the tests use the renamed vocabulary, and the test
  driver maps an old copy of the fixture forward. Re-run after the canonical fixture is updated.
* The export link (S5), the observational latency comparison (S4 section 5) and any desktop shell deep link are not drawn.
* Real-browser layout at tablet and mobile widths is covered only by one 375 px screenshot and an overflow check.
