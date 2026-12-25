# Where each feature edits a request (spec 002, T015)

Made by `scripts/scorecard/edit_zones.py`, which also writes `cli/assets/gateway/app/edit_zones.json`. Do not
edit the tables by hand: run it again. Run `2026-12-25T0313Z-f3443292`, seed 1, 12 turns, 32000 tokens. Made-up conversations; no provider, key or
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
  matches: the first 8 hex of the SHA-256 of `cli/assets/gateway/app/<module>.py`, the module being the one
  `static_facts.module_of` names for the id, as `conversation_plan.py` does. Only that file is hashed.
- `run` starts with the UTC time, so a later run sorts after an earlier one.
- No row means not proven harmless. A feature is never given an empty row.

## Counts

Wired features: 332. With a row: 5. Never edited anything in the lab: 322. Not run by this instrument: 5. Not measured: 0.

## Rows

| Feature | Zones | Stateful | Requests edited |
|---|---|---|---|
| `delta` | cache_marks | yes | 11 of 97 |
| `dup_line` | history, newest | no | 64 of 97 |
| `hoist` | cache_marks | yes | 11 of 97 |
| `rewrite` | history, newest | yes | 26 of 97 |
| `trim` | params | no | 12 of 97 |

## Never edited anything in the lab

No row. The second column is what the feature counted about itself.

| Feature | What it counted |
|---|---|
| `add_extract` | `skip:none` 97 |
| `age_compress` | `skip:none` 97, `sum.marked` 0, `sum.marked_tokens_est` 0 |
| `age_density_drop` | `sum.flagged_tokens_est` 3568, `skip:none` 95, `advise` 2 |
| `alias_control` | `skip:none` 97 |
| `append_collapse` | `skip:none` 97 |
| `array_byteswap_collapse` | `skip:none` 97 |
| `array_trunc` | nothing |
| `assert_extract` | `skip:none` 97 |
| `assert_false_remove` | `skip:none` 97 |
| `ast_diff` | nothing |
| `attr_collapse` | `skip:none` 97 |
| `await_simplify` | `skip:none` 97 |
| `block_merge` | `skip:thinking_in_history` 65, `skip:no_run` 25, `skip:thinking_requested` 7 |
| `boilerplate_extract` | `skip:none` 97 |
| `bool_extract` | `skip:none` 97 |
| `bool_simplify` | `skip:none` 97 |
| `branch_prune` | `skip:no_session` 85, `skip:warm_no_memo` 11, `skip:first_call` 1 |
| `budget` | `skip:has_tools` 84, `skip:class_not_hinted` 13 |
| `bytes_decode_collapse` | `skip:none` 97 |
| `bytes_split_collapse` | `skip:none` 97 |
| `call_extract` | `skip:none` 97 |
| `capitalize_collapse` | `skip:none` 97 |
| `casefold_collapse` | `skip:none` 97 |
| `center_collapse` | `skip:none` 97 |
| `cf_flatten` | `skip:none` 97 |
| `class_hoist` | `skip:none` 97 |
| `classmethod_extract` | `skip:none` 97 |
| `classprop_extract` | `skip:none` 97 |
| `classstatic_extract` | `skip:none` 97 |
| `clear_collapse` | `skip:none` 97 |
| `cluster` | `skip` 94, `observe` 3 |
| `comment_promote` | `skip:none` 97 |
| `comment_strip` | `skip:none` 97 |
| `complexity_temp` | `skip:not_low_complexity` 84, `shadow` 13 |
| `concat_collapse` | `skip:none` 97 |
| `const_bytearray_pack` | `skip:none` 97 |
| `const_bytes_simp` | `skip:none` 97 |
| `const_complex_pack` | `skip:none` 97 |
| `const_datetime_simp` | `skip:none` 97 |
| `const_decimal_simp` | `skip:none` 97 |
| `const_dict_simplify` | `skip:none` 97 |
| `const_expr` | `skip:none` 97 |
| `const_fold` | `skip:none` 97 |
| `const_fraction_simp` | `skip:none` 97 |
| `const_frozenset_pack` | `skip:none` 97 |
| `const_list_simplify` | `skip:none` 97 |
| `const_namedtuple_pack` | `skip:none` 97 |
| `const_pathlib_simp` | `skip:none` 97 |
| `const_prop` | `skip:no_fence` 97 |
| `const_range_pack` | `skip:none` 97 |
| `const_slice_pack` | `skip:none` 97 |
| `const_table` | `skip:none` 97 |
| `const_tuple_pack` | `skip:none` 97 |
| `const_uuid_simp` | `skip:none` 97 |
| `copy_collapse` | `skip:none` 97 |
| `cost_drop` | `skip:none` 95, `advise` 2 |
| `count_collapse` | `skip:none` 97 |
| `counter_update_collapse` | `skip:none` 97 |
| `dead_branch` | `skip:none` 97 |
| `dead_code` | `skip:not_read` 77, `skip:no_results` 20 |
| `decorator_extract` | `skip:none` 97 |
| `default_elide` | `skip:nothing_eligible` 97, `sum.args_elidable` 0, `sum.est_tokens_would_avoid` 0 |
| `del_extract` | `skip:none` 97 |
| `delattr_extract` | `skip:none` 97 |
| `deleter_extract` | `skip:none` 97 |
| `density_recency_age_drop` | `skip:none` 95, `advise` 2 |
| `density_recency_reorder` | `skip:pool_too_small` 71, `advise` 26 |
| `density_reorder` | `skip:pool_too_small` 71, `advise` 24, `skip:none` 2 |
| `density_sum` | `sum.flagged_tokens_est` 150330, `sum.flagged` 82, `skip:none` 49 |
| `density_value_trunc` | `skip:none` 95, `advise` 2 |
| `dependency_reorder` | `skip:pool_too_small` 71, `skip:none` 23, `advise` 3 |
| `depth_limit` | `advise` 62, `allowed` 62, `limit_change` 40 |
| `deque_append_collapse` | `skip:none` 97 |
| `deque_appendleft_collapse` | `skip:none` 97 |
| `deque_clear_collapse` | `skip:none` 97 |
| `deque_popleft_collapse` | `skip:none` 97 |
| `deque_rotate_collapse` | `skip:none` 97 |
| `dict_clear_collapse` | `skip:none` 97 |
| `dict_expand` | `skip:none` 97 |
| `dict_get_collapse` | `skip:none` 97 |
| `dict_norm` | `skip:none` 97 |
| `dict_update_collapse` | `skip:none` 97 |
| `diff_context` | `skip:context_management` 72, `skip:no_rereads` 25 |
| `discard_collapse` | `skip:none` 97 |
| `docstring_compress` | `skip:no_edit` 73, `skip:no_candidate` 24 |
| `dunder_extract` | `skip:none` 97 |
| `early_exit` | `skip:no_session` 85, `continue` 12 |
| `effort_downgrade` | `unknown_model` 96, `ineligible_class` 1 |
| `endswith_collapse` | `skip:none` 97 |
| `enter_extract` | `skip:none` 97 |
| `entity_coref` | `skip:none` 97 |
| `eq_extract` | `skip:none` 97 |
| `error_template` | `skip:context_management` 72, `skip:nothing_to_template` 25 |
| `eta_adapt` | `skip:not_deterministic` 97 |
| `eviction_predict` | `skip:no_history` 97 |
| `except_extract` | `skip:few_except` 97 |
| `expandtabs_collapse` | `skip:none` 97 |
| `extend_iter_collapse` | `skip:none` 97 |
| `fieldentropy_truncate` | `skip:none` 97 |
| `finally_simplify` | `skip:none` 97 |
| `fmt_simplify` | `skip:none` 97 |
| `fmt_spec` | `skip:none` 97 |
| `for_else_const_simplify` | `skip:none` 97 |
| `for_else_simplify` | `skip:none` 97 |
| `for_range_simplify` | `skip:none` 97 |
| `for_seq_simplify` | `skip:none` 97 |
| `format_collapse` | `skip:none` 97 |
| `format_extract` | `skip:none` 97 |
| `fragment_cache` | `skip:nothing_eligible` 97, `sum.est_tokens_would_avoid` 0, `sum.fragments_would_reference` 0 |
| `freq_adapt` | `skip:no_history` 97 |
| `freq_age_drop` | `skip:short_history` 65, `skip:none` 30, `advise` 2 |
| `freq_anneal` | `skip:below_threshold` 85, `shadow` 12 |
| `freq_compress` | `skip:no_history` 97 |
| `freq_compress2` | `skip:short_history` 65, `skip:none` 30, `advise` 2 |
| `freq_density_drop` | `skip:short_history` 65, `skip:none` 30, `advise` 2 |
| `freq_recency_reorder` | `skip:pool_too_small` 71, `skip:none` 26 |
| `freq_reorder` | `skip:single_segment` 85, `skip:no_history` 12 |
| `freq_reorder2` | `skip:pool_too_small` 71, `skip:none` 24, `advise` 2 |
| `freq_tokencount_drop` | `skip:short_history` 65, `skip:none` 30, `advise` 2 |
| `freq_tokencount_reorder` | `skip:pool_too_small` 71, `skip:none` 20, `advise` 6 |
| `freq_tokencount_truncate` | `skip:short_history` 65, `skip:none` 30, `advise` 2 |
| `fstring_simplify` | `skip:none` 97 |
| `ge_extract` | `skip:none` 97 |
| `gen_expand` | `skip:none` 97 |
| `getattribute_extract` | `skip:none` 97 |
| `getitem_extract` | `skip:none` 97 |
| `getter_extract` | `skip:none` 97 |
| `gt_extract` | `skip:none` 97 |
| `hash_extract` | `skip:none` 97 |
| `if_const_simplify` | `skip:none` 97 |
| `if_elif_simplify` | `skip:none` 97 |
| `if_else_simplify` | `skip:none` 97 |
| `import_prune` | `skip:none` 97 |
| `incr_collapse` | `skip:none` 97 |
| `incremental_inject` | `skip:no_session` 85, `skip:nothing_eligible` 12 |
| `incremental_tools` | `sum.est_tokens_would_avoid` 720602, `sum.results_would_manifest` 267, `sum.would` 267 |
| `index_collapse` | `skip:none` 97 |
| `init_extract` | `skip:none` 97 |
| `insert_collapse` | `skip:none` 97 |
| `inst_extract` | `skip:none` 97 |
| `iter_extract` | `skip:none` 97 |
| `join_collapse` | `skip:none` 97 |
| `lambda_simplify` | `skip:none` 97 |
| `lambda_to_def` | `skip:none` 97 |
| `last_access_compress` | `skip:none` 95, `advise` 2 |
| `last_access_drop` | `skip:none` 97 |
| `last_access_evict` | `skip:none` 97 |
| `last_access_sum` | `skip:none` 95, `advise` 2 |
| `le_extract` | `skip:none` 97 |
| `len_extract` | `skip:none` 97 |
| `length_eta` | `skip:below_threshold` 97 |
| `length_freq` | `skip:below_threshold` 97 |
| `length_minp` | `skip:below_threshold` 97 |
| `length_mirostat` | `skip:below_threshold` 97 |
| `length_mirostat_eta` | `skip:below_threshold` 97 |
| `length_presence` | `skip:below_threshold` 97 |
| `length_prior` | `skip:no_history` 97 |
| `length_temp` | `skip:below_threshold` 97 |
| `length_topa` | `skip:below_threshold` 97 |
| `length_topk` | `skip:below_threshold` 97 |
| `length_topp` | `skip:below_threshold` 97 |
| `length_typicalp` | `skip:below_threshold` 97 |
| `list_expand` | `skip:none` 97 |
| `list_extend_collapse` | `skip:none` 97 |
| `list_pop_collapse` | `skip:none` 97 |
| `ljust_collapse` | `skip:none` 97 |
| `log_extract` | `skip:none` 97 |
| `loop_unroll` | `observe` 97, `skip:no_candidate` 97 |
| `lowdensity_drop` | `skip:none` 97 |
| `lower_collapse` | `skip:none` 97 |
| `lowfreq_drop` | `skip:short_history` 65, `skip:none` 20, `advise` 12 |
| `lowtoolref_drop` | `skip:none` 95, `advise` 2 |
| `lstrip_collapse` | `skip:none` 97 |
| `lt_extract` | `skip:none` 97 |
| `magic_extract` | `skip:none` 97 |
| `maketrans_collapse` | `skip:none` 97 |
| `match_const_simplify` | `skip:none` 97 |
| `match_simplify` | `skip:none` 97 |
| `max_tokens_adapt` | `skip:has_tools` 84, `skip:class_default` 13 |
| `memoryview_release_collapse` | `skip:none` 97 |
| `method_collapse` | `skip:none` 97 |
| `method_extract` | `skip:none` 97 |
| `midstream_cap` | `skip:has_tools` 84, `skip:not_streaming` 12, `skip:class_long_form_or_unknown` 1 |
| `mirostat_eta_adapt` | `skip:not_deterministic` 97 |
| `model_race` | `skip:ineligible:task_class:default` 96, `skip:ineligible:task_class:summarize` 1, `sum.would` 0 |
| `model_switch` | `skip:mid_tool_loop` 62, `skip:unclassified_class` 14 |
| `msg_reorder` | `skip:single_segment` 85, `skip:no_history` 12 |
| `multiline_collapse` | `skip:none` 97 |
| `ne_extract` | `skip:none` 97 |
| `nonllm_compress` | `skip:context_management` 72, `skip:thinking_checked_model` 25, `sum.exempt` 0 |
| `num_compress` | `skip:none` 97 |
| `parallelism_throttle` | `observe` 97 |
| `paren_reduce` | `skip:none` 97 |
| `partial_eval` | `skip:no_python_fence` 97 |
| `partition_collapse` | `skip:none` 97 |
| `path_norm` | `skip:nothing_to_strip` 97 |
| `pattern` | nothing |
| `pop_collapse` | `skip:none` 97 |
| `popitem_collapse` | `skip:none` 97 |
| `pre_inject` | `noop` 97 |
| `prefetch` | `noop` 97 |
| `prefix_fork` | `observe` 84, `skip:own_repeat` 77, `skip:below_min_cacheable` 13 |
| `preflight_budget` | `skip:unknown_model` 96, `skip:under_threshold` 1 |
| `presence_anneal` | `skip:below_threshold` 85, `shadow` 12 |
| `prompt_compress` | `skip:no_session` 85, `skip:tool_result_turn` 9, `skip:class_default` 3 |
| `prune` | `requests` 97, `skip:no_session` 85, `skip:cache_warm` 11 |
| `pure_collapse` | `skip:none` 97 |
| `quota` | `skip:headroom_unknown` 97 |
| `range_unroll` | `skip:none` 97 |
| `recency_freq_reorder` | `skip:pool_too_small` 71, `skip:none` 24, `advise` 2 |
| `recency_reorder` | `skip:pool_too_small` 71, `skip:none` 24, `advise` 2 |
| `recency_reorder2` | `skip:pool_too_small` 71, `skip:none` 24, `advise` 2 |
| `remaining_ctx_frequency` | `skip:budget_ok` 97 |
| `remaining_ctx_presence` | `skip:budget_ok` 97 |
| `remaining_ctx_repetition` | `skip:budget_ok` 97 |
| `remaining_ctx_topk` | `skip:budget_ok` 97 |
| `remaining_ctx_topp` | `skip:budget_ok` 97 |
| `remaining_out_frequency` | `skip:budget_ok` 97 |
| `remaining_out_minp` | `skip:budget_ok` 97 |
| `remaining_out_mirostat` | `skip:budget_ok` 97 |
| `remaining_out_presence` | `skip:budget_ok` 97 |
| `remaining_out_topa` | `skip:budget_ok` 97 |
| `remaining_out_topk` | `skip:budget_ok` 97 |
| `remaining_out_topp` | `skip:budget_ok` 97 |
| `remaining_out_typicalp` | `skip:budget_ok` 97 |
| `rep_adapt` | `skip:no_history` 97 |
| `repetition_freq` | `skip:no_history` 97 |
| `repr_extract` | `skip:none` 97 |
| `request_collapse` | `skip:nothing_eligible` 97, `sum.would` 0, `sum.would_join` 0 |
| `resize` | `skip:no_session` 85, `skip:no_tier` 12 |
| `result_fingerprint` | `skip:nothing_eligible` 97, `sum.est_tokens_would_avoid` 0, `sum.nondeterministic_left_alone` 0 |
| `result_hash` | `skip:context_management` 72, `skip:thinking_checked_model` 25, `sum.blocks_hist` 0 |
| `reverse_collapse` | `skip:none` 97 |
| `rfind_collapse` | `skip:none` 97 |
| `rindex_collapse` | `skip:none` 97 |
| `rjust_collapse` | `skip:none` 97 |
| `rpartition_collapse` | `skip:none` 97 |
| `rsplit_collapse` | `skip:none` 97 |
| `rstrip_collapse` | `skip:none` 97 |
| `schema_delta` | `skip:none` 97 |
| `session_tool_share` | `skip:no_tool_result_turn` 53, `recorded` 44, `shadow` 44 |
| `set_add_collapse` | `skip:none` 97 |
| `set_clear_collapse` | `skip:none` 97 |
| `set_difference_collapse` | `skip:none` 97 |
| `set_intersection_collapse` | `skip:none` 97 |
| `set_norm` | `skip:none` 97 |
| `set_symdiff_collapse` | `skip:none` 97 |
| `set_union_collapse` | `skip:none` 97 |
| `set_update_collapse` | `skip:none` 97 |
| `setattr_extract` | `skip:none` 97 |
| `setitem_extract` | `skip:none` 97 |
| `setter_extract` | `skip:none` 97 |
| `short_answer` | `skip:not_short_class` 97 |
| `sig_cache` | `skip:none` 97 |
| `sim_merge` | `skip:none` 97 |
| `size_sum` | `skip:short_history` 65, `skip:none` 30, `advise` 2 |
| `skeleton_reuse` | `sum.est_tokens_would_avoid` 26873, `skip:no_session` 85, `sum.blocks_would_reference` 55 |
| `slice_simplify` | `skip:none` 97 |
| `sort_collapse` | `skip:none` 97 |
| `split_collapse` | `skip:none` 97 |
| `splitlines_collapse` | `skip:none` 97 |
| `startswith_collapse` | `skip:none` 97 |
| `static_extract` | `skip:none` 97 |
| `staticmethod_extract` | `skip:none` 97 |
| `stop_extend` | `skip:no_history` 97 |
| `stop_opt` | `skip:vendor_not_tested` 97 |
| `string_count_collapse` | `skip:none` 97 |
| `string_index_collapse` | `skip:none` 97 |
| `string_intern` | `skip:none` 97 |
| `structured_output` | `skip:has_tools` 84, `skip:no_opt_in` 13 |
| `sub_collapse` | `skip:none` 97 |
| `sub_extract` | `skip:none` 97 |
| `substring_hoist` | `skip:no_session` 85, `skip:nothing_to_hoist` 12 |
| `sum_trigger` | `skip:none_eligible` 90, `shadow` 7 |
| `swapcase_collapse` | `skip:none` 97 |
| `synonym_compress` | `skip:none` 97 |
| `sys_drop` | `skip:short_history` 85, `skip:none` 12 |
| `sys_reorder` | `skip:short_history` 65, `skip:pool_too_small` 28, `advise` 4 |
| `temp_adapt` | `skip:model_unsupported` 97 |
| `temp_anneal` | `skip:below_threshold` 85, `shadow` 12 |
| `template_specialize` | `skip:none` 97 |
| `ternary_flat` | `skip:none` 97 |
| `ternary_to_if` | `skip:none` 97 |
| `title_collapse` | `skip:none` 97 |
| `tokenizer_norm` | `skip:thinking` 72, `skip:no_approved_rules` 25 |
| `tool_batch` | `sum.turns_would_save` 150, `sum.would` 150, `skip:nothing_eligible` 61 |
| `tool_compress` | `sum.est_tokens_would_avoid` 423510, `sum.results_would_reduce` 215, `sum.would` 215 |
| `tool_density_age_drop` | `skip:none` 95, `advise` 2 |
| `tool_diet` | nothing |
| `tool_result_reuse` | `skip:context_management` 72, `skip:no_duplicates` 25 |
| `tool_subset` | `input_tokens_with_usage_sum` 1714184, `tools_tokens_est_sum` 152220, `tools_tokens_est_with_usage_sum` 152220 |
| `toolerror_cache` | `skip:none` 97 |
| `toolref_compress` | `skip:none` 95, `advise` 2 |
| `toolref_reorder` | `skip:pool_too_small` 71, `skip:none` 26 |
| `toolref_trunc` | `skip:none` 95, `advise` 2 |
| `topa_adapt` | `skip:not_deterministic` 97 |
| `topk_adapt` | `skip:not_deterministic` 97 |
| `topk_anneal` | `skip:below_threshold` 85, `shadow` 12 |
| `topp_adapt` | `skip:model_unsupported` 97 |
| `topp_anneal` | `skip:below_threshold` 85, `shadow` 12 |
| `translate_collapse` | `skip:none` 97 |
| `try_else_simplify` | `skip:none` 97 |
| `try_simplify` | `skip:none` 97 |
| `tuple_expand` | `skip:none` 97 |
| `tuple_unpack_elide` | `skip:none` 97 |
| `type_cache` | `skip:none` 97 |
| `type_strip` | `skip:no_sites` 97 |
| `typicalp_adapt` | `skip:not_deterministic` 97 |
| `unusedfield_drop` | `skip:none` 97 |
| `upper_collapse` | `skip:none` 97 |
| `url_short` | `skip:none` 97 |
| `valid_extract` | `skip:none` 97 |
| `var_elision` | `skip:no_session` 85, `skip:no_duplicates` 12 |
| `while_const_simplify` | `skip:none` 97 |
| `while_else_simplify` | `skip:none` 97 |
| `while_true_simplify` | `skip:none` 97 |
| `window_slide` | `skip:unknown_model` 96, `skip:under_capacity` 1 |
| `with_else_simplify` | `skip:none` 97 |
| `with_simplify` | `skip:none` 97 |
| `ws_norm` | `skip:none` 97 |
| `zero_ref_drop` | `skip:none` 95, `advise` 2 |
| `zfill_collapse` | `skip:none` 97 |

## Not run by this instrument

No row. These act outside the two body stages (another route, the model choice or the response), so the
`done when` of T015 is not met for them: `constrain`, `grok_effort`, `meta_fallback`, `success_bias`, `terminate_shadow`.

## Not measured

None.

## What this does not show

- Requests of the chat completions route: the gateway runs neither stage there.
- Code rewriters. Most read only python-tagged fenced blocks (`code_layer.py`), and the lab's conversations
  hold no fence: tool results are bare code, logs, diffs, JSON and search output. For them `never edited`
  says only that this traffic gave them nothing, not that they cannot edit.
- What a feature does on traffic unlike the nine shapes, at another size, with a header that opts it in, or
  with a second switch such as a write gate. Each feature is switched and nothing else.
- Edits outside the stages: the router's model and effort changes, and response handling.

## Tests

`scripts/scorecard/tests/test_edit_zones.py`: one planted feature per zone and one that remembers go
through the same process, comparison and fresh-process check as a real one; a feature that does nothing is
listed, not given a row. A request with a fenced block shows that a real rewriter is seen to edit.

## What else it touches

`cli/assets/gateway/app/conversation_plan.py` (T016) reads `edit_zones.json`. The script uses `workloads.py`, `strict_provider.py`,
`static_facts.py` and `scripts/baseline/baseline_sandbox.py` as they are.
