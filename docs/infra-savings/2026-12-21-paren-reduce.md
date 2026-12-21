# paren_reduce: Redundant parenthesis removal (paren_reduce)

Written 2026-12-21 by the expression-fold layer thread against `origin/dev`. Spec: array-trunc set, section 6. Module: `cli/assets/gateway/app/paren_reduce.py` (thin module over its own `tokenize` pass and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_expr_fold_layers.py`. Engine doc: `2026-12-21-expr-fold-engine.md`.

## What it does

A grouping pair of parentheses is removed only when the re-parsed text has an `ast.dump` identical to the original block, so `x = (a * b) + c` loses it and `(a + b) * c` keeps it. Calls, subscripts and def parentheses are never candidates; a pair holding a comment or on a line marked `# keep`/`# explicit` stays. Under 60 tokens (210 chars) skipped.

## How, and the honesty note

Candidates are grouping `(` found with `tokenize` (the previous token is not a name, number, string or closing bracket, so calls, subscripts and `def f(...)` are never candidates). All candidates are removed at once and the text is re-parsed; its `ast.dump` must equal the original block's, else the set is bisected (at most 64 re-parses). Identical tree means identical program, which is a stronger proof than a precedence table.

Example: `x = (a * b) + c` becomes `x = a * b + c`; `return (x + 1) * 2` is unchanged; `return not(x)` becomes `return not x` (a space is kept where two words would glue).

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needles keep a non-matching block to one substring test.
- Every edit is proved: re-parsed and compared with the expected tree (`verify_failed` on any mismatch), the whole block re-parsed, and a result that is not shorter is refused (`no_gain`). The output is a pure function of the text, memoized by content hash.
- Under 60 tokens (210 chars) skipped.
- A pair holding a comment, or on a line marked `# keep|exact|symbolic|explicit|literal`, stays (the spec's "marked as needing explicit parentheses").
- A pair that would need a space on both sides saves nothing and is skipped.

## Kill switch and toggles

`CHEAPER_LAYER_PAREN_REDUCE` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|paren_reduce` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; this construct is uncommon in real prompts, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered implementation first; a hand-run stub runner executed every case once). `test_expr_fold_layers.py`: a qualifying construct is rewritten and the original and the rewrite are EXECUTED with the same outcomes; a non-qualifying construct is byte-identical (with a check that the transform really ran); the token floor where the spec gives one; idempotence; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.
