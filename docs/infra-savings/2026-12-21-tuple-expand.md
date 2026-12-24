# tuple_expand: Small tuple-unpacking expansion (tuple_expand)

Written 2026-12-21 by the expression-fold layer thread against `origin/dev`. Spec: tuple set, section 1. Module: `cli/assets/gateway/app/tuple_expand.py` (thin module over `expr_stmt.py`, `const_branch.py`, `const_eval.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_expr_fold_layers.py`. Engine doc: `2026-12-21-expr-fold-engine.md`.

## What it does

A tuple unpacking of up to 4 pure constants into plain names becomes `a=1;b=2;c=3` only when that is shorter (it usually is for ints and short strings, never for long values). Larger unpackings, starred targets and non-constant sources are skipped.

## How, and the honesty note

`a, b, c = 1, 2, 3` (2 to 4 plain Name targets, a tuple/list or str-literal source of the same length, every element a pure constant) becomes `a=1;b=2;c=3`, only when that is shorter. The right side is constant, so sequential assignment cannot read a name an earlier one set; targets that are attributes, subscripts or starred, mismatched counts (a runtime error) and larger unpackings are skipped. It usually shortens ints and short strings and never long values (it says so: `u, v = 'xy'` does not shrink and is skipped as `no_gain`).

Example: `a, b, c = 1, 2, 3` (18 chars) becomes `a=1;b=2;c=3` (11).

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needles keep a non-matching block to one substring test.
- Every edit is proved: re-parsed and compared with the expected tree (`verify_failed` on any mismatch), the whole block re-parsed, and a result that is not shorter is refused (`no_gain`). The output is a pure function of the text, memoized by content hash.
- Threshold 4 elements (the owner's default); larger is skipped (`larger`).
- A one-line suite (`if x: a, b = 1, 2`) stays valid because only the statement's own span changes.

## Kill switch and toggles

`CHEAPER_LAYER_TUPLE_EXPAND` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|tuple_expand` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; this construct is uncommon in real prompts, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered implementation first; a hand-run stub runner executed every case once). `test_expr_fold_layers.py`: a qualifying construct is rewritten and the original and the rewrite are EXECUTED with the same outcomes; a non-qualifying construct is byte-identical (with a check that the transform really ran); the token floor where the spec gives one; idempotence; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.
