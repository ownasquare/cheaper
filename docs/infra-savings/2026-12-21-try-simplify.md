# try_simplify: Constant try-except simplification (try_simplify)

Written 2026-12-21 by the constant-branch layer thread against `origin/dev`. Spec: try-except set, section 1. Module:
`cli/assets/gateway/app/try_simplify.py` (thin module over `const_branch.py`, `const_rules.py`, `const_eval.py`, `const_scope.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_const_branch_layers.py` (and `test_const_eval.py` for the evaluator). Engine doc: `2026-12-21-const-branch-engine.md`.

## What it does

A try-except whose body is only pass, constant expressions and constant-to-name assignments (so it cannot raise) keeps the body and drops the try/except; any call, attribute, subscript, name read, division, else or finally leaves the block alone. Under 60 tokens (210 chars) skipped.

## How, and the honesty note

A try-except whose body is only `pass`, constant expression statements and assignments of constants to plain names cannot raise, so no handler can run: the body is kept, the try and handlers are removed. Handler types are never evaluated when nothing is raised, so any Name/Attribute/tuple type is accepted.

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needle `"try"`; blocks under 210 characters are skipped (`short_block`).
- Only a PURE CONSTANT (`const_eval`: literals and arithmetic, no names, calls or attributes, never an operation that would raise) decides anything.
- Every edit is exact-span text, re-parsed, compared with the expected tree, and the whole block re-parsed; any mismatch leaves the code alone (`verify_failed`).
- A dropped branch that bound names, or held `yield`, `await`, `global`, `nonlocal`, is refused unless that is invisible (`scope_effect`, see the engine doc).
- Any call, attribute, subscript, name read, division, `else` or `finally` leaves the block alone (`may_raise`, `has_else_finally`).
- Asynchronous exceptions (KeyboardInterrupt) can in principle arrive anywhere; this is the same assumption every dead-code pass makes.

## Kill switch and toggles

`CHEAPER_LAYER_TRY_SIMPLIFY` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|try_simplify` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; real code rarely has constant conditions, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered implementation first). `test_const_branch_layers.py`: a qualifying construct is simplified and the original and rewrite are EXECUTED with the same outcomes; a non-qualifying construct is byte-identical (with a check that the transform really ran); the token floor; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.
