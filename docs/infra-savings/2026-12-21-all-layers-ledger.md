# All-layers ledger: 186 layers across 31 specs (refreshed from origin/dev)

Refreshed 2026-12-21 by the all-layers orchestrator thread against `origin/dev` `f26650d` by script (module file under `cli/assets/gateway/app/`, any test file or doc naming the layer, a `layer_catalog.py` row, a `layer_kit.LAYERS` name and a `Feature` row). **BUILT** module, test and doc on dev; **PARTIAL** a module or a test but not all three; **MISSING** none. Name matching is by file name, so a layer built under another file name shows MISSING: check the catalog column.

Totals: BUILT 54, MISSING 89, PARTIAL 43

| Spec | Layer | Status | Module | Test | Doc | Catalog row | In LAYERS | Feature row |
|---|---|---|---|---|---|---|---|---|
| 1 lstrip | `lstrip_collapse` | PARTIAL | yes | no | yes | no | no | no |
| 1 lstrip | `inst_extract` | MISSING | no | no | no | no | no | no |
| 1 lstrip | `mirostat_eta_adapt` | MISSING | no | no | no | no | no | no |
| 1 lstrip | `insert_collapse` | PARTIAL | yes | no | yes | no | no | no |
| 1 lstrip | `age_density_drop` | MISSING | no | no | no | no | no | no |
| 1 lstrip | `with_else_simplify` | MISSING | no | no | no | no | no | no |
| 2 batch C | `partial_eval` | BUILT | yes | yes | yes | no | yes | yes |
| 2 batch C | `depth_limit` | BUILT | yes | yes | yes | no | yes | yes |
| 2 batch C | `prefix_fork` | BUILT | yes | yes | yes | no | yes | yes |
| 2 batch C | `branch_prune` | BUILT | yes | yes | yes | no | yes | yes |
| 2 batch C | `short_answer` | MISSING | no | no | yes | no | no | no |
| 2 batch C | `early_exit` | BUILT | yes | yes | yes | no | yes | yes |
| 3 dict-update | `dict_update_collapse` | PARTIAL | yes | no | yes | no | no | no |
| 3 dict-update | `fmt_spec` | MISSING | no | no | no | no | no | no |
| 3 dict-update | `presence_anneal` | MISSING | no | no | no | no | no | no |
| 3 dict-update | `set_add_collapse` | PARTIAL | yes | no | yes | no | no | no |
| 3 dict-update | `complexity_temp` | MISSING | no | no | no | no | no | no |
| 3 dict-update | `try_simplify` | MISSING | no | no | no | no | no | no |
| 4 import-prune | `import_prune` | MISSING | no | no | yes | no | no | no |
| 4 import-prune | `diff_context` | BUILT | yes | yes | yes | no | no | no |
| 4 import-prune | `stop_opt` | MISSING | no | no | yes | no | no | no |
| 4 import-prune | `const_fold` | MISSING | no | no | yes | no | no | no |
| 4 import-prune | `result_fingerprint` | MISSING | no | no | yes | no | no | no |
| 4 import-prune | `context_pack` | BUILT | yes | yes | yes | no | no | no |
| 5 format | `format_collapse` | PARTIAL | no | yes | yes | no | no | no |
| 5 format | `magic_extract` | MISSING | no | no | no | no | no | no |
| 5 format | `topk_anneal` | MISSING | no | no | no | no | no | no |
| 5 format | `incr_collapse` | PARTIAL | no | yes | yes | no | no | no |
| 5 format | `recency_reorder` | MISSING | no | no | no | no | no | no |
| 5 format | `finally_simplify` | PARTIAL | no | yes | yes | no | no | no |
| 6 net-new six | `query_rewrite` | BUILT | yes | yes | yes | no | no | no |
| 6 net-new six | `tool_subset` | BUILT | yes | yes | yes | no | yes | yes |
| 6 net-new six | `importance_prune` | BUILT | yes | yes | yes | no | no | no |
| 6 net-new six | `model_race` | MISSING | no | no | no | no | no | no |
| 6 net-new six | `pattern_cache` | BUILT | yes | yes | yes | no | no | no |
| 6 net-new six | `quota_scheduler` | BUILT | yes | yes | yes | no | no | no |
| 7 multi-line | `multiline_collapse` | PARTIAL | no | yes | yes | no | no | no |
| 7 multi-line | `error_template` | BUILT | yes | yes | yes | no | yes | yes |
| 7 multi-line | `topp_adapt` | BUILT | yes | yes | yes | no | yes | yes |
| 7 multi-line | `path_norm` | BUILT | yes | yes | yes | no | yes | yes |
| 7 multi-line | `block_merge` | BUILT | yes | yes | yes | no | yes | yes |
| 7 multi-line | `bool_simplify` | MISSING | no | no | yes | no | no | no |
| 8 fourth wave | `midstream_cap` | BUILT | yes | yes | yes | no | yes | yes |
| 8 fourth wave | `session_tool_share` | BUILT | yes | yes | yes | no | yes | yes |
| 8 fourth wave | `skeleton_reuse` | PARTIAL | no | yes | yes | no | no | no |
| 8 fourth wave | `nonllm_compress` | BUILT | yes | yes | yes | no | yes | yes |
| 8 fourth wave | `request_collapse` | MISSING | no | no | yes | no | no | no |
| 8 fourth wave | `success_bias` | PARTIAL | yes | yes | no | no | yes | yes |
| 9 second wave | `structured_output` | BUILT | yes | yes | yes | no | yes | yes |
| 9 second wave | `external_memory` | PARTIAL | yes | yes | no | no | no | no |
| 9 second wave | `packing` | BUILT | yes | yes | yes | no | no | no |
| 9 second wave | `incremental_tools` | MISSING | no | no | no | no | no | no |
| 9 second wave | `template_select` | BUILT | yes | yes | yes | no | no | no |
| 9 second wave | `tool_result_cache` | PARTIAL | yes | yes | no | no | no | no |
| 10 concat | `concat_collapse` | MISSING | no | no | no | no | no | no |
| 10 concat | `const_expr` | MISSING | no | no | no | no | no | no |
| 10 concat | `freq_anneal` | MISSING | no | no | no | no | no | no |
| 10 concat | `append_collapse` | PARTIAL | yes | no | yes | no | no | no |
| 10 concat | `result_hash` | MISSING | no | no | no | no | no | no |
| 10 concat | `await_simplify` | MISSING | no | no | no | no | no | no |
| 11 intern | `string_intern` | PARTIAL | no | yes | yes | no | no | no |
| 11 intern | `effort_downgrade` | BUILT | yes | yes | yes | no | yes | yes |
| 11 intern | `num_compress` | PARTIAL | no | yes | yes | no | no | no |
| 11 intern | `template_specialize` | MISSING | no | no | yes | no | no | no |
| 11 intern | `cf_flatten` | MISSING | no | no | yes | no | no | no |
| 11 intern | `prefetch_elide` | PARTIAL | yes | yes | no | no | no | no |
| 12 ast-diff | `ast_diff` | BUILT | yes | yes | yes | no | yes | yes |
| 12 ast-diff | `relevance_decay` | BUILT | yes | yes | yes | no | yes | yes |
| 12 ast-diff | `multi_probe` | BUILT | yes | yes | yes | no | yes | yes |
| 12 ast-diff | `dead_code` | BUILT | yes | yes | yes | no | yes | yes |
| 12 ast-diff | `substring_hoist` | BUILT | yes | yes | yes | no | yes | yes |
| 12 ast-diff | `pre_inject` | BUILT | yes | yes | yes | no | yes | yes |
| 13 unique six | `marginal_resize` | PARTIAL | yes | yes | no | no | no | no |
| 13 unique six | `constrained_decode` | BUILT | yes | yes | yes | no | no | no |
| 13 unique six | `cheap_validate` | PARTIAL | yes | no | no | no | no | no |
| 13 unique six | `elision` | BUILT | yes | yes | yes | no | no | no |
| 13 unique six | `budget_allocator` | PARTIAL | yes | yes | no | no | no | no |
| 13 unique six | `cluster_reuse` | PARTIAL | yes | yes | no | no | no | no |
| 14 dict-norm | `dict_norm` | PARTIAL | no | yes | yes | no | no | no |
| 14 dict-norm | `const_table` | PARTIAL | no | yes | yes | no | no | no |
| 14 dict-norm | `length_prior` | PARTIAL | no | yes | yes | no | no | no |
| 14 dict-norm | `regex_simplify` | BUILT | yes | yes | yes | no | no | no |
| 14 dict-norm | `arg_elide` | BUILT | yes | yes | yes | no | yes | yes |
| 14 dict-norm | `alias_control` | MISSING | no | no | yes | no | no | no |
| 15 code-and-text | `type_strip` | BUILT | yes | yes | yes | no | yes | yes |
| 15 code-and-text | `docstring_compress` | BUILT | yes | yes | yes | no | yes | yes |
| 15 code-and-text | `var_elision` | BUILT | yes | yes | yes | no | yes | yes |
| 15 code-and-text | `tokenizer_norm` | BUILT | yes | yes | yes | no | yes | yes |
| 15 code-and-text | `local_test_gen` | BUILT | yes | yes | yes | no | yes | yes |
| 15 code-and-text | `parallelism_throttle` | BUILT | yes | yes | yes | no | yes | yes |
| 16 constant-prop | `const_prop` | BUILT | yes | yes | yes | no | yes | yes |
| 16 constant-prop | `max_tokens_adapt` | BUILT | yes | yes | yes | no | no | yes |
| 16 constant-prop | `dup_line` | BUILT | yes | yes | yes | no | yes | yes |
| 16 constant-prop | `tool_compress` | MISSING | no | no | yes | no | no | no |
| 16 constant-prop | `eviction_predict` | MISSING | no | no | no | no | no | no |
| 16 constant-prop | `fmt_simplify` | PARTIAL | no | yes | yes | no | no | no |
| 17 fragment | `loop_unroll` | BUILT | yes | yes | yes | no | yes | yes |
| 17 fragment | `fragment_cache` | PARTIAL | no | yes | yes | no | no | no |
| 17 fragment | `temp_adapt` | BUILT | yes | yes | yes | no | no | no |
| 17 fragment | `ws_norm` | MISSING | no | no | yes | no | no | no |
| 17 fragment | `boilerplate_extract` | MISSING | no | no | yes | no | no | no |
| 17 fragment | `model_switch` | BUILT | yes | yes | yes | no | yes | yes |
| 18 dead-branch | `dead_branch` | PARTIAL | no | yes | yes | no | no | no |
| 18 dead-branch | `synonym_compress` | MISSING | no | no | yes | no | no | no |
| 18 dead-branch | `entity_coref` | PARTIAL | no | yes | yes | no | no | no |
| 18 dead-branch | `comment_strip` | MISSING | no | no | yes | no | no | no |
| 18 dead-branch | `preflight_budget` | MISSING | no | no | no | no | no | no |
| 18 dead-branch | `schema_delta` | PARTIAL | yes | no | no | no | no | no |
| 19 join | `join_collapse` | PARTIAL | yes | no | yes | no | no | no |
| 19 join | `static_extract` | MISSING | no | no | no | no | no | no |
| 19 join | `eta_adapt` | MISSING | no | no | no | no | no | no |
| 19 join | `discard_collapse` | PARTIAL | yes | no | yes | no | no | no |
| 19 join | `density_sum` | MISSING | no | no | no | no | no | no |
| 19 join | `while_else_simplify` | MISSING | no | no | no | no | no | no |
| 20 class-hoist | `class_hoist` | MISSING | no | no | no | no | no | no |
| 20 class-hoist | `valid_extract` | MISSING | no | no | no | no | no | no |
| 20 class-hoist | `topp_anneal` | MISSING | no | no | no | no | no | no |
| 20 class-hoist | `pure_collapse` | MISSING | no | no | no | no | no | no |
| 20 class-hoist | `age_compress` | MISSING | no | no | no | no | no | no |
| 20 class-hoist | `with_simplify` | MISSING | no | no | no | no | no | no |
| 21 tuple | `tuple_expand` | MISSING | no | no | no | no | no | no |
| 21 tuple | `decorator_extract` | MISSING | no | no | no | no | no | no |
| 21 tuple | `rep_adapt` | MISSING | no | no | no | no | no | no |
| 21 tuple | `attr_collapse` | MISSING | no | no | no | no | no | no |
| 21 tuple | `window_slide` | MISSING | no | no | no | no | no | no |
| 21 tuple | `lambda_simplify` | MISSING | no | no | no | no | no | no |
| 22 array-trunc | `array_trunc` | BUILT | yes | yes | yes | no | yes | yes |
| 22 array-trunc | `sig_cache` | PARTIAL | no | yes | yes | no | no | no |
| 22 array-trunc | `stop_extend` | MISSING | no | no | yes | no | no | no |
| 22 array-trunc | `comment_promote` | MISSING | no | no | yes | no | no | no |
| 22 array-trunc | `sum_trigger` | BUILT | yes | yes | yes | no | no | no |
| 22 array-trunc | `paren_reduce` | MISSING | no | no | yes | no | no | no |
| 23 list-expand | `list_expand` | MISSING | no | no | yes | no | no | no |
| 23 list-expand | `type_cache` | MISSING | no | no | yes | no | no | no |
| 23 list-expand | `freq_adapt` | MISSING | no | no | yes | no | no | no |
| 23 list-expand | `url_short` | PARTIAL | no | yes | yes | no | no | no |
| 23 list-expand | `prompt_drop` | BUILT | yes | yes | yes | no | no | no |
| 23 list-expand | `ternary_flat` | MISSING | no | no | yes | no | no | no |
| 24 rstrip | `rstrip_collapse` | PARTIAL | yes | no | yes | no | no | no |
| 24 rstrip | `classprop_extract` | MISSING | no | no | no | no | no | no |
| 24 rstrip | `topa_adapt` | MISSING | no | no | no | no | no | no |
| 24 rstrip | `clear_collapse` | PARTIAL | yes | no | yes | no | no | no |
| 24 rstrip | `freq_reorder` | MISSING | no | no | no | no | no | no |
| 24 rstrip | `if_else_simplify` | MISSING | no | no | no | no | no | no |
| 25 ljust | `ljust_collapse` | PARTIAL | yes | no | yes | no | no | no |
| 25 ljust | `classmethod_extract` | MISSING | no | no | no | no | no | no |
| 25 ljust | `length_topp` | MISSING | no | no | no | no | no | no |
| 25 ljust | `set_clear_collapse` | PARTIAL | yes | no | yes | no | no | no |
| 25 ljust | `default_elide` | MISSING | no | no | no | no | no | no |
| 25 ljust | `lambda_to_def` | MISSING | no | no | no | no | no | no |
| 26 gen | `gen_expand` | MISSING | no | no | no | no | no | no |
| 26 gen | `log_extract` | MISSING | no | no | no | no | no | no |
| 26 gen | `temp_anneal` | MISSING | no | no | no | no | no | no |
| 26 gen | `sub_collapse` | MISSING | no | no | no | no | no | no |
| 26 gen | `tool_batch` | MISSING | no | no | no | no | no | no |
| 26 gen | `match_simplify` | MISSING | no | no | no | no | no | no |
| 27 rjust | `rjust_collapse` | PARTIAL | yes | no | yes | no | no | no |
| 27 rjust | `staticmethod_extract` | MISSING | no | no | no | no | no | no |
| 27 rjust | `length_freq` | MISSING | no | no | no | no | no | no |
| 27 rjust | `reverse_collapse` | PARTIAL | yes | no | yes | no | no | no |
| 27 rjust | `sim_merge` | MISSING | no | no | no | no | no | no |
| 27 rjust | `ternary_to_if` | MISSING | no | no | no | no | no | no |
| 28 dict-expand | `dict_expand` | MISSING | no | no | yes | no | no | no |
| 28 dict-expand | `assert_extract` | MISSING | no | no | no | no | no | no |
| 28 dict-expand | `topk_adapt` | MISSING | no | no | no | no | no | no |
| 28 dict-expand | `method_collapse` | MISSING | no | no | no | no | no | no |
| 28 dict-expand | `msg_reorder` | MISSING | no | no | no | no | no | no |
| 28 dict-expand | `fstring_simplify` | MISSING | no | no | no | no | no | no |
| 30 set-norm | `set_norm` | BUILT | yes | yes | yes | no | no | no |
| 30 set-norm | `except_extract` | BUILT | yes | yes | yes | no | no | no |
| 30 set-norm | `presence_adapt` | BUILT | yes | yes | yes | no | no | no |
| 30 set-norm | `env_collapse` | BUILT | yes | yes | yes | no | no | no |
| 30 set-norm | `field_prune` | BUILT | yes | yes | yes | no | no | no |
| 30 set-norm | `slice_simplify` | PARTIAL | no | yes | yes | no | no | no |
| 31 center | `center_collapse` | PARTIAL | yes | no | yes | no | no | no |
| 31 center | `classstatic_extract` | MISSING | no | no | no | no | no | no |
| 31 center | `length_temp` | MISSING | no | no | no | no | no | no |
| 31 center | `dict_clear_collapse` | PARTIAL | yes | no | yes | no | no | no |
| 31 center | `freq_compress` | MISSING | no | no | no | no | no | no |
| 31 center | `match_const_simplify` | MISSING | no | no | no | no | no | no |
| 32 split | `split_collapse` | MISSING | no | no | yes | no | no | no |
| 32 split | `method_extract` | PARTIAL | no | yes | yes | no | no | no |
| 32 split | `typicalp_adapt` | MISSING | no | no | yes | no | no | no |
| 32 split | `pop_collapse` | PARTIAL | yes | no | yes | no | no | no |
| 32 split | `prompt_compress` | BUILT | yes | yes | yes | no | no | no |
| 32 split | `for_else_simplify` | MISSING | no | no | yes | no | no | no |

## Held, not merged (touch the protected decide path or the tagline rule; the owner decides)

- `tool-diet` (changes `cli/src/peek/tagline.js`, board hard rule 2), `success-bias-patch` (router.py and app.py wiring, hard rule 1), `layer-incremental-tools` wiring (app.py), `constrain-seam` (app.py wiring for constrained_decode). Their library halves are on dev; only the seam wiring is held.

## Cleanups

- The old account's worktrees and branches are removed only after the test pass (the harvested commits are all contained in origin/dev; verify with `git merge-base --is-ancestor <head> origin/dev` before removing any).
