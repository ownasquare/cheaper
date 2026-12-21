# Dict-expand set: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-21 against `origin/dev` `5cf5a35` (code, read in a sparse worktree) and
`c540ffc` (docs, fetched later). Spec: `docs/infra-savings/2026-12-21-dict-expand-set-spec.md`. **observed** means
read in git or in the provider docs on that date; **inferred** means not checked, so verify it in your step zero.
**Not run:** no test, no layer code and no measurement ran in this thread.

Read first, they apply to you unchanged: `docs/infra-savings/2026-12-20-net-new-layers-survey.md` (sections 1 to 3
and 5), `2026-12-21-layers-c-survey.md` (sections 3 to 7), `2026-12-21-code-text-set-survey.md` (section 4, point 1:
code the model must quote back) and `2026-12-21-fragment-set-survey.md` (section 5, point 3: the `temp_adapt`
premise). They fix the seam shape, prefix stability, net accounting, shadow first, never raise, latency, no prompt
text stored, honest results and the definition of done. This survey does not repeat them; it records what is
specific to these six.

## 1. What the code shows (observed, `origin/dev` `5cf5a35`)

- `apply_more(body, headers, *, req_headers, session, model, record_event, family, env)` returns
  `(body, headers, on_complete)`, acts only for `family == "anthropic"` and a dict body, and isolates each stage's
  fault. Its stages today are the cache layers (hoist, delta), budget and the prefetch observer. **No stage rewrites
  text already in the history.** `layer_kit.append_to_last_user` appends one block to the last user turn and keeps
  every earlier object, "so a provider cache prefix is untouched" (`layer_kit.py`, near line 271).
- `layers.py`, module header: a layer that rewrites earlier messages is unsafe on the models this product routes to,
  because the provider's preserved-thinking prefix check fails when `system`, `tools` or an earlier message changes
  after a thinking block was produced. So a body rewrite in this set (layers 1, 2, 4, 5, 6) must be a pure function
  of its own block and apply the same way on every request from the turn the block first appears.

- `layer_kit.LAYERS` (line 43) lists six names; `layer_mode()` returns `off` for any other name, so a new layer is
  invisible until its name is added. `LATENCY_BUDGET_MS = 200.0`. `est_tokens(chars)` is `chars / 3.5 + 1`,
  "deliberately high"; there is no tokenizer.
- **No sampling parameter is read or written in the gateway.** My grep for `temperature|top_p|top_k` over
  `cli/assets/gateway/app/*.py` matched nothing; the same path glob matched `system` in `hoist.py` and
  `cache_prefix.py` (positive control). The gateway tests were not searched.
- `hoist.py` and `cache_prefix.py` only place `cache_control` breakpoints at the end of the head (tools, then
  system). `cache_prefix.py` reads `body["system"]` as a string or a block list. Neither reorders or rewrites text.
- None of `dict_expand`, `assert_extract`, `topk_adapt`, `method_collapse`, `msg_reorder` or `fstring_simplify`
  matches anywhere in the `origin/dev` tree (`git grep`, board file excluded; the same command matched `f-string` and
  `top-k` in other docs, so the query works). Sibling worktrees were not searched beyond the headings of the
  dispatcher drafts named in section 3.
- From the dead-branch survey, section 1, **not re-read by me:** `task_class.classify(body)` marks `code_fix` and
  `code_gen` correctness-critical; `features.py` takes one `Feature(...)` row per layer, `wired=False` until called;
  `layer_events` has a `dollars_avoided` column that `Metrics.record_layer_event` fills from a `token_class`.

## 2. What the provider documents say (observed, read 2026-12-21)

1. **Sampling parameters.** Migration guide to API version `2026-10-21`, "Sampling parameters are removed": a request
   that sends `temperature`, `top_p` or `top_k` returns a 400 error, even at the parameter's default value; "models
   that already accept only the defaults, such as Claude 4.7 and later models, sample as before".
2. **Cache prefix.** Page "Mid-conversation system messages and tool changes": the cache hashes the prefix in the
   order `tools`, `system`, `messages`, and a hit needs a byte-for-byte match up to the breakpoint. Any change to
   `system`, even appending a sentence, gives a different hash, and the request misses the cache for the system
   prompt and every cached message after it. The cache-safe way to add an instruction later is a `role: "system"`
   message appended at the end of `messages`.
3. **Preserved thinking.** Only the search snippet was read ("a change makes the thinking after it invalid"); the
   repo's own `layers.py` header states the same rule.

**Not read, so `unverified`:** which models accept `top_k` under API version `2023-06-01`; whether the served
non-Anthropic families (Qwen, Kimi, Gemini, Mistral, the OpenAI-compatible route) accept a top-k at all; the full
cache invalidation table.

## 3. Sibling work and the boundary each of you must state (inferred from specs and surveys; sibling code unread)

Landed spec docs: batches A to C, `ast-diff-set`, `code-text-set`, `import-prune-set`, `dead-branch-set`,
`constprop-set`, `fragment-set`. Dispatcher worktrees with unpushed drafts, only their headings read:
`dict-norm-dispatch` (dictionary key sorting and dedup, constant table extraction, output-length prior),
`layers-d-dispatch` (array literal truncation, function signature caching, stop-sequence extension) and
`intern-dispatch` (string internment, effort downgrade, numeric literal compression). Before step one and again
before your PR run `git -C <worktree> log origin/dev..HEAD --stat` on the ones you overlap. Read-only: never edit,
commit in or remove another thread's worktree. Reuse only what has landed.

| Layer | Overlaps | Verdict and the boundary you must state |
|---|---|---|
| 1 `dict_expand` | `partial_eval` (batch C 1.2), `const_fold`, fragment-set `loop_unroll` (same direction: code made longer to save reading), dict-norm layer 1 (same dict literals), `array_trunc` (opposite direction) | **Partial duplicate** of `loop_unroll` and `partial_eval`. Yours is only a comprehension over a constant source turned into a literal. If they cover it, stop and report. Agree with dict-norm who owns the dict-literal reader. |
| 2 `assert_extract` | `substring_hoist` and `boilerplate_extract` (a pointer table over repeated session text), dict-norm layer 2 and `signature` caching (both session-level tables), `var_elision`, `local_test_gen` | **Strict-duplicate risk** with the session-table mechanism. Yours is assertion-shaped patterns only. Name the one session table you share; do not build a second. |
| 3 `topk_adapt` | `temp_adapt` (fragment layer 3, "a request parameter set from a task class"), `topp_adapt` (multi-line set; its board row asks who owns sampling parameters, never two on one request), `max_tokens_adapt`, `budget`, `stop_opt` | **Same family as `temp_adapt` and `topp_adapt`:** three layers that would each write one sampling field. One classifier (`task_class.py`) and one writer, not three. Premise contradicted by a primary source (section 2, item 1): see section 5. |
| 4 `method_collapse` | `var_elision`, `dup_line`, `partial_eval` (redundant assignments), `result_fingerprint` | **Partial.** Binding a repeated call is common-subexpression elimination. If `var_elision` or `partial_eval` covers it, stop and report. |
| 5 `msg_reorder` | shipped `hoist` and `delta_context` (breakpoints only), `packing`, `context_pack`, `prune`, `relevance_decay` | Not a duplicate: it moves position, not tokens. Premise contradicted: see section 5. |
| 6 `fstring_simplify` | `fmt_simplify` (constprop layer 6: format strings with pure-constant arguments; its survey lists f-strings), `const_fold`, `partial_eval`, `const_prop` | **Strict duplicate of `fmt_simplify` as written.** A boundary doc unless step zero finds a slice it does not cover. Not `template_select`: never touch prompt templates. |

## 4. Collision rules (the earlier surveys' rules, plus these)

Layer names, one per layer, equal to the module name: `dict_expand`, `assert_extract`, `topk_adapt`,
`method_collapse`, `msg_reorder`, `fstring_simplify`.

| Place | Rule |
|---|---|
| `layer_kit.LAYERS` | Add your own name in a tiny last commit rebased on `origin/dev`, one name per line; on a conflict keep both. A bare append is reported by sibling rows to turn pinned tests red (`test_layer_kit.py`, `test_features.py`, `test_layers_endpoint.py`; **not run by me**). Until then your code takes the mode as an argument. |
| `apply_more` stages | Body transforms only; follow the fixed order the fragment survey recorded and whichever landed first. Yours: `dict_expand`, `method_collapse`, `fstring_simplify` after `partial_eval` or `const_fold` and before `ast_diff` (they reuse that analyzer, never a second parser); `assert_extract` right after `substring_hoist`; `msg_reorder`, if ever wired, right before `hoist` so the cache layers see the final order; `topk_adapt` is one request parameter after `budget`. |
| `features.py` | One `Feature(...)` row each, `wired=False` until something calls it; `proof=` says what is not measured. Owner rule: every net-new token-saving feature gets an admin on/off control. |
| `app.py`, `_forward`, any request-parameter write | Not yours (board hard rule 1). A `git apply` patch plus a cover note under `docs/infra-savings/`. `topk_adapt` ends here at best. |
| `tagline.js`, `dashboard.html` | Not edited in v1. Spec section 7 asks for tokens and dollars avoided as distinct categories: one follow-up after two layers log cleanly. Never add layer savings to routing savings. |
| `router.py`, `fingerprints_*`, effort code | Never edit. |
| the literal marker | Reuse `x-cheaper-literal` if a sibling landed it, else propose it and say so. |

## 5. Premise checks for step zero (inferred unless marked observed)

**Across 1, 2, 4 and 6: text the model must quote back.** These four rewrite code the model may copy into an edit.
A changed view that diverges from the file breaks a later exact-match edit, and the retry costs more than the
saving. v1 default scope is user `text` and `system` blocks, never a `tool_result` (where file contents arrive),
unless a shadow measurement shows how often a later `tool_use` input holds text that exists only in the original. A
layer whose ceiling is near zero ends at a doc. **"The original stays in the local cache" is not a recovery path:**
the model cannot ask a proxy for anything, so say in your doc what it honestly means (an in-memory measurement aid,
bounded, never on disk, per rule 6 of the earlier surveys).

1. **`dict_expand`.** Python only, through stdlib `ast`; no other parser is in the tree. "Compile-time constant
   source" needs a definition: a literal list, tuple, set or dict, `range(<int literals>)` or `.items()` of a
   literal dict, at most 5 items, with key and value built only from the loop variables and literals. Evaluate with
   a restricted AST walker, never `eval`. **The sign is the question.** A literal repeats every key and value once
   per item, while the comprehension states the rule once, so for small N the expansion may be longer. Compute
   `est_tokens` before and after on fixtures and on this repo's own `git log -p` text, and substitute only when the
   literal is shorter. A negative or zero ceiling is a valid, expected result; a loss goes in `tokens_spent`, never
   as 0 avoided. Line numbers shift and the result is not greppable as the comprehension. Skip on a parse failure.

2. **`assert_extract` (phase one-b).** Define "assertion pattern" without a model: the normalised AST of an `assert`
   statement or of a `self.assert*` or `expect(...)` call with names and literals abstracted. Python only (a JS
   `expect` is a shadow count at most). A "short call to the shared assertion" needs a helper definition the model
   can see in the same request, because the client may compact the first mention away; compute the break-even
   `n * (full - call) > definition` and count real repeats. "Session-level" needs a session key and, per the board,
   0 of 94 ledger rows carried `x-session-id` (not re-checked): shadow may key on the conversation anchor, and `on`
   needs the header or ends at a doc. Tests are exactly where the model writes `old_string`, so keep it to shadow
   until the quote-back rate is measured.
3. **`topk_adapt` (phase two).** (a) **Premise contradicted by an observed source** (section 2, item 1): at API
   version `2026-10-21` a request that sends `top_k` returns 400 even at the default, and Claude 4.7 and later accept
   only the default. So for the `anthropic` family there is nothing to lower. (b) The gateway has no sampling code
   (section 1), so any write is a handler edit: a patch and cover note only. (c) "Default reduction: 20, never below
   10" has no starting value: the provider default is no top-k cut, so "lower by 20" is undefined until a default per
   family is sourced. (d) "Producing longer or less direct output" is unproven and unmeasured; top-k bounds the
   candidate set, not the length. The only observable is output tokens per task class, shadow against `on`, with the
   confound `budget` has. (e) Whether any served non-Anthropic family accepts a top-k is `unverified`. Deliverable: a
   feasibility doc with a sourced verdict per served family, and a shadow library that classifies (reusing
   `task_class`, sharing the classifier with `temp_adapt`) and returns "would set k" without ever writing the field
   for `anthropic`. "Not possible as specified for Claude" is a valid result.

4. **`method_collapse`.** Whether a method is pure cannot be known from text, and the spec's "marked as having side
   effects" has no marker source. Use an allowlist of known-pure methods (for example `str.lower`, `str.strip`,
   `dict.keys`) on a receiver name that is not reassigned in the block, never a deny-list. The rewrite adds a
   binding the file does not contain, which is the quote-back and line-number hazard above. Break-even: the binding
   `r = x.m()` plus its name per use against the repeated call text; with three calls the saving is a handful of
   tokens (compute it with `est_tokens`, do not recall it). Python only, through `ast`. The real repeat rate inside
   one prompt block is unmeasured; build fixtures from `git log -p`. Expect a ceiling near zero.
5. **`msg_reorder` (phase two).** (a) **It saves no tokens by construction:** the same text in another order has the
   same count. The spec's motive is quality ("process less relevant material first"), not cost, so
   `tokens_avoided` stays None and no `layer_events` row is written. (b) **It costs money, from an observed source**
   (section 2, item 2): any change to `system`, order included, is a different prefix hash and the request misses
   the cache for `system` and every cached message after it. The step-one thread measured cache reads at 98.2% of
   input tokens and 76.3% of input spend (board). (c) A reorder keyed on a per-turn task class would change the
   order between turns and miss every time; only an order frozen from a session's first request is cache-safe.
   (d) The harness authors `system` and Cheaper owns a few hundred tokens of it (board, `template_select` row); the
   model attends to all of it, and a position effect on quality is unmeasured. (e) Editing `system` after a
   thinking block also invalidates later thinking (`layers.py` header). Deliverable: a feasibility doc and a
   shadow-only library that computes, per request, the cache cost the reorder would cause, and reports "never worth
   it" if that is what the numbers say. It never reaches `on`.
6. **`fstring_simplify`.** (a) Strict duplicate of `fmt_simplify` (section 3). (b) "Pure constant interpolation"
   means every expression inside the braces is a literal or arithmetic on literals (`f"{60 * 60}"`); a name bound
   elsewhere needs scope tracking, which is `const_prop`'s ground. (c) The 40-token floor is about 140 characters at
   `est_tokens`, so it excludes nearly every f-string; decide whether it applies to the string or to its block.
   (d) A fold can grow the text (`f"{'ab' * 50}"`): substitute only when shorter by `est_tokens`. The resolved
   literal is no longer greppable as the template. Expect a ceiling near zero; "fold into `fmt_simplify`" is a valid
   result and ends at a boundary doc.

## 6. Phases, merge policy and definition of done

The spec's section 7 puts `dict_expand`, `method_collapse` and `fstring_simplify` first, then `assert_extract` and
`topk_adapt`, and `msg_reorder` in phase two. The premise checks move two of those, so the dispatcher starts from:

- **Phase one** (library plus a sign measurement, shadow only): `dict_expand`, `method_collapse`.
- **Phase one-b:** `assert_extract`; `fstring_simplify` only if step zero finds a slice `fmt_simplify` does not
  cover, otherwise it ends at a boundary doc.
- **Phase two** (feasibility doc plus a shadow library, nothing wired): `topk_adapt`, `msg_reorder`.

All six start together, each writes its step-zero doc first, and all ship off by default. Several may honestly end at
a doc. Merge policy (the owner's rule, 2026-12-21, no exceptions): source, tests and docs are committed and pushed to
`origin/dev` first, the tests run only after that, and a PR is raised only after both (section 8). Do not merge a PR
yourself. After your work has landed, remove your worktree and branch yourself.

Done: step-zero doc, then code; tests that fail without the change; a mutation check (break the line the assertion
reads, see the named test go red); kill switches tested (env, header); p95 measured with `layer_kit.timed`. Names:
`cli/assets/gateway/app/<layer>.py`, `cli/assets/gateway/tests/test_<layer>.py`,
`docs/infra-savings/2026-12-21-dict-expand-set-<layer>.md` (what it does, why, what it affects, what is unverified,
the overlap boundary from section 3 and the result of each premise check). Gateway pytest through heavy-run with
`--local --reason "<why>"`, `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run`, explicit paths chosen by
blast radius, never the whole suite; they run after the work has landed on `origin/dev`, not before. Your own board
row, and a Process-deviation row for any lock-step phase you skip. Work in your own worktree, never the main checkout
(section 8). End your last message with `LANE DONE` only when source, tests and docs are on `origin/dev`, the tests
ran at that commit and were read back, the PR is open, your row is updated and nothing is unreported; otherwise
`LANE OPEN: <what is left>`.

## 7. Decisions for the owner (none made by the dispatcher)

1. **`topk_adapt`:** the provider rejects `top_k` on current Claude models, so the spec's mechanism cannot run for
   the `anthropic` family. Accept a feasibility doc and a shadow library as the end state?
2. **`msg_reorder`:** it saves no tokens and moves the cache prefix. Accept "measure the cache cost, never wire"?
3. **`fstring_simplify`:** a strict duplicate of the constprop set's `fmt_simplify`. Fold it there?
4. Spec section 7 asks for tokens and dollars avoided in the tagline and dashboard: one follow-up after two layers log
   cleanly. Not started, and not part of v1.

## 8. Assignments and the land-first rule (the owner's words, 2026-12-21: no exceptions)

One thread per layer; each owns one module, one doc and one board row.

**Land first, test second, PR last.**

1. Write the source, the tests and the docs. Commit each file as soon as it is finished.
2. The minute all three are written, commit, merge `origin/dev` into your branch and push to `origin/dev`, before you
   run anything: `git fetch origin dev`, then `git merge origin/dev`, then `git push origin <your-branch>:dev`, each as
   its own call (a push chained with other commands, with `-u` or with `HEAD` as the refspec has been refused by the
   release hook; a literal branch name in its own call has passed). If `origin/dev` moved and the push is rejected,
   fetch, merge and push again; a short loop in a script file works. Read it back with `git log origin/dev -1`.
3. Only after the work is on `origin/dev`, run the tests: the gateway pytest through heavy-run, the mutation check
   and the latency check, at the landed commit. A failure is fixed by a new commit pushed to `origin/dev` the same
   way. A script that produces the numbers a doc reports is a measurement, not a test, and may run earlier.
4. Raise a PR only after source, tests and docs are committed and pushed to `origin/dev`. No exceptions. If the push
   to `origin/dev` is refused, do not look for another route and do not raise a PR: quote the refusal and end with
   `LANE OPEN`.
5. Never rebase a branch you have pushed; merge `origin/dev` (board rows conflict within minutes).

Working rules for all six, beyond sections 4 and 6: your worktree is cut by the app and can be far behind
`origin/dev` or start from `main`, so before step one run `git fetch origin dev` and `git merge origin/dev`; never
edit the main checkout. The board gate blocks every tool call until you Read
`docs/alignment/2026-12-20-thread-alignment-board.md` in the main checkout at the current `origin/dev` commit, and
`origin/dev` moves every minute or two. Start each message that calls tools with a narrow Read of it (offset 1,
limit 3), keep each Write or Edit to about 35 lines, build long files by appending, and resend a blocked call
unchanged. Defaults off, shadow first, never raises, no prompt text stored, memos in memory. Touch no `decide`,
`router.py`, `fingerprints_*`, effort code, `app.py` handler, tagline or dashboard; a handler seam or a
request-parameter write ships as a `git apply` patch plus a cover note, landed the same way. Do not merge a PR
yourself. Message another thread once, only to settle a boundary. Write your own board row: commit that file alone on
a throwaway branch cut from a fresh `origin/dev`, insert the row after the last `|` line before the next `##`
heading, push it as `git push origin <tmp>:dev` in its own call and read it back. End with `LANE DONE` or
`LANE OPEN: <what is left>`.
