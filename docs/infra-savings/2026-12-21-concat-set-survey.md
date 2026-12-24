# Concat set: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-20 (Pacific). Code and name checks run on `origin/dev` `0f8337d`, sibling
docs read at `e51604b`, before the six sub-threads started. Spec (owner text, verbatim):
`docs/infra-savings/2026-12-21-concat-set-spec.md`. **observed** means I read it in git or ran the command this session;
**relayed** means a sibling survey or the board says it and I did not re-read the code; **inferred** means not checked,
so verify it in your step zero. A grep that matched nothing is written "my grep did not match", never "there is no X".

Read first, they apply to you unchanged: `2026-12-20-net-new-layers-survey.md` (sections 1 to 3 and 5: seam shape,
shared lines, prefix stability, net accounting, shadow first, never raise, latency, no prompt text stored, honest
results), `2026-12-21-layers-c-survey.md` (sections 3 to 7), `2026-12-21-code-text-set-survey.md` (section 4, point 1:
code the model must quote back), `2026-12-21-import-prune-set-survey.md` (section 1: the earlier spec owns the
mechanism) and `2026-12-21-import-prune-set-result-fingerprint.md` (a boundary doc: read it before `result_hash`),
`2026-12-21-constprop-set-survey.md`, `2026-12-21-list-expand-set-survey.md`, `2026-12-21-setnorm-set-survey.md`,
`2026-12-21-dict-norm-set-survey.md`, `2026-12-21-dict-update-set-survey.md` (sections 2 and 3) and
`2026-12-21-step-one-traffic-measurement.md`. Read them with `git show origin/dev:<path>`: a new worktree may be cut
from a stale local `dev`.

## 1. What the code and the docs show

- **observed** `layer_kit.py:43`: `LAYERS = ("prefetch", "budget", "delta", "cascade", "hoist", "decompose")` on one
  line; any other name is `off`. `more_layers.py:103`: `def apply_more(body, headers, *, req_headers, session, model,
  ...)`. Registering a name is not a one-line edit: pinned tests break (`test_layer_kit.py:30-31`,
  `test_features.py:50,53`, `test_layers_endpoint.py:61`, `test_features_api.py:143`, relayed from sibling rows) and
  `features.py` needs a `Feature(...)` row.
- **relayed** `apply_more` returns `(body, headers, on_complete)`, acts for `family == "anthropic"` only and isolates
  each stage's fault. `Metrics.record_layer_event(...)` (`metrics.py:744`) values dollars itself on the served model's
  rate and stores NULL for an unknown model: a layer passes tokens, `token_class`, `model` and `basis`, never a price.
  `layer_kit.est_tokens(chars) = int(chars / 3.5) + 1` is the only estimator; there is no tokenizer in the tree.
  `on_complete(usage)` carries counts only, so no reply text and no `stop_reason` reach the gateway.
- **observed** No sampling parameter is read or written by the gateway: my grep for
  `frequency_penalty|presence_penalty|top_p|temperature` (case-insensitive) over `app.py`, `more_layers.py`,
  `layer_kit.py` and `layers.py` did not match (positive control on the same files: `LAYERS` matched 4 times).
  **relayed** board row 79: `temperature`, `top_p` and `top_k` are rejected on every current Anthropic model at API
  version 2026-10-21. Whether the Messages API has a frequency penalty at all is **inferred** to be no; read the
  provider docs, do not recall them.
- **observed** None of `concat_collapse`, `const_expr`, `freq_anneal`, `append_collapse`, `result_hash`,
  `await_simplify` matches anywhere under `docs` or `cli` on `origin/dev` (control in the same session: a grep for
  `result_fingerprint|const_fold` matched files in `docs`). No remote branch name contains them. `git worktree list`
  shows `cp-const-prop-66889d`, `ip-const-fold-88f52d`, `layer-const-table-b1ff42` (0 commits ahead of `origin/dev`, a
  clean tree: both of my commands printed nothing) and `layer-tool-result-reuse-6d8d19`. I read none of their files.
- **observed** Language facts for `await_simplify`, run with Python 3.11.0 and node on this Mac: `await 5` inside an
  `async def` raises `TypeError: object int can't be used in 'await' expression`; in JavaScript `await 5` evaluates to
  `5`. So a pure-constant `await` cannot occur in Python that runs. CI pins Python 3.11 (`ci.yml:50`), so `end_lineno`
  is available. No tree-sitter is in the tree (relayed, AST-set survey), so JavaScript and TypeScript are out of reach
  for a parser-based layer.
- **relayed** The gateway runs no tool loop: a grep for `subprocess|create_subprocess` over `app/` matched nothing
  (result_fingerprint doc, with a positive control there). No session-end signal exists, and 0 of 94 ledger rows carry an
  `x-session-id` (board row 74). A session key for a table or a turn counter has to come from the `session` argument of
  `apply_more`: read how it is derived before you rely on it.
- **relayed** `layers.py` header: a layer that rewrites earlier messages is unsafe on the models this product routes to,
  because the preserved-thinking prefix check fails when an earlier message changes after a thinking block was
  produced. A body rewrite must be a pure function of its own block and apply the same way on every request from the
  turn the block first appears.

## 2. Overlap: the spec's "not specified before" does not hold for five of the six (inferred from the docs; sibling code is unread)

| Your layer | Closest siblings | Verdict (the dispatcher's reading, inferred) |
|---|---|---|
| 1 `concat_collapse` | constprop `fmt_simplify` (its survey section 4: "literal concatenation with literal arguments"), import-prune `const_fold` ("simple arithmetic or string expressions"), layers-c `partial_eval`, dict-expand `fstring_simplify`, intern `string_intern` | **Strict duplicate for literals.** `"a" + "b" + "c"` folds to `"abc"` in the evaluator those layers already own. A chain with a non-literal part cannot become a literal, and `"".join([a, b, c])` is not shorter than `a + b + c`. Likely a boundary doc with a measured ceiling. |
| 2 `const_expr` | **dict-norm `const_table`** (its spec section 2 is this section nearly word for word: "more than three times", "a session-level table that is sent once"; worktree `layer-const-table-b1ff42`), fragment `fragment_cache` and `boilerplate_extract`, `substring_hoist`, intern `string_intern`, constprop `const_prop` | **Same mechanism as `const_table`, one more user of the one reference-table family.** "Sent once" is not a wire feature: every request re-sends the whole history, so a legend must be on the wire in the same request and its tokens count against the saving. Yours is only the pure-expression selector; use their table or end as a boundary doc. |
| 3 `freq_anneal` | list-expand `freq_adapt`, setnorm `presence_adapt`, dict-update `presence_anneal` and `complexity_temp`, fragment `temp_adapt`, multi-line `topp_adapt`, constprop `max_tokens_adapt`; "temperature annealing", "top-p annealing" and "repetition-penalty increase" are named in the owner's lists | **One family, at least nine layers, one field writer, and no writer exists.** The gateway reads no sampling field (section 1). Share the writer and the session counter, or end at a pure schedule function, a decision table and a patch for the handler owner. |

| 4 `append_collapse` | **dict-update `dict_update_collapse`** (it owns `find_runs`: consecutive same-receiver calls, purity, alias check) and its twin `set_add_collapse`, dict-expand `method_collapse`, setnorm `set_norm`, list-expand `list_expand`, fragment `loop_unroll`, layers-c `partial_eval` | **The third twin of one run-finder.** The dict-update survey makes layer 1 the owner and says the twin imports it. Yours is the `list.append` node mapping. A different receiver type is not a different mechanism. Not a strict duplicate: say which of the three has landed. |
| 5 `result_hash` | `2026-12-21-import-prune-set-result-fingerprint.md` (boundary doc, no code, "fold into the response cache"), `tool_result_cache` (`layer-tool-result-reuse-6d8d19`), `session_tool_share`, `elide`, `request_collapse`, the response-cache port (board row 55), fragment `fragment_cache` (it owns the in-process content-hash memo) | **Strict duplicate, and the wire form fails (inferred).** A hash reference that "the local assembler expands before the provider call" means the provider receives the full text, so no billed token is saved: the gateway is the assembler, and the model cannot fetch what it cannot see (board row 56: no hash reference on the wire; relayed). The spec makes it phase two itself. |
| 6 `await_simplify` | `partial_eval` and `const_fold` (constant evaluation), `dead_code`, fragment `loop_unroll` (it skips bodies containing `await`, fragment survey), `type_strip` | **Empty in Python by language semantics (observed, section 1):** `await 5` raises, so no working code holds a constant await. In JavaScript `await 5` is `5` after one microtask turn, but no JS parser is in the tree. Likely a measured N/A doc. |

**Rule: the earlier spec owns the mechanism** (import-prune survey, section 1). Build only the slice no earlier layer
covers. If nothing is left, your deliverable is a one-page boundary doc with the evidence, your board row and `LANE
DONE`; no code. That is a valid result, not a failure (`import_prune` and `result_fingerprint` ended that way). Before
step one and again before your PR run `git fetch origin dev`, `git grep` your module name and the sibling's on
`origin/dev`, and `git -C <worktree> log origin/dev..HEAD --stat` on each sibling worktree. Read sibling worktrees only:
never edit, commit in or remove one. If a sibling's PR lands first, reuse its function, or close yours with a comment
that keeps your evidence. Never copy from an unmerged branch.

## 3. Collision rules (the earlier surveys' rules, restated for your names)

Layer names equal module names: `concat_collapse`, `const_expr`, `freq_anneal`, `append_collapse`, `result_hash`,
`await_simplify`. Kill switches: `CHEAPER_LAYER_<NAME>`, `CHEAPER_LAYERS_DISABLE=1`, header `x-cheaper-layers-off`.

| Place | Rule |
|---|---|
| `layer_kit.LAYERS` | One name per line, in a tiny last commit rebased on `origin/dev`; on a conflict keep every name. A bare append breaks pinned tests (`test_layer_kit.py:30-31`, `test_features.py:50,53`, `test_layers_endpoint.py:61`, `test_features_api.py:143`); make them registry-derived in the same commit. A blast radius from `grep LAYERS` is not enough: select by importers of `layer_kit`, `features` and `more_layers` (relayed: 17 files). Until then take the mode as an argument and test it directly. |
| `apply_more` stages | The fixed order for all batches: `rewrite`, `dead_code`, `partial_eval` / `const_fold`, `loop_unroll`, `ast_diff` / `diff_context`, the code-text body stages, `toolsubset`, `prune`, `branch_prune`, `substring_hoist`, `ws_norm`, then `hoist`, `delta`, `budget`, `short_answer`, observers. **Yours:** `concat_collapse` and `await_simplify` right after `partial_eval` / `const_fold`, importing their evaluator; `append_collapse` right after `loop_unroll`, next to `dict_update_collapse` and `set_add_collapse`, importing the landed `find_runs`; `const_expr` with `substring_hoist`, sharing its table and never a second one; `freq_anneal` sets one request parameter and cannot be a stage at all for the Anthropic family; `result_hash` skips nothing and rewrites no body in v1, so it is a library plus a handler seam. Two threads must not both parse the same blocks: the later one imports the first one's analyzer. Wiring is its own small PR. |
| Python edits | Use `ast` for node positions only and apply edits as exact-span text replacements on the original text. **Never `ast.unparse`**: it reformats the block, drops comments and moves every token. Python 3.11 is pinned in CI, so `end_lineno` exists. Layers 1, 4 and 6 need the same 30-line span editor: whoever lands one first owns it, and the others copy 30 lines rather than wait. |
| the sampling-field writer | None exists. `freq_anneal` writes nothing until one writer does; whoever lands a writer first (`temp_adapt`, `presence_adapt`, `freq_adapt`, `topp_adapt`, `presence_anneal`) owns it, and yours adds a pure schedule function to it. `git grep` `origin/dev` for it before step one. |
| `features.py` | One `Feature(...)` row each, `wired=False` until something calls it; `proof=` says what is not measured. Owner rule 2026-12-20: every net-new token-saving feature gets an admin on/off control. |
| `app.py` handlers, `_forward` | Not yours (board hard rule 1; the decide-path owner is `local_10d3b300`). Deliver a `git apply` patch plus a cover note under `docs/infra-savings/`. `freq_anneal` and `result_hash` end here. |
| `tagline.js`, `dashboard.html` | Not edited in v1. Spec section 7 asks for tokens and dollars as distinct categories: log them per layer name and never add them to routing savings (`layer_events` keeps `tokens_avoided` and `dollars_avoided` apart, relayed). One follow-up owned by the dispatcher renders them once two layers log cleanly. The tagline has a pre-commit gate (board rule 2). |
| `router.py`, `fingerprints_*`, effort code | Never edit. |
| a full-fidelity marker | The spec says "marked as needing the original form". No marker exists. Propose `x-cheaper-literal` only if no sibling has, and say so in your doc; `_fwd_headers` strips `x-cheaper-*`, so read it from `req_headers` (relayed). |
| the board | Your own row only; commit that file alone with an explicit path. |

## 4. Premise checks (all inferred until you check them)

- **Everywhere: the exact-match edit hazard and the wire form.** A harness edits a file by exact string match on text
  the model copied from a `tool_result`. The gateway runs no tool loop, so "the original remains in the local cache"
  (spec 1.2, 2.2, 4.2, 6.2) has no wire form: the model cannot ask for it. Any rewrite of a block the model may later
  edit or quote must be shown harmless or stay off it; read-tool output carries line-number prefixes, so a removed line
  shifts every number below it. The output must be a pure function of the block's content (memoize by hash, in memory,
  bounded) or it moves the cached prefix: cache reads are 98.2% of input tokens and 76.3% of input spend (relayed, step
  one). Report net tokens, never gross, and name the estimator (`est_tokens`, "deliberately high").
- **concat_collapse.** Python only, by stdlib `ast`; anything else is a no-op. Fold `"a" + "b" + "c"` only when every
  operand is a string constant and the result is shorter by the estimator; leave any chain with a name, call or
  attribute, because a join is not shorter than the chain it replaces. Count first, with `ast` over this repo's own
  Python and `git log -p`: how many `BinOp(Add)` chains of three or more string constants exist, and what do they save?
  Implicit concatenation (`"a" "b"`) is already one node. Expect near zero, and say so. A long string split over lines
  is how people write it: say what a fold does to line-numbered read output.
- **const_expr.** Read the dict-norm survey's `const_table` rows and the landed table before anything. "More than three
  times in a session" is not countable as written: the client re-sends the whole history on every request, so an
  expression in the history reappears in every request. Count distinct occurrences inside ONE request's text, or you
  will count each one once per turn. Break-even: with `n` occurrences of an expression of `t` tokens and a label of `l`
  tokens, the saving is `n*(t-l)` minus the legend line, and a model that copies a label into code it writes breaks the
  code. Measure the share of tokens in repeated pure expressions over this repo's Python first. Likely a boundary doc.

- **freq_anneal.** Read the provider docs: which families accept `frequency_penalty`, its range and default, and
  whether the Anthropic Messages API has it at all (inferred: no). If not, the layer can touch only the OpenAI-compatible
  route, which is handler ground, so it ends as a library, a decision table and a patch. The turn count is a pure
  function of the request (user turns in `messages`), so no session state is needed; say how you take it. A penalty that
  rises 0.03 a turn is a drift unrelated to measured repetition, and it punishes tokens that code and structured output
  legitimately repeat, so `code_fix` and `code_gen` stay out. It does not by itself shorten an answer: show with a
  holdout (the `budget.out_n` and `budget.out_sum` pattern) that output tokens fall before any default moves. Never lower
  a client's value, never set one the client did not send without saying so, never exceed the spec's 1.0 or the
  family's own range, whichever is lower. "The original penalty remains available for retry": no retry loop exists in the
  gateway (inferred).

- **append_collapse.** Python only, by `ast`. Read the dict-update survey first and import the landed `find_runs`. The
  rewrite of `xs.append(a); xs.append(b); xs.append(c)` into one list is sound only when the statements are adjacent in
  one block, the receiver is one plain name, the values are pure (literals, or names not rebound in the run), nothing
  reads or aliases `xs` between them, and `xs` was bound to a fresh `[]` just before; otherwise it is `extend`, which saves
  little. Count first over this repo's Python and `git log -p`: straight-line append runs of three or more with pure
  values. Real code appends inside loops, so expect near zero, and say so.
- **result_hash.** Phase two by the spec's own sequencing. Read the `result_fingerprint` boundary doc and, if it has
  landed, `tool_result_cache` first. A hash reference expanded before the provider call saves no billed token (section 2).
  The only form the model can follow is a later byte-identical `tool_result` inside the SAME request pointing at the
  earlier one, which `session_tool_share`, `tool_result_cache` and `fragment_cache` already own: one memo, not a fourth.
  A hash is memoization of a pure function and saves CPU, not tokens. Keep the spec's 100-token floor. Deliverable: a
  boundary doc, a count of repeated tool results inside one request on fixtures, and a shadow-only library if anything is
  left; wire nothing.
- **await_simplify.** Section 1 holds the language facts (observed). An `await` yields to the event loop, so replacing
  one with a value changes scheduling even where it is legal. Count first: `ast.Await` nodes whose `value` is an
  `ast.Constant`, over this repo's Python, `git log -p` and fixtures; the expected count is 0. The spec's under-30-token
  skip makes the saving per site small by construction. A JavaScript count may be taken by pattern as a measurement only;
  no JS rewrite without a parser. Deliverable: a measured N/A doc, unless the count is not zero.

## 5. Content, privacy and phases

- **No raw transcripts.** Never read session transcripts or harness history to measure a ceiling. Use fixtures, this
  repo's own sources and `git log -p`. Live traffic is measured in `shadow` as counts and sizes only. A cache or table is
  in memory, bounded and per process; anything on disk needs the owner's privacy sign-off.
- **Phases** (spec section 7, with the premise gates above). **Wave 1:** `concat_collapse`, `append_collapse`,
  `await_simplify`; each starts with the section 2 boundary check and a measurement, and may end as "fold into the
  sibling" or a measured N/A. **Wave 2:** `const_expr`, `freq_anneal`. **Phase two:** `result_hash`, which ends at a
  feasibility doc and a shadow-only library and wires nothing. All six start now; the waves order what may land and be
  wired first, not when a thread begins. All six ship off by default and `shadow` never changes a request.
- **Owner decisions pending:** (1) the spec says originals stay "in the local cache": v1 keeps nothing on disk, and the
  model cannot fetch them anyway; (2) whether any sampling-field write is acceptable at all, given the provider-side
  rejection of `temperature`, `top_p` and `top_k`; (3) whether `concat_collapse` and `await_simplify` may end as boundary
  docs now rather than after a measurement.

## 6. Definition of done

- Step-zero doc first, then code. Tests that fail without the change; a mutation check (break the line the assertion
  reads and see the named test go red); kill switches tested (env, header); p95 measured with `layer_kit.timed`.
- Files: `cli/assets/gateway/app/<layer>.py`, `cli/assets/gateway/tests/test_<layer>.py` and
  `docs/infra-savings/2026-12-21-concat-set-<layer>.md` (what it does, why, what it touches, the section 2 boundary,
  each section 4 check's result, what is unverified).
- Pytest through heavy-run with `--local --reason "<why>"` (the remote hosts lack pytest), explicit paths chosen by
  blast radius, `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run`, and read the summary line unpiped. A local
  run can queue for tens of minutes: fold the tests and the mutation check into one scratch driver.
- Your board row, and a Process-deviation row for any lock-step phase you skip. Work only in your own sparse worktree
  off `origin/dev`, named for your layer (`concat-<layer>`): test that the path and the branch are free before
  `git worktree add`, and never pipe it through `tail`. Load the `lean-worktrees` skill; never edit the main checkout.
- Open a PR to `dev`. Do not merge your own PR. After your first push bring in `origin/dev` with a merge, never a
  rebase. Remove your worktree once it is contained in `origin/dev`. End the last message with `LANE DONE` only when the
  PR is open (or the boundary doc is on `origin/dev`), CI is read back, the board row is updated and nothing is left
  unreported; otherwise `LANE OPEN: <what is left>`.

## 7. Addendum: what landed on `origin/dev` while this was written (observed on the merge `0416413`)

Sections 1 to 6 were checked before this merge. Where they say "none has landed", this section governs.

- `layer_kit.LAYERS` is now ten names, one per line (`model_switch`, `tool_subset`, `array_trunc` and `loop_unroll` were
  added in that style), and `features.py` holds 14 `Feature(` rows. Add your name on its own line.
- **Sampling.** `presence_adapt.py` and `temp_adapt.py` landed. Both are planners that never write their field unless
  the caller passes `allow_write=True`, and nothing does. `presence_adapt` exposes `plan_presence`, `apply_presence`,
  `pre_forward`, `post_usage`, a holdout arm (`arm_for`), `compare` and `harm_upper`; `temp_adapt.py` quotes the provider
  docs on why `temperature` is rejected. So the writer is a gated planner, not an absent one. `freq_anneal` reads both and
  adds only its schedule and its field name; it writes no second holdout or comparison. Three more sampling specs landed
  as docs (format set: top-k annealing; gen set: temperature annealing; split set: typical-p reduction), so the family is
  now a dozen layers.

- **Python span editing.** `loop_unroll.py`, `set_norm.py` and `env_collapse.py` landed and each uses `ast` for positions
  only, with exact-span replacements and no `ast.unparse` (`env_collapse.py:10`, `set_norm.py:26`, `loop_unroll.py:8`).
  Read their offset helpers (`_off` in `set_norm.py`, `off` in `env_collapse.py`) before you write one.
- **Not landed (my grep for the names did not match; the module listing agrees):** `partial_eval`, `const_fold`,
  `dict_update_collapse` and its `find_runs`, `set_add_collapse`, `fragment_cache`, `const_table`, `substring_hoist`,
  `string_intern`, `tool_result_cache`, `session_tool_share`. The docs-only sets that landed since (format, gen, split)
  add increment collapsing and pop collapsing beside `append_collapse`, and generator expansion and subscript collapsing
  beside the evaluator family. Re-run the boundary check before step one and again before your PR.
- None of the six names of this set exists in code or docs other than the spec and this survey (grep over `cli` and
  `docs` at `0416413`; the control in the same session matched `presence_penalty` in `presence_adapt.py`).

## 8. Status on 2026-12-23 (observed on `origin/dev` `85b650f`): no sub-threads were started; the six layers were built elsewhere (the start decision is superseded by section 9)

The dispatch above was not carried out. The owner's memory gate refused the first session start (the app tree read 42.2,
then 36.95 and 35.66 GB against the 32 GB ceiling, and a 25-minute wait found no room). While it waited, the all-layers
build (`2026-12-21-all-layers-ledger.md`, spec group 10, rows 63 to 68) built all six: each is `BUILT` with a module, a
test, a doc and a wired toggle row, and `layer_catalog.py` holds one row per layer. Starting six sessions now would
build them twice, so none was started. The catalog summaries agree with what sections 2 and 4 predicted:

| Layer | Kind | Built behaviour (the catalog row) | Against section 2 and 4 |
|---|---|---|---|
| `concat_collapse` | code | merges adjacent str literals in a `+` chain of three or more, only when everything to their left is provably a str | the literal slice only |
| `const_expr` | code | a numeric constant expression of 12+ characters seen three times keeps those copies; the fourth and later get a "same value as NAME" comment, only when shorter | the row describes no legend table (an inline comment instead), so the wire-form problem does not arise |
| `freq_anneal` | plan | past 6 user turns it records +0.03 per turn, never past 1; it writes nothing | a planner, as predicted |
| `append_collapse` | code | three or more consecutive appends on a list bound by a literal in one block fold into one literal when shorter | one of the three twins; whether it shares a run-finder with the others is unverified |
| `result_hash` | code | a tool result of 100+ tokens identical to an earlier one in the same request becomes a one-line back-reference | the one form the model can follow |
| `await_simplify` | code | measure only: counts `await <constant>` and rewrites nothing, because the await raises | a measured N/A |

I read the catalog rows and the ledger rows only. I did not read the six modules or run their tests, so whether they
work as the rows say is **unverified** here. Sections 1 to 7 describe the state before that build; where they say "not
landed" or "no writer exists", this section governs. The per-layer docs are `2026-12-21-<layer-with-hyphens>.md`.

## 9. Update 2026-12-24: the owner asked for each layer on its own sub-thread, and all six were started

After section 8 was on `origin/dev`, the owner told the dispatcher to put each of the six layers on a different
sub-thread, and that every sub-thread must follow one rule with no exceptions: the minute source, tests and docs are
written, commit, merge `origin/dev` in, push to `origin/dev`; run tests only after all of it has landed there; raise no
PR before that. That rule is item 0 of `2026-12-21-concat-set-working-rules.md` and is in every brief.

Six separate sessions were started at about 00:56 Pacific, in the spec's order (wave 1, wave 2, then phase two), one at a
time because the memory gate asks for that. Each brief says the module, catalog row and toggle row already exist, so a
session's job is to compare its layer with the spec, the non-negotiables and the collision rules, close each real gap
with a test that can fail, or land a measured N/A doc; it must not rebuild the layer.

| Layer | Spec order | Session name | Session id |
|---|---|---|---|
| `concat_collapse` | wave 1 | `concat-collapse` | `local_33d4e735-bd55-4154-b794-bebbe86069f2` |
| `append_collapse` | wave 1 | `append-collapse` | `local_d17c3909-dcba-45b4-9224-26139727e1ce` |
| `await_simplify` | wave 1 | `await-simplify` | `local_a7b7e468-622b-452d-a9d7-408af2077fdf` |
| `const_expr` | wave 2 | `const-expr` | `local_21dc7aaa-ab92-44f7-8cf9-1f649bee00a1` |
| `freq_anneal` | wave 2 | `freq-anneal` | `local_f7a8e2a5-e064-4cb4-9c63-24772aa4a38e` |
| `result_hash` | phase two | `result-hash` | `local_68195014-e0e0-4665-b9f6-93ce985c2d0f` |

Observed (session list, 08:56 UTC): all six rows were `working`, each with its own worktree under
`.claude/worktrees/concat-set-<layer>-<hash>`, started by this dispatcher session. **Not verified:** anything they did
after that, and the model each runs on (Sonnet 5.6 at medium effort was requested; the list does not show it).
