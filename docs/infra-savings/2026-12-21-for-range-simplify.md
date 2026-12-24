# for_range_simplify: Constant range loop unrolling, up to 6 (for_range_simplify)

Written 2026-12-21 by the batch-4 constants thread against `origin/dev`. Spec: owner's "Cheaper 3" paste, batch 4, family CONSTANTS
(`2026-12-21-batch4-constants.md`). Module: `cli/assets/gateway/app/for_range_simplify.py` (a thin module over `const_flow.py` and `loop_unroll.py` and `code_layer.py`).
Tests: `cli/assets/gateway/tests/test_b4_constants.py`. Family doc: `2026-12-21-batch4-constants-family.md`.

## What it does

`for i in range(<int literals>)` of at most 6 iterations is replaced by its body repeated once per value, only when the result is shorter. The spec gives no floor; 50 tokens (175 chars) chosen.

## How, and the honesty note

Delegates to loop_unroll's engine with a range-only filter: no break/continue/return/yield/await/call/nested loop/else in the body, the loop variable not used elsewhere, `range` not rebound, every edit re-parsed and compared with the expected tree.

range_unroll is the 5-iteration sibling; with both on the larger bound wins for 5 and 6.

## Guardrails, as built

- Python-tagged fences only, system and user text only (never a tool_result or an assistant turn); `x-cheaper-literal` skips a request.
  Needles ('range(',); blocks under 175 characters are skipped (`short_block`).
- `loop_unroll`'s soundness rules apply, and an edit is kept only when the estimate is shorter.
- A `# keep` comment on any line of the construct leaves it alone. Every edit is re-parsed and the whole block re-parsed; any mismatch,
  fault, oversize block or growth leaves the code alone. Pure and memoized: the same block gives the same output every turn.
- Honest note: Unrolling copies the body, so most loops would GROW; only the loops whose estimate shrinks are rewritten, and bodies with a call are never unrolled.

## Kill switch and toggles

`CHEAPER_LAYER_FOR_RANGE_SIMPLIFY` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the header
`x-cheaper-layers-off: all|for_range_simplify` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the
web admin page list it from one catalog row (`rows_b4_constants.py`, loaded by `layer_catalog.py`). Shadow records what `on` would
have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5`, basis `chars_over_3.5_no_tokenizer`, an estimate booked as tokens avoided and
kept apart from routing savings. No prompt text is recorded. Unrolling copies the body, so most loops would GROW; only the loops whose estimate shrinks are rewritten, and bodies with a call are never unrolled. No measured ceiling on real traffic exists yet; real code rarely
has these constants, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered every layer implemented first). `test_b4_constants.py`: an ORACLE (original and rewrite are both executed and compared by value, type and repr); the guarded cases are byte-identical (with a check that the transform really ran); the token floor; `# keep`; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`rows_b4_constants.py` (one row); `layer_kit.LAYERS` and `features.FEATURES` are generated from the catalog. Nothing in routing,
fingerprints or effort.
