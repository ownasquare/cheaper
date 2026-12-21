# Tuple set: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-20 (Pacific), against `origin/dev` as fetched that evening, before the six
sub-threads started. Spec (owner text, verbatim): `docs/infra-savings/2026-12-21-tuple-set-spec.md`. **observed** means
I read it in git on `origin/dev` this session; **relayed** means a sibling survey or the board says it and I did not
re-read the code; **inferred** means not checked, so verify it in your step zero. A grep that matched nothing is written
"my grep did not match", never "there is no X".

Read first, they apply to you unchanged: `2026-12-20-net-new-layers-survey.md` (sections 1 to 3 and 5),
`2026-12-21-layers-c-survey.md` (sections 3 to 7), `2026-12-21-import-prune-set-survey.md` (section 1: the earlier spec
owns the mechanism), `2026-12-21-code-text-set-survey.md` (section 4, point 1: code the model must quote back),
`2026-12-21-fragment-set-survey.md` and `2026-12-21-multiline-set-survey.md` (the fullest premise checks, and the
sampling-parameter collision), and `2026-12-21-step-one-traffic-measurement.md`.

## 1. What the code shows

- **observed, `more_layers.py` on `origin/dev`:** `apply_more(body, headers, *, req_headers, session, model, record_event,
  family="anthropic", env=None)` returns `(body, headers, on_complete)` and returns the caller's own objects unchanged when
  `family != "anthropic"` or `body` is not a dict. It reads a mode for exactly four names (`hoist`, `delta`, `budget`,
  `prefetch`) and returns early when all are `off`. Each stage is isolated; a fault is counted, never raised.
  `on_complete(usage)` returns early unless `status` is 200 and `usage_source == "body"`, and carries only
  `input_tokens`, `output_tokens`, `cache_read`, `cache_create_5m`, `cache_create_1h`: **counts only, no `stop_reason`,
  no output text.** So no layer can learn "this reply looped" or "this window overflowed" from usage alone.
- **observed:** only the `anthropic` family reaches `apply_more`. A layer that sets a parameter only another provider
  accepts has no caller today.
- **relayed (multiline and fragment surveys):** `layer_kit.LAYERS` is one tuple of six names and four tests pin it;
  `est_tokens(chars) = int(chars / 3.5) + 1` is the only estimator, "deliberately high", and the gateway has no
  tokenizer; `layer_events` has a `dollars_avoided` column that `record_layer_event` fills from the catalog (pass
  tokens, `token_class`, `model` and `basis`, never a price); nothing under `app/` names `temperature` or `top_p`
  outside tests; nothing edits a `tool_result` or `tool_use` block; `task_class` has `summarize`, `explain`, `review`,
  `code_fix`, `code_gen`, `default`, the last two correctness-critical.
- **relayed (dead-branch survey):** its grep for a model's context window under the gateway and the price catalog did
  not match, so where a window lives is open. **I did not run my own grep for it**; do it in step zero.
- **observed, names:** my grep for `tuple_expand`, `decorator_extract`, `rep_adapt`, `attr_collapse`, `window_slide` and
  `lambda_simplify` over all of `origin/dev` did not match. Positive control on the same tree: a grep for
  `tuple|decorator|repetition.penalty|lambda` over `docs/infra-savings` and `docs/alignment` matched 9 files. No
  worktree in `git worktree list` is named for any of the six.
- **observed, siblings in flight (contents unread):** `setnorm-set-dispatch`, `dict-norm-dispatch`,
  `dict-expand-dispatch`, `list-expand-dispatch`, `fragment-set-dispatch`, `intern-dispatch`, `multiline-dispatch`,
  `constprop-dispatch`, `layers-d-dispatch`, `partial-eval`. The spec's section 0 names the list-expand and dict-expand
  sets, but **no spec for either is on `origin/dev`**, so their mechanisms are unread.

## 2. Overlap: the spec's "not specified before" does not hold for five of the six

Sources: the sibling specs on `origin/dev` (the set-normalization spec read in full this session; the others by
heading and by the sibling surveys) and the board. Read the sibling's own doc before you rely on a row.

| Your layer | Closest siblings | Verdict (the dispatcher's reading, inferred) |
|---|---|---|
| 1 `tuple_expand` | `loop_unroll` (fragment 1), `list_expand` and `dict_expand` (named in spec section 0, unread), `const_prop`, `string_intern`, `num_compress` | Same family: expand a small constant into explicit statements. The fragment survey's sign question applies unchanged: expansion usually GROWS text. Not a duplicate of code that exists, but it takes the same slot and analyzer as `loop_unroll`. |
| 2 `decorator_extract` | `except_extract` (set-normalization 2), `boilerplate_extract` (fragment 5), `substring_hoist` (AST 5), `template_specialize` (intern 4), shipped `hoist` | **Strict clone of `except_extract`**: same trigger (pattern seen more than twice, applied after three), same output (session reference, later short call). The only difference is the AST node (a decorator list instead of a handler). |
| 3 `rep_adapt` | `temp_adapt` (fragment 3), `topp_adapt` (multiline 3), `presence_adapt` (set-normalization 3), `freq_adapt` and a top-k layer (named in section 0, unread) | **Hard collision, the fifth or sixth of one family**: a task-class rate drives one sampling parameter. One owner must hold the classifier and the injection point. |
| 4 `attr_collapse` | `env_collapse` (set-normalization 4), `method_call_collapse` (named in section 0, unread), `var_elision` (code-text 3), `const_prop`, `string_intern` | **Strict clone of `env_collapse`**: same trigger (three or more), same output (first intact, later a short binding), same stated reason ("constant for the request"). Attribute access is NOT constant the way an environment lookup is (section 4). |
| 5 `window_slide` | `relevance_decay` (AST 2), `context_pack` (import-prune 6), `eviction_predict` (constant-propagation 5), `sum_trigger` (array-trunc 5), `prune`, `branch_prune`, `marginal_resize` (unique-layers 1), `preflight_budget` (dead-branch 5), shipped trim | **Seven scorers and pruners over the same block array.** Its own spec calls it "advisory to the existing pruning layers". The one idea none of them names is the trigger (distance from the window limit), and the window limit has no source in the gateway (section 1). |
| 6 `lambda_simplify` | `cf_flatten` (intern 5), `partial_eval` (layers-c 1), `const_fold`, `type_strip`, `ternary_flatten` (named in section 0, unread), `fmt_simplify` | A different construct (a lambda), the same machinery (an `ast` pass, an equivalence rule, a rewrite). Its own spec skips expressions under 30 tokens, which is nearly every lambda (section 4). |

**Rule: the earlier spec owns the mechanism.** You build only the slice no earlier layer covers. If nothing is left,
your deliverable is a one-page boundary doc with the evidence, your board row, and `LANE DONE`; no code. That is a valid
result, not a failure. Before step one and again before your PR run `git fetch`, `git grep` your module name and the
sibling's on `origin/dev`, and `git -C <worktree> log origin/dev..HEAD --stat`. Read sibling worktrees only: never edit,
commit in or remove one. If a sibling's PR lands first, reuse its function, or close yours with a comment that keeps your
evidence. Never copy from an unmerged branch.

**Shared mechanism, two pairs (decide in step zero, in the open):** `decorator_extract` with `except_extract`, and
`attr_collapse` with `env_collapse`. The later thread imports the earlier thread's analyzer (a repeated-AST-node-pattern
finder, a repeated-expression binder) and adds only its node kind. Two threads must not each write a second parser.

## 3. Collision rules (the earlier surveys' rules, restated for your names)

Layer names equal module names: `tuple_expand`, `decorator_extract`, `rep_adapt`, `attr_collapse`, `window_slide`,
`lambda_simplify`.

| Place | Rule |
|---|---|
| `layer_kit.LAYERS` | Add your own name in a tiny last commit, one name per line. On a conflict keep every sibling's name. Until then your code takes the mode as an argument and tests it directly. Pinned tests: `test_layer_kit`, `test_features`, `test_features_api`, `test_layers_endpoint`; relax them to registry-derived, never delete. |
| `apply_more` stages | Proposed, for the owner to confirm. `tuple_expand` and `lambda_simplify` right after `partial_eval`, beside `loop_unroll` and `cf_flatten`, taking their analyzer. `attr_collapse` beside `env_collapse` and `var_elision`. `decorator_extract` right after `substring_hoist`, before `hoist`. `rep_adapt` sets one request parameter in the `budget` and `stop_opt` slot. `window_slide` is NOT a stage: a scorer's advice only. Land library and tests first; wiring is its own small commit. |
| `features.py` | One `Feature(...)` row, `wired=False` until something calls it; `proof=` says what is not measured. |
| `app.py`, `_forward` | Not yours (board hard rule 1). A `git apply` patch plus a cover note under `docs/infra-savings/`. |
| `tagline.js`, `dashboard.html`, `router.py`, `fingerprints_*`, effort code | Never edited. Spec section 7 asks for tokens and dollars in the tagline and dashboard: log them per layer name; one follow-up owned by the dispatcher renders them once two layers log cleanly. |
| dollars | Pass `tokens_avoided`, `token_class`, `model` and `basis` to `record_event`. Never change `store.py` or `metrics.py`. |
| the board | Your own row only; commit that file alone with an explicit path. |

## 4. Premise checks for step zero (all inferred until you check them; written as checks, not verdicts)

**Everywhere.**
- *The exact-match edit hazard.* A harness edits a file by exact string match on text the model copied from a
  `tool_result`. The gateway runs no tool loop, so the model cannot fetch "the original" the spec says stays in a local
  cache. Never rewrite a `tool_use` block or anything the harness executes; show any rewrite harmless to a later edit,
  or keep it off blocks the model will edit.
- *Prefix stability.* The client re-sends its original history every turn, so the output must be a pure function of the
  block's content (memoize by hash, in memory, bounded) or the cached prefix moves. Cache reads are 98.2% of input
  tokens (relayed). Report net tokens, and say what the first mid-session switch-on costs.
- *The sign.* Every rewrite here adds or removes characters and may add a definition line. Compute `est_tokens(before)`
  against `est_tokens(after)` per candidate and apply only when the result is shorter; count the rest as skipped.
  `est_tokens` is chars / 3.5, so a saving of a few characters is below its resolution: say so and name the proxy
  tokenizer if you use one. A result of "stays off, ceiling near zero" is valid.
- *Kill switch, latency, privacy.* Test the env switch, `CHEAPER_LAYERS_DISABLE` and the header; p95 from
  `layer_kit.timed` (budget 200 ms); a fault leaves the caller's body unchanged and is counted. "The local cache" is an
  in-memory memo in v1; nothing on disk without the owner's word; counts, hashes and sizes only in ledgers.

**1 `tuple_expand`.** (a) *Does it save anything?* `a, b = 1, 2` is a handful of tokens; `a = 1` newline `b = 2` repeats
the `=` and adds a line break. Expect the expansion to be longer, not shorter, and measure it on this repo's own Python
before writing the module. The spec's test asserts expansion, not saving: add the saving assertion. (b) *Soundness.* Python
by stdlib `ast` only. A constant source only: `a, b = b, a` is a swap and expanding it is wrong; starred targets, nested
targets, attribute or subscript targets, an unpacking in a `for` or a `with`, and a source with a call are out. Edit at
token level: `ast.unparse` drops comments and layout. (c) *Boundary.* Take `loop_unroll`'s slot and analyzer; if it or
`const_prop` already expands small constants, stop and report.

**2 `decorator_extract`.** (a) *Boundary first.* `except_extract` owns the mechanism; settle with its thread who writes the
repeated-pattern finder. If nothing is left, end at a boundary doc. (b) *Wire form.* No provider dereferences a reference
the model was not shown, so "a short application of the shared decorator" works only if the model sees the definition
earlier in the SAME request, which costs tokens. Replacing an earlier turn moves the cached prefix; replace only the newest
copy, append-only, decided once on first sight and memoized. (c) *Meaning.* A decorator applied by a different name is not
the same code: decorator order, arguments, and a decorator that is itself defined in the file all change the result. A
decorator the model will edit or re-emit must keep its original text.

**3 `rep_adapt`.** (a) *The spec contradicts itself.* "Default increase 0.25" with "never above 1.2": on the scale where
1.0 means no penalty (the open-source `repetition_penalty`), 1.0 plus 0.25 is 1.25 and the cap binds on every adjustment;
on an OpenAI-style penalty (0 means none) the cap means something else. Read the provider docs for each model the
gateway routes to, do not recall them: which accept a repetition, frequency or presence penalty, on which scale, and what
they reject. (b) *No caller.* Only the `anthropic` family reaches `apply_more` (observed), and the sibling thread that read
the sampling docs found `temperature`, `top_p` and `top_k` rejected on current Anthropic models (relayed, board row for
`request_collapse`); whether Anthropic accepts any penalty parameter is inferred "no". If so the layer has nothing to set
and ends at a feasibility doc plus a shadow library. (c) *No signal.* `on_complete(usage)` carries counts only (section 1),
so "looping rate per task class" has no source. `output_tokens` at `max_tokens` means truncation, not looping, and the
gateway keeps no output text. Define a loop detector that needs no text, or say there is none. (d) *Quality.* Penalizing
repeats damages code, where identifiers legitimately repeat; `task_class` marks `code_fix` and `code_gen`
correctness-critical. (e) *One owner.* `temp_adapt`, `topp_adapt`, `presence_adapt` and the frequency and top-k layers
share this request and this slot: share the classifier, never set a value the caller sent, and never two parameters in
one request. Settle with the sibling threads in the open before step one.

**4 `attr_collapse`.** (a) *Boundary first.* `env_collapse` owns the mechanism (first intact, later a binding); import its
binder and add only attribute chains, or stop and report. (b) *"Constant for the request" is false for attributes.* An
environment lookup is fixed for a process; an attribute is not: a property, a `__getattr__`, a descriptor, an
assignment between two reads, a call that mutates the receiver, an alias, another thread. The sound form is narrow: a
receiver and attribute with no store, no deletion, no call and no await between the first and last read in one block.
Python by `ast` only; skip any attribute that is called, stored or deleted. (c) *The binding costs.* `_a = obj.attr`
adds a line and a name; with three uses of a short chain it is longer than the original. Compute the break-even and apply
only above it. (d) *The exact-match edit hazard applies fully:* the rewritten block contains a name the file does not,
and a model that copies from it into an edit fails. Keep it off any block the model may edit; measure how often a later
`tool_use` quotes text that exists only in the original.

**5 `window_slide` (phase two).** (a) *Boundary.* Seven scorers and pruners already cover the same array (section 2); the
only slice none names is the trigger, "within a threshold of the window limit". (b) *No limit to compare against.* The
dead-branch survey's grep found no per-model window in the catalog (relayed), `est_tokens` is chars / 3.5 and
deliberately high, so an estimate near a limit it cannot name would fire early. Find where a window lives, or say the
trigger has no source. (c) *Advisory only.* The gateway does not rewrite history (relayed, `layers.py` header and the
`external_memory` row). A dropped middle turn moves the cached prefix and may orphan a `tool_use` from its `tool_result`
(inferred; verify in the provider docs); the client's own compaction and the shipped trim already act near the limit
(relayed, import-prune survey). (d) *"Recent relevance score"* needs a definition without a model: reuse
`relevance_decay`'s, do not write a third. End at a feasibility doc plus a shadow library that reports what it would
mark and changes nothing.

**6 `lambda_simplify`.** (a) *The spec's own guardrail removes its subject.* It skips "expressions under 30 tokens",
and almost every simple lambda body is under 30 tokens (`lambda x: x[0]` is a handful). Measure the body-size
distribution over this repo's Python with `ast` before writing code; if nothing is left above the floor, the result is a
boundary doc. (b) *The sign.* A lambda passed as a callback cannot be "inlined"; a named helper adds a `def` line and a
name, which is longer than the lambda; `operator.itemgetter` adds an import. Apply only a rewrite your estimator shows is
shorter. (c) *Soundness.* Late-bound closures over a loop variable, default-argument capture, a lambda used as a dict or
sort key, and evaluation time all change meaning when a lambda is replaced. Python by `ast` only; a body with a call, a
yield, an await or a walrus is out. (d) *Boundary.* `cf_flatten`, `partial_eval`, `const_fold` and the ternary layer own
the expression machinery: take their analyzer and slot. The exact-match edit hazard applies.

## 5. Landing rule (the owner's, 2026-12-21; no exceptions)

1. **Land the minute the writing is done.** The moment your source, tests and docs are written, commit them with
   explicit paths (never `git add -A`), merge `origin/dev`, and push to `origin/dev`. Not at the end of the task, and not
   after proof.
2. **Run tests only after everything has landed on `origin/dev`.** Proof (pytest, the mutation check, the kill-switch and
   latency tests) runs at the pushed commit, never before. A failure is a new fix commit, landed at once.
3. **No pull request until source, tests and docs are all committed and pushed to `origin/dev`.** If the branch is then
   already contained in `origin/dev` and GitHub shows no diff, record the containment in your report instead.
4. **Mechanics** (from the lane notes). Start with `git fetch origin dev` and `git merge origin/dev` (the session may be
   cut from `main`). Use `git merge`, never `git rebase`, after a first push. Push as its own call:
   `git push origin <your-branch>:dev` (a literal branch name, no `-u`, no `HEAD`, not chained with commit or rebase).
   `dev` moves every minute, so on a non-fast-forward loop fetch, merge, push in a scratch script run as `bash <file>`.
   If a push is refused as `RELEASE_BLOCKED`, stop, quote the refusal, report `LANE OPEN`, and do not look for another
   route. Your board row is its own commit, landed the same way.
5. **Phases.** Phase one: `tuple_expand`, `attr_collapse`, `lambda_simplify`; each starts with the section 2 boundary
   check and the section 4 sign check and may end as "stays off" or "fold into the sibling". Phase one-b:
   `decorator_extract`, `rep_adapt` (the second ends at a feasibility doc and a shadow library unless a provider
   accepts the parameter). Phase two: `window_slide`, a feasibility doc and a shadow scorer, nothing wired. All six ship
   off by default; `shadow` never changes a request.

## 5a. What arrived on `origin/dev` after this survey was written (observed in a merge diffstat, contents unread)

Modules: `env_collapse.py`, `except_extract.py`, `presence_adapt.py`, `temp_adapt.py`, `loop_unroll.py`, `sum_trigger.py`,
`set_norm.py`, `field_prune.py`, `importance_prune.py`, `model_switch.py`, `max_tokens_adapt.py`, `prompt_drop.py`.
Specs and surveys for five newer groups (concat, dict-update, format, gen, split). Each repeats the same three shapes:
"repeated X collapsing" (string concat, list append, dict update, set add, string format, counter increment, string
split, dict pop, subscript), "session-level common X extraction" (constant expression, format specifier, magic method,
logging statement, class method) and "adaptive sampling-parameter annealing" (frequency penalty, presence penalty,
top-k, temperature, typical-p). So `attr_collapse`, `decorator_extract` and `rep_adapt` are each a later member of a
family of six to eight. Read the landed module of your closest sibling before step one; **the earlier code owns the
mechanism and your row in section 2 is a prediction, not a verdict.** The gen-set survey (line 58) already names
`tuple_expand` as the likely sibling of `gen_expand` and `attr_collapse` as a sibling of its subscript layer.

## 6. Definition of done

- Step-zero doc first, then code; it lands under rule 1 like everything else.
- Files: `cli/assets/gateway/app/<layer>.py`, `cli/assets/gateway/tests/test_<layer>.py` and
  `docs/infra-savings/2026-12-21-tuple-set-<layer>.md` (what it does, why, what it touches, the section 2 boundary, the
  result of each section 4 check, what is unverified). Tests fail without the change; a mutation check breaks the line
  an assertion reads and a named test goes red; kill switches tested; p95 from `layer_kit.timed`.
- Pytest through heavy-run with `--local --reason "<why>"` (the remote hosts lack pytest), explicit paths chosen by
  blast radius (importers of `layer_kit`, `features` and `more_layers`), `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run`,
  and read the summary line unpiped. Use `CHEAPER_FEATURES_FILE` pointed at a nonexistent path for the endpoint tests.
- Your own board row, and a Process-deviation row for any lock-step phase you skip. Work only in your own sparse
  worktree under `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/`; load `lean-worktrees`; never edit the main
  checkout; remove the worktree once it is contained in `origin/dev`.
- Read the board with the Read tool FIRST in each message that needs a gated call, and keep each Write or Edit short.
- End the last message with `LANE DONE` only when everything is on `origin/dev`, proof ran at that commit, CI is read
  back, the board row is updated and nothing is unreported; otherwise `LANE OPEN: <what is left>`.

