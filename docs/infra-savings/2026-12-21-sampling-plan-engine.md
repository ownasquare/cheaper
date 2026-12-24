# Sampling plan engine (`sampling_plan.py`) and the twenty planner layers

Written 2026-12-21. Kind `plan`, group Sampling. Spec: section C of `2026-12-21-owner-layer-specs-digest.md`; landing procedure: `2026-12-21-layer-build-playbook.md`.

## What it is

One engine, `cli/assets/gateway/app/sampling_plan.py`, and twenty thin modules (`topk_adapt.py` and so on), each `PlanLayer(Spec(...))` plus a catalog row. `more_layers.apply_more` calls each non-off module's `pre_forward(body, provider=, headers=, session=, sink=, env=, model=)` and keeps the returned body; a planner returns the caller's own body unless the write gate below opens, which nothing opens today.

| Family | Layers | Rule |
| --- | --- | --- |
| Deterministic-task reductions | mirostat_eta_adapt, eta_adapt, topa_adapt, topk_adapt, typicalp_adapt | one step down, to the owner floor, only for a request with a deterministic cue |
| Session-length annealing | topk_anneal, freq_anneal, presence_anneal, temp_anneal, topp_anneal | past the turn threshold, one step per further turn, to the floor or cap |
| Second-threshold reductions | length_topp, length_freq, length_temp | past a longer turn threshold, one further step, to the floor |
| Task-class adaptations | rep_adapt, freq_adapt, complexity_temp | a logged class rate (history provider) or a low-complexity heuristic |
| Output shaping | length_prior, stop_opt, stop_extend, short_answer | shadow only: they record what they would add |

## Design

- **Pure, stateless.** `facts_of(body)` reads the body only. The turn count is the number of user messages that are not tool-result-only (`count_turns`); no clock, no counter, no session store. The deterministic cues come from `temp_adapt.deterministic_signals` and the class from `task_class.classify`, both reused, not copied.
- **Plan** = `(param, current, would_set, reason, apply, task_class, critical_withheld, detail)`. Every skip names its reason: `client_value`, `at_bound`, `no_baseline`, `no_history`, `history_too_small`, `below_rate`, `below_threshold`, `not_deterministic`, `not_low_complexity`, `critical_class`, `vendor_not_tested`, `median_not_short`, `nothing_to_add`, `not_short_class`.
- **The caller's own value wins** (any value, null included). A value already at or past the owner bound is never moved, and never moved back up to the bound.
- **Baseline.** When the caller sent no value, the step is applied to an assumed baseline, recorded as `baseline_source`. Temperature 1.0 comes from the provider's docs as cited in `temp_adapt.py`; the llama.cpp-style defaults for top_k (40), typical_p (1.0) and mirostat_eta (0.1), and 0.0 or 1.0 for the penalties and top_p, are labelled assumed engine defaults the Messages API does not document. `eta_cutoff` and `top_a` have no baseline: they record `skip:no_baseline` until the operator gives `CHEAPER_<LAYER>_BASELINE`. Nothing is invented.
- **History.** Class rates, medians and end-of-answer rates come only through `set_history_provider(fn)` or the `history_provider=` argument, `fn(kind, task_class) -> dict | None` (kinds `loop_rate`, `repeat_rate`, `median_output`, `stop_end`, `short_success`). The default is no provider, so those layers record `skip:no_history`. A fault, a non-dict or a record without an integer `n` counts as no data. Placeholders, the owner's to change: 200 observations minimum (`_MIN_N`), 0.25 for a high loop or repeat rate and 0.9 for a proven short-answer rate (`_MIN_RATE`); 70 percent and 120 tokens are the owner's.
- **Environment knobs** (all `CHEAPER_<LAYER>_`): `STEP`, `FLOOR` or `CAP`, `BASELINE`, `TURNS` (default 6 for annealing, 20 for second-threshold: placeholders), `MIN_RATE`, `MIN_N`, `MEDIAN_MAX`. A typo falls back to the default. The owner's floor is a hard limit (2026-12-24): `FLOOR` may raise it, a lower value reads as the owner's floor, and a `STEP` of the opposite sign is ignored for every planner. `CAP` is still free to move either way except where the layer sets `ceiling` (`freq_anneal`). Tests: `cli/assets/gateway/tests/test_sampling_plan_floor.py`.
- **Critical stance.** `code_fix` and `code_gen` requests are withheld (`critical_class`, the plan still records `would_set`) unless the caller passes `allow_critical=True`, as in `temp_adapt`.

## The write gate (why nothing is written today)

A body field is written only when all of these hold: mode `on`; `allow_write=True` (nothing passes it); the parameter is on `WRITABLE` (temperature, top_p, top_k; the other seven have no Messages-API field and get `write_blocked: no_api_field`); and the `temp_adapt` legality gate passes (API version 2023-06-01, a model its sampling table lists, no thinking, and never temperature beside top_p). Otherwise the event carries `write_blocked`. The write copies only the top-level dict, so `messages`, `system` and `tools` stay the same objects and the cached prefix is untouched. `from` and `to` are recorded and the original body is on the context (`retry_body`).

The four shaping layers have **no write path**: `length_prior` would change `system`, which is part of the cache key; the stop-sequence layers have no repo evidence that an added stop sequence cuts only filler. They record `would_add` and `on` is read as `shadow`.

## Events and honest numbers

Counts and values only, never prompt text. `est_tokens_avoided` is None with the reason `a sampling change has no measurable token counterfactual`. `post_usage` records provider-reported output tokens for a call the layer would have changed, so a later two-group comparison is possible. No saving is claimed.

## Tests and what it touches

`cli/assets/gateway/tests/test_sampling_plan_layers.py`: per layer, the qualifying request gets the adjusted value and the non-qualifying one does not; floors and caps hold; off, shadow and on through `pre_forward`; the explicit client value wins; the write gate and the critical stance; registration once in `LAYERS` and `FEATURES`. Touches only the new modules, the catalog rows and docs. No `app.py`, `router.py`, fingerprint, effort or `layer_kit.py` change. Pinned tests that count `LAYERS` or `FEATURES` are for the later test pass.
