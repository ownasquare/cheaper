# Per-feature evidence: the capture funnel (call_attr)

Branch `claude/feature-analytics-78805f`, 2026-12-21. Built from the final design (scratch copy
`design-final.part1..3.md`, sections 4 to 6 and 14). Part of the "Feature Evidence" expansion of the existing
analytics: this file is the CAPTURE half. The verdict engine is `docs/attribution/policy-v1.md`, the read API and
surfaces follow in their own docs.

## What was missing, and why

`layer_events` is the only durable per-feature record and it holds a row only when a layer booked a saving, so
"off", "shadow", "stood down", "silent" and "never reached" all look the same: an absent row. Nothing recorded which
features were on for a call, nothing recorded response time or the harness on a gateway row, and the applied effort
is not persisted. Without a denominator no feature can honestly be called useless. This change records ONE compact,
content-free row per proxied call and gives every saving row a join key back to it.

## What changed

| Piece | File | Behaviour |
| --- | --- | --- |
| Codec | `app/attribution_codec.py` | pure pack/unpack of "what every non-off feature did on a call": `id=mode outcome[.reason][+est][~ms][flag]`, A applied, O observed or would-apply, N nothing to do, S stood down, E error, M silent. Over-cap strings are empty and flagged, never a prefix. |
| Tables | `app/attribution_schema.py` | `call_attr`, `feature_state_log`, `cfg_dict`, `coverage_daily`, and three nullable `layer_events` columns (`mode`, `token_class`, `gw_req`). Idempotent, never touches `decisions`. |
| Writer | `app/attribution_writer.py` | bounded queue and one daemon thread, own transaction and connection, rows held 2 s so a late booking can land, overflow drops the oldest and counts it. Interns configurations and logs `observed` on/off transitions. |
| Funnel | `app/attribution.py` | pure-ASGI `AttributionMiddleware` (POST `/v1/messages` and `/v1/chat/completions` only, reads no body), a `CallCtx` in a ContextVar, the `note_*` hooks, the salted chat hash, `CHEAPER_ATTRIBUTION=off`. |
| Hooks | `app/more_layers.py` | `apply_more` keeps its name and signature and becomes a wrapper around `_apply_more`; the sink notes every event before its early returns; each stage fault names its layer. |
| Hooks | `app/metrics.py` | `record` and `record_layer_event` tell the context what was stored, after their commits. `record_layer_event` fills the three new columns only when they exist and falls back to the original 12-column INSERT otherwise. |
| Wiring | `app/app.py` | module level only: import, middleware added first (innermost), lifespan flush, `/healthz` capability flag `attribution`, `PUT /api/v1/features/<id>` writes a transition row. NOT touched: `messages()`, `chat_completions()`, `_forward`, `_record`, `router.decide`. |

## Rules this code keeps (each one is a test)

* Fail open: a fault in any hook or in the middleware is counted (`STATS`) and never reaches the proxied bytes
  (`test_a_capture_fault_never_reaches_the_proxied_response`). The writer has its own transaction.
* The call context is found by the context captured at construction, then the provider request id, then the
  ContextVar; a ContextVar read that belongs to another request is refused
  (`test_a_late_callback_in_a_foreign_context_never_lands_on_another_call`).
* No content: no user agent, raw session id, prompt, response, tool name, header value (except the sanitised arm
  label) or router reason is stored. `test_a_sentinel_in_every_client_controlled_field_reaches_no_attribution_table`
  pushes a sentinel through the body, the tool names, the user agent, `x-session-id`, `x-claude-code-session-id`
  and `x-cheaper-source`, and `test_the_sentinel_detector_can_fail` shows the scan goes red when one is planted.
* The old rows are untouched (`test_old_layer_rows_survive_the_migration_byte_for_byte`) and the savings sums are
  unchanged: no `_LAYER_AGG_SQL` edit.

## Two instrumentation repairs the evidence needs (instr_v 1)

A verdict may only call a feature "did nothing" when the gateway could have seen it do something. Two gaps made that
untrue, and both are repaired in `app/more_layers.py` with tests:

1. **The stage could not book for four adopted layers.** `loop_unroll`, `partial_eval` and `substring_hoist` guard
   their `post_usage` on `usage.get("usage_source") == "body"`, and the generic stage passed them a normalised dict
   without that key, so they returned before booking: applied, with a per-call estimate, and no ledger row. The stage
   now passes `status` and `usage_source` (both already verified one line above) in the same dict. A module that does
   not read them is unaffected. Proof: `tests/test_attribution_booking.py` (the fixture must make loop_unroll APPLY,
   a 500 and an estimated-usage call must still book nothing). `pre_inject` and `branch_prune.ledger_kwargs` (no
   caller) are NOT repaired here; the verdict ladder reports a booking gap as `booking_defect`, never as a feature that
   does nothing.
2. **A skipped cache layer looked silent.** When a `context_management` edit is already on the body the stage skips
   `hoist` and `delta` (the two are not stacked). That stand-down is now recorded as `skip:trim_active`, which the
   verdict engine reads as a precondition (plumbing), not as nothing to do. Proof:
   `test_a_trim_edit_already_on_the_body_is_a_recorded_stand_down_for_the_cache_layers`.

## Known limits (stated, not hidden)

* Layers outside the generic stage (the trim seam, `success_bias`, `constrain` when nothing else is on) are not in
  `call_attr.layers` unless the stage ran; their ledger rows are counted as `unmodeled_booked` and show up in the
  read API as ledger rows without exposure (`exposure_unknown`), not as a feature that did nothing.
* `decisions.session` and `layer_events.session` still hold the raw `x-session-id` (pre-existing, not changed here).
* The chat hash needs a session header. Claude Code is documented in a code comment as not sending `x-session-id`;
  whether it sends `x-claude-code-session-id` is UNVERIFIED until the wire check (baseline tier T-wire) runs.
* `fallback` is inferred (the served model differs from the model the stage ran with); it is not a direct signal.
* The attribution-off switch (`CHEAPER_ATTRIBUTION`) defaults to ON: owner decision D1 of the design.
