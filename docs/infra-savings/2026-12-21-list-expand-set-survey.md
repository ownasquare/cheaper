# List-expand set: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-20 (Pacific) against `origin/dev` `ff1d65c`, before the six sub-threads
started. Spec (owner text, verbatim): `docs/infra-savings/2026-12-21-list-expand-set-spec.md`. **observed** means I read
it in git or ran the command this session; **relayed** means a sibling survey or the board says it and I did not re-read
the code; **inferred** means not checked, so verify it in your step zero. A grep that matched nothing is written "my
grep did not match", never "there is no X".

Read first, they apply to you unchanged: `2026-12-20-net-new-layers-survey.md` (sections 1 to 3 and 5: seam shape, shared
lines, prefix stability, net accounting, shadow first, never raise, latency, no prompt text stored, honest results,
definition of done), `2026-12-21-layers-c-survey.md` (sections 3 to 7, the fullest rule set),
`2026-12-21-code-text-set-survey.md` (section 4, point 1: code the model must quote back),
`2026-12-21-import-prune-set-survey.md` (section 1: the earlier spec owns the mechanism), `2026-12-21-fragment-set-survey.md`
and `2026-12-21-intern-set-survey.md` (the reference-table family and the constant-condition analyzer), and
`2026-12-21-step-one-traffic-measurement.md`. Read them with `git show origin/dev:<path>`: a new worktree may be cut from
a stale local `dev`.

## 1. What the code shows (observed on `a22fd08`; every commit since is a `docs(...)` commit)

- `layer_kit.py:43`: `LAYERS = ("prefetch", "budget", "delta", "cascade", "hoist", "decompose")` on one line; any other
  name is `off`. Registering a name is not a one-line edit: pinned tests break (`test_layer_kit.py:30-31`,
  `test_features.py:50,53`, `test_layers_endpoint.py:61`, `test_features_api.py:143`, relayed from sibling rows) and
  `features.py` needs a `Feature(...)` row.
- `more_layers.apply_more(...)` returns `(body, headers, on_complete)`, acts for `family == "anthropic"` only, and
  isolates each stage's fault (relayed, four surveys). Nothing in it can reach the OpenAI-compatible route.
- `Metrics.record_layer_event(...)` values dollars itself on the served model's rate and stores NULL for an unknown model
  (relayed, intern survey, `metrics.py:744`). A layer passes tokens, `token_class`, `model` and `basis`; never a price.
- `layer_kit.est_tokens(chars) = int(chars / 3.5) + 1`, "deliberately high", is the only estimator. There is no
  tokenizer in the tree (relayed). Every figure you log names its `basis`.
- **Sampling parameters.** My grep for `frequency_penalty`, `presence_penalty`, `temperature` and `top_p`
  (case-insensitive) over `app.py`, `layers.py`, `more_layers.py` and `layer_kit.py` did not match (positive control on
  the same files: `LAYERS` matched). The fragment survey got the same result over all of `app/` for `temperature`
  (relayed). So the gateway neither reads nor writes a sampling parameter today. Board row 79 reports a primary-source
  docs finding: `temperature`, `top_p` and `top_k` are rejected on every current Anthropic model at API version
  2026-10-21 (relayed, not re-read).
- **Names.** None of `list_expand`, `type_cache`, `freq_adapt`, `url_short`, `prompt_drop`, `ternary_flat` is a module
  under `cli/assets/gateway/app/` on `a22fd08` (positive control: the same listing shows `hoist.py`). None of the six
  names matches any of the 36 remote branch names (positive control: 6 contain `layer`). One PR is open (#25, a docs
  draft for the layer 5 pattern cache); it touches none of the six. My grep for `ternary` and `conditional-expression`
  over `docs/infra-savings/*.md` did not match (positive control: `partial_eval` matched 8 files): no sibling spec names
  the node type.
- `task_class.py` exists (`CLASSES`: summarize, explain, review, code_fix, code_gen). `code_fix` and `code_gen` are
  correctness-critical and layers leave them alone (relayed, layers-c survey). `on_complete(usage)` carries counts only:
  no text and no `stop_reason` reach the gateway after a reply (relayed, board rows 69, 72, 74).

## 2. Overlap: the spec's "not specified before" does not hold for five of the six (inferred from the docs; sibling code is unread)

| Your layer | Closest siblings | Verdict (the dispatcher's reading, inferred) |
|---|---|---|
| 1 `list_expand` | fragment-set `loop_unroll` (its survey: "takes their slot and their analyzer", unrolling usually GROWS), layers-c `partial_eval`, import-prune `const_fold`, constprop-set propagation | A comprehension is an expression, a loop a statement, but the transform is the same family: expand over a literal. **Expansion grows the text unless the element expression is evaluated**, so it collapses into `partial_eval`/`const_fold`'s pure-literal case. Take `loop_unroll`'s slot; reuse the landed analyzer. |
| 2 `type_cache` | code-text `type_strip` (strips annotations whole), `substring_hoist`, fragment `fragment_cache` and `boilerplate_extract`, intern `string_intern`; "signature caching" is named in the owner's exclusion list but its spec is not on `origin/dev` | **One reference-table mechanism, not five** (intern survey). Annotations as text belong to `type_strip`; the table belongs to `substring_hoist`. Yours is only the slice where stripping is unsafe and the model can read a label. Likely a boundary doc. |
| 3 `freq_adapt` | fragment `temp_adapt` (novel, same family), constprop `max_tokens_adapt`, import-prune `stop_opt`, shipped `budget`: a request parameter set from a task class | Same family and **the same slot**. Share the classifier; do not write a second one. "Top-p reduction" is named in the owner's exclusion list; no spec is on `origin/dev`. |
| 4 `url_short` | `substring_hoist` (a pointer table over repeated session text), `string_intern`, `fragment_cache`, `boilerplate_extract`; "path normalization" named, no spec on `origin/dev` | **The sixth user of the one reference-table mechanism.** You are a selector (what counts as a long URL) and an estimator, not a second table. Likely a boundary doc. |
| 5 `prompt_drop` | `relevance_decay`, `prune`, `branch_prune`, `toolsubset`, `template_select`, `context_pack`, shipped `hoist` | Same idea (drop what is irrelevant), different target: the system head, not the messages. The spec itself makes it phase two. |
| 6 `ternary_flat` | **`dead_branch` (dead-branch set, its section 1), `partial_eval` section 1.2, `dead_code`, intern `cf_flatten`, constprop propagation** | **Near-strict duplicate.** The intern survey says: "Build no second constant-condition analyzer." The only remainder is the `IfExp` node. |

**Rule: the earlier spec owns the mechanism** (import-prune survey, section 1). Build only the slice no earlier layer
covers. If nothing is left, your deliverable is a one-page boundary doc with the evidence, your board row and `LANE
DONE`; no code. That is a valid result, not a failure (`import_prune` ended that way in `ff1d65c`). Before step one and
again before your PR run `git fetch origin dev`, `git grep` your module name and the sibling's on `origin/dev`, and
`git -C <worktree> log origin/dev..HEAD --stat`. Read sibling worktrees only: never edit, commit in or remove one. If a
sibling's PR lands first, reuse its function, or close yours with a comment that keeps your evidence. Never copy from an
unmerged branch.

## 3. Collision rules (the earlier surveys' rules, restated for your names)

Layer names equal module names: `list_expand`, `type_cache`, `freq_adapt`, `url_short`, `prompt_drop`, `ternary_flat`.

| Place | Rule |
|---|---|
| `layer_kit.LAYERS` | Add your own name in a tiny last commit rebased on `origin/dev`, one name per line. On a conflict keep every name. Until then take the mode as an argument and test it directly. The registration commit relaxes the pinned tests. |
| `apply_more` stages | The fixed order for all batches: `rewrite`, `dead_code`, `partial_eval` / `const_fold`, `loop_unroll`, `ast_diff` / `diff_context`, the code-text body stages, `toolsubset`, `prune`, `branch_prune`, `substring_hoist`, `ws_norm`, then `hoist`, `delta`, `budget`, `short_answer`, observers. **Yours:** `list_expand` and `ternary_flat` sit right after `partial_eval` and `loop_unroll` and import their analyzer, never a second parser; `type_cache` sits right after `type_strip`; `url_short` sits with `substring_hoist`, `fragment_cache` and `boilerplate_extract` and shares their table, never a second one; `freq_adapt` sets one request parameter after `budget`, in the slot `stop_opt` and `temp_adapt` use, and cannot be a stage at all for the Anthropic family; `prompt_drop` is a scorer with no stage in v1. Two threads must not both parse the same blocks: the later one imports the first one's analyzer. Wiring is its own small PR. |
| `features.py` | One `Feature(...)` row in the layer's PR, `wired=False` until something calls it, `proof=` says what is not measured. Owner rule 2026-12-20: every net-new token-saving feature gets an admin on/off control. |
| `app.py` handlers, `_forward` | Not yours (board hard rule 1; the decide-path owner is `local_10d3b300`). Deliver a `git apply` patch plus a cover note under `docs/infra-savings/`. `freq_adapt` ends here. |
| `tagline.js`, `dashboard.html` | Not edited in v1. Spec section 7 asks for tokens and dollars as distinct categories in the tagline and dashboard: log them per layer name and never add them to routing savings. One follow-up owned by the dispatcher renders them once two layers log cleanly. The tagline has a pre-commit gate (board rule 2). |
| `router.py`, `fingerprints_*`, effort code | Never edit. |
| a full-fidelity marker | Propose `x-cheaper-literal` only if no sibling has; say so in your doc. `_fwd_headers` strips `x-cheaper-*`, so read a marker from `req_headers` (relayed). |
| the board | Your own row only; commit that file alone with an explicit path. |

## 4. Premise checks (all inferred until you check them)

- **Everywhere: the exact-match edit hazard, and the wire form.** A harness edits a file by exact string match on text
  the model copied from a `tool_result`. The gateway runs no tool loop, so the model cannot "request the original" the
  spec promises ("the original ... remains in the local cache" has no wire form). Any rewrite of a block the model will
  edit or quote must be shown harmless or stay off it. The output must be a pure function of the block's content (memoize
  by hash) or it moves the cached prefix: cache reads are 98.2% of input tokens but 76.3% of input spend (relayed, step
  one). Report net tokens, not gross, and name the estimator. A "session map sent once" is not a wire feature: every
  request re-sends the whole history, so a legend must be on the wire in the same request, its tokens count against the
  saving, and a legend that changes moves the prefix.
- **list_expand.** Python only, by stdlib `ast`; anything else is a no-op. `[f(x) for x in (1, 2, 3)]` expands to a LONGER
  text unless `f(x)` is evaluated, and only a pure-literal element (arithmetic or string operations on literals) can be
  evaluated without running code. Measure first, with `ast` over this repo's own Python and `git log -p`: how many list
  comprehensions iterate a literal of 6 or fewer elements with a pure-literal element expression, and how many tokens do
  they save under the estimator? Expect near zero (real code iterates names and calls), and say so. Set and dict
  comprehensions and generator expressions are not "list comprehensions": the spec names lists.
- **type_cache.** The sound form is inside one request (a later identical annotation points at an earlier one), never
  across requests. A short label the model must resolve needs a definition on the wire, and the model then copies the
  label into code it writes or edits. Measure the share of tokens that sit in annotations and how often one identical
  annotation repeats inside one request, on fixtures and this repo's sources. A ceiling near zero is a result.
- **freq_adapt.** Read the provider docs, do not recall them: which families accept `frequency_penalty`, its range, its
  default, and whether it exists on the Anthropic Messages API at all (inferred: it does not). If it does not, the layer
  can only touch the OpenAI-compatible route (`chat_completions`), which is handler ground, so it ends as a library, a
  decision table and a patch. "Historical repetition rate per task class" needs response text and the gateway keeps
  counts only, so no rate can be computed gateway-side; do not invent a proxy, measure one against a labelled fixture or
  stop. A frequency penalty punishes repeated tokens, which code and structured output legitimately contain, so
  `code_fix` and `code_gen` stay out. It does not by itself shorten an answer: show with a holdout (the `budget.out_n` and
  `budget.out_sum` pattern) that output tokens fall before any default moves. Raising a client-supplied value is a
  behaviour change: never lower it, never exceed 1.0, never set one the client did not send without saying so.
- **url_short.** A URL the model writes into a tool call, a command or an answer must be byte-exact; a key the model
  copies instead breaks the call. Measure the token share of long URLs and how often one repeats inside a request, on
  fixtures and this repo's docs. The 40-character threshold is the spec's own number; the estimator decides the break-even
  (a legend line costs tokens). Do not build a table: use `substring_hoist`'s or end as a boundary doc.
- **prompt_drop.** Phase two, by the spec's own sequencing. The harness authors `system` and `tools`; Cheaper authors a
  few hundred tokens of text (relayed, `template_select` row). A system prompt has no segment delimiters and no "required"
  marker exists. It is the head of the cached prefix, so a per-turn drop for a changing task class re-writes the whole
  cache; a drop pays only if it is stable across a session. `template_select` measured a head 1,000 tokens shorter at
  most 0.216% of spend, cache-adjusted, and a mid-session switch at [amount omitted] average (relayed, board row 72): that is your
  ceiling unless you show larger segments. Deliverable: a feasibility doc and a shadow-only library; wire nothing.
- **ternary_flat.** Python `X if C else Y` by `ast`, where `C` is a literal (`True`, `False`, a number, a string, `not` or a
  comparison of literals). A constant-condition ternary is rare in real code and linters flag it. Measure prevalence first
  (this repo's Python, `git log -p`). Do not write a second constant-condition analyzer: if `dead_branch` or `partial_eval`
  has landed, add the `IfExp` node there; if neither has, end as a boundary doc. The spec's under-40-token skip means the
  saving per site is tiny by construction.

## 5. Content, privacy and phases

- **No raw transcripts.** Never read session transcripts or harness history to measure a ceiling. Use fixtures and this
  repo's own `git log -p`. Live traffic is measured in `shadow` as counts and sizes only. A cache or table is in memory,
  bounded and per process; anything on disk needs the owner's privacy sign-off (open since the response-cache question).
- **Phases** (spec section 7, with the premise gates above). Wave 1: `list_expand`, `type_cache`, `ternary_flat`; each
  starts with the boundary check and may end as "fold into the sibling". Wave 2: `url_short`, `freq_adapt`. Phase two:
  `prompt_drop`, which ends at a feasibility doc and a shadow-only library and wires nothing. All six ship off by default
  and must not change a request in `shadow`. All six sessions start now; the waves decide landing order, not start order.

## 6. Definition of done

- Step-zero doc first, then code. Tests that fail without the change; a mutation check (break the line the assertion
  reads and see the named test go red); kill switches tested (env, header); p95 measured with `layer_kit.timed`
  (`LATENCY_BUDGET_MS = 200`).
- Files: `cli/assets/gateway/app/<layer>.py`, `cli/assets/gateway/tests/test_<layer>.py` and
  `docs/infra-savings/2026-12-21-list-expand-set-<layer>.md`, which records what it does, why, what it touches, the
  section 2 boundary, the result of each section 4 check, and what is unverified.
- Pytest through heavy-run with `--local --reason "<why>"` (the remote hosts lack pytest), explicit paths chosen by blast
  radius, `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run`, and read the summary line unpiped.
- Your board row, and a Process-deviation row for any lock-step phase you skip. Work only in your own worktree off
  `origin/dev`; load the `lean-worktrees` skill; never edit the main checkout.
- Open a PR to `dev`. Do not merge your own PR; the owner decides. Remove your worktree once it is contained in
  `origin/dev`. End the last message with `LANE DONE` only when the PR is open (or the boundary doc is on `origin/dev`),
  CI is read back, the board row is updated and nothing is left unreported; otherwise `LANE OPEN: <what is left>`.

## 7. Lock-step status of this dispatching thread

This thread wrote two docs and dispatched six sessions; it wrote no product code. Issue-reporter, backlog-groomer and
sprint-planner ran as this survey. Dev-implementer, reviewer, qa-runner, reviewer-qa, uat-releaser and auditor are **N/A
for the dispatcher** (docs and dispatch only; nothing to build, review or audit beyond the doc itself) and **required of
each sub-thread**. Sprint-reporter is the board row. Not verified by this thread: any sibling worktree's contents, any
provider doc, and any measured ceiling.

## 8. Addendum: sets that landed while this survey was being written (observed in git at `4294217`)

I read the set-normalization survey in full to the end of its section 5 and only grepped the multi-line set. Verify the
rest in your step zero.

- **Set-normalization set** (`2026-12-21-setnorm-set-spec.md` and `-survey.md`; `set_norm`, `except_extract`,
  `presence_adapt`, `env_collapse`, `field_prune`, `slice_simplify`) is on `origin/dev` and landed before this set. Its
  `presence_adapt` is the sibling of your `freq_adapt`: the same request-parameter family, and its survey says "the
  sampling-field writer is shared with `temp_adapt`; say who writes it." **Three layers (`temp_adapt`, `presence_adapt`,
  `freq_adapt`) need ONE sampling-field writer**, not three. The earlier landed spec owns the mechanism: extend its table
  or end as a boundary doc. Its survey also reports, as I did, that no handler reads or writes a sampling field today.
- Its rule for Python edits applies to `list_expand`, `ternary_flat` and `type_cache` unchanged: use `ast` for node
  positions only, apply exact-span text replacements on the original text, and **never `ast.unparse`** (it reformats the
  whole block, drops comments and moves every token). Check the minimum Python version for `end_lineno`.
- **Multi-line set** (`2026-12-21-multiline-set-*`): my grep matched `top-p` and `path normalization` in its spec, probably
  only in its own exclusion list (unread). Read both files before step one; `url_short` and `freq_adapt` are the layers
  that could meet it.
- **Array-truncation set** (`array_trunc`, `sig_cache`, `stop_extend`, `comment_promote`, `sum_trigger`, `paren_reduce`)
  was not on `origin/dev` when I looked; the set-normalization survey says it is being written in another worktree
  (relayed). `sig_cache` (signature caching) is the sibling of `type_cache`. `git grep` for it before step one.
- **The shell guard** refuses any Bash command containing the bare token `env` (relayed, set-normalization survey):
  put such patterns in a file written with the Write tool.
