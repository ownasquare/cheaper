# remaining_out_minp

When less than 20 percent of the remaining output budget (max_tokens minus the output the session already used, estimated from the turn count) is left it records moving min_p by -0.05, never past 0.05 (floor).

**What.** Parameter `min_p`, step -0.05, floor 0.05, rule `remaining`. Planner kind `plan`, group Sampling, family batch 4 sampling (`docs/infra-savings/2026-12-21-sampling-b4-family.md`). Module `cli/assets/gateway/app/remaining_out_minp.py` is a thin wrapper over `sampling_plan.PlanLayer`; the row is in `app/rows_b4_sampling.py`.

**Trigger.** the remaining output budget is under 20 percent (placeholder `_MIN_RATE` = 0.2). Remaining = `max_tokens` minus what the session already used, estimated as the assistant-turn COUNT times `_OUT_PER_TURN` (placeholder 300 tokens), so no assistant content is read. No `max_tokens` records `skip:no_max_tokens`.

**Guardrails as built.** The caller's own `min_p` always wins (`skip:client_value`). Baseline: 0.1 (assumed common recommended 0.1 (the llama.cpp default 0.05 would already sit on this floor); the Messages API documents none). The value never moves past the floor of 0.05, and a value already at or past it is `skip:at_bound` (the layer never pushes it back toward the bound). A critical task class is withheld (`critical_class`). Shadow-first: the plan is recorded; the body changes only in mode `on` with the caller's write gate and the `temp_adapt` legality gate (API version, a listed model, no thinking, and a field the Messages API has). The original body is kept (`retry_body`) so a retry can resend it. Every decision is logged as a `LayerEvent` (counts and values, never request text).

**Kill switch.** `CHEAPER_LAYER_REMAINING_OUT_MINP` = `off` | `shadow` | `on`, default `off`; `x-cheaper-layers-off: remaining_out_minp` or `CHEAPER_LAYERS_DISABLE=1` turns it off. Tunables: `CHEAPER_REMAINING_OUT_MINP_OUT_PER_TURN`, `_MIN_RATE`, `_STEP`, `_FLOOR`, `_BASELINE`.

**Honest numbers.** The Messages API rejects sampling fields on current models (and `min_p` has no Messages API field at all, so `legal_write` answers `no_api_field`), so this layer only RECORDS what it would set; nothing is sent and no token is saved today. `est_tokens_avoided` stays empty: a sampling change has no measurable token counterfactual. Overhead is one pure computation over the body (well under the 200 ms budget). The baseline is an assumption, not a measurement.

**Paste variants not shipped:** the Cheaper 3 paste also lists floor 0.01 for this id. A duplicate with different numbers is one layer with the first spec's numbers; set the variant through the env knobs if wanted.

**Tests.** `cli/assets/gateway/tests/test_b4_sampling.py` (not yet run; the owner ordered tests last): a qualifying request is adjusted to 0.05, a calm one is not, the floor holds (`at_bound` at the bound and the value reaches the floor half a step inside), shadow/on/off through `pre_forward`, no write without the gate, a client value wins.

**What it touches.** `sampling_plan.py` (engine, shared with the earlier sampling layers, whose behaviour is unchanged), the catalog through `rows_b4_sampling.py`, the Features tab and `GET/PUT /api/v1/features`. It does not touch routing, effort, `decide`, fingerprints or `app.py`.
