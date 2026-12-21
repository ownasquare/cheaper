# Import-prune set: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-20 (Pacific) against `origin/dev` `6ddf6d8`, before the six sub-threads
started. Spec: `docs/infra-savings/2026-12-21-import-prune-set-spec.md`. **observed** means I read it on `origin/dev`
this session; **relayed** means a sibling survey or the board says it and I did not re-read the code; **inferred** means
not checked, so verify it in your step zero.

Read first, they apply to you unchanged: `2026-12-20-net-new-layers-survey.md` (sections 1 to 3 and 5: the seam shape,
shared lines, prefix stability, net accounting, shadow first, never raise, latency, no prompt text stored, honest
results, definition of done), `2026-12-21-unique-layers-survey.md`, `2026-12-21-layers-c-survey.md` (its sections 3 to 7
are the fullest rule set) and `2026-12-21-ast-diff-set-survey.md`. Also `2026-12-21-step-one-traffic-measurement.md`.

## 1. Overlap: every layer but one already has a named sibling (observed in the docs)

The spec says none of these was specified before. The sibling specs on `origin/dev` say otherwise.

| Your layer | Sibling (spec, worktree if any) | What the sibling says | Verdict |
|---|---|---|---|
| `import_prune` | AST set `dead_code` (`layer-dead-code-c6128b`) | its section 4.3 test is yours: an unused import is removed, a used one kept | **strict duplicate of its import half** |
| `const_fold` | layers-c `partial_eval` (layer 1) | "changes code only, by evaluation"; a pure-literal Python fold is the honest v1 | **strict duplicate for code**; prose arithmetic is the only remainder |
| `diff_context` | AST set `ast_diff` (`layer-ast-diff-4c8903`), `incremental-tools`, `tool-result-reuse` | diff against the earlier block in the same request | same sound form; yours is the language-agnostic line diff |
| `context_pack` | `prune`, AST set `relevance_decay`, layers-c `branch_prune`, shipped trim | scorers and a pruner over the same array | overlaps three; yours is the scorer plus a packer |
| `result_fingerprint` | `tool-result-reuse`, `session-tool-share`, `request-collapse`, the response cache (six-layer layer 6) | exact reuse of a model or tool result | overlaps the response cache, which was measured (section 4) |
| `stop_opt` | layers-c `short_answer`, `structured-output`, shipped `budget` | request-side limits on output | partial: theirs is per task class, yours a per-vendor table |

Worktrees seen at `b128b26`, all 0 commits ahead of `origin/dev` (contents unread): 32 in all, including the three
AST-set ones, `layer-prune`, `layer-packing`, `layer-incremental-tools`, `layer-tool-result-reuse`, `layer-rewrite`,
`layer-structured-output` and the layers3 set (`nonllm-compress`, `request-collapse`, `session-tool-share`,
`skeleton-reuse`, `midstream-cap`, `success-bias`). No `partial_eval` or `short_answer` worktree existed yet.

**Rule: the earlier spec owns the mechanism.** You build only the slice no earlier layer covers. If nothing is left,
your deliverable is a one-page boundary doc with the evidence, your board row, and `LANE DONE`; no code. That is a
valid result, not a failure. Before step one and again before your PR run `git fetch`, `git grep` your module name and
the sibling's on `origin/dev`, and `git -C <worktree> log origin/dev..HEAD --stat`. Read sibling worktrees only: never
edit, commit in or remove one. If a sibling's PR lands first, reuse its function, or close yours with a comment that
keeps your evidence. Never copy from an unmerged branch.

## 2. What the code shows (observed unless marked)

- `layer_kit.py:43`: `LAYERS = ("prefetch", "budget", "delta", "cascade", "hoist", "decompose")` on one line, at
  `671fc74`. `layer_mode()` returns `off` for any name not in it.
- `apply_more(...)` returns `(body, headers, on_complete)`, acts for `family == "anthropic"` only, never raises, and
  runs hoist, delta, budget, prefetch (relayed from the AST and layers-c surveys).
- Nothing in `cli/assets/gateway/app` sets `stop_sequences` or a `stop` key: my grep matched `stop_reason` in four
  files (the positive control) and never those two.
- `x-cheaper-literal` does not exist: no match under `cli/assets` (positive control: `tokens_avoided` matched).
  `_fwd_headers` strips `x-cheaper-*`, so read a marker from `req_headers` (relayed, net-new survey section 1).
- **Dollars.** The sibling surveys disagree: the AST survey says `layer_events` has `dollars_avoided`, layers-c says no
  dollar column was seen. Observed: `metrics.py` contains `dollars_avoided` six times. Read `record_event` yourself,
  use the column if the call takes it, otherwise log tokens and the model and name the rate. Never change a schema.
- `delta_context.py` is cache-breakpoint placement, not a diff: it adds one `cache_control` marker and the wire bytes
  do not shrink (`more-layers-delta.md`). `diff_context.py` is a near-homonym: do not import or edit it.
- `result_fingerprint` has nothing to do with `fingerprints_*.py`, which are routing tables. Never touch those.
- No tree-sitter in the tree (relayed from the AST survey at `0b1894e`), so Python's stdlib `ast` is the only parser.

## 3. Collision rules (the same as the other batches, restated for your names)

Layer names equal to module names: `import_prune`, `diff_context`, `stop_opt`, `const_fold`, `result_fingerprint`,
`context_pack`.

| Place | Rule |
|---|---|
| `layer_kit.LAYERS` | Add your own name in a tiny last commit rebased on `origin/dev`. On a conflict keep both. Until then take the mode as an argument and test it directly. |
| `apply_more` stages | The layers-c order governs all batches. `const_fold` takes `partial_eval`'s slot, `import_prune` takes `dead_code`'s, `diff_context` takes `ast_diff`'s (strip first, diff next, then hoist). `stop_opt` sets a request parameter and runs after `budget`. `context_pack` is a scorer with no stage in v1. `result_fingerprint` skips a call, so it is a library plus a handler seam, never a body stage. Two threads must not both parse the same blocks: the later one imports the first one's analyzer. Wiring is its own small PR. |
| `features.py` | One `Feature(...)` row in the layer's PR, `wired=False` until something calls it, `proof=` says what is not measured. |
| `app.py`, `_forward` | Not yours (board rule 1). A `git apply` patch plus a cover note under `docs/infra-savings/`. |
| `tagline.js`, `dashboard.html` | Not edited. The dispatcher renders tokens and dollars once two layers log cleanly. |
| `router.py`, `fingerprints_*`, effort code | Never edit. |
| the full-fidelity marker | Propose `x-cheaper-literal` only if no sibling has; say so in your doc. |
| the board | Your own row only; commit that file alone with an explicit path. |

## 4. Premise checks (all inferred until you check them)

- **Everywhere: the exact-match edit hazard.** A harness edits a file by exact string match on text the model copied
  from a `tool_result`. The gateway runs no tool loop, so the model cannot "request the original" that the spec
  promises. Any rewrite of a file read (a pruned import, a folded constant, a diff in place of a file) must be shown
  harmless to a later edit, or stay off the blocks the model will edit. Line-number prefixes shift when a line goes.
  The output must be a pure function of the block's content (memoize by hash) or it moves the cached prefix: cache
  reads are 98.2% of input tokens (relayed, step one). Report net tokens, not gross.
- **import_prune.** Python only, by `ast`; anything else is a no-op. Unused is not provable: `__all__`, re-exports,
  `import a.b` side effects, star imports, `TYPE_CHECKING`, `getattr`, `importlib`, names used only in strings or
  annotations. A fragment cannot show that a name is unused "in the block". Measure the share of tokens that sit in
  import lines, from this repo's own sources and `git log -p`. A ceiling near zero is a result.
- **diff_context.** The base must be an earlier block in the SAME request: the model cannot see a gateway cache, and
  "restore on request" has no wire form. The sound form is a later read of the same path against an earlier one.
  Say how the model sees "unchanged" and test that an edit it then writes still matches the file. Agree one
  "same block earlier in the request" tracker with `ast_diff`, or defer to it.

- **stop_opt.** A stop sequence saves only the tokens the model would have emitted after it. A model that ends its own
  turn emits none, so the premise "providers continue after a complete answer" is unproven: measure `output_tokens`
  and `stop_reason` from the ledger first. A false stop truncates code or a tool-call argument and the gateway cannot
  undo it. Read the provider docs, do not recall them: the parameter name, the limit on the list, whether a match
  inside a tool call counts, whether it moves the cached prefix. Merge with a client's list, never replace it.
  Observing the stream tail is a handler seam. Phase two.
- **const_fold.** Same hazard as `partial_eval` (layers-c survey section 5, item 1). A fold can GROW the text
  (`2**40`, `"ab" * 50`), so fold only when the result is shorter by the layer's own estimator. Leave anything with a
  call, an attribute or an unresolved name. Measure foldable nodes over this repo's Python with `ast` first; expect
  near zero, and say so.

- **result_fingerprint.** The gateway cannot skip a tool call: the harness runs tools. Skipping a MODEL call is the
  response cache, layer 6 of the six-layer plan: stalled, default off, it needs a handler hook that answers before
  the upstream call (not built) and the owner's answer on prompts on disk. Already measured (relayed, step one): exact
  duplicates are a flagged ceiling of 0.45% of calls within a session and 8.3% across sessions, with a chance-corrected
  cross-session rate near 0.08%. Do not re-measure. A model call is not pure: the key must include model, system,
  tools, messages and sampling parameters. The likely deliverable is the key function shared with the cache port, or
  "fold into the response cache".
- **context_pack.** The gateway does not assemble context (decision log, 2026-12-21): it sees a finished `messages`
  array. Dropping or replacing a block moves the prefix and can orphan a `tool_use` or `tool_result` (inferred; read
  the provider docs). No "explicitly required" marker exists. "Prior success correlation" needs outcome data, and the
  learning store records nothing by default. Near the window limit the client's compaction and the shipped trim
  already act. v1 is a pure scorer plus shadow numbers for `prune` to consume. Phase two.

## 5. Content, privacy and phases

- **No raw transcripts.** Never read session transcripts or harness history to measure a ceiling. Use fixtures and this
  repo's own `git log -p`. Live traffic is measured in `shadow` as counts and sizes only. A cache is in memory,
  bounded and per process; anything on disk needs the owner's privacy sign-off.
- **Phases** (spec section 7, with the premise gates above). Phase one: `import_prune`, `const_fold`; each starts with
  the boundary check and may end as "fold into the sibling". Phase one-b: `diff_context`, `result_fingerprint`. Phase
  two: `stop_opt`, `context_pack`, which end at a feasibility doc and a shadow-only library and wire nothing. All six
  ship off by default and must not change a request in `shadow`.

## 6. Definition of done

- Step-zero doc first, then code. Tests that fail without the change; a mutation check (break the line the assertion
  reads and see the named test go red); kill switches tested (env, header); p95 measured with `layer_kit.timed`.
- Files: `cli/assets/gateway/app/<layer>.py`, `cli/assets/gateway/tests/test_<layer>.py` and
  `docs/infra-savings/2026-12-21-import-prune-set-<layer>.md`, which records what it does, why, what it touches, the
  section 1 boundary, the result of each section 4 check, and what is unverified.
- Pytest through heavy-run with `--local --reason "<why>"` (the remote hosts lack pytest), explicit paths chosen by
  blast radius, `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run`, and read the summary line unpiped.
- Your board row, and a Process-deviation row for any lock-step phase you skip. Work only in your own worktree off
  `origin/dev`; load the `lean-worktrees` skill; never edit the main checkout.
- Open a PR to `dev`. Do not merge your own PR; the owner decides. Remove your worktree once it is contained in
  `origin/dev`. End the last message with `LANE DONE` only when the PR is open (or the boundary doc is on `origin/dev`),
  CI is read back, the board row is updated and nothing is left unreported; otherwise `LANE OPEN: <what is left>`.
