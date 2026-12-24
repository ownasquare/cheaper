# import_prune: unused import pruning

Layer `import_prune` (kind `code`, group Code text). Module `cli/assets/gateway/app/import_prune.py` with the shared helpers in `text_edit.py`. Spec: import-prune set, section 1. Written 2026-12-21.

## What it does

Removes top-level standard-library imports whose bound name appears nowhere in the block. A multi-name import loses only its unused names (rebuilt on one line, kept only when shorter); a statement with no used names is deleted.

## Guardrails as built

- Importing runs code, so removal is behaviour-safe only for modules without import effects. Only `sys.stdlib_module_names` are pruned; a denylist (`this`, `antigravity`, `readline`, `site`, `tkinter` and similar) is never pruned. Third-party, relative, star and `__future__` imports are never touched (`third_party` is counted).
- A name is used if it appears as any `Name`, or as a whole word inside any string constant (forward-reference annotations, doctests, `__all__`).
- Only top-level statements; imports inside `try`, `if`, `def` are left alone. Lines marked keep, noqa, re-export or side-effect are left alone. A block using `globals`, `locals`, `vars`, `dir`, `eval`, `exec`, `__import__` or `getattr` with a computed name is skipped.
- The result must equal the original tree minus exactly the removed aliases. Under 100 tokens (350 chars) the block is skipped.

## Kill switch and scope

`CHEAPER_LAYER_IMPORT_PRUNE` = `off` | `shadow` | `on` (default `off`), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE` and the
`x-cheaper-literal` header (the whole request is skipped). Only python-tagged fences in `system` and user `text` blocks are read, never a
`tool_result`, an assistant turn or another language. It touches no routing, fingerprint, effort or decide code. A fault, growth or
invalid output returns the caller's own text. Results are memoized by content hash, so the output is a pure function of the block.

## Honest numbers

One import line is about 10 characters; a header of six unused imports saves ~60. Savings are estimates (characters over 3.5, no tokenizer) and are a separate category from routing savings. Nothing
here was measured on live traffic: no pytest run was made (the owner ordered implementation first).

## Tests

`cli/assets/gateway/tests/test_text_norm_layers.py`: qualifying cases are executed before and after and must agree (oracle), non-qualifying
cases come back byte-identical, the token floor, idempotence, shadow/on/off through `pre_forward`, and the catalog row.

## What it touches

Catalog row in `layer_catalog.py` (so `layer_kit.LAYERS`, `features.FEATURES`, the Features tab and `more_layers.apply_more` pick it up).
