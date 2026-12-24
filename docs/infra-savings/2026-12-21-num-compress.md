# num_compress: Numeric literal compression (num_compress)

Written 2026-12-21 by the expression-fold layer thread against `origin/dev`. Spec: intern set, section 3. Module: `cli/assets/gateway/app/num_compress.py` (thin module over `expr_edit.py`, `expr_rules_a.py`, `const_eval.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_expr_fold_layers.py`. Engine doc: `2026-12-21-expr-fold-engine.md`.

## What it does

An int or float literal is rewritten as the shortest text of the identical value AND type: ints choose decimal or hex, floats plain, `.5`, `5.` or scientific (`1000000.0` becomes `1e6`, `0.0001` becomes `1e-4`). Strings are never touched; a line marked `# exact`/`# keep` is left alone. Ints rarely shrink (no exact shorter form below 2**64).

## How, and the honesty note

Each int or float literal gets candidate spellings: ints decimal and hex, floats plain, `.5`, `5.`, `15e5` and `1.5e6` forms. A spelling is allowed only when `ast.literal_eval` returns the same TYPE and repr; the shortest strictly shorter one wins. Strings are Constants of another type and are never touched. Ints rarely shrink (hex wins only above about 2**64), so floats carry the layer.

Example: `1000000.0` becomes `1e6`, `0.0001` becomes `1e-4`, `0.5` becomes `.5`, `0xFF` becomes `255`.

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needles keep a non-matching block to one substring test.
- Every edit is proved: re-parsed and compared with the expected tree (`verify_failed` on any mismatch), the whole block re-parsed, and a result that is not shorter is refused (`no_gain`). The output is a pure function of the text, memoized by content hash.
- A line marked `# exact` or `# keep` is left alone.
- No size floor in the spec; the engine requires a strictly shorter spelling.

## Kill switch and toggles

`CHEAPER_LAYER_NUM_COMPRESS` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|num_compress` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; this construct is uncommon in real prompts, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered implementation first; a hand-run stub runner executed every case once). `test_expr_fold_layers.py`: a qualifying construct is rewritten and the original and the rewrite are EXECUTED with the same outcomes; a non-qualifying construct is byte-identical (with a check that the transform really ran); the token floor where the spec gives one; idempotence; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.
