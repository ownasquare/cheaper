# fstring_simplify: Constant f-string folding (fstring_simplify)

Written 2026-12-21 by the expression-fold layer thread against `origin/dev`. Spec: dict-expand set, section 6. Module: `cli/assets/gateway/app/fstring_simplify.py` (thin module over `expr_edit.py`, `expr_rules_b.py`, `expr_fmt.py`, `const_eval.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_expr_fold_layers.py`. Engine doc: `2026-12-21-expr-fold-engine.md`.

## What it does

An f-string whose every interpolation is a pure constant becomes a plain string literal (`f'v{1+1}'` becomes `'v2'`). An f-string that still holds a non-constant placeholder is left whole, because expression positions inside f-strings are unreliable before Python 3.12. Under 40 tokens (140 chars) skipped.

## How, and the honesty note

An f-string whose every interpolation is a pure constant (conversions `!r !s !a` and a constant format spec included, evaluated with Python's `format`) becomes a plain string literal. PARTIAL folding (`f'a{1+1}{x}'`) is not implemented: before Python 3.12 the positions of expressions inside an f-string are unreliable, so an exact-span edit there cannot be proved. Such an f-string is left whole (the spec's "unresolved placeholders remain" holds trivially).

Example: `f'v{1 + 1}-{"a"!r:>5}'` becomes the plain literal `"v2-  'a'"`.

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needles keep a non-matching block to one substring test.
- Every edit is proved: re-parsed and compared with the expected tree (`verify_failed` on any mismatch), the whole block re-parsed, and a result that is not shorter is refused (`no_gain`). The output is a pure function of the text, memoized by content hash.
- Under 40 tokens (140 chars) skipped.
- The `n` presentation type and digit runs of five or more in a spec are refused.

## Kill switch and toggles

`CHEAPER_LAYER_FSTRING_SIMPLIFY` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|fstring_simplify` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; this construct is uncommon in real prompts, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered implementation first; a hand-run stub runner executed every case once). `test_expr_fold_layers.py`: a qualifying construct is rewritten and the original and the rewrite are EXECUTED with the same outcomes; a non-qualifying construct is byte-identical (with a check that the transform really ran); the token floor where the spec gives one; idempotence; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.
