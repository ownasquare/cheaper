# Conversation plan and mode

`cli/assets/gateway/app/conversation_plan.py` and `route_mode.py` (spec 002, task T016;
`specs/002-feature-evaluation/contracts/request-scope.md`; fields in `data-model.md`, "ConversationPlan").

## Why

A provider refuses a request whose earlier text differs from what it saw before. So the features that edit text are
fixed for a conversation at its first request and applied the same way until it ends (FR-014), or not at all
(FR-015). `app.py` calls `begin` (patches A1 and A2); `layer_kit.layer_mode` asks `mode_for` as its last step
(T019, "The stage, the breaker and loading" below), so the plan now governs what the layers do.

## Interface

| Name | Behaviour |
|---|---|
| `conversation_plan.begin(body, headers)` | Finds or makes the plan and puts it in the request scope (`scope.plan`, `scope.killed`). `None` for a body without a `messages` list. Never raises |
| `hands_off(body)` | True for a permission check: `fallback_check` in the JSON of `metadata.user_id`, or no tools and a `system` that is one block beginning `x-anthropic-billing-header:` |
| `mode_for(feature, live, killed)` | The contract's table |
| `trim_config(cfg)` | `cfg` with `enabled` switched by the same table |
| `pinned(feature)`, `has_edits(headers)`, `broken(why)`, `refused()`, `counts()` | As in the contract |
| `byte_changing(feature)` | `EditZone` rule: any zone besides `params` and `cache_marks`, no row, or another `module_sha` |
| `route_mode.current()` | `observe` or `save`, read at most once a second |

A permission check gets an observe-mode plan that is not written anywhere, in save mode too.

The two files, `plans.db` and `connect.json`, are looked for beside `features.json` (`features.store_path()`), which
is the Cheaper folder. So `CHEAPER_FEATURES_FILE` moves them too. `plans.db` is mode 0600 and holds hashes, feature
names, module digests and counts: no text and no session id. When it cannot be opened or written, plans stay in
memory and one warning is logged.

## Choices the contract left open

`module_sha` and the module of a feature are those of `edit_zones.py` (T015, `docs/scorecard/edit-zones.md`); a test
holds the names together. Where they differ, a feature counts as byte-changing.

- **`module_sha` is 8 hex of the SHA-256 of the module file and of each `app/` module it imports itself**
  (`conversation_plan._module_sha`, which the lab script calls; a module that imports none hashes as its own bytes).
  `hoist` marks the cache in `cache_prefix.py`, so the module file alone would have kept a changed edit reading as
  unchanged. Imports of imports are not followed. An unreadable or unparsable module has no digest.
- **The module of a feature** is found as `static_facts.module_of` finds it. A feature whose module file is not there
  is never planned.
- A digest is read once per process, like the code that is running.
- **A request has left** when the answer began and the request had called the provider (`scope.waited`, set by the
  hook of `request_scope`). The interface has no call for it. `answers` and `last_seen` are written then.
- **`killed` wins without a scope too.** The table's first row says `live` there.
- **A kill of a feature that is not in the plan answers `off` and marks nothing.** It changes no byte. The table says
  any kill marks the plan.
- **A scope in which `begin` made no plan** answers `live`. The table has no row for it.
- At `begin`, the plan is also marked `straight` when the kill header names a planned feature, the switch for all
  features is on, or the level is 3, so that it does not depend on a feature asking.
- **A refusal** suspends a feature until `edit_zones.json` holds a `run` id that sorts after the one it was refused
  with (the lab's ids start with the UTC time). Suspensions are in a second table of `plans.db` (`suspended`), which the data model
  does not have. A second refusal of the same conversation is not counted again.
- `counts()` is over the plans in memory, so since the engine started. `broken` counts conversations with edits.
- **`connect.json` that is there but unreadable, or has a `claude` part without a known mode, reads as `observe`.**
  No file, or no `claude` part, reads as `save`.
- A conversation with neither session header is keyed by its system text and first message.
- A suspended feature that has no row in `edit_zones.json` stays suspended until a lab run gives it one.

## Not here yet

- `backoff.level()` is looked for and, while the module does not exist, is 0. `room.short()` exists (T091,
  [line-and-connections.md](line-and-connections.md)), and `gave_up(body, headers)` marks an edited conversation
  `deadline` when its request got no turn in time.
- Trials (T095): `arm` is always empty.
- `has_edits` is from memory only, so it is False after a restart until the conversation's next request. The data
  model has no field in the file to find a conversation by session and agent.
- Every feature that is `on` and has no row in `edit_zones.json` is planned, observers included, as the data model
  says. The file has rows only for features the lab saw edit, so that is most of them, `budget` among them.
- The kill header does not reach `layers.apply_request` itself; only `trim_config` (patch A1) applies it to `trim`.

## The stage, the breaker and loading (T019)

Contract: request-scope.md, "Stage deadline and loading". Files: `layer_kit.py`, `more_layers.py`, `layer_timing.py`,
`layer_catalog.py`. Why: a conversation must keep the edits it started with whatever the switches, the breaker or the
clock do, and the first request of a fresh gateway spent 249 of its 383 ms importing feature modules (T011,
`docs/machine-cost/2026-12-24-stage-breakdown.md`). `conversation_plan`, `request_scope` are looked up in `sys.modules`,
never imported by these four: with no plan and no scope, a layer behaves as before.

**The mode.** `layer_kit.layer_mode` reads the switches and then asks `mode_for`, also when the kill header or switch
says `off` (that marks the plan). A fault in `mode_for` answers `off`: no edit. A layer that is not in `LAYERS` is
`off` without asking.

**The features of a stage.** `more_layers` runs the switched-on catalog layers and also the ones in this conversation's
plan. A module that reads its switch itself (`incremental_inject`) is handed an environment that says what the plan
answered.

**The breaker.** `call_layer` runs a tripped layer all the same when `layer_timing.pinned(feature)` says the plan has
it; `TIMING.allow(name)` answers as before. The trip stands for every other conversation.

**The deadline.** Before each layer, `request_scope.time_left()`. At zero:

- before a layer that is `on` and can edit: the caller's own body leaves, the plan is marked `deadline`, the counter
  `more.deadline` goes up, the stage's evidence says `skip:deadline`, nothing is booked. A slot a layer holds
  (`parallelism_throttle`) is still given back and a 429 still reaches the quota tracker;
- before a watching layer (`shadow`, or one of the five fixed stages that never edit): it is left out, counted, and the
  edits already made stand.

**Choice the contract left open:** the contract says "returns the original body". That is done while an editing layer is
still to run, so that a body edited by only some of the features never leaves. When only watching layers are left the
edits are complete, and giving them up would break the conversation to save nothing. Nothing is checked after the last
layer. `trim` (`layers.apply_request`) runs before this stage and is not covered by the deadline.

**Loading.** Importing `more_layers` runs `preload()`, so `app.py` has the modules of the features that are on before it
reports ready. Watching features are imported too, because they still run inside the request: the contract's "shadow
modules are imported in the helper" starts when `shadow_worker.py` exists (T041), and `preload` then takes `on` only.
The fixed stages' modules are imported at first use, so one that is off is not imported.

Still imported with everything off, because `app.py` imports them (not this task's files): `quota_scheduler`,
`output_budget`, `nonllm_compress`, `success_bias`, `constrained_decode`. A switch turned on while the gateway runs is
imported by the first request that uses it. The cost moved from the first request to the start of the gateway.

**Not covered:** modules with their own switch reader that the generic stage does not run (`env_collapse`, the
parameter planners' own `mode_for`); `conversation_plan._planned` asks the breaker by feature id while stage layers are
timed by module name, so a tripped `cluster`, `rewrite` or `tool_result_reuse` can still be planned for a new
conversation; adapters are all timed as `layer`.

**What the tests of other seams do.** `test_more_layers_seam.py`, `test_more_layers_meta.py`, `test_success_bias_seam.py`,
`test_session_tool_share_route.py` and `test_incremental_inject_route.py` post one conversation with switches changed
in between, so they replace `conversation_plan.begin` with a no-op and do not exercise the plan. The conformance run's
stand-in client has the request hook the product's has.

Tests: `cli/assets/gateway/tests/test_stage_deadline.py`; also `test_layer_kit.py`, `test_layer_timing.py`,
`test_more_layers*.py` and the conformance run.

## Affects

Imports `features`, `layer_catalog`, `layer_kit`, `layer_timing`, `layers`, `request_scope`, `route_mode`.
`request_scope` already calls `refused()` when a 400 says the conversation is bound to another one; with this module
there, that call now has an effect (on a plan only, so none before patch A1). `stores.json` already lists `plans`
and `connect`.

## Tests

`cli/assets/gateway/tests/test_conversation_plan.py`, through the real `RequestScopeMiddleware` with a stand-in
provider, a made-up `edit_zones.json`, made-up module files and a plan file of its own. One test also reads
`scripts/scorecard/static_facts.py`, so a sparse checkout needs `scripts/scorecard`. Not run against Claude Code, a
real provider or the lab; the form of a permission check is the lab's made-up one. The time `begin` takes (SQLite on
the event loop) and the size of `plans.db` are not measured.
