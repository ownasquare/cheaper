# freq_anneal

Written 2026-12-21, checked against the spec 2026-12-24. Kind `plan`, group Sampling, catalog row `freq_anneal`. Spec: section 3 of `2026-12-21-concat-set-spec.md` (also section C of `2026-12-21-owner-layer-specs-digest.md`). Engine: `2026-12-21-sampling-plan-engine.md`.

## What it does

Once a conversation has more than 6 user turns (counted from the request body; a message made only of tool results is not a turn) it records raising frequency_penalty by 0.03 per further turn, never past 1.

It is a planner: the planned value is `would_set` and **the request is never changed**. It measures how often a longer session would have had its penalty raised.

## Why it does not write

The Claude Messages API has no `frequency_penalty`. Checked 2026-12-24: the `/v1/messages` reference page matched `penalty` on 0 lines (control: `max_tokens` on 12), and Anthropic's OpenAI SDK compatibility page lists `frequency_penalty` as ignored. The gateway stage (`more_layers.apply_more`) runs layers for the Anthropic family only, so no route that reaches this layer accepts the field. The engine also refuses the write (`no_api_field`).

## Spec requirements

Proofs are in `test_freq_anneal.py` unless named.

| Spec requirement | Status | Proof |
| --- | --- | --- |
| Tracks the session turn count | met, stateless from the body | `test_turn_count_is_a_pure_function_of_the_body` (`test_sampling_plan_layers.py`) |
| Configurable threshold, then one step of 0.03 per turn | met | `test_short_session_keeps_its_penalty_and_each_later_turn_adds_one_step` |
| The increase is capped; never above 1.0 | met (fixed 2026-12-24) | `test_no_configuration_plans_a_penalty_above_one`, `test_a_lower_cap_holds_and_a_value_at_or_above_one_is_not_moved` |
| Long session gets a higher penalty, short does not | met, as a planned value | the step test above |
| The original penalty stays available for retry | met trivially: nothing is written and the caller's body is kept (`retry_body`). N/A for a retry loop: a grep of `app.py` and `more_layers.py` for `retry_body` did not match | `test_the_request_is_unchanged_byte_for_byte_and_the_original_stays_for_retry` |
| All anneal steps are logged | met as per-call events and `/api/v1/layers` counters (`freq_anneal.shadow`, `freq_anneal.skip:<reason>`). Each step's planned value is in the event only and is not persisted | `test_the_gateway_stage_records_it_under_its_own_name_and_books_no_saving` |
| Kill switch | met | `test_every_kill_switch_stops_the_layer_in_the_gateway_stage` |
| Savings attributed separately from routing | met: no ledger row and no saving under any name | the gateway stage test |
| p95 adds at most 200 ms | met; measured 0.09 ms p95 on the owner's Mac for a 401-message, 1.2 M character body | `test_the_layer_stays_far_inside_the_latency_budget_on_a_long_session` |
| Raise the penalty actually sent to the model | **N/A**: the field does not exist on the only family that reaches the layer | |

## Guardrails as built

- Defaults, verbatim from the owner: step 0.03, bound 1, 6-turn threshold. Overridable with `CHEAPER_FREQ_ANNEAL_STEP`, `CHEAPER_FREQ_ANNEAL_CAP`, `CHEAPER_FREQ_ANNEAL_TURNS`. A cap above 1 is read as 1 (`Spec.ceiling`); before 2026-12-24 `CAP=2` planned 1.62 on a 60-turn request.
- Baseline when the caller sent none: 0, an assumption (the Messages API documents no such field). Override with `CHEAPER_FREQ_ANNEAL_BASELINE`.
- The caller's own value wins (`skip:client_value`); a value already at the bound is `skip:at_bound`; `code_fix` and `code_gen` requests are withheld (`critical_class`), because code repeats tokens legitimately.
- Counts and values only in events; no prompt text. `est_tokens_avoided` is None: a sampling change has no measurable token counterfactual.

## Kill switch

`CHEAPER_LAYER_FREQ_ANNEAL` = off (default) | shadow | on (`on` behaves as shadow); header `x-cheaper-layers-off: freq_anneal`; `CHEAPER_LAYERS_DISABLE=1`.

## Not measured, not done

- No saving is claimed or measured. A penalty does not by itself shorten an answer.
- `post_usage` is **not** called in the gateway for this layer (`freq_anneal` is not in `layer_catalog.ADOPTED`), so no output-token comparison is collected. An earlier version of this doc said it was.
- No handler patch for a non-Anthropic route is delivered. The survey (section 3) named one; writing there needs the handler owner, one agreed sampling-field writer and a holdout showing output tokens fall.

## What it touches

`cli/assets/gateway/app/freq_anneal.py`, one catalog row in `layer_catalog.py`, and `sampling_plan.py`: an optional `Spec.ceiling` (default None, so the other planners are unchanged; only this layer passes it). Tests: `test_freq_anneal.py` and `test_sampling_plan_layers.py`. No routing, fingerprint, effort or `app.py` change. `presence_anneal` has the same "cap 1.0" wording and no ceiling; it is its owner's to change.

## Verification record (2026-12-24)

Commit ids are those after the `dev` history rewrite of 2026-12-24.

- Fix and tests: `84e94448`. Line references in `skip_reasons.json` and the previous record, landed at `acfb604c`.
- Proof of record is CI at `acfb604c` (run 51560098693): the gateway step ran 14667 passed, 18 failed. No failed test is in `test_freq_anneal.py`, `test_sampling_plan_layers.py` or `test_b4_sampling.py`. The Windows run passed.
- Compared by test name with the run on the preceding tip `b83aeb7e` (19 failed): the one name that is new is a 200 ms timing limit in `test_if_else_simplify_spec.py`, another layer's.
- `test_every_listed_reason_names_the_line_that_emits_it` is still red for ten stale `dead_code.py` references, not this layer's. The five `sampling_plan.py` references were checked by reading each cited line.
- The local run did not start on either attempt (`heavy-run` exit 75, memory pressure), so the mutation checks were **not run**. The one red control observed is the ceiling: before the fix, `CAP=2` planned 1.62.
