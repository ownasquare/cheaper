# range_unroll: Constant range bound unrolling, up to 5 (range_unroll)

Written 2026-12-21 by the batch-4 constants thread against `origin/dev`. Spec: owner's "Cheaper 3" paste, batch 4, family CONSTANTS
(`2026-12-21-batch4-constants.md`). Module: `cli/assets/gateway/app/range_unroll.py` (a thin module over `const_flow.py` and `loop_unroll.py` and `code_layer.py`).
Tests: `cli/assets/gateway/tests/test_b4_constants.py`. Family doc: `2026-12-21-batch4-constants-family.md`.

## What it does

`for i in range(<int literals>)` of at most 5 iterations is replaced by its body repeated once per value, only when shorter. Under 30 tokens (105 chars) skipped.

## How, and the honesty note

Same engine and guardrails as for_range_simplify (loop_unroll with a range-only filter).

## Guardrails, as built

- Python-tagged fences only, system and user text only (never a tool_result or an assistant turn); `x-cheaper-literal` skips a request.
  Needles ('range(',); blocks under 105 characters are skipped (`short_block`).
- `loop_unroll`'s soundness rules apply, and an edit is kept only when the estimate is shorter.
- A `# keep` comment on any line of the construct leaves it alone. Every edit is re-parsed and the whole block re-parsed; any mismatch,
  fault, oversize block or growth leaves the code alone. Pure and memoized: the same block gives the same output every turn.
- Honest note: Same as for_range_simplify: most loops would grow and are left alone.

## Kill switch and toggles

`CHEAPER_LAYER_RANGE_UNROLL` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the header
`x-cheaper-layers-off: all|range_unroll` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the
web admin page list it from one catalog row (`rows_b4_constants.py`, loaded by `layer_catalog.py`). Shadow records what `on` would
have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5`, basis `chars_over_3.5_no_tokenizer`, an estimate booked as tokens avoided and
kept apart from routing savings. No prompt text is recorded. Same as for_range_simplify: most loops would grow and are left alone. No measured ceiling on real traffic exists yet; real code rarely
has these constants, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered every layer implemented first). `test_b4_constants.py`: an ORACLE (original and rewrite are both executed and compared by value, type and repr); the guarded cases are byte-identical (with a check that the transform really ran); the token floor; `# keep`; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`rows_b4_constants.py` (one row); `layer_kit.LAYERS` and `features.FEATURES` are generated from the catalog. Nothing in routing,
fingerprints or effort.
