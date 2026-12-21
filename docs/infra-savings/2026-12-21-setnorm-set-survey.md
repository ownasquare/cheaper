# Set-normalization set: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-21. Code re-read on `origin/dev` `a22fd08`; spec on `16e36b8`
(`docs/infra-savings/2026-12-21-setnorm-set-spec.md`). **observed** = read in git at that commit by this thread;
**inferred** = not checked, so verify it in your step zero.

Read first, they apply unchanged: `2026-12-20-net-new-layers-survey.md` (sections 1 to 3 and 5),
`2026-12-21-layers-c-survey.md` (sections 3 to 7), `2026-12-21-code-text-set-survey.md` (section 4, point 1) and
`2026-12-21-dead-branch-set-survey.md` (sections 3 to 5). They fix the seam shape, prefix stability, net accounting,
shadow first, never raise, latency, no prompt text stored, honest results and the definition of done.

## 1. What the code shows (observed)

- `layer_kit.LAYERS` (line 43) still lists six names: `prefetch budget delta cascade hoist decompose`. No sibling
  layer has landed. `layer_mode()` (line 90) returns `off` for any other name; `timed()` line 191;
  `LATENCY_BUDGET_MS = 200.0` line 50; `est_tokens(chars)` line 300.
- `more_layers.apply_more` (line 103) runs isolated stages; its header says hoist and delta only place
  `cache_control`, budget appends one sentence, prefetch observes. **No stage rewrites existing text today**, so the
  first text-rewriting stage is new ground and there is no precedent to copy for tool-result edits.
- `Metrics.record_layer_event` (`metrics.py:744`) values dollars itself; a layer passes tokens, a `token_class` and a
  `basis`, never a price. `Feature` rows (`features.py:63`) are frozen with `wired`, `proof`, `default="off"`.
- **No sampling-parameter plumbing exists.** My grep for `presence_penalty|frequency_penalty|top_p|top_k|temperature`
  in `cli/assets/gateway/app/*.py` did not match; `presence_penalty` is in no file under `docs` or `cli`; the control
  (`temperature`) matched five files, all wiring tests or the board. In `app.py` my grep for `max_tokens|stop_sequences`
  matched only line 601 (the Haiku triage call). So no handler reads or writes a sampling field.
- `tool_result` is read in `cascade`, `decompose`, `output_budget`, `learning_store`, `router` and
  `layer_kit.last_user_has_tool_result` (line 262), always to skip a turn or count errors, never to edit.
- Module names `set_norm`, `except_extract`, `presence_adapt`, `env_collapse`, `field_prune`, `slice_simplify`: my
  `git grep` over `origin/dev` did not match (control `import_prune` matched four files).
- **The shell guard refuses any Bash command that contains the bare token `env`** (it fired on a regex alternation in
  this thread, twice). Write such patterns into a test file with the Write tool and run the test through heavy-run.

## 2. Sibling work and the boundary each of you must state

Landed spec docs: net-new, layers-c, unique, ast-diff, code-text, import-prune and dead-branch sets, plus two owner
specs not yet surveyed on `origin/dev`: constant-propagation (`const_prop`, `max_tokens_adapt`, `dup_line`,
`tool_compress`, `eviction_predict`, format-string) and fragment (loop unrolling, fragment cache, `temp_adapt`,
whitespace, boilerplate, model switch). An array-truncation set (`array_trunc`, `sig_cache`, `stop_extend`,
`comment_promote`, `sum_trigger`, `paren_reduce`) is being written in another worktree; I read its headings only.
Before step one and before your PR run `git -C <worktree> log origin/dev..HEAD --stat` on the ones you overlap.
Read-only: never edit, commit in or remove another thread's worktree. Reuse only what has landed.

| Layer | Overlaps (inferred) | The boundary you must state |
|---|---|---|
| 1 `set_norm` | `array_trunc` (literal detection), `tokenizer_norm`, whitespace normalization, `dup_line` | Python `ast.Set` only. **Sorting saves no tokens** (same elements, same separators); only duplicates do. Say what sorting is for, or drop it. |
| 2 `except_extract` | `substring_hoist`, boilerplate extraction (fragment set 5), error templating, `entity_coref` | Statement-level (`ast.Try`). If `substring_hoist` or boilerplate extraction already covers repeated handlers, stop and report. |
| 3 `presence_adapt` | `temp_adapt` (fragment set 3), top-p and frequency-penalty layers, `success_bias`, the learning loop | Owns nothing but the penalty. The sampling-field writer is shared with `temp_adapt`; say who writes it. |
| 4 `env_collapse` | `const_prop`, `const_fold`, `partial_eval`, `var_elision`, `entity_coref` | Repeated lookups of ONE variable in ONE function body. Not constants, not aliases of other values. |
| 5 `field_prune` | `tool_compress`, `elide`, `schema_delta`, `tool-result-reuse`, `result_fingerprint`, `pre_inject` | Drops named JSON object fields by observed reference. Say why it is not `tool_compress` (type-based) or `elide` (whole result). |
| 6 `slice_simplify` | `paren_reduce`, `type_strip`, `partial_eval`, `array_trunc` | Python subscript slices only. Same parser infrastructure as 1, 2, 4. |

## 3. Collision rules (the earlier surveys' rules, plus these)

Layer names equal the module name: `set_norm`, `except_extract`, `presence_adapt`, `env_collapse`, `field_prune`,
`slice_simplify`. Kill switches: `CHEAPER_LAYER_<NAME>`, `CHEAPER_LAYERS_DISABLE=1`, header `x-cheaper-layers-off`.

| Place | Rule |
|---|---|
| `layer_kit.LAYERS` | One name per line, in a tiny last commit rebased on `origin/dev`; on a conflict keep both. A bare append breaks pinned tests (`test_layer_kit.py:30-31`, `test_features.py:53`, `test_layers_endpoint.py:61`, reported by sibling rows): make them registry-derived in the same commit. Until then take the mode as an argument. |
| Python edits (1, 2, 4, 6) | **Use `ast` for node positions only and apply edits as exact-span text replacements on the original text. Never `ast.unparse`** (it reformats the whole block, drops comments and moves every token). Four threads need this; copy 30 lines, do not wait for each other. Check the minimum Python for `end_lineno`. |
| `apply_more` stages | Body transforms only, after whatever landed first. Proposed order for this set: `slice_simplify`, `set_norm`, `env_collapse`, then `except_extract` (it sees final text); `field_prune` acts on `tool_result` JSON and is independent. Wiring is its own small PR. |
| `presence_adapt` | Not a body-text stage. Any call site is `app.py`/handler ground (board hard rule 1): a `git apply` patch plus a cover note under `docs/infra-savings/`. |
| `features.py` | One `Feature(...)` row each, `wired=False`, `proof=` names what is not measured. |
| `tagline.js`, `dashboard.html`, `router.py`, `fingerprints_*`, effort code, `decide` | Not edited. Spec section 7's tagline and dashboard categories are one follow-up after two layers log cleanly. |

## 4. Rules every layer follows (restated)

Prefix stability (a changed block is a pure function of its own content, memoized by hash, in memory, bounded);
net accounting (`tokens_avoided` net of any cache miss it causes, a net loss goes in `tokens_spent`, a figure the
gateway did not measure is stored as unknown); shadow first, nothing defaults to `on`; never raise, fail closed;
p95 added under 200 ms, measured with `layer_kit.timed`; counts, hashes and sizes only, no prompt text.
**"The original remains in the local cache" has no wire path:** the model cannot ask a proxy for anything, so say
what it honestly means (a measurement aid in memory, not a recovery path). On disk needs the owner's word (open).

## 5. Premise checks for step zero (all inferred until you check them)

**Text the model must quote back (1, 2, 4, 6).** Code arrives in `tool_result` and user text. The model copies
`old_string` from what it was shown, so a view that diverges from the file breaks a later exact-match edit and the
retry costs more than the saving. Measure in `shadow` first how often a later `tool_use` input contains text that
exists only in the original. v1 scope is user `text` and `system`, never `tool_result`, unless that is near zero.
**File-read results here are line-number-prefixed** (this thread's own Read output is, `N<TAB>code`), so a raw parse
fails; say whether you strip and restore the prefix or the layer is inert on the main source of code.

1. **`set_norm`.** The spec's "lack of order adds tokens" is false by construction; count what duplicates alone would
   save in this repo's own `git log -p`. Dedupe by `ast.dump` equality, never by value (`1`, `1.0`, `True` are equal in
   Python but different text). Mixed-type elements: sort by source text or do not sort. A dict `{}` is not a set.
2. **`except_extract`.** "A short call to the shared handler" names a function that does not exist in the file, so
   the model may write it into a patch. Say what the reference looks like on the wire, and that the first full copy
   must be in the same request (the client may have compacted it away). Count real repeats of identical handlers.
3. **`presence_adapt`.** Verify against the provider docs (the `claude-platform` docs server is connected) whether the
   Messages API takes a presence penalty at all, and which of this repo's other families do. A board row reports that
   sampling fields are rejected on current Claude models (inferred, read from another thread's doc). No off-topic label
   exists on the gateway (`learning_store` is off by default, no database on this Mac), so the per-class rate has no
   source. A penalty changes quality, not token count, so `tokens_avoided` needs a randomized holdout or is unknown.
   Phase two: a feasibility doc, an inert library, a holdout design.
4. **`env_collapse`.** The binding is a new line not in the file and must dominate every use (same function, same
   scope). Break-even is about three lookups; compute it from real token counts, then count real functions with three
   or more lookups of one variable. Cover the Python and the JavaScript forms this repo uses, or say which.
5. **`field_prune`.** The gateway sees the model's output only when the client re-sends it, so "referenced" is read from
   the next request's history. A later result is part of the re-sent prefix: the decision must be memoized per
   `tool_use_id` or the prefix moves. A pruned field the model needed is silent information loss; the model cannot ask
   for it back. "Referenced" (name or value in a later assistant block) is a proxy: measure its false-negative rate.
   Phase two, per spec section 7.
6. **`slice_simplify`.** The spec's guardrail "skipped for expressions under 30 tokens" would skip nearly every slice
   (`x[0:n]` is about 6 tokens): decide and record whether it means the enclosing block. The saving is one or two
   tokens a slice; defaults differ for a negative step; `x[:len(x)]` is not `x[:]` for every type. Count real slices.

## 6. Phases, merge policy and definition of done

Phase one: `slice_simplify`, `set_norm`, `env_collapse` (spec section 7). Phase one-b: `except_extract`. Phase two:
`presence_adapt`, `field_prune`; each ends at a feasibility doc and a shadow-only library and wires nothing. All six
start together, write their step-zero doc first and ship off. Several may honestly end at a doc: a near-zero ceiling
is a result and the layer stays off.

Merge policy: open a PR to `dev`; do not merge your own; the dispatcher reports it ready and the owner decides. After
it merges, remove your worktree and branch yourself. Done: step-zero doc, then code; tests that fail without the
change; a mutation check (break the line the assertion reads, see the named test go red); kill switches tested (env,
header); p95 measured. Names: `cli/assets/gateway/app/<layer>.py`, `cli/assets/gateway/tests/test_<layer>.py`,
`docs/infra-savings/2026-12-21-setnorm-set-<layer>.md`. Gateway pytest through heavy-run with `--local --reason
"<why>"`, `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run`, explicit paths by blast radius, never the whole
suite. Your own board row, and a Process-deviation row for any lock-step phase you skip. A sparse worktree off
`origin/dev` under `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/<task>`: check the path and branch do not
exist first and check each git exit code (a piped `tail` hid a failed `worktree add` here); never edit the main
checkout. End your last message with `LANE DONE` only when the PR is open, CI is read back, the doc is on the branch,
your row is updated and nothing is unreported; otherwise `LANE OPEN: <what is left>`.
