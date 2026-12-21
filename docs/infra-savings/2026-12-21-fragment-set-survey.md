# Fragment set: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-21 (about 07:00 UTC) against `origin/dev` `a22fd08`, before the six
sub-threads started. Spec (owner text, verbatim): `docs/infra-savings/2026-12-21-fragment-set-spec.md`. **observed**
means I read it in git on that commit; **relayed** means a sibling survey says it and I did not re-read the code;
**inferred** means not checked, so verify it in your step zero. A grep that matched nothing is written "my grep did
not match", never "there is no X".

Read first, they apply to you unchanged: `2026-12-20-net-new-layers-survey.md` (sections 1 to 3 and 5: seam shape,
shared lines, prefix stability, net accounting, shadow first, never raise, latency, no prompt text stored, honest
results, definition of done), `2026-12-21-layers-c-survey.md` (sections 3 to 7, the fullest rule set),
`2026-12-21-code-text-set-survey.md` (section 4, point 1: code the model must quote back),
`2026-12-21-import-prune-set-survey.md` (section 1: the rule that the earlier spec owns the mechanism) and
`2026-12-21-dead-branch-set-survey.md`. Also `2026-12-21-step-one-traffic-measurement.md` and
`2026-12-21-six-layer-feasibility.md`.

## 1. What the code shows (observed unless marked)

- `layer_kit.py`: `LAYERS = ("prefetch", "budget", "delta", "cascade", "hoist", "decompose")` on one line, so
  `layer_mode()` returns `off` for any other name until yours is added. Switches `CHEAPER_LAYER_<NAME>`,
  `CHEAPER_LAYERS_DISABLE=1`, header `x-cheaper-layers-off`; `LATENCY_BUDGET_MS = 200.0`.
- **The only token estimator is `layer_kit.est_tokens(chars) = int(chars / 3.5) + 1`**, documented as "deliberately
  high ... never recorded as a measurement". There is no tokenizer in the gateway (relayed, code-text survey). Every
  "tokens saved" figure in this set is therefore an estimate and must carry `est_basis`. Whitespace is the worst case:
  a chars-based estimate over-counts the tokens a run of spaces or newlines costs, because tokenizers merge them.
- **Dollars are already a separate category.** `layer_events` has a `dollars_avoided REAL` column
  (`metrics.py:583`); `Metrics.record_layer_event` values it from the served model's catalog rate for `token_class`
  and stores NULL when the model is not in the catalog (`metrics.py:756`). A layer passes tokens, `token_class`,
  `model` and `basis`, never a price, and never changes a schema. This corrects the layers-c survey, which says no
  dollar column was seen.
- `cache_prefix.py` docstring (observed, quoting its own claims): no provider accepts a block by reference; prompt
  caching is a byte-identical PREFIX cache with at most 4 `cache_control` breakpoints, `TTL_SECONDS = 300`, per-model
  minimum cacheable lengths, no breakpoint on thinking blocks, and "Nothing here shrinks a request."
- **`temperature`:** my grep for `temperature` (case-insensitive) under `cli/assets/gateway/app` on `origin/dev` did
  not match; the positive control `cache_control` matched 5 files. Over all of `cli`, a whole-word match found only
  four test files (the Gemini, Meta and Qwen wiring tests and `test_meta_gateway.py`). So the gateway neither reads
  nor writes the parameter today. Whether real harness traffic sends it is unmeasured: the ledger stores no request
  bodies.
- None of `loop_unroll`, `fragment_cache`, `temp_adapt`, `ws_norm`, `boilerplate_extract` matches anywhere on
  `origin/dev` (positive control `layer_kit` matched 41 files). `model_switch` matches one test name,
  `test_a_cold_start_after_a_model_switch_withholds_the_counterfactual` in `test_metrics.py`, which is unrelated.
  Every in-flight sibling branch I checked (`wt/skeleton-reuse`, `wt/nonllm-compress`, `wt/success-bias`,
  `wt/dead-branch-dispatch`, `wt/layer-partial-eval`, `claude/layer-substring-hoist-850bc5`,
  `claude/layer-packing-a44a1e`, `claude/ip-import-prune-8206d8`) was 0 commits ahead of `origin/dev`, so no sibling
  code exists to reuse yet.
- `task_class.classify(body)` marks `code_fix` and `code_gen` correctness-critical and layers leave them alone
  (relayed, layers-c survey). Only the `anthropic` family reaches `apply_more` (relayed, three surveys).

## 2. Overlap: the spec's "not specified before" does not hold for five of the six

The spec's section 0 names `tokenizer-aware normalization`, `common-substring hoisting`, `skeleton reuse`,
`non-LLM compression`, `success-rate-driven preference`, `marginal-cost resizing`, `constant folding`, `system-prompt
hoisting` and `delta context` as existing. Each of those is a sibling of a layer below. Sources: the sibling specs and
surveys on `origin/dev`, and the board rows (relayed; read the sibling's own doc before you rely on this table).

| Your layer | Closest siblings | Verdict (the dispatcher's reading, inferred) |
|---|---|---|
| 1 `loop_unroll` | `partial_eval` (layers-c layer 1), `const_fold` (import-prune), `const_prop` (constant-propagation set, spec only), `dead_code` | A different transform on the same blocks: they shrink code, unrolling usually GROWS it. Shares their exact-match hazard and their parser. Not a duplicate, but it takes their slot and their analyzer. |
| 2 `fragment_cache` | shipped `hoist`, `delta_context`, `cache_prefix`; `substring_hoist` (AST set), `skeleton-reuse`, `prefix_fork` | **Possible strict duplicate.** A reference "expanded before the provider call" puts identical bytes on the wire. The only wire-legal levers are breakpoint placement (shipped) and a model-readable label (`substring_hoist`). |
| 3 `temp_adapt` | none on the temperature parameter. Same family as `max_tokens_adapt` (constant-propagation set) and `stop_opt`, `budget`: a request parameter set from a task class | **Novel.** Share the classifier with `max_tokens_adapt`; do not write a second one. |
| 4 `ws_norm` | `tokenizer_norm` (code-text set layer 4: "no second normalizer"), `nonllm-compress`, `rewrite`, `packing`, `dup_line` (a run of identical lines, blank lines included) | **Strict subset** of `tokenizer_norm`'s whitespace half. Punctuation spacing is the only part none of them names. |
| 5 `boilerplate_extract` | `substring_hoist` (a pointer table over repeated session text), `skeleton-reuse`, shipped `hoist`, and your own `fragment_cache` | **Strict duplicate of `substring_hoist`'s mechanism** unless step zero finds a form it does not cover. |
| 6 `model_switch` | `success_bias` (second-wave layer 6, phase two), `resize` (marginal-cost resize), shipped `cascade`, `quota`, `allocate`, `learning_store.py` | **Partial.** The distinct slice is the cost curve against remaining context. The success data it needs belongs to `success_bias`. |

Siblings with worktrees under `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/` or `.claude/worktrees/` were
all 0 commits ahead of `origin/dev` when I looked. The constant-propagation set (`const_prop`, `max_tokens_adapt`,
`dup_line`, `tool_compress`, `eviction_predict`, `fmt_simplify`) has a spec on `origin/dev`
(`2026-12-21-constprop-set-spec.md`) and, as of `a22fd08`, no survey: reread it before step one.

**Rule: the earlier spec owns the mechanism** (import-prune survey, section 1). Build only the slice no earlier layer
covers. If nothing is left, your deliverable is a one-page boundary doc with the evidence, your board row, and
`LANE DONE`; no code. That is a valid result, not a failure. Run `git fetch`, `git grep` your module name and the
sibling's on `origin/dev`, and `git -C <worktree> log origin/dev..HEAD --stat` before step one and again before your
PR. Read sibling worktrees only: never edit, commit in or remove one. If a sibling lands first, reuse its function or
close yours with a comment that keeps your evidence. Never copy from an unmerged branch.

**Layers 2 and 5 are one mechanism family inside this set.** If both survive step zero: `fragment_cache` owns the
in-process memo (content hash to fragment, per session, bounded) as a library; `boilerplate_extract` owns any
model-visible label scheme. Neither writes the other's file. Read each other's step-zero doc before step one.

## 3. Collision rules (the earlier surveys' rules, restated for your names)

Layer names, one per layer, equal to the module name: `loop_unroll`, `fragment_cache`, `temp_adapt`, `ws_norm`,
`boilerplate_extract`, `model_switch`.

| Place | Rule |
|---|---|
| `layer_kit.LAYERS` | Add your own name in a tiny last commit rebased on `origin/dev`, one name per line (reformat the tuple only if it is still on one line; keep everyone else's). On a conflict keep both. Until then your code takes the mode as an argument and tests it directly. |
| `apply_more` stages | The fixed order for all batches (layers-c survey section 3, extended by the code-text and import-prune surveys): `rewrite`, `dead_code`, `partial_eval` / `const_fold`, `ast_diff` / `diff_context`, the code-text body stages, `toolsubset`, `prune`, `branch_prune`, `substring_hoist`, then `hoist`, `delta`, `budget`, `short_answer`, observers. **Yours:** `loop_unroll` right after `partial_eval`, before `ast_diff` (it takes their analyzer, never a second parser); `fragment_cache` and `boilerplate_extract` right after `substring_hoist`; `ws_norm` after those and just before `hoist`, so it sees the final text; `temp_adapt` sets one request parameter after `budget`, in the slot `stop_opt` uses; `model_switch` is NOT a stage (advice only). Land library and tests first, the wiring as its own small PR rebased on `origin/dev`. |

| `features.py` | One `Feature(...)` row in the layer's PR, `wired=False` until something calls it (a switch for an uncalled layer is refused), `proof=` says what is not measured. Owner rule 2026-12-20: every net-new token-saving feature gets an admin on/off control. |
| `app.py` handlers, `_forward` | Not yours (board hard rule 1; the decide-path owner is `local_10d3b300`). Deliver a `git apply` patch plus a cover note under `docs/infra-savings/`, the way earlier seams did. `model_switch`, and `temp_adapt` if it must write the request in a handler, end here. |
| `tagline.js`, `dashboard.html` | Not edited in v1. Spec section 7 asks for tokens and dollars as distinct categories in the tagline and dashboard: log them per layer name and never add them to routing savings. One follow-up owned by the dispatcher renders them once two layers log cleanly. The tagline has a pre-commit gate (board rule 2). |
| `router.py`, `fingerprints_*.py`, effort code | Never edit. The one permitted advisory signal is layer 6's, as a library plus patch. Choose models only through the router's public functions or the catalog. |
| dollars | Pass `tokens_avoided`, `token_class`, `model` and `basis` to `record_event`; `Metrics.record_layer_event` values the dollars. Never add a column or change `store.py` or `metrics.py`. |
| the board | Your own row only; commit that file alone with an explicit path. |
| worktrees | A sparse worktree off `origin/dev` under `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/<task>` (load `lean-worktrees`). The resume hook names Harness-Cache; the rule file and every existing worktree use General-Cache, so use General-Cache. Never edit the main checkout. |

## 4. Premise checks for step zero (all inferred until you check them; written as checks, not verdicts)

**Everywhere.**
- *The exact-match edit hazard.* A harness edits a file by exact string match on text the model copied from a
  `tool_result`. The gateway runs no tool loop, so the model cannot fetch "the original" that the spec says stays in
  a local cache. Any rewrite of a file read must be shown harmless to a later edit, or stay off the blocks the model
  will edit. Measure, in `shadow`, how often a later `tool_use` input contains text that exists only in the original.
- *Prefix stability.* The client re-sends its original history every turn. The output must be a pure function of the
  block's content, memoized by hash in memory and bounded, or the cached prefix moves. Introducing any layer mid-session
  moves the prefix once: say what that costs. Cache reads are 98.2% of input tokens and 76.3% of input spend (relayed).
- *Net accounting and basis.* `tokens_avoided` is net of any cache write or miss the change causes; a net loss goes in
  `tokens_spent`. State `est_basis` (`est_tokens` is chars / 3.5 + 1). A figure the gateway did not measure is unknown.
- *No prompt text on disk.* The spec's "local cache" is an in-memory, bounded memo in v1 (the owner's question on
  prompts on disk is open). Counts, hashes and sizes only in ledgers and logs.
- *Kill switch and latency.* Test the env switch, `CHEAPER_LAYERS_DISABLE` and the header; report p95 from
  `layer_kit.timed` (budget 200 ms). A fault leaves the caller's own body unchanged and is counted.

**1 `loop_unroll`.** (a) *Does it save anything?* A body copied N times costs about N times the body; the loop
construct costs a few tokens. Compute `est_tokens(before)` and `est_tokens(after)` per candidate and log `tokens_avoided`
only for a candidate whose result is shorter by the layer's own estimator; leave every other loop alone and count it
as skipped. Expect a ceiling near zero and say so; "stays off" is a valid result. (b) *The spec's test asserts expansion, not
saving.* Add the saving assertion. (c) *Soundness.* Python by stdlib `ast` only; unroll `for` over `range(<literal>)` or
a literal tuple or list; skip a body with `break`, `continue`, `else`, `yield`, `await`, `return`, a closure that
captures the loop variable, a nested function, or any call (a call may have side effects). `ast.unparse` drops comments
and layout, so edit at token level. (d) *Boundary.* Take `partial_eval`'s analyzer and slot; if `partial_eval` or
`const_prop` already expands loops, stop and report. Measure candidates over this repo's own Python first.

**2 `fragment_cache`.** (a) *Where are the tokens avoided?* A reference expanded before the provider call puts
identical bytes on the wire, so nothing billed is avoided. Name a place where tokens are avoided that shipped `hoist`,
`delta_context` and `cache_prefix` do not already cover, or end at a boundary doc. (b) *Candidates.* The stable
fragments the spec names (tool descriptions, repeated instructions) already sit in the cached prefix; measure how many
tokens of the shipped layers' misses they account for before building. (c) *Model-visible form.* If you propose a
label the model reads ("see block F3 above"), it is `boilerplate_extract`'s ground (section 2): agree who owns it, and
show the model still follows an instruction it only sees by label. (d) The memo is per session, in memory, bounded.

**3 `temp_adapt`.** (a) *Premise.* "Lower temperature shortens output" is unproven and unmeasured here. Measure the
effect the way `budget` does: `shadow` and `on` groups, with `out_n` and `out_sum` of provider-reported output tokens
per group and class. Without that measurement `tokens_avoided` is unknown, never an estimate. (b) *Provider facts.* Read
the provider docs, do not recall them: whether `temperature` is accepted on each served model, whether it is rejected or
forced when extended thinking is on, its range, and whether it is part of any cache key. (c) *Whose value.* The caller's
explicit `temperature` wins; with none sent, say what you would inject and whether the provider default is what a
harness expects. "The original temperature is restored" has no meaning on a stateless request: each request stands alone.
(d) *Correctness classes.* `task_class` marks `code_fix` and `code_gen` correctness-critical and layers leave them
alone, while this spec targets code generation. This layer changes randomness, not content, but that is the owner's
call: ship the stance as a recorded default in the doc. (e) Share the classifier with `max_tokens_adapt`.

**4 `ws_norm`.** (a) *Boundary first.* `tokenizer_norm` owns normalization ("no second normalizer"); `dup_line` owns
runs of identical lines, blank lines included. If they cover the whole mechanism, stop and report; otherwise your slice
is the rule table they lack (punctuation spacing), added to theirs, not a second pass. (b) *What must survive.* A
unified-diff context line for a blank line is a single space, so stripping trailing whitespace breaks a patch the model
quotes; Markdown hard breaks are two trailing spaces; whitespace inside a triple-quoted string, a Makefile tab and
`cat -n` line numbers are content. Collapsing blank lines shifts the line numbers a model cites. "Content marked as
literal" needs a definition: no `x-cheaper-literal` header exists (the import-prune survey's grep did not match), so
skip fenced code, `tool_result` blocks and quoted errors, or propose the header only if no sibling has. (c) *The saving
is overstated by the estimator.* `est_tokens` is chars-based; tokenizers often merge a run of spaces or newlines into
one token, so measure a real tokenizer count offline (the owner runs it) before quoting a figure. (d) Only the
`anthropic` family reaches `apply_more`; other families get a rules table in `shadow`.

**5 `boilerplate_extract`.** (a) *Wire form.* The API is stateless and no provider dereferences a pointer, so "the
table is sent once per session" has no wire form unless the model itself reads a label defined earlier in the same
request. Rewriting an earlier turn moves the cached prefix, so replace only the newest copy (append-only) and never an
earlier turn. (b) *Boundary.* `substring_hoist` (a pointer table over repeated session text) is in flight on this
mechanism, with `skeleton-reuse` close; read both and stop and report if one covers it. (c) *Honest ceiling.* Measure
on the real event store and fixtures how often a block of 80 or more estimated tokens repeats more than twice in one
request: the harness already de-duplicates its own system prompt, so the ceiling may be near zero. (d) The 80-token
floor is on net savings, after the label's own cost.

**6 `model_switch` (phase two).** (a) *The cache.* Verify in the provider docs whether a cached prefix survives a
change of model. If it does not, the comparison is not "cost on the current model" against "cost on a cheaper model":
it is the current model's cache READ price against the cheaper model's uncached or cache-WRITE price. With cache reads
at 98.2% of input tokens (relayed), the current model's projected cost may be much lower than the spec assumes. (b)
*No data.* `learning_store.py` is off by default and no `learning.db` exists on the maintainer's machine, so "a cheaper
model that has previously succeeded on the same task class" has no source. `success_bias` (second-wave layer 6, phase
two) found that `decide()` has no per-(class, model) score to raise; build nothing there, and consume its output once
it lands. Define "a recorded failure" before you use it. (c) *Rule 1.* The router decide path has one owner. Deliver a
pure library (cost curve, recommendation), a shadow recommender that changes nothing, a `git apply` patch and a cover
note. Do not edit `router.py`. (d) Boundary with `resize`, `cascade`, `quota`, `allocate`. (e) End at a feasibility
doc plus a shadow-only library; wire nothing.

## 5. Phases, and definition of done

Spec section 7 puts `loop_unroll`, `ws_norm` and `fragment_cache` first, `boilerplate_extract` and `temp_adapt` next,
and `model_switch` in phase two. The checks above say several of the first three may end at a boundary doc. All six
start now because there are six; every thread writes its step-zero doc first, then code. All ship off by default and
`shadow` never changes a request.

- **Owner rule, 2026-12-21, no exceptions; it supersedes any bullet below that differs: land first, then test, then
  PR.** The minute source, tests and docs are written, commit them with explicit paths and land them on `origin/dev`
  (merge `origin/dev` into the branch, then `git push origin <branch>:dev` as its own call). Run no test, mutation
  check or other proof until ALL of the work is on `origin/dev`; then run it at that exact commit and land any fix the
  same way. Raise no PR until source, tests and docs are all pushed to `origin/dev`; if nothing is left for a PR to
  carry, say so instead of opening an empty one. A guard that refuses a push to `dev` is a stop and a report.
- Step-zero doc, then code. Tests that fail without the change; a mutation check (break the line the assertion reads
  and see the named test go red); kill switches tested; p95 from `layer_kit.timed`.
- Files: `cli/assets/gateway/app/<layer>.py`, `cli/assets/gateway/tests/test_<layer>.py` and
  `docs/infra-savings/2026-12-21-fragment-set-<layer>.md` (what it does, why, what it touches, the section 2 boundary,
  the result of each check in section 4, what is unverified).
- Pytest through heavy-run with `--local --reason "<why>"` (the remote hosts lack pytest), explicit paths chosen by
  blast radius, never the whole suite, `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run`, and read the summary
  line unpiped. Use the secret-safe launcher for any command that can inherit credentials.
- Your own board row and a Process-deviation row for any lock-step phase you skip. Land on `origin/dev` as the owner rule above says, open a PR only if one still has something to carry, and do not merge
  your own PR; the owner decides. Remove your worktree once its branch is contained in `origin/dev`.
- Start every session with `git fetch origin dev` and read docs with `git show origin/dev:<path>`. A board gate blocks
  every tool call until the board is Read at its current commit: put a narrow Read of the board in the SAME message as
  the call, and keep each Write short.
- End the last message with `LANE DONE` only when the PR is open (or the boundary doc is on `origin/dev`), CI is read
  back, the board row is updated and nothing is left unreported; otherwise `LANE OPEN: <what is left>`.

## 6. Errata, 2026-12-21 (relayed from the `ws_norm` lane; the dispatcher has not re-read PR #34)

- Section 2, row 4 said punctuation spacing is the one part no sibling names. The code-text spec names it, and PR #34
  carries it as the observe-only `space_before_punct`.
- Section 2, row 4 said `dup_line` owns runs of identical blank lines. `dup_line` skips lines under 10 characters, so
  blank lines are not its ground.
- Section 3 places `ws_norm` just before `hoist`; the code-text survey places `tokenizer_norm` before `toolsubset`. The two
  disagree and the owner has not chosen.
