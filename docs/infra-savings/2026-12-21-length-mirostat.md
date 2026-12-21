# length_mirostat

Once a conversation has more than 20 user turns (counted from the request body) it records moving mirostat_tau by -0.1 per further turn, never past 0.5 (floor).

**What.** Parameter `mirostat_tau`, step -0.1, floor 0.5, rule `anneal`. Planner kind `plan`, group Sampling, family batch 4 sampling (`docs/infra-savings/2026-12-21-sampling-b4-family.md`). Module `cli/assets/gateway/app/length_mirostat.py` is a thin wrapper over `sampling_plan.PlanLayer`; the row is in `app/rows_b4_sampling.py`.

**Trigger.** more than 20 user turns in the body (`count_turns`: a user message made only of tool_result blocks is not a turn). Each turn past 20 adds one step, so a 26-turn session is 6 steps.

**Guardrails as built.** The caller's own `mirostat_tau` always wins (`skip:client_value`). Baseline: 5 (assumed engine default 5.0 (llama.cpp); the Messages API documents none). The value never moves past the floor of 0.5, and a value already at or past it is `skip:at_bound` (the layer never pushes it back toward the bound). A critical task class is withheld (`critical_class`). Shadow-first: the plan is recorded; the body changes only in mode `on` with the caller's write gate and the `temp_adapt` legality gate (API version, a listed model, no thinking, and a field the Messages API has). The original body is kept (`retry_body`) so a retry can resend it. Every decision is logged as a `LayerEvent` (counts and values, never request text).

**Kill switch.** `CHEAPER_LAYER_LENGTH_MIROSTAT` = `off` | `shadow` | `on`, default `off`; `x-cheaper-layers-off: length_mirostat` or `CHEAPER_LAYERS_DISABLE=1` turns it off. Tunables: `CHEAPER_LENGTH_MIROSTAT_TURNS`, `_STEP`, `_FLOOR`, `_BASELINE`.

**Honest numbers.** The Messages API rejects sampling fields on current models (and `mirostat_tau` has no Messages API field at all, so `legal_write` answers `no_api_field`), so this layer only RECORDS what it would set; nothing is sent and no token is saved today. `est_tokens_avoided` stays empty: a sampling change has no measurable token counterfactual. Overhead is one pure computation over the body (well under the 200 ms budget). The baseline is an assumption, not a measurement.

**Tests.** `cli/assets/gateway/tests/test_b4_sampling.py` (not yet run; the owner ordered tests last): a qualifying request is adjusted to 4.4, a calm one is not, the floor holds (`at_bound` at the bound and the value reaches the floor half a step inside), shadow/on/off through `pre_forward`, no write without the gate, a client value wins.

**What it touches.** `sampling_plan.py` (engine, shared with the earlier sampling layers, whose behaviour is unchanged), the catalog through `rows_b4_sampling.py`, the Features tab and `GET/PUT /api/v1/features`. It does not touch routing, effort, `decide`, fingerprints or `app.py`.
