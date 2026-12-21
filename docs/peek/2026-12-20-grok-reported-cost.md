# Grok CLI cost: carried as its own labelled figure

Date: 2026-12-20. Branch `wt/grok-measured-cost`. Follows `docs/model-catalog/2026-12-20-xai-reasoning-usage.md`
(which found the `grok-4.7-build` id) and `docs/peek/2026-12-15-harness-adapter-coverage.md`.

## What changed

| File | Change |
| --- | --- |
| `cli/src/peek/adapters.js` | `collectGrok` adds `reportedCostUsd` to each record, read from the row's own `costUsdTicks` at 1e10 ticks per USD (`grokReportedCostUsd`). |
| `cli/src/peek/scan.js` | `scanHarness` accumulates `reportedCostUsd`, `reportedCostCalls`, `reportedCostTokens` in their own fields; the error-fallback object, the totals reducer and its seed carry them too. |
| `cli/src/peek/render.js` | One extra line per harness that reported a cost: `Reported · Grok  [amount omitted] · 2562 of 2569 calls · 3.8B tokens — Grok's own cost figure; not a catalogue price and not part of the lines above`. |
| `cli/test/peek_grok_reported_cost.test.js` | 12 new tests (below). |

Nothing was deleted. `derive.js`, `events.js`, `store.js`, `ledger.js` and `tagline.js` are untouched, and
nothing is persisted: the figure exists only in the scan and the rendered report.

## Why

Grok Build serves its models under ids such as `grok-4.7-build`. The catalogue has no such id and no xAI
page states a price for it (16 docs.grok.com pages were read, none contains an id ending in `-build`).
Peek therefore marks every such row unpriced, and on this machine 99.98% of Grok tokens were unpriced, so
the 20% rule withheld every catalogue dollar and the report showed nothing.

The Grok CLI does write its own cost for each model row (`costUsdTicks`). Measured against the published
grok-4.7 rate card ($2 / $0.50 / $6 per M, 1 USD = 1e10 ticks):

* one plain `grok-4.7` row (7 calls): exactly 1.0000, which also confirms the tick scale;
* `grok-4.7-build`, 298 single-call rows: exactly 0.3400, constant across the two weeks that have clean rows;
* the one `grok-4.6-build` row: exactly 0.3400.

So the CLI applies a fixed 0.34x to `-build` ids that no xAI page states. A measured number from the vendor's
own client is better than a catalogue rate we would have to guess. It is carried as that, and only that.

## Design decisions (each one has a test that fails without it)

1. **A separate figure, never a catalogue dollar.** It is not added to `dollarsActual`, `dollarsBaseline` or
   `dollarsSaved` (the code treats summing two sources as an absolute invariant), it does not make an
   unpriced row priced, and it moves no saving, because a counterfactual still needs a catalogue rate.
   `unpriced`, `unpricedRatio` and the withholding are byte-for-byte what they were.
2. **Row level only.** `turns[].costUsdTicks` and `session.costUsdTicks` are roll-ups of the rows, so
   reading them as well would double count.
3. **Not reported is `null`, never `$0.00`.** An absent, zero, negative, infinite, non-number (string, boolean,
   null, object, array) value reports nothing. A row the CLI flags `usageIsIncomplete` reports nothing
   because its tokens, and so its cost, are partial. The existing fixtures carry `costUsdTicks: 0` and so
   stay "not reported".
4. **Printed even while the catalogue dollars are withheld**, because that is the case it exists for, and
   printed **only** when the payload carries it and it covers at least one call. An older `--json`, a
   desktop payload without the fields, or a harness that reported nothing prints no line.
5. **Worded as the harness's figure, not as what you paid.** Plan usage draws on a weekly pool and no page
   defines the unit, so the line says "Grok's own cost figure; not a catalogue price and not part of the
   lines above" and states how many of the harness's calls it covers.

## Tests (`cli/test/peek_grok_reported_cost.test.js`)

| Test | Pins |
| --- | --- |
| row ticks become USD at 1e10 | the scale (15,080,000 ticks = $0.001508) |
| only the row is read | turn and session roll-ups are ignored |
| absent / zero / negative / non-numeric are null | 13 bad values, never `$0.00` |
| `usageIsIncomplete` reports no cost | partial rows |
| token fields unchanged | the change is purely additive |
| every catalogue figure identical with and without the cost | `harnesses[0]` and `totals` deep-equal |
| its own accumulator, with calls and tokens | never joins `dollarsActual` |
| `-build` rows stay unpriced | reporting a cost does not price a row |
| totals carry the sum | and a harness with none adds nothing |
| prints on its own line while withheld | including the wording |
| old payload prints no line | fields deleted from a real scan |
| zero reported calls prints no line | never `$0.00` |

## Validation

Blast radius, derived by grep (files that really require `peek/adapters`, `peek/scan` or `peek/render`,
directly or through `tagline.js` / `index.js`): `peek_grok_reported_cost`, `peek`, `peek_adapters`,
`peek_reconciliation`, `policy_parity`, `tagline`, `html`, `reports`, `savings`.

| Check | Result |
| --- | --- |
| New tests before the source change (control) | 8 failed, 4 passed (the four guards) |
| New tests after | 12 of 12 pass |
| Nine-file blast-radius set, serial | 336 tests, 336 pass, 0 fail, 0 skipped |
| Real history, this branch's code | 2,569 records, 2,562 with a reported cost; scan total equals the sum of the record fields ([amount omitted]); `Spent on record` still `withheld`; the one priceable row still prices at $3.32 |

A first run of that set showed many `html.test.js` failures. They were the sparse checkout missing
`cli/assets` (the HTML and `app.py` those tests read); with it added the same file passes. My output filter
had also cut the summary, so that run proved nothing either way and is not counted.

Red-green-red, eleven mutations, each restored and compared byte-identical:

| Mutation | Went red |
| --- | --- |
| tick scale 1e9 | six tests |
| turn roll-up added to the row | only-the-row |
| zero accepted | absent/zero/negative |
| `usageIsIncomplete` ignored | incomplete |
| strings and booleans coerced | absent/zero/negative |
| reported cost folded into `dollarsActual` | identical-catalogue, own-accumulator |
| a reported cost un-counts the unpriced row | identical-catalogue, `-build` stays unpriced, render |
| totals reducer drops the sum | totals |
| render prints a zero-call line | zero-calls |
| render words it as a payment | prints-while-withheld |
| render hides it while withheld | prints-while-withheld |

The first attempt at the "payment wording" mutant did not run (its anchor matched twice, a comment and the
code); it was re-run with a code-only anchor.

## Not verified, and not done

* The 300-session cap means the figure covers the newest 300 sessions only (the scan's own note says so),
  not the [amount omitted] over all 5,449 rows measured earlier. Seven of 2,569 records carry no cost; why was not
  examined.
* Whether a parent session's `modelUsage` already includes its sub-agents' calls was not checked (7
  sessions have sub-agents). Token counting behaves the same way, so the two figures stay consistent.
* The desktop app was not run against the new fields; they are additive.
* What `-build` means and why the CLI's factor is 0.34 remain unexplained by any xAI page. "Plan-metered
  variant" is an inference, which is why the line never calls the figure a price or a payment.
* Savings for Grok Build are still not computed. That needs a catalogue rate for the model that ran.

## Affects

* `peek` and `peek --json` for the Grok harness: new additive fields `reportedCostUsd`, `reportedCostCalls`,
  `reportedCostTokens` per harness and in `totals`.
* The desktop app, which vendors `cli/src/peek/` and calls `scan()`: additive only.
* Nothing in the gateway, the store, the ledger or the tagline.
