# Layers C: survey, collision rules and premise checks

Written by the dispatching thread on 2026-12-21, before the six sub-threads started. Spec:
`docs/infra-savings/2026-12-21-layers-c-spec.md`. **observed** means read in the working tree at
`origin/dev` `1d97fc3` (a `git diff --stat` from there to `58970d5` showed only the alignment board
changed; commits after `58970d5` were not checked for code changes). **inferred** means not checked, so
verify it in your step zero.

Read first, they apply to you unchanged:

- `docs/infra-savings/2026-12-20-net-new-layers-survey.md` (batch A): sections 1 to 3 and 5, the seam shape,
  the shared lines, prefix stability, net accounting, shadow first, never raise, latency, no prompt text
  stored, honest results, definition of done.
- `docs/infra-savings/2026-12-21-unique-layers-survey.md` (batch B): the sibling dispatcher's collision rules.
  This batch uses the same ones so three batches do not need three conventions.
- `docs/infra-savings/2026-12-21-ast-diff-set-survey.md` (batch D, landed while this survey was written):
  its overlap table and stage order. Section 2 and section 3 below merge it with this batch.
- `docs/infra-savings/2026-12-21-six-layer-feasibility.md` and `2026-12-21-six-more-layers-feasibility.md`.

## 1. What the code shows (observed)

- `messages()` calls `layers.apply_request(body, headers, *, cfg, family, session, model, record_event)` and
  then `more_layers.apply_more(body, headers, *, req_headers, session, model, record_event, family, env)`.
  Both return `(body, headers, on_complete)`. `apply_more` returns the caller's own objects for any family
  other than `anthropic` and for a non-dict body, and isolates each stage: a fault is counted as
  `more.error` and the next stage still runs (`more_layers.py:103-161`).
- `apply_more` today runs, in order: the cache stage (`hoist`, then `delta`, through
  `cache_prefix.run_cache_layers`), then `budget` (`output_budget.pre_forward`), then the `prefetch`
  observer. It skips the cache stage when the body already carries a `context_management` edit.
- `layer_kit.py:43`: `LAYERS = ("prefetch", "budget", "delta", "cascade", "hoist", "decompose")` on one line.
  `layer_mode(layer, headers, env)` returns `off` for a name not in it, for `CHEAPER_LAYERS_DISABLE`, and for
  `x-cheaper-layers-off` naming the layer. `LayerEvent` carries `observed` (provider-reported only) and
  `est_tokens_avoided` with a required `est_basis`. `timed()` and `p95()` exist; `LATENCY_BUDGET_MS = 200.0`.
- `features.py`: `FEATURES` is a tuple of frozen `Feature(id, label, group, summary, states, env, live, wired,
  proof, docs, tier=None, default="off")`. `live=True` rows work because `layer_mode` reads
  `features.effective_env()` on each call.
- `cache_prefix.py` docstring: no provider accepts a block "by reference"; prompt caching is a byte-identical
  PREFIX cache with at most 4 `cache_control` breakpoints, `TTL_SECONDS = 300`, per-model minimum cacheable
  lengths, and no breakpoint on `thinking` blocks. Rewriting an earlier message invalidates preserved thinking.
- `layers.py` already has `ShadowSentinel` (layer 3 of the first six, early termination): observe-only, reads a
  stream's tail for closing-code-fence novelty, and skips a stream that contains a `tool_use` block
  (`layers.py:283-451`). It is the only early-termination code on `dev`.
- `task_class.classify(body)` returns a report over the last user turn (`summarize`, `explain`, `review`,
  `code_fix`, `code_gen`, `default`). The code classes are marked correctness-critical: layers leave them alone.
- `session` reaches the layers as `request.headers.get("x-session-id") or ""` (`app.py:1034` and `:1507`).
  A request with no header has the empty session. Whether a Claude Code sub-agent sends its own
  `x-session-id` is NOT read.
- Tests live in `cli/assets/gateway/tests/` (`test_more_layers.py`, `test_more_layers_order.py`,
  `test_layer_kit.py`, `test_features.py` and one file per layer). `scripts/traffic_analysis.py` measures real
  traffic from the local store.
- `layer_events` rows written through `record_event` carry `tokens_avoided`, `tokens_spent`, `token_class`,
  `basis` and `detail`. **CORRECTED 2026-12-21: the table DOES have a dollar column.** `Metrics.record_layer_event`
  (`metrics.py` about lines 745 to 812) stores `dollars_avoided`, valued on write from `model`, `tokens_avoided`
  and `token_class` (`cache_read` or `in_tok`), NULL when the model is not in the catalog. The `partial_eval`
  lane found it; the calls read in `more_layers.py:94-97` simply do not pass dollars.

## 2. Sibling work already in flight (observed 0 commits, inferred scope)

Ten worktrees under `.claude/worktrees/` on `claude/layer-*` branches were listed with no commits, plus the
six of batch B. Names: `rewrite`, `toolsubset`, `prune`, `race`, `patterns`, `quota`, `structured-output`,
`external-memory`, `incremental-tools`, `template-select`. They write the same files you will. Before step
one and again before your PR, run `git -C <that worktree> log origin/dev..HEAD --stat` and read what exists.
Reuse what has landed on `origin/dev`; never copy from an unmerged branch; record each overlap in your doc.

| Your layer | Overlaps (inferred) | The boundary you must state |
|---|---|---|
| 1 `partial_eval` | `rewrite` (non-LLM compression of text), `incremental-tools` | Yours changes code only, by evaluation, never prose. |
| 2 `depth_limit` | batch B `elide` (predictive tool elision), `quota`, `incremental-tools` | Yours reads loop depth and progress; `elide` reads repeated identical calls. |
| 3 `prefix_fork` | shipped `hoist`, `delta`, `cache_prefix`; `toolsubset` (tools sit in the prefix) | Yours is cross-session identity of a prefix; they place one breakpoint inside one session. |
| 4 `branch_prune` | `prune` (importance-weighted history pruning), shipped trim (`context_management`), batch B `resize` | Yours drops abandoned branches only; theirs scores every turn. |
| 5 `short_answer` | batch B `constrain`, `structured-output`, `template-select`, shipped `budget` | If a sibling covers your whole mechanism, stop and report; do not build a copy. |
| 6 `early_exit` | shipped `ShadowSentinel`, batch B `validate`, `race` | Yours decides at the loop (between requests); the sentinel watches one stream. |

**Batch D** (`2026-12-21-ast-diff-set-*`: `ast_diff`, `relevance_decay`, `multi_probe`, `dead_code`,
`substring_hoist`, `pre_inject`) landed after the table above was drafted. Added overlaps (inferred):
`partial_eval` with `dead_code` (dead branches and redundant assignments are the same ground; state who owns
which, and fold nothing `dead_code` already removes) and with `ast_diff`; `depth_limit` with `pre_inject` and
`elide` (all three predict what the tool loop does next: agree one predictor, or defer); `prefix_fork` with
`substring_hoist` (session text) and `hoist`; `branch_prune` with `relevance_decay` (a scorer you may reuse once
it has landed, never before); `early_exit` with `multi_probe` (first-success cancel). If a sibling already
covers your whole mechanism, stop and report to the dispatcher.

## 3. Collision rules (the same as batches A, B and D, restated for your names)

Layer names, one per layer, equal to the module name: `partial_eval`, `depth_limit`, `prefix_fork`,
`branch_prune`, `short_answer`, `early_exit`.

| Place | Rule |
|---|---|
| `layer_kit.LAYERS` | Add your own name in a tiny last commit rebased on `origin/dev`, one name per line (reformat the tuple to one name per line only if it is still on one line, and keep everyone else's). On a conflict keep both. Until then your code takes the mode as an argument and tests it directly. |
| `more_layers.apply_more` | Only a layer that transforms the request body is a stage. Fixed order for ALL batches (batch D's `dead_code`, `ast_diff` and `substring_hoist` included): `rewrite`, `dead_code`, `partial_eval`, `ast_diff`, `toolsubset`, `prune`, `branch_prune`, `substring_hoist`, then `hoist`, `delta`, then `budget`, then `short_answer`, then observers (`prefetch`, `prefix_fork`). Reason: strip, then evaluate, then diff, then drop abandoned branches, and the cache layers see the final text. `depth_limit` and `early_exit` act on the loop or the response, so they are a library plus a handler seam and never a body stage. Land the library, tests and doc first; the wiring is its own small commit or PR, rebased on `origin/dev` right before it. |
| `features.py` | Append one `Feature(...)` row in the same PR, `wired=False` until something calls the layer (a switch for an uncalled layer does nothing and is refused), and `proof=` says what is not measured. Owner rule 2026-12-20: every net-new token-saving feature gets an admin on/off control. |
| `app.py` handlers, `_forward` | Not yours (board hard rule 1: the decide-path owner is `local_10d3b300`). Deliver a `git apply` patch plus a cover note under `docs/infra-savings/` the way earlier seams did. |
| `cli/src/peek/tagline.js`, `dashboard.html` | Not edited in v1. Your layer logs `tokens_avoided` and a price basis so a reader can derive dollars; one follow-up owned by the dispatcher renders both categories, separately from routing savings. |
| `router.py`, `fingerprints_*.py`, effort code | Never edit. Choose models only through the router's existing public functions or the catalog. |
| `docs/alignment/...board.md` | Add and update only your own row; commit that file alone. |

## 4. Rules every layer follows

1. **Prefix stability.** The client re-sends its original history every turn. A layer that changes the request
   must give the same output for the same input on every later turn (memoize by content hash, in memory, bounded),
   or it moves the cached prefix and costs more than it saves. Cache reads are 98.2% of input tokens and 76.3% of
   input spend (batch A survey, section 3).
2. **Net accounting.** `tokens_avoided` is net of any cache write or miss the change causes; a net loss goes in
   `tokens_spent`. An estimate names its basis; a figure the gateway did not measure is stored as unknown.
   **Dollars:** the spec asks for tokens and dollars as distinct categories. `layer_events.dollars_avoided`
   exists (section 1, corrected 2026-12-21) and `record_layer_event` values it on write. Pass the model and the
   `token_class` that matches what the saving is, do NOT add a column and do NOT derive dollars in a reader, and say
   which `token_class` you chose and why. NULL means the model is not in the catalog: unknown, never 0.
3. **Shadow first.** `shadow` records what the layer would have done and never changes the request; it is also
   the control group. Nothing defaults to `on`. The kill switch is the existing `CHEAPER_LAYER_<NAME>`,
   `CHEAPER_LAYERS_DISABLE` and `x-cheaper-layers-off`.
4. **Never raise, fail closed.** A fault leaves the caller's own body unchanged and is counted.
5. **Latency.** p95 added to the critical path under 200 ms, measured with `layer_kit.timed`, reported.
6. **No prompt text stored.** Ledgers, counters and logs hold counts, hashes and sizes. The spec's "local cache"
   and "local transcript store" are an in-memory, bounded memo in v1: the owner's question on prompts on disk
   (six-layer feasibility, section 8) is open, so nothing derived from a prompt goes to disk.
7. **Honest results.** Report what you measured against the real ledger or `scripts/traffic_analysis.py`, not what
   the spec expects. A layer whose measured ceiling is near zero is written up as such and stays off. "Not
   possible as specified" is an acceptable result for a feasibility doc.

## 5. Premise checks for step zero (all inferred until you check them)

- **1 `partial_eval`.** Code mostly arrives in `tool_result` file reads (inferred; measure it). A folded file read
  breaks a harness's exact-match edit, because the model copies `old_string` from what it was shown. A proxy gives
  the model no way to "request the original". So cover only code the client typed into a user `text` block, or
  prove the harness cannot be hurt, and never fold a `tool_result` by default. Output must be deterministic and
  memoized or it moves the cached prefix. State which languages you cover; a language-independent folder is not
  realistic, so a pure-literal Python fold may be the honest v1. Folding must preserve behaviour: leave anything
  with a call, an attribute access or an unresolved name. Measure how many real tokens could fold at all.
- **2 `depth_limit`.** The loop and tool execution live in the client. The gateway sees one request at a time and
  can only observe it or alter it. Removing `tools` or setting `tool_choice` changes the cached prefix, so it is
  not free. "Advisory to the tool-execution path" has no wire form: say what the advice is and who reads it.
  v1 is a pure decision library (depth from the trailing `tool_use` / `tool_result` rounds, progress from tool-
  result novelty and completion phrases) plus shadow counters. Acting on a request is a handler seam (rule 1).
- **3 `prefix_fork`.** Nothing can be sent "by reference". Byte-identical prefixes already share the provider
  cache when the breakpoints line up. Before claiming a saving, read `cache_prefix.py`, `hoist.py` and
  `delta_context.py`: the possible new lever is detecting that two sessions share a prefix and aligning their
  breakpoints, or warming it once. Whether sub-agents send distinct `x-session-id` values is unread. Phase two.
- **4 `branch_prune`.** The gateway sees a linear `messages` array: no branch structure and no transcript store.
  "Branch" has to be defined from the array (a run of turns whose tool results are never referenced later).
  The same constraint as `prune` applies: dropping a middle turn moves the prefix, so prune only when the cache is
  cold (inter-call gap past 300 s) or with memoized, append-only decisions. Never drop an unmatched
  `tool_use`/`tool_result` pair, a user directive, an error or an open item. Replace with a deterministic one-line
  marker, not an LLM summary. State the boundary with `prune` and with provider-native clearing.
- **5 `short_answer`.** There is no local decoding, so "constrained locally" means a request-side hint, stop
  sequences or prefill, whichever the provider docs allow (verify against the docs, do not recall). Sibling
  `structured-output` and `template-select` threads are live and batch B has `constrain`. The earlier feasibility
  doc found that `max_tokens` caps waste billed turns, so never lower `max_tokens`. Stop sequences end the output
  but the tokens up to the stop are billed. Measure class frequency and typical output length with
  `scripts/traffic_analysis.py` first; a near-zero ceiling is a valid result. Correctness classes are left alone.
- **6 `early_exit`.** "Exit the loop and return the best result so far" is the client's decision, not the
  gateway's. The gateway can only see that a request arrived and how the previous ones went. Returning a
  synthetic final answer from the gateway fabricates a model response: do not. v1 is a pure decision library plus
  shadow ("would have advised stopping at step N"), reading the same novelty signal the shipped sentinel reads.
  Define the boundary with `ShadowSentinel`. Phase two.

## 6. Phases and merge order

Spec section 7. Wave 1: layers 1 and 2. Wave 2: layers 4 and 5. Phase two: layers 3 and 6. All six threads
start together because there are six; a phase-two thread ends at its step-zero feasibility doc and a shadow-only
library, and wires nothing. Every thread writes the step-zero doc first, then code.

**Merge policy.** Open a PR to `dev`. Do not merge your own PR: the dispatcher reports it ready and the owner
decides, in wave order. After it merges, remove your worktree and branch yourself.

## 7. Definition of done for each thread

- Step-zero doc, then code; tests that fail without the change; a mutation check (revert or break the line the
  assertion reads and see the named test go red). Names: `cli/assets/gateway/app/<layer>.py`,
  `cli/assets/gateway/tests/test_<layer>.py`, `docs/infra-savings/2026-12-21-layers-c-<layer>.md`.
- The doc records what the layer does, why, what it affects, and what is unverified, plus the overlap boundary
  from section 2 and the result of each premise check in section 5.
- Gateway pytest through heavy-run with `--local --reason "<why>"` (the remote hosts lack pytest), explicit
  paths chosen by blast radius, never the whole suite. Set `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run`.
- Your own board row and a Process-deviation row for any lock-step phase you skip.
- A worktree off `origin/dev`, sparse, under `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/<task>`
  (load the `lean-worktrees` skill first). Never edit the main checkout.
- End the last message with `LANE DONE` only when the PR is open, CI is read back, the doc is on the branch,
  the board row is updated and nothing is left unreported. Otherwise end with `LANE OPEN: <what is left>`.
