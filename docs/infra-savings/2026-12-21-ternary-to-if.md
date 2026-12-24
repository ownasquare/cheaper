# ternary_to_if: Ternary to if-else rewriting (ternary_to_if)

Written 2026-12-21 by the constant-branch layer thread against `origin/dev`. Spec: ternary-to-if set, section 1. Module:
`cli/assets/gateway/app/ternary_to_if.py` (thin module over `const_branch.py`, `const_rules.py`, `const_eval.py`, `const_scope.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_const_branch_layers.py` (and `test_const_eval.py` for the evaluator). Engine doc: `2026-12-21-const-branch-engine.md`.

## What it does

`name = a if c else b` and `return a if c else b` become an if/elif/else statement only when that text is shorter. It practically never is, so in practice this layer counts `not_shorter` candidates and rewrites nothing. Under 40 tokens (140 chars) skipped.

## How, and the honesty note

`name = a if c else b` and `return a if c else b` (chains become `elif`) are rewritten as an if statement only when the new text is shorter. It never is in practice (the target is repeated and a block needs indentation), so the layer's useful output is the `not_shorter` count in the event detail. The rewrite itself is proved correct by tests that force the length guard off (`make_ternary_to_if_rule(require_shorter=False)`). Statements with a `#` are skipped (`comment`).

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needle `" if "`; blocks under 140 characters are skipped (`short_block`).
- Only a PURE CONSTANT (`const_eval`: literals and arithmetic, no names, calls or attributes, never an operation that would raise) decides anything.
- Every edit is exact-span text, re-parsed, compared with the expected tree, and the whole block re-parsed; any mismatch leaves the code alone (`verify_failed`).
- A dropped branch that bound names, or held `yield`, `await`, `global`, `nonlocal`, is refused unless that is invisible (`scope_effect`, see the engine doc).
- A constant condition belongs to ternary_flat.

## Kill switch and toggles

`CHEAPER_LAYER_TERNARY_TO_IF` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|ternary_to_if` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; real code rarely has constant conditions, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered implementation first). `test_const_branch_layers.py`: a qualifying construct is simplified and the original and rewrite are EXECUTED with the same outcomes; a non-qualifying construct is byte-identical (with a check that the transform really ran); the token floor; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.
