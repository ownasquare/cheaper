# length_prior

Written 2026-12-21. Kind `plan`, group Sampling, catalog row `length_prior`. Spec: dict-norm 3, section C of `2026-12-21-owner-layer-specs-digest.md`. Engine: `2026-12-21-sampling-plan-engine.md`.

## What it does

For a task class whose logged median output is under 120 tokens it records adding one short system note of the typical length. It never changes the request.

The planned value is `would_set`; the caller's own value always wins (`skip:client_value`), a value already at the owner bound is `skip:at_bound`, and `code_fix`/`code_gen` requests are withheld (`critical_class`) as in every other layer. **Shadow only: it has no write path.** A system note changes `system`, which is part of the prompt-cache key, and nothing in the repo shows a measured gain, so the note is only recorded.

## Guardrails as built

- Defaults, verbatim from the owner: step 0, bound none. Each is overridable with `CHEAPER_LENGTH_PRIOR_STEP`, `CHEAPER_LENGTH_PRIOR_CAP`.
- Baseline when the caller sent none: none, never assumed. When it is "never assume" the layer records `skip:no_baseline` until the operator gives `CHEAPER_LENGTH_PRIOR_BASELINE`.
- `from` and `to` are recorded on every event and the original body is kept on the context (`retry_body`) so a retry can resend it unchanged.
- Counts and values only in events; no prompt text. `est_tokens_avoided` is None: a sampling change has no measurable token counterfactual.

## Kill switch

`CHEAPER_LAYER_LENGTH_PRIOR` = off (default) | shadow | on; header `x-cheaper-layers-off: length_prior`; `CHEAPER_LAYERS_DISABLE=1`.

## Honest numbers

None measured. Nothing here is a saving claim; `post_usage` records provider-reported output tokens for a call the layer would have changed so a later two-group comparison is possible.

## Tests

`cli/assets/gateway/tests/test_sampling_plan_layers.py` (shared): the qualifying request gets the adjusted value and the non-qualifying one does not, floor/cap hold, shadow/on/off through `pre_forward`, the explicit client value wins.

## What it touches

`cli/assets/gateway/app/length_prior.py`, one catalog row in `layer_catalog.py`. No routing, fingerprint, effort or `app.py` change.
