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

## Corrections after the design critic (what changed from design-final.md)

A critic read the design against `origin/dev` and found one blocker and ten majors. What this build changed:

* **BLOCKER, outcome vocabulary.** The design coded any unknown action string N ("nothing to change"), so an observe-only
  layer (midstream_cap emits `watch`, `observe:ok`, `recorded`) became `silent_inert`, `turn_off`, a confirmed sunset
  candidate. `attribution_codec` now MAPS the vocabulary: observer verbs are O, `record_error` and `skip:error*` are E,
  `usage_unreported`, `disable` and `learning` are stand-downs, and an action it does not know is outcome M with reason
  `unmapped_action` (it blocks a verdict like silence and is counted). A shadow-type action with no estimate is written
  `+0` ("would apply, no number"). `test_every_emitted_action_is_mapped` reads every `LayerEvent` emit site in `app/*.py`
  with the AST and fails on an unmapped literal or prefix; modules whose action arrives through a parameter are listed and
  fail safe (unmapped is M).
* **The chat is the unit.** The fold keeps eligible, fired and observed chats per cell (a header-less call joins an
  inferred burst), and counts active days (at least 5 considered calls). Calls in a chat are correlated, so the verdict
  engine gates on chats and days, not only calls.
* **booking_defect** counts only calls that could have booked: status 200 and provider-reported usage. Failed or estimated
  applied calls are counted as `A_not_ok`.
* **model_req** is the caller's model from `Metrics.record(original_model)`, never the rewritten body (the router sets
  `body["model"]` before the stage); `test_the_requested_model_is_the_callers_not_the_rewritten_one` forces a downshift.
* **Two effort vocabularies.** `effort` is the folded value Reports and `/analytics/v1` already show (the router ignores
  `output_config.effort`); `effort_raw` is what the client sent. Both are stored and filterable, and the payload publishes
  how often they differ.
* **Switch history.** `features.set_state` and `clear_state` notify listeners (a store-level hook), so the PUT route, a
  savings-profile switch (`source="profile"`) and any other caller are logged the same way and never as `observed`.
* **Closed reason set at write time.** A stand-down reason is stored only if it is in the generated closed set
  (`attribution_classes.known_reasons()`), else `other`; `error:<Type>` collapses to `error`.
* **Files.** `attr.salt` follows the database directory, has the env override `CHEAPER_ATTR_SALT_FILE`, and is tightened by
  `_harden_perms`. The module names no home-directory literal, so `tests/test_test_isolation.py` still holds.
* **Wording and names.** The ranking lens is `rank_by` (value, speed, cost, low_risk), never a state change (the word
  `profile` belongs to the savings-profiles lane). Grades are `counted` (layer-reported) for apply and overhead. Value is a
  "price range (estimator error not included)" of API-equivalent spend. The family `working` is `contributing`, and the
  codes `saving` and `modest` are `meaningful` and `minor`.
* **Cache-break guardrail.** The fold compares the cache-read share of a feature's applied calls with its other calls;
  a drop of 0.2 or more over at least 50 applied calls is a (non-causal) breach and feeds `net_negative`/`investigate`.

Not changed, and why: forget parity (below), compaction and retention (the maintenance supervisor owns metrics.db housekeeping;
the owner's retention call is D2), the scorecard and learner endpoints (deferred).

## A catalog layer's own fault or breaker stand-down (added after the merge with the layer-timing change)

`layer_catalog.call_layer` swallows a layer's fault and, since the layer-timing change, skips a layer the latency
breaker has switched off for five minutes. Neither reached the evidence record: such a layer was "on" with no event,
which reads as silent and could be judged `silent_inert`. Now `call_layer` tells the record, fail-open
(`layer_catalog._evidence`, a late guarded import, so no module cycle and no request is ever touched):

* a fault in the layer's own call, or a return the runner cannot use, is outcome **E** for that layer only
  (`attribution.note_error`);
* a breaker skip is the closed reason `layer_breaker` (`skip_reasons.json`, class **error**: the layer was shut off for
  being too slow, which is its own cost, never "nothing to do" and never a plumbing stand-down that hides it).

The module name is mapped back to the layer id (`cluster_reuse` is layer `cluster`). A module shared by several layers
(the adapters) cannot say which one faulted, so it is left unmapped rather than blame the wrong layer.
Tests: `tests/test_attribution_capture.py` (`test_a_catalog_layer_that_faulted...`, `test_a_layer_the_latency_breaker...`),
`tests/test_attribution_classes.py::test_every_listed_reason_names_the_line_that_emits_it` (the emitting line is pinned).

## Red-green-red proof

`scripts/mutate_attribution_capture.py` plants nine one-line defects in a scratch copy (refuses to run elsewhere:
`MUTATE_IN_SCRATCH=1`), each aimed at a behaviour the capture depends on, and requires the named test to go red:
the stage's status/usage plumbing (booking), the switch-change listener, the route registration, both catalog layer
hooks, the fault-to-outcome-E mapping, the chat hash, the forget match and the `/healthz` capability flag. A control run
first proves the named tests are green unmutated; every file is restored and compared by sha256. Run it through
heavy-run on a host with the gateway's Python dependencies (the remote host's `/usr/local/bin/python3` has them).

## Known limits (stated, not hidden)

* Layers outside the generic stage (the trim seam, `success_bias`, `constrain` when nothing else is on) are not in
  `call_attr.layers` unless the stage ran; their ledger rows are counted as `unmodeled_booked` and show up in the
  read API as ledger rows without exposure (`exposure_unknown`), not as a feature that did nothing.
* `decisions.session` and `layer_events.session` still hold the raw `x-session-id` (pre-existing, not changed here).
* The chat hash needs a session header. Claude Code is documented in a code comment as not sending `x-session-id`;
  whether it sends `x-claude-code-session-id` is UNVERIFIED until the wire check (baseline tier T-wire) runs.
* `fallback` is inferred (the served model differs from the model the stage ran with); it is not a direct signal.
* The attribution-off switch (`CHEAPER_ATTRIBUTION`) defaults to ON: owner decision D1 of the design.

## The layer session key for Claude Code (spec 003 R2, 2026-12-23)

**Why.** Claude Code sends `x-claude-code-session-id`, not `x-session-id`, so session-keyed layers stood down
with `no_session` on its traffic.

**Flag.** `CHEAPER_CLAUDE_SESSION_KEY=1` (also `true`, `yes`, `on`). **Default off**: without it no served request
changes.

**Key.** `attribution.session_key(headers)`: a non-empty `x-session-id` unchanged, whatever the flag says; else,
with the flag on, `cc:` plus `chat_hash(<session id> NUL <agent id, or empty>)`; else empty. Whether a sub-agent
reuses its parent's session id is **unverified**, which is why the agent id is part of the key. It never raises, and
is empty when no salt is available.

**Who gets it.** In `/v1/messages`: the success-bias seam and its post-usage hook, `layers.apply_request`,
`more_layers.apply_more`, `constrained_decode.plan` and the learning store. In `/v1/chat/completions`: the learning
store only. `METRICS.record`, the Meta forward and fallback, and the provider routes keep the raw `x-session-id`.

**What is not stored.** Neither the raw Claude Code ids nor the `cc:` key reaches the metrics database: layers are
handed a `record_event` wrapper that writes the row under the ledger's own `session`, so the tagline's
`/metrics?session=` answer does not change. The learning store hashes the session into its conversation id. A layer
with a store of its own now sees the `cc:` value as its session; those stores were not audited.

**Before turning it on.** Switched-on session layers start acting on Claude Code traffic. `success_bias.seam`, which
calls `decide`, receives the new value, so this needs the decide-path owner's review (board rule 1). `decide()` itself
is unchanged.

**Tests.** `tests/test_session_key.py`: the truth table, the real route with the flag off and on, two agent ids, one
value for every layer and learning call, and a byte scan of the database with a positive control.
