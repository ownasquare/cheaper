# Gateway `GET /analytics/v1` and the `analytics` capability flag

Branch `wt/gateway-analytics-route` (from `origin/dev` @ `83465a4`), 2026-12-20. Local only,
not pushed. The gateway half of the dashboard panels described in
`2026-12-20-savings-analytics.md` (branch `wt/desktop-account-ui`, unmerged).

## What it serves

| Piece | Where | Behaviour |
| --- | --- | --- |
| `"analytics": true` | `GET /healthz` (unauthenticated, as before) | Added beside the identity fields; `ok, mode, auth_required, token_private, code_sha` are untouched, so the desktop's `isOurGateway()` still holds. |
| `GET /analytics/v1` | `app.py` | Token-gated exactly like `/metrics` (`x-cheaper-token` header or `?token=`), registered before the `/{path:path}` proxy catch-all. Read-only. |
| body | `analytics.py` | `{ waterfall: [...], effortBreakdown: [...] }`: the contract and nothing else. `tierReadiness` is **absent**. |
| `X-Cheaper-Analytics-Coverage` header | same response | The one thing the body cannot carry: `priced=6; excluded=non_2xx:1,estimated_usage:1; truncated=0`. |

Waterfall: one record per **served** model. `actualCost` = what that model cost, `counterfactualCost`
= what the **requested** model would have cost on the same tokens, the same cache split and the
same price day, `savings` = the difference (negative on an escalation). `vendorFamily` is
`pricing.detect_family(served)`: no second table. `topEffortLevel`/`topSaving` = the requested
effort level whose rows saved the most on that model (by dollars, not by level rank).

Effort breakdown: one record per `(vendorFamily, requested effort level)`: `spend` (actual cost),
`savings`, `callCount`, ordered by family then none < low < medium < high.

## Where the numbers come from

`Metrics.logs` already prices both legs of every call at the row's own local day. `analytics.py`
prices nothing; it keeps the rows `logs` priced (`savings is not None`) and sums them. That is, row
for row, the population `Metrics.summary` prices into `dollars` (same `row_is_priceable`,
`cache_state_indeterminate`, catalog and undatable rules), which is what the Money card shows.
`test_the_waterfall_reconciles_with_the_money_card` asserts total saved and total spent equal
`/metrics` `dollars.saved`/`spent` and that `counts.unpriced` equals the exclusions the route counts.
**Not the unified event store** (`reporting.unified_rows`): that unions transcript rows from other
harnesses and folds them on a different basis, so its totals do not match the Money card.

One reconciliation limit: `summary()` reads only the newest 5,000 rows (and says so in
`counts.truncated`); this route reads up to 20,000 (`READ_CAP`, = `reporting.COUNT_CAP`) and says so in
the header (`truncated=1`). Past 5,000 rows the two totals therefore differ by design. The read
pages by offset; if the row count moves between pages the read is repeated (three attempts), because
a call recorded mid-read would otherwise be counted twice.

## Measured vs inferred

* `usage_source = 'estimate'` (the gateway had to guess the tokens): **excluded** and counted as
  `estimated_usage`, as in `/metrics` and `/report`.
* `usage_source` NULL/`''` (legacy rows nobody labelled): **priced**, exactly as `summary()` prices
  them and labels them `unmeasured` in `measurement.dollars_basis`. The contract has no field to carry
  that label, so this route cannot say it; the page's Money card, beside it, does. On a ledger where
  no row was ever measured (the owner's, per `metrics.py`'s own comment: 94 rows, 0 measured) the
  waterfall therefore shows unmeasured dollars with no label of its own.
  **Owner decision:** keep parity with `/metrics` (as built), or restrict to `usage_source = 'body'`
  (honest label, empty chart on such a ledger), or add a `basis` field (changes the contract and the page).
* Excluded and counted, never printed as $0: `estimated_usage`, `non_2xx`, `model_not_in_catalog`,
  `undatable`, `cache_state_indeterminate` (all from `logs`), plus three this module adds:
  `invalid_cost` (non-finite or negative), `unrepresentable_model_id` (empty or over the page's 80
  characters, which the page would drop), `no_vendor_family`.

## Effort

* Source is `decisions.requested_effort`: what the **caller asked for**, `none|low|medium|high`
  (`normalize_effort` folds xhigh/max into high when written). The effort the router applied is not
  persisted, so this is not claimed. **Schema decision for the owner:** persisting applied effort
  needs a new `decisions` column written on the proxy path (and no earlier row can ever have it).
  Not done here.
* `effortLevel` is **never null** from this route. Null means "this vendor has no effort knob", and
  the repo has no registry that says so: the knowledge is per *model* (e.g. `grok-4.7` has levels,
  `composer-2.5` has `efforts=()`, in the same `xai` family) and lives in six modules with six shapes
  (`fingerprints_grok/gemini/mistral/kimi/qwen` carry an `efforts` tuple, `fingerprints_meta` answers
  through `effort_for`, `fingerprints_claude` holds no effort data, and `fingerprints_codex` treats effort as a
  task-class axis rather than a per-model list), and Mistral's empty tuples are marked unverified.
  Reporting null from a family guess would be a claim nobody verified. A vendor with no knob therefore
  appears as level `none` ("the caller asked for none"). A per-model registry is the follow-up.
* A row whose `requested_effort` is NULL (written before the column existed) is *not recorded*, which
  is not "asked for none": it stays in the waterfall, is left out of the effort lists and
  `topEffortLevel`, and is counted (`effort_not_recorded` in `stats`).
* `logs()` gained an opt-in `include_effort=False` argument; `/logs`, `/api/v1/logs` and the exports
  are byte-for-byte unchanged unless it is asked for (`test_logs_rows_are_unchanged_unless_effort_is_asked_for`).

## Not supplied

* **`tierReadiness`**: omitted, so the page says "does not report tier readiness". No score exists in
  the gateway and none is invented. *Proposal (unverified, not built):* the closest thing that exists is
  `peek`'s `downgradable` share (calls whose content tier would have been served a cheaper tier), already
  on `/peek` per harness. A defensible per-family `fromTier -> toTier` percentage would be that count
  restricted to one family and one tier step, computed from the same scan, with its own definition and a
  gate; it is a counterfactual estimate, not a gateway measurement, and needs the owner's definition first.
* **Paid-plan enforcement** is not this change and the gateway has no concept of a plan. The page's
  lock on readiness is display-only; the route would send the same payload either way (it sends none
  for readiness today).

## Parity gates

Read: `scripts/sync-prices.js` (JS catalog vs `model_prices.json` and a family/priceable/cost probe),
`check-period-parity.js` (`periods.js` vs `periods.py`), `check-policy-parity.js` (`classify.js` vs
`router.py`). The new module sums rows `logs` already priced and calls `pricing.detect_family`, which
the price gate's probe already covers; it does no pricing, period or routing work, and the JS `peek`
code never reads gateway rows (`cli/src/peek/store.js::reportBreakdown` twins
`reporting.report_breakdown`, which this route does not use). **No JS twin and no gate entry is
needed.** All three gates pass on this branch (see Verification). New `app/*.py` files ship through
`cli/package.json` `files` (`assets/gateway/app/*.py`) and into `_code_sha` / `GATEWAY_CODE`
(`^app/[^/]+\.(py|json|html)$`) with no list to update.

## Test-suite finding

`test_every_data_route_declares_the_dependency` only inspected paths starting `/api /metrics /peek
/logs /report`, so a new `/analytics/...` route would never have been checked. `/analytics` is now in
that prefix list and `/analytics/v1` in `GATED`.

## Things the dashboard should know (no change made here)

* `vendorFamily` values come from `pricing.detect_family`: `anthropic, openai, google, xai, deepseek,
  qwen, moonshot, meta, mistral, microsoft`. The page's label table has `claude, openai, gemini, grok,
  kimi...`; `google`, `moonshot` and `microsoft` fall through to a hashed hue and a capitalised label
  ("Google", "Moonshot"). Cosmetic; adding aliases is a page change.
* Record counts, ids and levels respect the page's validators (<= 500 records, `modelId` <= 80,
  `vendorFamily` <= 40, level `^[a-z0-9_-]{1,16}$`).

## Deviations from the assumed contract

None in the body. Additive and outside the body: the `X-Cheaper-Analytics-Coverage` response header
(remove it and nothing else changes), and the opt-in `include_effort` argument on `Metrics.logs`.

## A sibling build exists

While this was written, another session was editing `wt/analytics-v1` (uncommitted when read: new
`analytics.py`, edits to `app.py`, `metrics.py`, `reporting.py`, `test_auth.py`). Its docstring shows a
different design: rows from `reporting.unified_rows`, one basis per response chosen by `?basis=`, and
extra top-level `basis` and `gaps` keys. That is not this contract and its totals follow the unified
store, not the Money card. **Decided (owner, in chat, 2026-12-20): keep this build** (`wt/gateway-analytics-route`,
exact contract, Money-card population). The sibling session was not told by this thread; its worktree was not touched.

## Verification

All through `heavy-run --local` with Python 3.11 (2026-12-20, one slot; the logs are in the session notes).

| Layer | Result |
| --- | --- |
| Red control (`origin/dev` gateway + the new and changed tests, nothing else) | 9 failed, 47 passed, 1 collection error (`test_analytics_build.py` cannot import `analytics`). Red by name: healthz flag, token gate, not-swallowed-by-proxy, exact numbers, empty store, reconcile, coverage header, `logs` unchanged, `test_gated_routes_401_without_a_token[/analytics/v1]`. |
| Green: `test_analytics_build`, `test_analytics_route`, `test_auth`, `test_metrics`, `test_reporting`, `test_export_fmt`, `test_app`, `test_layer_seam`, `test_forward_usage` | 390 passed, 1 warning (not examined), 0 failed. |
| Mutation (each applied to the exact line, the named test must go red, file restored by sha256) | 16 of 16 killed: tierReadiness added; savings sign flipped; unpriced rows allowed; top effort by level instead of saving; 500 cap removed; unrecorded effort filed as `none`; non-finite/negative costs allowed; family-less model allowed; model-id length check removed; truncation flag lost in the header; collect ignoring a moving total; healthz flag false; route un-gated (caught by 3 tests including the structural one); route writing to the ledger; `logs()` adding effort by default; effort column not selected. M04 first showed red but unnamed because the expected-name string in my script was mistyped; rerun with the right name killed it by `test_a_seeded_ledger_yields_exactly_the_hand_computed_waterfall` (M02 and M16 re-confirmed in the same run). |
| Parity gates (`sync-prices`, `check-period-parity`, `check-policy-parity`, `--check`) | all exit 0 on this branch (113 ids agree; 2,097 + 11,615 period answers identical; routing policy in sync). |
| Real gateway, no stubs (throwaway worktree: this branch + a merge of `wt/desktop-account-ui`, Playwright 1.60.0 from `/Volumes/Harness-Cache/dependencies/gwa-analytics-e2e`, own ports 8851/8852) | 4 of 4 passed (`desktop-dark`, `desktop-light`). The dashboard read `analytics: true` from the real `/healthz`, fetched the real `/analytics/v1`, drew the three panels (waterfall row for each family with the figures the page formats from the payload, 3 effort columns, readiness locked without a plan and "does not report tier readiness" with a paid-plan bridge), no console or network error. Both screenshots were opened and read: bars, labels and light/dark contrast are as designed. |
| Reconciliation on the real gateway's seeded sandbox | `/analytics/v1`: saved 0.746, spent 1.324 (4 priced; excluded `estimated_usage:1,non_2xx:1`, header `truncated=0`). `/metrics`: `dollars.saved` 0.746, `dollars.spent` 1.324, `counts.priced` 4, `counts.unpriced` `estimated_usage:1, non_2xx:1`. Equal. |

The throwaway needed two edits that are **not** in this branch: the merge of `wt/desktop-account-ui` conflicted
in `dashboard.html` (that branch is based on `53727da`, `dev` moved the same region; both sides were kept), and
`tests/e2e/seed.js` was given varied requested efforts (its stock seed writes `none` on every row) so the effort
chart had more than one column. The spec itself (`gateway-analytics-real.spec.js`) is a throwaway too.

**Not verified:** a ledger over 5,000 rows (the divergence from the Money card past `summary()`'s window is
reasoned from the code, not run); the 20,000-row read time (the paging and cap are unit-tested against a fake,
not timed); behaviour of `collect` under a real concurrent writer (tested with a fake whose total moves);
the full Playwright suite, the tablet and mobile projects, and `cli` node tests (`npm test`); the page against
google/moonshot/microsoft families (the real seed is all `anthropic`); the packaged desktop app; any push or CI.
The 5,000/20,000 difference and the header are the only places this route can disagree with the Money card.
