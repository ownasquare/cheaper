# assert_extract: Repeated assertion measurement

Written 2026-12-21. Spec: the owner's `dict-expand 2` set, section B (`docs/infra-savings/2026-12-21-owner-layer-specs-digest.md`).
Engine: `2026-12-21-repeat-hoist-engine.md`. Module: `cli/assets/gateway/app/assert_extract.py`. Catalog row: `layer_catalog.py`.

## What it does

MEASURE ONLY. A repeated `assert` carries its meaning where it stands, so no wire form is sound and nothing is rewritten; repeats past the third are counted.

MEASURE ONLY: no sound wire form exists (an assert is a check that happens where it stands), so nothing is rewritten. Repeats beyond the threshold are counted in the event detail (`skipped.measured_repeat`).

## Guardrails as built

- Counted over the python-fenced blocks of the WHOLE request (system text, then USER text, in order), never a
  `tool_result`, an assistant turn or a thinking block. The first 3 occurrences stay byte-identical; only never rewritten.
- A later copy is replaced only by a form the model can resolve from text it still sees in the same request (the
  spec's local cache has no wire path). The result must parse, be shorter, and the line must end in nothing but a comment.
- The pattern key is `ast.dump` with the class name and the receiver masked, so equal definitions on different classes
  match; any difference (a name, a default, a decorator, one statement) is a different pattern and is sent in full.
- Stub bodies (`pass`, `...`, a lone docstring) are never counted. A rewrite that saves less than the comment costs is
  skipped (`skipped.no_gain`). Blocks over 60,000 characters or that do not parse are left alone.
- Pure and prefix-stable: a later copy depends only on earlier text, so earlier messages never change between turns.

## Kill switch and numbers

`CHEAPER_LAYER_ASSERT_EXTRACT` = off | shadow | on (default off), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE`, and
`x-cheaper-literal` for full fidelity. Shadow records what `on` would remove. Savings are an ESTIMATE: characters removed
over 3.5, no tokenizer, no measured saving on real traffic yet; a separate category from routing savings.

## Tests and what it touches

`cli/assets/gateway/tests/test_repeat_hoist_layers.py` (shortened after the threshold, unique pattern in full, first
copies identical, pure and prefix-stable, shadow/on/off, session-level counting across messages). Touches only its own
module, `repeat_hoist.py`, `repeat_detect.py` and one catalog row; no routing, fingerprint or app edits.
