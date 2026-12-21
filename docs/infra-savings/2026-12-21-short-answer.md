# short_answer

Written 2026-12-21. Kind `plan`, group Sampling, catalog row `short_answer`. Spec: batch C 5, section C of `2026-12-21-owner-layer-specs-digest.md`. Engine: `2026-12-21-sampling-plan-engine.md`.

## What it does

For a short single-line question classed yes_no, status or lookup, whose class has a logged short-answer success rate of at least 90 percent (history kind `short_success`, 200+ answers), it records the stop sequence it would append to constrain the answer to one line.

The planned value is `would_set`; the caller's own value always wins (`skip:client_value`), a value already at the owner bound is `skip:at_bound`, and `code_fix`/`code_gen` requests are withheld (`critical_class`) as in every other layer. **Shadow only: it has no write path.** Nothing in the repo shows that a stop sequence added by the gateway cuts only filler and never useful content, so the stop sequences are only recorded; `on` is read as `shadow`.

## Guardrails as built

- Defaults, verbatim from the owner: step 0, bound none, min rate 0.9. Each is overridable with `CHEAPER_SHORT_ANSWER_STEP`, `CHEAPER_SHORT_ANSWER_CAP`.
- Baseline when the caller sent none: none, never assumed. When it is "never assume" the layer records `skip:no_baseline` until the operator gives `CHEAPER_SHORT_ANSWER_BASELINE`.
- `from` and `to` are recorded on every event and the original body is kept on the context (`retry_body`) so a retry can resend it unchanged.
- Counts and values only in events; no prompt text. `est_tokens_avoided` is None: a sampling change has no measurable token counterfactual.

## Kill switch

`CHEAPER_LAYER_SHORT_ANSWER` = off (default) | shadow | on; header `x-cheaper-layers-off: short_answer`; `CHEAPER_LAYERS_DISABLE=1`.

## Honest numbers

None measured. Nothing here is a saving claim; `post_usage` records provider-reported output tokens for a call the layer would have changed so a later two-group comparison is possible.

## Tests

`cli/assets/gateway/tests/test_sampling_plan_layers.py` (shared): the qualifying request gets the adjusted value and the non-qualifying one does not, floor/cap hold, shadow/on/off through `pre_forward`, the explicit client value wins.

## What it touches

`cli/assets/gateway/app/short_answer.py`, one catalog row in `layer_catalog.py`. No routing, fingerprint, effort or `app.py` change.
