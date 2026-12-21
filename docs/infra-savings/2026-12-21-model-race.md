# Model race (`model_race`)

Written 2026-12-21. Spec: owner digest, model_race (net-new 4), digest section D (docs/infra-savings/2026-12-21-owner-layer-specs-digest.md). Group "Tools" in
`layer_catalog.py`. Shared readers: `tool_layer_core.py`.

## What it does

LIBRARY + SHADOW, SEAM NOT WIRED: the forwarding-path seam this needs lives in `app.py`, which the decide-path owner owns (board hard rule 1).

`eligible` (explain and review; a code fix only under 3,000 estimated input tokens, placeholder; never a latency header), the cost model of scripts/race_cost_model.py (`race_cost`, `net_vs_up`, `break_even_p`), `RaceLedger` (rolling window of races per task class; auto-disable above a 20 percent overrun, owner, after 10 races, placeholder), `cancel_plan` and a replaceable `default_quality_check`.

## Guardrails as built

No second call is ever made. Starting two upstream calls, running the quality check on the cheap answer and cancelling the loser's connection for real are forwarding-path work in `app.py`. The task class comes from `task_class.classify`, which reads the last user turn; only the class name is recorded. The shadow event records the extra input tokens the second call would bill, with no saving claimed.

Every layer here: kill switch `CHEAPER_LAYER_MODEL_RACE` = off|shadow|on (default off), `x-cheaper-layers-off`, `CHEAPER_LAYERS_DISABLE`;
no routing, fingerprint, effort or `decide` edit; no change to `app.py`; a fault is a counted skip, never an error on the
request; `walk` never reads a user text block, and treats a cache_control block, an error result, a non-plain result, an
unresolved `tool_use` and an orphan `tool_result` as protected.

## Honest numbers

Tokens are chars / 3.5 (no tokenizer in the gateway). Shadow events carry `sums` only; no saving is booked unless the body
changed (only `result_hash`). No measured saving on real traffic exists yet.

## Tests

`cli/assets/gateway/tests/test_tool_layers.py`: the handled case and the left-intact case, shadow/on/off through
`pre_forward`, body-identity checks. Not run under pytest yet (the owner ordered implementation first); hand-run with a
stub runner on 2026-12-21.

## What it touches

tool_layer_core.py, model_race.py; one row in `layer_catalog.py`. Nothing else: the Features tab, `GET/PUT /api/v1/features` and the generic stage in
`more_layers.apply_more` pick it up from the catalog row. A pinned test that counts `LAYERS` or `FEATURES` needs its count
raised in the later test pass.
