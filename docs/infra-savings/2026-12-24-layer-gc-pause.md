# Code layers pause the garbage collector while they parse

2026-12-24. Source: `layer_kit.gc_paused`, used by `CodeLayer.pre_forward` (every layer built on the engine,
including `repeat_hoist.RepeatLayer` subclasses). Test: `cli/assets/gateway/tests/test_gc_pause.py`.

## Why

CI run 51569495854 failed the 200 ms p95 budget for classprop_extract, inst_extract, lstrip_collapse,
rstrip_collapse and with_else_simplify. The samples were bimodal (inst_extract 139 ms or 260 ms, classprop 156 ms
or 290 ms). On the owner Mac the same cold paths ran 16 to 41 full (generation 2) collections in 30 calls, 4 to
8 ms each on a small heap. Inferred: the slow CI samples are those full collections over the large heap of the
whole pytest run. The budgets and assertions are unchanged.

## What it does

The collector is off for the length of one `pre_forward`. Temporary syntax trees are freed by reference
counting, so they no longer age into the old generation and set off full collections. Output bytes are unchanged.
The switch is process wide, counted under a lock, and restores the state it found. Under unbroken overlapping
traffic the pause can last longer than one request; reference cycles wait until it ends.

## Second step: a faster tree walk

The first CI run with the pause (51571534645, a slow runner) passed lstrip, rstrip and with_else, and still failed
classprop_extract (about 255 ms) and inst_extract (about 230 ms) with every sample high, so no longer collections.
`repeat_detect.walk` returns `ast.walk`'s nodes in the same order without its generators, and the repeat detectors,
inst_extract and classprop_extract use it. Test: `tests/test_repeat_walk.py`.

## Third step: the advisory layers (`context_advice.AdviceLayer`)

`AdviceLayer.pre_forward`, used by every advisory context layer, now pauses the collector the same way.

Why: CI on `dev` failed `test_freq_reorder_spec.py::test_overhead_stays_under_200ms_p95` at 213 to 235 ms
(runs 51588071841, 51653970291 job, 51654058150). Measured on FMP, running the gateway test files up to that one
(4901 passed) with timing added to the test: 36 of the 40 samples took 21 to 24 ms and 4 took 72 to 79 ms; CPU time
equalled wall time, and there were exactly 4 full (generation 2) collections of 52 to 57 ms over about 251,000
tracked objects. The p95 of 40 samples tolerates only 2 such outliers, so it measured the pytest process's heap,
which grows as test files are added, not the layer. That the slower CI runner stretches the same collections past
200 ms is inferred, not observed. The 200 ms limit and the p95 index are unchanged; the failure message now
prints the sorted samples. Test: `test_gc_pause.py`.

`relevance_decay.plan_decay` pauses the collector too. CI run 51657443303 failed
`test_relevance_decay.py::test_recent_reference_is_kept_and_unreferenced_is_flagged` with `KeyError: '2.0'` on a
30-round body: the plan came back with no items. Inferred: the 150 ms `budget_ms` abort fired during a full
collection (the same run failed the freq_reorder overhead test at 221 ms). The behaviour tests' `plan` helper now
passes a large `budget_ms`, so they no longer depend on the wall clock; the abort and the default-budget latency
keep their own tests.

## Every timing test, and the constant-condition proof

CI run 51671552467 failed `test_if_else_simplify_spec.py::test_a_cold_request_of_900k_characters_stays_under_200_ms_at_p95`
at 397 ms; on FMP the same request takes about 91 to 97 ms. No limit or behaviour assertion changed.

- **Heap, for all timing tests.** `tests/conftest.py` freezes the objects earlier tests left alive while a test that
  times something runs (matched on the test's source), so a full collection scans only the test's own objects.
  Test: `test_latency_isolation.py`.
- **Single slow runs.** `lk.p95` of fewer than 20 samples is the slowest one, so one stall on a shared runner failed
  the test. The loops with 5 to 12 samples in the classprop, inst_extract, if_else, lstrip, rstrip, path_norm,
  branch_prune, decompose_split and context_pack tests now take 40.
- **The layer itself.** `const_branch.same_tree` compares the two trees instead of building two `ast.dump`
  strings to prove an edit (test: `test_const_branch_same_tree.py`), and the batched rewrite reuses the proof's
  parse. Every layer built on `const_branch.make_transform` gets this. The gain is small: the same request measured
  91 to 97 ms before and 84 to 87 ms after on FMP. A profiler run had overstated the cost of `ast.dump`. What
  remains is mostly the parses (about 44 ms), which are the engine's safety checks. The layer was not far too slow;
  the 397 ms was most likely one stalled sample (inferred, the run printed only the p95).

What this does not cover: a runner several times slower than usual can still push a 100 ms layer over 200 ms.

The proof's parse is now also reused by the next pass, and `if_else_simplify` hands the transform the parse it
already made (test: `test_const_branch_tree_reuse.py`). With that the same request measured 62 ms p95 on FMP, and
`inst_extract` and `classprop_extract` below went from about 91 and 98 ms to 62 and 71 ms.

## inst_extract and classprop_extract

With 40 samples, CI run 51673988314 showed classprop_extract genuinely at the limit on the runner: samples of 192 to
205 ms, p95 200.6 ms (about 100 ms on FMP). This layer was really slow, so the layer changed: `inst_extract._key`,
which both use, built an `ast.dump` string for every method (1280 per request there). It now builds a tuple of node
types and field values that is equal for two functions exactly when the dumps are equal. The test that compared the
key with the dump string now compares the grouping over pairs of functions.

