# Lstrip set: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-21 against `origin/dev` `32ce004`, before the six sub-threads started. Spec
(owner text, verbatim): `docs/infra-savings/2026-12-21-lstrip-set-spec.md`. **observed** means I read it in git or ran the
command this session; **relayed** means a sibling survey or the board says it and I did not re-read it; **inferred** means
not checked, so verify it in your step zero. A grep that matched nothing is written "my grep did not match", never "there
is no X".

Read first, they apply to you unchanged: `2026-12-21-setnorm-set-lane-rules.md` (how to work: worktree, board gate, guards,
order of work, commits, report; **all of it applies and this survey does not repeat it**), `2026-12-21-split-set-survey.md`
(the closest sibling set: sections 3 and 5), `2026-12-20-net-new-layers-survey.md` (sections 1 to 3 and 5),
`2026-12-21-layers-c-survey.md` (sections 3 to 7), `2026-12-21-list-expand-set-survey.md` (section 2: the earlier spec owns
the mechanism). Read them with `git show origin/dev:<path>`: a new worktree may be cut from a stale local `dev`.

## 1. What the code shows (observed on `origin/dev` `32ce004`)

- `layer_kit.py:43` `LAYERS` is now a ten-name tuple: `prefetch`, `budget`, `delta`, `cascade`, `hoist`, `decompose`,
  `model_switch`, `tool_subset`, `array_trunc`, `loop_unroll`. Any name outside it is `off`. Registering a name breaks
  pinned tests (relayed: `test_layer_kit.py`, `test_features.py`, `test_layers_endpoint.py`, `test_features_api.py`).
- **No sampling field is read or written by the request path.** My grep for
  `temperature|top_p|top_k|typical_p|mirostat|frequency_penalty|presence_penalty` over `app.py`, `more_layers.py`,
  `layers.py` and `layer_kit.py` did not match (positive control: `family` matched 7 lines in `more_layers.py`).
- **The one landed sampling planner is `temp_adapt.py`, "SHADOW-FIRST and WRITE-GATED".** Its header (read) says that even in
  `on` it writes `temperature` only when the caller passes `allow_write=True`, which nothing does, and that API version
  `2026-10-21` rejects `temperature`, `top_p` and `top_k` (a 400 even at the default). `mirostat_eta_adapt` is the next
  user of that slot, not a new one.
- **None of this set's names exists.** `lstrip_collapse`, `inst_extract`, `mirostat_eta_adapt`, `insert_collapse`,
  `age_density_drop` and `with_else_simplify` match no file under `docs`, `cli/assets/gateway`, `cli/src` or `scripts` on
  `origin/dev` (my grep did not match; the same command matched 17 files for `temp_adapt`), none of the remote branch
  names (positive control: 34 contain `layer`), and none of the 40 open PRs I listed.
- **Modules on `origin/dev` that matter to you:** `temp_adapt`, `presence_adapt`, `sum_trigger`, `importance_prune`,
  `prompt_drop`, `loop_unroll`, `array_trunc`, `set_norm`, `model_switch`. The `method_extract` doc,
  `scripts/method_extract_core.py` and two test files are on `origin/dev` too (commits `36f89dc`, `e2918e3`). **Not
  landed:** `partial_eval`, `const_fold`, `dead_branch`, `eviction_predict`; open PRs: `relevance_decay` (#28),
  `pop_collapse` (#41, boundary doc), `split_collapse` (#37, boundary doc), `topp_adapt` (#66), `typicalp_adapt` (#42).
- `layer_events` keeps `tokens_avoided` and `dollars_avoided` apart from routing savings and values dollars itself
  (relayed): a layer passes tokens, `token_class`, `model` and `basis`, never a price.

## 2. Census the dispatcher ran (observed; one corpus, one parser, not tokens)

`ast.parse` over every tracked `.py` file on `origin/dev` `32ce004`: 209 files parsed, 0 unparsed. Read with
`python3 -I`, no transcripts, no live traffic. This is **this repo's own Python only**, which is not what a user's prompts
contain; widen it in your step zero (the CPython 3.11.0 stdlib, as `method_extract_ceiling.py --tree` does).

| Pattern | Count | What it means for the spec's own guardrail |
|---|---|---|
| `.lstrip(` calls | 13 | longest nested chain 1; **0** runs of three consecutive `x = x.lstrip(...)` statements |
| `.insert(` calls | 105 | longest run of consecutive same-name `x.insert(...)` statements is 1; **0** runs of three |
| `with` statements | 360 | **0** whose manager is a constant or `nullcontext()` |
| classes / instance methods | 221 / 365 | duplication between classes is `method_extract`'s measured question, not recounted here |

The spec's three-or-more guardrails never fire on this corpus. That is a result for the corpus, not a verdict on yours.

## 3. Overlap: "not specified before" does not hold for any of the six (inferred from docs; sibling code unread unless said)

| Your layer | Closest siblings | Verdict (the dispatcher's reading, inferred) |
|---|---|---|
| 1 `lstrip_collapse` | `split_collapse` (#37: 0 chains met its gate), `pop_collapse` (#41: 0 runs), `method_collapse`, `partial_eval`, `const_fold`; "strip collapsing" is in the owner's exclusion list and my grep for `strip collaps` over docs and code did not match, so it has no spec | The one unclaimed slice is the strip family itself. **A chain on a name is not evaluable; a chain on a literal is `const_fold`.** The only transform that needs neither is an idempotent chain (same argument repeated). Measure, then likely a boundary doc. |
| 2 `inst_extract` | **`method_extract` (landed: doc, `scripts/method_extract_core.py`, `scripts/method_extract_ceiling.py`, tests)**, `magic_extract`, `sig_cache`, `substring_hoist`, `boilerplate_extract` | **Strict duplicate of a measured NO-GO.** An instance method is a `FunctionDef` in a `ClassDef` whose first argument is `self`: a subset of what `method_extract` counted. Reuse its script, build no second table. |
| 3 `mirostat_eta_adapt` | `temp_adapt` (landed, write-gated), `presence_adapt` (landed), `topp_adapt` (#66), `typicalp_adapt` (#42), `freq_adapt`, `topk_anneal` | **The ninth writer of one request-parameter family.** One classifier (`task_class.py`), one writer. Premise unverified (section 5, item 3). |
| 4 `insert_collapse` | `pop_collapse` (#41), `dict_update_collapse`, `set_add_collapse`, `incr_collapse`, "append collapsing" and "extend collapsing" (exclusion list), `partial_eval` | **A run of mutating calls on one container** (the split-set survey, section 3, row 4). Partial duplicate; the run-finder is shared. |
| 5 `age_density_drop` | `sum_trigger` (landed advisory scorer), `relevance_decay` (#28), `importance_prune` (landed), `prompt_drop` (landed), `eviction_predict` (no code), `prune`, `context_pack` | Same family: score a context block, advise a pruner. Yours is only the age-times-density axis, and "density" is undefined in the spec. Partial duplicate. |
| 6 `with_else_simplify` | `for_else_simplify` (merged boundary doc, PR #40), `bool_simplify`, `ternary_flat`, `dead_branch`, `partial_eval`, `try_simplify` | **The construct does not exist in Python (observed, section 5, item 6).** Likely a boundary doc. |

**Rule: the earlier spec owns the mechanism** (import-prune survey, section 1). Build only the slice no earlier layer
covers. If nothing is left, your deliverable is a one-page boundary doc with the evidence, your board row and `LANE DONE`;
no code. That is a valid result, not a failure. Before step one and again before your PR run `git fetch origin dev`,
`git grep` your module name and the sibling's on `origin/dev`, and `git -C <worktree> log origin/dev..HEAD --stat`. Read
sibling worktrees only: never edit, commit in or remove one. If a sibling's PR lands first, reuse its function or close
yours with a comment that keeps your evidence. Never copy from an unmerged branch.

## 4. Collision rules (the earlier surveys' rules, restated for your names)

Layer names equal module names: `lstrip_collapse`, `inst_extract`, `mirostat_eta_adapt`, `insert_collapse`,
`age_density_drop`, `with_else_simplify`.

| Place | Rule |
|---|---|
| `layer_kit.LAYERS` | Add your own name in a tiny last commit rebased on `origin/dev`, one name per line; on a conflict keep every name. The registration commit relaxes the pinned tests. Until then take the mode as an argument and test it directly. Registering a layer that cannot apply adds an admin switch for nothing: skip it and say so. |
| `apply_more` stages | The fixed stage order recorded by the list-expand survey (section 3) applies. **Yours:** `lstrip_collapse`, `insert_collapse` and `with_else_simplify` sit right after `partial_eval` and `const_fold`, import their analyzer and write no second parser; `inst_extract` sits with `substring_hoist` and shares its table; `mirostat_eta_adapt` is one request parameter and cannot be a stage for the Anthropic family; `age_density_drop` is a scorer with no stage in v1. Wiring is its own small PR. |
| `features.py` | One `Feature(...)` row each, `wired=False` until something calls it; `proof=` says what is not measured. Owner rule: every net-new token-saving feature gets an admin on/off control. |
| `app.py` handlers, `_forward`, any request-parameter write | Not yours (board hard rule 1; the decide-path owner is `local_10d3b300`). A `git apply` patch plus a cover note under `docs/infra-savings/`. `mirostat_eta_adapt` ends here at best. |
| `tagline.js`, `dashboard.html` | Not edited in v1. Spec section 7 asks for tokens and dollars avoided as distinct categories: log them per layer name and never add them to routing savings. One follow-up after two layers log cleanly; it is not part of v1. |
| `router.py`, `fingerprints_*`, effort code | Never edit (spec section 8). |
| the full-fidelity marker | Reuse `x-cheaper-literal` if a sibling landed it, else propose it and say so. `_fwd_headers` strips `x-cheaper-*`, so read it from `req_headers` (relayed). |
| the board | Your own row only; commit that file alone with an explicit path. |

## 5. Premise checks for step zero (observed where marked, otherwise inferred until you check)

**Across 1, 2, 4 and 6: text the model must quote back.** These rewrite code the model may copy into an edit. A view that
diverges from the file breaks a later exact-match edit, and the retry costs more than the saving. v1 default scope is user
`text` and `system` blocks, never a `tool_result` (where file contents arrive), unless a shadow measurement shows how often
a later `tool_use` input holds text that exists only in the original. **"The original remains in the local cache" is not a
recovery path:** the gateway runs no tool loop and the model cannot ask a proxy for anything; say in your doc what it
honestly means (an in-memory measurement aid, bounded, never on disk). Use `ast` for node positions only and apply
exact-span replacements on the original text; never `ast.unparse`. Python only; anything else is a no-op. Never read raw
session transcripts to measure a ceiling: use fixtures, this repo's Python, a stdlib tree and `git log -p`.

1. **`lstrip_collapse`.** **Observed (Python 3.11.0):** on `'baab'`, `s.lstrip('a').lstrip('b')` is `'aab'` while
   `s.lstrip('ab')` is `''`, so a chain with different arguments is **not** the single call with merged arguments; and
   `s.lstrip().lstrip()` equals `s.lstrip()`, so the same argument repeated is idempotent. Define "pure" and "a chain of
   lstrip calls" in one sentence each (nested `a.lstrip(x).lstrip(y)`? three statements `s = s.lstrip(...)`?). "Rewritten
   as a single lstripped literal" needs a literal receiver, which is constant evaluation (`const_fold`); on a name the
   result is unknown at rewrite time. Compute `est_tokens` before and after and substitute only when shorter. Census: 0
   qualifying chains in this repo; measure a stdlib tree before you claim a number. `str.lstrip` is Python's; do nothing
   for other languages.
2. **`inst_extract`.** Run `scripts/method_extract_ceiling.py` restricted to instance methods before you write anything: it
   already implements the normalised-AST pattern, the window kinds and the cost sets, and reported 0 net tokens at the
   three-copy guardrail under the conservative set (relayed, board row 113; re-run it, do not quote it). A "short
   application of the shared method" needs a definition the model can see in the same request, because the client may
   compact the first mention away. "Session-level" needs a session key: 0 of 94 ledger rows carried `x-session-id`
   (relayed). Real duplication between classes is usually inheritance. Say what is new beyond `method_extract` or end as a
   boundary doc.
3. **`mirostat_eta_adapt` (phase two).** (a) **Whether any served family accepts it is unverified.** My grep for `mirostat`
   over `docs`, `cli/assets/gateway`, `cli/src` and `scripts` did not match (positive control: `temp_adapt` matched 17
   files), and the one landed provider reading (`temp_adapt.py`) says the Anthropic API rejects sampling fields at version
   `2026-10-21`. Read the provider docs and cite them: count `mirostat` in the Anthropic Messages schema (a bare count, as the
   `frequency_penalty` and `presence_penalty` lanes did) and in each OpenAI-compatible family the gateway serves. (b) **From
   memory, not read, so inferred:** Mirostat is a sampler of local runtimes such as llama.cpp and Ollama; `mirostat_eta` is
   its learning rate and has effect only when the Mirostat mode is on, which is off by default; the entropy target is a
   separate parameter, `tau` ("mirostat-tau reduction" is in the owner's exclusion list). If so, lowering `eta` does not
   narrow the candidate set, and the spec's "default reduction 0.1" would land on or below its own 0.01 floor. Verify each
   piece against a primary doc before you rely on it. (c) "Producing longer or less direct output" is unproven: the only
   observable is output tokens per task class, shadow against `on`, with the confound `budget` has. (d) One classifier and
   one writer for the whole sampling family: extend `temp_adapt`'s table and `allow_write` gate or end as a boundary doc;
   any write to a request is a handler edit, so a `git apply` patch plus a cover note. Deliverable: a feasibility doc with a
   sourced verdict per served family and, only if one accepts the field, a shadow planner that returns "would set eta" and
   writes nothing for `anthropic`. "Not possible as specified" is a valid result.
4. **`insert_collapse`.** **Observed (Python 3.11.0):** `l = [1, 2]; l.insert(0, 9); l.insert(0, 8)` and `m = [1, 2];
   m[:0] = [8, 9]` both give `[8, 9, 1, 2]`, so a run of inserts at one index is a slice assignment with the values in
   reverse call order; the order is the whole hazard. Also check, in the language reference rather than from memory, how
   `insert` treats an index past the end and a negative index, and that another name bound to the same list sees the same
   final list. "A single list construction" needs the list's earlier contents, which only a literal assigned just before
   supplies, and then this is constant evaluation (`partial_eval`, not landed). Decide the boundary with `pop_collapse`
   (#41), `dict_update_collapse` and `set_add_collapse`: they share one run-finder, so build none of your own. Compute
   `est_tokens` before and after (a seven-call run is about 70 tokens; the slice form about 20) and book a loss as
   `tokens_spent`. Census: longest run of three or more `insert` statements on one name is 1 in this repo, so expect a
   ceiling near zero and say so.
5. **`age_density_drop` (phase two).** The spec's own sequencing makes it phase two, and its own guardrail makes it advisory.
   (a) **"Token density" is undefined.** Tokens per what? Define it in one sentence before you build, and show it differs
   from the cost-per-reference rank `sum_trigger` already scores (`tokens / (1 + references in the last N turns)`, relayed,
   board row 143; read `sum_trigger.py` and import its feature extraction, do not copy it). (b) Age and "not referenced
   recently" are `relevance_decay`'s definitions (PR #28, open): reconcile with it, and never copy from an unmerged branch.
   (c) The gateway may not rewrite history it did not write (the `layers.py` header says so, relayed), a rewrite of an earlier
   block invalidates the cached suffix (cache reads are 98.2% of input tokens and 76.3% of input spend, relayed, step-one
   measurement) and the thinking blocks after it. So the only honest output is a ranked advice list for the existing pruners,
   with a net-token estimate that counts the cache cost. (d) Age across turns needs a session key and per-session state:
   in memory only, bounded, and 0 of 94 ledger rows carried `x-session-id` (relayed). Deliverable: a feasibility doc and a
   shadow-only scorer; wire nothing. "Nothing here that `sum_trigger` does not already do" is a valid result.
6. **`with_else_simplify`.** **Observed (Python 3.11.0, `ast.parse`):** `with a:` followed by an `else:` block raises
   `SyntaxError: invalid syntax`, while the same shape on `for` and on `try ... except` parses. So the construct the spec
   simplifies is not Python. Confirm it against the language reference's grammar for the `with` statement (the lane that
   closed `for_else_simplify` read the `for` text with `pydoc`), and say which other languages the gateway can see that
   have a `with ... else` (my census says none in this repo's Python; do not claim "no language" unless you enumerated).
   The nearest real thing is a `with` whose manager is a constant, such as `nullcontext()`: its body always runs, so
   nothing is "untaken", and removing the wrapper means dedenting the body, which saves a few tokens at most.
   Census: 360 `with` statements in this repo, 0 with a constant or `nullcontext` manager. `for_else_simplify` (PR #40,
   merged) found that a `for ... else` is not a two-way branch either (ceiling 0.0004% of Python tokens). Build no second
   constant-condition analyzer. Expected result: a boundary doc whose finding is "premise false", with the executed check.

## 6. Phases, merge policy and definition of done

Spec section 7 puts `lstrip_collapse`, `insert_collapse` and `with_else_simplify` first, then `inst_extract` and
`mirostat_eta_adapt`, with `age_density_drop` in phase two. The premise checks move one:

- **Wave 1** (boundary check, then a census over a wider corpus, then a sign measurement): `lstrip_collapse`,
  `insert_collapse`, `with_else_simplify`; each may end as "fold into the sibling" or "premise false".
- **Wave 1b:** `inst_extract` (re-run `method_extract_ceiling.py` on instance methods; likely a boundary doc).
- **Phase two** (feasibility doc plus a shadow-only library, nothing wired): `age_density_drop`, and `mirostat_eta_adapt`,
  which moves here because no served family is shown to accept the field.

All six start together; the waves decide landing order, not start order. All ship off by default and must not change a
request in `shadow`. Merge policy: open a PR to `dev` (or end at a doc on `origin/dev`), never merge your own PR, and
remove your worktree and branch once it is contained in `origin/dev`. Done is exactly lane-rules items 5 to 7, with the
step-zero doc at `docs/infra-savings/2026-12-21-lstrip-set-<layer>.md` recording what it does, why, what it touches, the
section 3 boundary, the result of each section 5 check and what is unverified. Tests through heavy-run with `--local
--reason "<why>"` (the remote hosts lack pytest), explicit paths chosen by blast radius, summary line read unpiped.

## 7. Decisions for the owner (none made by the dispatcher)

1. **Sampling fields:** nine specs now want one request-parameter writer (`temp_adapt`, `topp_adapt`, `topk_adapt`,
   `presence_adapt`, `freq_adapt`, `typicalp_adapt`, `presence_anneal`, `complexity_temp`, `mirostat_eta_adapt`), the
   landed planner is write-gated, and the provider doc it cites rejects the fields for current Claude models. Fold them
   into one thread and one feasibility doc?
2. **Runs of mutating calls:** `insert_collapse`, `pop_collapse`, `dict_update_collapse`, `set_add_collapse` and
   `incr_collapse` share one run-finder. Fold them into one module instead of landing five?
3. **Constant evaluation:** `lstrip_collapse` and `insert_collapse` need the analyzer that `partial_eval` and `const_fold`
   own, and neither has landed.
4. **Prompt-derived text on disk:** v1 keeps everything in memory, and "the original remains in the local cache" has no wire
   form. Say so if you want it on disk (open since the response-cache question).
5. Spec section 7 asks for tokens and dollars avoided in the tagline and dashboard: one follow-up after two layers log
   cleanly. Not started, and not part of v1.

## 8. Lock-step status of this dispatching thread

This thread wrote the spec and this survey, ran one read-only census, and dispatched six sessions; it wrote no product code.
Issue-reporter, backlog-groomer and sprint-planner ran as this survey. Dev-implementer, reviewer, qa-runner, reviewer-qa,
uat-releaser and auditor are **N/A for the dispatcher** (docs and dispatch only) and **required of each sub-thread**.
Sprint-reporter is the board row. Not verified by this thread: any sibling worktree's contents, any provider document, any
measurement beyond the census in section 2.

## 9. Addendum, 2026-12-23: superseded, do not dispatch these six

Observed on `origin/dev` `85b650fb`: all six layers are built by the all-layers orchestrator (`local_9c76cf09`). Each has a
module under `cli/assets/gateway/app/`, a `layer_catalog.py` row, a doc `docs/infra-savings/2026-12-21-<layer>.md` and a
test file that names it, and `2026-12-21-all-layers-ledger.md` lists each as BUILT with a wired toggle. **Section 1's claim
that none of this set's names exists was true at `32ce004` and is no longer true.** No sub-session was started from this
survey. Sections 2 to 5 are observations from that day: they still explain why the shipped forms are narrow (a `with ...
else` is not Python, so `with_else_simplify` builds the nullcontext neighbour; `mirostat_eta_adapt` is a planner that writes
nothing for Anthropic). Read the per-layer docs and the ledger for what was built, not this survey. Not verified by this
thread: that the six layers' tests pass, and what any of them saves on real traffic.
