# incr_collapse: Increment collapsing (incr_collapse)

Written 2026-12-21 by the expression-fold layer thread against `origin/dev`. Spec: format set, section 4. Module: `cli/assets/gateway/app/incr_collapse.py` (thin module over `expr_stmt.py`, `const_branch.py`, `const_eval.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_expr_fold_layers.py`. Engine doc: `2026-12-21-expr-fold-engine.md`.

## What it does

Three or more consecutive `n += <int>` / `n -= <int>` statements on one name collapse to a single `n += <sum>`, but only when the statement just before is `n = <int literal>` (so n is provably an exact int; for an unknown n a float rounds differently and `__iadd__` may run code, so those are never touched).

## How, and the honesty note

Three or more consecutive statements `n += <int>` / `n -= <int>` (int literals, signs combined) become one `n += <sum>` / `n -= <sum>` only when the statement immediately before the run is `n = <int literal>`. That is the soundness condition: for an unknown `n` a float rounds differently (`1e16 + 1 + 1` is not `1e16 + 2`) and an object's `__iadd__` may run code, so the layer does NOT fire there and the doc says so rather than shipping the unsound form.

Example: `n = 0; n += 1; n += 2; n -= 1; n += 7` becomes `n = 0; n += 9`.

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needles keep a non-matching block to one substring test.
- Every edit is proved: re-parsed and compared with the expected tree (`verify_failed` on any mismatch), the whole block re-parsed, and a result that is not shorter is refused (`no_gain`). The output is a pure function of the text, memoized by content hash.
- A zero sum, a run under three, a non-literal increment (`n += x`) or a float start are skipped (`zero_sum`, `short_run`, `int_unproven`).
- Statements must be adjacent with only whitespace/`;` between; a comment in the run skips it.

## Kill switch and toggles

`CHEAPER_LAYER_INCR_COLLAPSE` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|incr_collapse` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; this construct is uncommon in real prompts, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered implementation first; a hand-run stub runner executed every case once). `test_expr_fold_layers.py`: a qualifying construct is rewritten and the original and the rewrite are EXECUTED with the same outcomes; a non-qualifying construct is byte-identical (with a check that the transform really ran); the token floor where the spec gives one; idempotence; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.
