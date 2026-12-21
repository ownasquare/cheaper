# All-layers ledger: 186 layers across 31 specs, classified against origin/dev

Written 2026-12-21 by the single orchestrating thread against `origin/dev` `a9e40af`. **observed** = read from git, `gh` or the file system by script; the classification is a filename and branch-name heuristic, so every non-A row needs its owning step-zero before work starts. Buckets: **A-done** module, test and doc on dev; **A-partial** module on dev, test or doc missing; **B-offdev** exists as an open PR, a branch, a worktree commit or dirty files: harvest it; **C-boundary** a boundary doc or ceiling script on dev and no module (the lane measured a zero ceiling and deliberately built nothing); **D-nothing** no module, branch or PR matched.

Totals: A-done 20, A-partial 1, B-offdev 72, C-boundary 14, D-nothing 79

The six specs named only in the exclusion lists (replace collapsing, property extraction, min-p reduction, extend collapsing, error caching, else simplification, strip collapsing, class-variable extraction, mirostat-tau reduction, remove collapsing, access-pattern truncation, try-finally simplification) were not supplied in the owner message and are not in this ledger.

| Spec | Layer | Bucket | Module | Test | Doc | In LAYERS | Feature row | PR | Branches / worktrees | Dirty |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 lstrip | `lstrip_collapse` | D-nothing | no | no | no | no | no |  |  |  |
| 1 lstrip | `inst_extract` | D-nothing | no | no | no | no | no |  |  |  |
| 1 lstrip | `mirostat_eta_adapt` | D-nothing | no | no | no | no | no |  |  |  |
| 1 lstrip | `insert_collapse` | D-nothing | no | no | no | no | no |  |  |  |
| 1 lstrip | `age_density_drop` | D-nothing | no | no | no | no | no |  |  |  |
| 1 lstrip | `with_else_simplify` | D-nothing | no | no | no | no | no |  |  |  |
| 2 batch C (partial-eval) | `partial_eval` | B-offdev | no | no | no | no | no | #47 open | claude/layers-c-partial-eval-355d45, wt/layer-partial-eval, origin/wt/layer-partial-eval |  |
| 2 batch C (partial-eval) | `depth_limit` | B-offdev | no | no | no | no | no | #70 open | claude/layers-c-depth-limit-7e87f9, wt/layers-c-depth-limit, origin/wt/layers-c-depth-limit |  |
| 2 batch C (partial-eval) | `prefix_fork` | B-offdev | no | no | no | no | no | #74 open | claude/layers-c-prefix-fork-059658, wt/layers-c-prefix-fork, origin/wt/layers-c-prefix-fork |  |
| 2 batch C (partial-eval) | `branch_prune` | A-done | yes | yes | yes | yes | yes | #90 merged | claude/layers-c-branch-prune-a02f4d, tmp-board-branch-prune, wt/branch-prune |  |
| 2 batch C (partial-eval) | `short_answer` | B-offdev | no | no | no | no | no |  | claude/layers-c-short-answer-a0b9b8, wt/layers-c-short-answer, layers-c-short-answer-a0b9b8 |  |
| 2 batch C (partial-eval) | `early_exit` | B-offdev | no | no | no | no | no | #73 open | claude/layers-c-early-exit-51e917, wt/layers-c-early-exit, origin/wt/layers-c-early-exit |  |
| 3 dict-update | `dict_update_collapse` | D-nothing | no | no | no | no | no |  |  |  |
| 3 dict-update | `fmt_spec` | B-offdev | no | no | no | no | no |  | claude/layer-fmt-spec-9fddd3, claude/layer-fmt-spec-e8e096, layer-fmt-spec-9fddd3 |  |
| 3 dict-update | `presence_anneal` | B-offdev | no | no | no | no | no |  | claude/layer-presence-anneal-365a19, claude/layer-presence-anneal-fb7e51, layer-presence-anneal-365a19 |  |
| 3 dict-update | `set_add_collapse` | D-nothing | no | no | no | no | no |  |  |  |
| 3 dict-update | `complexity_temp` | B-offdev | no | no | no | no | no |  | claude/layer-complexity-temp-1101aa, claude/layer-complexity-temp-fa7eb0, layer-complexity-temp-1101aa |  |
| 3 dict-update | `try_simplify` | B-offdev | no | no | no | no | no |  | claude/layer-try-simplify-0fa20e, claude/layer-try-simplify-d86466, layer-try-simplify-0fa20e |  |
| 4 import-prune | `import_prune` | B-offdev | no | no | yes | no | no | #33 open, #29 open |  |  |
| 4 import-prune | `diff_context` | B-offdev | no | no | no | no | no | #33 open | claude/ip-diff-context-4d2735, origin/claude/ip-diff-context-4d2735, ip-diff-context-4d2735 |  |
| 4 import-prune | `stop_opt` | B-offdev | no | no | yes | no | no |  | claude/ip-stop-opt-a09315, ip-stop-opt-a09315 | 1 |
| 4 import-prune | `const_fold` | C-boundary | no | no | yes | no | no |  |  |  |
| 4 import-prune | `result_fingerprint` | C-boundary | no | no | yes | no | no |  |  |  |
| 4 import-prune | `context_pack` | B-offdev | no | no | no | no | no | #29 open | claude/ip-context-pack-267858, claude/ip-context-pack-boundary-doc, origin/claude/ip-context-pack-267858 |  |
| 5 format | `format_collapse` | C-boundary | no | yes | yes | no | no |  |  |  |
| 5 format | `magic_extract` | D-nothing | no | no | no | no | no |  |  |  |
| 5 format | `topk_anneal` | D-nothing | no | no | no | no | no |  |  |  |
| 5 format | `incr_collapse` | C-boundary | no | yes | yes | no | no |  |  |  |
| 5 format | `recency_reorder` | D-nothing | no | no | no | no | no |  |  |  |
| 5 format | `finally_simplify` | C-boundary | no | yes | yes | no | no |  |  |  |
| 6 net-new six | `query_rewrite` | A-done | yes | yes | yes | no | no |  |  |  |
| 6 net-new six | `tool_subset` | A-done | yes | yes | yes | yes | yes | #81 closed |  |  |
| 6 net-new six | `importance_prune` | A-done | yes | yes | yes | no | no |  |  |  |
| 6 net-new six | `model_race` | D-nothing | no | no | no | no | no |  |  |  |
| 6 net-new six | `pattern_cache` | D-nothing | no | no | no | no | no |  |  |  |
| 6 net-new six | `quota_scheduler` | D-nothing | no | no | no | no | no |  |  |  |
| 7 multi-line | `multiline_collapse` | B-offdev | no | no | no | no | no | #63 open | claude/multiline-collapse, claude/multiline-collapse-374ab3, origin/claude/multiline-collapse |  |
| 7 multi-line | `error_template` | A-done | yes | yes | yes | yes | yes | #72 merged | claude/error-template-9db4c5, tmp/board-error-template, tmp/board-error-template-2 |  |
| 7 multi-line | `topp_adapt` | B-offdev | no | no | no | no | no | #66 open | claude/topp-adapt-29ee5b, wt/topp-adapt, origin/wt/topp-adapt |  |
| 7 multi-line | `path_norm` | B-offdev | no | no | no | no | no | #88 open | claude/path-norm-b79a4e, wt/path-norm, origin/wt/path-norm |  |
| 7 multi-line | `block_merge` | B-offdev | no | no | no | no | no | #58 open | claude/block-merge-3d8328, tmp/board-block-merge, tmp/board-block-merge-eof |  |
| 7 multi-line | `bool_simplify` | C-boundary | no | no | yes | no | no |  |  |  |
| 8 fourth wave | `midstream_cap` | B-offdev | no | no | no | no | no |  | wt/midstream-cap, origin/wt/midstream-cap, midstream-cap |  |
| 8 fourth wave | `session_tool_share` | B-offdev | no | no | no | no | no |  | wt/session-tool-share, wt/session-tool-share-board, origin/wt/session-tool-share |  |
| 8 fourth wave | `skeleton_reuse` | B-offdev | no | no | no | no | no |  | wt/skeleton-reuse, origin/wt/skeleton-reuse, skeleton-reuse |  |
| 8 fourth wave | `nonllm_compress` | B-offdev | no | no | no | no | no | #97 open | wt/nonllm-compress, origin/wt/nonllm-compress, nonllm-compress |  |
| 8 fourth wave | `request_collapse` | B-offdev | no | no | no | no | no |  | wt/request-collapse, request-collapse | 1 |
| 8 fourth wave | `success_bias` | B-offdev | no | no | no | no | no |  | wt/success-bias, success-bias, success-bias-patch | 11 |
| 9 second wave | `structured_output` | A-done | yes | yes | yes | yes | yes |  | claude/layer-structured-output-0b0ebf |  |
| 9 second wave | `external_memory` | B-offdev | no | no | no | no | no |  | claude/layer-external-memory-f31b49, layer-external-memory-f31b49 | 8 |
| 9 second wave | `packing` | B-offdev | no | no | no | no | no |  | claude/layer-packing-a44a1e, layer-packing-a44a1e |  |
| 9 second wave | `incremental_tools` | B-offdev | no | no | no | no | no |  | claude/layer-incremental-tools-add073, layer-incremental-tools-add073 | 9 |
| 9 second wave | `template_select` | A-done | yes | yes | yes | no | no | #100 merged |  |  |
| 9 second wave | `tool_result_cache` | D-nothing | no | no | no | no | no |  |  |  |
| 10 concat | `concat_collapse` | D-nothing | no | no | no | no | no |  |  |  |
| 10 concat | `const_expr` | D-nothing | no | no | no | no | no |  |  |  |
| 10 concat | `freq_anneal` | D-nothing | no | no | no | no | no |  |  |  |
| 10 concat | `append_collapse` | D-nothing | no | no | no | no | no |  |  |  |
| 10 concat | `result_hash` | D-nothing | no | no | no | no | no |  |  |  |
| 10 concat | `await_simplify` | D-nothing | no | no | no | no | no |  |  |  |
| 11 intern | `string_intern` | B-offdev | no | yes | yes | no | no | #31 merged | wt/intern-string-intern, origin/wt/intern-string-intern, intern-string-intern |  |
| 11 intern | `effort_downgrade` | B-offdev | no | no | no | no | no | #92 open | wt/intern-effort-downgrade, origin/wt/intern-effort-downgrade, intern-effort-downgrade |  |
| 11 intern | `num_compress` | B-offdev | no | yes | yes | no | no | #36 merged | wt/intern-num-compress, origin/wt/intern-num-compress, intern-num-compress |  |
| 11 intern | `template_specialize` | B-offdev | no | no | no | no | no | #98 merged | tmp/board-intern-template-specialize, wt/intern-template-specialize, origin/wt/intern-template-specialize |  |
| 11 intern | `cf_flatten` | C-boundary | no | no | yes | no | no |  |  |  |
| 11 intern | `prefetch_elide` | B-offdev | no | no | no | no | no |  | wt/prefetch-elide, prefetch-elide |  |
| 12 ast-diff | `ast_diff` | B-offdev | no | no | no | no | no | #44 open, #28 open | claude/layer-ast-diff-4c8903, origin/claude/layer-ast-diff-4c8903, layer-ast-diff-4c8903 |  |
| 12 ast-diff | `relevance_decay` | B-offdev | no | no | no | no | no | #28 open | claude/layer-relevance-decay-5808ef, origin/claude/layer-relevance-decay-5808ef, layer-relevance-decay-5808ef |  |
| 12 ast-diff | `multi_probe` | B-offdev | no | no | no | no | no | #38 open | claude/layer-multi-probe-971588, origin/claude/layer-multi-probe-971588, layer-multi-probe-971588 |  |
| 12 ast-diff | `dead_code` | B-offdev | no | no | no | no | no |  | claude/layer-dead-code-c6128b, layer-dead-code-c6128b |  |
| 12 ast-diff | `substring_hoist` | B-offdev | no | no | no | no | no | #54 open | claude/layer-substring-hoist-850bc5, origin/claude/layer-substring-hoist-850bc5, layer-substring-hoist-850bc5 |  |
| 12 ast-diff | `pre_inject` | B-offdev | no | no | no | no | no | #60 open | claude/layer-pre-inject-dd5eaf, origin/claude/layer-pre-inject-dd5eaf, layer-pre-inject-dd5eaf |  |
| 13 unique six | `marginal_resize` | D-nothing | no | no | no | no | no |  |  |  |
| 13 unique six | `constrained_decode` | A-partial | yes | yes | no | no | no |  |  |  |
| 13 unique six | `cheap_validate` | D-nothing | no | no | no | no | no |  |  |  |
| 13 unique six | `elision` | B-offdev | no | no | no | no | no | #93 open |  |  |
| 13 unique six | `budget_allocator` | D-nothing | no | no | no | no | no |  |  |  |
| 13 unique six | `cluster_reuse` | D-nothing | no | no | no | no | no |  |  |  |
| 14 dict-norm | `dict_norm` | B-offdev | no | yes | yes | no | no | #86 merged, #59 open, #56 open, #52 open, #39 merged, #32 open | origin/claude/layer-dict-norm-d29964, layer-dict-norm-d29964 |  |
| 14 dict-norm | `const_table` | B-offdev | no | yes | yes | no | no | #86 merged | claude/layer-const-table-b1ff42, origin/claude/layer-const-table-b1ff42, layer-const-table-b1ff42 |  |
| 14 dict-norm | `length_prior` | B-offdev | no | no | no | no | no | #32 open | claude/layer-length-prior-009032, origin/claude/layer-length-prior-009032, layer-length-prior-009032 |  |
| 14 dict-norm | `regex_simplify` | B-offdev | no | no | no | no | no | #59 open | claude/layer-regex-simplify-e8d92c, origin/claude/layer-regex-simplify-e8d92c, layer-regex-simplify-e8d92c |  |
| 14 dict-norm | `arg_elide` | B-offdev | no | no | no | no | no | #56 open | claude/layer-arg-elide-bd7b15, origin/claude/layer-arg-elide-bd7b15, layer-arg-elide-bd7b15 |  |
| 14 dict-norm | `alias_control` | B-offdev | no | no | no | no | no | #52 open | claude/layer-alias-control-926f7a, origin/claude/layer-alias-control-926f7a, layer-alias-control-926f7a |  |
| 15 code-and-text | `type_strip` | B-offdev | no | no | no | no | no | #67 open | origin/wt/type-strip |  |
| 15 code-and-text | `docstring_compress` | B-offdev | no | no | no | no | no | #99 open |  |  |
| 15 code-and-text | `var_elision` | B-offdev | no | no | no | no | no | #93 open |  |  |
| 15 code-and-text | `tokenizer_norm` | B-offdev | no | no | no | no | no | #61 merged, #34 open |  |  |
| 15 code-and-text | `local_test_gen` | B-offdev | no | no | no | no | no | #95 open |  |  |
| 15 code-and-text | `parallelism_throttle` | B-offdev | no | no | no | no | no | #55 open |  |  |
| 16 constant-prop | `const_prop` | B-offdev | no | no | no | no | no | #75 open | claude/cp-const-prop-66889d, origin/claude/cp-const-prop-66889d, cp-const-prop-66889d |  |
| 16 constant-prop | `max_tokens_adapt` | A-done | yes | yes | yes | no | no |  |  |  |
| 16 constant-prop | `dup_line` | B-offdev | no | no | no | no | no | #94 open | claude/cp-dup-line-dd0f74, tmp-board-dup-line, origin/claude/cp-dup-line-dd0f74 | 47 |
| 16 constant-prop | `tool_compress` | C-boundary | no | no | yes | no | no |  |  |  |
| 16 constant-prop | `eviction_predict` | D-nothing | no | no | no | no | no |  |  |  |
| 16 constant-prop | `fmt_simplify` | C-boundary | no | yes | yes | no | no |  |  |  |
| 17 fragment | `loop_unroll` | A-done | yes | yes | yes | yes | yes | #85 merged | origin/wt/loop-unroll |  |
| 17 fragment | `fragment_cache` | C-boundary | no | yes | yes | no | no | #69 merged |  |  |
| 17 fragment | `temp_adapt` | A-done | yes | yes | yes | no | no | #30 merged | origin/wt/fragment-temp-adapt |  |
| 17 fragment | `ws_norm` | B-offdev | no | no | yes | no | no | #61 merged | origin/wt/ws-norm |  |
| 17 fragment | `boilerplate_extract` | B-offdev | no | no | yes | no | no | #64 merged | origin/wt/boilerplate-extract |  |
| 17 fragment | `model_switch` | A-done | yes | yes | yes | yes | yes | #82 merged |  |  |
| 18 dead-branch | `dead_branch` | B-offdev | no | yes | yes | no | no | #96 merged, #50 open | claude/layer-dead-branch-0a22cd, origin/claude/layer-dead-branch-0a22cd, layer-dead-branch-0a22cd |  |
| 18 dead-branch | `synonym_compress` | B-offdev | no | no | no | no | no | #27 open | claude/layer-synonym-compress-26bfd7, origin/claude/layer-synonym-compress-26bfd7, layer-synonym-compress-26bfd7 |  |
| 18 dead-branch | `entity_coref` | B-offdev | no | no | no | no | no | #50 open | claude/layer-entity-coref-abe8fa, origin/claude/layer-entity-coref-abe8fa, layer-entity-coref-abe8fa |  |
| 18 dead-branch | `comment_strip` | B-offdev | no | no | no | no | no |  | claude/layer-comment-strip-39989e, layer-comment-strip-39989e | 1 |
| 18 dead-branch | `preflight_budget` | B-offdev | no | no | no | no | no |  | claude/layer-preflight-budget-ca3136, layer-preflight-budget-ca3136 |  |
| 18 dead-branch | `schema_delta` | B-offdev | no | no | no | no | no |  | claude/layer-schema-delta-377979, layer-schema-delta-377979 | 1 |
| 19 join | `join_collapse` | D-nothing | no | no | no | no | no |  |  |  |
| 19 join | `static_extract` | D-nothing | no | no | no | no | no |  |  |  |
| 19 join | `eta_adapt` | D-nothing | no | no | no | no | no |  |  |  |
| 19 join | `discard_collapse` | D-nothing | no | no | no | no | no |  |  |  |
| 19 join | `density_sum` | D-nothing | no | no | no | no | no |  |  |  |
| 19 join | `while_else_simplify` | D-nothing | no | no | no | no | no |  |  |  |
| 20 class-hoist | `class_hoist` | D-nothing | no | no | no | no | no |  |  |  |
| 20 class-hoist | `valid_extract` | D-nothing | no | no | no | no | no |  |  |  |
| 20 class-hoist | `topp_anneal` | D-nothing | no | no | no | no | no |  |  |  |
| 20 class-hoist | `pure_collapse` | D-nothing | no | no | no | no | no |  |  |  |
| 20 class-hoist | `age_compress` | D-nothing | no | no | no | no | no |  |  |  |
| 20 class-hoist | `with_simplify` | D-nothing | no | no | no | no | no |  |  |  |
| 21 tuple | `tuple_expand` | D-nothing | no | no | no | no | no |  |  |  |
| 21 tuple | `decorator_extract` | D-nothing | no | no | no | no | no |  |  |  |
| 21 tuple | `rep_adapt` | D-nothing | no | no | no | no | no |  |  |  |
| 21 tuple | `attr_collapse` | D-nothing | no | no | no | no | no |  |  |  |
| 21 tuple | `window_slide` | D-nothing | no | no | no | no | no |  |  |  |
| 21 tuple | `lambda_simplify` | D-nothing | no | no | no | no | no |  |  |  |
| 22 array-trunc | `array_trunc` | A-done | yes | yes | yes | yes | yes | #77 merged, #76 merged, #65 open, #62 merged | origin/claude/layer-array-trunc-b52b43 |  |
| 22 array-trunc | `sig_cache` | B-offdev | no | yes | yes | no | no | #62 merged | origin/claude/layer-sig-cache-b308b5, layer-sig-cache-b308b5 |  |
| 22 array-trunc | `stop_extend` | B-offdev | no | no | yes | no | no |  | claude/layer-stop-extend-92e33f |  |
| 22 array-trunc | `comment_promote` | B-offdev | no | no | no | no | no | #65 open | claude/layer-comment-promote-c61ef6, origin/claude/layer-comment-promote-c61ef6, layer-comment-promote-c61ef6 |  |
| 22 array-trunc | `sum_trigger` | A-done | yes | yes | yes | no | no | #76 merged | origin/claude/layer-sum-trigger-acaacc, layer-sum-trigger-acaacc |  |
| 22 array-trunc | `paren_reduce` | C-boundary | no | no | yes | no | no |  |  |  |
| 23 list-expand | `list_expand` | C-boundary | no | no | yes | no | no | #83 merged, #79 merged, #26 merged |  |  |
| 23 list-expand | `type_cache` | C-boundary | no | no | yes | no | no |  |  |  |
| 23 list-expand | `freq_adapt` | B-offdev | no | no | yes | no | no | #26 merged | origin/claude/layer-freq-adapt-9d25c7 |  |
| 23 list-expand | `url_short` | B-offdev | no | yes | yes | no | no | #83 merged | origin/claude/layer-url-short-b4be7f |  |
| 23 list-expand | `prompt_drop` | A-done | yes | yes | yes | no | no | #79 merged | origin/claude/layer-prompt-drop-bd3d75 |  |
| 23 list-expand | `ternary_flat` | C-boundary | no | no | yes | no | no |  |  |  |
| 24 rstrip | `rstrip_collapse` | D-nothing | no | no | no | no | no |  |  |  |
| 24 rstrip | `classprop_extract` | D-nothing | no | no | no | no | no |  |  |  |
| 24 rstrip | `topa_adapt` | D-nothing | no | no | no | no | no |  |  |  |
| 24 rstrip | `clear_collapse` | D-nothing | no | no | no | no | no |  |  |  |
| 24 rstrip | `freq_reorder` | D-nothing | no | no | no | no | no |  |  |  |
| 24 rstrip | `if_else_simplify` | D-nothing | no | no | no | no | no |  |  |  |
| 25 ljust | `ljust_collapse` | D-nothing | no | no | no | no | no |  |  |  |
| 25 ljust | `classmethod_extract` | D-nothing | no | no | no | no | no |  |  |  |
| 25 ljust | `length_topp` | D-nothing | no | no | no | no | no |  |  |  |
| 25 ljust | `set_clear_collapse` | D-nothing | no | no | no | no | no |  |  |  |
| 25 ljust | `default_elide` | D-nothing | no | no | no | no | no |  |  |  |
| 25 ljust | `lambda_to_def` | D-nothing | no | no | no | no | no |  |  |  |
| 26 gen | `gen_expand` | D-nothing | no | no | no | no | no |  |  |  |
| 26 gen | `log_extract` | D-nothing | no | no | no | no | no |  |  |  |
| 26 gen | `temp_anneal` | D-nothing | no | no | no | no | no |  |  |  |
| 26 gen | `sub_collapse` | D-nothing | no | no | no | no | no |  |  |  |
| 26 gen | `tool_batch` | D-nothing | no | no | no | no | no |  |  |  |
| 26 gen | `match_simplify` | D-nothing | no | no | no | no | no |  |  |  |
| 27 rjust | `rjust_collapse` | D-nothing | no | no | no | no | no |  |  |  |
| 27 rjust | `staticmethod_extract` | D-nothing | no | no | no | no | no |  |  |  |
| 27 rjust | `length_freq` | D-nothing | no | no | no | no | no |  |  |  |
| 27 rjust | `reverse_collapse` | D-nothing | no | no | no | no | no |  |  |  |
| 27 rjust | `sim_merge` | D-nothing | no | no | no | no | no |  |  |  |
| 27 rjust | `ternary_to_if` | D-nothing | no | no | no | no | no |  |  |  |
| 28 dict-expand | `dict_expand` | B-offdev | no | no | no | no | no |  | wt/dict-expand-dispatch, dict-expand-dispatch |  |
| 28 dict-expand | `assert_extract` | D-nothing | no | no | no | no | no |  |  |  |
| 28 dict-expand | `topk_adapt` | D-nothing | no | no | no | no | no |  |  |  |
| 28 dict-expand | `method_collapse` | D-nothing | no | no | no | no | no |  |  |  |
| 28 dict-expand | `msg_reorder` | D-nothing | no | no | no | no | no |  |  |  |
| 28 dict-expand | `fstring_simplify` | D-nothing | no | no | no | no | no |  |  |  |
| 30 set-norm | `set_norm` | A-done | yes | yes | yes | no | no | #84 merged, #80 merged, #57 merged | origin/wt/set-norm |  |
| 30 set-norm | `except_extract` | A-done | yes | yes | yes | no | no | #87 merged | origin/wt/except-extract |  |
| 30 set-norm | `presence_adapt` | A-done | yes | yes | yes | no | no | #89 open, #71 merged | wt/presence-adapt, origin/wt/presence-adapt |  |
| 30 set-norm | `env_collapse` | A-done | yes | yes | yes | no | no | #84 merged | origin/wt/env-collapse |  |
| 30 set-norm | `field_prune` | A-done | yes | yes | yes | no | no | #35 merged | origin/wt/field-prune |  |
| 30 set-norm | `slice_simplify` | B-offdev | no | yes | yes | no | no | #91 merged, #80 merged | origin/wt/slice-simplify, origin/wt/slice-simplify-followup |  |
| 31 center | `center_collapse` | D-nothing | no | no | no | no | no |  |  |  |
| 31 center | `classstatic_extract` | D-nothing | no | no | no | no | no |  |  |  |
| 31 center | `length_temp` | D-nothing | no | no | no | no | no |  |  |  |
| 31 center | `dict_clear_collapse` | D-nothing | no | no | no | no | no |  |  |  |
| 31 center | `freq_compress` | D-nothing | no | no | no | no | no |  |  |  |
| 31 center | `match_const_simplify` | D-nothing | no | no | no | no | no |  |  |  |
| 32 split | `split_collapse` | B-offdev | no | no | no | no | no | #45 merged, #43 merged, #41 open, #40 merged, #37 open | claude/split-collapse-3949a0, origin/claude/split-collapse-3949a0, split-collapse-3949a0 |  |
| 32 split | `method_extract` | B-offdev | no | yes | yes | no | no | #43 merged | origin/claude/method-extract-d89865, method-extract-d89865 |  |
| 32 split | `typicalp_adapt` | B-offdev | no | no | no | no | no | #42 open | claude/typicalp-adapt-7c52ec, origin/claude/typicalp-adapt-7c52ec, typicalp-adapt-7c52ec |  |
| 32 split | `pop_collapse` | B-offdev | no | no | no | no | no | #41 open | claude/pop-collapse-8d7342, origin/claude/pop-collapse-8d7342, pop-collapse-8d7342 |  |
| 32 split | `prompt_compress` | A-done | yes | yes | yes | no | no | #46 open, #45 merged | docs/prompt-compress-board-acd42f, origin/claude/prompt-compress-acd42f, origin/docs/prompt-compress-board-acd42f |  |
| 32 split | `for_else_simplify` | B-offdev | no | no | yes | no | no | #40 merged | origin/claude/for-else-simplify-ee02f9 |  |
