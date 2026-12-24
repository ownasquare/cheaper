# multiline_collapse: multi-line string collapsing

Layer `multiline_collapse` (kind `code`, group Code text). Module `cli/assets/gateway/app/multiline_collapse.py` with the shared helpers in `text_edit.py`. Spec: multi-line set, section 1. Written 2026-12-21.

## What it does

Rewrites a str literal that spans lines (implicit concatenation of adjacent pieces, or a triple-quoted string) as one single-line literal with the SAME value, `repr(value)`, only when that text is shorter. For adjacent pieces the line breaks are not part of the value, so the saving is real; for a triple-quoted string the newlines are part of the value and become `\n`, which only wins for a few lines.

## Guardrails as built

- Proof by value: `ast.literal_eval` of the new text equals the old value and is a str; the whole new tree must equal the old (`ast.dump`).
- Left alone: docstrings, f-strings, bytes, a literal with a comment between its pieces, any literal whose escaped form is not shorter, a `u''` prefixed literal (the tree records the prefix).
- The surrounding parentheses of a concatenation are kept (`('ab')`).

## Kill switch and scope

`CHEAPER_LAYER_MULTILINE_COLLAPSE` = `off` | `shadow` | `on` (default `off`), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE` and the
`x-cheaper-literal` header (the whole request is skipped). Only python-tagged fences in `system` and user `text` blocks are read, never a
`tool_result`, an assistant turn or another language. It touches no routing, fingerprint, effort or decide code. A fault, growth or
invalid output returns the caller's own text. Results are memoized by content hash, so the output is a pure function of the block.

## Honest numbers

Each removed line break and re-opened quote pair is a few characters; a ten-piece message saves roughly 4 characters per piece. Savings are estimates (characters over 3.5, no tokenizer) and are a separate category from routing savings. Nothing
here was measured on live traffic: no pytest run was made (the owner ordered implementation first).

## Tests

`cli/assets/gateway/tests/test_text_norm_layers.py`: qualifying cases are executed before and after and must agree (oracle), non-qualifying
cases come back byte-identical, the token floor, idempotence, shadow/on/off through `pre_forward`, and the catalog row.

## What it touches

Catalog row in `layer_catalog.py` (so `layer_kit.LAYERS`, `features.FEATURES`, the Features tab and `more_layers.apply_more` pick it up).
