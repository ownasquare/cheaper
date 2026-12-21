# Intern set: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-21 (board time) against `origin/dev` `a22fd08`, before the six sub-threads
started. Spec: `docs/infra-savings/2026-12-21-intern-set-spec.md`. **observed** means read in git on that commit or in
a sibling worktree on disk; **relayed** means a sibling survey or the board says it and I did not re-read the code;
**inferred** means not checked, so verify it in your step zero. A grep that matched nothing is written "my grep did not
match", never "there is no X".

Read first, they apply to you unchanged: `2026-12-20-net-new-layers-survey.md` (sections 1 to 3 and 5), then
`2026-12-21-layers-c-survey.md` (sections 3 to 7, the fullest rule set), `2026-12-21-code-text-set-survey.md` (section
4, point 1: code the model must quote back) and `2026-12-21-dead-branch-set-survey.md` (sections 3 to 5). Read them
with `git show origin/dev:<path>`: a new worktree may be cut from a stale local `dev`.

## 1. What the code shows (observed on `a22fd08`)

- `more_layers.apply_more(body, headers, *, req_headers, session, model, record_event, family, env)` returns `(body,
  headers, on_complete)`, acts only for `family == "anthropic"` and a dict body, hard-codes four names (hoist, delta,
  budget, prefetch) and isolates each stage's fault. `layer_kit.py:43`: `LAYERS = (...)` on one line; any name not in it
  is `off`. Three tests pin that tuple (`test_layer_kit.py:30-31`, `test_features.py:50,53`, `test_features_api.py:143`):
  the registration commit must relax them, and `features.py` needs a `Feature(...)` row (`wired=False` until called).
- `Metrics.record_layer_event(layer, *, tokens_avoided, tokens_spent, calls_avoided, model, token_class, request_id,
  session, basis, detail, ts)` (`metrics.py:744`) **values dollars itself** on the served model's rate and stores NULL for
  an unknown model. That settles the sibling surveys' disagreement: a layer passes tokens, a `token_class` and a `basis`,
  never a price, and tokens and dollars are already separate columns.
- `layer_kit.est_tokens(chars)` is `chars/3.5 + 1`, "deliberately high", for size gates only. There is no tokenizer in
  the tree (relayed, code-text survey). Any token figure you log names its basis.
- `prefetch.py` is a bigram predictor over **task classes** (`task_class.CLASSES`: summarize, explain, review, code_fix,
  code_gen). Its own docstring: it never performs a call (no managed key, no semantic cache) and a predicted type is not
  a request. It has a rolling miss tracker that disables at over 70% misses across 50 predictions.
- Effort: `_extract_effort(body)` (`app.py:90`) is "measure-only, never modified". The one effort WRITE on the wire is
  `fingerprints_grok.advise_effort` behind `ROUTER_GROK_EFFORT_ROUTING` (`app.py:233-237`, `:1606`), default off, xai only.
  `learning_store.py` records effort and `sim_next` (similarity of the next turn, a re-ask proxy) with no validated
  threshold, off unless `ROUTER_LEARNING=record`; the board says no database exists on the maintainer's machine.
- My grep for `stop_reason` over `app.py` did not match (positive control: `effort` matched 41 times), and board rows 69
  and 72 say `on_complete(usage)` carries counts only. So the gateway has **no success label** for a turn.
- None of `string_intern`, `effort_downgrade`, `num_compress`, `template_specialize`, `cf_flatten`, `prefetch_elide`
  exists in `origin/dev` or in any worktree's `docs/` (my `git grep` and `grep -rl` did not match; the same queries
  matched `substring hoist` and the fragment-set files).

## 2. Overlap map: the "unique" claim fails for most layers (read this before step zero)

Spec and survey docs are on `origin/dev` for batches A, B, C, `ast-diff-set`, `code-text-set`, `import-prune-set`,
`dead-branch-set` and, re-checked at `3bfb69e` a few minutes before mine, `fragment-set` (`fragment_cache`,
`boilerplate_extract`, `temp_adapt`, `ws_norm`, `model_switch`, `loop_unroll`) and `constprop-set` (`const_prop`,
`fmt_simplify`, `tool_compress`, `dup_line`, adaptive max-tokens, predictive eviction). **Docs only:** none of those
sets' code has landed, and the board has no row for the last two yet. Reuse only code that has landed; never copy an
unmerged branch. **The fragment-set survey (its section 2) already gives the in-process content-hash memo to
`fragment_cache` and any model-visible label scheme to `boilerplate_extract`.** So `string_intern` and
`template_specialize` write neither a third memo nor a third label scheme: import theirs once landed, or end at a
boundary doc.

| Layer | Overlaps | Boundary you must state |
|---|---|---|
| 1 `string_intern` | `substring_hoist`, `entity_coref`, fragment-set `fragment_cache` and `boilerplate_extract`, `nonllm-compress` | four specs replace repeated text by a short pointer and none has landed code. **One reference-table mechanism, not five.** Yours is only identical string literals inside one block. |
| 2 `effort_downgrade` | `success_bias`, fragment-set `model_switch` (same "recorded failure" guard, same "advisory to the router"), learning loop phase C, `marginal_resize`, shipped `advise_effort` | one outcome ledger shared with those, not a third. Effort writes are decide-path ground. |
| 3 `num_compress` | `tokenizer_norm`, fragment-set `ws_norm`, constprop `format-string` | numbers only. If `tokenizer_norm` landed a measured rule table, extend it. |

| 4 `template_specialize` | `template_select`, `skeleton-reuse`, `hoist`, `substring_hoist`, `fragment_cache`, `boilerplate_extract` | the gateway sees finished text, never a template, so "same template filled twice" is a repeated block: `substring_hoist`'s case. |
| 5 `cf_flatten` | **`dead_branch` (its section 1 is yours), `partial_eval` section 1.2 ("dead branches"), `dead_code`**, constprop propagation | **near-strict duplicate.** Build no second constant-condition analyzer. |
| 6 `prefetch_elide` | shipped `prefetch.py`, `elide`, `pre_inject` (the mirror image: same prediction, applied to the result) | nothing prefetches a tool result today (section 1). Phase two. |

**Rule: the earlier landed spec owns the mechanism.** You build only the slice no earlier layer covers. If nothing is
left, your deliverable is a one-page boundary doc with the evidence, your board row and `LANE DONE`; no code. That is a
valid result, not a failure. Before step one and again before your PR run `git fetch origin dev`, `git grep` your module
name and the sibling's on `origin/dev`, and `git -C <worktree> log origin/dev..HEAD --stat` (read only: never edit,
commit in or remove another thread's worktree). **Owner decision requested (board):** which set owns the single
"repeated text becomes a pointer" mechanism, or whether to fold all of them into `substring_hoist`.

**Two later sets landed their docs while this survey was written** (`setnorm-set`, `multiline-set`, both spec only).
Read their spec sections before step one: `multiline-set` 1 (multi-line string collapsing), 2 (error-message
templating) and 6 (boolean expression simplification) touch the same ground as layers 1, 4 and 5 here, and its 3
(adaptive top-p) and `setnorm-set` 3 (presence penalty) share layer 2's "write a sampling or effort field" problem.

## 3. Collision rules (the earlier surveys' rules, plus these)

| Place | Rule |
|---|---|
| layer names | `string_intern`, `effort_downgrade`, `num_compress`, `template_specialize`, `cf_flatten`, `prefetch_elide`. Add yours to `layer_kit.LAYERS` in a tiny last commit rebased on `origin/dev`, one name per line, relaxing the three pinned tests; on a conflict keep both. Until then take the mode as an argument and test it directly. |
| `apply_more` stages | Body transforms: `cf_flatten`, `num_compress`, `string_intern` (code shrinks first, after `dead_branch`, `partial_eval`, `dead_code`), then `template_specialize` (prose), before hoist, delta, budget. `effort_downgrade` sets no body text and `prefetch_elide` advises an observer: neither is a body stage. Follow whichever order landed first and record it. Wiring is its own small PR. |
| `features.py` | One `Feature(...)` row each, `wired=False`, `proof=` says what is not measured. |
| `app.py`, `_forward`, `router.py`, `fingerprints_*`, effort code | Not yours (board rule 1). Patch plus a cover note under `docs/infra-savings/`. Spec section 8 allows one advisory signal, layer 2's, and nothing else. |
| `tagline.js`, `dashboard.html` | Not edited in v1 (spec section 7 is one follow-up after two layers log cleanly). |
| the board | Your own row only; commit that file alone with an explicit path. |

## 4. Rules every layer follows (restated)

1. **Prefix stability.** A changed block must be a pure function of its own content (memoize by hash, in memory,
   bounded), or the cached prefix moves. Cache reads are 98.2% of input tokens, 76.3% of input spend (relayed, step one).
2. **Net accounting.** `tokens_avoided` is net of what the change costs (a legend, a cache miss); a net loss goes in
   `tokens_spent`; unknown stays unknown.
3. **Shadow first.** Nothing defaults to `on`. Kill switches tested: env, `CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off`.
4. **Never raise.** A fault leaves the caller's body unchanged. 5. **p95 under 200 ms**, measured with `layer_kit.timed`.
6. **No prompt text stored**: counts, hashes, sizes. The spec's "original stays in the local cache" is an in-memory
   bounded memo in v1 (on disk needs the owner's word; open). It is a measurement aid, not a recovery path: **the model
   cannot ask a proxy for anything.**
7. **Honest results.** A near-zero ceiling is a result and the layer stays off. "Not possible as specified" is
   acceptable. No raw transcripts: use fixtures and this repo's own `git log -p`.

## 5. Premise checks for step zero (all inferred until you check them)

**Across 1, 3, 4 and 5: the exact-match edit hazard.** Code reaches the model in `tool_result` blocks. It copies
`old_string` from what it saw, so a view that diverges from the file breaks a later edit, and the retry costs more than
the saving. Default scope is user `text` and `system`, never a `tool_result`, unless a shadow measurement shows a later
`tool_use` input containing text that exists only in the original is near zero.

1. **`string_intern`.** "Expands before the provider call" saves nothing: the provider bills what it receives, so an
   expansion in the sending process undoes the saving. The only wire-honest form is a pointer the model can read in the
   same request, with a one-time explanation. Break-even for a literal of L tokens seen n times, pointer r tokens,
   explanation k tokens: saving = (n-1)(L-r) - k. With `est_tokens` a 16-character literal is about 5 tokens, r about 2
   and k about 20, so n must be about 9; a 100-character literal needs n of 2. Count real repeats first. Skip fenced
   code, tool arguments and paths. Decide against `substring_hoist` explicitly.
2. **`effort_downgrade`.** Three gaps. (a) No success label exists (section 1); the nearest proxy is "no re-ask", from
   `learning_store.sim_next`, whose threshold no one validated. (b) "Unless the user explicitly requested a higher
   effort" cannot be told from a client's default: `_extract_effort` returns what was sent. (c) "The original effort
   remains available for retry" has no wire form: a retry is a new client request, and a failure at the lower effort is
   only visible as that retry. Scope: a pure `advise(task_class, session, requested) -> level | None`, per-session
   state, shadow counters, a `features.py` row, and a patch with a cover note for the decide-path owner. It writes no
   effort.

3. **`num_compress`.** Type and meaning: `1e6` is a float in Python, `1M` is ambiguous, a named constant needs a
   definition the model cannot see, `1_000_000` adds tokens. Substitute only a type-preserving form in a language the
   layer knows; never in strings, identifiers, versions, ids, hashes, timestamps or tool arguments. Tokenizers split
   digit runs into short groups, so a shorter string need not be fewer tokens and `est_tokens` (chars) cannot certify a
   saving: log `basis=chars_estimate`, or ask the owner for an offline measured table. Measure foldable literals over
   this repo first.
4. **`template_specialize`.** Define "template": the wire has no template syntax. The harness authors `system` and
   `tools`; Cheaper authors a few hundred tokens (`template_select`: a 1,000-token shorter head is worth at most 0.216%
   of spend, relayed from the board). The sound form replaces only the NEWEST copy of a block with a pointer to an
   earlier copy in the same request (append-only). Measure how often the newest turn repeats an earlier block first.
5. **`cf_flatten`.** Python only via stdlib `ast`. "Pure constant" means a literal or its negation, never
   `TYPE_CHECKING`, `__debug__`, `sys.platform`, `if __name__` or a flag name. Removing a guard dedents the body and
   shifts line numbers. Measure how many constant guards this repo's Python has: expect near zero. Import the analyzer
   that lands first (`dead_branch`, else `partial_eval`); the likely deliverable is a boundary doc.
6. **`prefetch_elide` (phase two).** Define "prefetch" first: nothing in the gateway prefetches a tool result (section
   1) and the harness runs tools. No event carries a tool name or a "model used it" label (relayed, `emit.js`
   allowlist). v1: a feasibility doc and a pure usage-rate tracker over `(tool, used)` events with the spec's
   threshold, tested, no wiring, no call. State whether it folds into `prefetch.py`'s miss tracker.

## 6. Phases and definition of done

Phase one: `string_intern`, `num_compress`, `cf_flatten` (each starts with its boundary check). Phase one-b:
`template_specialize`, `effort_downgrade`. Phase two: `prefetch_elide`. Several may honestly end at a boundary or
feasibility doc. All ship off by default; `shadow` never changes a request.

Each thread: a step-zero doc, code, tests that fail without the change, a mutation check (break the line the assertion
reads, see the named test go red), a doc `docs/infra-savings/2026-12-21-intern-set-<layer>.md` (what, why, what it
touches, the section 2 boundary, each section 5 result, what is unverified), a PR to `dev` (do not merge your own), its
own board row, a Process-deviation row for any lock-step phase skipped, and its worktree removed once contained in
`origin/dev`. Pytest runs through heavy-run with `--local --reason` (remote hosts lack pytest), explicit paths chosen by
blast radius, never the whole suite. Work in your own sparse worktree under
`/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/<task>` (load `lean-worktrees`); never edit the main checkout.
Storage note: the prompt hook names `/Volumes/Harness-Cache/worktrees`, while the rule file and every sibling use
General-Cache; this set follows General-Cache and reports the conflict to the owner. End the last message with `LANE
DONE` only when the PR is open (or the boundary doc is on `origin/dev`), CI is read back, the board row is current and
nothing is unreported; otherwise `LANE OPEN: <what is left>`.
