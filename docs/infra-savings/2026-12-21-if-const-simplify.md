# if_const_simplify: Constant if simplification (if_const_simplify)

Written 2026-12-21 by the batch-4 constants thread against `origin/dev`. Spec: owner's "Cheaper 3" paste, batch 4, family CONSTANTS
(`2026-12-21-batch4-constants.md`). Module: `cli/assets/gateway/app/if_const_simplify.py` (a thin module over `const_flow.py`, `const_branch.py` and `code_layer.py`).
Tests: `cli/assets/gateway/tests/test_b4_constants.py`. Family doc: `2026-12-21-batch4-constants-family.md`.

## What it does

A constant `if` with no else and no elif keeps its body when the test is true and disappears when it is false. Under 50 tokens (175 chars) skipped.

## How, and the honesty note

Uses the same decision and proof as if_else_simplify but only for the bare `if`; with both layers on, the second finds nothing left to do.

Overlaps if_else_simplify on the bare `if` form by design; it is the narrower, lower-floor sibling.

## Guardrails, as built

- Python-tagged fences only, system and user text only (never a tool_result or an assistant turn); `x-cheaper-literal` skips a request.
  Needles ('if ',); blocks under 175 characters are skipped (`short_block`).
- Only a PURE CONSTANT (`const_eval`) decides anything; every edit is exact-span text compared with the expected tree (`const_branch.attempt`); a dropped branch that bound names or held yield/await/global/nonlocal is refused unless invisible (`scope_effect`).
- A `# keep` comment on any line of the construct leaves it alone. Every edit is re-parsed and the whole block re-parsed; any mismatch,
  fault, oversize block or growth leaves the code alone. Pure and memoized: the same block gives the same output every turn.

## Kill switch and toggles

`CHEAPER_LAYER_IF_CONST_SIMPLIFY` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the header
`x-cheaper-layers-off: all|if_const_simplify` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the
web admin page list it from one catalog row (`rows_b4_constants.py`, loaded by `layer_catalog.py`). Shadow records what `on` would
have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5`, basis `chars_over_3.5_no_tokenizer`, an estimate booked as tokens avoided and
kept apart from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; real code rarely
has these constants, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered every layer implemented first). `test_b4_constants.py`: an ORACLE (original and rewrite are both executed and compared by value, type and repr); the guarded cases are byte-identical (with a check that the transform really ran); the token floor; `# keep`; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`rows_b4_constants.py` (one row); `layer_kit.LAYERS` and `features.FEATURES` are generated from the catalog. Nothing in routing,
fingerprints or effort.
