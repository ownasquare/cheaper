# append_collapse: local repeated list-append collapsing

Written 2026-12-21 by the seq-fold build thread; checked 2026-12-24 by the concat-set append lane.
Spec: append set, section 1, and concat set, section 4 (`2026-12-21-concat-set-spec.md`). Module:
`cli/assets/gateway/app/append_collapse.py` (thin module over `seq_fold.py` and `code_layer.py`; engine doc
`2026-12-21-seq-fold-engine.md`). Tests: `cli/assets/gateway/tests/test_seq_fold_layers.py`.

## What it does

Three or more consecutive `.append(...)` calls on a list bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone.

Example:

```python
xs = []
xs.append(1)
xs.append(2)
xs.append(3)
```

becomes

```python
xs = [1, 2, 3]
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

`CHEAPER_LAYER_APPEND_COLLAPSE` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the
request header `x-cheaper-layers-off: all|append_collapse` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`,
the desktop Features panel and the web admin Features page list it from one catalog row in `layer_catalog.py`. Shadow
records what `on` would have saved and changes nothing.

## Honest numbers

The gateway has no tokenizer: the saving is `chars / 3.5` and the event names its basis (`chars_over_3.5_no_tokenizer`).
It is an estimate, booked as `tokens avoided`, a separate category from routing savings (spec section 7). No prompt
text is recorded, only counts and sizes. The measured ceiling on real traffic has not been taken: the layer ships
default-off and shadow-first.

## Tests

`test_seq_fold_layers.py` (shared by ten layers): the sequence is collapsed and its executed value equals the
original's; two appends are left intact; `# keep` leaves it alone; a statement between the calls splits the run;
shadow changes nothing, `on` applies through a python fence. `test_append_collapse.py` (this lane): the name is
registered in the real `LAYERS`; code it must not change (non-literal, self-referencing and aliased lists, rebound
`list`, attribute receivers, appends in a loop); each kill switch; booking under `append_collapse` only after a
successful call; the cost bound.

Run on 2026-12-24 (commit since rewritten, same file contents), under a stdlib stand-in for pytest on a remote machine, which is not the proof of
record: `test_append_collapse.py` 17 passed, `test_seq_fold_layers.py` 99 passed; with the bound removed the bound test
fails, and with the switches ignored four kill-switch cases fail. Pytest itself has not run: this Mac refused the run
(memory pressure).

## Latency (spec section 8: at most 200 ms added)

The shared engine re-parses the whole block and compares two `ast.dump`s for every fold (`seq_fold._verify`), so time
grows with folds x block size. Measured on this Mac on a synthetic worst case, before any bound: 50 folds in 2.5k
characters 90 ms, 100 in 5k 370 ms, 400 in 21k 6.5 s (cProfile: 97% in `_verify`). Shadow runs the transform too, so
this reaches the request path in the recommended profile. This layer now leaves a block whole, counted as
`too_costly`, when `(".append" count // 3) x characters` exceeds 150,000; the measured 50-fold, 2.5k block (125,500)
takes 95 ms. The rule reads only the block, so output stays stable across turns. These are not p95 figures from real
traffic, and the bound is per block: several large new blocks in one request can add up (a block is computed once, then
memoized). The other layers on `seq_fold` share the quadratic and are not bounded by this change.

A 52k block of loop appends, with nothing to fold, took 34 ms before the bound. The bound counts every `.append`,
not only foldable ones, so a large block of loop appends is now skipped whole (a 20k block with about 24 of them
exceeds it). The worst case per request is not bounded: it is the number of large new blocks times the per-block cost.

## Spec check (concat set, section 4)

| Requirement | Result |
|---|---|
| detects appends on one list, rewrites as one construction when values are pure | met; "pure" means literal values only, so a name is never moved (narrower than the survey allows) |
| original sequence kept in the local cache | N/A: the gateway runs no tool loop, so the model cannot fetch it; only the bounded memo of the result is kept |
| skip under three appends, and lists needing incremental construction | met (`short_run`, `# keep`) |
| unit test: collapsed, and short left intact | met |
| collapses logged with tokens saved | met: a layer event with `est_tokens_avoided`, booked as `append_collapse` |
| kill switch | met: env, `CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off`, `x-cheaper-literal` |
| p95 adds at most 200 ms | bounded per block as above; not measured on real traffic |
| no routing, fingerprint or effort edit; local only | met: `append_collapse.py`, its test and this doc |

## Boundary and ceiling

The mechanism is `seq_fold`, shared with `set_add_collapse`, `dict_update_collapse` and the other sequence-fold layers,
so this module is only the `append` mapping (the survey's open question). `deque_append_collapse` handles proven deques.
Measured ceiling on this repository: the transform made 0 edits over 896 tracked `.py` files (12 skipped as over the
size cap; a 3-append control folded), and a pattern count over `git log -p` found 0 runs of three or more literal
appends among 1,952 added `.append` lines. Real code appends inside loops. Expect close to no saving.

One known hazard, shared by every code-text layer: a user-pasted python fence that is rewritten no longer matches the
file on disk, so a model that quotes it for an exact-string edit can miss. The layer ships off.

## What else it touches

`layer_catalog.py` (one row), `features.py` and `layer_kit.LAYERS` (generated from the catalog), and one generic stage
in `more_layers.apply_more`. Nothing in routing, fingerprints or effort selection (board hard rule 1).
