# fmt_simplify: Constant format folding (fmt_simplify)

Written 2026-12-21 by the expression-fold layer thread against `origin/dev`. Spec: constant-propagation set, section 6. Module: `cli/assets/gateway/app/fmt_simplify.py` (thin module over `expr_edit.py`, `expr_rules_b.py`, `expr_fmt.py`, `const_eval.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_expr_fold_layers.py`. Engine doc: `2026-12-21-expr-fold-engine.md`.

## What it does

A `.format(...)` or `%` call on a LITERAL template whose arguments are pure constants is replaced by the string it produces (Python's own formatting; attribute or index fields, `%(name)s`, `*` widths, the locale-dependent `n` type and huge widths are refused). Unresolved placeholders are never rewritten: the whole call folds or nothing does.

## How, and the honesty note

`str.format` and `%` run on a LITERAL template with arguments that `const_eval` proves constant, using Python's own formatting. Refused: attribute or index fields (`{0.real}`, `{a[0]}`), `%(name)s` mappings, `*` widths, digit runs of five or more (a huge width would allocate before any length check), the locale-dependent `n` type, templates over 512 characters, results over 4096. The whole call folds or nothing does: a template with one unresolved placeholder is left as written.

Example: `'a{}b{:>4}'.format(1, 'q')` (28 chars) becomes `'a1b   q'`.

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needles keep a non-matching block to one substring test.
- Every edit is proved: re-parsed and compared with the expected tree (`verify_failed` on any mismatch), the whole block re-parsed, and a result that is not shorter is refused (`no_gain`). The output is a pure function of the text, memoized by content hash.
- Receiver must be a str literal: `name.format(...)` could be any object's method.
- `CHEAPER_LAYER_FMT_SIMPLIFY` only; no size floor in the spec.

## Kill switch and toggles

`CHEAPER_LAYER_FMT_SIMPLIFY` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|fmt_simplify` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; this construct is uncommon in real prompts, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered implementation first; a hand-run stub runner executed every case once). `test_expr_fold_layers.py`: a qualifying construct is rewritten and the original and the rewrite are EXECUTED with the same outcomes; a non-qualifying construct is byte-identical (with a check that the transform really ran); the token floor where the spec gives one; idempotence; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.
