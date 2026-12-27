# Dashboard savings analytics (moved from the desktop renderer)

Branch `wt/desktop-account-ui`, 2026-12-20. This is "Workstream 7" (savings-versus-cost
visualizations), built first inside `cheaper-desktop`'s retired `renderer/index.html` where no user
could see it (the window loads this dashboard; `renderer/` was retired in `c4a45bb`). On 2026-12-20
the owner decided it belongs in the dashboard, so it was ported here and removed from the desktop
repo (`cheaper-desktop` history `e618c04..3abc867` still has the original, with its 84 tests).

## What is here

| Piece | Where | Data |
| --- | --- | --- |
| **Where the savings came from**: one bar per vendor family (track = what you would have paid, grey = what you paid, green = the gap, red = an escalation worded "extra"), top-saving model + level under each | Dashboard tab, `#anWaterfall` | gateway `/analytics/v1` `waterfall` |
| **Savings by requested effort**: per family, a column per effort level, spend bar (family hue, lighter = more effort) + saving bar | `#anEffort` | `effortBreakdown` |
| **Tier migration readiness**: pills, most ready first; **paid plans only** | `#anReadiness` | `tierReadiness` |
| **Peek bars**: a thin bar per harness (share of calls that could have moved to a cheaper tier) and a micro bar per ranked opportunity, scaled to the largest | Reports tab, existing Peek panel (additive: no text changed) | existing `/peek`, **no new route** |

Only dashboard tokens are used (`--green` is the saving colour here, not the desktop renderer's
amber), so the three theme blocks apply. Every gateway string goes through `esc()`; only numbers
reach `style` attributes (hue/lightness are rebuilt into `hsl()` from numbers); geometry is clamped
to 0..100 again at print time.

## How it differs from the desktop version, and why

* **No main-process client, no IPC, no cache.** The page is served by the gateway, so it fetches
  `/analytics/v1` itself through `api()` (token on the request). It refreshes every 60 s like `/peek`.
  Dropped on purpose: the desktop's 2.5 s TTL cache, the "hold geometry unless data moved >5 %"
  presenter, and the staggered entry animation. Those existed for a 3 s poll in a webview; here the
  panels redraw once a minute, and bars use a plain 0.3 s width transition (off under reduced motion).
* **Capability-gated, not probed.** The page was written before the route existed (it has since
  landed on `origin/dev`, see "The gateway side"). Probing blind would log a failed request in every
  user's console on any gateway that predates the route, and fail the e2e fixtures, so the page first
  reads the unauthenticated `/healthz` and only asks for `/analytics/v1` when it says
  `"analytics": true`. A gateway without the flag leaves the whole block hidden and the dashboard
  unchanged. An advertised route that then 404s also goes quiet. **Once this branch is merged,
  these panels are visible to everyone on a gateway that advertises the flag** (the Account tab,
  by contrast, stays dormant behind the desktop's paid-tier switch).
* **Plan comes from the desktop bridge.** The readiness card is locked unless
  `window.cheaper.account()` reports a signed-in non-free plan (`acctLast`); an unknown plan, a
  plain browser or a missing bridge all fail closed to "included with paid plans" with no scores
  drawn. **This is a display gate only**: the gateway sends the same payload to the page either way,
  so real enforcement has to be server-side.

## The data contract

Written as an ASSUMED contract (no route existed). The gateway build now on `origin/dev`
(`cli/assets/gateway/app/analytics.py`, merge `9116274`, doc
`docs/dashboard/2026-12-20-gateway-analytics-route.md`) implements it as `{waterfall, effortBreakdown}`
with `tierReadiness` omitted, plus an `X-Cheaper-Analytics-Coverage` response header that this page does
not read. The page validates every field and shows an explicit state instead of a half-drawn chart
(`unavailable` key absent, `empty` key present and `[]`, `gateway-down`, `unauthorized`, `bad-shape`;
after one good fetch a later failure keeps the charts and says they are stale).

```jsonc
// GET /healthz   -> { ..., "analytics": true }      (capability flag)
// GET /analytics/v1
{
  "waterfall":       [{ "modelId", "vendorFamily", "actualCost", "counterfactualCost", "savings",
                         "topEffortLevel" /* string|null */, "topSaving" /* number|null */ }],
  "effortBreakdown": [{ "vendorFamily", "effortLevel" /* null = vendor has no effort knob */, "spend", "savings", "callCount" }],
  "tierReadiness":   [{ "vendorFamily", "fromTier", "toTier", "readyPercent" /* 0..100 */ }]
}
```

Costs are the evidence: `savings` is recomputed as `counterfactualCost - actualCost`, and a record
whose own `savings` disagrees by more than half a cent is flagged ("recomputed from the costs").
A record failing validation is dropped and counted in the card's note. Lists are capped at 500.

### What the gateway can and cannot supply today (from the original desktop write-up)

* **Waterfall: can.** `decisions` rows carry served model, requested model and tokens, and
  `Metrics.logs` already prices both legs (`original_cost` / `actual_cost`).
* **Effort: partly.** The table stores `requested_effort`, what the **caller asked for**, and
  `metrics.normalize_effort` folds `xhigh`/`max` into `high` at write time. The effort the router
  *applied* is not persisted. So the chart is titled "requested effort" and shows whatever levels the
  gateway sends; the question "is the learning loop's effort decision earning its keep" is not
  answerable from this data, and no "cost premium" claim is made (no per-effort counterfactual exists).
* **Readiness: cannot.** No readiness score exists in the gateway; the card says so and no percentage
  is ever computed client-side.

## Peek bars: the "tier moves" caveat

`scan.js` documents that `downgradable` (tier rank) and the dollars (served model) are different,
non-nested populations. A bare "10/40" beside "$4.20" invites reading them as one population, so the
bar's tooltip and aria-label say "10 of 40 calls could have moved to a cheaper tier", the existing
`N calls` text is untouched, and a 0 % bar can sit beside real dollars.

## Tests

`cli/test/html.test.js` (analytics block, executed against the page's own functions): contract
validation and per-key independence; drop-and-count; the 500 cap; savings recomputed from costs;
grouping, ordering and the shared scale; escalation red and "extra"; the top-saving label; absent vs
empty vs ok; effort level order, per-family scale, no-knob / unset, weak and loss flags; readiness
locked (five unknown-plan shapes) then sorted/rounded/capped; escaping and numbers-only style
attributes; stable family hue; lifecycle through a fake `api()` (never probed unless advertised,
asked once, stale-after-failure, each failure message, 404 goes quiet, one bad list does not blank
the rest); peek bars. `tests/e2e/analytics.spec.js` (Playwright, real gateway with `/healthz` and
`/analytics/v1` stubbed by `page.route`).

## Verification (2026-12-20)

* `cli/test/html.test.js`: 167/167 (23 new analytics/peek tests). 19 mutants of the page code, each killed by
  a named test; one survivor (the ordering test used an already-alphabetical case) exposed a gap and was
  fixed with a case where dollars and the alphabet disagree.
* Playwright (Chromium 1223, real gateway, `/healthz` and `/analytics/v1` stubbed with `page.route`):
  `analytics.spec.js` + `account.spec.js` 34/34 in `desktop-dark` and `desktop-light`, including a
  not-advertised gateway that is never asked for the route (no request, no console error), a free plan
  that stays locked although the gateway sent the score, and axe scoped to the new panels with
  `color-contrast` shown to have been evaluated.
* Looked at, dark 1000 px and light 375 px (screenshots kept in the session scratchpad): bars, the red
  "extra" escalation, per-family effort columns, readiness pills, no overlap or clipping.
* The existing whole-page light-theme axe failure on `#provenance > b` is unrelated and predates this
  (control run at the base commit, see `2026-12-20-account-tab.md`).

**Real gateway:** the session that built the route reports (I did not re-run it) a Playwright run of
this page against the real gateway, no stubs, 4/4 in dark and light, with the analytics totals
reconciling to `/metrics` (saved 0.746 / spent 1.324 on its seeded rows). My own Playwright specs above
still use `page.route` stubs.

**Merged with `origin/dev` and re-verified (2026-12-21, `origin/dev` 88bfe42):**
* One content conflict in `dashboard.html` (two adjacent insertions: my account block and dev's
  `reserveBasisLine` call); both sides kept. A first merge commit (`6dc4861`) went in with the markers
  still in the file because my resolution script's assertion failed and the commit ran anyway; `25c1466`
  fixes it. Both inline scripts parse.
* `html.test.js` 168/168 (it now also reads `pricing.py` and fails if the gateway gains a vendor family
  that `AN_FAMILIES` has no label for; `google`, `moonshot` and `microsoft` were added).
* Playwright `account.spec.js`, `analytics.spec.js` and the new `analytics-real.spec.js` (no `page.route`:
  the real `/healthz` flag, the real token-gated `/analytics/v1`, the panels checked against the real
  response) in desktop-dark, desktop-light, tablet and mobile: all pass.
* The existing `a11y.spec.js` in desktop-light now passes 4/4: dev fixed the `#provenance` contrast
  (`--red-fg`), so the failure recorded in `2026-12-20-account-tab.md` is gone on the merged tree.
* The "not advertised" test had to learn that the real gateway now sends the flag itself: it removes it.

**Known gap:** past 5,000 priced rows the route's totals can diverge from the Money card (the route reads
up to 20,000 rows, `summary()` the newest 5,000), per the route's author; not exercised here.

**Not verified:** the visual result inside the desktop window, and the tablet/mobile projects.

## The gateway side (decision recorded 2026-12-20)

The gateway route was built on local branch `wt/gateway-analytics-route` (commits `7170d47`, `5051659`; its own doc is
`docs/dashboard/2026-12-20-gateway-analytics-route.md` on that branch). It serves exactly the contract above:
`/healthz` gains `analytics: true`, `/analytics/v1` returns `{waterfall, effortBreakdown}` and omits `tierReadiness`.
A second implementation exists on `wt/analytics-v1` (`e9e3ec5`, another session) with a `?basis=` option and extra
top-level `basis` / `gaps` keys that this page does not read. **The owner chose `wt/gateway-analytics-route`.** Nothing
was done to `wt/analytics-v1`; if its behaviour is wanted later (a measured-vs-unmeasured basis is a real gap in the
contract), it has to come as a contract change plus a page change together. The gateway branch has since been merged and pushed to `origin/dev` (by the owner's instruction in that session); this branch has not.

## Spec items from the original workstream deliberately not implemented

| Spec | Status |
| --- | --- |
| 7.9 route `/analytics/v1` (and the `analytics` capability flag) in the **gateway** | not built; this repo's parity gates apply; the contract above is what it must return |
| 7.4 `xhigh` bars, "learning loop's effort decisions" | data not stored; chart is honestly "requested effort" |
| 7.4 "savings below their cost premium" | no per-effort counterfactual exists; the flag is "spent, saved nothing" |
| 7.7 a separate 375 px layout | one layout; the effort row scrolls sideways when levels do not fit |

## The three baselines share one token basis (2026-12-26)

`vs your model`, `vs all-frontier` and the spent figure are the same priced calls, priced at three models on the **same** token classes: fresh input, cache read, cache write 5m and 1h. `baselines.highest_tier` is `billed_top - spent`; `billed_top` is the requested family's top-tier representative, on the row's own day, cache included (`metrics.py`: `billed_top = cost_of_model(_rep, it, ot, **kw)`). Until this fix it left the cache tokens out, which could print "you spent more than all-frontier" for a period that saved money. The representative is a definition, not the requested model, so the two baselines can differ by that rate gap. Pinned by the three `test_all_frontier_*` tests in `cli/assets/gateway/tests/test_metrics.py`; the sentence "a real result, not an error" is only reachable when the arithmetic really gives a negative (`test_all_frontier_overspend_still_reads_negative_with_cache_tokens`).
