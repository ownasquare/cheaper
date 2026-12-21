# Constant-propagation set: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-20 (Pacific) against `origin/dev` `d2b7609`, before the six sub-threads
started. Spec: `docs/infra-savings/2026-12-21-constprop-set-spec.md`. **observed** means I read it in git or a
worktree this session; **relayed** means a sibling survey or the board says it and I did not re-read the code;
**inferred** means not checked, so verify it in your step zero. A grep that matched nothing is written "my grep did
not match", never "there is no X".

Read first, they apply to you unchanged: `2026-12-20-net-new-layers-survey.md` (sections 1 to 3 and 5),
`2026-12-21-layers-c-survey.md` (sections 3 to 7, the fullest rule set), `2026-12-21-code-text-set-survey.md`
(section 4, point 1: code the model must quote back), `2026-12-21-import-prune-set-survey.md` (the "earlier spec owns
the mechanism" rule) and `2026-12-21-dead-branch-set-survey.md`, plus `2026-12-21-step-one-traffic-measurement.md`.

## 1. What the code shows

- **observed** `layer_kit.LAYERS` is one line of six names (`prefetch, budget, delta, cascade, hoist, decompose`);
  `layer_mode()` returns `off` for any other name. Switches: `CHEAPER_LAYER_<NAME>`, `CHEAPER_LAYERS_DISABLE`, header
  `x-cheaper-layers-off`. `more_layers.apply_more(...)` returns `(body, headers, on_complete)`, acts for the
  `anthropic` family only, and today runs hoist, delta, budget, prefetch.
- **observed** None of `const_prop`, `max_tokens_adapt`, `dup_line`, `tool_compress`, `eviction_predict` or
  `fmt_simplify` exists as a module on `origin/dev` (`ls-tree` of `cli/assets/gateway/app`), and my keyword greps over
  `docs` and `cli` for the six ideas matched nothing relevant. Positive control: `layer_events` matched 19 files. None
  of the siblings named below has a module on `origin/dev` either: all are branches or worktrees.
- **observed** `output_budget.py` (shipped `budget`) states, quoting the provider's guidance read 2026-12-21, that
  lowering `max_tokens` "saves nothing": `max_tokens` "caps a single response, invisibly to the model, so lowering it
  does not make the model economize. The turns that needed the room are discarded and still billed." It sends a
  brevity hint instead and never touches `max_tokens`. Row 71 of the board (`midstream_cap`) reached the same result:
  a request is fixed once sent.
- **observed** `layers.py` holds the shipped trim: the provider-native `clear_tool_uses_20250919` edit, trigger
  100,000 input tokens, keep 3 tool uses. It clears whole OLD tool results provider-side; it does not shrink one.
- **observed** `task_class.CLASSES` = summarize, explain, review, code_fix, code_gen, plus `default`; `code_fix` and
  `code_gen` are `CRITICAL`, so layers leave them alone. Whatever the classifier does not match is `default`.
- **relayed** `layer_events` already keeps `dollars_avoided` apart from routing savings: `Metrics.record_layer_event(
  layer, *, tokens_avoided, tokens_spent, calls_avoided, model, token_class, request_id, session, basis, detail, ts)`
  values dollars itself. A layer passes tokens, a `token_class` and a `basis`, never a price. `layer_kit.est_tokens(
  chars)` is `chars / 3.5 + 1`, "deliberately high"; there is no tokenizer (dead-branch survey section 1).
- **observed** Sibling worktrees at 0 commits ahead unless noted: `layer-partial-eval`, `layer-dead-code` (1 ahead),
  `layer-relevance-decay`, `layer-substring-hoist`, `layer-incremental-tools`, `layer-tool-result-reuse`,
  `layer-prune`, `layer-packing`, `nonllm-compress` (one untracked file, `scripts/tool_result_share.py`, unread: it is
  someone's measurement of tool-result share, so do not rebuild it, ask). Sessions that own the nearest siblings:
  `partial_eval` `local_5c6f550b`, `const_fold` `local_93798b1f`, `dead_code` `local_84856826`, `relevance_decay`
  `local_f89fbb7b`, `substring_hoist` `local_92bb5367`, `docstring_compress` `local_b7fdfcb8`, `elide`
  `local_513f362f`, `prune` `local_37a5bf23`, `tool-result-reuse` `local_a109910a`, `midstream_cap` `local_484a3dff`,
  `stop_opt` `local_61879b3f`. Message one only to settle a boundary, once; never to report progress.

## 2. Overlap, with the dispatcher's verdict (inferred from the sibling specs; your step zero confirms or refutes)

| Your layer | Sibling | What the sibling says | Verdict |
|---|---|---|---|
| 1 `const_prop` | layers-c `partial_eval` (spec 1.2), import-prune `const_fold` (spec 4.2, which takes `partial_eval`'s slot) | `partial_eval`: "expressions that evaluate to constants, dead branches, and redundant assignments are replaced with their results". `const_fold`: pure constant sub-expressions replaced by their result | **Near-duplicate.** Substituting a known literal into later uses is the first thing a partial evaluator does. The import-prune survey already calls `const_fold` a strict duplicate of `partial_eval`. If `partial_eval` propagates, stop: boundary doc, no code |
| 2 `max_tokens_adapt` | shipped `budget`, `midstream_cap`, `stop_opt`, `short_answer`, `early_exit` | the repo's own doc says a lower `max_tokens` saves nothing and discards the turns that needed the room | **Premise contradicted by an observed source.** Measurement and feasibility only; never writes `max_tokens` in `on` |
| 3 `dup_line` | `substring_hoist` (repeated substrings across blocks), `tokenizer_norm` (whitespace), `request_collapse` (whole requests) | none collapses a run of identical consecutive lines | **Unclaimed ground** (inferred). The one layer of the six with a clear slice |
| 4 `tool_compress` | `incremental-tools` (slice by manifest), `tool-result-reuse`, `elide`, `pre_inject`, `schema_delta` (JSON payloads), `prune`, shipped trim, `nonllm-compress` | each decides whether or which part of a tool result is sent; the trim clears whole old results | **Partial.** Yours is by-type shrinking of ONE result. "Large objects to keys plus a size note" is `schema_delta`'s ground: agree who owns JSON |
| 5 `eviction_predict` | `relevance_decay` (age-based decay), `prune`, `context_pack` (scorer), `preflight_budget`, shipped trim | scorers and pruners over the same message array | **Overlaps three scorers.** Its own spec says it is "advisory to the existing pruning layers": it is a feature, not a layer, unless reference frequency differs from age |
| 6 `fmt_simplify` | `const_fold` (spec 4.2: "simple arithmetic or string expressions"), `partial_eval`; `template_select` is a homonym | a literal string expression folds to its result | **Subset of `const_fold`** for literal arguments. Not `template_select`, which is prompt templates: never touch it |

**Rule: the earlier spec owns the mechanism.** You build only the slice no earlier layer covers. If nothing is left,
your deliverable is a one-page boundary doc with the evidence, your board row, and `LANE DONE`; no code. That is a
valid result, not a failure. Before step one and again before your PR run `git fetch`, `git grep` your module name
and the sibling's on `origin/dev`, and `git -C <worktree> log origin/dev..HEAD --stat` on each sibling worktree.
Read sibling worktrees only: never edit, commit in or remove one. Reuse only what has landed on `origin/dev`.

## 3. Collision rules (the earlier surveys' rules, restated for your names)

Layer names equal module names: `const_prop`, `max_tokens_adapt`, `dup_line`, `tool_compress`, `eviction_predict`,
`fmt_simplify`.

| Place | Rule |
|---|---|
| `layer_kit.LAYERS` | Add your name in a tiny last commit rebased on `origin/dev`, one name per line; on a conflict keep both. Appending is NOT one line: it breaks `test_layer_kit.py:30-31`, `test_features.py:53` and `test_layers_endpoint.py:61` (board row for `template_select`), and `features.py` needs an entry. Until then take the mode as an argument and test it directly |
| `apply_more` stages | Body stages are `const_prop`, `fmt_simplify`, `tool_compress`, `dup_line`. Order, after whatever landed first of the batch-C fixed order: `const_prop` just before the evaluator slot (`partial_eval` or `const_fold`, so it folds what propagation exposed), `fmt_simplify` just after it, then `tool_compress`, then `dup_line` (after `branch_prune`, before `substring_hoist`; `dup_line` collapses what `tool_compress` leaves). `max_tokens_adapt` sets a request parameter and would run after `budget`, but it is shadow only. `eviction_predict` has no stage: a function `prune`, `relevance_decay` or `context_pack` may call. Follow whichever order landed first and record it. Land library, tests and doc first; wiring is its own small PR |
| one parser, one run-finder | Two threads must not both parse the same blocks. `const_prop` and `fmt_simplify` share one stdlib-`ast` walker (and import `partial_eval`'s or `const_fold`'s if it has landed). `dup_line` owns run detection; `tool_compress` imports it for logs and does not carry a second copy. The later thread imports the earlier one's function |
| `features.py` | One `Feature(...)` row each, `wired=False` until something calls it; `proof=` says what is not measured. Owner rule 2026-12-20: every net-new token-saving feature gets an admin on/off control |
| `app.py`, `_forward` | Not yours (board hard rule 1: `decide`-path owner `local_10d3b300`). A `git apply` patch plus a cover note under `docs/infra-savings/` |
| `tagline.js`, `dashboard.html` | Not edited in v1. Spec section 7 wants tokens and dollars avoided in the tagline and dashboard: one follow-up the dispatcher owns after two layers log cleanly. Never add layer savings to routing savings |
| `router.py`, `fingerprints_*`, effort code | Never edit |
| full-fidelity marker | Spec guardrails say "marked as literal", "needing full fidelity" and "needing to remain symbolic". No marker exists. Reuse `x-cheaper-literal` if a sibling landed it, else propose it in one place and say so |

## 4. Premise checks (all inferred until you check them)

- **Everywhere: code or output the model must quote back.** A harness edits a file by exact match on text it copied
  from a `tool_result`. The spec says "the original stays in the local cache", but the gateway runs no tool loop, so
  the model cannot ask for it. Any rewrite of a block the model may later edit (a file read) must be shown harmless
  or stay off that block. Read-tool output carries line-number prefixes, so a removed line shifts every number below
  it, and two identical source lines never have identical prefixed text: say how you handle that.
- **Prefix stability and net tokens.** The client re-sends its original history every turn. Output must be a pure
  function of the block's content (memoize by hash) or the cached prefix moves; cache reads are 98.2% of input tokens
  and 76.3% of input spend (relayed, step one). Report net tokens (saved minus any growth), never gross.
- **`const_prop`.** Python only, by stdlib `ast`; other languages are a shadow count at most. Replace a use only when
  the literal is SHORTER than the name by `est_tokens` (`TIMEOUT` to `30` shrinks, `DEFAULT_GREETING` to a 40-character
  string grows). A fragment cannot show that a name is unreferenced "outside the block", so v1 never deletes the
  assignment, and then the saving is per use only. Scope hazards: `global`, `nonlocal`, a loop or branch that
  reassigns, augmented assignment, `del`, comprehension and class scopes, `exec`, closures. Measure foldable uses over
  this repo's own Python with `ast` first; expect near zero and say so.
- **`max_tokens_adapt`.** A 90th-percentile cap truncates about one response in ten BY CONSTRUCTION, and a truncated
  turn is discarded and billed (the shipped doc above). So the honest numbers are the would-have-capped rate and the
  output tokens those turns spent. The classifier leaves most traffic in `default` (inferred; measure the class
  share), and unknown classes keep the default, so reach is small. Never raise a client's own lower value. v1:
  a pure percentile estimator, a shadow counter, and a doc that states the harm rate. A cap that writes `max_tokens`
  needs the owner's decision first; consider feeding `budget`'s per-class hint target instead (a hint, not a cap).
- **`dup_line`.** Runs of three or more identical lines of 10 or more characters. Logs, repeated warnings and test
  output repeat; code rarely does, so measure by block type from fixtures. The count marker must not look like content
  and must be deterministic. Skip fenced code the model may edit. A skipped short line (`}`, a blank) breaks a run:
  say whether it also ends one.
- **`tool_compress`.** Tool name and arguments sit in the earlier `tool_use` of the same request (inferred; confirm),
  so type can come from content and tool name, never from a model. Lossy by design: first N and last M of a list, keys
  of an object, error and warning lines of a log all drop the part a later step may need, and the gateway cannot
  fetch it (no tool loop). A re-run of the tool costs more than the saving, so default deny: an allowlist of
  idempotent read-only tools and types, and the marker must say how many items were omitted. Never compress a file
  read. Spec guardrail: under 200 tokens is skipped. Ask `nonllm-compress` for `tool_result_share.py` before measuring
  your own tool-result share.
- **`eviction_predict` (phase two).** "Referenced" needs a definition without a model: identifier or path overlap with
  later turns, the same signal `relevance_decay` likely uses. Evicting a block in the middle of history rewrites every
  byte after it and invalidates the cached prefix, so the net saving has to include the cache re-write; read the rates
  from `pricing.py`, do not recall them. Advisory only, in-memory per session, never on disk. Needs frequency tracking
  across turns, which does not exist (spec 7): library plus shadow numbers, nothing wired.
- **`fmt_simplify`.** Code format strings only: `str.format`, `%`, f-strings and literal concatenation with literal
  arguments. A fold can grow the text (`"ab" * 50`), so substitute only when shorter by `est_tokens`. A resolved
  literal is no longer greppable as the template. Expect a ceiling near zero; "fold into `const_fold`" is a valid result.

## 5. Phases

Phase one, per spec section 7: `dup_line`, `const_prop`, `fmt_simplify`; the last two start with the section 2
boundary check and may end as "fold into the sibling". Phase one-b: `tool_compress`, `max_tokens_adapt` (the second
ends at a measurement doc and a shadow estimator). Phase two: `eviction_predict` (feasibility doc plus a shadow
library). All six ship off by default and `shadow` never changes a request. Several may end without a wired layer.

**Owner decisions pending:** (1) the spec's "original stays in the local cache": v1 keeps nothing on disk, and the
model cannot fetch it anyway; (2) whether any `max_tokens` write is ever acceptable; (3) whether `const_prop` and
`fmt_simplify` are folded into `partial_eval` and `const_fold` before anyone builds them.

## 6. Definition of done

- Step-zero doc first, then code. Tests that fail without the change; a mutation check (break the line the assertion
  reads and see the named test go red); kill switches tested (env, header); p95 measured with `layer_kit.timed`.
- Files: `cli/assets/gateway/app/<layer>.py`, `cli/assets/gateway/tests/test_<layer>.py` and
  `docs/infra-savings/2026-12-21-constprop-set-<layer>.md` (what it does, why, what it touches, the section 2
  boundary, each section 4 check's result, what is unverified).
- Pytest through heavy-run with `--local --reason "<why>"` (the remote hosts lack pytest), explicit paths chosen by
  blast radius, `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run`, and read the summary line unpiped.
- No raw transcripts: measure from fixtures, this repo's own sources and `shadow` counts. Anything on disk needs the
  owner's privacy sign-off.
- Your board row, and a Process-deviation row for any lock-step phase you skip. Work only in your own sparse worktree
  off `origin/dev`; load the `lean-worktrees` skill; never edit the main checkout. Start every session with
  `git fetch origin dev` and read these docs with `git show origin/dev:<path>`.
- Open a PR to `dev`. Do not merge your own PR. Remove your worktree once it is contained in `origin/dev`. End the last
  message with `LANE DONE` only when the PR is open (or the boundary doc is on `origin/dev`), CI is read back, the board
  row is updated and nothing is left unreported; otherwise `LANE OPEN: <what is left>`.
