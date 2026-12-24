# Tasks

Spec: `spec.md`. Lanes 2, 3 and 4 run in parallel with each other and with lane 1. Implementer: Sonnet, medium (T2 high).

**Every task:** sparse worktree under `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/`; read the alignment board
first; write the test and see it fail; commit source, test and doc together; push to `origin/dev` as its own call and read
it back. Run pytest from `cli/assets/gateway` with explicit paths:
`/Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py --local --reason "remote hosts lack pytest" -- python3 -m pytest <paths> -q`
(`tests/conftest.py` already isolates the features file). If a test pins a source line number (`skip_reasons.json`,
`attribution_classes.py`), update the pin in the same commit.

App paths are under `cli/assets/gateway/app/`, tests under `cli/assets/gateway/tests/`.

## Lane 1: `app.py`, one writer, in order
Starts now. The `cheap_validate` seam (worktree `validate-seam`, another session) edits the same lines: fetch before starting and
before pushing, and if it landed first, rebase onto it.

- [ ] **T1 quota feed (R1, AC1).** Files: `app.py`, new `test_quota_seam.py` (it is in the patch),
  `docs/infra-savings/2026-12-20-quota-scheduler-handler-seam.md`.
  - Run `git apply --check docs/infra-savings/2026-12-20-quota-scheduler-handler-seam.patch` at the tip. If it fails, redo the
    seven edits from the table in that doc, keeping the `constrain` and `validate` arguments.
  - Fails before: `test_shadow_copies_only_the_allow_list_reports_the_loop_and_still_relays_every_byte`.
  - Also run: `test_forward_usage`, `test_app`, `test_more_layers_seam`, `test_layer_shadow`, `test_layer_shadow_route`,
    `test_quota_scheduler`, `test_quota_stage`, and the `cheap_validate` seam test if it landed.
  - `decide` path: not touched. Done: tests pass and the doc says applied, with the commit.
- [ ] **T2 session key (R2, AC2 to AC4), after T1.** Files: `attribution.py`, `app.py`, new `test_session_key.py`,
  `docs/attribution/2026-12-21-attribution-capture.md` (the flag, the key, what is not stored).
  - Pass `layer_session` to `success_bias.seam` and `.post_usage`, `layers.apply_request`, `more_layers.apply_more`,
    `constrained_decode.plan`, `learning_store.observe_request` (both handlers), and the `cheap_validate` hook if it landed.
    Give each `record_event` the wrapper.
  - Tests: the key function's truth table; the real `/v1/messages` route with the flag off and on; two agent ids; the seam and
    the learning store get the same value; a byte scan of the database for a sentinel id and its `cc:` key, with a positive
    control that a sent `x-session-id` is found; `METRICS.record` still gets `session == ""`.
  - Fails before: the flag-on route test (`hoist` reports `no_session`).
  - Also run: `test_app`, `test_more_layers_seam`, `test_layer_seam`, `test_learning_seam`, `test_success_bias_seam`,
    `test_session_tool_share_route`, `test_incremental_inject_route`, `test_attribution_capture`, `test_attribution_store`,
    `test_quota_seam`.
  - `decide` path: **yes, a caller's argument.** `decide()` is unchanged, but `success_bias.seam` gets a new `session` value with
    the flag on, so it needs a rule 1 review before merging; the parent session assigns the reviewer. Done: tests pass, default off, review recorded on the board.

## Lane 2 [P]: `dead_code`
- [ ] **T3 keep generators (R4, AC6).** Files: `dead_code.py` (`_plan_list`), `test_dead_code.py`,
  `scripts/dead_code_mutation_check.py`,
  `docs/infra-savings/2026-12-21-dead-code.md`.
  - Skip a run when any node in it is one of `dead_branch._BAD`'s five types. Cover both the tail after a terminator and
    `if False:`.
  - Tests: `return; yield`, `raise; yield`, `if False: yield`, and one each for `await`, `global`, `nonlocal` are untouched;
    `return 1; x = 2` still loses `x = 2`. Compile both versions and compare `inspect.isgeneratorfunction`.
  - Fails before: the three `yield` cases. Done: tests pass and a mutant that removes the guard is caught.

## Lane 3 [P]: preflight calibration
- [ ] **T4 estimate against provider tokens (R3, AC5).** Files: `preflight_budget.py` only (not `context_advice.py`), new
  `test_preflight_calibration.py`, new `scripts/preflight_calibration.py`, `docs/infra-savings/2026-12-21-preflight-budget.md`.
  - Replace the module's `post_usage`: emit a `LayerEvent` with action `observe` and `detail["sums"]` holding integer `n`, `est`,
    `actual` and one ratio bucket per model family. Keep `estimated_tokens` in the detail for `unknown_model` too.
  - The script reads a saved `/api/v1/layers` JSON file and prints count, mean ratio and buckets per family. No network, no token.
  - Tests: hand-computed sums; missing usage, an image and mode `off` record nothing; body identity; the script on a fixture.
  - Fails before: the sums test (`post_usage` returns `None` and emits nothing).
  - Also run: `test_context_advice_layers`, `test_more_layers`, `test_more_layers_seam`.
  - Done: tests pass. The doc says the real-traffic table is empty until someone runs shadow, and that other layers which edit
    the body after the estimate skew the ratio.

## Lane 4 [P]: cache rates
- [ ] **T5 catalog ratios (R5, AC7).** Files: `cache_prefix.py` (`record_usage`, `CacheCtx`, `EST_BASIS`), `relevance_decay.py`
  (`_price`), `test_cache_prefix.py`, `test_relevance_decay.py`, `docs/infra-savings/2026-12-21-relevance-decay.md`.
  - Carry the request's `model` in the context. Read `pricing.rates_for(pricing.resolve_model(model))`, imported lazily; divide by
    `in`. No model or no row: today's constants. `EST_BASIS` text is read nowhere else in `cli` or `scripts` (searched at
    `cddf7bc1`), so it may change.
  - Tests: AC7's two figures; the existing `test_cache_prefix.py:198` value stays; a `relevance_decay` replay on `claude-opus-5-6`
    prices at 0.05.
  - Fails before: the 9,500 figure (today 9,000).
  - Also run: `test_hoist`, `test_delta_context`, `test_delta_context_usage`, `test_more_layers`, `test_attribution_classes`,
    `test_branch_prune`.
  - Not in this task: other modules with the same constants (`arg_elide`, `early_exit`, `prompt_compress`, `prompt_drop`,
    `query_rewrite`, `prefetch_elide`, `packing`, `result_hash`). List them in the doc as open.
  - Done: tests pass and the doc states which figures change (estimates only, never a served request).

## Close-out (parent session)
- [ ] **T6 records.** Files: the alignment board (own rows only), `docs/alignment/2026-12-23-session-archive-audit.md`. After each
  lane lands, update its row and archive the thread per the spec's "Threads" list. Test: N/A, documentation. Done: read back
  on `origin/dev`, and `list_sessions` shows the archived state.
