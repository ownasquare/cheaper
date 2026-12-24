# concat_collapse: String concatenation collapsing (concat_collapse)

Written 2026-12-21 by the expression-fold layer thread against `origin/dev`. Spec: concat set, section 1. Module: `cli/assets/gateway/app/concat_collapse.py` (thin module over `expr_edit.py`, `expr_rules_c.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_expr_fold_layers.py`. Engine doc: `2026-12-21-expr-fold-engine.md`.

## What it does

Adjacent str literals in a `+` chain of three or more are merged into one literal, but only when everything to their left is provably a str (a str literal, an f-string, or a name bound exactly once to a str literal): `"a" + "b" + x` and `s + "a" + "b"` fold, `x + "a" + "b"` for an unknown x does not (its __add__ may differ).

## How, and the honesty note

`a + b + c` is `(a + b) + c`. Two adjacent str literals merge only when everything to their left is provably a str: a str literal, an f-string, or a name bound exactly once in the block by `name = <str literal>`. `x + 'a' + 'b'` for an unknown `x` is NOT rewritten (the spec's own example): `x.__add__` or `'a'.__radd__` may return anything, so `x + 'ab'` is a different program. The new chain is checked structurally (its flattened operands must be exactly the intended ones) and by re-parse.

Example: `'a' + 'b' + x` becomes `'ab' + x`; `s = 'q'` then `s + 'a' + 'b'` becomes `s + 'ab'`.

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needles keep a non-matching block to one substring test.
- Every edit is proved: re-parsed and compared with the expected tree (`verify_failed` on any mismatch), the whole block re-parsed, and a result that is not shorter is refused (`no_gain`). The output is a pure function of the text, memoized by content hash.
- Chains under three operands are skipped.

## Kill switch and toggles

`CHEAPER_LAYER_CONCAT_COLLAPSE` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|concat_collapse` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; this construct is uncommon in real prompts, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered implementation first; a hand-run stub runner executed every case once). `test_expr_fold_layers.py`: a qualifying construct is rewritten and the original and the rewrite are EXECUTED with the same outcomes; a non-qualifying construct is byte-identical (with a check that the transform really ran); the token floor where the spec gives one; idempotence; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.
