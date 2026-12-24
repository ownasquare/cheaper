# bool_simplify: Boolean simplification (bool_simplify)

Written 2026-12-21 by the expression-fold layer thread against `origin/dev`. Spec: multi-line set, section 6. Module: `cli/assets/gateway/app/bool_simplify.py` (thin module over `expr_edit.py`, `expr_rules_a.py`, `const_eval.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_expr_fold_layers.py`. Engine doc: `2026-12-21-expr-fold-engine.md`.

## What it does

A pure-constant boolean sub-expression (comparison, not, and/or) becomes True/False or its exact value, and a LEADING constant operand of and/or is resolved: `True and x` becomes `x`, `0 and x` becomes `0` (x is never evaluated either way). A trailing constant is never dropped (`x and True` is not `x`). Under 80 tokens (280 chars) skipped.

## How, and the honesty note

A constant Compare, `not`, and/or or conditional becomes `True`/`False` or its exact value. In `a and b` / `a or b` a LEADING pure-constant operand is resolved: a decisive one (`0 and x`, `1 or x`) is the whole value (x is never evaluated either way), a non-decisive one is dropped (`True and x` is exactly `x`, value and evaluation). A TRAILING constant is not dropped: `x and True` returns `True` for a truthy x, not x, so it stays.

Example: `if True and x > 1:` becomes `if x > 1:`; `(0 and x.foo) or 'z'` becomes `'z'` and `x.foo` is never read.

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needles keep a non-matching block to one substring test.
- Every edit is proved: re-parsed and compared with the expected tree (`verify_failed` on any mismatch), the whole block re-parsed, and a result that is not shorter is refused (`no_gain`). The output is a pure function of the text, memoized by content hash.
- Under 80 tokens (280 chars) skipped (`short_block`).
- The oracle test executes `(0 and x.foo) or 'z'` with an `x` that has no `foo`, so a wrongly evaluated operand would raise.

## Kill switch and toggles

`CHEAPER_LAYER_BOOL_SIMPLIFY` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|bool_simplify` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; this construct is uncommon in real prompts, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered implementation first; a hand-run stub runner executed every case once). `test_expr_fold_layers.py`: a qualifying construct is rewritten and the original and the rewrite are EXECUTED with the same outcomes; a non-qualifying construct is byte-identical (with a check that the transform really ran); the token floor where the spec gives one; idempotence; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.
