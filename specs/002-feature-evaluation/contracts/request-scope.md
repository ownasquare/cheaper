# Contract: request scope, conversation plan, shadow helper

Covers FR-006, FR-012, FR-014 to FR-017, FR-021, FR-022, FR-027, FR-068. Files: `request_scope.py`, `conversation_plan.py`, `route_mode.py`,
`shadow_worker.py`, lane B, lane I, and patches A1 to A7 for lane A.

**Where** and **what** are named above; **how** is this file; the **acceptance criteria** are under "Must be tested". **Who**, **when**, **why**,
**current state**, the wording of the **requirements** and the **definition of done**: [spec.md](../spec.md).

## `request_scope.py`

A plain ASGI wrapper plus one hook on the shared HTTP client. It holds one `Scope` per request in a context variable.

| Name | Behaviour |
|---|---|
| `RequestScopeMiddleware(app)` | Reads and removes `x-cheaper-rid`. Notes the time when the last body part arrives. Passes web sockets and start-up events untouched |
| `on_provider_request(request)` | Client hook, runs before every provider call. For every method except `GET` and `HEAD`, inside a request: claims the id once. The first one that is not a side call also stops the waiting clock |
| `side_call(awaitable)` | Awaits a provider call Cheaper makes for itself, such as the classifier. It is claimed, so the front door can no longer take the request back. Therefore its time counts as waiting and it gets only `time_left()`. After that it is given up and the result is `None`: the router decides without it, as it does today when the call fails |
| `time_left()` | Milliseconds until the stage deadline: 80% of `wait_one_ms` (800 ms), counted from the last body byte. The one place this is worked out |
| `on_tail(fn)` | Runs `fn` once, after the first part of the answer was sent. Errors are counted, never raised |
| `waits()` | `{count, total_s, p50_ms, p95_ms}`; percentiles over the last 100 requests of the last 10 minutes |
| `watch_parent()` | Started with the app when `CHEAPER_FRONT_URL` is set. Every 5 seconds: if the parent process has changed or gone, the engine ends itself |
| `ClaimRefused` | Raised by the hook on 409, on an unknown id and when the claims port cannot be reached. Not a subclass of an HTTP client error, or `_forward` would turn it into an answer. The wrapper turns it into a closed, empty answer, counts it, and logs no stack trace |

Rules:

1. No `x-cheaper-rid` or no `CHEAPER_FRONT_URL`: no claim. The engine still works alone.
2. The claim call has its own small client, 500 ms limit, kept alive. It never goes through `on_provider_request`.
3. Code that answers a request itself, or joins it to another call, must claim it first. Nothing does so today.
4. For an answer with status 400 it reads at most 8 KB of the body, still passes it on unchanged, and calls
   `conversation_plan.refused()` when it contains "bound to a different conversation".
5. It stores no header and no body.

## `conversation_plan.py`

| Name | Behaviour |
|---|---|
| `begin(body, headers)` | Called once per request, right after the body is parsed and before any feature runs. Finds or makes the `ConversationPlan` and puts it in the scope |
| `hands_off(body)` | True for a request that only checks whether an action is allowed (below). Pure |
| `mode_for(feature, live, killed)` | Called by `layer_kit.layer_mode` as its last step |
| `trim_config(cfg)` | `trim` reads its switch once at start, not through `layer_mode`. This gives `layers.apply_request` the settings for this conversation by the same table as `mode_for` |
| `pinned(feature)` | True when this conversation has the feature in its plan. The latency breaker asks before it honours a trip |
| `broken(why)`, `refused()` | Mark the plan |
| `counts()` | `{active, late, broken: {why: n}, refused}` |

**The key** is a hash of session, agent and the first message. `cache_control` is left out of it, because Claude Code moves its markers
from turn to turn.

**How a plan is made or read**

1. The key exists, in memory or else in the file: use the plan. Count the messages with role `assistant`. If there are more than one more than
   in the last request that left for this conversation (`ConversationPlan.answers`), or if there are any while no request has left yet, turns
   went round Cheaper: mark the plan `straight`. A repeated request, or one after going back in the conversation, has the same number or
   fewer and changes nothing.
2. The module of a planned feature has changed: keep using it and set `updated`. Stopping would surely change the text; the new code may
   not.
3. No plan, and the messages already hold an answer: a `late` plan, no features.
4. No plan, first request: every byte-changing feature (`EditZone`) that is `on` now, is not tripped and is not suspended. Level 2 or
   higher, or observe mode: none.

**Permission checks are left alone.** In auto mode Claude Code may send its own small request to ask a model whether an action is safe. Changing
its text or its model would weaken a protection the user relies on. `hands_off(body)` is true when the JSON in `metadata.user_id` has the key
`fallback_check`, or when there are no tools and `system` holds nothing but Claude Code's own first block. Such a request gets an observe-mode
plan that is not stored, whatever the mode is, and patch A5 sends it as it came.

**What `mode_for` answers**, first match:

| Case | Answer |
|---|---|
| No scope: a background task or a test | `live` |
| Kill switch or kill header | `off`, and the plan is marked `straight` |
| Plan in observe mode, or a permission check | `shadow` when `live` is `on`, else `live`. For every feature, so that no record says "applied" |
| Feature is not byte-changing | `live` |
| Broken plan | `off` |
| In the plan | `on`, whatever `live` says |
| Not in the plan | `off` when `live` is `on`, else `live` |

**A refusal**: `refused()` marks the plan `refused`. If the plan was unbroken and not `updated`, the features are to blame: they are
suspended for new conversations until `edit_zones.json` holds a newer lab run for them. Otherwise the cause is known and nobody is
suspended.

A new plan is written to `plans.db` before its first request leaves (one small insert), with `answers` empty. `answers` and `last_seen` are
written as soon as a request has left. If the file cannot be written, plans stay in memory and the problem is reported once.

`terminate_shadow`, `grok_effort` and `meta_fallback` also read their switch once at start. None of them edits earlier text, so they are
left alone.

## `route_mode.py`

`current()` returns `observe` or `save` from `Connection.claude.mode`, read at most once a second. No file: `save`, which is today's
behaviour. The model router follows `current()` at once. Edits follow the plan: a conversation keeps the mode it started in.

## Patches for lane A

- **A1**: add `request_scope.RequestScopeMiddleware` right after `AttributionMiddleware`, so it stays inside the CORS and host guards, whose
  order `test_admin_cors_security.py` pins; `event_hooks={"request": [request_scope.on_provider_request]}` on `_client`; `watch_parent()` at
  start-up; `conversation_plan.begin(body, request.headers)` after `json.loads` in `messages()` and `chat_completions()`;
  `side_call(_triage_tier(...))` in place of the bare call; `trim_config(LAYER_TRIM_CFG)` where `cfg=` is passed; `code_sha` in the answer of
  `GET /api/v1/features`; include `resources_api.router` and `scorecard_api.router`, which start as empty routers and are filled by their own
  tasks.
- **A2**: one value, `feature_session`: `x-session-id` when the client sends it, as today; else 32 hex of a hash over
  `x-claude-code-session-id` and `x-claude-code-agent-id`; else empty. Only `layers.apply_request` and `more_layers.apply_more` get it.
  `METRICS.record`, `success_bias`, `learning_store` and `constrained_decode` keep the value they get today, because reports look calls up
  by it. The raw id is not stored.
- **A3**: remember a failed model discovery and refresh it off the request path.
- **A4**: keep the address query without `token`; give `passthrough` error handling, `HEAD` and streaming.
- **A5**, observe mode, when `route_mode.current()` is `observe` or the request is a permission check:
  1. no classifier call and no success-bias plan; `decide` runs once;
  2. the decision in force is a pass-through with the model the client asked for, so no saving can be booked. What the router would have
     done goes into the row's reason as `observe: <tier> <model>; <its own reason>`;
  3. what leaves is `raw` with `_fwd_headers(request)`. The edited body is not even built. One exception: a conversation that started in
     save mode keeps its edits until it ends.

  Test: with every feature `on`, the provider receives the client's bytes; no row says a feature acted; every booked saving is zero.
- **A6**: `/healthz` gains `machine: {level, recycle}` from `backoff` and `openai_upstream`; the recorder starts and stops with the app;
  from level 1 on, no classifier call is made.
- **A7**: `PUT /api/v1/features/profile` accepts `enabled` (`profile-and-build.md`).

## `shadow_worker.py`

One helper process. Parent side: `submit(call_id, body, model, features)`, `stop()`, `stats()`. Child side: `python -m shadow_worker`.

| Rule | Value |
|---|---|
| Started | At the first job, not before. Never at level 1 or higher, and not while too many processes run (`machine.md`, `room()`) |
| Priority | `nice` 10 |
| Ends | 60 idle seconds; input closed; parent gone; memory over 300 MB; level 1 or higher; `max_life_s` |
| Queue | One running, one waiting. A new job replaces the waiting one, and `dropped` goes up |
| CPU | At most 5% of one core over 10 minutes. A job takes the next features in turn until their expected time reaches 100 ms |
| Features that remember | One that looks at earlier turns through its own memory (`EditZone.stateful`) sees every call of a conversation or none. Each conversation gets at most 5 of them |
| Stuck | No result in 5 seconds: the helper is ended, the feature is noted as `timed_out`, the turn moves on |
| Messages | 4-byte length and JSON both ways. Text stays in memory |
| Turned off | `CHEAPER_SHADOW_INLINE=1` runs shadow work in the request, as today |

`more_layers` hands over with `on_tail`, so nothing is copied before the request has left.

**Evidence row** (lane I): the row for a call is written when the helper answers or after 5 seconds. Its mode map lists `on` features and
only those shadow features that were evaluated. Others are absent, which already means off. Test: with sampling on, no feature gets
the verdict `silent_inert` because it was skipped.

## Stage deadline and loading (lane B)

- Between two features `more_layers` asks `request_scope.time_left()`. At zero it returns the original body, marks the plan `deadline` and counts
  it. That leaves time to send before the front door takes the request back. A single feature that never returns is covered by the take-back.
- `more_layers._code_modes` collects the features to run from the switches. It must also collect the ones in this conversation's plan, or
  a feature that was switched off would silently stop editing a running conversation.
- The breaker keeps its rules, except that a tripped feature stays `on` where `pinned()` is true.
- At start, before the engine reports ready, modules of features that are `on` are imported. Shadow modules are imported in the helper.
  A feature that is off is never imported.

## Must be tested

Every row of the `mode_for` table. Restart, update of a module, late start, two agents, no session, moved `cache_control`, full disk. A
missed turn, a missed first turn; a repeated request and a step back in the conversation are not missed turns. A refusal after a missed
turn suspends nobody; one without a cause suspends the features. A permission check leaves byte-equal, with the client's model, in save mode
too, in both forms. The classifier's time counts as waiting, and one that never answers is given up in time. The engine ends when its parent is
killed.
