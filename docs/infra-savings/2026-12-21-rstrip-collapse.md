# rstrip_collapse: local repeated string-rstrip collapsing

Written 2026-12-21 by the all-layers orchestrator thread against `origin/dev`. Spec: rstrip set, section 1. Module:
`cli/assets/gateway/app/rstrip_collapse.py` (thin module over `chain_fold.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_chain_fold_layers.py` and `test_rstrip_collapse_spec.py` beside it. Ledger row:
`2026-12-21-all-layers-ledger.md`.

## What it does

A chain of three or more `.rstrip(...)` calls on one string is folded to one literal when the receiver is a str literal, or to one call when every link repeats the same pure arguments.

## Guardrails, as built

- Chains shorter than three links are skipped (`short_chain`).
- Only a str-literal receiver with plain literal arguments is evaluated; the folded text is used only when it is shorter than the chain it replaces.
- A non-literal receiver is collapsed only when the links are provably redundant (identical pure arguments); otherwise `not_provable`.
- A fold that would drop a comment or edit an f-string, and any block whose `.rstrip` code is marked `# keep`, is refused whole; a comment or backslash inside a cut region leaves that chain alone; every edit is re-parsed and compared with the expected tree (`verify_failed` otherwise).
- One request scans at most 100,000 characters and 1,200 `.rstrip` uses (`request_budget`).
- Text outside a python-tagged fence, tool results and assistant turns are never read; the `x-cheaper-literal` header skips a request.

## Kill switch and toggles

`CHEAPER_LAYER_RSTRIP_COLLAPSE` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the
request header `x-cheaper-layers-off: all|rstrip_collapse` turns it off for one request. The Features tab of the gateway dashboard,
`GET/PUT /api/v1/features`, the desktop Features panel and the web admin Features page all list it from one catalog row in
`layer_catalog.py` and read and write the same state. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

The gateway has no tokenizer: the saving is `chars / 3.5` and the event names its basis (`chars_over_3.5_no_tokenizer`). It is
an estimate and is booked as `tokens avoided`, a separate category from routing savings (spec section 7). No prompt text is
recorded, only counts and sizes. The measured ceiling on real traffic has not been taken: this layer ships default-off and
shadow-first, and the earlier lanes' step-zero measurements on this repo's own Python (zero or near zero for most of these
constructs) are the reason it is not on by default.

## Tests

`rstrip_collapse` in `test_chain_fold_layers.py`: the chain is folded and the result is equal to evaluating the original (an oracle, not a hand-written expectation); a chain of two is left intact; a non-provable chain is left intact; shadow changes nothing and `on` applies through a python fence.

`test_rstrip_collapse_spec.py` holds the conformance tests; results are in "Spec conformance" below.

## What else it touches

`layer_catalog.py` (one row), `features.py` and `layer_kit.LAYERS` (generated from the catalog), and one generic stage in
`more_layers.apply_more`. Nothing in routing, fingerprints or effort selection (board hard rule 1).

## Spec conformance (2026-12-24)

Audit of the layer as shipped at `daa72576` against sections 1 and 8 of `2026-12-21-rstrip-set-spec.md`, with the fixes made
in `rstrip_collapse.py`. Test names are in `test_rstrip_collapse_spec.py`. Where this section and "Guardrails, as built"
disagree, this section is right: the shared fold did not protect a comment inside a folded literal chain.

| Requirement | What the code does now | Gap / verdict | Test that would fail |
|---|---|---|---|
| 1.2 three or more `.rstrip` calls become one literal when every argument is pure | nested calls on one expression only, never separate `s = s.rstrip()` statements. A str literal with literal arguments is evaluated and replaced when the result is shorter. A name with the same pure arguments on every link keeps one call. An argument that is a call is left alone | holds, narrowly: different arguments on a name are left alone (`not_provable`) | `test_a_chain_of_three_is_collapsed_and_a_chain_of_two_is_left_intact`, `test_identical_pure_arguments_on_a_name_collapse_to_one_call`, `test_an_impure_argument_leaves_the_chain_alone` |
| 1.3 chains shorter than three are skipped | `chain_fold.MIN_CHAIN = 3` | holds | `test_a_chain_of_three_is_collapsed_and_a_chain_of_two_is_left_intact` |
| Each call keeps its own meaning | links are evaluated in order and never merged: `'xabb'.rstrip('a').rstrip('b')` is `'xa'`, while `.rstrip('ab')` is `'x'` | holds; the shared fold already did this | `test_links_with_different_arguments_are_evaluated_in_order_never_merged` |
| The rewrite loses nothing else in the block | a fold that would drop a comment (`comment`) or change an f-string (`fstring`) refuses the whole block | **failed, fixed**: a `# keep me` inside a multi-line literal chain was deleted, and `f"{'ab  '.rstrip().rstrip('a').rstrip()=}"` became `f"{'ab'=}"`, which prints a different label | `test_a_comment_inside_a_multi_line_chain_keeps_the_chain`, `test_an_f_string_is_never_edited` |
| 1.3 content marked as needing the original form is skipped | per request: header `x-cheaper-literal`. In content: a `# keep` comment on the lines of a statement that calls `.rstrip`, or in the comment lines directly above it, refuses the whole block (`keep`) | header holds; **in-content mark failed, fixed**: a `# keep` above the statement was ignored | `test_content_marked_as_needing_the_original_form_is_not_touched`, `test_a_keep_comment_on_or_directly_above_the_chain_leaves_the_block_alone` |
| 1.2 the original chain remains in the local cache | the memo (`code_layer._memo_put`) holds the rewritten text, not the original; the client still holds its own original | **not met as written, not changed**: a store of originals would hold prompt text that nothing reads | none |
| 1.3, 8 collapses are logged with tokens saved, attributed separately | an applied rewrite on a call that succeeds books one row under `rstrip_collapse` (`more_layers.flush_code`), with tokens and dollars in separate fields. Shadow runs and failed calls book nothing | holds; the token count is an estimate (characters / 3.5) | `test_an_applied_collapse_is_logged_with_tokens_and_dollars_apart_from_routing`, `test_a_shadow_run_and_a_failed_call_log_no_saving` |
| 8 kill switch | `CHEAPER_LAYER_RSTRIP_COLLAPSE`, `CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off`; unknown values read as off | holds | `test_every_kill_switch_leaves_the_body_alone_and_records_nothing` |
| 8 under 200 ms added at p95 | one request scans at most 100,000 characters of text holding `.rstrip` and at most 1,200 `.rstrip` uses in it, counted in request order (`request_budget`); the f-string check runs only when a block has an f-string, so an appended turn does not change what happened to earlier text | **failed, fixed**: a cold request of 16 blocks of 1,700 chains (about 900 kB) took 865 to 1,071 ms at load average 14 to 23. A character limit alone was not enough: CI measured 327 ms at p95 on commit `0fd6380d`, so the call limit and the precheck were added. After them: p95 50.7 ms on an Intel/FMP worker (`lk.timed`, 10 cold runs, 16 blocks) at commit `04ccfe7f` | `test_a_cold_request_of_900k_characters_adds_less_than_200_ms_at_p95`, `test_one_request_scans_a_bounded_amount_and_an_appended_turn_keeps_the_earlier_bytes`, `test_each_request_budget_stops_the_second_block` |
| 8 local only; no routing, fingerprint or effort code | the module imports the standard library, `chain_fold` and `code_layer` only | holds | `test_the_layer_imports_nothing_from_routing_and_nothing_that_leaves_the_machine` |
| 7 shown in the peek tagline and dashboard | not checked for this layer | `unverified` | none |

**Limits, not fixed**

- A dotted-name argument that is a property runs its code once per link, so a collapse runs it fewer times.
- A receiver that is not a `str` or `bytes` is assumed to have an idempotent `rstrip`.
- The guards refuse the whole block, so other chains in it are left alone too. `# keep` matches any comment starting with
  that word, and on a compound statement whose header calls `.rstrip` it covers the whole body.
- One text over 100,000 characters, or with more than 1,200 `.rstrip` uses, is never rewritten in a request.
- The comment and f-string faults are in the shared `chain_fold.py`, which this lane does not edit. `lstrip_collapse` has its
  own guards; `ljust_collapse`, `rjust_collapse` and `center_collapse` very likely share the faults (inferred, not run).

**Scope.** Who: the rstrip_collapse lane; it affects anyone who turns the layer on (default off). What and where:
`rstrip_collapse.py`, its new test file and this doc; not `chain_fold.py`, `code_layer.py` or anything in routing. When: before
the request is forwarded, in `shadow` or `on`. Why: the shared fold could change what a block says or prints, and one request
could add about a second. Rollback: the kill switch, or revert the commit.

**Acceptance criteria.** Every test named above passes, as does `test_chain_fold_layers.py`.

**Results (commit `04ccfe7f`, Python 3.11.0).** `test_rstrip_collapse_spec.py`, `test_chain_fold_layers.py` and
`test_features.py`: 109 passed. Mutation check on a temporary copy, one guard removed at a time, each turned a named test
red: chain minimum, `keep`, comment, f-string and request budget. Not run against the module at the earlier commit, not run:
the whole gateway suite, and the peek tagline or dashboard display.

**Definition of done.** Met for the module, tests and this doc on `origin/dev`; the cache row and the display row stay
reported as not met and not verified.
