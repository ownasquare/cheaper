# Tool batch (`tool_batch`)

Written 2026-12-21, revised 2026-12-24 against the owner text. Spec: `2026-12-21-gen-set-spec.md` §5, §7, §8. Lane tasks:
`specs/004-gen-set-conformance`, group TB. Group "Tools" in `layer_catalog.py`. Shared readers: `tool_layer_core.py`.

## What it does

SHADOW ONLY: `pre_forward` returns the caller's own body object in `shadow` and in `on`. From the history in the request it records

- **recommended pairs**: two tool names seen at least 2 times (a placeholder; `CHEAPER_TOOL_BATCH_MIN_SUPPORT`) either issued in
  the same assistant turn or called in neighbouring turns with no data dependence, and never seen dependent in either order;
- **turns that would be saved**: turn boundaries where an independent pair, seen that way at least 2 times, sat;
- counts: pairs seen, dependent pairs, pairs already issued in one turn (`co_issued_pairs`).

A pair only ever issued in one turn is recommended but adds no saved turn: it was already one turn. Pairs are logged as digests,
never as tool names, at most 100 per event (`recommended_kinds` counts all).

## Why merging calls stays with the harness

The model decides which tools to call and the client runs them. A proxy sees a finished call only when the client sends it back,
so it cannot add a second call to a turn or merge two turns without writing tool calls the model never made. The advice has no
reader yet: nothing in the tool-execution logic consumes the event.

## Dependence rule

B depends on the turn before it when a string or number of B's input occurs in any result or input of that turn. A value of one
or two characters must occur as a whole word or number (`7` matches `id: 7` and `item-7`, not `1700` or `3.7`); values with no
letter or digit, booleans and `null` are ignored. A result that is not readable (error, not plain text, unresolved call) makes
the whole next turn dependent. A user message with any non-blank text between two turns means they are not a pair; only the
presence of text is read.

**What it cannot see.** The rule is textual. A dependence through a side effect with no shared value (run a build, then read a
file the command line never named) is not detected, so a recommendation is not proof that two calls are safe to run together.
Short values such as `1` now match often, which drops pairs that are in fact independent. A harness that adds reminder text to
tool-result messages breaks those pairs too; how often is not measured.

## Spec conformance

Tests are in `tests/test_tool_batch_spec.py` unless named.

| Rule | Verdict | Evidence |
|---|---|---|
| §5.2 module `tool_batch.py` tracks pairs of tools called together without data dependence | fixed: pairs issued in one turn were never counted | `test_a_historically_co_issued_pair_is_recommended`, `test_a_co_issued_and_a_consecutive_sighting_add_up` |
| §5.2 when one of the pair is about to be issued, the second is included in the same turn if still pending | gap outside this lane: the gateway cannot make the model call a tool, and "pending" is not on the wire | `analyze` returns counts and digests only |
| §5.2 the decision is advisory to the existing tool-execution logic | narrower: advisory, but no channel carries it to that logic | `test_a_historically_co_issued_pair_is_recommended` (body unchanged in `on`) |
| §5.3 never applied when a data dependence is detected | fixed: ids under 3 characters, parallel calls, the reverse order, a skipped protected turn and a new request are now handled | `test_a_short_id_taken_from_the_result_is_a_dependence`, `test_using_one_parallel_result_makes_every_pair_with_that_turn_dependent`, `test_a_dependence_in_the_other_order_blocks_the_pair_too`, `test_a_turn_is_never_skipped_to_make_neighbours`, `test_calls_with_new_user_text_between_them_are_not_a_pair` |
| §5.3 unit test: a historically co-issued pair is batched, a dependent pair is not | fixed ("batched" means recommended) | `test_a_historically_co_issued_pair_is_recommended`, `test_a_dependent_pair_is_not_recommended_even_with_an_independent_sighting_beside_it` |
| §5.3 all batch recommendations are logged | fixed: the event named how many kinds, not which pair; narrower: at most 100 digests | `test_no_tool_name_input_result_or_user_text_reaches_the_event` |
| §7 phase two: needs historical co-occurrence tracking | narrower: the history is the request body, with no store across sessions | `_scan` |
| §7 tokens and dollars avoided as distinct categories in tagline and dashboard | N/A: books nothing, there is no honest token estimate (the saved replay depends on the provider cache) | `test_the_layer_books_no_tokens` |
| §8 no routing, fingerprint or effort code | conforms | only the four lane files changed |
| §8 kill switch | conforms | `test_every_off_switch_returns_the_callers_body_and_records_nothing` |
| §8 p95 up by no more than 200 ms | conforms: highest p95 measured 77.8 ms | see Latency |
| §8 savings attributed separately | N/A: books nothing | `test_the_layer_books_no_tokens` |
| §8 local-only constraints on expansion, collapsing and simplification | N/A: this layer rewrites nothing | |

## Gaps outside this lane

- No channel tells the harness or the model about a recommended pair, and no reader turns digests back into names.
- Pairs are not remembered across sessions; the history of one request is all there is.

## Switches, faults and privacy

Kill switch `CHEAPER_LAYER_TOOL_BATCH` = off|shadow|on (default off), `x-cheaper-layers-off`, `CHEAPER_LAYERS_DISABLE`. A wrong
shape or more than 2,000 tool blocks is a counted skip. Events carry counts and digests, never a name, input, result or text.

## Latency

Measured 2026-12-24 at `6af4affd` on an arm64 Mac (macOS 27.2.1, Python 3.11.0) that was running other jobs at the time:
`pre_forward` in shadow, 200 calls per size. The layer keeps no memo, so every call is cold. p95 in milliseconds:

| calls (with results) | 200-character results | 2,000-character results |
|---|---|---|
| 50 | 0.9 | 3.6 |
| 500 | 9.2 | 38.3 |
| 1,000 | 19.0 | 76.3 |

With eight calls issued per turn the p95 was 0.7 to 77.8 ms over the same sizes.

## Tests

`tests/test_tool_batch_spec.py` and the `tool_batch` cases of `tests/test_tool_layers.py` (unchanged). Run at `6af4affd`
(on `origin/dev`) with `test_attribution_classes.py`, `test_features.py` and `test_layers_endpoint.py`: `115 passed, 1 warning
in 1.53s`. Red proof: with the module from before this change, the new file gave `14 failed, 4 passed`.
