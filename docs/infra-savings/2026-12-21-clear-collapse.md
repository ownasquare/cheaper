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
- Cost cap, per text (all its python fences together): `chars * max(1, clears // 3) + ops * ops // 3` above 50,000
  is skipped (`too_costly`); `ops` counts `.append(`, `.insert(` and `.extend(`. The engine re-parses a block once per
  edit and rescans a run of additions from every statement, so larger inputs exceeded 200 ms (probed: 473 ms for three
  blocks under the earlier 150,000 cap, about 7 s for 4,000 appends). Separate texts in one request still add up.
  The fix that removes the cap belongs to `seq_fold.py` (shared, not changed here): verify all edits once, and step
  past a run that has no clear.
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

## Conformance with the owner's spec (rstrip set, section 4)

Written 2026-12-24. **Why:** the owner wants proof that the built layer meets `2026-12-21-rstrip-set-spec.md` section 4, and gaps closed. **Who:** this
layer's thread builds it; reviewer not named. **When:** before forwarding, on each python fence, with the layer on or in shadow. **Where:**
`clear_collapse.py` only; `seq_fold.py` and `code_layer.py` are shared and out of scope. "Before" is `43fc03b3`; "as built" is `636050b7` (on
`origin/dev`). Evidence is code reading and ad hoc probes, not pytest. Every test named in the table exists in `tests/test_clear_collapse_spec.py`.

| Requirement | Current behaviour, as built (evidence) | Gap | Test name |
|---|---|---|---|
| R1. 3+ clears with pure additions become one list construction | `x = [9]` … `x.append(7)` becomes `x = [7]` (probed). Before: `x = [9]; x.clear(); x.append(7)` | Closed where the literal binding is the statement right before; see "Reading of R1" | `test_three_clears_with_pure_additions_become_one_list_construction` |
| R2. Fewer than three clears stay | Left alone, `short_run` (read) | None | `test_fewer_than_three_clears_stay` |
| R3. Lists marked `# keep` are skipped | Any `# keep` in the block skips it (probed). Before: a mark on or above the binding was missed in some shapes | Closed | `test_a_list_marked_keep_is_skipped` |
| R4. A statement between that reads or changes the list blocks the fold | Any statement between ends the run, even an unrelated one (probed): safe, but some saving is missed | None | `test_a_statement_that_reads_or_changes_the_list_blocks_the_fold` |
| R5. Original kept in the local cache | `original_of(block)`, memory only, at most 512 entries and 4,000,000 characters (read). Before: only the result was kept | Closed (G1) | `test_the_original_is_kept_in_the_local_cache` |
| R6. Tokens saved logged under this layer | Event `clear_collapse` with `est_tokens_avoided` and its basis (read) | None in the gateway; tagline and dashboard display unverified | `test_tokens_saved_are_logged_under_this_layer` |
| R7. Kill switch | Layer variable, global variable and request header; default off (read) | None | `test_kill_switches_return_the_callers_body` |
| R8. p95 adds at most 200 ms | 150 lists: skipped as `too_costly`. Before: 1,957 ms (probed) | Closed (G2), per text | `test_a_costly_block_is_skipped_rather_than_parsed_many_times`, `test_p95_added_latency_is_within_200_ms` |

**Reading of R1.** Away from its binding the list may have an alias (`y = x`), and `x = [...]` would leave `y` on the old object. There the layer keeps
`x.clear()` and the additions after it (`test_an_alias_keeps_the_same_object`). This is the honest limit of "single list construction".

**G1 and G2, found by this pass and fixed in the follow-up commit:** `original_of` now returns the latest original for
a shared rewrite, and the cost cap is the per-text one under "Guardrails". Separate texts in one request still add up.
Tests: `test_original_of_returns_the_latest_original_for_a_shared_rewrite`, `test_a_long_run_without_a_clear_is_skipped`,
`test_the_cap_covers_all_the_blocks_of_one_text`.

**Risk and rollback:** a tighter cap only skips more; switch the layer off or revert. **Acceptance:** R1 to R8 hold and every test named here passes.
**Done when:** the tests named here pass at the landed commit.
**Not verified:** p95 on real traffic, and that the new tests are red at `43fc03b3`.

**Test result (2026-12-24, at `acfb604c` on `origin/dev`):** `test_clear_collapse_spec.py`, `test_seq_fold_layers.py`,
`test_layer_kit.py`, `test_features.py` and `test_layers_endpoint.py`: 1549 passed, run on FMP with
`/usr/local/bin/python3.11` and a temporary copy of pytest. Mutation check on the spec tests: removing the `# keep`
skip, the per-block cap, the per-text cap, the single construction, the three-clear minimum or latest-original-wins
each turned a named test red (6 of 6). The other test files were not mutated.
