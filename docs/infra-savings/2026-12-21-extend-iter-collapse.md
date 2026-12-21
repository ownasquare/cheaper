# extend_iter_collapse: repeated list-extend of one iterable

Batch 4, containers family (owner's "Cheaper 3" paste, 2026-12-21). Kind `code`, group `Code text`. Spec: the containers section of
`2026-12-21-batch4-containers.md`. Module `cli/assets/gateway/app/extend_iter_collapse.py`, engine `container_fold.py`, row in `rows_b4_containers.py`.

## What it does

Three or more `.extend(<literal iterable>)` on a list bound by a literal fold into the final list literal; on any proven list, three or more IDENTICAL extends become one `.extend(<literal> * n)`, only when shorter.

```python
xs = []
xs.extend([0, 1, 2, 3])
xs.extend([0, 1, 2, 3])
xs.extend([0, 1, 2, 3])
```
becomes
```python
xs = [0, 1, 2, 3, 0, 1, 2, 3, 0, 1, 2, 3]
```

## Guardrails as built

Operands are list, tuple, set or string literals only (no `range`, no names). The repeat form needs the operands textually equal and of type list, tuple or str.

Under three statements is never touched. A run carrying any comment (`# keep` marks a container that needs incremental construction) or a backslash is left alone. Every statement must sit alone on its lines. The original text is kept as the input of the pure transform (the engine memoizes the result, nothing is stored per prompt). Each edit is an exact-span text edit, re-parsed, and its ast compared with the expected tree; any mismatch, fault or growth leaves the block untouched. Python fences only; `tool_result` blocks and assistant turns are never read.

## Kill switch

`CHEAPER_LAYER_EXTEND_ITER_COLLAPSE` = `off` | `shadow` | `on`, default `off`; per request `x-cheaper-layers-off`; fleet `CHEAPER_LAYERS_DISABLE`.
`shadow` records what `on` would remove and sends the caller's own body. The `x-cheaper-literal` header skips the request.

## Honest numbers

The example above is 79 characters before and 41 after, 38 removed (about 11 tokens at the engine's
chars-over-3.5 estimate; there is no tokenizer in the gateway, so this is an estimate and logged as its own category, never as a
routing saving). Real prompts carry this construct rarely; the layer costs one substring test per text block when it is absent
and well under 200 ms when it is present (pure, memoized by content hash).

## Tests

`cli/assets/gateway/tests/test_b4_containers.py`: an oracle that executes the original and the rewrite and compares the final
container, the guarded or short case left intact, and shadow/on/off through `pre_forward`. Not run when written (the owner ordered
every layer implemented before any layer is tested).

## What it touches

Adds the module and its catalog row (via `rows_b4_containers.py`, loaded by `layer_catalog`), so `layer_kit.LAYERS`,
`features.FEATURES`, `more_layers.apply_more` and the Features tab list it. No routing, effort, `decide` or fingerprint code changes.
