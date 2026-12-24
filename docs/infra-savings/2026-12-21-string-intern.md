# string_intern: string literal interning

Layer `string_intern` (kind `code`, group Code text). Module `cli/assets/gateway/app/string_intern.py` with the shared helpers in `text_edit.py`. Spec: intern set, section 1. Written 2026-12-21.

## What it does

A str literal of 16 or more characters used twice or more in one block is replaced by a module-level constant. The definition `_S1 = "..."` is inserted at column 0 before the top-level statement that holds the first use, and every use, the first included, becomes `_S1`. The spec's version (first copy intact, later copies replaced by a reference expanded locally before the provider call) has no wire path, so it is not built: the only sound form keeps the definition in the same block.

## Guardrails as built

- Applied per literal only when the whole block gets shorter after paying for the definition.
- Proof: the new tree with every `_Sk` load put back as its literal and the inserted definitions removed equals the original tree.
- Never replaced: f-string parts, docstrings, names in `__all__` or `__slots__`, annotations, match patterns, a literal made of several adjacent tokens.
- A block that reads its own namespace (`globals`, `locals`, `vars`, `dir`, `eval`, `exec`, `getattr` with a computed name) is skipped; a name already used in the block is never chosen.
- Placement needs a top-level statement at column 0; otherwise `placement` is counted and nothing changes.

## Kill switch and scope

`CHEAPER_LAYER_STRING_INTERN` = `off` | `shadow` | `on` (default `off`), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE` and the
`x-cheaper-literal` header (the whole request is skipped). Only python-tagged fences in `system` and user `text` blocks are read, never a
`tool_result`, an assistant turn or another language. It touches no routing, fingerprint, effort or decide code. A fault, growth or
invalid output returns the caller's own text. Results are memoized by content hash, so the output is a pure function of the block.

## Honest numbers

A literal of L characters used n times saves about n*(L-3) minus (L+7); worth it from about three uses of 20 characters. Savings are estimates (characters over 3.5, no tokenizer) and are a separate category from routing savings. Nothing
here was measured on live traffic: no pytest run was made (the owner ordered implementation first).

## Tests

`cli/assets/gateway/tests/test_text_norm_layers.py`: qualifying cases are executed before and after and must agree (oracle), non-qualifying
cases come back byte-identical, the token floor, idempotence, shadow/on/off through `pre_forward`, and the catalog row.

## What it touches

Catalog row in `layer_catalog.py` (so `layer_kit.LAYERS`, `features.FEATURES`, the Features tab and `more_layers.apply_more` pick it up).
