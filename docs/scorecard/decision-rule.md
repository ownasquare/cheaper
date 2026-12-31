# The scorecard's decision rule (spec 002, T051)

## What it is and why

`cli/assets/gateway/app/scorecard.py` turns one scorecard row into one decision: `keep`, `fix`, `remove` or `hold`. The same input gives the
same decision (FR-038). It also says whether a feature is locked off for safety (T056 needs that) and keeps the total waiting of the kept features
inside the budget (FR-045). The rules are in [spec.md](../../specs/002-feature-evaluation/spec.md), "Decision rule", and
[contracts/scorecard.md](../../specs/002-feature-evaluation/contracts/scorecard.md), "Decision".

It reads no file, clock, environment or gateway state and changes no argument. From `limits.py` it uses `acts()`. From `feature_verdict.py` it
reads the default `THRESHOLDS` and nothing else, so the verdict policy is not changed (FR-047) and an environment override of it cannot move a
removal.

## Functions

| Call | Answer |
|---|---|
| `decide(row, limits, today)` | `{decision, rule, reason, missing, hold_until, locked}`. `rule` is 1 to 9, `"hold_ended"` or `"observer"`. `today` is a date or `YYYY-MM-DD`; anything else raises `ValueError` |
| `fit_budget(rows, limits)` | New rows in the same order. Each input row already holds its `decide` result |
| `is_locked(row)`, `lock_reason(row)` | A bool; the sentence for a refusal, or None. Need no limits and no date |
| `light_of(row, limits)` | `(light, fails)`, for `ScorecardRow.light` |
| `EXTRA_ROWS` | `(feature, name, kind, family)` of the rows that are not in the feature list |

`limits` is the answer of `limits.load()` or its inner `{id: limit}`.

## The row it reads

| Field | Use |
|---|---|
| `feature` | `cheaper` and `plugin_savings_line` have their own handling |
| `kind` | `observer` or `saver` |
| `evidence_step` | `none`, `watched`, `tried`, `compared`. Anything else is `none` |
| `dimensions` | List of `{id 1..12, state, value, basis, correctable, how, judged_by}`. An absent dimension is `not_measured` |
| `repair` | `{tried, dimension, module_sha}`; `dimension` is the number that failed |
| `missing_from` | Date or null. Null or unreadable: the time does not run |
| `stale` | True stops `keep` |
| `locked` | The earlier lock. It stays until dimension 2 passes |

### Keys inside `value` (added by T051; T048 to T050 and `build.py` have to fill them)

`ScorecardRow` had no field for these facts and `decide` sees one row, so they are in the value of the dimension they belong to.

| Dimension | Key | Meaning |
|---|---|---|
| 1 | `missing_input` | Name of an input Cheaper could supply that explains why it never acts, or null |
| 1 | `every_shape` | True: it acted in no lab shape |
| 1 | `by_own_code` | True: a stand-down rule in its code is true for every supported tool |
| 2 | `refused`, `changed` | Counts, at the top or one entry per situation. Any count over 0 is a failure whatever `state` says |
| 4 | `p95_ms`, `mean_ms` | `mean_ms` is used by the waiting budget |
| 5 | `mean_ms` | CPU per request |
| 6 | `kept_mb`, `growth_mb_per_1k` | |
| 7 | `has_store` | For "light" |
| 8 | `has_process` | For "light" |
| 12 | `share_lo`, `share_hi` | Share of spend as a fraction (0.001 is 0.1%) |
| 12 | `eligible_calls`, `eligible_chats`, `ok_calls`, `days`, `active_days` | For the verdict policy's sample sizes |
| 12 | `tokens_counted` (bool), `usd_basis` (text) | "Tokens counted, dollars with basis" |
| 12 | `family_share_hi` | The share it adds to its family, on real use |
| 12 | `same_text_as` | Id of a **kept** feature that already removes the same text. The caller has to pass only a kept one |
| 12 | `read_by` | Observers: the kept features and named decisions that read it. `[]`: nobody. Absent: not known |

The row for `cheaper` is judged on the product limits, so its keys differ: 4 `p95_ms` (`wait_p95_ms`), 5 `idle_pct` and `busy_pct`, 6 `total_mb`
and `growth_mb_per_1k`.

`basis` of a dimension has to start with `lab` for its figure to be written into a reason.

## What fails

- Rows 4 to 6 are judged here from their figures; a reported `pass` or `fail` is not trusted. Waiting fails a feature at 100 ms or more; CPU and
  memory fail above their limit.
- A figure over a `proposed` limit passes, with a warning in the reason. No row fails on it.
- A limit or a figure that is absent cannot judge: `not_measured`. It never fails and it stops `keep`.
- Rows 2, 3 and 7 to 11 take their reported state.
- `not_applicable` counts as passed, except for row 12, which only the savings line skips.

## The order, first match wins

| Rule | Decision | When |
|---|---|---|
| 1 | remove | A row of 2 to 11 failed, and `repair.tried` with that same dimension, or `correctable: no` with both `how` (the reason) and `judged_by` |
| 2 | remove | Row 1 failed, no `missing_input`, and `every_shape` or `by_own_code` |
| 3 | remove | `same_text_as` another feature (lab is enough); or, watched or more and with enough calls, `share_hi` or `family_share_hi` under 0.1% |
| observer | remove | In the place of rule 3, for observers: `read_by` is `[]`, or it is not light by something that counts |
| 4, 5, 6, 7 | fix | Safety; missing input; answers; any of rows 4 to 11 |
| 8 | keep | Rows 1 to 11 passed, row 12 passed, step `tried` or `compared`. Observers and the savings line: rows 1 to 11 passed, step `watched` or higher |
| hold_ended | remove | Would be `hold`, and `today` is after `missing_from` plus 30 days |
| 9 | hold | Everything else |

**Row 12 passes** when its state is `pass`, `share_lo` is at least 0.1%, the tokens are counted, the money figure has a basis, and the sample sizes
are met: 300 eligible calls, 20 chats, 300 answered calls, 3 days and 3 active days (`MIN_ELIG`, `MIN_CHATS`, `SPEND_N`, `MIN_DAYS`,
`MIN_ACTIVE_DAYS`). The careful end of the price range (`share_lo`) keeps; the generous end (`share_hi`) removes. A range that straddles 0.1% is
held. From 1% the saving is enough; below, the feature must be light, else `fix` (rule 7), or `keep` with a warning when only `proposed` limits
make it heavy.

**Light**: under 20 ms (95th percentile), under 5 ms CPU, under 1 MB kept, no store, no process. A store or a process counts at once; a figure
counts once its limit acts.

**Pairs that cannot meet**: 2 with 5 (a missing input is there or it is not), and 8 with 1, 2, 4, 5, 6 and 7 (8 needs rows 1 to 11 passed). Every
other pair has a case in the tests.

**The row for Cheaper as a whole** skips rules 1, 2, 3, `hold_ended` and the test of lightness, so it is `keep`, `fix` or `hold`.

**The lock** is from dimension 2 only, whichever rule wins.

## The waiting budget

When `wait_p95_ms` acts, the mean waiting of the kept rows is added up. While the sum is over its hard figure (200 ms), the row with the least
`share_lo` per millisecond goes to `hold` (rule 9), without a `hold_until`. Ties: the longer wait first, then the id. The plugin rows and `cheaper`
do not count; `model_router` does. A row without `mean_ms` counts its `p95_ms`; with neither it is held. A row that adds no waiting is never taken
out.

## Choices the contract left open

These are readings, not changes to the spec. Each can be changed in one place.

1. **FR-039 and FR-044, decided.** Observers and the savings line remove no text, so there is nothing to try or
   compare. They can reach `keep` at step `watched` or higher once rows 1 to 11 pass (an observer also needs a
   non-empty `read_by` and a known lightness). A saver still needs `tried` or `compared`, and a lab-only row is never
   `keep`. A lab-only observer or savings line that lacks nothing else is held with no end date (FR-043: no trial is
   ever given to it).
2. Rule 3's two share tests need step `watched` or more and the sample sizes. T080 lists only the "same text" way as one the lab may decide.
3. "At least 0.1% of spend" is read on `share_lo`.
4. A `stale` row is not kept: its figures are about other code. It can still be fixed or removed on them.
5. `correctable: no` without a reason or a judge counts as not judged.
6. The calibration flag of the verdict policy is not asked for by rule 3; the spec does not name it.
7. `bill` is not read by any rule; the spec's rules do not name it.

## Publishing (FR-074)

A reason holds no number of requests, chats or days, no amount, no date and no share from real use: it names the test that was met. A measured
figure is written only when the dimension's `basis` starts with `lab`. `hold_until` is a field, derived from `missing_from`; `build.py` has to decide
what of it may be published.

## The caller's part

`build.py` passes `missing_from: null` in the cases of contracts/scorecard.md "Hold": no real traffic yet, no consent to a trial, a feature that
passed the lab and was never given one, and a paid answer-quality run the owner has not allowed. `decide` cannot tell these apart. It writes the
`decide` answer into the row, fills `light` from `light_of`, and calls `fit_budget` once over all rows.

For T056: a row only needs its dimension 2 (`state`, `value.refused`, `value.changed`) and `locked` for `is_locked`. The layout of
`scorecard_data.json` is T053's and is not defined yet.

## Affected, and proof

New module; nothing imports it yet (T055, T056, T053 and T094 will). Tests: `cli/assets/gateway/tests/test_scorecard.py`; neighbours whose code it
reads: `test_limits.py`, `test_feature_verdict.py`.

The tests were written with the module; the test-first step, seeing them fail, was not observed. Their run at `6dad501d`
(remote, 2026-12-31) passed: 330 tests, 0 failed. That was before the cases for the decided reading 1,
which run on CI.
