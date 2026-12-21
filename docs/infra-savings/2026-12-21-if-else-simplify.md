# if_else_simplify: Constant if-else simplification (if_else_simplify)

Written 2026-12-21 by the constant-branch layer thread against `origin/dev`. Spec: if-else set, section 1. Module:
`cli/assets/gateway/app/if_else_simplify.py` (thin module over `const_branch.py`, `const_rules.py`, `const_eval.py`, `const_scope.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_const_branch_layers.py` (and `test_const_eval.py` for the evaluator). Engine doc: `2026-12-21-const-branch-engine.md`.

## What it does

An if-else whose condition is a pure constant (const_eval) keeps only the taken branch, dedented, and drops the if-else syntax and the untaken branch; a false `if` with no else is removed. Skipped for blocks under 60 tokens (210 chars), non-constant conditions and one-line bodies.

## How, and the honesty note

A pure-constant condition decides the branch at write time. `if <true>:` keeps the body and drops `else`/`elif`; `if <false>:` keeps the `else` body (or promotes the next `elif` to `if`); a false `if` with nothing else is removed (`pass` if it was the only statement).

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needle `"if "`; blocks under 210 characters are skipped (`short_block`).
- Only a PURE CONSTANT (`const_eval`: literals and arithmetic, no names, calls or attributes, never an operation that would raise) decides anything.
- Every edit is exact-span text, re-parsed, compared with the expected tree, and the whole block re-parsed; any mismatch leaves the code alone (`verify_failed`).
- A dropped branch that bound names, or held `yield`, `await`, `global`, `nonlocal`, is refused unless that is invisible (`scope_effect`, see the engine doc).
- `elif` clauses are never simplified on their own; the head `if` decides.
- One-line bodies (`if 1: x = 1`) are left alone (`inline_body`).

## Kill switch and toggles

`CHEAPER_LAYER_IF_ELSE_SIMPLIFY` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|if_else_simplify` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; real code rarely has constant conditions, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered implementation first). `test_const_branch_layers.py`: a qualifying construct is simplified and the original and rewrite are EXECUTED with the same outcomes; a non-qualifying construct is byte-identical (with a check that the transform really ran); the token floor; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.
