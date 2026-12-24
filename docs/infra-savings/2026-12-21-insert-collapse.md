# insert_collapse: local repeated list-insert collapsing

Written 2026-12-21 by the seq-fold build thread against `origin/dev`. Spec: insert set, section 1. Module:
`cli/assets/gateway/app/insert_collapse.py` (thin module over `seq_fold.py` and `code_layer.py`; engine doc
`2026-12-21-seq-fold-engine.md`). Tests: `cli/assets/gateway/tests/test_seq_fold_layers.py`.

## What it does

Three or more consecutive `.insert(...)` calls on a list bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone.

Example:

```python
xs = [1]
xs.insert(0, 0)
xs.insert(2, 5)
xs.insert(1, 9)
```

becomes

```python
xs = [0, 9, 1, 5]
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

`CHEAPER_LAYER_INSERT_COLLAPSE` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the
request header `x-cheaper-layers-off: all|insert_collapse` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`,
the desktop Features panel and the web admin Features page list it from one catalog row in `layer_catalog.py`. Shadow
records what `on` would have saved and changes nothing.

## Honest numbers

The gateway has no tokenizer: the saving is `chars / 3.5` and the event names its basis (`chars_over_3.5_no_tokenizer`).
It is an estimate, booked as `tokens avoided`, a separate category from routing savings (spec section 7). No prompt
text is recorded, only counts and sizes. The measured ceiling on real traffic has not been taken: the layer ships
default-off and shadow-first.

## Tests

`insert_collapse` in `test_seq_fold_layers.py`: the sequence is collapsed and the executed value equals the original's (an
oracle); a sequence of two is left intact; `# keep` leaves it alone; a name used between statements leaves it alone;
shadow changes nothing, `on` applies through a python fence and off returns the caller's body.

Spec promises that file did not pin are in `test_insert_collapse_spec.py` (see "Spec conformance" below).

## Work bound

The shared engine (`seq_fold`) re-parses the whole block once for every sequence it folds, so cost grows with
sequences times block size. Measured 2026-12-24 on the unbounded layer (heavy-run on FMP-2022-1, stdlib probe):
10 sequences 9 ms, 40: 124 ms, 100: 773 ms, 300 (18.7k chars): 7,011 ms. That broke section 8's 200 ms limit.
`insert_collapse.py` now leaves a block alone (`work_bound`) when (count of "insert" // 3) x length passes
20,000. The count over-estimates on purpose. It is a pure function of the block. Inferred from reading `seq_fold._verify`,
not measured: the other nine layers built on it have the same cost curve. They are not changed here; the fix
belongs in `seq_fold` (verify all edits of a block in one pass).

## Spec conformance (2026-12-24, insert set sections 4 and 8)

| Promise | Verdict | Evidence |
|---|---|---|
| 4.2 detects a run of inserts and writes one list construction | holds, narrowly | only when a literal or `list()` binds the list in the statement just before (`seq_fold._fold`) |
| 4.2 only when inserted values are pure | holds | `seq_fold._args_ok` / `_lit`; impure-argument test |
| 4.2 order of the result | holds | value computed by running the original; 300 random cases with negative and past-end indexes |
| 4.2 "the original sequence remains in the local cache" | **fails as written** | `code_layer.process_text` keeps only the rewritten block, in memory. The gateway has no way to hand the model the original; the client's own history still holds it. Not built: it would store prompt text for no reader |
| 4.3 fewer than three skipped | holds | `seq_fold.MIN_RUN`; `test_seq_fold_layers` |
| 4.3 lists needing incremental modification skipped | holds for the documented mark | a comment on any line of the sequence (engine), or `# keep` in the comment lines directly above the list (this module, as `discard_collapse` does) |
| 4.3 unit test collapsed and left intact | holds | both test files |
| 4.3 collapses logged with tokens saved | holds for applied, successful calls | `more_layers._Sink.flush_code`; shadow and failed calls are counted, not booked |
| 7/8 tokens and dollars avoided are separate, never blended into routing | holds | `layer_events.tokens_avoided` / `dollars_avoided`; ledger test shows no `decisions` row. `tagline.js:521-528` and `dashboard.html:4090` read the two fields (read, not rendered here) |
| 8 kill switch | holds | env, global disable, header, typo reads `off`; `x-cheaper-literal` |
| 8 under 200 ms p95 added | holds per block after the work bound; **fails on first sight of a very long history** | per-block test with `layer_kit.timed`. The bound is per block: 200 distinct small blocks (92,600 chars) took 235 ms cold (FMP, stdlib probe), 0.8 ms once memoised. `layer_timing` switches a layer off for five minutes only after three over-budget calls in a minute, so it does not stop that first call |
| 8 no routing, fingerprint or effort code | holds | the module imports only `code_layer` and `seq_fold`; request settings unchanged (test) |
| 8 local only in v1 | holds | same import test |
| no prompt text stored | holds for disk, ledger and events | the in-memory memo does hold rewritten block text, bounded (512 entries, 4M chars) |

Reported, not changed (shared files): the ledger values the avoided tokens at the fresh input rate
(`token_class="in_tok"` in `flush_code`), while resent history is usually billed as cache reads, so
`dollars_avoided` is likely high. Tokens are `chars / 3.5`. No saving is measured on real traffic.

## Verification (2026-12-24, at `f1e1cd09`, FMP-2022-1 through heavy-run)

- `test_insert_collapse_spec.py` and `test_seq_fold_layers.py`: 132 cases, 0 failed. The remote machine has no
  pytest, so a stand-in runner (parametrize, autouse fixtures, `tmp_path`, `monkeypatch`) ran them.
- Mutation check on scratch copies: 12 of 12 mutants turned their named test red; the comment-only control stayed
  green.
- Added latency, p95 over 40 cold runs with `layer_kit.timed`: 43.5 ms for one sequence in an 18,047-char block,
  25.2 ms for 17 sequences in a 980-char block (limit 200 ms).
- **Not run:** real pytest, and the nine other test files that reach the catalog stage (catalog runtime, adoption,
  family rows, profiles, profiles store, attribution classes, tool layers, schema delta, layer timing). This Mac
  refused the run (memory pressure 2 for 30 minutes); FMP has no pytest; M5 and M4 are closed to SSH by the owner.
  GitHub CI on `dev` had not finished a run holding these commits when this was written.

## What else it touches

`layer_catalog.py` (one row), `features.py` and `layer_kit.LAYERS` (generated from the catalog), and one generic stage
in `more_layers.apply_more`. Nothing in routing, fingerprints or effort selection (board hard rule 1).
