# freq_adapt

Written 2026-12-21. Kind `plan`, group Sampling, catalog row `freq_adapt`. Spec: list-expand 3, section C of `2026-12-21-owner-layer-specs-digest.md`. Engine: `2026-12-21-sampling-plan-engine.md`.

## What it does

For a task class whose logged rate (repeat_rate) is at least 0.25 on at least 200 requests it records moving frequency_penalty by +0.2, never past 1. With no history provider it records skip:no_history.

The planned value is `would_set`; the caller's own value always wins (`skip:client_value`), a value already at the owner bound is `skip:at_bound`, and `code_fix`/`code_gen` requests are withheld (`critical_class`) as in every other layer. `frequency_penalty` has no field on the Messages API, so it is **never written** (`write_blocked: no_api_field`); the plan is a measurement of what a compatible backend could take.

## Guardrails as built

- Defaults, verbatim from the owner: step 0.2, bound 1, min rate 0.25. Each is overridable with `CHEAPER_FREQ_ADAPT_STEP`, `CHEAPER_FREQ_ADAPT_CAP`.
- Baseline when the caller sent none: 0 (assumed engine default (Hugging Face / OpenAI-style 1.0 or 0.0); the Messages API documents none). When it is "never assume" the layer records `skip:no_baseline` until the operator gives `CHEAPER_FREQ_ADAPT_BASELINE`.
- `from` and `to` are recorded on every event and the original body is kept on the context (`retry_body`) so a retry can resend it unchanged.
- Counts and values only in events; no prompt text. `est_tokens_avoided` is None: a sampling change has no measurable token counterfactual.

## Kill switch

`CHEAPER_LAYER_FREQ_ADAPT` = off (default) | shadow | on; header `x-cheaper-layers-off: freq_adapt`; `CHEAPER_LAYERS_DISABLE=1`.

## Honest numbers

None measured. Nothing here is a saving claim; `post_usage` records provider-reported output tokens for a call the layer would have changed so a later two-group comparison is possible.

## Tests

`cli/assets/gateway/tests/test_sampling_plan_layers.py` (shared): the qualifying request gets the adjusted value and the non-qualifying one does not, floor/cap hold, shadow/on/off through `pre_forward`, the explicit client value wins.

## What it touches

`cli/assets/gateway/app/freq_adapt.py`, one catalog row in `layer_catalog.py`. No routing, fingerprint, effort or `app.py` change.
