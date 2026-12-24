# topp_anneal

Written 2026-12-21. Kind `plan`, group Sampling, catalog row `topp_anneal`. Spec: class-hoist 3, section C of `2026-12-21-owner-layer-specs-digest.md`. Engine: `2026-12-21-sampling-plan-engine.md`.

## What it does

Once a conversation has more than 6 user turns (counted from the request body) it records moving top_p by -0.01 per further turn, never past 0.6.

The planned value is `would_set`; the caller's own value always wins (`skip:client_value`), a value already at the owner bound is `skip:at_bound`, and `code_fix`/`code_gen` requests are withheld (`critical_class`) as in every other layer. `top_p` is a Messages-API field, so in `on` with `allow_write=True` (nothing passes it today) the layer can write it, but only through the temp_adapt legality gate: API version 2023-06-01, a model its sampling table lists, no thinking, and never beside the other of temperature and top_p. Otherwise it records `write_blocked`.

## Guardrails as built

- Defaults, verbatim from the owner: step -0.01, bound 0.6, 6-turn threshold. Each is overridable with `CHEAPER_TOPP_ANNEAL_STEP`, `CHEAPER_TOPP_ANNEAL_FLOOR`, `CHEAPER_TOPP_ANNEAL_TURNS`. Since 2026-12-24 a `FLOOR` override can only raise the floor and a `STEP` of the opposite sign is ignored (engine doc).
- Baseline when the caller sent none: 1 (assumed engine default (Hugging Face / OpenAI-style 1.0 or 0.0); the Messages API documents none). When it is "never assume" the layer records `skip:no_baseline` until the operator gives `CHEAPER_TOPP_ANNEAL_BASELINE`.
- `from` and `to` are recorded on every event and the original body is kept on the context (`retry_body`) so a retry can resend it unchanged.
- Counts and values only in events; no prompt text. `est_tokens_avoided` is None: a sampling change has no measurable token counterfactual.

## The 0.6 floor (2026-12-24)

The floor is absolute. `CHEAPER_TOPP_ANNEAL_FLOOR` may raise it; a value below 0.6 is read as 0.6. A positive `CHEAPER_TOPP_ANNEAL_STEP` is ignored (with `CHEAPER_TOPP_ANNEAL_BASELINE` below 0.6 it would have written a value under 0.6). Before this, `FLOOR=0.3` planned, and with `allow_write` wrote, 0.3 on a long session. This replaces the "Each is overridable" wording above for those two keys. `TURNS` is the configurable threshold.

## Kill switch

`CHEAPER_LAYER_TOPP_ANNEAL` = off (default) | shadow | on; header `x-cheaper-layers-off: topp_anneal`; `CHEAPER_LAYERS_DISABLE=1`.

## Honest numbers

None measured. Nothing here is a saving claim; `post_usage` records provider-reported output tokens for a call the layer would have changed so a later two-group comparison is possible.

## Tests

`cli/assets/gateway/tests/test_sampling_plan_layers.py` (shared): the qualifying request gets the adjusted value and the non-qualifying one does not, floor/cap hold, shadow/on/off through `pre_forward`, the explicit client value wins.

## What it touches

`cli/assets/gateway/app/topp_anneal.py`, one catalog row in `layer_catalog.py`. No routing, fingerprint, effort or `app.py` change.

`cli/assets/gateway/tests/test_topp_anneal.py` (this layer): long versus short, configurable threshold, the floor against env overrides (planned, written, and with no env passed), the original kept for retry, and the gateway stage still passing `provider`.

## Audit against the class-hoist spec, 2026-12-24 (lane 3)

"Observed" means read in the source or the Claude docs. "Inferred" means reasoned, not run.

| Requirement | Verdict | Basis |
|---|---|---|
| Configurable turn threshold | met: `CHEAPER_TOPP_ANNEAL_TURNS`, default 6 | observed; `TURNS=0` falls back to 6 (engine) |
| Step 0.01, capped | met | observed |
| Never below 0.6 | **was not met** for env overrides; fixed in the module | observed |
| Long session gets a reduced top_p, short does not | met in the planner; the gateway never passes `allow_write`, so no request is changed (shadow-first, as built) | observed |
| Original top_p kept for retry | met (`retry_body`); no gateway caller, and nothing is written today | observed |
| All anneal steps logged | partly: each call records action, applied and overhead; `from`, `to` and `would_set` are in the event but not persisted | observed |
| Unique input left in full | N/A: the layer changes no message content | observed |
| Kill switch, env and header | met: `CHEAPER_LAYER_TOPP_ANNEAL`, `CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off` | observed |
| Tokens and dollars as separate categories, attributed separately | N/A: no token counterfactual exists, so no saving row is written | observed |
| p95 at most 200 ms | unverified: not measured; the planner is one linear pass and the stage has a latency breaker | inferred |
| No routing, fingerprint or effort change | met | observed |

### Does any current model accept top_p?

From the Claude docs (Thinking configuration, "Sampling parameters", read 2026-12-24). With `anthropic-version: 2023-06-01`, Opus 4.6, Sonnet 4.6, Opus 4.5 and Haiku 4.5 accept 0 to 1 without thinking (0.95 to 1 with thinking). Claude 4.7 and later accept only 0.99 or none. API version 2026-10-21 removes the field. `temperature` and `top_p` together are a 400 on every model. The write gate (`temp_adapt`) allows exactly the four models, without thinking and without `temperature`, so no observed path writes a value the API would refuse. That the four models are still served is inferred: model status was not checked. On the newer models this layer can only observe.

### Which new tests prove the fix

Run 2026-12-24 at `cefbd2c9` on FMP (heavy-run, `/usr/local/bin/python3`): the six files (`test_topp_anneal`, `test_sampling_plan_layers`, `test_profiles`, `test_attribution_classes`, `test_layer_adoption`, `test_layer_catalog_family_rows`) gave 322 passed. After merging the engine floor fix (`4be8adb0`), at `b9b64de9` the same six plus `test_sampling_plan_floor` gave 329 passed. Negative control, same commit, `_guarded` replaced by a pass-through in the test process: `test_topp_anneal.py` gave 6 failed (floor 0.3, 0 and -1, upward step, written value, no env) and 5 passed (`-inf`, long versus short, turn threshold, raised floor, `provider`).

This reversed "Each is overridable" for the floor and an upward step; the engine now does the same for every planner.

### Patch notes (shared files, not edited)

- Closed 2026-12-24 in the engine: `sampling_plan._numeric` no longer lets `FLOOR` go under a planner's owner floor (engine doc). `_guarded` is now a second guard.
- `sampling_plan.plan_for`: `int(_env_num(...) or spec.turns)` reads `TURNS=0` as unset.
- `more_layers._Sink` / `attribution.note_event`: keep `from`, `to` and `would_set` for plan layers if the owner wants each step on record.
- Before anything passes `allow_write=True`, the retry path must call `retry_body`.
