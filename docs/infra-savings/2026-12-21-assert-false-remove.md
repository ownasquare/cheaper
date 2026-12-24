# assert_false_remove: Constant assert audit, measure only (assert_false_remove)

Written 2026-12-21 by the batch-4 constants thread against `origin/dev`. Spec: owner's "Cheaper 3" paste, batch 4, family CONSTANTS
(`2026-12-21-batch4-constants.md`). Module: `cli/assets/gateway/app/assert_false_remove.py` (a thin module over `const_flow.py`, `const_branch.py` and `code_layer.py`).
Tests: `cli/assets/gateway/tests/test_b4_constants.py`. Family doc: `2026-12-21-batch4-constants-family.md`.

## What it does

MEASURE ONLY. `assert False` raises AssertionError, so it is NOT dead code and no rewrite keeps the program's meaning; the layer rewrites nothing and counts constant-false asserts (`measured_assert_false`) and constant-true asserts (`measured_assert_true`) in the event detail. Under 50 tokens (175 chars) skipped.

## How, and the honesty note

There is no sound shorter rewrite, so `on` is identical to `shadow` and avoids no tokens. It exists so the ceiling is read from counts.

Spec says ship measure-only; the spec gives no floor, 50 tokens (175 chars) chosen.

## Guardrails, as built

- Python-tagged fences only, system and user text only (never a tool_result or an assistant turn); `x-cheaper-literal` skips a request.
  Needles ('assert',); blocks under 175 characters are skipped (`short_block`).
- There is nothing to prove: nothing is rewritten.
- A `# keep` comment on any line of the construct leaves it alone. Every edit is re-parsed and the whole block re-parsed; any mismatch,
  fault, oversize block or growth leaves the code alone. Pure and memoized: the same block gives the same output every turn.
- Honest note: Zero tokens avoided by construction.

## Kill switch and toggles

`CHEAPER_LAYER_ASSERT_FALSE_REMOVE` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the header
`x-cheaper-layers-off: all|assert_false_remove` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the
web admin page list it from one catalog row (`rows_b4_constants.py`, loaded by `layer_catalog.py`). Shadow records what `on` would
have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5`, basis `chars_over_3.5_no_tokenizer`, an estimate booked as tokens avoided and
kept apart from routing savings. No prompt text is recorded. Zero tokens avoided by construction. No measured ceiling on real traffic exists yet; real code rarely
has these constants, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered every layer implemented first). `test_b4_constants.py`: a measure-only test (the text is byte-identical, the counts are in `skipped`, and `on` equals `shadow`); shadow/on/off through `pre_forward`.

## What else it touches

`rows_b4_constants.py` (one row); `layer_kit.LAYERS` and `features.FEATURES` are generated from the catalog. Nothing in routing,
fingerprints or effort.
