# Adoption table: the older layer libraries under the generic stage

Written 2026-12-21 by the adoption thread (`wt/build-adopt`). Code: `layer_catalog.py` (`ADOPTED`, `RUN_NAMES`,
`call_layer`, `call_post`, `BOOKED_NAMES`), `adopt_adapters.py`, `more_layers.py` (`_code_modes`, the stage loop,
`_Sink.record`), `features.py` (the `wired` post-processing). Tests: `cli/assets/gateway/tests/test_layer_adoption.py`.

## What changed, and why

About 35 layer libraries had `wired=False`, so the Features tab, desktop panel and web admin listed switches that
refused (`not_wired`). Newer layers already run in ONE stage in `more_layers.apply_more`. That stage now also runs every
id in `layer_catalog.ADOPTED` (36 ids), after the catalog rows, in `RUN_NAMES` order, and the features of those ids are
`wired=True`. Nothing else about a request changes: every layer is off by default, `shadow` records its decision and
returns the caller's own body, `on` does what the module's own doc says it does.

Three kinds of entry, 36 in all:

* 27 `adopted`: the module has `pre_forward(body, *, ...)` (module level, or a documented default instance).
* 9 `adapter`: the module has a sound request-body API and no `pre_forward`; `adopt_adapters.py` adds one thin
  function each. No module was edited.
* 8 of those 36 had no Feature row at all (`diff_context`, `set_norm`, `temp_adapt`, `prompt_compress`,
  `tool_result_reuse`, `rewrite`, `except_extract`, `sum_trigger`); `layer_catalog.NEW_ROWS` registers them, and
  `layer_kit.LAYERS` gets their names. `max_tokens_adapt` had a Feature row but was missing from `layer_kit.LAYERS`
  (so `layer_mode` said `off` for it forever); it is added to the hand list.

## How the stage calls a layer

`call_layer(mod, body, count=, **kw)` passes only the keywords the module's `pre_forward` names (signature cached per
function). A bare `**kw` (the default-instance wrappers) gets only `headers, env, session, sink`. A return that is not
`(body_of_the_same_type, ctx)` is counted `more.layer_shape_error` and treated as unchanged; a fault is counted
`more.error`; neither reaches the request. After the response, `call_post` runs the module's `post_usage(ctx, usage,
...)` with the keywords it accepts, or, for an adapter whose `ctx` is an `on_complete` callback, `ctx(usage)`.
`parallelism_throttle.post_usage` releases an in-flight slot, so it runs for a failed call too (`POST_ALWAYS`).

## Booking

`BOOKED_NAMES` = `type_strip, dup_line, docstring_compress, set_norm, error_template, path_norm`: body rewrites whose
`apply` event carries `est_tokens_avoided` and an `est_basis` and that book nothing themselves. They book through
`_Sink.flush_code` exactly like a catalog `code` layer (only after the call succeeded, only when applied, only with a
basis; a shadow would-save books nothing). Every other adopted layer is counted only (planners, observers) or books
its own rows in its own `post_usage` through the `record_event` it is handed (`ast_diff`, `substring_hoist`,
`loop_unroll`, `partial_eval`), so booking them here would count twice. `ESTIMATED_LAYERS` now ends with all of
`ADOPTED`, a superset of `BOOKED_NAMES`: any row an adopted layer writes is an estimate.

## Cost of the stage (spec section 8: 200 ms at p95)

The old stage called `layer_kit.layer_mode` once per catalog name. With 159 names that is about 103 us per request with
everything off (measured, `timeit`, 121 environment keys). The stage now takes the effective environment once, keeps
the `CHEAPER_LAYER_*` keys whose value is `shadow` or `on`, maps them back through `ENV_TO_ID` (built once at import
from `layer_kit.LAYERS`), and calls `layer_mode` only for that short list, so the kill-all switch and
`x-cheaper-layers-off` still apply unchanged. Measured with all layers off: **5.8 us per call** for the active-name
pass (`more_layers._code_modes`), 21.6 us through `features.effective_env()` as `apply_more` calls it. Target was 1 ms.
`test_active_names_equal_the_old_per_name_loop` pins parity (same names, same order) over 13 env/header cases.

## The table: adopted and adapter (36)

Evidence for each is the `pre_forward` line in the module (read, then run in shadow, on and off by
`test_layer_adoption.py`), or the entry point the adapter calls.

* adopted: `max_tokens_adapt` (pre_forward 213), `topp_adapt` (136), `loop_unroll` (582), `structured_output` (516),
  `type_strip` (499), `branch_prune` (766), `block_merge` (385), `ast_diff` (644), `prefix_fork` (309),
  `var_elision` (418), `dup_line` (430), `docstring_compress` (797), `partial_eval` (571), `substring_hoist` (593),
  `parallelism_throttle` (329), `const_prop` (482), `tokenizer_norm` (580), `dead_code` (498), `early_exit` (module
  level 436, default instance), `pre_inject` (592, default instance), `cluster` (module `cluster_reuse`, 626, default
  instance), `diff_context` (521), `set_norm` (428), `temp_adapt` (170), `prompt_compress` (404), `tool_result_reuse`
  (module `tool_result_cache`, 521), `rewrite` (module `query_rewrite`, 648).
* adapter: `error_template` (`apply`, 351), `path_norm` (`apply`, 295), `array_trunc` (`rewrite_body`, 353),
  `except_extract` (`scan_request`, 415), `sum_trigger` (`observe`, 502), `pattern` (module `pattern_cache`,
  `observe`, 447, returns an `on_complete`), `model_switch` (`observe_request`, 444, returns `done(usage)`),
  `effort_downgrade` (`observe_request`, 249, advice ignored), `depth_limit` (`apply_depth`, 443, a seam-shaped
  observer that acts on nothing).

Behaviour notes found while reading, none of them changed here:

* `early_exit`, `pre_inject`, `model_switch`, `effort_downgrade`, `depth_limit`, `cluster`, `pattern`,
  `prefix_fork`, `block_merge`, `sum_trigger`, `except_extract`, `parallelism_throttle` and `max_tokens_adapt` are
  observers: they record a decision and never edit the request, in any mode. Their value is the counters.
* `temp_adapt`, `topp_adapt`, `structured_output` and `tokenizer_norm` write only behind their own gates (an explicit
  `allow_write`, an opt-in, an approved-rule list). The stage passes none of those gates, so `on` behaves as
  `shadow` for them until a caller supplies one.
* The stage does not read tool results for any layer that did not already do so; `ast_diff`, `branch_prune`,
  `var_elision`, `dead_code`, `diff_context`, `tool_result_reuse`, `error_template`, `path_norm`, `array_trunc`
  already rewrite or measure tool results in their own modules, each with its own guards.
* A rewrite stage that runs before the cache layers (`hoist`, `delta`) changes the bytes they digest. It does so
  for the catalog layers already; the adopted rewriters inherit the same position and the same default (off).

## The table: held (20)

A held layer keeps `wired=False` (the seven that have a Feature row) or has no row. Each reason names the seam the
layer needs and the line that says so.

Features that stay `wired=False` (7 when written; 6 since `success_bias` was wired on 2026-12-21):

* `cascade`: held (replaces the upstream call, re-fires one tier up; cannot stream). `cascade.py:6`, `:9`; only
  `plan_cascade(body)` exists, no `pre_forward`.
* `decompose`: held (runs a model call per sub-task through an injected `call`). `decompose.py:7`, `:171`.
* `local_test_gen`: held (answers the request locally with no provider call, building the whole reply). `answer` at
  `local_test_gen.py:463`, `build_reply` at `:434`.
* `multi_probe`: held (sends one request to two or three providers, two upstream calls). `multi_probe.py:2` ("wired to
  nothing"), `probe_cost` at `:159`.
* `success_bias`: **no longer held (2026-12-21).** The owner lifted board hard rule 1 for this seam. Wired through a
  catalog seam row (`layer_catalog.SEAM_ROWS`, not run by the generic stage, because it changes the model and not the
  body), the keyword-only `router.decide(..., bias_tier=None)` and one `success_bias.seam(...)` call in the
  `/v1/messages` handler. States off/shadow/on, default off; `on` stays inert until `CHEAPER_SUCCESS_BIAS_TAU` and
  `ROUTER_LEARNING=record` are both set. See `2026-12-20-success-bias.md`.
* `relevance_decay`: held (a scorer for a consumer, "NOT an `apply_more` stage"; no event contract and no entry that
  records). `relevance_decay.py:5`, `plan_decay` at `:439`.
* `arg_elide`: held (shadow-only phase two over tool DEFINITIONS; `analyze` is pure and returns an `Analysis`, no
  event is emitted, and the ledger row needs `record_kwargs`). `arg_elide.py:1`, `analyze` at `:293`.

Modules with no Feature row that stay without one (13); none is in `layer_catalog.NAMES`, `features.BY_ID` or
`layer_kit.LAYERS`, and none is imported by any other app module:

* `budget_allocator` (layer `allocate`): held (advice for other layers; no request entry). `budget_allocator.py:8`,
  `ceiling_for` at `:241`.
* `cheap_validate` (layer `validate`): held (a stream observer and judge call). `decide` at `cheap_validate.py:225`,
  `new_run` at `:676`.
* `constrained_decode` (layer `constrain`): **no longer held (2026-12-21).** Wired through a catalog seam row
  (`layer_catalog.SEAM_ROWS`, not run by the generic stage) and one small `app.py` seam on the response stream; shadow only, default off.
  See `2026-12-21-constrained-decode.md` section 6.
* `context_pack`: held (a scorer returning a Plan; records no event). `shadow_plan` at `context_pack.py:606`.
* `elision` (layer `elide`): held (observer that writes a `tokens_avoided = 0` ledger row; the harness runs the tools).
  `elision.py:5`, `:54`.
* `external_memory`: held (a per-session store with its own `ingest`; no pre_forward and no mode switch).
  `external_memory.py:656`.
* `field_prune`: held (library; "nothing calls it", `on` clamped to `shadow`). `field_prune.py:3`.
* `packing`: held (edits `cache_control` TTLs; its order against `hoist` and `delta`, which own breakpoint placement,
  is unproven). `packing.py:771`, `:888`.
* `prefetch_elide`: held (pure library, no entry). `prefetch_elide.py:2`.
* `presence_adapt`: held (`pre_forward` requires `family`, `served_model` and `tier`, which only the decide path
  knows). `presence_adapt.py:158`.
* `prompt_drop`: held (library, phase two, no `pre_forward`). `prompt_drop.py:1`, `session_gain` at `:324`.
* `schema_delta`: **no longer held (2026-12-21).** It now has an entry point, `schema_delta.pre_forward`, and a catalog row
  (`kind: "code"`, group Tools) run by the generic stage; its `HELD_ROWS` entry is removed. It rewrites a JSON array of similar
  objects as `{"columns", "rows"}` inside one text block, with a round-trip proof per array; the cross-block repeat and the
  spec's schema reference are shadow measurement only. See `2026-12-21-dead-branch-set-schema-delta.md`.
* `template_select`: held (`begin(req_headers, session=, model=, record_event=)` picks a system-prompt template for
  a router; needs the outcome row). `template_select.py:981`.

Not layers (helpers, no mode switch): `cache_prefix`, `code_layer`, `context_advice`, `sampling_plan`.

## Unverified

The repository tests were not run (the owner ordered implementation first). What ran: `python3 -I` stubs over the
new test file (13 tests), and the import and registry smoke. `tests/test_features.py` pinned `parallelism_throttle`
as unwired; its one line was updated to the new state. `tests/test_layers_endpoint.py` compares to the list itself.
Any other test that counts `layer_kit.LAYERS` (177 now) or `features.FEATURES` (181 now) is for the later test pass.
A decision seen in shadow on a synthetic request is not a measured saving on real traffic.

## Held rows in the Features tab (added after the adoption pass)

Every held library that had no `Feature` row now has one, from `layer_catalog.HELD_ROWS` (fifteen: regex_simplify, env_collapse, budget_allocator, cheap_validate,
context_pack, elision, external_memory, field_prune, packing, prefetch_elide, presence_adapt, prompt_drop,
schema_delta, template_select). The row is `wired=False`, `live=False`, on/off only, so the gateway Features tab, the desktop panel and the
web admin list it under "Not wired yet" with its reason and a disabled switch: a switch can never claim an effect it does not have. A layer
leaves `HELD_ROWS` when it gains a `pre_forward` and moves to `ADOPTED` or `ROWS`. Test: `tests/test_layer_held_rows.py` (written, not run).

## `incremental_inject` (added 2026-12-21, the held incremental-tools seam)

The 1,010-line manifest-injection library (branch `claude/layer-incremental-tools-add073`, commit `4ef8123`) was held
because the old patch gave it its own call in `app.py`. It is now adopted: module `incremental_inject.py`, one
`NEW_ROWS` entry (group Tools, with a row-level `proof` text the generic `feature_kwargs` now honours) and one
`ADOPTED_DIRECT` id. **`app.py` is not edited at all.** The generic stage already does what the old seam did: it runs
after resize and before hoist and delta, it takes the ORIGINAL request headers for `x-cheaper-layers-off`, it hands the
layer `session`, `sink` and `env`, and it calls `post_usage(ctx, usage, record_event=, model=, request_id=)` after a 200
whose usage the provider reported. The one difference was in the module: its `post_usage` insisted on the raw
`status`/`usage_source` keys, which the stage's normalised usage does not carry; it now accepts a normalised dict and
still rejects a raw one that says `status != 200` or `usage_source != "body"`.

It is a different layer from the shadow `incremental_tools` already in the catalog (a 106-line advisor that edits
nothing, kind `advise`, kept as it is with its tests). The two share no module, no env variable and no ledger layer.
Doc: `2026-12-21-incremental-inject.md`. Tests: `test_incremental_inject.py` (99), `test_incremental_inject_route.py` (8, the
real `/v1/messages` route including a layer that raises in `pre_forward` and in `post_usage`).

## `tool_diet` (added 2026-12-21, the held tool-diet branch)

The request half of the tool diet (branch `claude/tool-diet-c7d619`, held because it also edits the shared tagline)
was written against the old hand-edited registries: a `Feature` row in `features.py`, a name in `layer_kit.LAYERS`, a
`DEFAULT_MODES` table making it `shadow` by default, and its own call in `more_layers.apply_more`. None of that was
ported. It is adopted the catalog way: module `tool_diet.py` (with `tool_diet_registry.json`, shared with the CLI's
`cheaper tools`), one `NEW_ROWS` entry (group Tools, row-level `proof`, doc `docs/tool-diet/2026-12-21-tool-diet-design.md`)
and one `ADOPTED_DIRECT` id. **Default `off`**, like every layer; `layer_kit.py`, `features.py`, `more_layers.py` and
`app.py` are not edited.

Two things the generic stage does differently from the old hand-wired call, and what the module now does about them:

- The stage's sink folds only `detail["sums"]` (into `tool_diet.sum.<name>`); the old `detail["counters"]` and its
  sink hook are gone, so the module emits `sums`.
- The sink books observe rows only for its own cache layers, so `tool_diet.post_usage` books its own net-estimate row
  through `record_event` (basis `net_cache_estimate`, class `in_tok`, a net loss as `tokens_spent`). It is NOT in
  `BOOKED_NAMES`, which would book it a second time.

Order: the generic stage runs after resize and before hoist and delta, which is where an edit to `tools` (the head of
the cached prefix) has to happen; a fault in the cache stage keeps the stage's output. Tests: `test_tool_diet.py`
(the decision, the seam through `apply_more`, the self-booked row, and the registry read through Python and through
the Node CLI) and `test_tool_diet_measure.py`.
