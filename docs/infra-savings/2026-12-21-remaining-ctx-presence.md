# remaining_ctx_presence

When less than 20 percent of the remaining context window (soft input limit minus the estimated request) is left it records moving presence_penalty by +0.05, never past 2 (cap).

**What.** Parameter `presence_penalty`, step +0.05, cap 2, rule `remaining`. Planner kind `plan`, group Sampling, family batch 4 sampling (`docs/infra-savings/2026-12-21-sampling-b4-family.md`). Module `cli/assets/gateway/app/remaining_ctx_presence.py` is a thin wrapper over `sampling_plan.PlanLayer`; the row is in `app/rows_b4_sampling.py`.

**Trigger.** the remaining context window is under 20 percent (placeholder `_MIN_RATE` = 0.2). Remaining = soft input limit (`_WINDOW`, placeholder 200000 tokens) minus the estimated request (`est_tokens` of the lengths of system and message content; no content is read).

**Guardrails as built.** The caller's own `presence_penalty` always wins (`skip:client_value`). Baseline: 0 (assumed engine default 0.0 (neutral); the Messages API documents none). The value never moves past the cap of 2, and a value already at or past it is `skip:at_bound` (the layer never pushes it back toward the bound). A critical task class is withheld (`critical_class`). Shadow-first: the plan is recorded; the body changes only in mode `on` with the caller's write gate and the `temp_adapt` legality gate (API version, a listed model, no thinking, and a field the Messages API has). The original body is kept (`retry_body`) so a retry can resend it. Every decision is logged as a `LayerEvent` (counts and values, never request text).

**Kill switch.** `CHEAPER_LAYER_REMAINING_CTX_PRESENCE` = `off` | `shadow` | `on`, default `off`; `x-cheaper-layers-off: remaining_ctx_presence` or `CHEAPER_LAYERS_DISABLE=1` turns it off. Tunables: `CHEAPER_REMAINING_CTX_PRESENCE_WINDOW`, `_MIN_RATE`, `_STEP`, `_CAP`, `_BASELINE`.

**Honest numbers.** The Messages API rejects sampling fields on current models (and `presence_penalty` has no Messages API field at all, so `legal_write` answers `no_api_field`), so this layer only RECORDS what it would set; nothing is sent and no token is saved today. `est_tokens_avoided` stays empty: a sampling change has no measurable token counterfactual. Overhead is one pure computation over the body (well under the 200 ms budget). The baseline is an assumption, not a measurement.

**Paste variants not shipped:** the Cheaper 3 paste also lists +0.1 with cap 1.0 for this id. A duplicate with different numbers is one layer with the first spec's numbers; set the variant through the env knobs if wanted.

**Tests.** `cli/assets/gateway/tests/test_b4_sampling.py` (not yet run; the owner ordered tests last): a qualifying request is adjusted to 0.05, a calm one is not, the cap holds (`at_bound` at the bound and the value reaches the cap half a step inside), shadow/on/off through `pre_forward`, no write without the gate, a client value wins.

**What it touches.** `sampling_plan.py` (engine, shared with the earlier sampling layers, whose behaviour is unchanged), the catalog through `rows_b4_sampling.py`, the Features tab and `GET/PUT /api/v1/features`. It does not touch routing, effort, `decide`, fingerprints or `app.py`.
