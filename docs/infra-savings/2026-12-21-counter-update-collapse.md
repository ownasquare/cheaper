# counter_update_collapse: repeated counter-update merging

Batch 4, containers family (owner's "Cheaper 3" paste, 2026-12-21). Kind `code`, group `Code text`. Spec: the containers section of
`2026-12-21-batch4-containers.md`. Module `cli/assets/gateway/app/counter_update_collapse.py`, engine `container_fold.py`, row in `rows_b4_containers.py`.

## What it does

Three or more `c.update(<literal>)` on a Counter fold into the final `Counter({...})` literal, or on a proven Counter into one `c.update({...})` with the summed counts, only when shorter.

```python
from collections import Counter
c = Counter()
c.update('aab')
c.update(['b', 'c'])
c.update({'a': 2})
```
becomes
```python
from collections import Counter
c = Counter({'a': 4, 'b': 2, 'c': 1})
```

## Guardrails as built

`Counter` is trusted only when the block imports it from collections and nothing else binds the name. Operands are string, list, tuple, set or int-valued dict literals; counts add, so the merge is exact.

Under three statements is never touched. A run carrying any comment (`# keep` marks a container that needs incremental construction) or a backslash is left alone. Every statement must sit alone on its lines. The original text is kept as the input of the pure transform (the engine memoizes the result, nothing is stored per prompt). Each edit is an exact-span text edit, re-parsed, and its ast compared with the expected tree; any mismatch, fault or growth leaves the block untouched. Python fences only; `tool_result` blocks and assistant turns are never read.

## Kill switch

`CHEAPER_LAYER_COUNTER_UPDATE_COLLAPSE` = `off` | `shadow` | `on`, default `off`; per request `x-cheaper-layers-off`; fleet `CHEAPER_LAYERS_DISABLE`.
`shadow` records what `on` would remove and sends the caller's own body. The `x-cheaper-literal` header skips the request.

## Honest numbers

The example above is 101 characters before and 69 after, 32 removed (about 9 tokens at the engine's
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
