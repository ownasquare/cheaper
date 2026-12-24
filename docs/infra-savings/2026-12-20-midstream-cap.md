# Layer 1: `midstream_cap`, an observer (it never cuts a stream)

Date: 2026-12-20. Branch `wt/midstream-cap`. Step zero, with a verdict on every premise of the spec's section 1:
[midstream-cap-feasibility](2026-12-20-midstream-cap-feasibility.md). **Read that first.** The short version: the spec's
mechanism (lower `max_tokens` or inject a stop sequence mid-stream) is false, because a request is fixed once sent, and
whether the provider stops billing output at a disconnect is unverified. So this change claims no saving and cuts nothing.

## What it is for

The sentinel (`terminate_shadow`) records, for any streamed text answer, how much text came after the moment a closing
code fence and a restating tail were both seen. That population includes answers to requests that carry `tools`, which a cut
could never touch (a `tool_use` block may follow the fire point). `midstream_cap` records the same result for the **cappable
subset only**, so its number covers only what a cut could ever act on. Nothing displays it yet: `Metrics.layer_shadow_summary` has no
caller, so reading it takes a Python shell (`/api/v1/layers` shows counters and row counts).

## What changed

| File | Change |
|---|---|
| `cli/assets/gateway/app/midstream_cap.py` | New. `plan_cap` (request-side gates), `pre_forward`, `post_usage`. No detector of its own. |
| `cli/assets/gateway/app/more_layers.py` | Imports it, adds `midstream_cap` to the modes read per request, calls `pre_forward` on the ORIGINAL body and `post_usage` in `on_complete` before the cache, budget and other post steps. `body` is never rebound and nothing is returned from the layer. |
| `cli/assets/gateway/app/layer_kit.py` | `LAYERS` gains `midstream_cap` (one line). |
| `cli/assets/gateway/app/features.py` | One `Feature` row (group Output length, states off and shadow, live, wired). |
| `tests/test_midstream_cap.py`, `test_midstream_cap_seam.py`, `test_midstream_cap_route.py` | The proof; the route file drives the real `/v1/messages` handler, sniffer and sentinel. |
| `test_layer_kit.py`, `test_features.py`, `test_features_api.py`, `test_layers_endpoint.py` | Pins updated when first written. Later sibling changes replaced them with derived checks, so the registry row is pinned in `test_midstream_cap.py`. |

**No `app.py` hunk, so there is no decide-path patch and no cover note.** The hook is in `more_layers.py`. `_forward` fills
`usage["shadow_terminate"]` before it calls `_record`, and `_record` hands the same dict to `_more_done`
(`test_midstream_cap_route.py` exercises this through the real route).

## Known limit: the class gate

`code_fix` and `code_gen` are eligible although `task_class.py` calls them critical and other layers stand down on them: this
layer changes nothing, and code answers are where a fence appears. A real cut would have to revisit that. A prompt such
as "explain why this test fails" classifies as `code_fix`, so it is eligible. Only eligible requests get a row, so
skipped classes cannot be re-cut from the rows (they are counted by reason only).

## Known limit: a recap after the first code block fires the rule

The sentinel's two signals are not independent (the tail is judged only after a fence closes). An answer with a code block,
a recap of what came before, and then new sections fires the rule, so `would_fire` and `tokens_after_est` can count valid
trailing content. `test_known_limit_...` pins this. It is one reason nothing here cuts.

## Speed

This layer adds no per-chunk work: one environment lookup, a request-side gate and one dict copy per eligible request.
Each eligible stream also writes one ledger row, synchronously, at stream end (a second insert beside `terminate_shadow`'s);
that write is **not timed** and can wait on a locked database. The tests bound `plan_cap` and `post_usage` (with a stub ledger) at a tenth of the 200 ms budget. A latency bench on the FMP host at `6f58d84e` measured `plan_cap` at p95 0.15 ms on a 1 KB prompt and 0.87 ms on 6 KB and 100 KB prompts, and the reused sentinel at about 1 µs per 40-character delta. It did not time the ledger write.

## Proof and status

Run on 2026-12-24 on the FMP host at `6f58d84e` (Python 3.11):

- 51 importer-derived test files: 2838 passed, 1 xfailed, 2 failed. Both failures are in `test_session_tool_share.py` and fail identically at `34938ab9`, the commit before this layer's last three, so those three commits did not cause them. The cause is `e41749a1` (`session_tool_share`): its name cleaner turns the `"?"` placeholder into `"_"`.
- Mutation check: 20 of 20 mutants turn their named test red (control: 1490 passed).
- Not verified: the layer has no real shadow traffic yet, and nothing has been run against a live provider.

Mutants (each guard broken in a scratch copy, then restored):

| Mutant | Test that went red | Red |
|---|---|---|
| has_tools guard removed | `test_midstream_cap.py::test_each_request_guard_skips_with_its_own_reason` | 3 |
| thinking guard removed | `test_midstream_cap.py::test_each_request_guard_skips_with_its_own_reason` | 2 |
| stream guard removed | `test_midstream_cap.py::test_each_request_guard_skips_with_its_own_reason` | 1 |
| tool_result guard removed | `test_midstream_cap.py::test_a_tool_result_turn_a_missing_user_turn_and_a_bad_shape_are_skipped` | 1 |
| class guard removed | `test_midstream_cap.py::test_long_form_and_unknown_classes_are_skipped` | 3 |
| long-form classes made eligible | `test_midstream_cap.py::test_long_form_and_unknown_classes_are_skipped` | 3 |
| hypothetical booked as avoided | `test_midstream_cap.py::test_a_row_always_stores_zero_avoided_and_keeps_the_hypothetical_in_detail` | 5 |
| ineligible request still recorded | `test_midstream_cap.py::test_each_request_guard_skips_with_its_own_reason` | 7 |
| missing sentinel result not skipped | `test_midstream_cap.py::test_no_sentinel_result_means_no_row_and_a_counted_skip` | 2 |
| ledger failure not swallowed | `test_midstream_cap.py::test_a_failing_ledger_write_is_counted_and_never_raised` | 2 |
| per-request kill header ignored | `test_midstream_cap.py::test_the_kill_switches_turn_it_off_per_request_and_for_the_process` | 1 |
| on differs from shadow | `test_midstream_cap.py::test_on_behaves_exactly_like_shadow_and_never_returns_or_edits_a_body` | 1 |
| sentinel dict mutated in place | `test_midstream_cap.py::test_a_row_always_stores_zero_avoided_and_keeps_the_hypothetical_in_detail` | 2 |
| hook handed the rewritten body | `test_midstream_cap_seam.py::test_it_is_handed_the_original_body_not_the_one_a_budget_hint_rewrote` | 1 |
| hook runs after the other layers | `test_midstream_cap_seam.py::test_a_later_layer_failing_cannot_skip_this_row` | 1 |
| unreported-usage guard removed | `test_midstream_cap_seam.py::test_unreported_usage_writes_nothing` | 2 |
| hook never called in on_complete | `test_midstream_cap_seam.py::test_shadow_returns_the_callers_own_body_and_headers_and_writes_one_zero_saving_row` | 10 |
| layer missing from LAYERS | `test_midstream_cap_seam.py::test_shadow_returns_the_callers_own_body_and_headers_and_writes_one_zero_saving_row` | 32 |
| registry says unwired | `test_midstream_cap.py::test_the_registry_row_is_live_wired_off_by_default_and_honest_about_the_sentinel` | 1 |
| prefill guard removed | `test_midstream_cap.py::test_an_assistant_prefill_after_the_user_turn_is_skipped` | 1 |

The first run scored 19 of 20 because the script expected `test_features` to catch "registry says unwired"; the registry test in `test_midstream_cap.py` caught it. The expectation was corrected and that run repeated.

## The request-side gates (each is a test, with a positive control)

| Skip reason (counter `midstream_cap.skip:<reason>`) | Why a cut could not be considered |
|---|---|
| `provider`, `shape` | Anthropic Messages only. |
| `not_streaming` | The sentinel only runs on a stream. |
| `has_tools` | A `tool_use` block may follow the fire point; cutting would drop it. |
| `thinking` | `max_tokens` includes thinking; the sentinel does not see thinking text. |
| `tool_result_turn`, `no_user_turn` | A step in an agent loop, nothing to classify, or an assistant prefill follows the user turn. |
| `class_long_form_or_unknown` | `explain`, `review` and `default` are treated as long-form or unknown. Eligible: `summarize`, `code_fix`, `code_gen`. **This marking is my judgement, not a measurement**; the class is on every row. |

## What it records

One `layer_events` row per eligible request that finished with usage reported: `layer = "midstream_cap"`,
`tokens_avoided = 0`, `tokens_spent = 0`, `basis = "shadow_estimate"`, and in `detail` the sentinel's result unchanged
(`status`, `reason`, `fences`, `chars_total`, `fire_char`, `chars_after`, `tokens_after_est`, `output_tokens`) plus
`task_class`, `mode` and `tokens_after_basis = "chars_after_div_4"`. Because the shape is the sentinel's,
`Metrics.layer_shadow_summary("midstream_cap")` reads it with no change (tested). `tokens_avoided` is 0 on purpose: nothing
was cut, so no dollar figure and no layer-savings figure can include a row (tested, with a mutant that books the hypothetical).
`on` behaves exactly as `shadow` (tested): there is no cut to turn on.

## Configuration (off by default)

| Variable | Meaning |
|---|---|
| `CHEAPER_LAYER_MIDSTREAM_CAP` | `off` (default) or `shadow`; an env value of `on` is read as shadow. Read per request, so the Features tab changes it live. |
| `CHEAPER_LAYER_TERMINATE_SHADOW` | **Required.** The sentinel is read once at gateway start; without it this layer records nothing and counts `skip:no_sentinel`. |
| `CHEAPER_LAYERS_DISABLE=1`, header `x-cheaper-layers-off: midstream_cap` (or `all`) | The kill switches, global and per request (tested). |

To read it: `GET /api/v1/layers` (`counters.more`, keys `midstream_cap.watch`, `midstream_cap.skip:*`,
`midstream_cap.observe:<status>`, `midstream_cap.recorded`) and `Metrics.layer_shadow_summary("midstream_cap")`.
Counters reset on restart.
