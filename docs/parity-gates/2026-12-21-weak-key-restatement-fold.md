# `store.fold`: a weak-key row restated at a higher rev no longer raises

**Date:** 2026-12-21
**Repo:** `ownasquare.com/cheaper-app`
**Surface:** `cli/assets/gateway/app/store.py::fold`, its JS twin `cli/src/peek/reconcile.js::fold`,
the report endpoints that read the event store, and `cli/assets/gateway/tests/test_store_parity.py`
**Found by:** the step-one traffic measurement, `docs/infra-savings/2026-12-21-step-one-traffic-measurement.md` section 6

## What changed

`fold` in `store.py` used to index `m["source_mask"]` twice on one line (the case-3 test,
`(m["source_mask"] & SRC_GW) and (m["source_mask"] & SRC_TX)`). It now reads the mask once,
`m_mask = m.get("source_mask") or 0`, and tests `m_mask`. That is how the JS twin already reads it
(`m.source_mask & SRC.GW`, where `undefined & 2` is 0). Nothing else in `fold` changed, `merge()` is
untouched, and no JS file changed.

## Why

`merge()` returns the INCOMING row untouched for a same-source restatement (same `prov`, higher
`rev`: the session ceiling rose and the writer re-emitted). No writer emits `source_mask`; only
`fold` stamps it, on the first row of an id. So a restated row has none, and for a **weak** key
(`wk:`) the next line indexed it and raised `KeyError: 'source_mask'`. A provider id (`rid:`/`mid:`)
never reached the line because `is_strong_key` short-circuits first. The golden fixture's only
restatement is a `rid:`, and its weak-key rows that do reach the line have the mask pre-set (case 3),
so no gate saw it. `store.py` documents itself as behaviourally identical to the JS.

## Evidence

Every number below was measured in this change, on commit `35090ea` (before) and the same tree plus
the fix (after), through `heavy-run --local`, printing counts only (no row, id or path).

| | Before | After |
|---|---|---|
| `reporting.unified_rows` on the real event store | **raised `KeyError` at `store.py:906` in `fold`** | OK |
| Rows read (5 segments, 0 bad, 0 unreadable, 0 corrupt) | 645,014 | 645,014 |
| Folded rows, Python | n/a (raised) | 180,903 |
| Folded rows, JS (`events.readAll` + `reconcile.fold`) | 180,903 | 180,903 |
| The nine fold counters, Python vs JS | n/a | equal (`quarantined` 2,248, all `outlier_2x`; `field_conflicts` 442; the rest 0) |
| Row digest, Python vs JS | n/a | equal (`5f8c7512f52763bb`; sha256 over per-row hashes of id, rev, in, out, cr, c5, c1, cu, ts, served) |
| Folded rows with no `source_mask`, both runtimes | n/a | 79,757 (normal: every restated row, strong or weak) |
| Weak ids / with more than one row / with a same-source rev restatement | 43,148 / 9,150 / 9,052 (identical in both runtimes) | same |

After the fix the readers behind those handlers that could be called directly (not the six
handlers themselves) also ran clean over the real store: the
`/logs` page, `report_periods`, `report_breakdown` for each of its five dimensions,
`report_trend` for day, week and month, and `export_row` over every view. These are real
restated rows reaching code that had never run on one.

**Reach.** `reporting.unified_rows` is the first call in six handlers in `app.py`. Nothing there
catches the exception: a grep of `app.py` for `exception_handler`, `errorhandler`,
`add_exception_handler` and `ServerErrorMiddleware` matched nothing, and its positive control
(`add_middleware`) matched. Observed over HTTP on a synthetic store holding one restated weak-key
id: `/api/v1/logs`, `/api/v1/reports/periods`, `/api/v1/reports/breakdown` and
`/api/v1/reports/trend` all answered **500** before the fix and **200** after.
**Not observed:** the live gateway answering 500 on the user's real store (it was not called; the
function-level raise on the real store is observed), and the other two handlers over HTTP.

## Tests

| File | Test | Proves |
|---|---|---|
| `test_store_parity.py` | `test_a_weak_key_restatement_folds_identically_in_both_runtimes` (6 cases) | Both runtimes run on inline rows and are compared on the stats AND on each surviving row (the golden fold test deliberately compares only counters and ids). Each case also pins the right answer on the Python side, so two runtimes agreeing on a wrong one still fails. |
| `test_store_parity.py` | `test_the_restatement_table_still_reaches_the_row_with_no_source_mask` | The table still reaches the crash: a weak id, same source, higher rev, and no stored mask on either row. A well-meant `source_mask=...` added "to make it pass" is the analyzer's old workaround and would silence the gate. |
| `test_store_parity.py` | `test_the_report_reader_survives_a_store_holding_a_weak_key_restatement` | `unified_rows` over a store on disk, with a non-empty companion (`read_stats.rows == 2`). |
| `test_reporting.py` | `test_a_weak_key_restatement_in_the_store_does_not_500_the_report_endpoints` | The four endpoints above, by status. |

The six cases: `restated_up` (the crash), `restated_in_reverse_order` (control; never crashed),
`restated_twice` (a second restatement lands on a mask-less row), `replayed_after_a_restatement`
(a same-rev replay takes the full-merge path), `restated_onto_a_different_served_model` (case 4 sits
below the crashing line and must still quarantine both rows), and
`restated_row_carrying_a_stored_both_source_mask` (the mask is a real value, so case 3 must still
fall back to the transcript row alone).

**The cases are inline, not rows in `golden-events.json`, on purpose.** Added rows would change the
inputs of the derive and `foldRows` gates over that file, and because `python_side` is a
module-scoped fixture, a regression would surface as an ERROR in every test that shares it rather
than as a named failure.

**Can it fail?** Run against the unfixed `store.py` the new tests go red, and with the fix restored
they go green. Two mutants of the fix, each restored byte-identical afterwards:

| Mutant | Result |
|---|---|
| True revert (HEAD's `store.py`, the indexed reads) | 6 failed, 45 passed: the same 6 as the red run, 4 of the 6 parity cases, the reach test, and the endpoint test. The controls (`restated_in_reverse_order`, the stored-mask case, the table guard) pass. |
| Wrong default, an absent mask read as both sources | 5 failed, 46 passed: the parity cases and the reach test fail; the endpoint test does not, because it asserts status and ids only. |

## Blast radius and baselines

- Python, run by name through `heavy-run --local`: `test_store_parity.py`, `test_reporting.py`,
  `test_metrics.py`, `test_periods_tzdb.py`, `test_traffic_analysis.py`, `test_auth.py`,
  `test_meta_gateway.py` (the files that call `store.fold` or `unified_rows` or hit `/api/v1/`).
  **369 passed, 0 failed.** Control, same tree before the change, three of those files
  (`test_store_parity`, `test_metrics`, `test_traffic_analysis`): 134 passed. All 134 still pass by
  name, and 9 are new (8 in the parity file, 1 in `test_reporting.py`).
- JS, `cli/test/store.test.js` and `cli/test/e2e_store.test.js`: 65 tests, 64 pass, 1 fail, before
  and after, and the one failure is the same by name: `CONCURRENT MUTATORS: a coverage write can
  never erase a tombstone`. It fails on the clean tree, so it is not from this change. The other
  known failure on `dev` (`inject_tagline` savings line) is in a file outside this blast radius and
  was not run.

## Not changed

- **JS and the golden fixture.** No JS file changed and no fixture row was added.
- **`scripts/traffic_analysis.py`'s workaround** (it pre-set `source_mask` to `store.mask_of(row)`)
  was left alone in `dec151a` and removed in the follow-up below.
- **The restated row is still the incoming row, raw.** It carries whatever the writer put on it and
  none of the fields `fold` stamps on a first row (`source_mask`, normalised `conflicts` and
  `sessions`). The JS does the same, so both runtimes agree; whether that should change is a separate
  question and was not touched here.

## Follow-ups (all three done, in the commit after `dec151a`)

1. **Step-one report.** Section 6 of `docs/infra-savings/2026-12-21-step-one-traffic-measurement.md`
   now says the defect was fixed and points here, instead of "Not fixed here".
2. **Analyzer workaround removed.** `scripts/traffic_analysis.py` no longer pre-sets `source_mask`.
   - Over one in-memory read of the real store (645,014 rows, 180,903 folded, 137,755 calls), the
     analysis is identical with the old workaround applied and without it: no differing path.
   - `test_a_weak_key_restatement_does_not_crash_the_fold` now drives the product fold. With the
     pre-set in place it could not reach the crash (inferred from the code; not run that way).
     Against a `store.py` reverted to its pre-fix version it is the one failing test in
     `test_traffic_analysis.py` (1 failed, 19 passed), and with the fix it passes (70 passed with
     `test_store_parity.py`). `store.py` was restored byte-identical afterwards.
3. **Sweep for other indexed reads.** Found none that is unguarded on a field a writer can omit.
   - Scope: every indexed string-key read in `store.py` (33), `reporting.py` (70) and `export_fmt.py`
     (0), grouped by the variable it is on.
   - Inside `fold` and `merge`, the only reads are `e["id"]` (the loop skips an event with no id) and
     `out[...]` keys assigned just above. Outside them, every read is on a dict the code builds with
     fixed keys: the `row_view` output (built with `.get`, `session` and `sessions` included), the
     `derive_row` result, the parsed filters, coverage records, accumulators, the pagination cursor,
     segment descriptors, and the `fold`, `read_all` and `metrics_events` return values.
   - Limits: classified by variable name. Only `row_view` was opened to confirm its keys; the other
     builders were not each read. The JS has no reads of `source_mask`, `conflicts` or `sessions`
     outside `reconcile.js`.
   - Backed by the real-store run: 79,757 rows with no `source_mask` went through every reader
     listed above without an exception.

## Deploy

None. `cli/assets/gateway` is a CLI asset, so the fix reaches an installed gateway through a CLI
release; how releases are cut was not checked here. Local and CI-independent proof only: CI was not
consulted (the gateway pytest step has been skipped on recent Linux runs because an earlier Node
step fails first, per the alignment board).
