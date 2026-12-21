# boilerplate_extract: Repeated boilerplate-paragraph references

Written 2026-12-21. Spec: the owner's `fragment set, section B` (`docs/infra-savings/2026-12-21-owner-layer-specs-digest.md`).
Engine: `2026-12-21-repeat-text-engine.md`. Module: `cli/assets/gateway/app/boilerplate_extract.py`. Catalog row: `layer_catalog.py`.

## What it does

A prose paragraph of at least 40 tokens (140 chars) repeated more than twice.

Wire form: `[same paragraph as "Always answer in the..." above]`.

## Guardrails as built

- Reads only PROSE of the system and USER text of the whole request, in order: never fenced code, inline code or indented code, a `tool_result` or an assistant turn.
- The owner's skip rule (total savings under 80 tokens, 280 chars) is applied causally: a copy is replaced only once the repeats seen so far, that copy included, would save 280 chars, so adding later text never changes an earlier result (`skipped.under_total` counts the held copies). The spec's session table has no wire path.
- First copies stay byte-identical; a later copy depends only on earlier text; the output is a pure function of the ordered texts, so earlier bytes never change between turns.

## Kill switch and numbers

`CHEAPER_LAYER_BOILERPLATE_EXTRACT` = off | shadow | on (default off), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE`, and
`x-cheaper-literal` for full fidelity. Shadow records what `on` would remove. Savings are an ESTIMATE: characters removed
over 3.5, no tokenizer, no measured saving on real traffic yet; a separate category from routing savings.

## Tests and what it touches

`cli/assets/gateway/tests/test_repeat_text_layers.py` (handled case shortened and first copies byte-identical, guarded cases (code, inline code, thresholds, ambiguity) left intact, earlier output unchanged when later text is added, shadow/on/off, tool results never read). Touches only its own module, `repeat_text.py, repeat_prose.py` and one catalog
row; no routing, fingerprint, `app.py`, `router.py` or tagline edits. Session-level means all text blocks of the request
(system text, then USER text, in order; never a `tool_result` or an assistant turn). The first copy always stays in full
and a later copy depends only on earlier text, so earlier bytes never change between turns and the provider's cached
prefix stays stable.
