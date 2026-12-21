# reverse_collapse: local repeated list-reverse collapsing

Written 2026-12-21 by the seq-fold build thread against `origin/dev`. Spec: reverse set, section 1. Module:
`cli/assets/gateway/app/reverse_collapse.py` (thin module over `seq_fold.py` and `code_layer.py`; engine doc
`2026-12-21-seq-fold-engine.md`). Tests: `cli/assets/gateway/tests/test_seq_fold_layers.py`.

## What it does

Three or more consecutive `.reverse(...)` calls on a list bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone. Three or more `.reverse()` calls on a proven list collapse to none or one by parity.

Example:

```python
xs = [1, 2, 3]
xs.reverse()
xs.reverse()
xs.reverse()
```

becomes

```python
xs = [3, 2, 1]
```

## Guardrails, as built

- A sequence shorter than three statements is skipped (`short_run`).
- A comment anywhere in the sequence's lines leaves it alone; a trailing `# keep` is the explicit mark for a container
  that needs incremental modification (`keep`). Every statement must sit alone on its lines (`layout`).
- Folding needs the container bound by a literal or constructor in the statement just before the calls, and pure
  literal arguments only. The final value is computed by executing the original and compared with the rendered
  literal (`oracle_mismatch`, `would_raise` leave it alone); the text is used only when it is shorter (`no_gain`).
- Parity: on a name proven to be a list (as above), an even count is deleted and an odd count keeps one call; a sequence that is the only statement of its body is left alone (the re-parse rejects it).
- Every edit is applied in isolation, re-parsed and its `ast.dump` compared with the expected tree (`verify_failed`).
- Text outside a python-tagged fence, tool results and assistant turns are never read; the `x-cheaper-literal` header
  skips a request.

## Kill switch and toggles

`CHEAPER_LAYER_REVERSE_COLLAPSE` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the
request header `x-cheaper-layers-off: all|reverse_collapse` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`,
the desktop Features panel and the web admin Features page list it from one catalog row in `layer_catalog.py`. Shadow
records what `on` would have saved and changes nothing.

## Honest numbers

The gateway has no tokenizer: the saving is `chars / 3.5` and the event names its basis (`chars_over_3.5_no_tokenizer`).
It is an estimate, booked as `tokens avoided`, a separate category from routing savings (spec section 7). No prompt
text is recorded, only counts and sizes. The measured ceiling on real traffic has not been taken: the layer ships
default-off and shadow-first.

## Tests

`reverse_collapse` in `test_seq_fold_layers.py`: the sequence is collapsed and the executed value equals the original's (an
oracle); a sequence of two is left intact; `# keep` leaves it alone; a name used between statements leaves it alone;
shadow changes nothing, `on` applies through a python fence and off returns the caller's body.

Written, not yet run: the owner ordered every layer implemented before any test run.

## What else it touches

`layer_catalog.py` (one row), `features.py` and `layer_kit.LAYERS` (generated from the catalog), and one generic stage
in `more_layers.apply_more`. Nothing in routing, fingerprints or effort selection (board hard rule 1).
