# Multi-line set: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-20 (Pacific) before the six sub-threads started. Spec:
`docs/infra-savings/2026-12-21-multiline-set-spec.md`. **observed** means I read it on `origin/dev` this session
(code at `a22fd08`; the tree had moved to `ff90819` when my worktree was cut, a board-row commit by its subject, later
commits were not diffed for code); **relayed** means a sibling survey or the board says it and I did not re-read the
code; **inferred** means not checked, so verify it in your step zero.

Read first, they apply to you unchanged: `2026-12-20-net-new-layers-survey.md` (sections 1 to 3 and 5),
`2026-12-21-layers-c-survey.md` (sections 3 to 7 are the fullest rule set), `2026-12-21-import-prune-set-survey.md`
and `2026-12-21-step-one-traffic-measurement.md`. The constant-propagation and fragment sets have a spec on
`origin/dev` and no survey yet; read their specs for the sections named in section 1.

## 1. Overlap: every layer has a named earlier sibling (observed in the docs)

The spec says none of these was specified before. The specs on `origin/dev` say otherwise. None of my six module names
exists anywhere: a loop over all 135 local and remote refs found them only on this dispatcher's branch, with a
positive control (`layer_kit` present on 97 refs).

| Your layer | Earlier sibling | What the sibling says | Verdict |
|---|---|---|---|
| `multiline_collapse` | fragment `ws_norm.py` (spec 4), code-text `tokenizer_norm` and `docstring_compress`, constprop `dup_line.py` (spec 3) | blank-line and trailing-whitespace collapse; per-vendor whitespace rules; docstring text; runs of identical lines | the whitespace half is a duplicate; the one slice left is whitespace INSIDE a string literal |
| `error_template` | fragment `boilerplate_extract.py` (spec 5), constprop `tool_compress.py` (spec 4), `request_collapse`, `tool_result_reuse` | blocks seen more than twice become a session reference table; verbose logs reduced to error lines | same threshold and shape as `boilerplate_extract`; the slice left is a template with variable fields |
| `topp_adapt` | fragment `temp_adapt.py` (spec 3), constprop `adaptive max-tokens` (spec 2), shipped `output_budget.py`, `task_class.py` | the same deterministic-request heuristic, applied to temperature | **hard collision**: same request, same family of parameters (section 4) |
| `path_norm` | AST `substring_hoist`, code-text `tokenizer_norm`, fragment `boilerplate_extract` | hoists a repeated long substring; per-vendor punctuation and whitespace | a "session-relative prefix" is a substring hoist; the slice left is separators and `.`/`..` segments |
| `block_merge` | fragment `boilerplate_extract` and `fragment_cache`, AST `substring_hoist`, layers-c `prefix_fork`, shipped `hoist` | shared text sent once | a duplicate unless the unit is "adjacent blocks' common prefix", which none of them states |
| `bool_simplify` | import-prune `const_fold`, layers-c `partial_eval`, constprop `const_prop` (spec 1), dead-branch `dead_branch` (spec 1) | pure constants evaluated; constant-false branches removed | strict duplicate for constants; the slice left is `x and True`-style identities |

Worktrees seen at `ff90819`, contents unread: `ip-const-fold-88f52d`, `layer-partial-eval`, `layers-c-partial-eval-355d45`,
`layer-dead-code-c6128b`, `layer-substring-hoist-850bc5`, `constprop-dispatch`, `dead-branch-dispatch`,
`fragment-set-dispatch`, `layers-d-dispatch`, `harness-thrift`. No committed branch names a module of mine (the ref
loop above); uncommitted files in those worktrees were not read.

**Rule: the earlier spec owns the mechanism.** You build only the slice no earlier layer covers. If nothing is left,
your deliverable is a one-page boundary doc with the evidence, your board row, and `LANE DONE`; no code. That is a
valid result, not a failure. Before step one and again before your PR run `git fetch`, `git grep` your module name and
the sibling's on `origin/dev`, and `git -C <worktree> log origin/dev..HEAD --stat`. Read sibling worktrees only: never
edit, commit in or remove one. If a sibling's PR lands first, reuse its function, or close yours with a comment that
keeps your evidence. Never copy from an unmerged branch.

## 2. What the code shows (observed unless marked)

- `layer_kit.py:43`: `LAYERS = ("prefetch", "budget", "delta", "cascade", "hoist", "decompose")`. No sibling has
  registered a name yet. `layer_mode()` returns `off` for any name not in it.
- `apply_more(...)` returns `(body, headers, on_complete)`, acts for `family == "anthropic"` only, never raises, and
  runs `hoist`, `delta`, `budget`, `prefetch` today (`more_layers.py`). Nothing in it edits a `tool_result` or a
  `tool_use`: the four `tool_result` matches in `app/*.py` (`layer_kit.py:268`, `learning_store.py:124` and `:203`,
  `router.py:583`) are readers.
- `layer_kit.est_tokens(chars)` is 3.5 characters per token and says it is deliberately high, for size gates only and
  never a measurement. A saving of a newline or an indent is smaller than that estimator's resolution: do not report
  it from this function. `LayerEvent.to_dict` drops an estimate that has no `est_basis`.
- `metrics.py:583` has a `dollars_avoided REAL` column and `record_layer_event` is at `:744`; its own comment (`:756`)
  says dollars come from the catalog and are stored NULL when unknown. Read the signature yourself and never change a
  schema. The sibling surveys disagree on this, so settle it from the code.
- `x-cheaper-literal` does not exist (positive control `tokens_avoided` matched). `_fwd_headers` strips `x-cheaper-*`,
  so read a marker from `req_headers` (relayed).
- `task_class.py`: classes `summarize`, `explain`, `review`, `code_fix`, `code_gen`, `default`;
  `CRITICAL = {code_fix, code_gen}`; `classify(body)`. There is no notion of "deterministic".
- No gateway source file under `app/` names `temperature` or `top_p`: the only matches are in tests (positive control:
  the test matches). The "temperature adapter" the spec cites is `temp_adapt.py`, specified and not built.
- Stage order, fixed for all batches (layers-c survey section 3): `rewrite`, `dead_code`, `partial_eval`, `ast_diff`,
  `toolsubset`, `prune`, `branch_prune`, `substring_hoist`, then `hoist`, `delta`, then `budget`, then `short_answer`,
  then observers. The code-text batch puts its stages after `ast_diff` (relayed, board). **My proposal, for the owner to confirm:**
  `bool_simplify` beside `partial_eval`; `multiline_collapse` and `path_norm` after `ast_diff`; `error_template` and
  `block_merge` beside `substring_hoist` (they read the assembled history); `topp_adapt` sets a parameter after
  `short_answer`. A text stage must be idempotent and must compose with `ws_norm` in either order.

## 3. Collision rules (the same as the earlier batches, restated for your names)

Layer names equal module names: `multiline_collapse`, `error_template`, `topp_adapt`, `path_norm`, `block_merge`,
`bool_simplify`.

| Place | Rule |
|---|---|
| `layer_kit.LAYERS` | Add your own name in a tiny last commit rebased on `origin/dev`, one name per line. On a conflict keep both. Until then take the mode as an argument and test it directly. |
| `more_layers.apply_more` | Only a layer that transforms the request body is a stage. Wiring is its own small PR or a patch plus cover note. Two threads must not both parse the same blocks: the later one imports the first one's analyzer. |
| `features.py` | One `Feature(...)` row in the layer's PR, `wired=False` until something calls it, `proof=` says what is not measured. |
| `app.py`, `_forward` | Not yours (board rule 1). A `git apply` patch plus a cover note under `docs/infra-savings/`. |
| `tagline.js`, `dashboard.html` | Not edited (board rule 2). The dispatcher renders tokens and dollars once two layers log cleanly. |
| `router.py`, `fingerprints_*`, effort code | Never edit. |
| the full-fidelity marker | Propose `x-cheaper-literal` only if no sibling has; say so in your doc. |
| the board | Your own row only; commit that file alone with an explicit path. |

## 4. Premise checks (all inferred until you check them)

- **Everywhere: the exact-match edit hazard.** A harness edits a file by exact string match on text the model copied
  from a `tool_result` or a path it read. The gateway runs no tool loop, so the model cannot "request the original"
  that the spec promises. Any rewrite of text the model will copy into a tool call must be shown harmless to a later
  edit, or stay off those blocks. **Never rewrite a `tool_use` block, and never rewrite anything the harness executes.**
- **Everywhere: prefix stability.** The client re-sends its history every turn, so the output must be a pure function
  of the block's content (memoize by hash, bounded, in memory) or it moves the cached prefix. Cache reads are 98.2% of
  input tokens (relayed, step one). Report net tokens, not gross.
- **multiline_collapse.** In Python, JS template literals, SQL and shell heredocs a newline inside a literal is data.
  "Insignificant" holds only for prose, a docstring or a language that ignores it, so the covered set is narrower than
  the spec reads. Say which reading you take: strings whose lines are whitespace-only (blank lines, which `ws_norm`
  owns) or a literal whose newlines the language ignores. Tokenizers usually encode a newline plus indent as one or two
  tokens and a space as one, so the ceiling may be near zero. Measure with a proxy tokenizer on this repo's own
  strings, name it a proxy, and expect a small number. A near-zero result is the result.
- **error_template.** The model cannot dereference a template reference it was not shown, so the only sound form
  points back at an earlier message in the SAME request. The decision for a block must be made once, on first sight,
  and memoized: templating the third occurrence retroactively edits a cached turn. Keep the newest error in full: it
  is what the model reacts to. Paths, ids and timestamps are the variable fields; find them without a model. Skip any
  block with `is_error` on the latest turn. Settle the boundary with `boilerplate_extract` and `tool_compress`.
- **topp_adapt.** Read the provider docs, do not recall them: whether `top_p` is accepted on the models you route to,
  whether it may be sent with `temperature` (inferred: newer models reject both), what extended thinking allows
  (inferred: a narrow band), and what the default is. Never set it where the client set a value, and never in the same
  request as `temp_adapt`. Nothing shows a lower `top_p` shortens output: measure `output_tokens` by group the way
  `budget` does (`budget.out_n` and `budget.out_sum`). The spec's "never below 0.5" can conflict with a provider floor.
  A 400 costs a retry. Anthropic family only (`apply_more` acts on nothing else). Likely a feasibility doc.
- **path_norm.** A shortened path the model copies into an `Edit` or `Read` call fails or hits another file. A session
  prefix needs a legend line that costs tokens, which is a `substring_hoist`. Backslashes are escapes inside JSON
  strings and Windows paths and UNC names are not interchangeable with forward slashes. Restrict v1 to prose or
  informational output and never `tool_use` input, measure on fixtures built from `git ls-files` and common tool
  output, and state the ceiling. A sound result may be "separators and dot segments only".
- **block_merge.** A `tool_use` needs its `tool_result` with the matching id in the next user message (inferred from
  the provider docs; verify), so tool results are never merged with each other. Merging moves `cache_control` markers
  and the prefix. Whether the unit exists at all, adjacent text blocks of one message sharing a long prefix, is a
  measurement. The spec already makes it phase two; end at a feasibility doc and a shadow library.
- **bool_simplify.** Python only, by `ast`; anything else is a no-op. `x and True` is not `x`: it returns `True` for a
  truthy `x` and `x` otherwise, and `x or False` returns `False` for a falsy `x`. The rewrite is exact only in a
  boolean context (`if`, `while`, `assert`, `not`). A call may have side effects. Measure constant boolean sub-expressions
  over this repo's Python with `ast` first; expect near zero. `dead_branch` owns `if False:` and `const_fold` owns
  arithmetic. Settle the analyzer with them, do not write a third.

## 5. Content, privacy and phases

- **No raw transcripts.** Never read session transcripts or harness history to measure a ceiling. Use fixtures and this
  repo's own `git log -p`. Live traffic is measured in `shadow` as counts and sizes only. A cache is in memory,
  bounded and per process; anything on disk needs the owner's privacy sign-off (the open question on prompts on disk).
- **Phases** (spec section 7, with the premise gates above). Phase one: `multiline_collapse`, `path_norm`,
  `bool_simplify`; each starts with the boundary check and may end as "fold into the sibling". Phase one-b:
  `error_template`, `topp_adapt` (the second ends at a feasibility doc and a shadow library until the owner settles
  who owns sampling parameters). Phase two: `block_merge`, which ends at a feasibility doc and wires nothing. All six
  ship off by default and must not change a request in `shadow`.

## 6. Definition of done

- Step-zero doc first, then code. Tests that fail without the change; a mutation check (break the line the assertion
  reads and see the named test go red); kill switches tested (env, header); p95 measured with `layer_kit.timed`.
- Files: `cli/assets/gateway/app/<layer>.py`, `cli/assets/gateway/tests/test_<layer>.py` and
  `docs/infra-savings/2026-12-21-multiline-set-<layer>.md`, which records what it does, why, what it touches, the
  section 1 boundary, the result of each section 4 check, and what is unverified.
- Pytest through heavy-run with `--local --reason "<why>"` (the remote hosts lack pytest), explicit paths chosen by
  blast radius, `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run`, and read the summary line unpiped.
- Your board row, and a Process-deviation row for any lock-step phase you skip. Work only in your own sparse worktree
  off `origin/dev` under `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/`; load the `lean-worktrees` skill;
  never edit the main checkout. Read the board with the Read tool in the same message as your first tool call.
- Open a PR to `dev`. Do not merge your own PR; the owner decides. Remove your worktree once it is contained in
  `origin/dev`. End the last message with `LANE DONE` only when the PR is open (or the boundary doc is on `origin/dev`),
  CI is read back, the board row is updated and nothing is left unreported; otherwise `LANE OPEN: <what is left>`.
