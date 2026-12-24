# list_expand: Small list-comprehension expansion (list_expand)

Written 2026-12-21 by the expression-fold layer thread against `origin/dev`. Spec: list-expand set, section 1. Module: `cli/assets/gateway/app/list_expand.py` (thin module over `expr_edit.py`, `expr_expand.py`, `const_eval.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_expr_fold_layers.py`. Engine doc: `2026-12-21-expr-fold-engine.md`.

## What it does

A list comprehension over a small constant iterable (6 elements or fewer: a tuple, list, str or builtin range) whose element expression and filters are pure constants is replaced by the list literal it builds, only when that is shorter. A comprehension of a call such as `str(x)` never qualifies.

## How, and the honesty note

A list comprehension with one `for` over a small constant source (6 elements or fewer) whose element expression and `if` filters are pure constants of the loop variable is evaluated element by element and replaced by the list literal, only when that text is shorter. A comprehension of a call (`str(i)`) never qualifies. It is shorter more often than not for arithmetic elements and never for long ones, and the engine refuses growth.

Example: `[i * i + 1 for i in range(4)]` becomes `[1, 2, 5, 10]`.

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needles keep a non-matching block to one substring test.
- Every edit is proved: re-parsed and compared with the expected tree (`verify_failed` on any mismatch), the whole block re-parsed, and a result that is not shorter is refused (`no_gain`). The output is a pure function of the text, memoized by content hash.
- Threshold 6 elements.
- `range` must be the builtin. After `from x import *` it is not known to be, so nothing that relies on it is expanded
  (`expr_util.is_builtin`, 2026-12-24; tests in `test_engine_rewrite_holes.py`; also covers `dict_expand`).

## Kill switch and toggles

`CHEAPER_LAYER_LIST_EXPAND` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|list_expand` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; this construct is uncommon in real prompts, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered implementation first; a hand-run stub runner executed every case once). `test_expr_fold_layers.py`: a qualifying construct is rewritten and the original and the rewrite are EXECUTED with the same outcomes; a non-qualifying construct is byte-identical (with a check that the transform really ran); the token floor where the spec gives one; idempotence; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.
