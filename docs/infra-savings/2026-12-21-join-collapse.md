# join_collapse: local repeated string-join collapsing

Written 2026-12-21 by the all-layers orchestrator thread against `origin/dev`. Spec: join set, section 1. Module:
`cli/assets/gateway/app/join_collapse.py` (thin module over `chain_fold.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_chain_fold_layers.py`. Ledger row:
`2026-12-21-all-layers-ledger.md`.

## What it does

A nested chain of three or more `sep.join(...)` calls over str literals is folded to one literal.

## Guardrails, as built

- Chains shorter than three links are skipped (`short_chain`).
- Only a str-literal receiver with plain literal arguments is evaluated; the folded text is used only when it is shorter than the chain it replaces.
- A comment the fold would drop leaves the block alone (added 2026-12-24; before that it was silently deleted). A backslash is
  not a reason to skip: the value comes from the parsed literal. The folded literal is re-parsed and compared (`verify_failed` otherwise).
- Text outside a python-tagged fence, tool results and assistant turns are never read; the `x-cheaper-literal` header skips a request.

## Kill switch and toggles

`CHEAPER_LAYER_JOIN_COLLAPSE` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the
request header `x-cheaper-layers-off: all|join_collapse` turns it off for one request. The Features tab of the gateway dashboard,
`GET/PUT /api/v1/features`, the desktop Features panel and the web admin Features page all list it from one catalog row in
`layer_catalog.py` and read and write the same state. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

The gateway has no tokenizer: the saving is `chars / 3.5` and the event names its basis (`chars_over_3.5_no_tokenizer`). It is
an estimate and is booked as `tokens avoided`, a separate category from routing savings (spec section 7). No prompt text is
recorded, only counts and sizes. The measured ceiling on real traffic has not been taken: this layer ships default-off and
shadow-first, and the earlier lanes' step-zero measurements on this repo's own Python (zero or near zero for most of these
constructs) are the reason it is not on by default.

## Tests

`join_collapse` in `test_chain_fold_layers.py`: the chain is folded and the result is equal to evaluating the original (an oracle, not a hand-written expectation); a chain of two is left intact; a non-provable chain is left intact; shadow changes nothing and `on` applies through a python fence.

`tests/test_join_collapse_spec.py` holds the spec's named test, the kill switches, the log contents and the guards below.

## What else it touches

`layer_catalog.py` (one row), `features.py` and `layer_kit.LAYERS` (generated from the catalog), and one generic stage in
`more_layers.apply_more`. Nothing in routing, fingerprints or effort selection (board hard rule 1).

## Conformance to the owner's spec (2026-12-24)

Checked against join set spec sections 1, 7 and 8 at `origin/dev`. The layer conforms after three fixes in
`app/join_collapse.py`; the shared engines were not edited.

| Gap found | Evidence before the fix | Fix (skip reason) |
|---|---|---|
| A join value could be built that was far larger than the request | a 1.8 kB block peaked at 651 MB and 360 ms, over the 200 ms ceiling of section 8 | length worked out with integers first; longer than the block is refused (`too_large`) |
| Comments inside a chain were deleted | `# keep this order` between list items was folded away | compare comment tokens before and after (`comment`) |
| A chain inside an f-string changed the output | `f"{chain=}"` prints the chain's source, so folding changed what the program prints | a chain of three or more inside an f-string is refused (`fstring`) |

Each guard leaves the whole block as it was, so one refused chain also keeps the block's other chains. That is the
fail-closed choice; no rate of how often it costs a saving has been measured.

Met: chains under three links untouched; `x-cheaper-literal` skips the request; the applied collapse is logged with
estimated tokens (dollars are priced by `record_layer_event`, not by this module) and no prompt text; env, header and
global kill switches; default off; nothing written to disk by this module. No `router.py`, fingerprint or effort code is
touched. Cold p95 on a 43 kB block of 900 chains: 79 ms on this Mac (one run, 40 samples), not a live measurement.

Not met, or a reading to confirm, all outside this lane's files:

- **Tagline and dashboard categories (section 7).** Partly met, read from source only. Both list layer savings by
  layer name, apart from routing, so `join_collapse` gets its own entry. But this layer's basis,
  `chars_over_3.5_no_tokenizer` (set by the shared `code_layer.py`), is in neither `LAYER_BASES` (tagline) nor
  `LS_BASES` (dashboard) by my grep, so the tagline prints "basis not stated" and **no dollar figure**. Not checked live.
- **"The original chain remains in the local cache" (1.2).** Only the result is memoised, in memory. Keeping the
  original text needs the owner's decision on prompt text in a cache.
- **What a "sequence of join calls" is (1.1).** Built and tested as a nested chain, which is the only form that can
  become one literal. Separate statements that join the same list are not collapsed.
- **Shadow events** are counted, not booked as rows: only applied collapses reach `layer_events`, after a successful call.
- A chain as the first statement of a module or function becomes a docstring when folded. Not guarded.

**Test result (2026-12-24).** CI run 51560482935 ran the whole gateway suite at `cfbb6a65`: 14,854 passed, 18 failed,
2 skipped, 6 xfailed. No failure is in `test_join_collapse_spec.py` or `test_chain_fold_layers.py` (both present at that
commit, in the collected directory; `-q` does not name passing tests), and `join_collapse.py` is unchanged since. No
pytest run of this lane's own finished, and the pytest control against the old module did not run, so these tests have
not been shown under pytest to fail without the fix.
