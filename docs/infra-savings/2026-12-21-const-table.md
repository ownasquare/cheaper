# const_table: Repeated constant-table references

Written 2026-12-21. Spec: the owner's `dict-norm set, section B` (`docs/infra-savings/2026-12-21-owner-layer-specs-digest.md`).
Engine: `2026-12-21-repeat-pydetect-engine.md`. Module: `cli/assets/gateway/app/const_table.py`. Catalog row: `layer_catalog.py`.

## What it does

A literal dict, list, tuple or set whose every leaf is a constant (24+ chars of source), or a long string constant (30+ chars, never a docstring or an f-string part), repeated across the python blocks of one request.

Wire form: `TABLE_9 = ...  # same value as TABLE_0 above`.

## Guardrails as built

- Counted over the python-fenced blocks of the WHOLE request (system text, then USER text, in order), never a `tool_result`, an assistant turn or a thinking block. from the fourth occurrence on.
- A later copy is replaced only by a form the model can resolve from text it still sees in the same request: a back-reference naming the first occurrence (spec's local cache has no wire path).
- A reference must name ONE earlier thing: a pattern whose first-occurrence label is shared with a different pattern is never rewritten (UniqueRepeatLayer).
- The result must parse, be shorter (`skipped.no_gain` otherwise), and the line must end in nothing but a comment (`skipped.eol`).
- Threshold: the owner's FOUR occurrences; only the maximal container is read (a table inside a bigger literal is not a candidate).
- A copy whose end of line is not blank or a comment is left alone.
- Pure and prefix-stable: the output is a pure function of the ordered blocks; the first copies are never touched.

## Kill switch and numbers

`CHEAPER_LAYER_CONST_TABLE` = off | shadow | on (default off), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE`, and
`x-cheaper-literal` for full fidelity. Shadow records what `on` would remove. Savings are an ESTIMATE: characters removed
over 3.5, no tokenizer, no measured saving on real traffic yet; a separate category from routing savings.

## Tests and what it touches

`cli/assets/gateway/tests/test_repeat_text_layers.py` (shortened after the threshold, exactly the threshold and unique patterns in full, first copies identical, pure and prefix-stable, shadow/on/off, tool results never read). Touches only its own module, `repeat_pydetect.py` and one catalog
row; no routing, fingerprint, `app.py`, `router.py` or tagline edits. Session-level means all text blocks of the request
(system text, then USER text, in order; never a `tool_result` or an assistant turn). The first copy always stays in full
and a later copy depends only on earlier text, so earlier bytes never change between turns and the provider's cached
prefix stays stable.
