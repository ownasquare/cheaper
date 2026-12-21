# Code-and-text set: survey, collision rules and premise checks

Written by the dispatching thread on 2026-12-21 against `origin/dev` `671fc74`, before the six
sub-threads started. Spec: `docs/infra-savings/2026-12-21-code-text-set-spec.md`. **observed** means
read on `origin/dev` (`58970d5` to `671fc74`); **inferred** means not checked, so verify it in your
step zero. A grep that matched nothing is written "my grep did not match", never "there is no X".

Read first, they apply to you unchanged: `2026-12-20-net-new-layers-survey.md` sections 1 to 3 and 5
(seam shape, shared lines, prefix stability, net accounting, shadow first, never raise, latency, no
prompt text stored, honest results, definition of done), `2026-12-21-unique-layers-survey.md` and
`2026-12-21-ast-diff-set-survey.md`, and the two feasibility docs `2026-12-21-six-layer-feasibility.md`
and `2026-12-21-six-more-layers-feasibility.md`.

## 1. What the code shows (observed)

- `messages()` calls `layers.apply_request(...)` then `more_layers.apply_more(body, headers, *,
  req_headers, session, model, record_event, family, env)`; each returns `(body, headers, on_complete)`.
  `apply_more` returns the caller's own objects for any family but `anthropic` and for a non-dict body.
- `layer_kit.py:43`: `LAYERS = (...)` on ONE line; `layer_mode()` returns `off` for a name not in it.
  Switches: `CHEAPER_LAYER_<NAME>` (off, shadow, on; default off), `CHEAPER_LAYERS_DISABLE`, per request
  `x-cheaper-layers-off`. `LATENCY_BUDGET_MS = 200.0`; `layer_kit.est_tokens(chars)` is a chars-based estimate.
- `more_layers.py` order today: hoist, delta, budget, prefetch. `cascade.py` and `decompose.py` replace
  the upstream call and are libraries, not wired. `decompose.py:62` `CONCURRENCY = 4` with an
  `asyncio.Semaphore` at `:291` is the only concurrency control my grep found in the gateway or CLI.
- `record_event(layer, tokens_avoided=, tokens_spent=, model=, token_class=, request_id=, session=, basis=,
  detail=)` writes `layer_events`. No dollars argument was seen (inferred: dollars are derived from
  `token_class` and the catalog price at read time; confirm in `layers.py` and `store.py`).
- The gateway is a proxy. It has no tokenizer and no type checker: my grep over the requirements and
  package manifests did not match `mypy`, `pyright`, `tiktoken`, `tokenizers` or `typescript`. FastAPI and
  uvicorn are there, so stdlib `ast` and `tokenize` are the available tools.
- `session` is read from query params on the report routes; how `messages()` derives it for `apply_more`
  is NOT read yet.

## 2. Sibling work in flight (observed worktrees at 0 commits; names inferred from branches)

`.claude/worktrees/layer-*`: `rewrite`, `toolsubset`, `prune`, `race`, `patterns`, `quota` (the 12-20
spec) and `structured-output`, `external-memory`, `incremental-tools`, `template-select`, `packing`,
`tool-result-reuse` (earlier specs). Also three dispatched sets: `resize`, `validate`, `elide`, `allocate`,
`constrain`, `cluster` (unique-layers) and `ast_diff`, `relevance_decay`, `multi_probe`, `dead_code`,
`substring_hoist`, `pre_inject` (AST-diff set) and `partial_eval`, `depth_limit`, `prefix_fork`, `branch_prune`, `short_answer`,
`early_exit` (batch C, `2026-12-21-layers-c-survey.md`). Before step one and again before your PR run
`git -C <worktree> log origin/dev..HEAD --stat` on the ones you overlap, and reuse only what has landed
on `origin/dev`; never copy from an unmerged branch. Overlap map (inferred):

| Layer | Overlaps | What to do |
|---|---|---|
| `type_strip`, `docstring_compress` | `partial_eval`, `dead_code`, `ast_diff` (same code blocks) | take the stage after theirs; strip only what they leave; state the boundary in your doc |
| `var_elision` | landed `delta_context.py`, `incremental-tools`, `tool-result-reuse`, `elide`, `substring_hoist` | define "variable" first; count only what delta does not already cover |
| `tokenizer_norm` | `packing`, `rewrite` (user text) | read both branches; no second normalizer |
| `local_test_gen` | `structured-output`, `template-select`, `patterns`, `short_answer` (also answers without upstream); `cascade` and `decompose` as prior art | library plus shadow matcher; ONE pre-upstream handler seam shared with `short_answer`, not two |
| `parallelism_throttle` | `quota`, `allocate`, `multi_probe`, `depth_limit`, `early_exit`, `decompose.CONCURRENCY` | consume their budget advice; build no second budget tracker |

## 3. Collision rules (the earlier surveys' rules, plus these)

| Place | Rule |
|---|---|
| layer names | `type_strip`, `docstring_compress`, `var_elision`, `tokenizer_norm`, `local_test_gen`, `parallelism_throttle`. Add yours to `layer_kit.LAYERS` in a tiny last commit rebased on `origin/dev`, one name per line; on a conflict keep both. |
| `apply_more` stages | Only `type_strip`, `docstring_compress`, `tokenizer_norm`, `var_elision` are body stages, in that order, after `rewrite`, `partial_eval`, `dead_code` and `ast_diff` (they shrink code first) and before `toolsubset`, `prune`, `branch_prune`, then hoist, delta, budget, `short_answer`. Batch C's survey section 3 fixes one order for all batches; follow whichever landed first and record it. Land the library and tests first, the wiring as its own small PR. `local_test_gen` replaces the upstream call and `parallelism_throttle` advises a controller, so neither is a stage. |
| `features.py` | One `Feature(...)` row each, `wired=False` until something calls it, `proof=` says what is not measured. |
| `app.py`, `_forward` | Not yours (board rule 1). Patch plus cover note under `docs/infra-savings/`. |
| `tagline.js`, `dashboard.html` | Not edited in v1. Spec section 7 asks for tagline and dashboard categories; that is one follow-up after two or more layers log cleanly. Log `tokens_avoided` and `tokens_spent` per layer name; never add them to routing savings. |
| `router.py`, `fingerprints_*`, effort code | Never edit. |

## 4. Premise checks (all inferred until you check them)

1. **Code the model must quote back.** Layers 1, 2 and 4 change text the model reads. If real traffic
   carries code mostly in `tool_result` blocks from file reads, a changed view diverges from the file on
   disk, a later exact-match edit fails, and the retry costs more than the saving. "The original stays in a
   local cache" does not help: the model cannot fetch it. So measure first, in `shadow`: the candidate
   tokens, and how often a later `tool_use` input contains text that exists only in the original. If that
   is not near zero, v1 ends at a shadow library and a feasibility doc. Rule 6 also applies: keep any
   original in memory for the session, never on disk, until the owner decides on prompts on disk.
2. **Prefix stability, all four body stages.** The client re-sends its history each turn. Memoize by
   content hash so the same input gives the same output on every later turn, or the cached prefix moves
   (cache reads are 98.2% of input tokens, 76.3% of input spend: board, step-one report).
3. **`type_strip`.** No type checker is available, so v1 is stdlib `ast` plus `tokenize`, Python only,
   removing an annotation only when it equals the type of a literal right-hand side. `ast.unparse` drops
   comments and layout, so edit at token level. Other languages: shadow count at most. Expect a small
   ceiling; "near zero, stays off" is an acceptable result.
4. **`docstring_compress`.** "Recently referenced" and "essential" need definitions without a model:
   identifier or path overlap with later turns, and a protect list (directives, `raises`, `returns`,
   parameters, `must`, `never`). Extractive only: first sentence. Python via `tokenize`; other
   languages by a fence-info check, and skip rather than guess inside strings.
5. **`var_elision`.** "Variable state" has no wire representation, and the feasibility doc found no hash
   reference on the wire. Step zero must define it; the nearest real thing is a repeated identical block in
   a new `tool_result`. Replace only the newest copy (append-only), never an earlier turn. Count only
   what `delta_context.py` does not already cover.
6. **`tokenizer_norm`.** No tokenizer exists here, so token counts are `est_tokens` estimates and must
   name that basis. A provider's `count_tokens` call is remote, so it is out under "local only"; an
   offline measured rule set, run by the owner, is the honest source. Only the `anthropic` family reaches
   `apply_more`; other families get a rules table in shadow. Skip code, fences, paths, quoted errors.
7. **`local_test_gen` (phase two).** It answers instead of the provider, so it needs the pre-upstream
   handler hook that does not exist (board rule 1; `cascade` and `decompose` are the unwired precedent).
   The response must be a valid provider shape, streamed and non-streamed, and must not break a
   `tool_use` turn. Detect on the last user turn only; a miss or any doubt falls through to the model.
   `tokens_avoided` has no measured baseline (the model's answer never existed): store it as an estimate
   with its basis, or as unknown. v1: whitelist detector, generator, tests, shadow match counter, patch.
8. **`parallelism_throttle` (phase two).** A pure function `(remaining, total, base) -> int >= 1`,
   tested, with the remaining budget passed in. The harness's own parallel tool calls are out of reach
   of a proxy; what exists is `decompose.CONCURRENCY` (unwired) and an in-flight count the gateway can
   observe. No session budget source was seen; do not build one (that is `allocate` and `quota`). A
   user-set budget may come from an env var or `x-cheaper-*` header. Advice only, never a dropped call.

## 5. Phases and definition of done

Phase one: `type_strip`, `docstring_compress`. Phase one-b: `var_elision`, `tokenizer_norm`. Phase
two: `local_test_gen`, `parallelism_throttle`. Several of the six may end at a feasibility doc and a
shadow library rather than a wired layer. All ship off by default; `shadow` never changes a request.
Each thread: a step-zero doc, code, tests that fail without the change, a mutation check, a doc in
`docs/infra-savings/` (what, why, what it affects, what is unverified), a PR to `dev`, its own board
row, a Process-deviation row for any lock-step phase skipped, and its worktree removed once the branch
is in `origin/dev`. Start every session with `git fetch origin dev` and read the docs above with
`git show origin/dev:<path>`: a new worktree may be cut from a stale local `dev`. Pytest runs through
heavy-run with `--local --reason` (remote hosts lack pytest). Do not merge your own PR.
