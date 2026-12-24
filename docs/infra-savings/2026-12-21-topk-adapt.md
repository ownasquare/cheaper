# topk_adapt

Written 2026-12-21. Kind `plan`, group Sampling, catalog row `topk_adapt`. Spec: dict-expand 3, section C of `2026-12-21-owner-layer-specs-digest.md`. Engine: `2026-12-21-sampling-plan-engine.md`.

## What it does

For a deterministic request (a code fence, a JSON-schema ask, an explicit exact word or a structured output format, from `temp_adapt.deterministic_signals`) it records lowering top_k by 20 to no lower than 10. Open-ended requests keep the original value.

The planned value is `would_set`; the caller's own value always wins (`skip:client_value`), a value already at the owner bound is `skip:at_bound`, and `code_fix`/`code_gen` requests are withheld (`critical_class`) as in every other layer. `top_k` is a Messages-API field, so in `on` with `allow_write=True` (nothing passes it today) the layer can write it, but only through the temp_adapt legality gate: API version 2023-06-01, a model its sampling table lists, no thinking, and never beside the other of temperature and top_p. Otherwise it records `write_blocked`.

## Guardrails as built

- Defaults, verbatim from the owner: step -20, bound 10. Each is overridable with `CHEAPER_TOPK_ADAPT_STEP`, `CHEAPER_TOPK_ADAPT_FLOOR`. Since 2026-12-24 a `FLOOR` override can only raise the floor and a `STEP` of the opposite sign is ignored (engine doc).
- Baseline when the caller sent none: 40 (assumed engine default (llama.cpp); the Messages API documents none). When it is "never assume" the layer records `skip:no_baseline` until the operator gives `CHEAPER_TOPK_ADAPT_BASELINE`.
- `from` and `to` are recorded on every event and the original body is kept on the context (`retry_body`) so a retry can resend it unchanged.
- Counts and values only in events; no prompt text. `est_tokens_avoided` is None: a sampling change has no measurable token counterfactual.

## Kill switch

`CHEAPER_LAYER_TOPK_ADAPT` = off (default) | shadow | on; header `x-cheaper-layers-off: topk_adapt`; `CHEAPER_LAYERS_DISABLE=1`.

## Honest numbers

None measured. Nothing here is a saving claim; `post_usage` records provider-reported output tokens for a call the layer would have changed so a later two-group comparison is possible.

## Tests

`cli/assets/gateway/tests/test_sampling_plan_layers.py` (shared): the qualifying request gets the adjusted value and the non-qualifying one does not, floor/cap hold, shadow/on/off through `pre_forward`, the explicit client value wins.

## What it touches

`cli/assets/gateway/app/topk_adapt.py`, one catalog row in `layer_catalog.py`. No routing, fingerprint, effort or `app.py` change.
