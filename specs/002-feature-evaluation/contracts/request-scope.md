# Contract: request scope, conversation plan, shadow helper

Covers FR-006, FR-012, FR-014 to FR-017, FR-021, FR-022, FR-027. Files: `request_scope.py`, `conversation_plan.py`, `route_mode.py`,
`shadow_worker.py`, lane B, lane I, and patches A1, A2, A5, A6 for lane A.

## `request_scope.py`

A plain ASGI wrapper plus one hook on the shared HTTP client. It holds one `Scope` per request in a context variable.

| Name | Behaviour |
|---|---|
| `RequestScopeMiddleware(app)` | Reads and removes `x-cheaper-rid`. Notes the time when the last body part arrives. Passes web sockets and start-up events untouched |
| `on_provider_request(request)` | Client hook, runs before every provider call. For a `POST`: stops the waiting clock once, then claims the id once |
| `on_tail(fn)` | Runs `fn` once, after the first part of the answer was sent. Errors are counted, never raised |
| `waits()` | `{count, total_s, p50_ms, p95_ms}`; percentiles over the last 100 requests |
| `ClaimRefused` | Raised by the hook on 409, on an unknown id and when the front door cannot be reached. The wrapper turns it into a closed, empty answer, counts it, and logs no stack trace |

Rules:

1. No `x-cheaper-rid` or no `CHEAPER_FRONT_URL`: no claim. The engine still works alone.
2. The claim call has its own small client, 500 ms limit, kept alive. It never goes through `on_provider_request`.
3. In triage mode (`MODE=triage`) the first provider call is the classifier, so that is where the claim happens. This is accepted.
4. For an answer with status 400 it reads at most 8 KB of the body, still passes it on unchanged, and calls
   `conversation_plan.refused()` when it contains "bound to a different conversation".
5. It stores no header and no body.

## `conversation_plan.py`

| Name | Behaviour |
|---|---|
| `begin(body, headers)` | Called once per request, right after the body is parsed and before any feature runs. Finds or makes the `ConversationPlan` and puts it in the scope |
| `mode_for(feature, live)` | Called by `layer_kit.layer_mode` as its last step |
| `pinned(feature)` | True when this conversation has the feature in its plan. The latency breaker asks before it honours a trip |
| `broken(why)`, `refused()` | Mark the plan. `refused` also suspends its features for new conversations until `edit_zones.json` holds a newer lab run for them |
| `counts()` | `{active, late, broken: {why: n}, refused}` |

How a plan is made:

1. The key exists: use the plan. If a feature's module digest changed, mark it `version`.
2. No plan, and the messages already hold an answer: a `late` plan, no features.
3. No plan, first request: every byte-changing feature (`EditZone`) that is `on` now, is not tripped and is not suspended. Level 2 or
   higher, or observe mode: none.

`mode_for(feature, live)`: not byte-changing, or no scope: `live`. Broken plan: `off`. In the plan: `on`, whatever `live` says.
Not in the plan: `off` when `live` is `on`, otherwise `live`. The kill switch and the kill header still win over everything, and
mark the plan `straight`.

Reads come from memory; writes go to `plans.db` in the background and are flushed at stop. If the file cannot be written, plans
stay in memory and the problem is reported once.

## `route_mode.py`

`current()` returns `observe` or `save` from `Connection.claude.mode`, read at most once a second. No file: `save`, which is today's
behaviour. The value is fixed per conversation through the plan.

## Patches for lane A

- **A1**: `app.add_middleware(request_scope.RequestScopeMiddleware)` as the outermost wrapper; `event_hooks={"request":
  [request_scope.on_provider_request]}` on `_client`; `conversation_plan.begin(body, request.headers)` after `json.loads` in `messages()` and
  `chat_completions()`; include `resources_api.router` and `scorecard_api.router`, which start as empty routers and are filled by their
  own tasks.
- **A2**: the session is `x-session-id`, else `x-claude-code-session-id`; the agent is `x-claude-code-agent-id`. Features get
  a hash of both, so two agents never share state. The raw value is not stored.
- **A5**: in observe mode, run the decision and the features for the record, then send `raw` and the original headers. Test: the bytes
  the provider receives equal the bytes the client sent, with every feature `on`.
- **A6**: `/healthz` gains `machine: {level, recycle}` from `backoff`; the recorder starts and stops with the app.

## `shadow_worker.py`

One helper process. Parent side: `submit(call_id, body, model, features)`, `stop()`, `stats()`. Child side: `python -m shadow_worker`.

| Rule | Value |
|---|---|
| Started | At the first job, not before. Never at level 1 or higher |
| Priority | `nice` 10 |
| Ends | 60 idle seconds; input closed; parent gone; memory over 300 MB; level 1 or higher; `max_life_s` |
| Queue | One running, one waiting. A new job replaces the waiting one, and `dropped` goes up |
| CPU | At most 5% of one core over 10 minutes. A job takes the next features in turn until their expected time reaches 100 ms |
| Stuck | No result in 5 seconds: the helper is ended, the feature is noted as `timed_out`, the turn moves on |
| Messages | 4-byte length and JSON both ways. Text stays in memory |
| Turned off | `CHEAPER_SHADOW_INLINE=1` runs shadow work in the request, as today |

`more_layers` hands over with `on_tail`, so nothing is copied before the request has left.

**Evidence row** (lane I): the row for a call is written when the helper answers or after 5 seconds. Its mode map lists `on` features and
only those shadow features that were evaluated. Others are absent, which already means off. Test: with sampling on, no feature gets
the verdict `silent_inert` because it was skipped.

## Stage deadline and loading (lane B)

- Between two features `more_layers` checks the time since the request arrived. Past `wait_one_ms` it returns the original body, marks the plan
  `deadline` and counts it. A single feature that never returns is covered by the front door's take-back.
- The breaker keeps its rules, except that a tripped feature stays `on` where `pinned()` is true.
- At start, before the engine reports ready, modules of features that are `on` are imported. Shadow modules are imported in the helper.
  A feature that is off is never imported.
