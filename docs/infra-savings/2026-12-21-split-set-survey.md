# Split-collapse set: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-21 against `origin/dev` `653381e`. Spec (owner text, verbatim):
`docs/infra-savings/2026-12-21-split-set-spec.md`. **observed** means I read it in git or ran the command this session;
**relayed** means a sibling survey or the board says it and I did not re-read it; **inferred** means not checked, so
verify it in your step zero. A grep that matched nothing is written "my grep did not match", never "there is no X".
**Not run:** no test, no layer code and no measurement ran in this thread.

Read first, they apply to you unchanged: `2026-12-21-setnorm-set-lane-rules.md` (how to work: worktree, board gate,
guards, order of work, commits, report; **all of it applies, and this survey does not repeat it**),
`2026-12-20-net-new-layers-survey.md` (sections 1 to 3 and 5), `2026-12-21-layers-c-survey.md` (sections 3 to 7),
`2026-12-21-code-text-set-survey.md` (section 4, point 1: code the model must quote back),
`2026-12-21-dict-expand-set-survey.md` (sections 2 and 5: the sampling and cache-prefix facts, the sign test),
`2026-12-21-list-expand-set-survey.md` (section 2: the earlier spec owns the mechanism). Read them with
`git show origin/dev:<path>`: a new worktree may be cut from a stale local `dev`.

## 1. What the code shows (observed on `origin/dev` as fetched this session, tip `653381e` at the last check)

- `layer_kit.py:43` `LAYERS = ("prefetch", "budget", "delta", "cascade", "hoist", "decompose")`; `:50`
  `LATENCY_BUDGET_MS = 200.0`; `:191` `timed()`; `:271` `append_to_last_user`; `:300` `est_tokens`. Any name outside
  `LAYERS` is `off`, so a new layer is invisible until it is registered, and registering one breaks pinned tests
  (relayed: `test_layer_kit.py`, `test_features.py`, `test_layers_endpoint.py`).
- `more_layers.apply_more` (line 103) acts only when `family == "anthropic"` and the body is a dict (line 108). That
  it isolates each stage's fault, and that no stage rewrites text already in the history, is relayed (dict-expand
  survey, section 1).
- **No sampling parameter, and no typical-p, is read or written in the gateway.** My grep for
  `temperature|top_p|top_k|typical` over `more_layers.py`, `layers.py` and `task_class.py` did not match; the same
  command's `family` alternative matched in `layers.py` and `more_layers.py` (positive control).
- **None of this set's names is anywhere on `origin/dev`.** My `git grep -n -i -E` over `docs` and `cli` for
  `pop_collapse|split_collapse|method_extract|for_else|for-else|prompt_compress|dict-pop|string-split` printed no line
  that names any of them; the same command printed lines for the `typical` alternative (all ordinary prose or a price
  comment, none a sampling parameter), so the query ran. Names are one per layer and equal the module name:
  `split_collapse`, `method_extract`, `typicalp_adapt`, `pop_collapse`, `prompt_compress`, `for_else_simplify`.
- **No sibling layer module has landed.** `git ls-tree --name-only origin/dev cli/assets/gateway/app/` lists the
  shipped seam and libraries (`hoist`, `delta_context`, `output_budget`, `prefetch`, `cascade`, `decompose`,
  `cache_prefix`, `layer_kit`, `layers`, `more_layers`, `task_class`) and none of `partial_eval`, `const_fold`,
  `dead_branch`, `method_collapse`, `dict_update_collapse`, `substring_hoist`, `temp_adapt` or any other module the
  sibling specs name. **There is no landed analyzer to import.** Their specs and worktrees exist; their code does not
  yet (relayed, board).
- `task_class.py` classifies requests; `code_fix` and `code_gen` are correctness-critical and layers leave them alone
  (relayed, layers-c survey).

## 2. What the provider documents say (relayed from the dict-expand survey, section 2; I did not re-read them)

1. **Sampling parameters.** At API version `2026-10-21` a request that sends `temperature`, `top_p` or `top_k`
   returns a 400, even at the default; models that accept only defaults sample as before. `typical_p` is not named in
   what I read. Whether any served non-Anthropic family (Qwen, Kimi, Gemini, Mistral, the OpenAI-compatible route)
   accepts it is `unverified`: the lane for `typicalp_adapt` reads the provider docs and cites them.
2. **Cache prefix.** The cache hashes `tools`, `system`, then `messages`; a change anywhere in `system`, order
   included, misses the cache for `system` and every cached message after it. Cache reads are 98.2% of input tokens
   and 76.3% of input spend (relayed, step-one measurement).
3. **Preserved thinking.** A rewrite of an earlier message after a thinking block was produced invalidates the
   thinking after it (the repo's own `layers.py` header says the same). So a body rewrite must be a pure function of its
   own block and apply the same way on every request from the turn the block first appears.

## 3. Overlap: the spec's "not specified before" does not hold for any of the six (inferred from spec headings and surveys; sibling code unread)

Module names below come from `git grep -o '[a-z_]*\.py module'` over the six latest sibling specs on `origin/dev`
(observed). Every one is a spec, not code.

| Your layer | Closest siblings | Verdict (the dispatcher's reading, inferred) |
|---|---|---|
| 1 `split_collapse` | `method_collapse` (dict-expand 4), `dict_update_collapse` and `set_add_collapse` (dict-update 1 and 4), `partial_eval`, `const_fold`, `fmt_simplify` | A chain of splits on a **constant** string is evaluation: `partial_eval` and `const_fold` own it. On a name the result is unknown at rewrite time, so there is nothing to emit as a literal. The remainder is a chain on a literal receiver whose result literal is shorter than the chain, which is rare (a result literal repeats the whole input). Partial duplicate. |
| 2 `method_extract` | `assert_extract` (dict-expand 2), `except_extract` (setnorm 2), `sig_cache` (array-trunc 2), `substring_hoist`, `boilerplate_extract`, `fragment_cache`, `string_intern` | **One reference-table mechanism, not eight.** Yours is only the class-method-shaped pattern (a `FunctionDef` inside a `ClassDef`, names abstracted). Strict-duplicate risk; likely a boundary doc. Name the one session table you share and build no second. |
| 3 `typicalp_adapt` | `temp_adapt`, `topp_adapt` (multi-line 3), `topk_adapt` (dict-expand 3), `presence_adapt` (setnorm 3), `freq_adapt` (list-expand 3), `presence_anneal` and `complexity_temp` (dict-update 3 and 5) | **The eighth writer of one request-parameter family.** The board already asks who owns sampling parameters and says never two on one request. One classifier (`task_class.py`) and one writer, not eight. Premise contradicted by a relayed primary source (section 2, item 1). |
| 4 `pop_collapse` | `dict_update_collapse`, `set_add_collapse`, `method_collapse`, `dict_norm` (dict-norm 1) | Same family: **a run of mutating calls on one container**. `pop` also returns a value, so a collapse is safe only where the return value is unused. Partial duplicate. |
| 5 `prompt_compress` | `prompt_drop` (list-expand 5), `msg_reorder` (dict-expand 5), `template_select`, `relevance_decay`, `prune`, `context_pack`, `docstring_compress`, shipped `hoist` | Same idea (spend fewer tokens on the system head), same obstacle. The spec itself makes it phase two. |
| 6 `for_else_simplify` | `ternary_flat` (list-expand 6), `dead_branch`, `cf_flatten`, `partial_eval`, `loop_unroll`, `try_simplify` (dict-update 6), `bool_simplify` (multi-line 6) | The constant-condition family. The intern survey says "build no second constant-condition analyzer" (relayed). The remainder is the `For` node with an `orelse`, and see section 5, item 6 for why that is smaller than the spec says. |

**Rule: the earlier spec owns the mechanism** (import-prune survey, section 1). Build only the slice no earlier layer
covers. If nothing is left, your deliverable is a one-page boundary doc with the evidence, your board row and `LANE
DONE`; no code. That is a valid result, not a failure. Before step one and again before your PR run `git fetch origin
dev`, `git grep` your module name and the sibling's on `origin/dev`, and `git -C <worktree> log origin/dev..HEAD --stat`.
Read sibling worktrees only: never edit, commit in or remove one. If a sibling's PR lands first, reuse its function or
close yours with a comment that keeps your evidence. Never copy from an unmerged branch.

## 4. Collision rules (the earlier surveys' rules, restated for your names)

| Place | Rule |
|---|---|
| `layer_kit.LAYERS` | Add your own name in a tiny last commit rebased on `origin/dev`, one name per line; on a conflict keep every name. The registration commit relaxes the pinned tests. Until then take the mode as an argument and test it directly. |
| `apply_more` stages | The fixed order recorded by the list-expand survey (section 3) applies. **Yours:** `split_collapse`, `pop_collapse` and `for_else_simplify` sit right after `partial_eval` and `const_fold`, import their analyzer and never write a second parser; `method_extract` sits with `substring_hoist` and shares its table; `typicalp_adapt` is one request parameter and cannot be a stage for the Anthropic family; `prompt_compress` is a scorer with no stage in v1. Wiring is its own small PR. |
| `features.py` | One `Feature(...)` row each, `wired=False` until something calls it; `proof=` says what is not measured. Owner rule: every net-new token-saving feature gets an admin on/off control. |
| `app.py` handlers, `_forward`, any request-parameter write | Not yours (board hard rule 1; the decide-path owner is `local_10d3b300`). A `git apply` patch plus a cover note under `docs/infra-savings/`. `typicalp_adapt` ends here at best. |
| `tagline.js`, `dashboard.html` | Not edited in v1. Spec section 7 asks for tokens and dollars avoided as distinct categories: log them per layer name (`layer_events` already keeps `tokens_avoided` and `dollars_avoided` apart from routing savings, relayed) and never add them to routing savings. One follow-up after two layers log cleanly. |
| `router.py`, `fingerprints_*`, effort code | Never edit (spec section 8). |
| the full-fidelity marker | Reuse `x-cheaper-literal` if a sibling landed it, else propose it and say so. `_fwd_headers` strips `x-cheaper-*`, so read it from `req_headers` (relayed). |
| the board | Your own row only; commit that file alone with an explicit path. |

## 5. Premise checks for step zero (all inferred until you check them)

**Across 1, 2, 4 and 6: text the model must quote back.** These four rewrite code the model may copy into an edit. A
view that diverges from the file breaks a later exact-match edit, and the retry costs more than the saving. v1 default
scope is user `text` and `system` blocks, never a `tool_result` (where file contents arrive), unless a shadow
measurement shows how often a later `tool_use` input holds text that exists only in the original. **"The original
remains in the local cache" is not a recovery path:** the gateway runs no tool loop and the model cannot ask a proxy for
anything. Say in your doc what it honestly means: an in-memory measurement aid, bounded, never on disk. Use `ast` for
node positions only and apply exact-span replacements on the original text; never `ast.unparse` (relayed, set-
normalization survey). Python only; anything else is a no-op. Never read raw session transcripts to measure a ceiling:
use fixtures, this repo's Python and `git log -p`, and in `shadow` counts and sizes only.

1. **`split_collapse`.** Define in one sentence the exact shape the spec means by "a sequence of split calls on the
   same string" (three `s.split(sep)` calls with different separators? a chained `.split(a)[i].split(b)[j]`?) and show
   it occurs in real code with `ast` over this repo's Python. "Pure" needs a definition: a literal receiver and literal
   separators; a name's value is unknown at rewrite time. **The sign is the question:** a result literal repeats the
   whole input, so it is usually longer than the chain it replaces. Compute `est_tokens` before and after, substitute
   only when shorter, and book a loss as `tokens_spent`, never as 0 avoided. Expect a ceiling near zero and say so.
2. **`method_extract`.** Define "class-method pattern" without a model: the normalised AST of a `FunctionDef` inside a
   `ClassDef` with names abstracted. A "short application of the shared method" needs a definition the model can see in
   the same request (the client may compact the first mention away); compute the break-even `n * (full - call) >
   definition` and count real repeats inside one request on fixtures. Real duplication between classes is usually
   inheritance, not copy-paste. "Session-level" needs a session key: 0 of 94 ledger rows carried `x-session-id`
   (relayed, board), so `shadow` may key on the conversation anchor and `on` needs the header or ends at a doc.
3. **`typicalp_adapt` (phase two).** (a) Read the provider docs and cite them: which served families accept a
   `typical_p` at all, its range and its default. For the `anthropic` family the relayed source says sampling fields
   are rejected, so there is nothing to lower. (b) The gateway has no sampling code (section 1), so any write is a
   handler edit: a patch plus a cover note only. (c) "Default reduction 0.1, never below 0.5" has no starting value
   until a default per family is sourced. (d) "Producing longer or less direct output" is unproven: typical sampling
   bounds the candidate set, not the length. The only observable is output tokens per task class, shadow against `on`,
   with the confound `budget` has. (e) One classifier and one writer for the whole sampling family: read the sibling
   survey rows and say who writes the field. Deliverable: a feasibility doc with a sourced verdict per served family and
   a shadow library that returns "would set p" without writing the field for `anthropic`. "Not possible as specified
   for Claude" is a valid result.
4. **`pop_collapse`.** `d.pop(k)` removes the key **and returns the value**, and raises `KeyError` on a missing key
   with no default. A collapse is sound only where the return value is unused, every key is a literal, and the
   dictionary's contents are known in the same block (a literal assigned just before). Without the literal the result
   is unknowable, and with it this is `partial_eval`. Decide the boundary with `dict_update_collapse`. Compute the
   sign with `est_tokens`; expect a ceiling near zero.
5. **`prompt_compress` (phase two).** The harness authors `system` and `tools`; Cheaper authors a few hundred tokens
   of text (relayed, `template_select` row). A system prompt has no segment delimiters and no "required" marker exists.
   It is the head of the cached prefix, so a per-turn compression keyed on a changing task class re-writes the whole
   cache and invalidates later thinking; it pays only if it is stable across a session. `template_select` measured a
   head 1,000 tokens shorter at most 0.216% of spend and a mid-session switch at [amount omitted] on average (relayed, board
   row 72): that is your ceiling unless you show larger segments. "Tracks relevance across turns" needs per-session
   state: in memory only, bounded. Deliverable: a feasibility doc and a shadow-only library; wire nothing.
6. **`for_else_simplify`.** **A for-else is not a two-way branch.** By the Python language reference (inferred, re-read
   it), `else` runs when the loop ends without `break`, including when the iterable is empty, so for a non-empty
   constant iterable with no `break` the body runs and then the `else` always runs: there is no "untaken branch" to
   remove and dropping the `else:` keyword changes nothing. The spec's mechanism applies only to an empty literal
   iterable (body dead, `else` kept) or to a `break` guarded by a constant condition. Measure how many `For` nodes with
   an `orelse` exist in this repo's Python (`ast`, `git log -p`) and how many of those have a literal iterable; expect
   near zero. Import the constant-condition analyzer from `partial_eval` or `dead_branch` once landed, or end as a
   boundary doc; never write a second one. The 70-token floor is about 245 characters at `est_tokens`.

## 6. Phases, merge policy and definition of done

Spec section 7 puts `split_collapse`, `pop_collapse` and `for_else_simplify` first, then `method_extract` and
`typicalp_adapt`, with `prompt_compress` in phase two. The premise checks move one:

- **Wave 1** (boundary check, then a sign measurement and a shadow library): `split_collapse`, `pop_collapse`,
  `for_else_simplify`; each may end as "fold into the sibling".
- **Wave 1b:** `method_extract` (likely a boundary doc against the one session table).
- **Phase two** (feasibility doc plus a shadow-only library, nothing wired): `prompt_compress`, and `typicalp_adapt`,
  which moves here because the relayed primary source contradicts its mechanism for Claude.

All six start together; the waves decide landing order, not start order. All ship off by default and must not change a
request in `shadow`. Merge policy: open a PR to `dev` (or end at a doc on `origin/dev`), never merge your own, remove your
worktree and branch after it lands. Done is exactly `2026-12-21-setnorm-set-lane-rules.md` items 5 to 7, with the
step-zero doc at `docs/infra-savings/2026-12-21-split-set-<layer>.md` recording what it does, why, what it touches, the
section 3 boundary, the result of each section 5 check and what is unverified.

## 7. Decisions for the owner (none made by the dispatcher)

1. **Sampling fields:** eight specs now want one request-parameter writer (`temp_adapt`, `topp_adapt`, `topk_adapt`,
   `presence_adapt`, `freq_adapt`, `presence_anneal`, `complexity_temp`, `typicalp_adapt`), and the provider doc relayed
   above rejects the fields for current Claude models. Fold them into one thread and one feasibility doc?
2. **Constant evaluation:** `split_collapse`, `pop_collapse` and `for_else_simplify` all need the analyzer that
   `partial_eval` and `const_fold` own, and none has landed. Fold the three into that thread instead of landing three
   parsers?
3. **Prompt-derived text on disk:** v1 keeps everything in memory, and "the original remains in the local cache" has no
   wire form. Say so if you want it on disk (open since the response-cache question).
4. Spec section 7 asks for tokens and dollars avoided in the tagline and dashboard: one follow-up after two layers log
   cleanly. Not started, and not part of v1.

## 8. Lock-step status of this dispatching thread

This thread wrote the spec and this survey and dispatched six sessions; it wrote no product code. Issue-reporter,
backlog-groomer and sprint-planner ran as this survey. Dev-implementer, reviewer, qa-runner, reviewer-qa, uat-releaser
and auditor are **N/A for the dispatcher** (docs and dispatch only) and **required of each sub-thread**.
Sprint-reporter is the board row. Not verified by this thread: any sibling worktree's contents, any provider document,
and any measured ceiling.
