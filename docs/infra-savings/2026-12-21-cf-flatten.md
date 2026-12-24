# cf_flatten: Constant if/elif chain flattening (cf_flatten)

Written 2026-12-21 by the expression-fold layer thread against `origin/dev`. Spec: intern set, section 5. Module: `cli/assets/gateway/app/cf_flatten.py` (thin module over `const_branch.py`, `const_rules.py`, `const_eval.py`, `const_scope.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_expr_fold_layers.py`. Engine doc: `2026-12-21-expr-fold-engine.md`.

## What it does

An if/elif/else chain with pure-constant conditions is flattened to what can still run: a first constant condition inlines the taken arm; otherwise every constant `elif` is decided (a false arm is deleted, a true arm becomes the else and later arms are deleted), keeping the non-constant arms untouched. Same proved machinery as if_else_simplify, which only decides from the first condition. Under 100 tokens (350 chars) skipped.

## How, and the honesty note

Reuses `const_branch.attempt` (dead-region scope check, exact-span text edit, expected-tree compare). A chain whose FIRST condition is constant is decided exactly as `if_else_simplify` does. A chain whose first condition is not constant has every constant `elif` decided: a false arm is deleted, a true arm becomes the `else:` and every later arm is deleted (their tests are never evaluated). One-line bodies of kept arms are left alone. This layer is the elif-aware superset of `if_else_simplify`; the two share the machinery, so enabling both is harmless.

Example: `if x: A / elif 0: B / elif y: C / else: D` becomes `if x: A / elif y: C / else: D`.

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needles keep a non-matching block to one substring test.
- Every edit is proved: re-parsed and compared with the expected tree (`verify_failed` on any mismatch), the whole block re-parsed, and a result that is not shorter is refused (`no_gain`). The output is a pure function of the text, memoized by content hash.
- Under 100 tokens (350 chars) skipped.
- A dropped arm that binds names or holds `yield`/`await`/`global` is refused unless invisible (`scope_effect`).

## Kill switch and toggles

`CHEAPER_LAYER_CF_FLATTEN` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|cf_flatten` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; this construct is uncommon in real prompts, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered implementation first; a hand-run stub runner executed every case once). `test_expr_fold_layers.py`: a qualifying construct is rewritten and the original and the rewrite are EXECUTED with the same outcomes; a non-qualifying construct is byte-identical (with a check that the transform really ran); the token floor where the spec gives one; idempotence; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.
