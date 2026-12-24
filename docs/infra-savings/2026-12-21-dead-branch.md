# dead_branch: dead branch removal

Layer `dead_branch` (kind `code`, group Code text). Module `cli/assets/gateway/app/dead_branch.py` with the shared helpers in `text_edit.py`. Spec: dead-branch set, section 1. Written 2026-12-21.

## What it does

Deletes `if <constant false>:` statements with no `else`/`elif` (condition decided by `const_eval.truthiness`), and statements after an unconditional `return`, `raise`, `continue` or `break` in the same statement list. Deleted as whole lines; a run that was the only content of its block becomes `pass`.

## Guardrails as built

- A removed run that binds a name (assignment, augmented assignment, def, class, import, loop target) also read anywhere else in the block is left alone (`binds_used`).
- A run holding `yield`, `yield from`, `await`, `global` or `nonlocal` is left alone (removing a `yield` changes what the function is).
- Must start and end on its own lines (no `;` neighbour); a block that reads its own namespace is skipped.
- `if False: ... else: ...` is if_else_simplify's job and is not touched here.
- The result must equal the original tree minus exactly the removed statements. Under 150 tokens (525 chars) the block is skipped.

## Kill switch and scope

`CHEAPER_LAYER_DEAD_BRANCH` = `off` | `shadow` | `on` (default `off`), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE` and the
`x-cheaper-literal` header (the whole request is skipped). Only python-tagged fences in `system` and user `text` blocks are read, never a
`tool_result`, an assistant turn or another language. It touches no routing, fingerprint, effort or decide code. A fault, growth or
invalid output returns the caller's own text. Results are memoized by content hash, so the output is a pure function of the block.

## Honest numbers

Saves the removed lines; code fenced into prompts rarely has dead code, so this fires seldom. Savings are estimates (characters over 3.5, no tokenizer) and are a separate category from routing savings. Nothing
here was measured on live traffic: no pytest run was made (the owner ordered implementation first).

## Tests

`cli/assets/gateway/tests/test_text_norm_layers.py`: qualifying cases are executed before and after and must agree (oracle), non-qualifying
cases come back byte-identical, the token floor, idempotence, shadow/on/off through `pre_forward`, and the catalog row.

## What it touches

Catalog row in `layer_catalog.py` (so `layer_kit.LAYERS`, `features.FEATURES`, the Features tab and `more_layers.apply_more` pick it up).
