# const_fraction_simp: Constant Fraction reduction (const_fraction_simp)

Written 2026-12-21 by the batch-4 constants thread against `origin/dev`. Spec: owner's "Cheaper 3" paste, batch 4, family CONSTANTS
(`2026-12-21-batch4-constants.md`). Module: `cli/assets/gateway/app/const_fraction_simp.py` (a thin module over `ctor_fold.py` and `code_layer.py`).
Tests: `cli/assets/gateway/tests/test_b4_constants.py`. Family doc: `2026-12-21-batch4-constants-family.md`.

## What it does

`Fraction(6, 4)` becomes `Fraction(3,2)` and `Fraction(4, 2)` becomes `Fraction(2)`: lowest terms with a positive denominator. Under 15 tokens (53 chars) skipped.

## How, and the honesty note

`Fraction` must be imported once from `fractions`; only a REDUCTION is rewritten (a Fraction already in lowest terms has the same repr and is left alone); a zero denominator raises and is left alone.

## Guardrails, as built

- Python-tagged fences only, system and user text only (never a tool_result or an assistant turn); `x-cheaper-literal` skips a request.
  Needles ('Fraction(',); blocks under 53 characters are skipped (`short_block`).
- The called name must be proven (an unrebound builtin, or a stdlib class imported once at module level); the edit is an exact-span text edit proved against the expected tree; where the expression is closed over literals and proven names, an ORACLE evaluates old and new and they must agree in type, value and repr.
- A `# keep` comment on any line of the construct leaves it alone. Every edit is re-parsed and the whole block re-parsed; any mismatch,
  fault, oversize block or growth leaves the code alone. Pure and memoized: the same block gives the same output every turn.
- Honest note: The saving is a few characters per call; real traffic rarely has an unreduced constant Fraction.

## Kill switch and toggles

`CHEAPER_LAYER_CONST_FRACTION_SIMP` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the header
`x-cheaper-layers-off: all|const_fraction_simp` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the
web admin page list it from one catalog row (`rows_b4_constants.py`, loaded by `layer_catalog.py`). Shadow records what `on` would
have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5`, basis `chars_over_3.5_no_tokenizer`, an estimate booked as tokens avoided and
kept apart from routing savings. No prompt text is recorded. The saving is a few characters per call; real traffic rarely has an unreduced constant Fraction. No measured ceiling on real traffic exists yet; real code rarely
has these constants, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered every layer implemented first). `test_b4_constants.py`: an ORACLE (original and rewrite are both executed and compared by value, type and repr); the guarded cases are byte-identical (with a check that the transform really ran); the token floor; `# keep`; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`rows_b4_constants.py` (one row); `layer_kit.LAYERS` and `features.FEATURES` are generated from the catalog. Nothing in routing,
fingerprints or effort.
