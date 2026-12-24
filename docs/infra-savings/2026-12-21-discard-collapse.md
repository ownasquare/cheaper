# discard_collapse: local repeated set-discard collapsing

Written 2026-12-21 by the seq-fold build thread against `origin/dev`. Spec: discard set, section 1. Module:
`cli/assets/gateway/app/discard_collapse.py` (thin module over `seq_fold.py` and `code_layer.py`; engine doc
`2026-12-21-seq-fold-engine.md`). Tests: `cli/assets/gateway/tests/test_seq_fold_layers.py`.

## What it does

Three or more consecutive `.discard(...)` calls on a set bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone.

Example:

```python
s = {1, 2, 3, 4}
s.discard(1)
s.discard(2)
s.discard(9)
```

becomes

```python
s = {3, 4}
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

`CHEAPER_LAYER_DISCARD_COLLAPSE` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the
request header `x-cheaper-layers-off: all|discard_collapse` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`,
the desktop Features panel and the web admin Features page list it from one catalog row in `layer_catalog.py`. Shadow
records what `on` would have saved and changes nothing.

## Honest numbers

The gateway has no tokenizer: the saving is `chars / 3.5` and the event names its basis (`chars_over_3.5_no_tokenizer`).
It is an estimate, booked as `tokens avoided`, a separate category from routing savings (spec section 7). No prompt
text is recorded, only counts and sizes. The measured ceiling on real traffic has not been taken: the layer ships
default-off and shadow-first.

## Tests

`discard_collapse` in `test_seq_fold_layers.py`: the sequence is collapsed and the executed value equals the original's (an
oracle); a sequence of two is left intact; `# keep` leaves it alone; a name used between statements leaves it alone;
shadow changes nothing, `on` applies through a python fence and off returns the caller's body.

## What else it touches

`layer_catalog.py` (one row), `features.py` and `layer_kit.LAYERS` (generated from the catalog), and one generic stage
in `more_layers.apply_more`. Nothing in routing, fingerprints or effort selection (board hard rule 1).

## Conformance to the owner's spec (2026-12-24)

Checked against `2026-12-21-join-set-spec.md` section 4 (and sections 7 and 8) by the `discard_collapse` lane. The
module and the discard catalog text cite the earlier "discard set, section 1"; both specs ask for the same behaviour.

| Spec | Before | Now |
|---|---|---|
| Three or more discards become one set construction when values are pure | conforms | unchanged |
| Under three discards untouched | conforms (`short_run`) | unchanged |
| Sets marked for incremental change skipped | gap: `# keep` on the line above the set was ignored | a `keep` comment block directly above the binding skips the block (`keep`); a blank line ends that block |
| Meaning unchanged when earlier contents are unknown | conforms: only a literal or constructor binding in the statement just before the calls is folded | tested case by case |
| Meaning unchanged in general | gap: an emptied set was written `set()` even where the block rebinds `set` | such a block is left alone (`shadowed_set`) |
| No added p95 over 200 ms (section 8) | gap: 80 sequences in 5 KB took 311 ms, growing quadratically | a block with `len * (8 + discard calls) > 300,000` is left alone (`too_costly`) |
| Kill switch, logged with tokens saved | conforms | tested |

The `keep` and `shadowed_set` refusals cover the whole block, not one sequence. They live in `discard_collapse.py`
because the engine (`seq_fold.py`) is shared by ten layers.

Timing, measured 2026-12-24 on the owner's Mac with other sessions running (20 cold runs per size, not a benchmark
host): at a bound of 400,000 the median was 99 to 131 ms and the 18th of 20 runs reached 231 ms, so the bound was
set to 300,000. The bound is per block: a request with several large blocks adds their times on its first turn.
Later turns reuse the memo.

Not covered, and outside this lane's files:

- `seq_fold._verify` re-parses the whole block once per sequence. Fixing it there would remove the size bound for all
  ten sequence layers, which share the cost.
- "The original sequence remains in the local cache": nothing stores the original. The memo holds the rewritten
  text; the only original is the caller's own.
- Section 7: the savings are booked under the layer's own name, apart from routing. `cli/src/peek/tagline.js` has no
  entry for the basis `chars_over_3.5_no_tokenizer`, so its line would say "basis not stated" with no dollar figure.
  The dashboard display was not checked.
- A `set` rebound outside the block (an earlier fence, turn or file) cannot be seen.
- A rebuilt set literal may iterate in a different order from the mutated original. Python guarantees no order.

Tests: `cli/assets/gateway/tests/test_discard_collapse_spec.py`.
