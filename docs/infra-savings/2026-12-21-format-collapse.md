# format_collapse: Format chain collapsing (format_collapse)

Written 2026-12-21 by the expression-fold layer thread against `origin/dev`. Spec: format set, section 1. Module: `cli/assets/gateway/app/format_collapse.py` (thin module over `expr_edit.py`, `expr_rules_b.py`, `expr_fmt.py`, `const_eval.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_expr_fold_layers.py`. Engine doc: `2026-12-21-expr-fold-engine.md`.

## What it does

A chain of three or more `.format(...)` or `%` links over a literal template with pure-constant arguments is folded to one string literal (the all-literal tier only: a chain over a variable is left alone). Chains under three are skipped.

## How, and the honesty note

The tier-L form of the spec: a chain of THREE or more `.format(...)` or `%` links whose innermost receiver is a str literal and whose every argument is a pure constant is evaluated link by link with `expr_fmt` and replaced by one literal. Chains under three are skipped. A chain over a variable has no sound shorter form, so only the all-literal tier exists.

Example: `'{}-{}'.format('{}', '{}').format(1, 2).format(3)` becomes `'1-2'`.

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needles keep a non-matching block to one substring test.
- Every edit is proved: re-parsed and compared with the expected tree (`verify_failed` on any mismatch), the whole block re-parsed, and a result that is not shorter is refused (`no_gain`). The output is a pure function of the text, memoized by content hash.
- `fmt_simplify` folds single links; this layer exists for the three-link chain and works with fmt_simplify off.

## Kill switch and toggles

`CHEAPER_LAYER_FORMAT_COLLAPSE` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|format_collapse` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; this construct is uncommon in real prompts, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered implementation first; a hand-run stub runner executed every case once). `test_expr_fold_layers.py`: a qualifying construct is rewritten and the original and the rewrite are EXECUTED with the same outcomes; a non-qualifying construct is byte-identical (with a check that the transform really ran); the token floor where the spec gives one; idempotence; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.
