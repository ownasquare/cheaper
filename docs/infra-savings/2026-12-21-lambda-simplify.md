# lambda_simplify: Immediately-invoked lambda simplification (lambda_simplify)

Written 2026-12-21 by the expression-fold layer thread against `origin/dev`. Spec: tuple set, section 6. Module: `cli/assets/gateway/app/lambda_simplify.py` (thin module over `expr_edit.py`, `expr_rules_c.py`, `const_eval.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_expr_fold_layers.py`. Engine doc: `2026-12-21-expr-fold-engine.md`.

## What it does

`(lambda x, y=2: x * y + 1)(3)` is replaced by its value when the arguments, defaults and body are all pure constants (const_eval substitution), only when shorter. A lambda with free names, calls or non-constant arguments is left alone. Under 30 tokens (105 chars) skipped.

## How, and the honesty note

An immediately-invoked lambda whose positional arguments, defaults and body are all pure constants is evaluated by `const_eval` after substituting the arguments, and replaced by the value when shorter. Free names, calls, keywords, `*args` or a non-constant argument leave it alone. (A lambda with a free name written to its enclosing scope is NOT inlined: inside a class body that would change a NameError into a value.)

Example: `(lambda a, b=2: a * b + 1)(3)` becomes `7`; `(lambda: 5)()` becomes `5`.

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needles keep a non-matching block to one substring test.
- Every edit is proved: re-parsed and compared with the expected tree (`verify_failed` on any mismatch), the whole block re-parsed, and a result that is not shorter is refused (`no_gain`). The output is a pure function of the text, memoized by content hash.
- Under 30 tokens (105 chars) skipped.

## Kill switch and toggles

`CHEAPER_LAYER_LAMBDA_SIMPLIFY` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|lambda_simplify` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; this construct is uncommon in real prompts, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered implementation first; a hand-run stub runner executed every case once). `test_expr_fold_layers.py`: a qualifying construct is rewritten and the original and the rewrite are EXECUTED with the same outcomes; a non-qualifying construct is byte-identical (with a check that the transform really ran); the token floor where the spec gives one; idempotence; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.
