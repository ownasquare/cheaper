# Conversation plan and mode

`cli/assets/gateway/app/conversation_plan.py` and `route_mode.py` (spec 002, task T016;
`specs/002-feature-evaluation/contracts/request-scope.md`; fields in `data-model.md`, "ConversationPlan").

## Why

A provider refuses a request whose earlier text differs from what it saw before. So the features that edit text are
fixed for a conversation at its first request and applied the same way until it ends (FR-014), or not at all
(FR-015). `app.py` calls `begin` (patches A1 and A2); `layer_kit` calls
`mode_for` only after T019. Until then no request changes.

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
