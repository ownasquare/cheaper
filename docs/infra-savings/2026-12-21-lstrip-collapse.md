# lstrip_collapse: local repeated string-lstrip collapsing

Written 2026-12-21 by the all-layers orchestrator thread against `origin/dev`. Spec: lstrip set, section 1. Module:
`cli/assets/gateway/app/lstrip_collapse.py` (thin module over `chain_fold.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_chain_fold_layers.py`. Ledger row:
`2026-12-21-all-layers-ledger.md`.

## What it does

A chain of three or more `.lstrip(...)` calls on one string is folded to one literal when the receiver is a str literal, or to one call when every link repeats the same pure arguments.

## Guardrails, as built

- Chains shorter than three links are skipped (`short_chain`).
- Only a str-literal receiver with plain literal arguments is evaluated; the folded text is used only when it is shorter than the chain it replaces.
- A non-literal receiver is collapsed only when the links are provably redundant (identical pure arguments); otherwise `not_provable`.
- A block where the rewrite would lose a comment is left alone (`comment`), and so is one where it would edit an f-string (`fstring`); every edit is re-parsed and compared with the expected tree (`verify_failed` otherwise).
- One request scans at most 100,000 characters of text holding `.lstrip`, counted in request order (`request_budget`), so the added time stays bounded and a turn's earlier blocks get the same decision every time.
- Text outside a python-tagged fence, tool results and assistant turns are never read; the `x-cheaper-literal` header skips a request.

## Kill switch and toggles

`CHEAPER_LAYER_LSTRIP_COLLAPSE` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the
request header `x-cheaper-layers-off: all|lstrip_collapse` turns it off for one request. The Features tab of the gateway dashboard,
`GET/PUT /api/v1/features`, the desktop Features panel and the web admin Features page all list it from one catalog row in
`layer_catalog.py` and read and write the same state. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

The gateway has no tokenizer: the saving is `chars / 3.5` and the event names its basis (`chars_over_3.5_no_tokenizer`). It is
an estimate and is booked as `tokens avoided`, a separate category from routing savings (spec section 7). No prompt text is
recorded, only counts and sizes. The measured ceiling on real traffic has not been taken: this layer ships default-off and
shadow-first, and the earlier lanes' step-zero measurements on this repo's own Python (zero or near zero for most of these
constructs) are the reason it is not on by default.

## Tests

`lstrip_collapse` in `test_chain_fold_layers.py`: the chain is folded and the result is equal to evaluating the original (an oracle, not a hand-written expectation); a chain of two is left intact; a non-provable chain is left intact; shadow changes nothing and `on` applies through a python fence.

Spec conformance tests: `cli/assets/gateway/tests/test_lstrip_collapse_spec.py` (below).

## What else it touches

`layer_catalog.py` (one row), `features.py` and `layer_kit.LAYERS` (generated from the catalog), and one generic stage in
`more_layers.apply_more`. Nothing in routing, fingerprints or effort selection (board hard rule 1).

## Spec conformance (2026-12-23)

Audit of the shipped layer against sections 1 and 8 of `2026-12-21-lstrip-set-spec.md`, on CPython 3.11.0. "Test" names are in
`test_lstrip_collapse_spec.py`. Line numbers are at the commit that added this section.

| Promise | Verdict | Evidence |
|---|---|---|
| 1.2 `lstrip_collapse.py` detects chains of lstrip calls | holds | `chain_fold.make_transform("lstrip")`; nested calls on one expression only, never separate `s = s.lstrip()` statements |
| 1.2 rewritten as a single lstripped literal when all arguments are pure | holds, narrowly | a literal receiver is folded (`chain_fold.py` `_fold_value`); a name keeps one call when every link has the same arguments. Different arguments on a name are left alone: `'baab'.lstrip('a').lstrip('b')` is `'aab'`, `.lstrip('ab')` is `''` |
| 1.2 the original chain remains in the local cache | **fails as written, not changed** | the memo (`code_layer.py` `_memo_put`) keeps the rewritten text, not the original, and the model cannot ask a proxy for anything. The client still holds its own original. Adding a store of originals would hold prompt text with no reader |
| 1.3 chains shorter than three are skipped | holds | `MIN_CHAIN = 3` |
| 1.3 content marked as needing the original form is skipped | holds, per request | header `x-cheaper-literal`. There is no in-content marker |
| 1.3 a unit test asserts collapsed and left intact | holds | `test_a_chain_of_three_is_collapsed_and_a_chain_of_two_is_left_intact` |
| 1.3 all collapses are logged with tokens saved | holds for applied calls that succeed | ledger row with `tokens_avoided` and `dollars_avoided`; a shadow run and a failed call book nothing (`more_layers.py` `flush_code`) |
| "A rewrite is proved before it is applied" (module doc) | **failed, fixed** | a fold over a multi-line chain deleted the comments inside it; `f"{x.lstrip().lstrip().lstrip()=}"` printed a different label and value |
| 8 kill switch | holds | env value, `CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off`; unknown values read as off |
| 8 under 200 ms p95 added | **failed, fixed** | before: a cold request of 231 kB of dense chains measured p95 311 ms and 926 kB measured 1,486 ms. After the 100,000-character request budget: 92 ms and 87 ms on the same bodies (`lk.timed`, load average about 34). Warm (memo hit) under 1 ms |
| 8 tokens and dollars avoided are separate fields, not blended into routing | holds | `layer_events` columns; nothing is written to `decisions` |
| 7 shown in the peek tagline and dashboard | unverified | not checked for this layer, and neither file was edited |
| 8 local only | holds | the three modules import only the standard library and gateway modules that do no network I/O |
| 8 no routing, fingerprint or effort code touched | holds | same import list; this change edits this layer's module, test and doc |
| No prompt text stored | holds for disk and logs | events and ledger carry counts. The bounded in-memory memo holds rewritten block text |

Limits not fixed: a dotted-name argument that is a property runs code on each link; a receiver that is not a `str` or `bytes`
is assumed to have an idempotent `lstrip`. The comment and f-string faults are in the shared `chain_fold.py`, so
`rstrip_collapse`, `ljust_collapse`, `rjust_collapse` and `center_collapse` very likely share them (inferred, not run).

Mutation check: `cli/assets/gateway/scripts/lstrip_collapse_mutations.py` (works on a temporary copy).

Test status (2026-12-24): run on fmp-2022-1 (CPython 3.11, `/usr/local/bin/python3`) at `c9a95fd6`: 84 passed over
`test_lstrip_collapse_spec.py`, `test_chain_fold_layers.py`, `test_code_layer.py`, `test_layer_adoption.py` and
`test_layers_endpoint.py`; the mutation check control passed 26 and caught 14 of 14 mutants. Earlier attempts did not run
(this Mac had no room; the FMP's default `python3` has no pytest). The before-and-after p95 figures above were measured with
plain Python on this Mac, not by that run.
