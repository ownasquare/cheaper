# gen_expand: Small generator expansion (gen_expand)

Written 2026-12-21 by the expression-fold layer thread against `origin/dev`. Spec: gen set, section 1. Module: `cli/assets/gateway/app/gen_expand.py` (thin module over `expr_edit.py`, `expr_expand.py`, `const_eval.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_expr_fold_layers.py`. Engine doc: `2026-12-21-expr-fold-engine.md`.

## What it does

A generator expression over a small constant source (5 elements or fewer), as the sole argument of sum/min/max/any/all/sorted/list/tuple/set/frozenset (builtin) or a str literal's join, is replaced by the list literal it would yield, only when shorter. A free-standing generator is never replaced (it is lazy and one-shot).

## How, and the honesty note

A generator over a small constant source (5 elements or fewer: a tuple, list, str or builtin `range`) whose element expression and filters are pure constants is evaluated and replaced by the list literal it would yield, ONLY when it is the sole argument of a consumer that reads it once, in order: `sum min max any all sorted list tuple set frozenset` (the name must be the builtin: nothing in the block binds it) or `'sep'.join(...)` on a str literal. A free-standing generator is lazy and one-shot, so replacing it would change its type and is never done. Growth is refused by the engine.

Example: `sum(i * 2 for i in range(5))` becomes `sum([0, 2, 4, 6, 8])`.

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needles keep a non-matching block to one substring test.
- Every edit is proved: re-parsed and compared with the expected tree (`verify_failed` on any mismatch), the whole block re-parsed, and a result that is not shorter is refused (`no_gain`). The output is a pure function of the text, memoized by content hash.
- Threshold 5 elements.

## Kill switch and toggles

`CHEAPER_LAYER_GEN_EXPAND` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|gen_expand` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; this construct is uncommon in real prompts, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered implementation first; a hand-run stub runner executed every case once). `test_expr_fold_layers.py`: a qualifying construct is rewritten and the original and the rewrite are EXECUTED with the same outcomes; a non-qualifying construct is byte-identical (with a check that the transform really ran); the token floor where the spec gives one; idempotence; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.
