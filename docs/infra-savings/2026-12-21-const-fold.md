# const_fold: Constant folding (const_fold)

Written 2026-12-21 by the expression-fold layer thread against `origin/dev`. Spec: import-prune set, section 4. Module: `cli/assets/gateway/app/const_fold.py` (thin module over `expr_edit.py`, `expr_rules_a.py`, `const_eval.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_expr_fold_layers.py`. Engine doc: `2026-12-21-expr-fold-engine.md`.

## What it does

A pure-constant arithmetic, string, comparison, boolean or conditional expression (const_eval: literals only, nothing that could raise) is replaced by the literal Python itself computes, only when the text is shorter. `2 ** 10 + 1` becomes `1025`; `x + 1 * 2` becomes `x + 2`. Expressions on a line marked `# keep`/`# exact`/`# symbolic`, inside f-strings, or holding a comment are left alone.

## How, and the honesty note

Every `+ - * / // % ** << >> | & ^`, unary, comparison, `and`/`or`/`not` and conditional expression is evaluated by `const_eval` (literals only: no names, calls, attributes or anything that would raise, `1 / 0` is never folded). The value is written with `repr` and accepted only when `ast.literal_eval` returns the same type and repr, and the text is shorter. The largest constant expression wins (`2 ** 10 * 3` becomes `3072`), nested ones fold in later passes.

Example: `x + 2 ** 10 * 3` (15 chars of expression) becomes `x + 3072`. Strings rarely shrink (`'ab' * 3` is the same length as `'ababab'`), so the layer mostly fires on numbers and on boolean/compare constants.

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needles keep a non-matching block to one substring test.
- Every edit is proved: re-parsed and compared with the expected tree (`verify_failed` on any mismatch), the whole block re-parsed, and a result that is not shorter is refused (`no_gain`). The output is a pure function of the text, memoized by content hash.
- Inside an f-string, on a line marked `# keep|exact|symbolic|explicit|literal`, or over a span holding a comment: left alone.
- Floats fold only when the repr round-trips and is shorter; `nan`/`inf` never.

## Kill switch and toggles

`CHEAPER_LAYER_CONST_FOLD` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|const_fold` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; this construct is uncommon in real prompts, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered implementation first; a hand-run stub runner executed every case once). `test_expr_fold_layers.py`: a qualifying construct is rewritten and the original and the rewrite are EXECUTED with the same outcomes; a non-qualifying construct is byte-identical (with a check that the transform really ran); the token floor where the spec gives one; idempotence; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.
