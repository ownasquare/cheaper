# dict_expand: Small dict-comprehension expansion (dict_expand)

Written 2026-12-21 by the expression-fold layer thread against `origin/dev`. Spec: dict-expand set, section 1. Module: `cli/assets/gateway/app/dict_expand.py` (thin module over `expr_edit.py`, `expr_expand.py`, `const_eval.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_expr_fold_layers.py`. Engine doc: `2026-12-21-expr-fold-engine.md`.

## What it does

A dict comprehension over a small constant source (5 items or fewer) whose key and value are pure constants is replaced by the dict literal it builds (duplicate keys resolved as Python does), only when shorter.

## How, and the honesty note

A dict comprehension over a small constant source (5 items or fewer) with pure-constant key and value is evaluated with a real dict (so duplicate and equal-hash keys resolve exactly as Python resolves them) and replaced by the literal in insertion order, only when shorter.

Example: `{i: i * i for i in range(4)}` (28 chars) becomes `{0: 0, 1: 1, 2: 4, 3: 9}` (24).

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needles keep a non-matching block to one substring test.
- Every edit is proved: re-parsed and compared with the expected tree (`verify_failed` on any mismatch), the whole block re-parsed, and a result that is not shorter is refused (`no_gain`). The output is a pure function of the text, memoized by content hash.
- Threshold 5 items.
- `{c: 1 for c in 'abca'}` does not shrink and is left alone.

## Kill switch and toggles

`CHEAPER_LAYER_DICT_EXPAND` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|dict_expand` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; this construct is uncommon in real prompts, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered implementation first; a hand-run stub runner executed every case once). `test_expr_fold_layers.py`: a qualifying construct is rewritten and the original and the rewrite are EXECUTED with the same outcomes; a non-qualifying construct is byte-identical (with a check that the transform really ran); the token floor where the spec gives one; idempotence; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.
