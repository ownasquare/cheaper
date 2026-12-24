# comment_strip: comment stripping

Layer `comment_strip` (kind `code`, group Code text). Module `cli/assets/gateway/app/comment_strip.py` and the shared mechanism `text_norm.py`. Spec: dead-branch set, section 4. Written 2026-12-21.

## What it does

Removes python `#` comments. Comments are found with the `tokenize` module, so a `#` inside a string is never read as one. A whole-line comment removes its line; a trailing comment removes the comment and the blanks before it.

## Guardrails as built

- A comment holding `keep` or `essential` stays, as do a shebang, an encoding line and tool pragmas (`type:`, `noqa`, `pragma`, `fmt:`, `pylint`, `pyright`, `mypy`, `ruff`, `isort`).
- The tree of the result must equal the input's (`ast.dump`).
- Python fences only (JS `//` and `/* */` comments in other fences are NOT read: no per-language lexer is shipped).
- Under 80 tokens (280 chars) the block is skipped. Comments are information for the model; the doc of the spec calls this a bet that code reads fine without them.

## Kill switch and scope

`CHEAPER_LAYER_COMMENT_STRIP` = `off` | `shadow` | `on` (default `off`), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE` and the
`x-cheaper-literal` header (the whole request is skipped). Only python-tagged fences in `system` and user `text` blocks are read, never a
`tool_result`, an assistant turn or another language. It touches no routing, fingerprint, effort or decide code. A fault, growth or
invalid output returns the caller's own text. Results are memoized by content hash, so the output is a pure function of the block.

## Honest numbers

Saves exactly the characters of the removed comments; heavily commented code saves the most. Savings are estimates (characters over 3.5, no tokenizer) and are a separate category from routing savings. Nothing
here was measured on live traffic: no pytest run was made (the owner ordered implementation first).

## Tests

`cli/assets/gateway/tests/test_text_norm_layers.py`: qualifying cases are executed before and after and must agree (oracle), non-qualifying
cases come back byte-identical, the token floor, idempotence, shadow/on/off through `pre_forward`, and the catalog row.

## What it touches

Catalog row in `layer_catalog.py` (so `layer_kit.LAYERS`, `features.FEATURES`, the Features tab and `more_layers.apply_more` pick it up).
