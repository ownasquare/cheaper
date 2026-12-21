# Dead-branch set: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-21 against `origin/dev` `8d1c151` (fetched again later; the board and
docs moved, code was re-read at the tip for the items marked "tip"). Spec:
`docs/infra-savings/2026-12-21-dead-branch-set-spec.md`. **observed** means read in git on that commit;
**inferred** means not checked, so verify it in your step zero.

Read first, they apply to you unchanged: `docs/infra-savings/2026-12-20-net-new-layers-survey.md` (sections 1 to 3
and 5), `2026-12-21-layers-c-survey.md` (sections 3 to 7) and `2026-12-21-code-text-set-survey.md` (section 4,
point 1: code the model must quote back). Those fix the seam shape, prefix stability, net accounting, shadow
first, never raise, latency, no prompt text stored, honest results and the definition of done.

## 1. What the code shows (observed)

- `apply_more(body, headers, *, req_headers, session, model, record_event, family, env)` returns
  `(body, headers, on_complete)`, acts only for `family == "anthropic"` and a dict body, and isolates each stage's
  fault (`more_layers.py`). Today's stages: cache layers (hoist, delta), budget, prefetch observer.
- `layer_kit.LAYERS` (line 43, one line) lists six names; `layer_mode()` returns `off` for any other name, so a new
  layer is invisible until its name is added. Switches: `CHEAPER_LAYER_<NAME>`, `CHEAPER_LAYERS_DISABLE=1`,
  header `x-cheaper-layers-off`. `LATENCY_BUDGET_MS = 200.0`.
- **Token estimate that already exists:** `layer_kit.est_tokens(chars)` = `chars / 3.5 + 1`, "deliberately high", used
  for size gates, "never recorded as a measurement". `layers.py` has `_CHARS_PER_TOKEN = 4`. There is no tokenizer.
  My grep for `context_window`, `max_context` and similar in `pricing.py`, `layer_kit.py`, `cache_prefix.py` and
  `model_prices.json` did not match, so where a model's window lives is open (preflight step zero).
- **Dollars (correction to the layers-c survey, which says no dollar column was seen):** `layer_events` has
  `dollars_avoided` (`metrics.py:583`). `Metrics.record_layer_event(layer, *, tokens_avoided, tokens_spent,
  calls_avoided, model, token_class, request_id, session, basis, detail, ts)` values dollars itself, on the served
  model's rate for `token_class`, and stores NULL when the model is not in the catalog. So tokens and dollars are
  already separate categories, and a layer passes tokens, a `token_class` and a `basis`, never a price.
- `features.py`: `FEATURES` is a tuple of frozen `Feature(id, label, group, summary, states, env, live, wired,
  proof, docs, tier=None, default="off")` rows; a switch for an uncalled layer is refused, so `wired=False` first.
- `task_class.classify(body)` marks `code_fix` and `code_gen` correctness-critical; layers leave those alone.
- `delta_context.py` and `hoist.py` only place `cache_control` breakpoints. Neither rewrites any text.
- No module named `dead_branch`, `synonym_compress`, `entity_coref`, `comment_strip`, `preflight_budget` or
  `schema_delta` exists in `origin/dev`, in any `.claude/worktrees/*` or in any General-Cache worktree (my `find` and
  `git grep` did not match; the same queries matched the existing layer files). Only unmerged specs exist for
  neighbours, so reread each sibling's branch before you rely on it.

## 2. Sibling work (observed worktrees; contents mostly unread) and the boundary each of you must state

Landed spec docs: batch A, batch B, batch C, `ast-diff-set`, `code-text-set` and `import-prune-set` (layers
`import_prune`, `const_fold`, `diff_context`, `context_pack`, `result_fingerprint`, `stop_opt`; its survey already
calls `const_fold` a strict duplicate of `partial_eval` and `import_prune` one of `dead_code`). Worktree names seen: `rewrite`,
`toolsubset`, `prune`, `race`, `patterns`, `quota`, `structured-output`, `external-memory`, `incremental-tools`,
`template-select`, `packing`, `tool-result-reuse`, `ast-diff`, `dead-code`, `relevance-decay`, `substring-hoist`.
Before step one and again before your PR run `git -C <worktree> log origin/dev..HEAD --stat` on the ones you
overlap. Read-only: never edit, commit in or remove another thread's worktree. Reuse only what has landed.

| Layer | Overlaps (inferred) | The boundary you must state |
|---|---|---|
| 1 `dead_branch` | `partial_eval` (batch C, spec 1.2 folds "dead branches" too), `dead_code`, `type_strip`, `docstring_compress` | **Partial duplicate (dispatcher's reading, inferred):** the constant-condition half is `partial_eval`'s spec 1.2 and `const_fold`'s; do not build it a third time. Yours is what they do not cover: reachability (code after `return`/`raise`/`break`/`continue`, an `else` under a constant-true guard). If they cover the whole mechanism, stop and report. |
| 2 `synonym_compress` | `rewrite` (user-text compression), `tokenizer_norm`, `packing` | One phrase table in the repo, not two. If `rewrite` landed one, extend it; if not, say which of you owns it. |
| 3 `entity_coref` | `substring_hoist`, `external-memory`, `var_elision`, shipped `hoist`, `delta` | `substring_hoist` is a pointer table over repeated text. Say how an entity alias differs, or fold into it. |
| 4 `comment_strip` | `docstring_compress` (its spec is "docstring **and comment** compression"), `dead_code`, `type_strip`, `partial_eval` | **Partial duplicate:** `docstring_compress` compresses comments as well. Yours is removal of unmarked comments by lexer; agree with that thread which of you owns comments before step one. If it covers the whole mechanism, stop and report. |
| 5 `preflight_budget` | `quota`, `allocate`, `resize`, `packing`, `prune`, `branch_prune`, `context_pack`, shipped `trim`, `decompose` | A size gate only, firing when a request would not fit. It drops or marks; it never ranks turns the way `prune` does. |
| 6 `schema_delta` | shipped `delta_context.py`, `incremental-tools`, `tool-result-reuse`, `var_elision`, `ast_diff`, `diff_context`, `result_fingerprint` | Structured JSON payloads only. State why it is not `tool-result-reuse` or `var_elision` on a repeated block. |

## 3. Collision rules (the earlier surveys' rules, plus these)

Layer names, one per layer, equal to the module name: `dead_branch`, `synonym_compress`, `entity_coref`,
`comment_strip`, `preflight_budget`, `schema_delta`.

| Place | Rule |
|---|---|
| `layer_kit.LAYERS` | Add your own name in a tiny last commit rebased on `origin/dev`, one name per line; on a conflict keep both. Until then your code takes the mode as an argument and tests it directly. |
| `apply_more` stages | Body transforms only. Order for this set, after whatever the other batches landed first (`rewrite`, `partial_eval`, `dead_code`, `ast_diff`, `type_strip`, `docstring_compress`) and before hoist, delta, budget: `dead_branch`, `comment_strip` (code shrinks first), then `synonym_compress` (prose), `schema_delta`, `entity_coref` (it sees final text), and `preflight_budget` last (it measures what will be sent). Follow whichever order landed first and record it. Library, tests and doc first; the wiring is its own small PR, rebased right before. |
| `features.py` | One `Feature(...)` row each, `wired=False` until something calls it; `proof=` says what is not measured. Owner rule 2026-12-20: every net-new token-saving feature gets an admin on/off control. |
| `app.py`, `_forward` | Not yours (board hard rule 1). A `git apply` patch plus a cover note under `docs/infra-savings/`. |
| `tagline.js`, `dashboard.html` | Not edited in v1. Spec section 7 asks for tagline and dashboard categories: one follow-up after two layers log cleanly. Never add layer savings to routing savings. |
| `router.py`, `fingerprints_*`, effort code | Never edit. |
| the literal marker | Reuse `x-cheaper-literal` if a sibling landed it, else propose it and say so. |

## 4. Rules every layer follows (restated, all inferred from the earlier surveys until you check)

1. **Prefix stability.** The client re-sends its original history each turn. A changed block must be a pure
   function of its own content (memoize by content hash, in memory, bounded) or the cached prefix moves and the
   change costs more than it saves. Cache reads are 98.2% of input tokens and 76.3% of input spend (board).
2. **Net accounting.** `tokens_avoided` is net of any cache write or miss the change causes; a net loss goes in
   `tokens_spent`. Name the `basis`. A figure the gateway did not measure is stored as unknown.
3. **Shadow first.** `shadow` records what the layer would have done and never changes a request. Nothing
   defaults to `on`. Kill switches: the env var, `CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off`.
4. **Never raise, fail closed.** A fault, a bound exceeded or a timeout leaves the caller's body unchanged.
5. **Latency.** p95 added under 200 ms, measured with `layer_kit.timed`, reported.
6. **No prompt text stored.** Counts, hashes and sizes only. The spec's "local cache" is an in-memory, bounded memo
   in v1 (the owner's question on prompts on disk is open). **The spec's "restore the original if the model
   requests clarification" has no wire path:** the model cannot ask a proxy for anything, so say in your doc what
   "available in the local cache" can honestly mean (a measurement aid, not a recovery path).
7. **Honest results.** Report what you measured, not what the spec expects. A near-zero ceiling is a result and the
   layer stays off. "Not possible as specified" is an acceptable result. No raw transcripts: build fixtures and use
   this repo's own `git log -p` history for realistic text.

## 5. Premise checks for step zero (all inferred until you check them)

**Across 1, 2, 3, 4 and 6: text the model must quote back.** Code and JSON mostly arrive in `tool_result` blocks
from file reads and API calls. The model copies `old_string` and paths from what it was shown, and a read result
may carry line numbers. A changed view that diverges from the file breaks a later exact-match edit, and the retry
costs more than the saving. Measure in `shadow` first: candidate tokens, and how often a later `tool_use` input
contains text that exists only in the original. v1 default scope is user `text` and `system` blocks, never a
`tool_result`, unless that measurement is near zero. A layer whose ceiling is near zero ends at a doc.

1. **`dead_branch`.** Python only via stdlib `ast`; no JS or TS parser is in the tree (inferred), so other
   languages are a shadow count at most. "Constant false" means a literal or a name bound once to a literal in the
   same block; never `TYPE_CHECKING`, `__debug__`, `sys.version_info` or `sys.platform` (those are not dead for
   every reader), never a flag name. Removing a branch shifts line numbers; say whether you leave a one-line
   marker (costs tokens) or nothing. Skip under 150 tokens (spec), on a parse failure, or when a bound is hit.
2. **`synonym_compress`.** "Verified not to change meaning for the target models" cannot be proven locally. Keep
   the table to rewrites that are meaning-preserving by construction (for example "in order to" to "to"), put the
   rule and its source in the table, and list what you did NOT verify. Only prose: skip fences, paths, quoted
   text, tool definitions (they sit at the front of the cached prefix) and anything marked literal. System prompt
   edits are safe only if deterministic from the first turn; a change mid-session moves the prefix. Measure the
   real ceiling: the share of prose tokens in a phrase table hit.
3. **`entity_coref`.** There is no wire form for a "reference". An alias the model copies into a `tool_use` input
   writes a broken path, so v1 must not touch anything that can become a tool argument, and the alias must be
   defined in the same request (the client may have compacted the first mention away). A path costs about 10
   tokens and an alias about 2, minus the cost of defining it: compute the break-even mention count, then count
   real repeats. Decide against `substring_hoist` explicitly. "Not possible as specified" is a valid result.
4. **`comment_strip`.** Regex alone is unsafe: `//` inside a URL string, `#` inside a Python string, `/*` in a
   regex literal. Use `tokenize` for Python and a string-aware lexer for each other language you claim; say which.
   Always keep shebangs, encoding lines, `# type:`, `# noqa`, `# pragma`, `//go:build`, `// +build`, license
   headers and anything with a preservation marker (`keep`, `essential`). Skip under 80 tokens. A comment the
   user's request mentions is not strippable. Take only what `docstring_compress` leaves.
5. **`preflight_budget` (phase two).** `est_tokens` is chars over 3.5 and "deliberately high"; the ledger holds the
   provider's real `input_tokens` per call, so **calibrate the estimate against the ledger first** and report the
   error distribution. "Summarize" needs a model and none exists locally, so v1 can only drop or mark, and
   dropping a block the user needs is worse than a rejected request. Find out what a "too long" rejection costs
   (a provider rejects it unbilled, inferred) and how often one occurs in the ledger; the real saving may be a
   saved retry, not tokens. Find where each model's context window lives (my grep found none in the catalog files).
6. **`schema_delta`.** The client re-sends earlier turns, so the earlier schema is already in the request: the
   change is to the LATER copy, and the "short reference" must name a block the model can see in the same request.
   Anything held only in the gateway is invisible to it. Define "schema" (key set plus value types of a JSON
   object, or of the first row of a list of objects), parse with `json`, never touch values, no-op on invalid or
   oversized JSON, fall back to the full form above 30% key change (spec). The common real case is a list of N
   similar objects inside ONE block; say whether you cover it, since the spec is cross-turn.

## 6. Phases, merge policy and definition of done

Phase one: `dead_branch`, `comment_strip`, `synonym_compress` (local, measurable). Phase one-b: `entity_coref`,
`schema_delta`. Phase two: `preflight_budget`, which ends at a feasibility doc, a calibration against the ledger
and a shadow-only library, and wires nothing. All six start together, each writes its step-zero doc first, and all
ship off by default. Several may honestly end at a feasibility doc.

Merge policy: open a PR to `dev`; do not merge your own; the dispatcher reports it ready and the owner decides, in
phase order. After it merges, remove your worktree and branch yourself.

Done: step-zero doc, then code; tests that fail without the change; a mutation check (break the line the assertion
reads, see the named test go red); kill switches tested (env, header); p95 measured with `layer_kit.timed`. Names:
`cli/assets/gateway/app/<layer>.py`, `cli/assets/gateway/tests/test_<layer>.py`,
`docs/infra-savings/2026-12-21-dead-branch-set-<layer>.md` (what it does, why, what it affects, what is unverified,
the overlap boundary from section 2 and the result of each premise check). Gateway pytest through heavy-run with
`--local --reason "<why>"`, `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run`, explicit paths chosen by
blast radius, never the whole suite. Your own board row and a Process-deviation row for any lock-step phase you
skip. A sparse worktree off `origin/dev` under `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/<task>`
(load `lean-worktrees` first); never edit the main checkout. End your last message with `LANE DONE` only when the
PR is open, CI is read back, the doc is on the branch, your row is updated and nothing is unreported; otherwise
`LANE OPEN: <what is left>`.
