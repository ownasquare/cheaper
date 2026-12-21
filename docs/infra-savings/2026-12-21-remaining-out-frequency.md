# remaining_out_frequency

When less than 20 percent of the remaining output budget (max_tokens minus the output the session already used, estimated from the turn count) is left it records moving frequency_penalty by +0.1, never past 2 (cap).

**What.** Parameter `frequency_penalty`, step +0.1, cap 2, rule `remaining`. Planner kind `plan`, group Sampling, family batch 4 sampling (`docs/infra-savings/2026-12-21-sampling-b4-family.md`). Module `cli/assets/gateway/app/remaining_out_frequency.py` is a thin wrapper over `sampling_plan.PlanLayer`; the row is in `app/rows_b4_sampling.py`.

**Trigger.** the remaining output budget is under 20 percent (placeholder `_MIN_RATE` = 0.2). Remaining = `max_tokens` minus what the session already used, estimated as the assistant-turn COUNT times `_OUT_PER_TURN` (placeholder 300 tokens), so no assistant content is read. No `max_tokens` records `skip:no_max_tokens`.

**Guardrails as built.** The caller's own `frequency_penalty` always wins (`skip:client_value`). Baseline: 0 (assumed engine default 0.0 (neutral); the Messages API documents none). The value never moves past the cap of 2, and a value already at or past it is `skip:at_bound` (the layer never pushes it back toward the bound). A critical task class is withheld (`critical_class`). Shadow-first: the plan is recorded; the body changes only in mode `on` with the caller's write gate and the `temp_adapt` legality gate (API version, a listed model, no thinking, and a field the Messages API has). The original body is kept (`retry_body`) so a retry can resend it. Every decision is logged as a `LayerEvent` (counts and values, never request text).

**Kill switch.** `CHEAPER_LAYER_REMAINING_OUT_FREQUENCY` = `off` | `shadow` | `on`, default `off`; `x-cheaper-layers-off: remaining_out_frequency` or `CHEAPER_LAYERS_DISABLE=1` turns it off. Tunables: `CHEAPER_REMAINING_OUT_FREQUENCY_OUT_PER_TURN`, `_MIN_RATE`, `_STEP`, `_CAP`, `_BASELINE`.

**Honest numbers.** The Messages API rejects sampling fields on current models (and `frequency_penalty` has no Messages API field at all, so `legal_write` answers `no_api_field`), so this layer only RECORDS what it would set; nothing is sent and no token is saved today. `est_tokens_avoided` stays empty: a sampling change has no measurable token counterfactual. Overhead is one pure computation over the body (well under the 200 ms budget). The baseline is an assumption, not a measurement.

**Tests.** `cli/assets/gateway/tests/test_b4_sampling.py` (not yet run; the owner ordered tests last): a qualifying request is adjusted to 0.1, a calm one is not, the cap holds (`at_bound` at the bound and the value reaches the cap half a step inside), shadow/on/off through `pre_forward`, no write without the gate, a client value wins.

**What it touches.** `sampling_plan.py` (engine, shared with the earlier sampling layers, whose behaviour is unchanged), the catalog through `rows_b4_sampling.py`, the Features tab and `GET/PUT /api/v1/features`. It does not touch routing, effort, `decide`, fingerprints or `app.py`.
