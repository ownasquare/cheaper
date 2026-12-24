# split_collapse: indexed split chain folding

Layer `split_collapse` (kind `code`, group Code text). Module `cli/assets/gateway/app/split_collapse.py` with the shared helpers in `text_edit.py`. Spec: split set, section 1. Written 2026-12-21.

## What it does

Folds `"...".split(a)[i].split(b)[j].split(c)[k]` on a str literal receiver (at least three indexed links) into the literal it evaluates to. `str.split` returns a list, so a chain of bare `.split(...)` calls is an AttributeError; the only chain that runs is the indexed one, and that is the only thing folded.

## Guardrails as built

- Receiver must be a plain str literal; each link `.split()`, `.split(sep)` or `.split(sep, maxsplit)` with literal str/None/int arguments and a literal int index.
- Evaluated with Python's own `str.split` and indexing; a chain that would raise (IndexError, empty separator) is left alone.
- A chain on a non-literal receiver cannot be evaluated: it is only COUNTED as `not_literal` (measure-only), never rewritten. Chains under three links are skipped.
- Result is `repr(value)`, kept only when shorter and equal to the expected constant.

## Kill switch and scope

`CHEAPER_LAYER_SPLIT_COLLAPSE` = `off` | `shadow` | `on` (default `off`), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE` and the
`x-cheaper-literal` header (the whole request is skipped). Only python-tagged fences in `system` and user `text` blocks are read, never a
`tool_result`, an assistant turn or another language. It touches no routing, fingerprint, effort or decide code. A fault, growth or
invalid output returns the caller's own text. Results are memoized by content hash, so the output is a pure function of the block.

## Honest numbers

Rarely fires: a three-link indexed split on a literal is unusual in real code. It saves the whole chain minus the result. Savings are estimates (characters over 3.5, no tokenizer) and are a separate category from routing savings. Nothing
here was measured on live traffic: no pytest run was made (the owner ordered implementation first).

## Tests

`cli/assets/gateway/tests/test_text_norm_layers.py`: qualifying cases are executed before and after and must agree (oracle), non-qualifying
cases come back byte-identical, the token floor, idempotence, shadow/on/off through `pre_forward`, and the catalog row.

## What it touches

Catalog row in `layer_catalog.py` (so `layer_kit.LAYERS`, `features.FEATURES`, the Features tab and `more_layers.apply_more` pick it up).
