# Where each feature edits a request (spec 002, T015)

Made by `scripts/scorecard/edit_zones.py`, which also writes `cli/assets/gateway/app/edit_zones.json`. Do not
edit the tables by hand: run it again. Run `2026-12-25T0500Z-98542b97`, seed 1, 12 turns, 32000 tokens. Made-up conversations; no provider, key or
transcript. Lab figures, not figures from anyone's use.

## Why

The conversation plan (T016) has to know whether a feature changes bytes the provider checks (research.md
section 3) and whether it remembers between turns. The scorecard groups features by the parts they edit.

## How it is measured

- Each feature alone, `on` (`shadow` when that is all it has), in its own process with its own home and stores.
  Every other switch is off, the Claude session id is passed on (`CHEAPER_CLAUDE_SESSION_KEY=1`), and shapes
  with no id of their own get a made-up `x-session-id`.
- The requests are recorded once from each shape against the strict stand-in with no gateway, then put through
  `layers.apply_request` and `more_layers.apply_more`. The model is left as sent, so routing is not counted.
- Each feature also gets the made-up conversations of the conformance run (spec 005, T010), read from
  `cli/assets/gateway/tests/fixtures/`: the common one, and the variants whose `for` names it, each with
  thinking and streamed without. So "Requests edited" is out of a different number for different features.
  The breaker is off, and `array_trunc` is given `CHEAPER_ARRAY_TRUNC_TOOLS=Bash`, as in that run.
- After each request the feature is told of a successful call: the token and cache figures are those of the
  stand-in's simulated prompt cache (`fake_provider.cache_split`), the output is a made-up 50 tokens.
- Zones: `system`, `tools`, `history` (any message but the newest), `newest`, `params` (any other body field or
  the `anthropic-beta` header), `cache_marks`. Text is compared as the preserved-thinking check compares it.
  A `role: system` reminder is often the newest message, so an edit of the tool result before it is `history`.
- Stateful: the last request of each chat and the last edited one go alone through a fresh process each. Another
  output means `stateful`. A feature that is random would read the same way.
- With every feature off the same run must show no difference, or nothing is written.

## Reading the file

- A feature with no row is byte-changing (data-model.md, EditZone). So is one whose `module_sha` no longer
  matches: 8 hex of the SHA-256 of `cli/assets/gateway/app/<module>.py` followed by each module of that folder
  it imports itself (`conversation_plan._module_sha`, which this script calls), the module being the one
  `static_facts.module_of` names for the id. So a change to a shared engine (`cache_prefix.py` for `hoist` and
  `delta`, `code_layer.py` for the rewriters) stales the row. Imports of imports are not followed.
- `run` starts with the UTC time, so a later run sorts after an earlier one.
- No row means not proven harmless. A feature is never given an empty row.

## Counts

Wired features: 332. With a row: 200. Never edited anything in the lab: 127. Not run by this instrument: 5. Not measured: 0.

## Rows

| Feature | Zones | Stateful | Requests edited |
|---|---|---|---|
| `add_extract` | history, newest | no | 6 of 109 |
| `alias_control` | history, newest | no | 6 of 109 |
| `append_collapse` | history, newest | no | 6 of 109 |
| `array_byteswap_collapse` | history, newest | no | 6 of 109 |
| `array_trunc` | history, newest | no | 4 of 103 |
| `ast_diff` | newest | no | 2 of 103 |
| `attr_collapse` | history, newest | no | 6 of 109 |
| `boilerplate_extract` | history, newest | no | 6 of 109 |
| `bool_extract` | history, newest | no | 6 of 109 |
| `bool_simplify` | history, newest | no | 6 of 109 |
| `budget` | newest | no | 1 of 115 |
| `bytes_decode_collapse` | history, newest | no | 6 of 109 |
| `bytes_split_collapse` | history, newest | no | 6 of 109 |
| `call_extract` | history, newest | no | 6 of 109 |
| `capitalize_collapse` | history, newest | no | 6 of 109 |
| `casefold_collapse` | history, newest | no | 6 of 109 |
| `center_collapse` | history, newest | no | 6 of 109 |
| `cf_flatten` | system, history, newest | no | 6 of 103 |
| `class_hoist` | history, newest | no | 6 of 109 |
| `classmethod_extract` | history, newest | no | 6 of 109 |
| `classprop_extract` | history, newest | no | 6 of 109 |
| `classstatic_extract` | history, newest | no | 6 of 109 |
| `clear_collapse` | history, newest | no | 6 of 109 |
| `comment_promote` | history, newest | no | 6 of 109 |
| `comment_strip` | system, history, newest | no | 6 of 103 |
| `concat_collapse` | history, newest | no | 6 of 109 |
| `const_bytearray_pack` | history, newest | no | 6 of 109 |
| `const_bytes_simp` | history, newest | no | 6 of 109 |
| `const_complex_pack` | history, newest | no | 6 of 109 |
| `const_datetime_simp` | history, newest | no | 6 of 109 |
| `const_decimal_simp` | history, newest | no | 6 of 109 |
| `const_dict_simplify` | system, history, newest | no | 6 of 103 |
| `const_expr` | history, newest | no | 6 of 109 |
| `const_fold` | system, history, newest | no | 6 of 103 |
| `const_fraction_simp` | history, newest | no | 6 of 109 |
| `const_frozenset_pack` | history, newest | no | 6 of 109 |
| `const_list_simplify` | system, history, newest | no | 6 of 103 |
| `const_namedtuple_pack` | history, newest | no | 6 of 109 |
| `const_pathlib_simp` | history, newest | no | 6 of 109 |
| `const_prop` | history, newest | no | 12 of 121 |
| `const_range_pack` | system, history, newest | no | 6 of 103 |
| `const_slice_pack` | history, newest | no | 6 of 109 |
| `const_table` | history, newest | no | 6 of 109 |
| `const_tuple_pack` | history, newest | no | 6 of 109 |
| `const_uuid_simp` | history, newest | no | 6 of 109 |
| `copy_collapse` | history, newest | no | 6 of 109 |
| `count_collapse` | history, newest | no | 6 of 109 |
| `counter_update_collapse` | history, newest | no | 6 of 109 |
| `dead_branch` | system, history, newest | no | 6 of 103 |
| `dead_code` | history, newest | no | 4 of 109 |
| `decorator_extract` | history, newest | no | 6 of 109 |
| `del_extract` | history, newest | no | 6 of 109 |
| `delattr_extract` | history, newest | no | 6 of 109 |
| `deleter_extract` | history, newest | no | 6 of 109 |
| `delta` | cache_marks | yes | 15 of 103 |
| `deque_append_collapse` | history, newest | no | 6 of 109 |
| `deque_appendleft_collapse` | history, newest | no | 6 of 109 |
| `deque_clear_collapse` | history, newest | no | 6 of 109 |
| `deque_popleft_collapse` | history, newest | no | 6 of 109 |
| `deque_rotate_collapse` | history, newest | no | 6 of 109 |
| `dict_clear_collapse` | history, newest | no | 6 of 109 |
| `dict_expand` | history, newest | no | 6 of 109 |
| `dict_get_collapse` | history, newest | no | 6 of 109 |
| `dict_norm` | history, newest | no | 6 of 109 |
| `dict_update_collapse` | history, newest | no | 6 of 109 |
| `diff_context` | newest | no | 1 of 109 |
| `discard_collapse` | history, newest | no | 6 of 109 |
| `dunder_extract` | history, newest | no | 6 of 109 |
| `dup_line` | history, newest | no | 68 of 109 |
| `endswith_collapse` | history, newest | no | 6 of 109 |
| `enter_extract` | history, newest | no | 6 of 109 |
| `entity_coref` | history, newest | no | 6 of 109 |
| `eq_extract` | history, newest | no | 6 of 109 |
| `error_template` | newest | no | 1 of 109 |
| `expandtabs_collapse` | history, newest | no | 6 of 109 |
| `extend_iter_collapse` | history, newest | no | 6 of 109 |
| `finally_simplify` | system, history, newest | no | 6 of 103 |
| `fmt_simplify` | history, newest | no | 6 of 109 |
| `for_else_const_simplify` | history, newest | no | 6 of 109 |
| `for_else_simplify` | history, newest | no | 6 of 109 |
| `for_range_simplify` | history, newest | no | 6 of 109 |
| `for_seq_simplify` | history, newest | no | 6 of 109 |
| `format_collapse` | history, newest | no | 6 of 109 |
| `format_extract` | history, newest | no | 6 of 109 |
| `fstring_simplify` | history, newest | no | 6 of 109 |
| `ge_extract` | history, newest | no | 6 of 109 |
| `gen_expand` | history, newest | no | 6 of 109 |
| `getattribute_extract` | history, newest | no | 6 of 109 |
| `getitem_extract` | history, newest | no | 6 of 109 |
| `getter_extract` | history, newest | no | 6 of 109 |
| `gt_extract` | history, newest | no | 6 of 109 |
| `hash_extract` | history, newest | no | 6 of 109 |
| `hoist` | cache_marks | yes | 15 of 103 |
| `if_const_simplify` | system, history, newest | no | 6 of 103 |
| `if_elif_simplify` | system, history, newest | no | 6 of 103 |
| `if_else_simplify` | system, history, newest | no | 6 of 103 |
| `import_prune` | system, history, newest | no | 6 of 103 |
| `incr_collapse` | history, newest | no | 6 of 109 |
| `incremental_inject` | history, newest | yes | 2 of 109 |
| `index_collapse` | history, newest | no | 6 of 109 |
| `init_extract` | history, newest | no | 6 of 109 |
| `insert_collapse` | history, newest | no | 6 of 109 |
| `inst_extract` | newest | no | 2 of 103 |
| `iter_extract` | history, newest | no | 6 of 109 |
| `join_collapse` | history, newest | no | 6 of 109 |
| `lambda_simplify` | history, newest | no | 6 of 109 |
| `lambda_to_def` | history, newest | no | 6 of 109 |
| `le_extract` | history, newest | no | 6 of 109 |
| `len_extract` | history, newest | no | 6 of 109 |
| `list_expand` | system, history, newest | no | 6 of 103 |
| `list_extend_collapse` | history, newest | no | 6 of 109 |
| `list_pop_collapse` | history, newest | no | 6 of 109 |
| `ljust_collapse` | history, newest | no | 6 of 109 |
| `log_extract` | history, newest | no | 6 of 109 |
| `loop_unroll` | history, newest | no | 6 of 109 |
| `lower_collapse` | history, newest | no | 6 of 109 |
| `lstrip_collapse` | history, newest | no | 6 of 109 |
| `lt_extract` | history, newest | no | 6 of 109 |
| `magic_extract` | history, newest | no | 6 of 109 |
| `maketrans_collapse` | history, newest | no | 6 of 109 |
| `match_const_simplify` | history, newest | no | 6 of 109 |
| `match_simplify` | history, newest | no | 6 of 109 |
| `memoryview_release_collapse` | history, newest | no | 6 of 109 |
| `method_collapse` | history, newest | no | 6 of 109 |
| `method_extract` | history, newest | no | 6 of 109 |
| `multiline_collapse` | history, newest | no | 6 of 109 |
| `ne_extract` | history, newest | no | 6 of 109 |
| `nonllm_compress` | history, newest | yes | 4 of 109 |
| `num_compress` | history, newest | no | 6 of 109 |
| `paren_reduce` | system, history, newest | no | 6 of 103 |
| `partial_eval` | history, newest | no | 6 of 115 |
| `partition_collapse` | history, newest | no | 6 of 109 |
| `path_norm` | history, newest | no | 4 of 109 |
| `pop_collapse` | history, newest | no | 6 of 109 |
| `popitem_collapse` | history, newest | no | 6 of 109 |
| `pure_collapse` | history, newest | no | 6 of 109 |
| `range_unroll` | history, newest | no | 6 of 109 |
| `repr_extract` | history, newest | no | 6 of 109 |
| `result_hash` | newest | no | 2 of 109 |
| `reverse_collapse` | history, newest | no | 6 of 109 |
| `rewrite` | history, newest | yes | 32 of 109 |
| `rfind_collapse` | history, newest | no | 6 of 109 |
| `rindex_collapse` | history, newest | no | 6 of 109 |
| `rjust_collapse` | history, newest | no | 6 of 109 |
| `rpartition_collapse` | history, newest | no | 6 of 109 |
| `rsplit_collapse` | history, newest | no | 6 of 109 |
| `rstrip_collapse` | history, newest | no | 6 of 109 |
| `schema_delta` | history, newest | no | 6 of 115 |
| `set_add_collapse` | history, newest | no | 6 of 109 |
| `set_clear_collapse` | history, newest | no | 6 of 109 |
| `set_difference_collapse` | history, newest | no | 6 of 109 |
| `set_intersection_collapse` | history, newest | no | 6 of 109 |
| `set_norm` | history, newest | no | 6 of 115 |
| `set_symdiff_collapse` | history, newest | no | 6 of 109 |
| `set_union_collapse` | history, newest | no | 6 of 109 |
| `set_update_collapse` | history, newest | no | 6 of 109 |
| `setattr_extract` | history, newest | no | 6 of 109 |
| `setitem_extract` | history, newest | no | 6 of 109 |
| `setter_extract` | history, newest | no | 6 of 109 |
| `sig_cache` | history, newest | no | 6 of 109 |
| `slice_simplify` | history, newest | no | 6 of 109 |
| `sort_collapse` | history, newest | no | 6 of 109 |
| `split_collapse` | history, newest | no | 6 of 109 |
| `splitlines_collapse` | history, newest | no | 6 of 109 |
| `startswith_collapse` | history, newest | no | 6 of 109 |
| `static_extract` | newest | no | 2 of 103 |
| `staticmethod_extract` | history, newest | no | 6 of 109 |
| `string_count_collapse` | history, newest | no | 6 of 109 |
| `string_index_collapse` | history, newest | no | 6 of 109 |
| `string_intern` | history, newest | no | 6 of 109 |
| `structured_output` | newest, params | no | 3 of 109 |
| `sub_collapse` | history, newest | no | 6 of 109 |
| `sub_extract` | history, newest | no | 6 of 109 |
| `substring_hoist` | history, newest | yes | 4 of 119 |
| `swapcase_collapse` | history, newest | no | 6 of 109 |
| `synonym_compress` | history, newest | no | 6 of 109 |
| `template_specialize` | history, newest | no | 6 of 109 |
| `ternary_flat` | history, newest | no | 6 of 109 |
| `title_collapse` | history, newest | no | 6 of 109 |
| `tool_diet` | tools | no | 3 of 109 |
| `tool_result_reuse` | newest | no | 2 of 109 |
| `translate_collapse` | history, newest | no | 6 of 109 |
| `trim` | params | no | 18 of 103 |
| `try_else_simplify` | history, newest | no | 6 of 109 |
| `try_simplify` | history, newest | no | 6 of 109 |
| `tuple_expand` | history, newest | no | 6 of 109 |
| `tuple_unpack_elide` | history, newest | no | 6 of 109 |
| `type_cache` | history, newest | no | 6 of 109 |
| `type_strip` | history, newest | no | 10 of 115 |
| `upper_collapse` | history, newest | no | 6 of 109 |
| `url_short` | history, newest | no | 6 of 109 |
| `valid_extract` | history, newest | no | 6 of 109 |
| `var_elision` | newest | no | 1 of 109 |
| `while_const_simplify` | history, newest | no | 6 of 109 |
| `while_else_simplify` | history, newest | no | 6 of 109 |
| `while_true_simplify` | history, newest | no | 6 of 109 |
| `with_else_simplify` | history, newest | no | 6 of 109 |
| `with_simplify` | history, newest | no | 6 of 109 |
| `ws_norm` | history, newest | no | 6 of 109 |
| `zfill_collapse` | history, newest | no | 6 of 109 |

## Rows the plan would not treat as byte-changing

Seen to edit only `params` or `cache_marks`: `delta`, `hoist`, `trim`.
That is what these conversations showed, not a proof that the feature can never edit text.

## Changed something in the whole gateway, no row here

The conformance run saw these change what left the gateway (`docs/release/feature-conformance.md`); this
instrument saw no edit by the two body stages or does not drive them, so they stay byte-changing: `grok_effort`, `meta_fallback`.

## Never edited anything in the lab

No row. The second column is why, from the feature's registry row or the conformance fixtures, and "not
known" where neither says; the third is what the feature counted about itself.

| Feature | Stated reason | What it counted |
|---|---|---|
| `age_compress` | advisory, it never edits a request | `skip:none` 103, `sum.marked` 0, `sum.marked_tokens_est` 0 |
| `age_density_drop` | advisory, it never edits a request | `sum.flagged_tokens_est` 3568, `skip:none` 101, `advise` 2 |
| `assert_extract` | measure-only: it counts repeated asserts and rewrites nothing | `skip:none` 103 |
| `assert_false_remove` | measure-only: a constant assert is not dead code, so nothing is rewritten | `skip:none` 103 |
| `await_simplify` | measure-only: `await <constant>` raises, so nothing is rewritten | `skip:none` 103 |
| `block_merge` | measurement only: `on` is clamped to shadow | `skip:thinking_in_history` 69, `skip:no_run` 28, `skip:thinking_requested` 9 |
| `branch_prune` | decides only at a cold call (a long gap since the last one), which this run does not wait for | `skip:no_session` 85, `skip:warm_no_memo` 15, `skip:first_call` 5 |
| `cluster` | observer only: `on` is read as shadow | `skip` 98, `observe` 5 |
| `complexity_temp` | planner, it writes nothing without the write gate | `skip:not_low_complexity` 90, `shadow` 13 |
| `cost_drop` | advisory, it never edits a request | `skip:none` 101, `advise` 2 |
| `default_elide` | advisory, it never edits a request | `skip:nothing_eligible` 103, `sum.args_elidable` 0, `sum.est_tokens_would_avoid` 0 |
| `density_recency_age_drop` | advisory, it never edits a request | `skip:none` 101, `advise` 2 |
| `density_recency_reorder` | advisory, it never edits a request | `skip:pool_too_small` 77, `advise` 26 |
| `density_reorder` | advisory, it never edits a request | `skip:pool_too_small` 77, `advise` 24, `skip:none` 2 |
| `density_sum` | advisory, it never edits a request | `sum.flagged_tokens_est` 153690, `sum.flagged` 84, `skip:none` 53 |
| `density_value_trunc` | advisory, it never edits a request | `skip:none` 101, `advise` 2 |
| `dependency_reorder` | advisory, it never edits a request | `skip:pool_too_small` 77, `skip:none` 23, `advise` 3 |
| `depth_limit` | advisory library: the client runs the tools | `advise` 66, `allowed` 66, `limit_change` 42 |
| `docstring_compress` | watch-only, it has no `on` | `skip:no_edit` 73, `skip:no_candidate` 26, `skip:doc_intent` 6 |
| `early_exit` | shadow-only advice: the client owns the loop | `skip:no_session` 85, `continue` 18 |
| `effort_downgrade` | advisory library | `unknown_model` 96, `mid_tool_loop` 4, `no_evidence` 2 |
| `eta_adapt` | planner, it writes nothing without the write gate | `skip:not_deterministic` 99, `skip:no_baseline` 4 |
| `eviction_predict` | advisory, it never edits a request | `skip:no_history` 103 |
| `except_extract` | advisory, it never edits a request | `skip:few_except` 97, `skip:no_repeat` 6 |
| `fieldentropy_truncate` | advisory, it never edits a request | `skip:none` 103 |
| `fmt_spec` | measure-only: a format spec inside an f-string has no reference form | `skip:none` 103 |
| `fragment_cache` | advisory, it never edits a request | `sum.est_tokens_would_avoid` 816, `skip:nothing_eligible` 101, `shadow` 2 |
| `freq_adapt` | planner, it writes nothing without the write gate | `skip:no_history` 103 |
| `freq_age_drop` | advisory, it never edits a request | `skip:short_history` 71, `skip:none` 30, `advise` 2 |
| `freq_anneal` | planner, it writes nothing without the write gate | `skip:below_threshold` 91, `shadow` 12 |
| `freq_compress` | advisory, it never edits a request | `skip:no_history` 103 |
| `freq_compress2` | advisory, it never edits a request | `skip:short_history` 71, `skip:none` 30, `advise` 2 |
| `freq_density_drop` | advisory, it never edits a request | `skip:short_history` 71, `skip:none` 30, `advise` 2 |
| `freq_recency_reorder` | advisory, it never edits a request | `skip:pool_too_small` 77, `skip:none` 26 |
| `freq_reorder` | advisory, it never edits a request | `skip:single_segment` 91, `skip:no_history` 12 |
| `freq_reorder2` | advisory, it never edits a request | `skip:pool_too_small` 77, `skip:none` 24, `advise` 2 |
| `freq_tokencount_drop` | advisory, it never edits a request | `skip:short_history` 71, `skip:none` 30, `advise` 2 |
| `freq_tokencount_reorder` | advisory, it never edits a request | `skip:pool_too_small` 77, `skip:none` 20, `advise` 6 |
| `freq_tokencount_truncate` | advisory, it never edits a request | `skip:short_history` 71, `skip:none` 30, `advise` 2 |
| `incremental_tools` | advisory, it never edits a request | `sum.est_tokens_would_avoid` 736960, `sum.results_would_manifest` 273, `sum.would` 273 |
| `last_access_compress` | advisory, it never edits a request | `skip:none` 101, `advise` 2 |
| `last_access_drop` | advisory, it never edits a request | `skip:none` 103 |
| `last_access_evict` | advisory, it never edits a request | `skip:none` 103 |
| `last_access_sum` | advisory, it never edits a request | `skip:none` 101, `advise` 2 |
| `length_eta` | planner, it writes nothing without the write gate | `skip:below_threshold` 103 |
| `length_freq` | planner, it writes nothing without the write gate | `skip:below_threshold` 103 |
| `length_minp` | planner, it writes nothing without the write gate | `skip:below_threshold` 103 |
| `length_mirostat` | planner, it writes nothing without the write gate | `skip:below_threshold` 103 |
| `length_mirostat_eta` | planner, it writes nothing without the write gate | `skip:below_threshold` 103 |
| `length_presence` | planner, it writes nothing without the write gate | `skip:below_threshold` 103 |
| `length_prior` | planner, it writes nothing without the write gate | `skip:no_history` 103 |
| `length_temp` | planner, it writes nothing without the write gate | `skip:below_threshold` 103 |
| `length_topa` | planner, it writes nothing without the write gate | `skip:below_threshold` 103 |
| `length_topk` | planner, it writes nothing without the write gate | `skip:below_threshold` 103 |
| `length_topp` | planner, it writes nothing without the write gate | `skip:below_threshold` 103 |
| `length_typicalp` | planner, it writes nothing without the write gate | `skip:below_threshold` 103 |
| `lowdensity_drop` | advisory, it never edits a request | `skip:none` 103 |
| `lowfreq_drop` | advisory, it never edits a request | `skip:short_history` 71, `skip:none` 20, `advise` 12 |
| `lowtoolref_drop` | advisory, it never edits a request | `skip:none` 101, `advise` 2 |
| `max_tokens_adapt` | watch-only, it has no `on` | `skip:has_tools` 90, `skip:class_default` 15, `skip:has_thinking` 3 |
| `midstream_cap` | watch-only, it has no `on` | `skip:has_tools` 87, `skip:not_streaming` 18, `skip:class_long_form_or_unknown` 3 |
| `mirostat_eta_adapt` | planner, it writes nothing without the write gate | `skip:not_deterministic` 99, `shadow` 2, `skip:critical_class` 2 |
| `model_race` | advisory, it never edits a request | `skip:ineligible:task_class:default` 98, `skip:ineligible:task_class:summarize` 3, `skip:ineligible:not_light_code_fix` 2 |
| `model_switch` | advisory library | `skip:mid_tool_loop` 66, `skip:unclassified_class` 14 |
| `msg_reorder` | advisory, it never edits a request | `skip:single_segment` 91, `skip:no_history` 12 |
| `parallelism_throttle` | advice only: nothing in the gateway takes it | `observe` 103 |
| `pattern` | shadow-only counter, it changes nothing | nothing |
| `pre_inject` | shadow-only predictor, it never edits a request | `noop` 103 |
| `prefetch` | by design every plan is a no-op: no managed key and no semantic cache | `noop` 109 |
| `prefix_fork` | shadow-only observer | `observe` 90, `skip:own_repeat` 81, `skip:below_min_cacheable` 13 |
| `preflight_budget` | advisory, it never edits a request | `skip:unknown_model` 96, `skip:under_threshold` 7 |
| `presence_anneal` | planner, it writes nothing without the write gate | `skip:below_threshold` 91, `shadow` 12 |
| `prompt_compress` | advisory, it never edits a request | `skip:no_session` 85, `skip:tool_result_turn` 17, `shadow` 4 |
| `prune` | watch-only, it has no `on` | `requests` 103, `skip:no_session` 85, `skip:cache_warm` 13 |
| `quota` | needs low rate-limit headroom in the provider's response headers, which the stand-in does not send | `skip:headroom_unknown` 103 |
| `recency_freq_reorder` | advisory, it never edits a request | `skip:pool_too_small` 77, `skip:none` 24, `advise` 2 |
| `recency_reorder` | advisory, it never edits a request | `skip:pool_too_small` 77, `skip:none` 24, `advise` 2 |
| `recency_reorder2` | advisory, it never edits a request | `skip:pool_too_small` 77, `skip:none` 24, `advise` 2 |
| `remaining_ctx_frequency` | planner, it writes nothing without the write gate | `skip:budget_ok` 103 |
| `remaining_ctx_presence` | planner, it writes nothing without the write gate | `skip:budget_ok` 103 |
| `remaining_ctx_repetition` | planner, it writes nothing without the write gate | `skip:budget_ok` 103 |
| `remaining_ctx_topk` | planner, it writes nothing without the write gate | `skip:budget_ok` 103 |
| `remaining_ctx_topp` | planner, it writes nothing without the write gate | `skip:budget_ok` 103 |
| `remaining_out_frequency` | planner, it writes nothing without the write gate | `skip:budget_ok` 103 |
| `remaining_out_minp` | planner, it writes nothing without the write gate | `skip:budget_ok` 103 |
| `remaining_out_mirostat` | planner, it writes nothing without the write gate | `skip:budget_ok` 103 |
| `remaining_out_presence` | planner, it writes nothing without the write gate | `skip:budget_ok` 103 |
| `remaining_out_topa` | planner, it writes nothing without the write gate | `skip:budget_ok` 103 |
| `remaining_out_topk` | planner, it writes nothing without the write gate | `skip:budget_ok` 103 |
| `remaining_out_topp` | planner, it writes nothing without the write gate | `skip:budget_ok` 103 |
| `remaining_out_typicalp` | planner, it writes nothing without the write gate | `skip:budget_ok` 103 |
| `rep_adapt` | planner, it writes nothing without the write gate | `skip:no_history` 103 |
| `repetition_freq` | planner, it writes nothing without the write gate | `skip:no_history` 103 |
| `request_collapse` | advisory, it never edits a request | `skip:nothing_eligible` 103, `sum.would` 0, `sum.would_join` 0 |
| `resize` | acts only to get a prompt back under a long-context price tier; no conversation here is that long | `skip:no_session` 85, `skip:no_tier` 15, `skip:thinking` 6 |
| `result_fingerprint` | advisory, it never edits a request | `sum.est_tokens_would_avoid` 1112, `skip:nothing_eligible` 101, `shadow` 2 |
| `session_tool_share` | watch-only, it has no `on` | `skip:no_tool_result_turn` 55, `recorded` 48, `shadow` 48 |
| `short_answer` | planner, it writes nothing without the write gate | `skip:not_short_class` 105, `skip:no_history` 4 |
| `sim_merge` | advisory, it never edits a request | `skip:none` 103 |
| `size_sum` | advisory, it never edits a request | `skip:short_history` 71, `skip:none` 30, `advise` 2 |
| `skeleton_reuse` | advisory, it never edits a request | `sum.est_tokens_would_avoid` 43873, `skip:no_session` 85, `sum.blocks_would_reference` 79 |
| `stop_extend` | planner, it writes nothing without the write gate | `skip:no_history` 103 |
| `stop_opt` | planner, it writes nothing without the write gate | `skip:vendor_not_tested` 103 |
| `sum_trigger` | advisory, it never edits a request | `skip:none_eligible` 96, `shadow` 7 |
| `sys_drop` | advisory, it never edits a request | `skip:short_history` 91, `skip:none` 12 |
| `sys_reorder` | advisory, it never edits a request | `skip:short_history` 71, `skip:pool_too_small` 28, `advise` 4 |
| `temp_adapt` | planner, it writes nothing without the write gate; the model in these conversations refuses sampling fields | `skip:model_unsupported` 103 |
| `temp_anneal` | planner, it writes nothing without the write gate | `skip:below_threshold` 91, `shadow` 12 |
| `ternary_to_if` | the if/else form is practically never shorter, so it only counts candidates | `skip:none` 103 |
| `tokenizer_norm` | applies only rules the owner has approved, and none is approved | `skip:thinking` 81, `skip:no_approved_rules` 34 |
| `tool_batch` | advisory, it never edits a request | `sum.turns_would_save` 150, `sum.would` 150, `skip:nothing_eligible` 67 |
| `tool_compress` | advisory, it never edits a request | `sum.est_tokens_would_avoid` 438834, `sum.results_would_reduce` 221, `sum.would` 221 |
| `tool_density_age_drop` | advisory, it never edits a request | `skip:none` 101, `advise` 2 |
| `tool_subset` | watch-only, it has no `on` | `input_tokens_with_usage_sum` 1824194, `tools_tokens_est_sum` 167610, `tools_tokens_est_with_usage_sum` 167610 |
| `toolerror_cache` | advisory, it never edits a request | `skip:none` 103 |
| `toolref_compress` | advisory, it never edits a request | `skip:none` 101, `advise` 2 |
| `toolref_reorder` | advisory, it never edits a request | `skip:pool_too_small` 77, `skip:none` 26 |
| `toolref_trunc` | advisory, it never edits a request | `skip:none` 101, `advise` 2 |
| `topa_adapt` | planner, it writes nothing without the write gate | `skip:not_deterministic` 99, `skip:no_baseline` 4 |
| `topk_adapt` | planner, it writes nothing without the write gate | `skip:not_deterministic` 99, `shadow` 2, `skip:critical_class` 2 |
| `topk_anneal` | planner, it writes nothing without the write gate | `skip:below_threshold` 91, `shadow` 12 |
| `topp_adapt` | the model in these conversations refuses sampling fields | `skip:model_unsupported` 103 |
| `topp_anneal` | planner, it writes nothing without the write gate | `skip:below_threshold` 91, `shadow` 12 |
| `typicalp_adapt` | planner, it writes nothing without the write gate | `skip:not_deterministic` 99, `shadow` 2, `skip:critical_class` 2 |
| `unusedfield_drop` | advisory, it never edits a request | `skip:none` 103 |
| `window_slide` | advisory, it never edits a request | `skip:unknown_model` 96, `skip:under_capacity` 7 |
| `zero_ref_drop` | advisory, it never edits a request | `skip:none` 101, `advise` 2 |

## Not run by this instrument

No row. These act outside the two body stages (another route, the model choice or the response), so the
`done when` of T015 is not met for them: `constrain`, `grok_effort`, `meta_fallback`, `success_bias`, `terminate_shadow`.

## Not measured

None.

## What this does not show

- Requests of the chat completions route: the gateway runs neither stage there.
- Code rewriters mostly read only python-tagged fenced blocks (`code_layer.py`). The nine shapes hold
  none; only the conformance conversations do, and only for the features they name.
- What a feature does on traffic unlike these, at another size, with a header that opts it in, or
  with a second switch such as a write gate. Each feature is switched and nothing else.
- Edits outside the stages: the router's model and effort changes, and response handling.

## Tests

`scripts/scorecard/tests/test_edit_zones.py`: one planted feature per zone and one that remembers go
through the same process, comparison and fresh-process check as a real one; a feature that does nothing is
listed, not given a row. A request with a fenced block shows that a real rewriter is seen to edit, and a
rewriter that does nothing on the nine shapes gets a row from its variant. `test_conversation_plan.py` shows
that a changed engine file stales the row.

## What else it touches

`cli/assets/gateway/app/conversation_plan.py` (T016) reads `edit_zones.json`. The script uses `workloads.py`, `strict_provider.py`,
`static_facts.py` and `scripts/baseline/baseline_sandbox.py` as they are, and reads the two conformance
fixtures. A change to them changes this table at the next run.
