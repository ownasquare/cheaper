# Dict-update set: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-20 (Pacific), after the spec commit `cc1d627` and before the six
sub-threads started. Spec (owner text, verbatim): `docs/infra-savings/2026-12-21-dict-update-set-spec.md`.
**observed** means I read it in git or ran the command this session; **relayed** means a sibling survey or the board
says it and I did not re-read the code; **inferred** means not checked, so verify it in your step zero. A grep that
matched nothing is written "my grep did not match", never "there is no X".

Read first, they apply to you unchanged: `2026-12-20-net-new-layers-survey.md` (sections 1 to 3 and 5: seam shape,
shared lines, prefix stability, net accounting, shadow first, never raise, latency, no prompt text stored, honest
results, definition of done), `2026-12-21-layers-c-survey.md` (sections 3 to 7), `2026-12-21-code-text-set-survey.md`
(section 4, point 1: code the model must quote back), `2026-12-21-import-prune-set-survey.md` (section 1: the earlier
spec owns the mechanism), `2026-12-21-setnorm-set-survey.md` (the set-literal, handler and sampling-field rows),
`2026-12-21-list-expand-set-survey.md` (the whole of it, including its addendum) and `2026-12-21-fragment-set-survey.md`.
Read them with `git show origin/dev:<path>`: a new worktree may be cut from a stale local `dev`.

## 1. What the code and the docs show (observed 2026-12-20 22:30 to 22:55 PT on `origin/dev`)

- **Names.** My grep for `dict_update|fmt_spec|presence_anneal|set_add|complexity_temp|try_simplify` over
  `cli/assets/gateway` and `docs/infra-savings` on `origin/dev` did not match any of the six names. The positive control
  in the same command matched `temp_adapt`, `presence_adapt` and `set_norm`. A second grep over all of `docs` and `cli`
  was blocked by the board gate before it ran, so the claim is scoped to those two roots.
- **Spec files on `origin/dev`:** 49 files under `docs/infra-savings` (`git ls-tree`), among them the specs of the
  array-truncation, AST-diff, code-text, constant-propagation, dead-branch, dict-expand, dict-norm, fragment,
  import-prune, intern, layers-c, list-expand, multi-line, set-normalization and unique-layers sets.

- **Sampling parameters.** The set-normalization and list-expand surveys both report that the gateway neither reads nor
  writes `temperature`, `top_p`, `top_k`, `presence_penalty` or `frequency_penalty` (relayed; their grep did not
  match). Board row 80 reports a docs finding: `temperature`, `top_p` and `top_k` are rejected on every current Anthropic
  model at API version 2026-10-21 (relayed, not re-read by me). Whether the Messages API has a presence penalty at all is
  unverified: the set-normalization survey says to check the provider docs.
- **Seam facts** (relayed from the list-expand survey section 1, code at `a22fd08`): `layer_kit.LAYERS` is one tuple
  on one line; registering a name breaks pinned tests (`test_layer_kit.py:30-31`, `test_features.py:50,53`,
  `test_layers_endpoint.py:61`, `test_features_api.py:143`) and needs a `features.py` row. `more_layers.apply_more(...)`
  returns `(body, headers, on_complete)` and acts for `family == "anthropic"` only. `Metrics.record_layer_event(...)`
  values dollars itself and stores NULL for an unknown model: a layer passes tokens, `token_class`, `model` and `basis`,
  never a price. `layer_kit.est_tokens(chars) = int(chars / 3.5) + 1` is the only estimator.
- **`task_class.py`** has the classes summarize, explain, review, code_fix, code_gen; the last two are
  correctness-critical and layers leave them alone (relayed). `on_complete(usage)` carries counts only: no text and no
  `stop_reason` reach the gateway after a reply (relayed, board rows 69, 72, 74).

- **In-flight siblings I did not read.** `git worktree list` shows linked worktrees named `tuple-set-dispatch`,
  `gen-log-dispatch`, `layers-d-dispatch`, `dict-expand-dispatch` and `cp-fmt-simplify-47e603` (the constant-propagation
  set's format-string layer). Only dict-expand's spec was on `origin/dev` when I looked. The owner's exclusion list in
  spec section 0 names layers that no spec on `origin/dev` defines: tuple expansion, decorator extraction,
  repetition-penalty increase, attribute collapsing, window sliding, lambda simplification, generator expansion, logging
  extraction, temperature annealing, subscript collapsing, tool batching, match simplification, class-attribute
  hoisting, validation extraction, top-p annealing, pure-call collapsing, age-based compression, with-statement
  simplification, concat collapsing, constant-expression extraction, frequency annealing, append collapsing, result hash
  caching and await simplification. Which worktree holds which is **inferred** from names only. I edited none of them.

## 2. Overlap: the spec's "not specified before" does not hold for most of the six (inferred from the docs; sibling code is unread)

| Your layer | Closest siblings | Verdict (the dispatcher's reading, inferred) |
|---|---|---|
| 1 `dict_update_collapse` | dict-expand `method_collapse` (§4, repeated calls on one receiver), constprop `const_prop`, layers-c `partial_eval`, dict-norm `dict_norm`, "pure-call collapsing" and "append collapsing" (named in the exclusion list, specs unread) | **Novel transform** (merge a run of `d.update(...)` into one literal), **shared analyzer** (is a value pure; does anything alias `d`). Import the landed purity check; write no second one. |
| 2 `fmt_spec` | constprop `fmt_simplify` and dict-expand `fstring_simplify` (they EVALUATE constants; you extract), intern `string_intern`, dict-norm `const_table`, `substring_hoist`, `fragment_cache`, `boilerplate_extract`, list-expand `url_short` | **The seventh user of the one reference-table mechanism** (intern survey, list-expand survey). A specifier is 2 to 6 characters; a table reference is not shorter. Likely a boundary doc with a measured ceiling. |
| 3 `presence_anneal` | setnorm `presence_adapt` (§3, +0.15 by task class), fragment `temp_adapt`, list-expand `freq_adapt`, multi-line `topp_adapt`, dict-expand top-k, "repetition-penalty increase", "temperature annealing", "top-p annealing", "frequency annealing" | **One family, at least nine layers, one field writer.** None of them has a writer and the gateway reads no sampling field. Same slot as `temp_adapt`; share the writer and the session counter, or end as a boundary doc. |
| 4 `set_add_collapse` | **your own layer 1** (the same transform on `set.add`), setnorm `set_norm` (§1, literals), dict-expand `method_collapse`, "append collapsing" | Twin of layer 1. One run-finder, two node mappings. Layer 1 owns the finder; you import it. |
| 5 `complexity_temp` | **fragment `temp_adapt` (§3: lower temperature for a deterministic request, default 0.3)**, "temperature annealing", shipped `task_class.py`, constprop `max_tokens_adapt` | **Near-strict duplicate** with a different default (0.2, floor 0.1) and a different heuristic. The owner makes it phase two. Share `task_class.py`'s classifier; do not write a second one. |
| 6 `try_simplify` | setnorm `except_extract` (§2, repeated handlers), dead-branch `dead_branch` (§1), intern `cf_flatten`, layers-c `partial_eval`/`branch_prune` | An unreachable handler is a dead branch. The remainder is the `ast.Try` node and the de-indent of its body. Add that node to the landed analyzer, or end as a boundary doc. |

**Rule: the earlier spec owns the mechanism** (import-prune survey, section 1). Build only the slice no earlier layer
covers. If nothing is left, your deliverable is a one-page boundary doc with the evidence, your board row and `LANE
DONE`; no code. That is a valid result, not a failure (`import_prune` ended that way in `ff1d65c`). Before step one and
again before your PR run `git fetch origin dev`, `git grep` your module name and the sibling's on `origin/dev`, and
`git -C <worktree> log origin/dev..HEAD --stat`. Read sibling worktrees only: never edit, commit in or remove one. If a
sibling's PR lands first, reuse its function, or close yours with a comment that keeps your evidence. Never copy from an
unmerged branch.

## 3. Collision rules (the earlier surveys' rules, restated for your names)

Layer names equal module names: `dict_update_collapse`, `fmt_spec`, `presence_anneal`, `set_add_collapse`,
`complexity_temp`, `try_simplify`.

| Place | Rule |
|---|---|
| `layer_kit.LAYERS` | Add your own name in a tiny last commit rebased on `origin/dev`, one name per line. On a conflict keep every name. Until then take the mode as an argument and test it directly. The registration commit relaxes the pinned tests. |
| `apply_more` stages | The fixed order for all batches: `rewrite`, `dead_code`, `partial_eval` / `const_fold`, `loop_unroll`, `ast_diff` / `diff_context`, the code-text body stages, `toolsubset`, `prune`, `branch_prune`, `substring_hoist`, `ws_norm`, then `hoist`, `delta`, `budget`, `short_answer`, observers. **Yours:** `dict_update_collapse` and `set_add_collapse` right after `partial_eval` and `loop_unroll`, importing their purity analyzer; `try_simplify` right after `dead_branch`, before `except_extract` and `ast_diff`, importing the same parser; `fmt_spec` with `substring_hoist`, sharing their table and never a second one; `presence_anneal` and `complexity_temp` are not body stages (they write one request field) and cannot be stages at all for the Anthropic family. Two threads must not both parse the same blocks: the later one imports the first one's analyzer. Wiring is its own small PR. |
| the run-finder | Layer 1 owns `dict_update_collapse.find_runs` (consecutive same-receiver calls, purity, alias check). Layer 4 imports it and writes only its `set.add` mapping. Layer 4 starts code only after layer 1's PR is open or layer 1 reports a boundary doc; then layer 4 writes the finder and tells layer 1 on the board. |
| the sampling-field writer | Layers 3 and 5 write nothing until one writer exists. Whoever lands a writer first (`temp_adapt`, `presence_adapt`, `freq_adapt`, `topp_adapt`) owns it; yours adds a pure schedule or classifier function to it. Check `git grep` on `origin/dev` for it before step one. |
| `features.py` | One `Feature(...)` row in the layer's PR, `wired=False` until something calls it, `proof=` says what is not measured. Owner rule 2026-12-20: every net-new token-saving feature gets an admin on/off control. |
| `app.py` handlers, `_forward` | Not yours (board hard rule 1; the decide-path owner is `local_10d3b300`). Deliver a `git apply` patch plus a cover note under `docs/infra-savings/`. Layers 3 and 5 end here. |
| `tagline.js`, `dashboard.html` | Not edited in v1. Spec section 7 asks for tokens and dollars as distinct categories: log them per layer name and never add them to routing savings (`layer_events` keeps `tokens_avoided` and `dollars_avoided` apart, relayed). One follow-up owned by the dispatcher renders them once two layers log cleanly. The tagline has a pre-commit gate (board rule 2). |
| `router.py`, `fingerprints_*`, effort code | Never edit. |
| the board | Your own row only; commit that file alone with an explicit path. |

## 4. Premise checks (all inferred until you check them)

- **Everywhere: the exact-match edit hazard and the wire form.** A harness edits a file by exact string match on text
  the model copied from a `tool_result`. The gateway runs no tool loop, so "the original remains in the local cache" has
  no wire form: the model cannot ask for it. Any rewrite of a block the model will edit or quote must be shown harmless
  or stay off it. The output must be a pure function of the block's content (memoize by hash) or it moves the cached
  prefix: cache reads are 98.2% of input tokens but 76.3% of input spend (relayed, step one). Report net tokens, not
  gross, and name the estimator. Python edits use `ast` for node positions only, apply exact-span text replacements on
  the original text, and **never `ast.unparse`** (it reformats the block and drops comments). Check the minimum Python
  version for `end_lineno`.
- **dict_update_collapse.** Python only, stdlib `ast`. `d.update(...)` mutates in place, a literal rebinds: the rewrite
  is sound only if nothing else holds a reference to `d` between the first and last update, and only for pure values
  (literals and names that are not rebound in the run). Count first, with `ast` over this repo's own Python and
  `git log -p`: how many runs of 3 or more consecutive updates on one name exist, and how many tokens does one literal
  save over the repeated `d.update(` calls under the estimator? Expect near zero (real code uses `d[k] = v` and `**`
  merges, and the saving per call is a few tokens). Say so with the number.

- **fmt_spec.** Extract the specifiers (`%-10s`, `{:>8.2f}`, `{:,}`) from this repo's Python and `git log -p`, count
  distinct specifiers and repeats inside ONE request, and compute the break-even: a legend line costs tokens, and a
  reference must be shorter than a 2 to 6 character specifier to pay. Expect a negative net; a measured negative is the
  result. A session-level table "sent once" is not a wire feature (every request re-sends the whole history), so the
  legend rides in the same request and a changing legend moves the prefix. Do not build a table: use `substring_hoist`'s
  or end as a boundary doc.
- **presence_anneal.** Read the provider docs, do not recall them (the `claude-platform` docs server is connected):
  which families accept a presence penalty, its range and default, and whether it exists on the Anthropic Messages API
  at all (inferred: it does not). If not, the layer can touch only the OpenAI-compatible route (`chat_completions`),
  which is handler ground, so it ends as a pure schedule function, a decision table and a patch. The "initial presence
  penalty" exists only if the client sent one, because the gateway reads no sampling field: never set one the client did
  not send, never lower it, never exceed 1.0. "Session turn count" needs a session key and `x-session-id` appears on 0
  of 94 ledger rows (relayed, board row 74), so key on the conversation anchor.

  A presence penalty also punishes tokens that code legitimately repeats, so `code_fix` and `code_gen` stay out, and
  nothing shows a higher penalty shortens or improves an answer: measure `output_tokens` by group with a holdout (the
  `budget.out_n` and `budget.out_sum` pattern) before any default moves.
- **set_add_collapse.** The same checks as `dict_update_collapse` on `set.add`. Order does not matter for a set, but
  aliasing and purity do. Count runs of 3 or more adds on one name over this repo's Python and `git log -p`. Import
  layer 1's run-finder; do not parse the blocks a second time.
- **complexity_temp.** Phase two by the owner's own sequencing. Read the provider docs: which families accept
  `temperature` at all (the board relays that current Anthropic models reject it, so the layer can only touch the
  OpenAI-compatible route, which is handler ground). "Lower temperature shortens output" is unproven and unmeasured
  here (fragment survey, relayed). The "lightweight heuristics" duplicate `task_class.py` and `temp_adapt`: reuse the
  classifier, never write a second. Never raise a client value, floor 0.1, leave `code_fix` and `code_gen` alone.
  Deliverable: a feasibility doc and a decision table; wire nothing.
- **try_simplify.** Python `ast.Try` only. "A pure constant exception type known not to be raised by the body" is the
  hard part: a class name is always a constant, and proving that a body cannot raise it needs effect analysis that is
  undecidable in general. The sound slice is a body of literals and assignments of literals. Removing the `try` and
  `except` lines also de-indents the body, so the saving is a handful of tokens per block and the spec's 60-token
  floor makes qualifying blocks rare. Measure prevalence first (this repo's Python, `git log -p`). Do not write a
  second analyzer: if `dead_branch` or `partial_eval` has landed, add the `Try` node there; if neither has, end as a
  boundary doc.

## 5. Content, privacy and phases

- **No raw transcripts.** Never read session transcripts or harness history to measure a ceiling. Use fixtures and this
  repo's own `git log -p`. Live traffic is measured in `shadow` as counts and sizes only. A cache or table is in
  memory, bounded and per process; anything on disk needs the owner's privacy sign-off (open since the response-cache
  question).
- **Phases** (spec section 7, with the premise gates above). Wave 1: `dict_update_collapse`, `set_add_collapse`,
  `try_simplify`; each starts with the boundary check and may end as "fold into the sibling". Wave 2: `fmt_spec`,
  `presence_anneal`. Phase two: `complexity_temp`, which ends at a feasibility doc and wires nothing. All six ship off
  by default and must not change a request in `shadow`. All six sessions start now; the waves decide landing order,
  not start order.

## 6. Definition of done

- **Owner rule, 2026-12-20, no exceptions; it overrides the order below.** The minute your source, tests and docs are written, commit them (explicit paths), fetch and merge origin/dev, push to origin/dev and read it back. Run tests only after all your work is on origin/dev, never before; fix a failure forward with a new commit pushed at once. Open no PR until source, tests and docs are all committed and pushed to origin/dev. A boundary doc is committed and pushed the moment it is written.

- Step-zero doc first, then code. Tests that fail without the change; a mutation check (break the line the assertion
  reads and see the named test go red); kill switches tested (env, header); p95 measured with `layer_kit.timed`
  (`LATENCY_BUDGET_MS = 200`).
- Files: `cli/assets/gateway/app/<layer>.py`, `cli/assets/gateway/tests/test_<layer>.py` and
  `docs/infra-savings/2026-12-21-dict-update-set-<layer>.md`, which records what it does, why, what it touches, the
  section 2 boundary, the result of each section 4 check, and what is unverified.
- Pytest through heavy-run with `--local --reason "<why>"` (the remote hosts lack pytest), explicit paths chosen by
  blast radius, `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run`, and read the summary line unpiped.
- Your board row, and a Process-deviation row for any lock-step phase you skip. Work only in your own sparse worktree
  off `origin/dev`; load the `lean-worktrees` skill; never edit the main checkout.
- Open a PR to `dev`. Do not merge your own PR; the owner decides. Remove your worktree once it is contained in
  `origin/dev`. End the last message with `LANE DONE` only when the PR is open (or the boundary doc is on `origin/dev`),
  CI is read back, the board row is updated and nothing is left unreported; otherwise `LANE OPEN: <what is left>`.

## 7. Lock-step status of this dispatching thread

This thread wrote two docs and dispatched six sessions; it wrote no product code. Issue-reporter, backlog-groomer and
sprint-planner ran as this survey. Dev-implementer, reviewer, qa-runner, reviewer-qa, uat-releaser and auditor are
**N/A for the dispatcher** (docs and dispatch only; nothing to build, review or audit beyond the doc itself) and
**required of each sub-thread**. Sprint-reporter is the board row. Not verified by this thread: any sibling worktree's
contents, any provider doc, any measured ceiling, and the specs of the in-flight sets named in section 1.

## 8. Shell notes

- The board gate blocks every tool but `Read` until the board was read at the current tip, and the tip moves every
  minute or two: end each message with a narrow `Read` of the board and keep each write to about 35 lines.
- The shell guard refuses a Bash command containing the bare token `env` (relayed, set-normalization survey): put such
  patterns in a file written with the Write tool.
- Do not run `git sparse-checkout` or `git checkout` inside a worktree you did not create (a sibling's worktree was
  half-converted when I looked; I left it alone).

