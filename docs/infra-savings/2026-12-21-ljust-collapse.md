# ljust_collapse: local repeated string-ljust collapsing

Written 2026-12-21 by the all-layers orchestrator thread against `origin/dev`. Spec: ljust set, section 1. Module:
`cli/assets/gateway/app/ljust_collapse.py` (thin module over `chain_fold.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_chain_fold_layers.py`. Ledger row:
`2026-12-21-all-layers-ledger.md`.

## What it does

A chain of three or more `.ljust(...)` calls is folded to one literal on a literal receiver, or to the single call with the largest width when every link has the same fill.

## Guardrails, as built

- Chains shorter than three links are skipped (`short_chain`).
- Only a str-literal receiver with plain literal arguments is evaluated; the folded text is used only when it is shorter than the chain it replaces.
- A non-literal receiver is collapsed only when the links are provably redundant (identical pure arguments; for ljust and rjust, the same fill character and the largest width kept); otherwise `not_provable`.
- A comment or a backslash inside a cut region leaves the chain alone; every edit is re-parsed and compared with the expected tree (`verify_failed` otherwise).
- Text outside a python-tagged fence, tool results and assistant turns are never read; the `x-cheaper-literal` header skips a request.

## Kill switch and toggles

`CHEAPER_LAYER_LJUST_COLLAPSE` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the
request header `x-cheaper-layers-off: all|ljust_collapse` turns it off for one request. The Features tab of the gateway dashboard,
`GET/PUT /api/v1/features`, the desktop Features panel and the web admin Features page all list it from one catalog row in
`layer_catalog.py` and read and write the same state. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

The gateway has no tokenizer: the saving is `chars / 3.5` and the event names its basis (`chars_over_3.5_no_tokenizer`). It is
an estimate and is booked as `tokens avoided`, a separate category from routing savings (spec section 7). No prompt text is
recorded, only counts and sizes. The measured ceiling on real traffic has not been taken: this layer ships default-off and
shadow-first, and the earlier lanes' step-zero measurements on this repo's own Python (zero or near zero for most of these
constructs) are the reason it is not on by default.

## Tests

`ljust_collapse` in `test_chain_fold_layers.py`: the chain is folded and the result is equal to evaluating the original (an oracle, not a hand-written expectation); a chain of two is left intact; a non-provable chain is left intact; shadow changes nothing and `on` applies through a python fence.

Written, not yet run: the owner ordered every layer implemented before any test run.

## What else it touches

`layer_catalog.py` (one row), `features.py` and `layer_kit.LAYERS` (generated from the catalog), and one generic stage in
`more_layers.apply_more`. Nothing in routing, fingerprints or effort selection (board hard rule 1).
