# clear_collapse: local repeated list-clear collapsing

Written 2026-12-21 by the seq-fold build thread against `origin/dev`. Spec: clear set, section 1. Module:
`cli/assets/gateway/app/clear_collapse.py` (thin module over `seq_fold.py` and `code_layer.py`; engine doc
`2026-12-21-seq-fold-engine.md`). Tests: `cli/assets/gateway/tests/test_seq_fold_layers.py`.

## What it does

Three or more consecutive `.clear(...)` calls on a list bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone. Operations made dead by a later `.clear()` on a proven list are dropped.

Example:

```python
xs.append(1)
xs.clear()
xs.append(2)
xs.clear()
xs.clear()
xs.append(7)
```

becomes, when `xs = []` is the statement right before,

```python
xs = [7]
```

and otherwise `xs.clear()` followed by `xs.append(7)`: rebinding away from the original binding would leave an alias
(`ys = xs`) holding the old list.

## Guardrails, as built

- Fewer than three `.clear()` calls are left alone (`short_run`).
- A `# keep` comment anywhere in the block, including on the binding line or above it, skips the whole block (`keep`).
  Any other comment inside the sequence's lines also leaves it alone. Every statement must sit alone on its lines.
- A statement between the calls that reads or changes the list ends the run.
- One construction needs `name = <list literal or list()>` immediately before, pure literal arguments, a value proven
  by execution and a shorter text.
- Dead-drop elsewhere keeps only the last `.clear()` and what follows, and needs the receiver PROVEN a list.
- Cost cap: the engine re-parses the block once per edit, so `len(block) * max(1, clears // 3) > 150000` is skipped
  (`too_costly`). Before the cap a 19,560-character block of 400 lists took 5.4 s in an ad hoc probe. Verifying all
  edits once in `seq_fold.py` (shared, not changed here) would remove the need for it.
- The original of each rewritten block is kept in a bounded in-memory cache (`original_of`), never on disk.
- Every edit is applied in isolation, re-parsed and its `ast.dump` compared with the expected tree (`verify_failed`).
- Text outside a python-tagged fence, tool results and assistant turns are never read; the `x-cheaper-literal` header
  skips a request.

## Kill switch and toggles

`CHEAPER_LAYER_CLEAR_COLLAPSE` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the
request header `x-cheaper-layers-off: all|clear_collapse` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`,
the desktop Features panel and the web admin Features page list it from one catalog row in `layer_catalog.py`. Shadow
records what `on` would have saved and changes nothing.

## Honest numbers

The gateway has no tokenizer: the saving is `chars / 3.5` and the event names its basis (`chars_over_3.5_no_tokenizer`).
It is an estimate, booked as `tokens avoided`, a separate category from routing savings (spec section 7). No prompt
text is recorded, only counts and sizes. The measured ceiling on real traffic has not been taken: the layer ships
default-off and shadow-first.

## Tests

`tests/test_clear_collapse_spec.py` guards each spec requirement (single construction, short runs, aliases, `# keep`,
interposed reads and writes, originals cache, event logging, kill switches, cost cap, p95). The shared ten-layer cases
stay in `test_seq_fold_layers.py`; its dead-drop case now puts an alias before the run so it still exercises dead-drop.

## What else it touches

`layer_catalog.py` (one row), `features.py` and `layer_kit.LAYERS` (generated from the catalog), and one generic stage
in `more_layers.apply_more`. Nothing in routing, fingerprints or effort selection (board hard rule 1).
