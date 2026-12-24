# dict_update_collapse: local repeated dict-update collapsing

Written 2026-12-21 by the seq-fold build thread against `origin/dev`. Spec: update set, section 1. Module:
`cli/assets/gateway/app/dict_update_collapse.py` (thin module over `seq_fold.py` and `code_layer.py`; engine doc
`2026-12-21-seq-fold-engine.md`). Tests: `cli/assets/gateway/tests/test_seq_fold_layers.py`.

## What it does

Three or more consecutive `.update(...)` calls on a dict bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone.

Example:

```python
d = {}
d.update({'a': 1})
d.update(b=2)
d.update({'a': 3})
```

becomes

```python
d = {'a': 3, 'b': 2}
```

## Guardrails, as built

- A sequence shorter than three statements is skipped (`short_run`).
- A comment anywhere in the sequence's lines leaves it alone; a trailing `# keep` is the explicit mark for a container
  that needs incremental modification (`keep`). Every statement must sit alone on its lines (`layout`).
- Folding needs the container bound by a literal or constructor in the statement just before the calls, and pure
  literal arguments only. The final value is computed by executing the original and compared with the rendered
  literal (`oracle_mismatch`, `would_raise` leave it alone); the text is used only when it is shorter (`no_gain`).
- Every edit is applied in isolation, re-parsed and its `ast.dump` compared with the expected tree (`verify_failed`).
- Text outside a python-tagged fence, tool results and assistant turns are never read; the `x-cheaper-literal` header
  skips a request.

## Kill switch and toggles

`CHEAPER_LAYER_DICT_UPDATE_COLLAPSE` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the
request header `x-cheaper-layers-off: all|dict_update_collapse` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`,
the desktop Features panel and the web admin Features page list it from one catalog row in `layer_catalog.py`. Shadow
records what `on` would have saved and changes nothing.

## Honest numbers

The gateway has no tokenizer: the saving is `chars / 3.5` and the event names its basis (`chars_over_3.5_no_tokenizer`).
It is an estimate, booked as `tokens avoided`, a separate category from routing savings (spec section 7). No prompt
text is recorded, only counts and sizes. The measured ceiling on real traffic has not been taken: the layer ships
default-off and shadow-first.

## Tests

`dict_update_collapse` in `test_seq_fold_layers.py`: the sequence is collapsed and the executed value equals the original's (an
oracle); a sequence of two is left intact; `# keep` leaves it alone; a name used between statements leaves it alone;
shadow changes nothing, `on` applies through a python fence and off returns the caller's body.

Run 2026-12-24 at `origin/dev` `3b416206` through heavy-run `--local`, explicit paths and no directory: `test_seq_fold_layers.py` plus the files that import `dict_update_collapse`, `seq_fold` or `code_layer`, or pin the catalog, `LAYERS` and the Features list (15 files): 1682 passed, 0 failed. The layer's own cases (`-k dict_update_collapse`) are 5 tests. Mutants on a temp copy against those 5: a wrong needle, the wrong container kind, a wrong layer name, `MIN_RUN` 2 and a disabled `# keep` check are each caught. Disabling the `oracle_mismatch` guard in `seq_fold.py` is not caught, because no test reaches that guard (six probe sequences did not either). Not run: CI at the landed commits, real traffic.

## What else it touches

`layer_catalog.py` (one row), `features.py` and `layer_kit.LAYERS` (generated from the catalog), and one generic stage
in `more_layers.apply_more`. Nothing in routing, fingerprints or effort selection (board hard rule 1).
