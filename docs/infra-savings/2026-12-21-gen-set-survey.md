# Generator set: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-21 against `origin/dev` `ef71f85` (fetched again later; the board and docs
moved, so re-fetch before you rely on any line). Spec (owner text, verbatim):
`docs/infra-savings/2026-12-21-gen-set-spec.md`. **observed** means I read it in git or ran it in this thread;
**relayed** means a sibling doc or board row says it and I did not re-read the code; **inferred** means not checked, so
verify it in your step zero. A grep that matched nothing is written "my grep did not match", never "there is no X".

Read first, they apply to you unchanged: `2026-12-20-net-new-layers-survey.md` (sections 1 to 3 and 5: seam shape,
shared lines, prefix stability, net accounting, shadow first, never raise, latency, no prompt text stored, honest
results, definition of done), `2026-12-21-layers-c-survey.md` (sections 3 to 7), `2026-12-21-code-text-set-survey.md`
(section 4, point 1: code the model must quote back), `2026-12-21-fragment-set-survey.md` (sections 2 to 4: the
sampling-parameter and reference-table families), `2026-12-21-list-expand-set-survey.md` (sections 2, 3, 4 and 8) and
`2026-12-21-setnorm-set-survey.md` (the rule for Python edits and the shared sampling-field writer).

## 1. What the code shows (observed unless marked)

- `layer_kit.py:43`: `LAYERS = ("prefetch", "budget", "delta", "cascade", "hoist", "decompose")` on one line, so
  `layer_mode()` returns `off` for any other name until yours is added. Switches: `CHEAPER_LAYER_<NAME>`,
  `CHEAPER_LAYERS_DISABLE=1`, header `x-cheaper-layers-off`. `layer_kit.py:50`: `LATENCY_BUDGET_MS = 200.0`.
- **`temperature`:** my grep for `temperature` (case-insensitive, `*.py`) under `cli/assets/gateway/app` did not match;
  the positive control `LAYERS` matched in the same command. The fragment-set survey found the same. So the gateway
  neither reads nor writes any sampling field today, and whether real harness traffic sends one is unmeasured.
- `cli/assets/gateway/` holds `Dockerfile`, `app/` and `requirements.txt` only (my `ls`): no `pyproject.toml`, so the
  minimum Python version is not declared in a manifest. Whether `ast.Match` (3.10) and `end_lineno` (3.8) exist where the
  gateway runs is open: read the Dockerfile base image and the launcher before you rely on either.
- None of `gen_expand`, `log_extract`, `temp_anneal`, `sub_collapse`, `tool_batch`, `match_simplify` matches anywhere in
  `docs` or `cli` on `origin/dev` (my `git grep`; the positive control `dead_code|partial_eval` matched several
  `docs/infra-savings` files), in the 28 worktree names under `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/`
  (mine included), in the names listed under `.claude/worktrees`, in any local or remote-tracking branch name, or on the
  alignment board (control `dead_code`: 4 matches). **The six names are free as of that read.**
- Relayed (board rows 68 and 77, code not re-read): the gateway executes no tool (no subprocess call in `app/*.py`), the
  model's reply never reaches it (`on_complete(usage)` carries counts only), the event store keeps no tool name, argument
  or result hash, and `decompose.CONCURRENCY = 4` is the only concurrency control found and is unwired.
- Relayed (board row 79, a provider-docs finding by the `request_collapse` thread, **not verified by me**): `temperature`,
  `top_p` and `top_k` are rejected on every model at API version 2026-10-21; at 2023-06-01 `temperature` is fixed at 1 on
  Claude 4.7 and later, and 0 is accepted only on Opus 4.6, Sonnet 4.6, Opus 4.5 and Haiku 4.5 without thinking.

## 2. Overlap: the spec's "not specified before" does not hold for five of the six

The spec's section 0 names `loop unrolling`, `adaptive temperature`, `boilerplate extraction`, `list expansion`, `top-p
reduction`, `top-k reduction`, `assertion extraction`, `method-call collapsing`, `ternary flattening` and `constant
folding` as existing. Each is the sibling of a layer below. Sources: the sibling specs and surveys on `origin/dev` (read
for headings and the overlap tables, not for sibling code, which I did not read), and the board rows.

| Your layer | Closest siblings | Verdict (the dispatcher's reading, inferred) |
|---|---|---|
| 1 `gen_expand` | list-expand set `list_expand`, dict-expand set `dict_expand` (its section 1 is your section 1 with "dictionary comprehension"), fragment `loop_unroll`, `partial_eval`, `const_fold` | **Third member of one family:** expand a comprehension over a small literal. Not a duplicate in node type (a generator expression is not a list or dict comprehension) but it takes their analyzer and their slot. Unlike them it changes semantics: a generator is lazy and single-use. |
| 2 `log_extract` | dict-expand `assert_extract` (its section 2 is your section 2 with "assertion"), setnorm `except_extract`, multi-line `error_template`, dict-norm `const_table`, fragment `boilerplate_extract`, `substring_hoist`, intern `string_intern`, list-expand `url_short` | **One reference-table mechanism, not seven** (intern and list-expand surveys). You are a selector (what counts as a logging statement) and an estimator. **Possible strict duplicate** of `assert_extract`. |
| 3 `temp_anneal` | fragment `temp_adapt` (the same parameter), dict-expand `topk_adapt`, list-expand `freq_adapt`, setnorm `presence_adapt`, multi-line top-p layer, constprop `max_tokens_adapt`, shipped `budget` | **Same family and the same slot.** The setnorm and list-expand surveys already say all sampling layers need ONE sampling-field writer. Yours is a schedule over turn count, not a second writer. |
| 4 `sub_collapse` | dict-expand `method_collapse` (its section 4 is your section 4 with "method call" and "receiver"), intern `string_intern` and `num_compress`, constprop `const_prop` (the inverse transform), code-text `var_elision`, `entity_coref` | **Near-strict duplicate of `method_collapse`'s mechanism:** repeat an expression, introduce a short binding. The Subscript node is the only difference. |
| 5 `tool_batch` | `parallelism_throttle`, `pre_inject`, `prefetch_elide`, `depth_limit`, `elide`, `incremental-tools`, `session_tool_share`, `tool-result-reuse`, the first spec's "batching", unwired `decompose.CONCURRENCY` | **Partial.** Nothing in the gateway issues or orders tool calls, so the spec's mechanism has no actor here. The distinct slice is the pair statistics, which no sibling computes. |
| 6 `match_simplify` | `dead_branch` (its section 1), `partial_eval` section 1.2, `const_fold`, intern `cf_flatten`, list-expand `ternary_flat`, constprop `const_prop` | **Near-strict duplicate** unless it handles the `Match` node none of them names. The intern survey says: "Build no second constant-condition analyzer." |

Named in the spec's exclusion list with no spec on `origin/dev`: `tuple expansion`, `decorator extraction`,
`repetition-penalty increase`, `attribute collapsing`, `window sliding`, `lambda simplification`. My heading grep over
`docs/infra-savings` did not match any of them (positive control: `list expansion` matched), so write "named, no spec
on origin/dev", never "novel". `tuple_expand` is the likely sibling of `gen_expand`, and `attr_collapse` of
`sub_collapse`: `git grep` both again before step one.

**Rule: the earlier spec owns the mechanism** (import-prune and list-expand surveys). Build only the slice no earlier
layer covers. If nothing is left, your deliverable is a one-page boundary doc with the evidence, your board row and
`LANE DONE`; no code. That is a valid result, not a failure. Before step one and again before your PR run `git fetch
origin dev`, `git grep` your module name and the sibling's on `origin/dev`, and `git -C <worktree> log origin/dev..HEAD
--stat`. Read sibling worktrees only: never edit, commit in or remove one. If a sibling lands first, reuse its function
or close yours with a comment that keeps your evidence. Never copy from an unmerged branch.

## 3. Collision rules (the earlier surveys' rules, restated for your names)

Layer names, one per layer, equal to the module name: `gen_expand`, `log_extract`, `temp_anneal`, `sub_collapse`,
`tool_batch`, `match_simplify`.

| Place | Rule |
|---|---|
| `layer_kit.LAYERS` | Add your own name in a tiny last commit rebased on `origin/dev`, one name per line; on a conflict keep every name. Until then your code takes the mode as an argument and tests it directly. A bare append turns four pinned tests red (relayed, board rows 74 and 75: `test_layer_kit.py:30` and `:89`, `test_features.py:53`, `test_layers_endpoint.py:61`), so the registration commit also relaxes them, ideally to derive from the registry. |
| `apply_more` stages | Body transforms only, in the fixed order the earlier surveys agreed, then record yours. **Yours:** `gen_expand` right after `list_expand` and `dict_expand`; `match_simplify` right after `ternary_flat` and `dead_branch`; both import the first landed analyzer and never write a second parser. `sub_collapse` goes with the binding layers (`method_collapse`, `string_intern`), after the body shrinkers; `log_extract` with the reference-table layers, right after `substring_hoist`. `temp_anneal` sets one request parameter in the slot `temp_adapt` uses and, for the Anthropic family, may not be a stage at all. `tool_batch` is not a stage. Land the library and tests first, the wiring as its own small PR rebased on `origin/dev`. |
| `features.py` | One `Feature(...)` row in the layer's PR, `wired=False` until something calls it (a switch for an uncalled layer is refused), `proof=` says what is not measured. Owner rule 2026-12-20: every net-new token-saving feature gets an admin on/off control. |
| `app.py` handlers, `_forward` | Not yours (board hard rule 1; the decide-path owner is `local_10d3b300`). Deliver a `git apply` patch plus a cover note under `docs/infra-savings/`. `temp_anneal` and `tool_batch` end here. |
| `tagline.js`, `dashboard.html` | Not edited in v1. Spec section 7 asks for tokens and dollars as distinct categories in the tagline and dashboard: log them per layer name through `record_event` and never add them to routing savings. One follow-up owned by the dispatcher renders them once two layers log cleanly. The tagline has a pre-commit gate (board rule 2). |
| `router.py`, `fingerprints_*.py`, effort code | Never edit. |
| dollars | Pass `tokens_avoided`, `token_class`, `model` and `basis` to `record_event`; `Metrics.record_layer_event` values the dollars (relayed, fragment survey). Never add a column or change `store.py` or `metrics.py`. |
| the board | Your own row only; commit that file alone with an explicit path. |
| worktrees | A sparse worktree off `origin/dev` under `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/<task>` (load `lean-worktrees`). Never edit the main checkout, whose local `dev` trails `origin/dev`. |

## 4. Premise checks for step zero (all inferred until you check them; written as checks, not verdicts)

**Everywhere.**
- *The exact-match edit hazard and the wire form.* A harness edits a file by exact string match on text the model copied
  from a `tool_result`, and the gateway runs no tool loop. "The original remains in the local cache" therefore has no
  wire path (the model cannot ask a proxy for anything): in v1 it is a measurement aid, not a recovery path, and you say
  so in your doc. Any rewrite of a block the model will quote or edit must be shown harmless, or stay off it. Measure in
  `shadow` how often a later `tool_use` input contains text that exists only in the original.
- *Prefix stability.* The client re-sends its history every turn. The output must be a pure function of the block's
  content (memoize by hash, in memory, bounded) or the cached prefix moves. Cache reads are 98.2% of input tokens and
  76.3% of input spend (relayed, step-one report). Say what introducing the layer mid-session costs once.
- *Net accounting.* `tokens_avoided` is net of any cache write or miss the change causes; a net loss goes in
  `tokens_spent`. `est_tokens(chars)` is `chars / 3.5 + 1`, "deliberately high" and not a tokenizer: name the basis, and
  log only a candidate that is shorter by that estimator. A figure the gateway did not measure is stored as unknown.
- *Python edits.* Stdlib `ast` for node positions only; apply exact-span text replacements on the original text and
  **never `ast.unparse`** (it drops comments and moves every token). Python only; any other language is a shadow count.
  A parse failure, a bound exceeded or a timeout leaves the caller's body unchanged and is counted. Check
  `end_lineno` and, for layer 6, `ast.Match` against the interpreter the gateway really runs on.
- *Defaults.* Everything ships `off`; `shadow` never changes a request. No prompt text on disk: counts, hashes and sizes
  only. Kill switches (env, `CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off`) are tested; p95 comes from `layer_kit.timed`.

**1 `gen_expand`.** (a) *Does it save anything?* `sum(f(x) for x in (1, 2, 3))` expands to a LONGER text unless the
element expression is evaluated, and only a pure-literal element can be evaluated without running code. Compute
`est_tokens` before and after per candidate. The spec's test asserts expansion, not saving: add the saving assertion.
(b) *Semantics.* A generator is lazy and single-use; a list is eager and reusable. Expansion is equivalent only where
the consumer is a pure reducer (`sum`, `any`, `all`, `min`, `max`, `"".join`) and the elements are pure literals; say
what you do for `next()`, a stored generator, a source that is a name, or a call, and say whether "an explicit list or
sequence" means a list or a tuple. (c) *Boundary.* Take `list_expand` and `dict_expand`'s analyzer and slot. If one has
landed and covers `GeneratorExp`, stop and report. (d) Measure prevalence first, over this repo's own Python and
`git log -p`: how many generator expressions iterate a literal of 5 or fewer elements? Expect near zero.

**2 `log_extract`.** (a) *Wire form.* A logging statement is code the model reads and copies. "A short call to the
shared logger" names a helper that exists in no user file, so an edit that copies it writes a call to nothing, and the
definition must be on the wire in the same request and counts against the saving. (b) *Selector.* Define "the same
logging pattern": the same call shape with different arguments, or byte-identical text? Python `logging`/`logger.*`
only (no JS parser was seen, inferred); say how `print` and `console.log` are treated. (c) *Boundary.* `assert_extract`,
`except_extract`, `error_template`, `const_table`, `boilerplate_extract` and `substring_hoist` are the same mechanism with
a different selector. Read their step-zero docs; extend the one reference table or end as a boundary doc. (d) Replace only
the newest copy, never an earlier turn. Default scope user `text` and `system` blocks, never a `tool_result`.

**3 `temp_anneal`.** (a) *Provider facts first, from the docs, not from recall.* Is `temperature` accepted on each
served model, is it rejected or forced when extended thinking is on, its range and default, and is it part of any cache
key? The board row 79 finding (section 1, relayed) says it is rejected or fixed on current Claude models. **If the
parameter cannot be written, the lane ends at a boundary doc and that is the result.** (b) *Whose value.* The caller's
explicit `temperature` is the base and wins. Never add one the caller did not send (the gateway reads and writes none
today, and a forced-default model would answer 400), never raise one, never lower below the spec's 0.1 floor (a base
already under 0.1 is left alone: the floor limits the reduction, it is not a minimum to impose). "The original
temperature remains available for retry" has no meaning on a stateless request (fragment survey): each request stands
alone. (c) *Turn count.* No server-side session counter was seen. Derive it from the request (the count of user turns in
the history) and say what compaction does to it: a compacted history shortens, so a count-based temperature jumps back.
(d) *Does it save anything?* "More consistent output" is not a token saving. `tokens_avoided` is unknown, never an
estimate, unless a holdout shows output tokens fall (the `budget.out_n` and `budget.out_sum` pattern). Report it as a
behaviour layer with zero attributed savings if it does not. (e) *One writer.* Read `temp_adapt`'s step-zero doc: yours
is a pure schedule function `(base, turn_count) -> value` that its writer can call, or a boundary doc. Do not write a
second sampling-field writer. (f) `task_class` marks `code_fix` and `code_gen` correctness-critical; take the stance
`temp_adapt` recorded for them, and say so.

**4 `sub_collapse`.** (a) *Break-even first.* `d["key"]` costs about 4 to 5 tokens; a binding line costs about 8 and each
later use about 1 to 2. At the spec's threshold of three accesses the net saving is near zero or negative unless the
subscript chain is long: compute it with the estimator and log only a candidate that is net shorter. (b) *Soundness.* A
subscript is not constant for the request. Skip when the container or any index name is reassigned, deleted, augmented or
mutated between the uses (`.append`, `.update`, `.pop`, a call that receives the container), when the access is a store
target, when it crosses a function, closure or loop scope, or when `__getitem__` can have a side effect (a `defaultdict`
inserts). Straight-line code in one block only. (c) *The spec contradicts itself:* "the first access is left intact;
later accesses are replaced with a binding" needs a new statement that holds the first access's value, placed before the
first use. Say where it goes, choose a name that cannot collide with a name in the block, and count that line's tokens.
(d) *Boundary.* `method_collapse` is the same transform on a Call node: one analyzer, whichever lands first; yours is the
Subscript node, or a boundary doc. (e) The exact-match hazard applies in full: the model will quote a binding that is not
in the file.

**5 `tool_batch` (phase two).** (a) *No actor.* A proxy cannot issue a tool call: the model decides, the harness
executes, and the gateway runs no tool (relayed, board rows 68 and 77). "The second is included in the same turn" and
"advisory to the existing tool-execution logic" have no counterpart here. (b) *What is observable.* The next request's
history carries each assistant turn's `tool_use` blocks and the `tool_result` that followed, so a gateway can count, from
history alone, which tool names were issued in one assistant message and which in adjacent turns, and test dependence
(does a later `tool_use` input contain content from the earlier result). Keep tool NAMES and counts only: no input, no
result text, nothing on disk. The event store keeps no tool name (relayed), so say where a counter lives. (c) *Where the
saving is.* An avoided round trip avoids one more request that re-reads the cached prefix: record it as `calls_avoided`
with the cache-read `token_class`, measured in `shadow`, never as input tokens. (d) *Dependence cannot be proven by a
proxy:* two writes to one file are independent by data and not by order. So the output is a count and a recommendation,
never an instruction; a hint written into the prompt moves the cached prefix, and that is `pre_inject`'s ground. (e)
*Boundary.* Read `parallelism_throttle`, `pre_inject`, `prefetch_elide`, `depth_limit` and `elide`, and consume their
output. Deliverable: a feasibility doc and a shadow-only pair counter over a fixture; wire nothing; a `git apply` patch
and cover note only if a handler hook is needed.

**6 `match_simplify`.** (a) *The subject must be constant too.* Constant patterns decide nothing unless the subject is
known: a literal, or a name bound once to a literal in the same block. Without a known subject, leave it. (b) *Pattern
semantics.* A bare name is a capture pattern and always matches, `_` is the wildcard, a guard (`case 1 if x:`) needs
evaluation, `|` is an alternative, `True`, `False` and `None` match by identity while other literals match by equality
(so `case True` does not match the subject `1`), and sequence, mapping and class patterns are not constants. First match
wins. Skip anything you cannot decide exactly. (c) *Version.* `ast.Match` exists from Python 3.10: read the Dockerfile
and the launcher, check `hasattr(ast, "Match")` at import, and no-op without it. (d) *Boundary.* Build no second
constant-condition analyzer: if `dead_branch` or `partial_eval` has landed, add the `Match` node there; if neither has,
end as a boundary doc. (e) *Prevalence.* A match on a constant subject is rare in real code and linters flag it; measure
over this repo's Python and `git log -p` first. The spec's 80-token floor makes the per-site saving small by construction.

## 5. Phases and definition of done

Spec section 7: phase one `gen_expand`, `sub_collapse`, `match_simplify` (local, measurable); phase one-b `log_extract`,
`temp_anneal`; phase two `tool_batch`, which ends at a feasibility doc and a shadow-only library and wires nothing.
Several of the six may honestly end at a boundary doc (sections 2 and 4). All six start now because there are six;
each writes its step-zero doc first, then code. All ship off by default and `shadow` never changes a request.

- **Done:** a step-zero doc, then code; tests that fail without the change (and a saving assertion, not only an
  "it changed" assertion); a mutation check (break the line the assertion reads, see the named test go red); kill switches
  tested; p95 from `layer_kit.timed`. A near-zero measured ceiling is a result, the layer stays off, and "not possible
  as specified" is acceptable. No raw transcripts: build fixtures and use this repo's own `git log -p` for real text.
- **Files:** `cli/assets/gateway/app/<layer>.py`, `cli/assets/gateway/tests/test_<layer>.py` and
  `docs/infra-savings/2026-12-21-gen-set-<layer>.md` (what it does, why it exists, what it affects, what is unverified,
  the section 2 boundary, the result of each check in section 4).
- **Merge policy:** open a PR to `dev`; do not merge your own; the dispatcher reports it ready and the owner decides, in
  phase order. After it merges, remove your own worktree and branch with the non-forced sequence.
- **Tests:** pytest through heavy-run with `--local --reason "<why>"` (the remote hosts lack pytest),
  `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run`, explicit paths chosen by blast radius, never the whole suite,
  and read the summary line unpiped. Use the secret-safe launcher for any command that can inherit credentials. A
  shell guard refuses a command containing the bare token `env` (relayed, setnorm survey): put such patterns in a file.
- **The board gate** blocks every tool call until the board is Read at its current commit, and sibling threads push
  board commits every minute or two. End every message with a narrow Read of the board (`offset` 1, `limit` 3), keep each
  Write to about 35 lines, and build a long file as scratchpad parts joined with `cat`. A blocked call runs nothing, so
  resend it unchanged.
- **Your own board row** and a Process-deviation row for any lock-step phase you skip. Commit that file alone, with an
  explicit path, and push. Start every session with `git fetch origin dev` and read docs with `git show origin/dev:<path>`.
- End your last message with `LANE DONE` only when the PR is open (or the boundary doc is on `origin/dev`), CI is read
  back, the doc is on the branch, your row is updated and nothing is unreported; otherwise `LANE OPEN: <what is left>`.

## 6. Lock-step status of this dispatching thread

This thread wrote two docs and dispatched six sessions; it wrote no product code. Issue-reporter, backlog-groomer and
sprint-planner ran as this survey. Dev-implementer, reviewer, qa-runner, reviewer-qa, uat-releaser and auditor are **N/A
for the dispatcher** (docs and dispatch only; nothing to build, review or audit beyond the docs themselves) and are
**required of each sub-thread**. Sprint-reporter is the board row. **Not verified by this thread:** any sibling
worktree's contents, any provider doc (including the temperature finding in section 1), the gateway's Python version,
and any measured ceiling. Open owner questions, unchanged: prompts or derived templates on disk (v1 keeps every memo in
memory), and the single sampling-field writer (who owns it, once `temp_adapt` and its siblings have written their docs).
