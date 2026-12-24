# match_simplify: Constant match simplification (match_simplify)

Written 2026-12-21 by the constant-branch layer thread; conformance check added 2026-12-24 by the generator-set lane.
Spec: `2026-12-21-gen-set-spec.md`, section 6 (with sections 7 and 8). The layer's catalog row still names the older
"match set, section 1". Module: `cli/assets/gateway/app/match_simplify.py`, a thin module over `const_branch.py`,
`const_rules.py`, `const_eval.py`, `const_scope.py` and `code_layer.py`. Engine doc: `2026-12-21-const-branch-engine.md`.

## What it does

A match statement over a pure-constant subject keeps the body of the first case whose single literal (or `_`) pattern
matches with no guard or a constant-true one, dedented; with no match it is removed. Any other pattern before the match
leaves it alone. Needs Python 3.10+ syntax. A code block under 80 tokens (280 chars) is skipped.

## Why

A match on a constant has one possible outcome, so the model need not read the syntax and the other cases and decide it
again. That is fewer input tokens, and the program behaves the same.

## How

Cases are tried in order: a literal value pattern (`==`), a singleton (`is`) or `_`. A pattern that fails never has its
guard read. The selected body replaces the statement. If every case is a literal form and none matches, the statement is
removed (`pass` if it was the only statement of its block). Cases after the selected one are dropped without their
patterns being inspected, because Python never evaluates them.

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. A block without `"match "`
  is not looked at.
- Only a PURE CONSTANT (`const_eval`: literals and operators on them, no names, calls or attributes, never an operation
  that would raise) decides anything.
- Every edit is exact-span text, re-parsed and compared with the expected tree; any mismatch leaves the code alone
  (`verify_failed`).
- A dropped case that bound a name used elsewhere, or held `yield`, `await`, `global` or `nonlocal`, is refused
  (`scope_effect`).
- Capture, sequence, mapping, class, dotted-name and `|` patterns are `unsupported_pattern` for this layer; a
  non-constant guard on the matching case is `guard`.
- A case body written on the `case` line is left alone (`inline_body`). Comments in dropped cases are lost.

## Spec conformance

`T:` names a test in `cli/assets/gateway/tests/test_match_simplify_spec.py`. All of them passed on 2026-12-24 (see Tests).

| Spec rule | Status | Evidence |
|---|---|---|
| 6.2 A `match_simplify.py` module identifies match statements with constant patterns | narrower: the SUBJECT must be a pure constant too, because constant patterns over a variable decide nothing | T: `test_a_non_constant_match_is_left_intact` |
| 6.2 Every match statement in Python code is found | narrower: `match(x):` written without a space is not looked at in a request. The needle is `"match "`; adding `match(` would send every `re.match(` block through a parse | T: `test_match_written_without_a_space_is_not_looked_at_in_a_request` |
| 6.2 The matching case is kept; match syntax and other cases are removed | conforms; with no match the statement is removed | T: `test_a_constant_match_keeps_only_the_matching_case`, `test_no_matching_literal_case_removes_the_statement` |
| 6.2 The original statement remains in the local cache | narrower: only the rewritten result is memoized (`CodeLayer._memo_put`), and the wire has no route for the model to ask a proxy for the original | `code_layer.py` module docstring |
| 6.3 Skipped for non-constant patterns | conforms for patterns up to and including the selected case; narrower than "all patterns constant" for later cases, which are dead code | T: `test_a_non_constant_match_is_left_intact`, `test_constant_guards_are_decided_and_cases_after_the_hit_may_be_non_constant` |
| 6.3 Skipped for blocks under 80 tokens | conforms: "block" is the fenced code block, at 280 characters (chars / 3.5). A small match in a long block is still simplified | T: `test_the_floor_is_280_characters_which_is_80_tokens_at_chars_over_3_5`, `test_the_floor_is_applied_to_the_code_block_not_the_match_or_the_message` |
| 6.3 A unit test for constant and non-constant | conforms | the two tests in the 6.2 rows |
| 6.3 All simplifications logged with tokens saved | conforms: event and ledger row carry an estimate and its basis; a shadow call, or one without provider-reported usage, books no row | T: `test_the_event_and_the_row_carry_the_tokens_saved_apart_from_routing`, `test_a_call_without_provider_reported_usage_books_nothing` |
| 7 Match simplification ships first, local and measurable | conforms: built and wired; off by default | T: `test_the_layer_is_registered_and_off_by_default` |
| 7 What it says about the other five layers | N/A: not this lane | |
| 7 Tokens and dollars avoided as distinct categories in the tagline and dashboard | gap outside this lane (below) | `LAYER_BASES` in `cli/src/peek/tagline.js` |
| 7 Never blended into routing savings | conforms | T: `test_the_event_and_the_row_carry_the_tokens_saved_apart_from_routing` |
| 8 No routing, fingerprint or effort code is modified | conforms | the module imports only `code_layer`, `const_branch`, `const_rules` |
| 8 Every layer has a kill switch | conforms | T: `test_every_kill_switch_returns_the_callers_body_with_no_event` |
| 8 No more than 200 ms added p95 | fixed for separate matches (under 50 ms at 60,000 characters); **gap** for 40 name-binding matches in one 60,000-character function | Latency tables; T: `test_independent_matches_are_edited_without_a_parse_per_edit` in `test_const_branch_batch.py` |
| 8 Savings are attributed separately | conforms: rows are under `match_simplify` | T: `test_with_both_on_one_match_is_edited_once_and_booked_once` |
| 8 Local only | conforms: a pure text transform in the gateway, no call out | `code_layer.py` |

## With match_const_simplify also on: edited or booked twice?

The two layers share one rule (`const_rules.make_match_rule`) and `match_const_simplify` also accepts `|` patterns.
The tests named here passed on 2026-12-24.

- **Both on: no.** `match_simplify` runs first (row order in `layer_catalog.py`, `for _name in code_modes` in
  `more_layers.py`), and the second layer reads the rewritten body. One match gives one edit and one row, under
  `match_simplify`. An `|` pattern goes only to `match_const_simplify`. Two different matches give one row each, and
  together no more than the text removed.
- **Both shadow: counted twice.** Each layer reads the unchanged body, so both events carry the same estimate for the
  same match. No ledger row is written. A reader who adds shadow estimates across the two layers overstates the saving.
- **`match_simplify` shadow, `match_const_simplify` on:** one row, under `match_const_simplify`, plus a shadow claim
  from `match_simplify` for the same tokens.
- **Both on can save less than the second layer alone.** If the first edit takes a block under 280 characters, the
  second skips it (`short_block`) and an `|` match stays. T:
  `test_the_first_edit_can_take_a_block_under_the_second_layers_floor`.

## Python before 3.10

A block holding a `match` statement fails `ast.parse` there and is counted as `parse`; the rule also returns nothing
when `ast.Match` is missing. T: `test_without_match_support_the_source_comes_back_unchanged` (patches the latter). No
interpreter older than 3.10 was run. CI uses 3.11.

## Gaps outside this lane

- The ledger basis `chars_over_3.5_no_tokenizer` is missing from `LAYER_BASES` in `cli/src/peek/tagline.js` and from
  `LS_BASES` in `dashboard.html`, so by reading the tagline prints no dollars for this row (noted by the dispatcher;
  not checked again here).
- Shadow estimates overlap between `match_simplify` and `match_const_simplify` (above); the fix would be in the shared
  stage.
- `const_scope._binds_here` evaluates `ast.MatchAs` and `ast.MatchStar` without a version guard (`const_expr.py` also
  names them). By reading, on Python below 3.10 a constant-branch layer whose edit reaches that line would count
  `error` and rewrite nothing. It fails closed. Not run.
- The catalog row's `spec` field names "match set, section 1" (only its `summary` is this lane's to edit).

## Kill switch and toggles

`CHEAPER_LAYER_MATCH_SIMPLIFY` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off
and the request header `x-cheaper-layers-off: all|match_simplify` turns it off for one request. The Features tab,
`GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`.
Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as
`tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists
yet; real code rarely has constant conditions, which is why the layer is default-off and shadow-first.

## Latency

Measured 2026-12-24 on `FMP-2022-1` (arm64, Python 3.11.0) at `cd504ad9`: `pre_forward` with the layer `on`, one fenced
block, memo cleared before each of 200 calls.

| Block characters | Constant matches | p50 ms | p95 ms |
|---|---|---|---|
| 5,000 | 1 | 3.4 | 5.0 |
| 20,000 | 1 | 13.6 | 16.9 |
| 60,000 | 1 | 44.3 | 48.0 |
| 5,000 | 20 | 45.6 | 46.8 |
| 20,000 | 40 | 371.7 | **384.1** |
| 60,000 | 40 | 1174.3 | **1204.8** |

**That table is the old engine.** It was over the 200 ms budget with many matches, because the engine re-parsed the
whole block after every edit. `const_branch` now batches the two match rules' edits (see
`2026-12-21-const-branch-engine.md`, "Batched edits"). Same machine and method, at `3a5dca26`:

| Block characters | Constant matches | p95 ms |
|---|---|---|
| 5,000 | 1 / 20 / 40 | 3.6 / 3.6 / 3.8 |
| 20,000 | 1 / 40 | 15.3 / 15.3 |
| 60,000 | 1 / 40 | 44.7 / 45.4 |

**One shape is still over the budget.** With all 40 matches inside one function and every case binding a name, p95 was
42.8 ms at 5,000 characters, 185.8 ms at 20,000 and **626.4 ms at 60,000**. By reading, not profiling, the cause is
`const_scope.dead_region_ok`, which walks the whole enclosing function once per edit. It was not changed. All of these
are made-up blocks on one machine; no real traffic was measured.

## Tests

On `FMP-2022-1`, 2026-12-24.

- At `cd504ad9` (before the batching), the two layer files plus `test_attribution_classes.py`, `test_features.py` and
  `test_layers_endpoint.py`: `172 passed, 1 warning`.
- Red proof: with `MIN_BLOCK_CHARS = 279`, the spec file gave `2 failed, 43 passed`, both floor tests. Restored.
- After the batching: see `2026-12-21-const-branch-engine.md`, "Batched edits".
- At `3a5dca26`: `test_const_branch_batch.py`, `test_attribution_classes.py`, `test_features.py` and
  `test_layers_endpoint.py` gave `79 passed, 1 warning`.
- Red proof for the parse-count test: in a temporary copy without `rule.batch_node`, the batch file gave
  `4 failed, 8 passed` (parse counts of 81 and 82 where at most 4 are allowed).

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing,
fingerprints or effort.
