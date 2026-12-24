# Request collapse (`request_collapse`)

Written 2026-12-21. Spec: owner digest, request_collapse (fourth-wave 5), digest section D (docs/infra-savings/2026-12-21-owner-layer-specs-digest.md). Group "Tools" in
`layer_catalog.py`. Shared readers: `tool_layer_core.py`.

## What it does

LIBRARY + SHADOW, SEAM NOT WIRED: the forwarding-path seam this needs lives in `app.py`, which the decide-path owner owns (board hard rule 1).

`fingerprint` (the body minus `metadata`, sorted keys), `eligible` (refuses `x-cheaper-latency-sensitive`, `x-cheaper-no-collapse`, `service_tier: priority`, no messages) and `Collapser(window_ms=500)`: `begin(fp, now_ms)` is `lead` or, within 500 ms of a live lead, `join`; `finish` ends a lead. The lead is never delayed.

## Guardrails as built

Time is a parameter; only `pre_forward` reads the monotonic clock. The shadow recorder has no completion hook, so it treats a lead as live for the window and records the join it WOULD make. A real wiring needs `app.py` to hold the follower on the lead's stream and fall back to its own call on a lead failure; that seam is not built here. Streaming needs byte fan-out; the event records `stream`.

Every layer here: kill switch `CHEAPER_LAYER_REQUEST_COLLAPSE` = off|shadow|on (default off), `x-cheaper-layers-off`, `CHEAPER_LAYERS_DISABLE`;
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

tool_layer_core.py, request_collapse.py; one row in `layer_catalog.py`. Nothing else: the Features tab, `GET/PUT /api/v1/features` and the generic stage in
`more_layers.apply_more` pick it up from the catalog row. A pinned test that counts `LAYERS` or `FEATURES` needs its count
raised in the later test pass.
