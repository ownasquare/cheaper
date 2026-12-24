# temp_anneal

Written 2026-12-21. Kind `plan`, group Sampling, catalog row `temp_anneal`. Spec: §3, §7 and §8 of `2026-12-21-gen-set-spec.md` (the owner's text). Engine: `2026-12-21-sampling-plan-engine.md`.

## What it does

Once a conversation has more than 6 user turns (counted from the request body) it records moving temperature by -0.02 per further turn, never past 0.1. **Nothing is applied today:** no caller lets it write, so every request goes out as the client sent it.

The planned value is `would_set`; the caller's own value always wins (`skip:client_value`), a value already at the owner bound is `skip:at_bound`, and `code_fix`/`code_gen` requests are withheld (`critical_class`) as in every other layer. `temperature` is a Messages-API field, so in `on` with `allow_write=True` (nothing passes it today) the layer can write it, but only through the temp_adapt legality gate: API version 2023-06-01, a model its sampling table lists, no thinking, and never beside the other of temperature and top_p. Otherwise it records `write_blocked`.

## Guardrails as built

- The step (-0.02) and the floor (0.1) are the owner's. The 6-turn threshold is ours, a placeholder: §3.2 says only "configurable". Each is overridable with `CHEAPER_TEMP_ANNEAL_STEP`, `CHEAPER_TEMP_ANNEAL_FLOOR`, `CHEAPER_TEMP_ANNEAL_TURNS`. Since 2026-12-24 a `FLOOR` override can only raise the floor and a `STEP` of the opposite sign is ignored (engine doc).
- 0.1 is a hard minimum: a configured floor under it is read as 0.1, a higher one is used as given. The shared engine enforces this (`sampling_plan.py`, `4be8adb0`), so `temp_anneal.py` stays a thin module; this lane's own wrapper did the same and was removed as a duplicate. Before this, `CHEAPER_TEMP_ANNEAL_FLOOR=0` planned down to 0 on a long session (from reading the engine: the first turn that went under 0.1 was the 52nd; shorter sessions were never affected).
- Baseline when the caller sent none: 1 (docs: a request that omits temperature samples at 1.0). When it is "never assume" the layer records `skip:no_baseline` until the operator gives `CHEAPER_TEMP_ANNEAL_BASELINE`.
- `from` and `to` are recorded on every event and the original body is kept on the context (`retry_body`) so a retry can resend it unchanged.
- Counts and values only in events; no prompt text. `est_tokens_avoided` is None: a sampling change has no measurable token counterfactual.

## Kill switch

`CHEAPER_LAYER_TEMP_ANNEAL` = off (default) | shadow | on; header `x-cheaper-layers-off: temp_anneal`; `CHEAPER_LAYERS_DISABLE=1`.

## Honest numbers

None measured. Nothing here is a saving claim. The module's `post_usage` can record provider-reported output tokens for a call the layer would have changed, but `more_layers` does not call it for this layer (it keeps a context only for adopted layers), so on the gateway nothing is collected for a two-group comparison.

## Tests

`cli/assets/gateway/tests/test_temp_anneal_spec.py`: the schedule at 6, 7, 9, 51 and 60 turns, the 0.1 floor, the retry body, the skips, the off switches, booking, wrong-shape bodies and privacy.
`cli/assets/gateway/tests/test_sampling_plan_layers.py` (shared): the qualifying request gets the adjusted value and the non-qualifying one does not, floor/cap hold, shadow/on/off through `pre_forward`, the explicit client value wins.

**Run on 2026-12-24** at `68a7441d` on `origin/dev`, on an arm64 Mac worker with Python 3.11.0: the two files above and `test_attribution_classes.py`, `224 passed in 1.10s`.

**The spec test can fail.** With the engine's floor line in `sampling_plan.py` broken, `test_temp_anneal_spec.py` gave `8 failed, 35 passed`: the floor tests, including turn 52 and the write, were the red ones.

## Latency

Time added by `pre_forward` in shadow with a zero floor configured, 300 calls per size (the layer keeps no memo). The same machine, macOS 27.2.1, at `68a7441d`.

| User turns | Characters of message text | p50 | p95 |
|---|---|---|---|
| 10 | 1,295 | 0.022 ms | 0.023 ms |
| 100 | 14,074 | 0.057 ms | 0.058 ms |
| 1,000 | 142,773 | 0.415 ms | 0.423 ms |

## Spec conformance

Checked by reading the code; the tests named here passed in the run above. Test names are in `test_temp_anneal_spec.py`.

| Owner rule | Verdict | Evidence |
|---|---|---|
| §3.2 the module tracks the session turn count | narrower: counted from the request body, no stored state; a compacted conversation would count fewer turns | `test_messages_that_hold_only_tool_results_are_not_turns` |
| §3.2 after a configurable threshold, a step of 0.02 per further turn | narrower: recorded, not applied | `test_schedule_and_every_step_is_logged_without_changing_the_request` |
| §3.2 the reduction is capped | conforms | same test, 51 and 60 turns |
| §3.2 the original temperature remains available for retry | conforms: `retry_body` returns the caller's body; nothing calls it today, as nothing is written | `test_the_original_body_stays_available_for_retry` |
| §3.3 never lowered below 0.1 | fixed | `test_a_configured_floor_under_the_spec_floor_is_read_as_the_spec_floor` and the four floor tests after it |
| §3.3 a unit test: a long session is reduced, a short one is not | conforms | the schedule test |
| §3.3 all anneal steps are logged | conforms at the layer: one event per decision. Through `more_layers` the event is counted and handed to attribution; which values attribution keeps was not checked | the schedule test, `test_a_successful_call_books_no_saving_row` |
| §7 temperature annealing follows the three local layers | conforms: built | catalog row `temp_anneal` |
| §7 tokens and dollars avoided logged as distinct categories | N/A: nothing is applied and a sampling change has no honest token estimate, so no ledger row | `test_a_successful_call_books_no_saving_row` |
| §7 no saving blended into routing savings | conforms: no saving is booked at all | `test_a_successful_call_books_no_saving_row` |
| §8 no routing, fingerprint or effort change | conforms | the files under "What it touches" |
| §8 kill switch | conforms | `test_every_off_switch_returns_the_callers_body_and_records_nothing` |
| §8 p95 latency up by no more than 200 ms | conforms: 0.423 ms at 1,000 turns | Latency, above |
| §8 savings attributed separately | conforms: none booked | `test_a_successful_call_books_no_saving_row` |
| §8 local-only expansion, collapsing and simplification | N/A: not this layer | none |

Narrower than §3.2 on purpose: a client that sends its own `temperature` is left alone (its choice wins), and `code_fix` and `code_gen` requests are withheld (correctness-critical, as in every layer).

## Gaps outside this lane

- Nothing applies the planned value. That is deliberate: there should be one writer of sampling fields.
- `more_layers` never calls `post_usage` for this layer (from reading `_apply_more`; the same holds for any catalog row that is not adopted).
- `length_temp`, a separate layer from another spec, plans down to 0.05, under §3.3's 0.1. It records only as well.
- The shared engine puts the client's own `temperature` value in the event as sent. A non-numeric value would be recorded verbatim.
- The catalog row's `spec` field still names the digest, not the owner's text.

## What it touches

`cli/assets/gateway/app/temp_anneal.py` (unchanged), its spec test, and one catalog row in `layer_catalog.py` (unchanged: its summary is still accurate). No routing, fingerprint, effort or `app.py` change.
