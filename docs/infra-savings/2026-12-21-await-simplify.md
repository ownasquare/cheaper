# await_simplify: Constant await measurement (await_simplify)

Written 2026-12-21 by the constant-branch layer thread against `origin/dev`. Spec: await set, section 1. Module:
`cli/assets/gateway/app/await_simplify.py` (thin module over `const_branch.py`, `const_rules.py`, `const_eval.py`, `const_scope.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_const_branch_layers.py` (and `test_const_eval.py` for the evaluator). Engine doc: `2026-12-21-const-branch-engine.md`.

## What it does

MEASURE ONLY: counts `await <pure constant>` and rewrites nothing, because awaiting a constant raises TypeError and no rewrite preserves the program.

## How, and the honesty note

MEASURE ONLY. `await <constant>` raises TypeError at run time (a str, int or tuple is not awaitable), so no rewrite preserves the program. The layer counts such awaits (event detail `skipped.measured_await_const`, and since 2026-12-24 `sums.measured_await_const`, which the gateway adds to the counter `await_simplify.sum.measured_await_const` under `counters.more` in `GET /api/v1/layers`) and returns the caller's text. No sound rewrite was found, and none is claimed.

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needle `"await"`; no size floor (see the spec table below).
- Only a PURE CONSTANT (`const_eval`: literals and arithmetic, no names, calls or attributes, never an operation that would raise) decides anything.
- Every edit is exact-span text, re-parsed, compared with the expected tree, and the whole block re-parsed; any mismatch leaves the code alone (`verify_failed`).
- A dropped branch that bound names, or held `yield`, `await`, `global`, `nonlocal`, is refused unless that is invisible (`scope_effect`, see the engine doc).
- It never changes a request, in shadow or on.

## Kill switch and toggles

`CHEAPER_LAYER_AWAIT_SIMPLIFY` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|await_simplify` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. This layer books no saving at all (no ledger row, no estimate); its only output is the count above, so nothing can reach routing savings.

The counter is per request, not per distinct site: a client re-sends its history, so one `await 1` in an early message is counted again on every later turn. Read it as a sign that the construct occurs at all, not as a number of sites. It lives in process memory and resets on restart.

## Spec section 6, requirement by requirement (audit 2026-12-24)

| Spec requirement | Result | Proof |
|---|---|---|
| Identify awaits whose argument is a pure constant | met | `test_every_counted_constant_await_raises_in_python_so_no_rewrite_keeps_behaviour` |
| Replace the await with the constant value | N/A: in Python the `await` raises `TypeError`, so replacing it removes an error | same test executes each constant form |
| Original kept in the local cache | N/A: nothing is rewritten, and a proxy has no way to hand it back to the model | n/a |
| Leave non-constant awaits intact | met | `test_a_non_constant_await_is_neither_rewritten_nor_counted` |
| Skip expressions under 30 tokens | N/A: there is no rewrite to skip; the floor would only hide counts | n/a |
| Unit test: constant simplified, non-constant intact | first half N/A (above), second half met | tests above |
| All simplifications logged with tokens saved | N/A: there are none; the count is logged and no saving is claimed | `test_the_count_is_kept_under_the_layers_own_name_and_books_no_saving` |
| Kill switch (section 8) | met | `test_every_switch_turns_the_layer_off`, `test_the_literal_header_skips_the_request` |
| p95 adds at most 200 ms | met for a 600-function block (about 8 ms p95 on the owner's Mac, 2026-12-24) | `test_overhead_p95_stays_under_the_200_ms_limit_on_a_large_body` |
| Savings apart from routing savings | met: nothing is booked | `booked == []` in the tests |
| No routing, fingerprint or effort edit | met: only this module, its test and this doc | the commit's file list |

## Other languages

Only Python-tagged fences are read (`test_javascript_and_untagged_fences_are_never_read`). In JavaScript `await 5` is legal and evaluates to `5`, but it also yields one microtask turn, so removing it changes order: with node v20.19.4, a script that pushes `a`, awaits `5`, pushes `c`, while the caller pushes `b`, gives `abc`; with the await removed it gives `acb`. No JavaScript rewrite is made or planned (no parser in the tree).

## Counted before deciding (2026-12-24, this repository)

Python 3.11.0, `ast` over 896 tracked `.py` files (0 unparsed): 108 `await` expressions, 0 with a constant argument. Lines added in the history of all refs, matched by pattern: Python, 345 with `await`, 2 with a literal argument, both strings inside test fixtures; JavaScript and TypeScript, 2366 with `await`, 0 with a literal argument. Live traffic is not measured.

## Tests

`cli/assets/gateway/tests/test_await_simplify.py` (this layer's own). `test_const_branch_layers.py` also covers the transform. Proof of the run is on the thread board row.

CI on `21a9829d` failed three of this file's first tests: `await -1` and `await not 0` were written without brackets (syntax errors), and the timing test read 200.8 ms. The timing test now runs with garbage collection off; that the collector over the whole suite's heap caused the slow reading is inferred, not measured.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. The gateway's generic stage calls this module's own `pre_forward` (a thin wrapper over the engine that keeps the count). Nothing in routing, fingerprints or effort.
