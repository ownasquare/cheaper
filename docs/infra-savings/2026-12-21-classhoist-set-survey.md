# Class-hoist group: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-21 against `origin/dev` `a335078`, read in a sparse worktree
(`cli/assets/gateway/app` and `docs`). An earlier draft read the code at `51848e3` and said no sibling layer had landed;
seventeen modules landed in the meantime and this version replaces those statements. Spec:
`docs/infra-savings/2026-12-21-classhoist-set-spec.md`.
**observed** = read in git or a file by this thread; **relayed** = read in a sibling doc, not re-checked; **inferred**
= not checked, so verify it in your step zero. **Not run:** no test, layer code or measurement ran in this thread.

Read first, they apply to you unchanged: `2026-12-20-net-new-layers-survey.md` (sections 1 to 3 and 5),
`2026-12-21-layers-c-survey.md` (sections 3 to 7), `2026-12-21-code-text-set-survey.md` (section 4, point 1),
`2026-12-21-setnorm-set-survey.md` (sections 3 to 6) and `2026-12-21-dict-expand-set-survey.md` (section 2, the
provider-doc findings, and section 4). They fix the seam shape, prefix stability, net accounting, shadow first, never
raise, latency, no prompt text stored, honest results and the definition of done. This file records only what is
specific to these six.

## 1. What the code shows (observed)

- `layer_kit.LAYERS` (lines 43 to 54) lists ten names: the six shipped plus `model_switch`, `tool_subset`,
  `array_trunc` and `loop_unroll`. `layer_mode()` returns `off` for any other name, so a new layer is invisible until
  its name is added. `LATENCY_BUDGET_MS = 200.0` (line 61). None of the six names of this group is registered.
- `more_layers.apply_more` (line 103) acts only for `family == "anthropic"` and a dict body, isolates each stage's fault
  and returns `(body, headers, on_complete)`. Its stages are the cache layers (`hoist`, `delta`), `budget` and the
  `prefetch` and `tool_subset` observers. **No stage rewrites text already in the history**, and `layer_events` rows are
  written only for `delta` and `hoist` (`ESTIMATED_LAYERS`, line 59). The first text-rewriting stage is new ground.
- **No request path reads or writes a sampling parameter; three landed modules name them.** My `git grep -l -i` for
  `top_p`, `top_k`, `temperature`, `presence_penalty` and `frequency_penalty` over `cli/assets/gateway/app` on
  `origin/dev` `a335078` listed exactly `temp_adapt.py`, `presence_adapt.py` and `importance_prune.py`: not `app.py`,
  not a handler. Per the `temp_adapt.py` header (relayed; I searched for no caller) it writes nothing unless a caller
  passes `allow_write=True`, which nothing does; `presence_adapt.py` is described the same way in its doc.
- The six module names `class_hoist`, `valid_extract`, `topp_anneal`, `pure_collapse`, `age_compress` and
  `with_simplify` match nothing under `cli` or `scripts` on `origin/dev` `a335078` (`git grep -l -i`, exit 1; the
  sampling grep above is the control for the command shape).
- **Sibling code has landed** (the file list of the merged tree): `except_extract.py`, `env_collapse.py`, `set_norm.py`,
  `field_prune.py`, `presence_adapt.py`, `temp_adapt.py`, `sum_trigger.py`, `importance_prune.py`, `prompt_drop.py`,
  `prompt_compress.py`, `max_tokens_adapt.py`, `array_trunc.py`, `loop_unroll.py`, `model_switch.py`, `query_rewrite.py`,
  `template_select.py` and `tool_subset.py`. Most are shadow measurements with a planner and are not wired.
  **Not on `origin/dev`:** `substring_hoist.py`, `relevance_decay.py`, `method_extract.py` (`git ls-tree` over those
  paths and `layer_kit.py` listed only the control, `layer_kit.py`).
- **relayed** (dict-expand survey, section 2, read there on 2026-12-21): API version `2026-10-21` rejects `temperature`,
  `top_p` and `top_k` with a 400 even at the default value; models that accept only the defaults (Claude 4.7 and later)
  sample as before. The result-fingerprint doc (section 3) adds that `temperature` plus `top_p` in one request is a 400
  on every model. **I did not re-read the provider docs.**

## 2. Sibling work and the boundary each of you must state (inferred from specs and surveys; sibling code unread)

Landed docs (read): batches A to C, the AST-diff, code-text, import-prune, dead-branch, constprop, fragment,
array-trunc, dict-norm, intern, multiline, list-expand, setnorm and dict-expand groups, the dict-update spec and
survey and the split spec (titles and exclusion lines only), and the format and gen spec and survey files (named in
the merge, not opened). The split group's spec is titled "Split Collapsing, Class-Method Extraction, Typical-P
Reduction, Pop Collapsing, Prompt Compression, For-Else Simplification": its class-method extraction touches layer 1 and
its typical-p reduction is one more writer of the sampling slot. Its exclusion line already names all six of this group, so the owner issued it after
this one. Named in the owner's exclusion list with no spec on `origin/dev` that I found: tuple expansion, decorator
extraction, attribute collapsing, window sliding, lambda simplification, generator expansion, logging extraction,
tool batching, match simplification. Before step one and before your PR run `git -C <worktree> log origin/dev..HEAD
--stat` on the worktrees you overlap (`layer-relevance-decay-5808ef`, `layer-substring-hoist-850bc5`, `cp-eviction-3bb00c`,
`ip-context-pack-267858` appear in `git worktree list`; their contents are unread). Read-only: never edit, commit in or
remove another thread's worktree. Reuse only what has landed.

| Layer | Overlaps (inferred) | The boundary you must state |
|---|---|---|
| 1 `class_hoist` | `substring_hoist` (AST group), shipped `hoist.py` (a system-head cache breakpoint), `boilerplate_extract`, dict-norm's session tables and constant-table extraction, `assert_extract`, the unspecced decorator and attribute siblings | A pointer table over repeated session text is `substring_hoist`'s mechanism. Say what a class attribute adds that a substring does not, or stop. Name the one session table you share; do not build a second. The only landed measurement of repeated session text (relayed from the `except_extract` doc): `boilerplate_extract` found 0 hits in 943 requests for a block of 80 or more estimated tokens repeated more than twice. `substring_hoist` is PR #54, not on `origin/dev`. |
| 2 `valid_extract` | `assert_extract` (dict-expand 2, same words), `except_extract` (setnorm 2), `substring_hoist`, `boilerplate_extract`, `error_template`, `sig_cache` | **Near duplicate of two siblings, and one has measured it.** `except_extract.py` landed as a shadow planner; its doc (relayed, `2026-12-21-setnorm-set-except-extract.md` section 1) found no handler body of 80 or more characters repeated three times in this repo's own history (largest 12 characters against a 54-character pointer) and says the mechanism belongs in `substring_hoist` as a statement-block unit. Reuse its exact-span applier, run the same census for validation checks, expect the same boundary doc. |
| 3 `topp_anneal` | `topp_adapt` (multiline 3), `temp_adapt`, `topk_adapt`, `presence_adapt`, `freq_adapt`, the dict-update group's presence annealing and complexity temperature, `max_tokens_adapt`, `success_bias` | **Seven or more layers write one request slot.** `temp_adapt.py` and `presence_adapt.py` landed as write-gated shadow modules. Relayed from their docs: the Anthropic Messages schema has no line naming `top_p`, `top_k` or `temperature` (API `2026-10-21` removed them); only four older models can take a lowered `temperature` and `temperature` with `top_p` is a 400 everywhere; the compat routes differ per provider. Copy that write gate and the per-route provider table; never a second writer. Phase two, per section 6. |
| 4 `pure_collapse` | `method_collapse` (dict-expand 4, same shape), `env_collapse` (setnorm 4), `var_elision`, `dup_line`, `const_prop`, `partial_eval`, `const_fold` | **Near duplicate of `method_collapse` and of landed `env_collapse.py`**, whose planner already decides dominance of a new binding line, mutation or escape and name collisions (verdicts, exact spans). Reuse that machinery. The only new element is "functions marked as pure": say who marks them, or stop. |
| 5 `age_compress` | `relevance_decay` (AST 2), `eviction_predict` (constprop 5), `sum_trigger` (array-trunc 5, itself a near duplicate), `context_pack`, `prune`, `branch_prune`, `prompt_drop`, shipped trim | **Near duplicate of three scorers**, and the spec calls it advisory. `sum_trigger.py` landed: a pure advisory scorer, `plan_triggers(..., refs_fn=...)`, whose header names `relevance_decay` (PR #28, not on `origin/dev`) as the intended tracker; `importance_prune.py` landed too. Take `sum_trigger`'s scorer; the open point is a threshold on age instead of cost per reference. A boundary doc is the likely result. |
| 6 `with_simplify` | `bool_simplify`, `dead_branch`, `const_fold`, `partial_eval`, `slice_simplify`, `set_norm`, `except_extract` (same Python span-editing code) | Not a duplicate; a narrow, risky edit. Shares span-editing code with the landed `except_extract.py`, `env_collapse.py` and `set_norm.py`: import it, never a sixth parser. |

## 3. Collision rules (the earlier surveys' rules, plus these)

Layer names equal the module name: `class_hoist`, `valid_extract`, `topp_anneal`, `pure_collapse`, `age_compress`,
`with_simplify`. Kill switches: `CHEAPER_LAYER_<NAME>`, `CHEAPER_LAYERS_DISABLE=1`, header `x-cheaper-layers-off`.

| Place | Rule |
|---|---|
| `layer_kit.LAYERS` | One name per line, in a tiny last commit rebased on `origin/dev`; on a conflict keep both. A bare append turns pinned tests red (`test_layer_kit.py`, `test_features.py`, `test_layers_endpoint.py`, `test_features_api`, reported by sibling rows, not run by me): make them registry-derived in the same commit. Until then take the mode as an argument. |
| Python edits (1, 2, 4, 6) | **Use `ast` for node positions only and apply exact-span text replacements on the original text. Never `ast.unparse`** (it reformats the block and drops comments). The exact-span code already exists in the landed `except_extract.py` and `env_collapse.py`: import it. Check the minimum Python for `end_lineno`. |
| `apply_more` stages | Body transforms only, after whatever landed first. Proposed order: `with_simplify` and `pure_collapse` beside `partial_eval` or `const_fold`, before `ast_diff` (they reuse its analyzer); `class_hoist` and `valid_extract` beside `substring_hoist` (they read the assembled history and must share one session table). `age_compress` is a scorer and has no stage. Wiring is its own small PR. |
| `topp_anneal` | Not a body-text stage. Any call site is `app.py` or handler ground (board hard rule 1): a `git apply` patch plus a cover note under `docs/infra-savings/`. |
| `features.py` | One `Feature(...)` row each, `wired=False`, `proof=` names what is not measured. |
| `tagline.js`, `dashboard.html`, `router.py`, `fingerprints_*`, effort code, `decide` | Not edited. Spec section 7's tagline and dashboard categories are one follow-up after two layers log cleanly. |

## 4. Rules every layer follows (restated)

Prefix stability (a changed block is a pure function of its own content, memoized by hash, in memory, bounded); net
accounting (`tokens_avoided` net of any cache miss it causes, a net loss goes in `tokens_spent`, a figure the gateway
did not measure is stored as unknown); shadow first, nothing defaults to `on`; never raise, fail closed; p95 added
under 200 ms, measured with `layer_kit.timed`; counts, hashes and sizes only, no prompt text. **"The original remains
in the local cache" has no wire path:** the model cannot ask a proxy for anything, so say what it honestly means (a
measurement aid in memory, not a recovery path). On disk needs the owner's word (open question on prompts on disk).
Never rewrite a `tool_use` block or anything the harness executes. File-read results are line-number-prefixed
(`N<TAB>code`), so a raw parse fails: say whether you strip and restore the prefix or the layer is inert on the main
source of code.

## 5. Premise checks for step zero (all inferred until you check them)

1. **`class_hoist`.** The spec's "table sent once, later occurrences replaced with references" needs the table and its
   references in the SAME request, because the model cannot resolve a pointer it was not shown and the client may have
   compacted the first copy away. A table at the head moves the cached prefix whenever it changes: append-only, or it
   costs more than it saves. A reference the model copies into an edit breaks the exact match. First measure whether a
   class attribute repeats more than three times inside ONE request's history at all (fixtures built from this repo's
   `git log -p`, counts only); if the repeats are whole re-sent class bodies, that is `substring_hoist`'s case and
   this layer ends at a boundary doc. Say which languages you cover: Python class-level assignments by `ast`, or none.
2. **`valid_extract`.** "A short call to the shared validator" names a function that does not exist in the file, so
   the model may write it into a patch. Say what the reference looks like on the wire. Define a validation pattern
   structurally (`if not ...: raise`, `isinstance` guards) and compare after renaming variables, since identical text
   is rarer than identical shape; count real repeats of three or more. Settle the shared extractor with
   `assert_extract` and `except_extract` first: three threads must not each write one.
3. **`topp_anneal`.** Read the provider docs, do not recall them: which families you route to accept `top_p`, whether it
   may travel with `temperature`, and what extended thinking allows (the relayed finding says current Claude models
   reject it, and `apply_more` acts on the Anthropic family only, so the layer may have no valid target). A lower
   `top_p` changes quality, not token count: `tokens_avoided` is unknown without a randomized holdout (`budget.out_n`
   and `budget.out_sum` are the pattern). "The original remains available for retry" needs a handler seam, because the
   gateway does not retry. Derive the turn count from the message array, not from state kept between requests. Never
   set a value the client set. Phase two: a feasibility doc, an inert library and a holdout design; wire nothing.
4. **`pure_collapse`.** Nothing in Python or JavaScript marks a function pure, so "functions marked as pure" needs a
   source: a fixed allowlist of side-effect-free builtins, or a configured list. Say which. A bound result is one
   shared object: `sorted(x)` returns a new list that a later line may mutate, and binding it makes two names for one
   list. The binding is a new line not in the file; it must dominate every use in the same scope and must not cross a
   statement that rebinds an argument. Break-even is about three calls: compute it from real token counts, then count
   real triples with `ast` over this repo's Python. Settle the analyzer with `method_collapse` and `env_collapse`.
5. **`age_compress`.** Define "referenced" without a model (identifier or path overlap with later turns); age is then
   a function of the message array alone, so the spec's cross-turn tracking may not be needed. Compressing an old
   block changes the prefix on every turn unless the decision is monotone and memoized, so act at a checkpoint or when
   the cache is cold. Cache reads are 98.2% of input tokens (relayed, step one), so a gross figure misleads: report
   net tokens. "Summarization" needs a model and the gateway holds no managed key, so v1 is truncation or a marker,
   or only a scorer. "Blocks the user marked as required" has no marker today: define it (system, tools, the latest
   turns, `tool_use` and `tool_result` pairs). Phase two: a scorer plus shadow counts; import the first scorer that landed.
6. **`with_simplify`.** Removing `with m:` drops `__enter__` and `__exit__`, so the rewrite is exact only for a
   manager with no effect (`contextlib.nullcontext()` and little else). Locks, files, `suppress`, `pytest.raises` and
   `mock.patch` all change behaviour. A bare literal is not a context manager, so the spec's "pure constant" may be an
   empty set. Dedenting the body saves about one indent token per line. Count real `with` statements whose manager is
   `nullcontext()` over this repo's Python with `ast`, and say how `async with` is handled; expect near zero, and a
   near-zero result is the result. Python only; JavaScript `with` is deprecated and out of scope.

## 6. Phases, merge policy and definition of done

Phase one (spec section 7): `class_hoist`, `pure_collapse`, `with_simplify`. Phase one-b: `valid_extract`. Phase two:
`topp_anneal` and `age_compress`; each ends at a feasibility doc and a shadow-only library and wires nothing. All six
start together, write their step-zero doc first and ship off. **Five of six overlap a named sibling and three are
near duplicates** (`valid_extract`, `pure_collapse`, `age_compress`); a boundary doc with no code is an accepted
result, and a near-zero ceiling is a result: the layer stays off.

Merge policy: open a PR to `dev`; do not merge your own; the dispatcher reports it ready and the owner decides. After
it merges, remove your worktree and branch yourself. Done: step-zero doc, then code; tests that fail without the
change; a mutation check (break the line the assertion reads, see the named test go red); kill switches tested (env,
header); p95 measured. Names: `cli/assets/gateway/app/<layer>.py`, `cli/assets/gateway/tests/test_<layer>.py`,
`docs/infra-savings/2026-12-21-classhoist-set-<layer>.md`. Gateway pytest through heavy-run with `--local --reason
"<why>"`, `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run`, explicit paths by blast radius (importers of
`layer_kit`, `features` and `more_layers`), never the whole suite. Your own board row, and a Process-deviation row for
any lock-step phase you skip. A sparse worktree off `origin/dev` under
`/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/<task>`: check the path and branch do not exist first and check
each git exit code (a piped `tail` hid a failed `worktree add` once); never edit the main checkout; commit with explicit
paths; after the first push use `git merge origin/dev`, never a rebase. Keep the bare word "set" out of Bash command
text and commit messages (the secret-command guard refuses it). Every tool call is gated on a fresh Read of the board:
put the Read first in the message and keep each Write or Edit near 30 lines. End your last message with `LANE DONE`
only when the PR is open, CI is read back, the doc is on the branch, your row is updated and nothing is unreported;
otherwise `LANE OPEN: <what is left>`.
