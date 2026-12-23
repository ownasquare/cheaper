# Static facts of every feature (2026-12-23)

Made by `scripts/scorecard/static_facts.py --out <this file>` at commit `95757f5e` (spec 002, T048). Code only:
no request was sent and no stored data was read. Lab figures, not figures from anyone's use.

Why: FR-036 wants a scorecard row for every feature, and these are the columns that need no run. Tests:
`scripts/scorecard/tests/test_static_facts.py`. T053 (`build.py`) is to read the reader's output; nothing in the
product imports it.

## Counts

- Features: 351; wired 332, not wired 19.
- With a facts row in `layer_class.py`: 229; without one: 122.
- Kind: 241 saver, 110 observer.
- Stand down on thinking blocks: 11.
- Dimension 11 passes for 0 of 351. Missing, by part: `command_line_switch` 351; `dashboard_switch` 23; `idle_reason` 27.

## Not wired

`cascade`, `decompose`, `arg_elide`, `local_test_gen`, `relevance_decay`, `multi_probe`, `budget_allocator`, `cheap_validate`, `context_pack`, `elision`, `external_memory`, `field_prune`, `packing`, `prefetch_elide`, `presence_adapt`, `prompt_drop`, `template_select`, `regex_simplify`, `env_collapse`.

## Stand down on thinking blocks

`block_merge`, `branch_prune`, `context_pack`, `diff_context`, `error_template`, `external_memory`, `incremental_inject`, `nonllm_compress`, `prune` (module `importance_prune`), `result_hash`, `tool_diet`.

Against research.md section 3 (ten module names): found here and not named there: `tool_diet`; named there and not found here: none found.

## Without a facts row

`nonllm_compress`, `array_trunc`, `error_template`, `resize`, `trim`, `type_strip`, `arg_elide`, `tool_subset`, `prune`, `branch_prune`, `block_merge`, `ast_diff`, `var_elision`, `dup_line`, `relevance_decay`, `partial_eval`, `substring_hoist`, `const_prop`, `dead_code`, `freq_adapt`, `complexity_temp`, `length_prior`, `stop_opt`, `stop_extend`, `short_answer`, `schema_delta`, `set_intersection_collapse`, `set_difference_collapse`, `set_symdiff_collapse`, `dict_get_collapse`, `popitem_collapse`, `deque_clear_collapse`, `deque_appendleft_collapse`, `deque_append_collapse`, `deque_rotate_collapse`, `deque_popleft_collapse`, `counter_update_collapse`, `unusedfield_drop`, `fieldentropy_truncate`, `toolerror_cache`, `density_reorder`, `toolref_reorder`, `density_recency_reorder`, `freq_tokencount_reorder`, `freq_recency_reorder`, `toolref_trunc`, `toolref_compress`, `lowtoolref_drop`, `density_recency_age_drop`, `tool_density_age_drop`, `freq_density_drop`, `freq_age_drop`, `freq_tokencount_drop`, `freq_tokencount_truncate`, `init_extract`, `del_extract`, `format_extract`, `ne_extract`, `lt_extract`, `le_extract`, `ge_extract`, `gt_extract`, `add_extract`, `sub_extract`, `dunder_extract`, `setter_extract`, `deleter_extract`, `getter_extract`, `length_presence`, `length_topk`, `length_minp`, `length_typicalp`, `length_eta`, `length_mirostat`, `length_topa`, `length_mirostat_eta`, `zfill_collapse`, `capitalize_collapse`, `title_collapse`, `swapcase_collapse`, `casefold_collapse`, `upper_collapse`, `lower_collapse`, `expandtabs_collapse`, `translate_collapse`, `maketrans_collapse`, `startswith_collapse`, `endswith_collapse`, `string_count_collapse`, `string_index_collapse`, `rfind_collapse`, `rindex_collapse`, `partition_collapse`, `rpartition_collapse`, `rsplit_collapse`, `splitlines_collapse`, `bytes_split_collapse`, `bytes_decode_collapse`, `array_byteswap_collapse`, `memoryview_release_collapse`, `diff_context`, `set_norm`, `prompt_compress`, `tool_result_reuse`, `rewrite`, `except_extract`, `sum_trigger`, `incremental_inject`, `tool_diet`, `budget_allocator`, `cheap_validate`, `context_pack`, `elision`, `external_memory`, `field_prune`, `packing`, `prefetch_elide`, `presence_adapt`, `prompt_drop`, `template_select`, `regex_simplify`, `env_collapse`.

## What this reader cannot say

- `family` is the registry group. The families of the scorecard need the edit zones of T015, which do not exist yet.
- A reason code is found only where the source puts it in one of the places `reason_codes` reads. Whether a
  person is shown that code for that feature was not checked.
- A feature run through `adopt_adapters` is read from the module named after it.
- "Stand down" covers a whole request left alone and a feature that protects everything before the last thinking
  block. The reader does not tell the two apart.
- Command-line switch: a search of `cli/bin` and `cli/src` for a write of `/api/v1/features/<id>` did not match;
  the only write of the features API there is the profile route. A `CHEAPER_LAYER_*` variable set where the
  gateway starts is not counted as a command-line switch.
- The router's row (where it changes the model inside a conversation) is not made here.

## Every feature

| Feature | Kind | Family (provisional) | Wired | Facts row | Stand-down reasons found | Dimension 11 missing |
|---|---|---|---|---|---|---|
| `hoist` | saver | Prompt caching | yes | yes | none found | idle_reason, command_line_switch |
| `delta` | saver | Prompt caching | yes | yes | none found | idle_reason, command_line_switch |
| `budget` | saver | Output length | yes | yes | usage | command_line_switch |
| `max_tokens_adapt` | observer | Output length | yes | yes | usage | command_line_switch |
| `prefetch` | observer | Observation | yes | yes | none found | idle_reason, command_line_switch |
| `midstream_cap` | observer | Output length | yes | yes | no_sentinel | command_line_switch |
| `session_tool_share` | observer | Observation | yes | yes | no_rewrite_built, upstream_status | command_line_switch |
| `cascade` | saver | Model choice | no | yes | no_plain_user_turn | command_line_switch, dashboard_switch |
| `decompose` | saver | Model choice | no | yes | none found | command_line_switch, dashboard_switch |
| `topp_adapt` | observer | Output length | yes | yes | usage, write_disabled | command_line_switch |
| `model_switch` | observer | Model choice | yes | yes | bad_usage_or_unpriced_target, critical_class, mid_tool_loop, model_changed, no_cheaper_target, no_evidence, no_horizon, no_session_key, not_worth_it, recorded_failure, unclassified_class, unpriced_model | command_line_switch |
| `nonllm_compress` | saver | Context size | yes | no | context_management, nothing_eligible, provider, shape, thinking_checked_model, usage | command_line_switch |
| `array_trunc` | saver | Context size | yes | no | below_floor, denied_tool, is_error, literal, not_array, not_text, too_big, unknown_tool | command_line_switch |
| `loop_unroll` | saver | Code size | yes | yes | body_, grows, has_else, item_parse, kind_filtered, no_candidate, range_shadowed, rebinds_var, target_not_name, usage, var_declared_outer, var_used_outside | command_line_switch |
| `error_template` | saver | Context size | yes | no | below_min_chars, below_net, below_threshold, char_budget, context_management, error, is_error_latest, keep_newest, not_anthropic_messages, nothing_to_template, shape, thinking_in_play, too_long | command_line_switch |
| `structured_output` | saver | Output length | yes | yes | no_usable_content, usage | command_line_switch |
| `resize` | saver | Context size | yes | no | already_elided, caller_marked, error, first_message, keep_tool, memo_full, non_text, recent, small, unmatched, usage | command_line_switch |
| `trim` | saver | Context size | yes | no | fence_closed_and_tail_stable, signals_not_both_met, stream_not_finished, too_long, tool_use | command_line_switch, dashboard_switch |
| `type_strip` | saver | Context size | yes | no | cr, error, keep, no_sites, parse, provider, shadowed, shape, small, too_big, too_many, verify | command_line_switch |
| `terminate_shadow` | observer | Observation | yes | yes | fence_closed_and_tail_stable, signals_not_both_met, stream_not_finished, too_long, tool_use | command_line_switch, dashboard_switch |
| `grok_effort` | saver | Model choice | yes | yes | none found | command_line_switch, dashboard_switch |
| `meta_fallback` | saver | Model choice | yes | yes | none found | command_line_switch, dashboard_switch |
| `arg_elide` | saver | Context size | no | no | client_defers, no_messages, no_tools, not_dict, too_large | command_line_switch, dashboard_switch |
| `tool_subset` | observer | Context size | yes | no | below_min_drop, nothing_to_drop, usage | command_line_switch |
| `prune` | observer | Context size | yes | no | context_management, nothing_to_prune, thinking_blocks, thinking_requested, unsafe_block, usage | command_line_switch |
| `branch_prune` | saver | Context size | yes | no | binary, client_breakpoint, context_management, directive, error, first_call, literal, narration, no_candidate, no_gain, no_messages, no_session, not_read_only, open_item, over_budget, oversized, provider, recent, referenced, session_disabled, shape, thinking, thinking_enabled, too_large, unmatched_pair, warm_no_memo | command_line_switch |
| `block_merge` | saver | Context size | yes | no | no_run, provider, shape, thinking_in_history, thinking_requested | command_line_switch |
| `ast_diff` | saver | Context size | yes | no | none found | idle_reason, command_line_switch |
| `depth_limit` | observer | Observation | yes | yes | blocked, no_loop, no_signal, progress, too_shallow | command_line_switch |
| `early_exit` | observer | Observation | yes | yes | advised_turn_ended | command_line_switch |
| `prefix_fork` | observer | Observation | yes | yes | below_min_cacheable, no_head, no_session, provider, shape, usage | command_line_switch |
| `path_norm` | saver | Tool output | yes | yes | block_cap, is_error, not_listing, nothing_to_strip, producer | command_line_switch |
| `effort_downgrade` | observer | Model choice | yes | yes | already_lowest, client_per_message, client_varies, explicit_raise, explicit_request, ineligible_class, mid_tool_loop, no_cache_safe_form, no_evidence, no_session, recorded_failure, thinking_pinned, unknown_level, unknown_model | command_line_switch |
| `var_elision` | saver | Context size | yes | no | context_management, no_duplicates, thinking, usage | command_line_switch |
| `dup_line` | saver | Context size | yes | no | error, found_unapplied, literal, literal_tool, no_runs, unknown_tool | command_line_switch |
| `local_test_gen` | saver | Model choice | no | yes | content_block, error, generate, history, max_tokens, no_match, shape, system, too_long, tool_result, unknown_field | command_line_switch, dashboard_switch |
| `docstring_compress` | observer | Code size | yes | yes | provider, quote_back, shape | command_line_switch |
| `relevance_decay` | saver | Context size | no | no | error, error_result, first_user, literal, open_marker, open_tool_use, recent, self_disabled, too_small, tool_use, unanchored, user_text, warm_hold, warm_no_gain | command_line_switch, dashboard_switch |
| `partial_eval` | saver | Context size | yes | no | class_gate, error, literal_header, no_python_fence, nothing_to_fold | command_line_switch |
| `cluster` | observer | Observation | yes | yes | ineligible_provider, no_session, queue_full, store_unavailable | command_line_switch |
| `substring_hoist` | saver | Context size | yes | no | literal, no_session, nothing_to_hoist, pem_block, provider, sensitive, shape, trim_active | command_line_switch |
| `parallelism_throttle` | observer | Observation | yes | yes | budget_unknown, error, held, lowered, override | command_line_switch |
| `pre_inject` | observer | Observation | yes | yes | none found | idle_reason, command_line_switch |
| `const_prop` | saver | Context size | yes | no | class_gate, no_fence, nothing, usage, would_apply | command_line_switch |
| `tokenizer_norm` | saver | Prompt text | yes | yes | no_text | command_line_switch |
| `pattern` | observer | Observation | yes | yes | none found | idle_reason, command_line_switch |
| `multi_probe` | saver | Model choice | no | yes | too_few_legs, unpriced_legs | command_line_switch, dashboard_switch |
| `quota` | observer | Observation | yes | yes | both_seen_not_confirmed, continue, error, one_signal_only, repeat, tool_use | command_line_switch |
| `dead_code` | saver | Context size | yes | no | error, error_result, ineligible_file, literal, no_results, no_tool_use, not_listing, not_python, not_read, partial_read, request_budget, reread | command_line_switch |
| `lstrip_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `rstrip_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `ljust_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `rjust_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `center_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `join_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `insert_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `append_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `set_add_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `discard_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `clear_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `set_clear_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `dict_update_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `dict_clear_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `reverse_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `pop_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `if_else_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `while_else_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `for_else_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `try_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `finally_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `match_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `match_const_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `with_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `with_else_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `ternary_flat` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `ternary_to_if` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `await_simplify` | observer | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `const_fold` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `bool_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `paren_reduce` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `fmt_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `format_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `incr_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `concat_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `fstring_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `tuple_expand` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `gen_expand` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `list_expand` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `dict_expand` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `lambda_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `cf_flatten` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `num_compress` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `string_intern` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `multiline_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `ws_norm` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `comment_strip` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `slice_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `dict_norm` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `split_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `dead_branch` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `import_prune` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `inst_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `magic_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `static_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `staticmethod_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `classmethod_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `method_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `classprop_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `classstatic_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `decorator_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `class_hoist` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `valid_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `assert_extract` | observer | Code text | yes | yes | class_specific | command_line_switch |
| `log_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `lambda_to_def` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `const_expr` | saver | Code text | yes | yes | none found | idle_reason, command_line_switch |
| `const_table` | saver | Code text | yes | yes | none found | idle_reason, command_line_switch |
| `fmt_spec` | observer | Code text | yes | yes | none found | idle_reason, command_line_switch |
| `pure_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `attr_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `sub_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `method_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `type_cache` | saver | Code text | yes | yes | none found | idle_reason, command_line_switch |
| `sig_cache` | saver | Code text | yes | yes | none found | idle_reason, command_line_switch |
| `comment_promote` | saver | Code text | yes | yes | none found | idle_reason, command_line_switch |
| `alias_control` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `template_specialize` | saver | Prompt text | yes | yes | none found | idle_reason, command_line_switch |
| `boilerplate_extract` | saver | Prompt text | yes | yes | none found | idle_reason, command_line_switch |
| `entity_coref` | saver | Prompt text | yes | yes | none found | idle_reason, command_line_switch |
| `url_short` | saver | Prompt text | yes | yes | none found | idle_reason, command_line_switch |
| `synonym_compress` | saver | Prompt text | yes | yes | none found | idle_reason, command_line_switch |
| `mirostat_eta_adapt` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `eta_adapt` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `topa_adapt` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `topk_adapt` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `typicalp_adapt` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `topk_anneal` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `freq_anneal` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `presence_anneal` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `temp_anneal` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `topp_anneal` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `length_topp` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `length_freq` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `length_temp` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `rep_adapt` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `freq_adapt` | saver | Sampling | yes | no | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `complexity_temp` | saver | Sampling | yes | no | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `length_prior` | saver | Sampling | yes | no | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `stop_opt` | saver | Sampling | yes | no | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `stop_extend` | saver | Sampling | yes | no | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `short_answer` | saver | Sampling | yes | no | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `age_density_drop` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `recency_reorder` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, pool_too_small, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `density_sum` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `age_compress` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `window_slide` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, no_query, open_item, provider_or_shape, required, single_segment, system, under_capacity, unknown_model, unpaired_tool, unresolved_tool | command_line_switch |
| `freq_reorder` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `msg_reorder` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `freq_compress` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, no_history, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `sim_merge` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `eviction_predict` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, no_history, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `preflight_budget` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, under_threshold, unknown_model, unpaired_tool, unresolved_tool | command_line_switch |
| `tool_batch` | observer | Tools | yes | yes | none found | idle_reason, command_line_switch |
| `default_elide` | observer | Tools | yes | yes | none found | idle_reason, command_line_switch |
| `incremental_tools` | observer | Tools | yes | yes | none found | idle_reason, command_line_switch |
| `tool_compress` | observer | Tools | yes | yes | none found | idle_reason, command_line_switch |
| `result_fingerprint` | observer | Tools | yes | yes | none found | idle_reason, command_line_switch |
| `result_hash` | saver | Tools | yes | yes | context_management, nothing_eligible, provider, shape, thinking_checked_model, usage | command_line_switch |
| `fragment_cache` | observer | Tools | yes | yes | none found | idle_reason, command_line_switch |
| `skeleton_reuse` | observer | Tools | yes | yes | none found | idle_reason, command_line_switch |
| `request_collapse` | observer | Tools | yes | yes | none found | idle_reason, command_line_switch |
| `model_race` | observer | Tools | yes | yes | none found | idle_reason, command_line_switch |
| `schema_delta` | saver | Tools | yes | no | literal, provider_or_shape | command_line_switch |
| `if_elif_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `if_const_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `while_const_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `while_true_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `try_else_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `for_range_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `range_unroll` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `for_seq_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `for_else_const_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `assert_false_remove` | observer | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `const_dict_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `const_list_simplify` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `const_tuple_pack` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `tuple_unpack_elide` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `const_bytearray_pack` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `const_slice_pack` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `const_frozenset_pack` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `const_range_pack` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `const_namedtuple_pack` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `const_complex_pack` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `const_fraction_simp` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `const_decimal_simp` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `const_datetime_simp` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `const_pathlib_simp` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `const_uuid_simp` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `const_bytes_simp` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `sort_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `extend_iter_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `index_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `count_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `list_pop_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `copy_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `list_extend_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `set_update_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `set_union_collapse` | saver | Code text | yes | yes | literal, provider_or_shape | command_line_switch |
| `set_intersection_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `set_difference_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `set_symdiff_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `dict_get_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `popitem_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `deque_clear_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `deque_appendleft_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `deque_append_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `deque_rotate_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `deque_popleft_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `counter_update_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `size_sum` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `last_access_evict` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `last_access_sum` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `last_access_compress` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `last_access_drop` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `cost_drop` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `zero_ref_drop` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `freq_compress2` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `unusedfield_drop` | observer | Tools | yes | no | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `fieldentropy_truncate` | observer | Tools | yes | no | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `toolerror_cache` | observer | Tools | yes | no | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `density_value_trunc` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `sys_drop` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `lowfreq_drop` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `lowdensity_drop` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `sys_reorder` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, short_history, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `recency_reorder2` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `freq_reorder2` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `recency_freq_reorder` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `dependency_reorder` | observer | Context | yes | yes | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `density_reorder` | observer | Context | yes | no | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `toolref_reorder` | observer | Context | yes | no | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `density_recency_reorder` | observer | Context | yes | no | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `freq_tokencount_reorder` | observer | Context | yes | no | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `freq_recency_reorder` | observer | Context | yes | no | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `toolref_trunc` | observer | Context | yes | no | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `toolref_compress` | observer | Context | yes | no | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `lowtoolref_drop` | observer | Context | yes | no | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `density_recency_age_drop` | observer | Context | yes | no | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `tool_density_age_drop` | observer | Context | yes | no | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `freq_density_drop` | observer | Context | yes | no | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `freq_age_drop` | observer | Context | yes | no | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `freq_tokencount_drop` | observer | Context | yes | no | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `freq_tokencount_truncate` | observer | Context | yes | no | cache_control, current_turn, directive, error, history_too_small, literal, open_item, provider_or_shape, required, single_segment, system, unpaired_tool, unresolved_tool | command_line_switch |
| `init_extract` | saver | Code text | yes | no | class_specific | command_line_switch |
| `del_extract` | saver | Code text | yes | no | class_specific | command_line_switch |
| `repr_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `eq_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `hash_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `len_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `getitem_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `setitem_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `enter_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `call_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `bool_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `iter_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `setattr_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `delattr_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `getattribute_extract` | saver | Code text | yes | yes | class_specific | command_line_switch |
| `format_extract` | saver | Code text | yes | no | class_specific | command_line_switch |
| `ne_extract` | saver | Code text | yes | no | class_specific | command_line_switch |
| `lt_extract` | saver | Code text | yes | no | class_specific | command_line_switch |
| `le_extract` | saver | Code text | yes | no | class_specific | command_line_switch |
| `ge_extract` | saver | Code text | yes | no | class_specific | command_line_switch |
| `gt_extract` | saver | Code text | yes | no | class_specific | command_line_switch |
| `add_extract` | saver | Code text | yes | no | class_specific | command_line_switch |
| `sub_extract` | saver | Code text | yes | no | class_specific | command_line_switch |
| `dunder_extract` | saver | Code text | yes | no | class_specific | command_line_switch |
| `setter_extract` | saver | Code text | yes | no | class_specific | command_line_switch |
| `deleter_extract` | saver | Code text | yes | no | class_specific | command_line_switch |
| `getter_extract` | saver | Code text | yes | no | class_specific | command_line_switch |
| `length_presence` | saver | Sampling | yes | no | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `length_topk` | saver | Sampling | yes | no | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `length_minp` | saver | Sampling | yes | no | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `length_typicalp` | saver | Sampling | yes | no | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `length_eta` | saver | Sampling | yes | no | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `length_mirostat` | saver | Sampling | yes | no | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `length_topa` | saver | Sampling | yes | no | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `length_mirostat_eta` | saver | Sampling | yes | no | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `repetition_freq` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `remaining_ctx_presence` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `remaining_ctx_frequency` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `remaining_ctx_topp` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `remaining_ctx_repetition` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `remaining_ctx_topk` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `remaining_out_presence` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `remaining_out_frequency` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `remaining_out_topp` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `remaining_out_topk` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `remaining_out_mirostat` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `remaining_out_typicalp` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `remaining_out_minp` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `remaining_out_topa` | observer | Sampling | yes | yes | at_bound, below_rate, below_threshold, budget_ok, client_value, error, history_too_small, internal, median_not_short, no_baseline, no_history, not_deterministic, not_low_complexity, not_short_class, nothing_to_add, provider, shadow_only, shape, unknown_rule, usage, vendor_not_tested, write_disabled | command_line_switch |
| `zfill_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `capitalize_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `title_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `swapcase_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `casefold_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `upper_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `lower_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `expandtabs_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `translate_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `maketrans_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `startswith_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `endswith_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `string_count_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `string_index_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `rfind_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `rindex_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `partition_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `rpartition_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `rsplit_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `splitlines_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `bytes_split_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `bytes_decode_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `array_byteswap_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `memoryview_release_collapse` | saver | Code text | yes | no | literal, provider_or_shape | command_line_switch |
| `diff_context` | saver | Tools | yes | no | context_management, no_rereads, provider, shape, thinking, usage | command_line_switch |
| `set_norm` | saver | Code text | yes | no | comment, gap, literal, no_span, provider_or_shape, span_order, verify_failed | command_line_switch |
| `temp_adapt` | observer | Output length | yes | yes | usage, write_disabled | command_line_switch |
| `prompt_compress` | observer | Tools | yes | no | none found | idle_reason, command_line_switch |
| `tool_result_reuse` | saver | Tools | yes | no | client_breakpoint, deny, deny:no_fingerprint, deny:no_session, deny:unkeyable, error_result, non_text, odd_id, small, unkeyable, usage | command_line_switch |
| `rewrite` | saver | Code text | yes | no | error, literal, no_conv, provider, shape, usage | command_line_switch |
| `except_extract` | observer | Code text | yes | no | error, few_except, no_repeat, no_text, repeat | command_line_switch |
| `sum_trigger` | observer | Tools | yes | no | below_threshold, eligible, error, error_result, first_user, literal, too_small, user_text, young | command_line_switch |
| `incremental_inject` | saver | Tools | yes | no | bad_range, bad_spec, cache_miss, condensed, context_management, error, error_result, exempt, full_refetch_after_manifest, history_not_seen, ledger_full, miss_rate_over_limit, no_match, no_session, no_tool_use, nothing_eligible, result_changed, shape, thinking_blocks, thinking_requested | command_line_switch |
| `tool_diet` | saver | Tools | yes | no | blocked, history_truncated, thinking_history, thinking_requested, usage, would_empty | command_line_switch |
| `constrain` | observer | Observation | yes | yes | error, final_scan_only, no_value, stream_not_finished, tool_use, value_closed_then_end, value_closed_then_text | command_line_switch |
| `success_bias` | saver | Model choice | yes | yes | control_arm, critical_class, decide_declined, default_class, family, no_cheaper_model, no_learning_store, no_step_down, no_turn, proxy_not_validated, shape | command_line_switch |
| `budget_allocator` | saver | Not wired yet | no | no | usage | command_line_switch, dashboard_switch |
| `cheap_validate` | saver | Not wired yet | no | no | block_state_unknown, high_stakes_class, judge_incomplete, judge_low_confidence, judge_stale, no_open_text_block, no_sentinel, no_text, non_text_block_seen, open_block, open_code_fence, sentinel_skip, too_early, too_long, tools_offered, tools_unknown | command_line_switch, dashboard_switch |
| `context_pack` | saver | Not wired yet | no | no | client_breakpoint, error, keep_tool, malformed_messages, malformed_tool_pairs, no_messages, non_text, not_a_dict, open_item, recent, thinking_prefix, too_large, too_many_exchanges, too_small | command_line_switch, dashboard_switch |
| `elision` | saver | Not wired yet | no | no | none found | command_line_switch, dashboard_switch |
| `external_memory` | saver | Not wired yet | no | no | absent, cleared, error, no_user_turn, nothing_hidden, nothing_relevant, provider, shape, thinking, uneconomic, visible | command_line_switch, dashboard_switch |
| `field_prune` | saver | Not wired yet | no | no | no_session, shape | command_line_switch, dashboard_switch |
| `packing` | saver | Not wired yet | no | no | challengers_worse, no_better_template, thin_metrics, usage | command_line_switch, dashboard_switch |
| `prefetch_elide` | saver | Not wired yet | no | no | none found | command_line_switch, dashboard_switch |
| `presence_adapt` | saver | Not wired yet | no | no | usage | command_line_switch, dashboard_switch |
| `prompt_drop` | saver | Not wired yet | no | no | cached, class, literal, no_session, no_system, not_messages | command_line_switch, dashboard_switch |
| `template_select` | saver | Not wired yet | no | no | pin_kept_thinking, pinned | command_line_switch, dashboard_switch |
| `regex_simplify` | saver | Not wired yet | no | no | none found | command_line_switch, dashboard_switch |
| `env_collapse` | saver | Not wired yet | no | no | none found | command_line_switch, dashboard_switch |
