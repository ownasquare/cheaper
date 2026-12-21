# Join-collapse set: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-21 against `origin/dev` `28cccf5`, before the six sub-threads started. Spec
(owner text, verbatim): `docs/infra-savings/2026-12-21-join-set-spec.md`. **observed** means I read it in git or ran the
command this session; **relayed** means a sibling doc or the board says it and I did not re-read the code; **inferred**
means not checked, so verify it in your step zero. A grep that matched nothing is written "my grep did not match".

Read first, they apply to you unchanged: `2026-12-20-net-new-layers-survey.md` (sections 1 to 3 and 5: seam, shared lines,
prefix stability, net accounting, shadow first, never raise, latency, no prompt text stored, definition of done),
`2026-12-21-layers-c-survey.md` (sections 3 to 7), `2026-12-21-list-expand-set-survey.md` (the closest template: sections
2, 3, 4 and 6), `2026-12-21-setnorm-set-lane-rules.md`, `2026-12-21-step-one-traffic-measurement.md`, and the boundary docs
that already landed: `split-set-for-else-simplify.md`, `split-set-method-extract.md`, `split-set-prompt-compress.md`,
`array-trunc-set-sum-trigger.md`, `setnorm-set-set_norm.md`, `list-expand-set-freq-adapt.md`. Read them with
`git show origin/dev:<path>`: a new worktree may be cut from a stale local `dev`.

## 1. What the code shows (observed)

- **Names.** My `git grep -F -l` for `join_collapse`, `static_extract`, `eta_adapt`, `discard_collapse`, `density_sum` and
  `while_else` over all of `origin/dev` (at `6d2e760`) matched nothing (exit 1). Positive control, same command shape:
  `layer_kit` matched `app.py`, `array_trunc.py` and `cache_prefix.py`. At that time 130 linked worktrees existed and my
  grep of their names for `join|static|eta|discard|density|while` did not match (no control on that one).
- `layer_kit.LAYERS` is a multi-line tuple of ten names: `prefetch`, `budget`, `delta`, `cascade`, `hoist`, `decompose`,
  `model_switch`, `tool_subset`, `array_trunc`, `loop_unroll`. Registering a name is not a one-line edit: pinned tests
  break (`test_layer_kit.py:30-31`, `test_features.py:50,53`, `test_layers_endpoint.py:61`, `test_features_api.py:143`,
  relayed from sibling rows) and `features.py` needs a `Feature(...)` row.
- Landed next to your six, in `cli/assets/gateway/app/`: `temp_adapt.py`, `presence_adapt.py`, `set_norm.py`,
  `sum_trigger.py`, `prompt_compress.py`, `loop_unroll.py`, `env_collapse.py`, `except_extract.py`. Landed scripts:
  `scripts/method_extract_core.py`, `method_extract_ceiling.py`, `set_norm_census.py`, `slice_simplify_ceiling.py`,
  `sum_trigger_mutation_check.py`.
- **Sampling fields.** `temp_adapt.py`'s docstring (read) quotes the provider page "Thinking configuration, Sampling
  parameters": at API version 2026-10-21 `temperature` is `None` (a 400 even at the default) on every model; at 2023-06-01
  it is fixed at 1 on Claude 4.7 and later; `temperature` with `top_p` is a 400 on every model. Board rows `freq_adapt`
  and `presence_adapt` (relayed): the Messages request schema has no penalty field (0 of 4,819 lines match `penalt`), so
  their measured ceiling is 0. My grep of `docs/infra-savings` at `d1efbc8` for `eta-cutoff` and `eta_cutoff` did not
  match (control: `top-k` matched 10 files).
- `layer_kit.est_tokens(chars) = int(chars / 3.5) + 1` is the only estimator (relayed). It is a function of length, so a
  "token density" built on it is a constant (pinned by the `set_norm` row: 120 orderings, one value).
- `on_complete(usage)` carries counts only: no text, no `stop_reason` (relayed, five rows). `task_class.py` leaves
  `code_fix` and `code_gen` alone.

## 2. Overlap: the spec's "not specified before" fails for all six (the dispatcher's reading, inferred)

| Your layer | Closest siblings | Verdict (inferred; sibling code is unread unless said) |
|---|---|---|
| 1 `join_collapse` | split-set `split_collapse`, format-set `format_collapse` (in flight), `multiline_collapse`, `dup_line` | **One "repeated call on one receiver" analyzer for about eight layers** (`join`, `split`, `format`, `discard`, `pop`, `add`, `append`, `update`). The first to land owns it; the rest import it. A `.join` over a literal list saves only list syntax. |
| 2 `static_extract` | **`method_extract`: NO-GO boundary doc, PR #43, observed** (this repo's Python: 0 tokens at the three-copy guardrail), `magic_extract`, `substring_hoist` | A `@staticmethod` is a `def` with one decorator: a subset of the group `method_extract` measured. Reuse `method_extract_core.py`; likely a boundary doc with the subset's number. |
| 3 `eta_adapt` | `temp_adapt` (landed, write-gated), `presence_adapt` (landed, inert), `freq_adapt` (boundary doc), `typicalp_adapt`, `topp_adapt`, `topk_anneal` | **One sampling-field writer, not seven.** `temp_adapt` owns it. `eta_cutoff` is not in the provider table `temp_adapt` read; which of the nine routed vendors accept it is unread. |
| 4 `discard_collapse` | `set_norm` (landed: 0 of 62 duplicate literals, observed), `set_add_collapse`, `dict_update_collapse`, `pop_collapse`, `append_collapse` | The receiver-chain analyzer of row 1, applied to `set.discard`. Python only, stdlib `ast`, exact-span edits. |
| 5 `density_sum` | **`sum_trigger`: landed shadow scorer, `tokens / (1 + references)`, observed**; `relevance_decay`, `eviction_predict`, `context_pack`; `prompt_compress` ("never worth it as specified", observed) | "Density-to-reference ratio" is the quantity `sum_trigger` already scores. Fold in as a feature or end as a boundary doc. Phase two by the spec's own text. |
| 6 `while_else_simplify` | **`for_else_simplify`: boundary doc, no code, observed** (a loop's `else` is not a branch; 6 of 11,943 stdlib and site-packages loops; 0.0004% of tokens), `dead_branch`, `partial_eval`, `cf_flatten`, `ternary_flat`, `finally_simplify` | The same finding applies to `while` by construction: re-derive it, reuse their census, write no second constant-condition analyzer. |

**Rule: the earlier spec owns the mechanism.** Build only the slice no earlier layer covers. If nothing is left, your
deliverable is a one-page boundary doc with the evidence, your board row and `LANE DONE`; no code. That is a valid result
(`for_else_simplify`, `method_extract` and `freq_adapt` ended that way). Before step one and before your PR run
`git fetch origin dev`, `git grep -F` your module name and each sibling's, and `git log origin/dev..HEAD --stat`. Read
sibling worktrees only: never edit, commit in or remove one. Never copy from an unmerged branch.

## 3. Collision rules (the earlier surveys' rules, restated for your names)

Layer names equal module names: `join_collapse`, `static_extract`, `eta_adapt`, `discard_collapse`, `density_sum`,
`while_else_simplify`.

| Place | Rule |
|---|---|
| `layer_kit.LAYERS` | Add your own name in a tiny last commit merged onto `origin/dev`, one name per line. On a conflict keep every name. Until then take the mode as an argument and test it directly. The registration commit relaxes the pinned tests. |
| `apply_more` stages | Fixed order for all batches: `rewrite`, `dead_code`, `partial_eval` / `const_fold`, `loop_unroll`, `ast_diff` / `diff_context`, the code-text body stages, `toolsubset`, `prune`, `branch_prune`, `substring_hoist`, `ws_norm`, then `hoist`, `delta`, `budget`, `short_answer`, observers. **Yours:** `join_collapse` and `discard_collapse` sit right after `partial_eval` and `loop_unroll` and share one receiver-call analyzer; `while_else_simplify` imports the constant-condition analyzer of `dead_branch` or `partial_eval`; `static_extract` shares the reference table of `substring_hoist`; `eta_adapt` writes one request parameter in the sampling slot of `temp_adapt` and cannot be a stage for the Anthropic family; `density_sum` is a scorer with no stage. Two threads must not both parse the same blocks: the later one imports the first one's analyzer. Wiring is its own small PR. |
| `features.py` | One `Feature(...)` row in the layer's PR, `wired=False` until something calls it, `proof=` says what is not measured. Owner rule 2026-12-20: every net-new token-saving feature gets an admin on/off control. |
| `app.py` handlers, `_forward` | Not yours (board hard rule 1; decide-path owner `local_10d3b300`). Deliver a `git apply` patch plus a cover note under `docs/infra-savings/`. `eta_adapt` ends here. |
| `tagline.js`, `dashboard.html` | Not edited in v1. Spec section 7 asks for tokens and dollars as distinct categories: log them per layer name, never add them to routing savings. One follow-up owned by the dispatcher renders them once two layers log cleanly. The tagline has a pre-commit gate (board rule 2). |
| `router.py`, `fingerprints_*`, effort code | Never edit. |
| the board | Your own row only; commit that file alone with an explicit path. |

## 4. Premise checks (all inferred until you check them)

- **Everywhere: the exact-match edit hazard and the wire form.** A harness edits a file by exact string match on text the
  model copied from a `tool_result`. The gateway runs no tool loop, so "the original remains in the local cache" (spec
  sections 1.2, 4.2 and 6.2) has no wire form: the model cannot ask for it. Any rewrite of a block the model will edit or
  quote must be shown harmless or stay off it. The output must be a pure function of the block's content or it moves the
  cached prefix (cache reads are 98.2% of input tokens, 76.3% of input spend, relayed from step one). Report net tokens
  and name the estimator. Use `ast` for node positions only, apply exact-span edits, never `ast.unparse`.
- **join_collapse.** The spec leaves "a chain of join calls on the same iterable" undefined: define it, with an example
  each of what is and is not a chain. `", ".join(["a", "b", "c"])` becomes `"a, b, c"` only if every part is a literal,
  which is constant folding (`partial_eval`, `const_fold`), not a collapse. Measure prevalence first with `ast` over this
  repo's Python and `git log -p`, then a larger corpus; expect near zero and say so.
- **static_extract.** Run `scripts/method_extract_ceiling.py` restricted to `@staticmethod` and report the number next to
  its parent's. The three reasons `method_extract` gave still hold: the copies sit where the model quotes them, no
  reference table has landed, and no session key reaches the gateway (0 of 94 ledger rows). Likely a boundary doc.
- **eta_adapt.** Read each routed vendor's docs for `eta_cutoff`; do not recall them. **Direction check (inferred from
  memory of the eta-sampling paper and the Hugging Face parameter, not read this session):** eta sampling truncates tokens
  below a probability threshold, so a LARGER cutoff narrows the sampled set and lowering it widens it. The spec lowers
  the cutoff to narrow it, so its sign may be backwards, and a default near 1e-4 cannot be reduced by 0.05. Settle both
  from the docs before any number moves. Raising or lowering a client-sent value is a behaviour change: never write one
  the client did not send without saying so. Ends as a decision table and a patch if only a compat route accepts it.
- **discard_collapse.** `s.discard(a); s.discard(b); s.discard(c)` to `s -= {a, b, c}` holds only when `s` is a `set` (a
  `frozenset` or a user class differs), the values are hashable, and nothing reads `s` between the calls. Text alone cannot
  prove the type: say what evidence the rewrite requires (a visible `set(...)` or literal in scope) and count how often it
  is present. Measure prevalence first; `set_norm` found 0 of 62 duplicates, so expect little.
- **density_sum.** Define "token density". Per character it is a constant under `est_tokens`; a real tokenizer exists only
  in a script (relayed) and proxies OpenAI. "Reference rate" can be read from one request body, as `sum_trigger` does, so
  no cross-turn tracker is needed. "The existing summarization logic" is not in this repo (`sum_trigger` doc, observed:
  the only trim is provider-native `clear_tool_uses`). Deliverable: a feasibility doc, and a feature added to or a
  boundary note against `sum_trigger`. Wire nothing.
- **while_else_simplify.** In Python the `else` of a `while` runs when the condition turns false and is skipped by
  `break`. `while True` never turns false, so its `else` is dead; `while False` runs only the `else`. Count sites with the
  `for_else_simplify` census method on the stdlib and site-packages before writing code; the same 0.0004% ceiling is
  likely. The 70-token floor is the spec's own; siblings use 40 to 500.

## 5. Content, privacy and phases

- **No raw transcripts.** Never read session transcripts or harness history to measure a ceiling. Use fixtures, this repo's
  `git log -p` and the stdlib. Live traffic is measured in `shadow` as counts and sizes only. A memo or table is in
  memory, bounded and per process; anything on disk needs the owner's privacy sign-off (open since the response-cache
  question).
- **Phases** (spec section 7, with the premise gates above). Wave 1: `join_collapse`, `discard_collapse`,
  `while_else_simplify` (the spec ships these first). Wave 2: `static_extract`, `eta_adapt`. Phase two: `density_sum`, which
  ends at a feasibility doc and a shadow-only library and wires nothing. All six ship off by default and must not change a
  request in `shadow`. All six sessions start now; the waves decide landing order, not start order.

## 6. Definition of done

- Step-zero doc first, then code. Tests that fail without the change; a mutation check (break the line the assertion reads
  and see the named test go red); kill switches tested (env, header); p95 measured with `layer_kit.timed`
  (`LATENCY_BUDGET_MS = 200`).
- Files: `cli/assets/gateway/app/<layer>.py`, `cli/assets/gateway/tests/test_<layer>.py` and
  `docs/infra-savings/2026-12-21-join-set-<layer>.md`: what it does, why, what it touches, the section 2 boundary, the
  result of each section 4 check, and what is unverified.
- Pytest through heavy-run with `--local --reason "<why>"` (the remote hosts lack pytest), explicit paths chosen by blast
  radius, `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run`, summary line read unpiped. Point
  `CHEAPER_FEATURES_FILE` at a nonexistent path. Select by importers of `layer_kit`, `features` and `more_layers`, not by
  `grep LAYERS`.
- Your board row, and a Process-deviation row for any lock-step phase you skip. Work only in your own worktree off
  `origin/dev`; load the `lean-worktrees` skill; never edit the main checkout.
- Open a PR to `dev`; do not merge your own. A boundary doc with no code may go to `origin/dev` directly. End the last
  message with `LANE DONE` only when the PR is open or the doc is on `origin/dev`, CI is read back, the board row is
  updated and nothing is left unreported; otherwise `LANE OPEN: <what is left>`.

## 7. Lock-step status of this dispatching thread

This thread wrote two docs and dispatched six sessions; it wrote no product code. Issue-reporter, backlog-groomer and
sprint-planner ran as this survey. Dev-implementer, reviewer, qa-runner, reviewer-qa, uat-releaser and auditor are **N/A
for the dispatcher** (docs and dispatch only) and **required of each sub-thread**. Sprint-reporter is the board row. Not
verified by this thread: any sibling worktree's contents, any provider doc, and any measured ceiling.

## 8. Addendum: neighbours that were moving while this survey was written

- **Split-collapse set** (`split-set-spec.md`, `-survey.md`; board row 108): `split_collapse`, `typicalp_adapt` and
  `pop_collapse` were not landed when I looked (observed: only its three boundary docs are on `origin/dev`). Their PRs may
  land first; if one does, import its function and shrink your slice.
- **Format-collapse set** and **gen-set** (`format-set-*`, `gen-set-*`, both with specs and surveys on `origin/dev`): the
  next neighbours of your receiver-call analyzer (`format_collapse`, `incr_collapse`, `subscript` collapsing) and of the
  sampling writer (`topk_anneal`, temperature annealing). Read their surveys before step one; I read only their headings.
- **Landing route** (lessons recorded by earlier lanes, relayed): push a branch by its literal name in its own call (not
  `-u`, not `HEAD`); after the first push bring in `origin/dev` with `git merge`, never `git rebase`; the board gate
  re-arms every minute, so put a narrow board Read first in each message and keep each Write under about 30 lines. A
  `gh pr edit` fails on Projects (classic): use `gh api -X PATCH repos/ownasquare/cheaper/pulls/N -F body=@file`.
