# template_specialize: Repeated filled-template references

Written 2026-12-21. Spec: the owner's `intern set, section B` (`docs/infra-savings/2026-12-21-owner-layer-specs-digest.md`).
Engine: `2026-12-21-repeat-text-engine.md`. Module: `cli/assets/gateway/app/template_specialize.py`. Catalog row: `layer_catalog.py`.

## What it does

A prose line of 60+ characters carrying a filled value (digit, quoted string, CamelCase name or path) that appeared in full at least twice.

Wire form: `[same as "Review the diff for file..." above]` (a head of 24 to 64 characters that no other earlier line shares).

## Guardrails as built

- Reads only PROSE of the system and USER text of the whole request, in order: never fenced code, inline code or indented code, a `tool_result` or an assistant turn.
- Only after the same filled line appeared twice; the third and later copies are replaced, only when shorter by 8+ characters. Unfilled lines are never counted.
- First copies stay byte-identical; a later copy depends only on earlier text; the output is a pure function of the ordered texts, so earlier bytes never change between turns.

## Kill switch and numbers

`CHEAPER_LAYER_TEMPLATE_SPECIALIZE` = off | shadow | on (default off), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE`, and
`x-cheaper-literal` for full fidelity. Shadow records what `on` would remove. Savings are an ESTIMATE: characters removed
over 3.5, no tokenizer, no measured saving on real traffic yet; a separate category from routing savings.

## Tests and what it touches

`cli/assets/gateway/tests/test_repeat_text_layers.py` (handled case shortened and first copies byte-identical, guarded cases (code, inline code, thresholds, ambiguity) left intact, earlier output unchanged when later text is added, shadow/on/off, tool results never read). Touches only its own module, `repeat_text.py, repeat_prose.py` and one catalog
row; no routing, fingerprint, `app.py`, `router.py` or tagline edits. Session-level means all text blocks of the request
(system text, then USER text, in order; never a `tool_result` or an assistant turn). The first copy always stays in full
and a later copy depends only on earlier text, so earlier bytes never change between turns and the provider's cached
prefix stays stable.
