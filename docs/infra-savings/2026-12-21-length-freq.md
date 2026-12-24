# length_freq

Written 2026-12-21. Kind `plan`, group Sampling, catalog row `length_freq`. Spec: rjust 3, section C of `2026-12-21-owner-layer-specs-digest.md`. Engine: `2026-12-21-sampling-plan-engine.md`.

## What it does

Once a conversation has more than 20 user turns it records ONE step of -0.02 on frequency_penalty, never past 0 (the second, longer-session threshold).

The planned value is `would_set`; the caller's own value always wins (`skip:client_value`), a value already at the owner bound is `skip:at_bound`, and `code_fix`/`code_gen` requests are withheld (`critical_class`) as in every other layer. `frequency_penalty` has no field on the Messages API, so it is **never written** (`write_blocked: no_api_field`); the plan is a measurement of what a compatible backend could take.

## Guardrails as built

- Defaults, verbatim from the owner: step -0.02, bound 0, 20-turn threshold. Each is overridable with `CHEAPER_LENGTH_FREQ_STEP`, `CHEAPER_LENGTH_FREQ_FLOOR`, `CHEAPER_LENGTH_FREQ_TURNS`. Since 2026-12-24 a `FLOOR` override can only raise the floor and a `STEP` of the opposite sign is ignored (engine doc).
- Baseline when the caller sent none: 0 (assumed engine default (Hugging Face / OpenAI-style 1.0 or 0.0); the Messages API documents none). When it is "never assume" the layer records `skip:no_baseline` until the operator gives `CHEAPER_LENGTH_FREQ_BASELINE`.
- `from` and `to` are recorded on every event and the original body is kept on the context (`retry_body`) so a retry can resend it unchanged.
- Counts and values only in events; no prompt text. `est_tokens_avoided` is None: a sampling change has no measurable token counterfactual.

## Kill switch

`CHEAPER_LAYER_LENGTH_FREQ` = off (default) | shadow | on; header `x-cheaper-layers-off: length_freq`; `CHEAPER_LAYERS_DISABLE=1`.

## Honest numbers

None measured. Nothing here is a saving claim; `post_usage` records provider-reported output tokens for a call the layer would have changed so a later two-group comparison is possible.

## Tests

`cli/assets/gateway/tests/test_sampling_plan_layers.py` (shared): the qualifying request gets the adjusted value and the non-qualifying one does not, floor/cap hold, shadow/on/off through `pre_forward`, the explicit client value wins.

## What it touches

`cli/assets/gateway/app/length_freq.py`, one catalog row in `layer_catalog.py`. No routing, fingerprint, effort or `app.py` change.
