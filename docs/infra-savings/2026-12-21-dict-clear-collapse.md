# dict_clear_collapse: local repeated dict-clear collapsing

Written 2026-12-21 by the seq-fold build thread against `origin/dev`. Spec: clear set, section 1. Module:
`cli/assets/gateway/app/dict_clear_collapse.py` (thin module over `seq_fold.py` and `code_layer.py`; engine doc
`2026-12-21-seq-fold-engine.md`). Tests: `cli/assets/gateway/tests/test_seq_fold_layers.py`.

## What it does

Three or more consecutive `.clear(...)` calls on a dict bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone. Operations made dead by a later `.clear()` on a proven dict are dropped.

Example:

```python
d.update(a=1)
d.clear()
d.update(b=2)
d.clear()
d.clear()
d.update(c=3)
```

becomes

```python
d.clear()
d.update(c=3)
```

## Guardrails, as built

- A sequence shorter than three statements is skipped (`short_run`).
- A comment anywhere in the sequence's lines leaves it alone; a trailing `# keep` is the explicit mark for a container
  that needs incremental modification (`keep`). Every statement must sit alone on its lines (`layout`).
- Folding needs the container bound by a literal or constructor in the statement just before the calls, and pure
  literal arguments only. The final value is computed by executing the original and compared with the rendered
  literal (`oracle_mismatch`, `would_raise` leave it alone); the text is used only when it is shorter (`no_gain`).
- Dead-drop: a run of three or more `.clear()` calls with pure additions on one name keeps only the last `.clear()` and what follows it. The receiver must be PROVEN a dict: every binding of the name in the block is an Assign of that kind, one earlier in the same statement list; otherwise `not_provable`.
- Every edit is applied in isolation, re-parsed and its `ast.dump` compared with the expected tree (`verify_failed`).
- Text outside a python-tagged fence, tool results and assistant turns are never read; the `x-cheaper-literal` header
  skips a request.

## Kill switch and toggles

`CHEAPER_LAYER_DICT_CLEAR_COLLAPSE` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the
request header `x-cheaper-layers-off: all|dict_clear_collapse` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`,
the desktop Features panel and the web admin Features page list it from one catalog row in `layer_catalog.py`. Shadow
records what `on` would have saved and changes nothing.

## Honest numbers

The gateway has no tokenizer: the saving is `chars / 3.5` and the event names its basis (`chars_over_3.5_no_tokenizer`).
It is an estimate, booked as `tokens avoided`, a separate category from routing savings (spec section 7). No prompt
text is recorded, only counts and sizes. The measured ceiling on real traffic has not been taken: the layer ships
default-off and shadow-first.

## Tests

`dict_clear_collapse` in `test_seq_fold_layers.py`: the sequence is collapsed and the executed value equals the original's (an
oracle); a sequence of two is left intact; `# keep` leaves it alone; a name used between statements leaves it alone;
shadow changes nothing, `on` applies through a python fence and off returns the caller's body.

Written, not yet run: the owner ordered every layer implemented before any test run.

## What else it touches

`layer_catalog.py` (one row), `features.py` and `layer_kit.LAYERS` (generated from the catalog), and one generic stage
in `more_layers.apply_more`. Nothing in routing, fingerprints or effort selection (board hard rule 1).
