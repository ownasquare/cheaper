# Unique layers: survey, collision rules and premise checks

Written by the dispatching thread on 2026-12-21 against `origin/dev` `58970d5`, before the six
sub-threads started. Spec: `docs/infra-savings/2026-12-21-unique-layers-spec.md`. **observed** means
read on that commit; **inferred** means not checked, so verify it in your step zero.

Read first, they apply to you unchanged: `docs/infra-savings/2026-12-20-net-new-layers-survey.md`
(sections 1 to 3 and 5: the seam shape, the shared lines, prefix stability, net accounting, shadow
first, never raise, latency, no prompt text stored, honest results, definition of done) and the two
feasibility docs `2026-12-21-six-layer-feasibility.md` and `2026-12-21-six-more-layers-feasibility.md`.

## 1. What the code shows (observed)

- `messages()` calls `layers.apply_request(...)` then `more_layers.apply_more(body, headers, *, req_headers,
  session, model, record_event, family, env)`, each returning `(body, headers, on_complete)`.
- `layer_kit.py:43` is `LAYERS = ("prefetch", "budget", "delta", "cascade", "hoist", "decompose")` on ONE line.
  `layer_mode()` returns `off` for a name not in it.
- The catalog already carries the long-context tier: `model_prices.json` `longContext: {over, in, out, cacheRead}`
  (haiku-class `over` 100000; peek `models.js:176` shows `over` 272000). `pricing.py:665` reads it.
  Whether the tier reprices the WHOLE request or only the tokens past `over` is not read yet: it decides layer 1.
- Streaming is a raw pass-through: `upstream.aiter_raw()` at `app.py:1430`, `StreamingResponse` at `app.py:1452`.
  A side observer parses `message_delta` (cumulative output tokens) and `content_block_delta`
  (`app.py:1197` to `1370`); it only observes. `layers.py:386` already skips a stream with a `tool_use` block.
- `output_budget.py` exposes `plan_budget`, `apply_budget`, `pre_forward`, `post_usage`; `task_class.classify(body)`
  returns a `TaskClass`. The board says `max_tokens` caps waste billed turns, so the budget layer is hint-based.
- Session id reaches `apply_more` as `session`; how `messages()` derives it is NOT read yet.

## 2. Sibling work already in flight (observed, 0 commits yet)

Ten worktrees under `.claude/worktrees/` on branches `claude/layer-*`, all at `58970d5` or `1d97fc3`:
`rewrite`, `toolsubset`, `prune`, `race`, `patterns`, `quota` (the spec of 2026-12-20) and
`structured-output`, `external-memory`, `incremental-tools`, `template-select` (earlier specs). They write the same
files you will. Before step one, and again before your PR, run `git -C <that worktree> log origin/dev..HEAD --stat`
and read what exists. Overlap map (inferred): layer 1 with `prune`; layer 2 with `structured-output`; layer 3 with
`race` and the shipped terminate sentinel (`layers.py`); layer 4 with `incremental-tools`; layer 5 with `quota` and
the shipped `budget`; layer 6 with `template-select` and `patterns`. Reuse what has landed on `origin/dev`; never
copy from an unmerged branch; record each overlap in your doc.

## 3. Collision rules (same as the other survey, plus these)

| Place | Rule |
|---|---|
| layer names | `resize`, `validate`, `elide`, `allocate`, `constrain`, `cluster`. Add your own in a tiny last commit rebased on `origin/dev`; if `LAYERS` is still on one line, put one name per line in that commit; on a conflict keep both. |
| `more_layers.apply_more` | Only layer 1 (and 5, as a ceiling source) is a request-body stage. Layers 2, 3, 4 act on the response or the tool loop: they are libraries plus a handler seam, never an `apply_more` stage. |
| `features.py` | One `Feature(...)` row each, `wired=False` until called, `proof=` says what is not measured. |
| `app.py`, `_forward` | Not yours (board rule 1). Patch plus cover note under `docs/infra-savings/`. |
| `tagline.js`, `dashboard.html` | Not edited in v1. Your layer logs `tokens_avoided` and `dollars_avoided` as separate fields in `layer_events`; one follow-up renders them. Never add them to routing savings. |
| `router.py`, `fingerprints_*`, effort code | Never edit. |

## 4. Premise checks (all inferred until you check them)

1. **Resize.** The saving may be a cliff, not a slope: if crossing `longContext.over` reprices every input
   token, dropping blocks only pays when it brings the request back under `over`; far below it, a drop saves
   little and moves the cached prefix. Estimate cost with the catalog rates and name the basis. The spec's
   "open decisions" and "keep-set" have no definition in the code: define a conservative one (system, last
   turns, unmatched `tool_use` and `tool_result` pairs, anything the caller marks) and say what it misses.
2. **Constrained decode.** The gateway sees a hosted model's text, not its logits, so "suppress invalid tokens"
   cannot be done locally. What is possible: a grammar-completion detector on the stream (shadow), and request
   fields the provider already offers (`stop_sequences`, prefill where the model allows it; verify against the
   provider docs, do not recall). Write the feasibility result first; "not possible as specified" is acceptable.
3. **Cheap validate.** The judge costs tokens and latency of its own, and the billed output already generated
   stays billed. Produce a cost model with real prices and the expected remaining output first. Never cancel
   while a `tool_use` block is open. The "second signal" is the shipped sentinel in `layers.py`; read it.
4. **Elision.** The gateway cannot stop the harness running a tool, and rewriting the model's `tool_use` would
   corrupt the turn. v1 is shadow measurement at the gateway: fingerprint (tool name, input hash) against the
   result hash that comes back in the next request's `tool_result`, count "would elide" and "asked again". Real
   elision is a harness-side hook (phase two). Read-only tools only, by an explicit allowlist.
5. **Allocator.** Needs a per-session spend source: check what `Metrics` and the ledger give per session, and
   how `session` is derived. The ceiling is advice to the budget layer, not a rewritten `max_tokens`. Below a
   minimum per task class it never goes. A user-set budget comes from an env var or `x-cheaper-*` header.
6. **Cluster reuse.** Rule 6 (no prompt text stored) and the owner's open question on prompts on disk
   (decision log, `docs/infra-savings/2026-12-21-six-layer-feasibility.md` section 8) block a stored template.
   v1: cluster on counts, hashes, `task_class` and tool-call shape only (reuse `learning_store.py` privacy
   design), and report how concentrated real traffic is. Offering a template to a user needs a harness UI:
   phase two, and the owner's privacy sign-off first.

## 5. Phases

Phase one: layers 1 and 3. Phase one-b: layers 4 and 5. Phase two: layers 2 and 6. Every thread starts with a
step-zero doc. A phase-two thread ends at its feasibility doc and a shadow-only library; it does not wire
anything. All six ship off by default and must not change a request in `shadow`. Pytest runs through heavy-run
with `--local --reason` (remote hosts lack pytest). Do not merge your own PR.

## 6. Final status (2026-12-24)

This section records how the dispatch ended. It changes no code; the layers are in the files and commits named
below. All six layers are on `origin/dev`, each one off by default.

| Layer | Name | Landed as | Verdict in its own doc |
| --- | --- | --- | --- |
| 1 | `resize` | PR #49 merged (library), stage `b5242c5b` (PR #53 closed unmerged) | tier is a cliff; real traffic never crossed one; stays off |
| 2 | `constrain` | PR #51 merged; shadow-only, default-off wiring in `a43b9dbd` (not reviewed here) | no-go as specified; session ended on a usage limit that resets 2026-12-27 |
| 3 | `validate` | `3446845d`, no PR; own scrub `86706a7f` | library and shadow measurement shipped; a cancel is no-go on today's evidence |
| 4 | `elide` | library by the 2026-12-21 harvest `9674de07`, no PR | observer only; held row in `layer_catalog.HELD_ROWS`; ceiling not sizable from the ledger |
| 5 | `allocate` | library by the harvest `ed375128`, no PR | advice library; held row; nothing consumes a dollar allowance yet |
| 6 | `cluster` | PR #48 merged | text-free observer; nothing above chance |

**Validation (observed 2026-12-23, `origin/dev` `9d165134`, heavy-run `--local`, explicit paths):** the ten test
files of the six layers gave 363 passed, 0 failed, exit 0 (`test_marginal_resize`, `test_constrained_decode`,
`test_cheap_validate` and its `_cost`, `_judge`, `_metrics`, `_run` siblings, `test_elision`,
`test_budget_allocator`, `test_cluster_reuse`). Other tests that name these layers were not run and CI was not
checked.

**Mutation checks.** Each lane's own: `resize` 38 of 38 and 11 of 11, `validate` 29 of 29, `cluster` 27 of 27.
`elide` has no script of its own, so an ad hoc scratch check (not committed) gave: control 29 passed, five
guardrail mutants caught by named tests (allowlist admits a mutating tool, 5 % cap, strict `>`, latch, minimum
sample), the comment-only edit survived as it must, restore 29 passed. `allocate`'s own
`scripts/mutate_budget_allocator.py` caught 32 of 33: `script-leaks-running-sessions` survived. The cleanup
session added the test that kills it in `6e6e12b5` and reported 33 of 33 caught with a control of 51 passed; I did
not re-run that.

**Hygiene.** The repository is public, so the maintainer's absolute spend figures were removed from the resize and
validate docs, the resize board row and the constrain ledger evidence (`12e80a24`, `ef6425bc`, plus `86706a7f` for
layer 3) and replaced by shares. Old commits still hold the earlier text; purging history is the owner's call
(plan in the layer-3 notes, `validate-history-purge-plan.md`). Other docs and board rows outside these six layers
still carry total-spend figures; I did not sweep them.

**Board.** The dispatcher row landed in `7d755854`; the board holds one row for it.

**Open, none blocking:**

- `elide` and `allocate` have step-zero docs but no layer doc and no seam patch.
- The `validate` seam patch (`docs/infra-savings/2026-12-23-validate-seam.patch`) is not applied; it touches the
  decide path, whose owner is `local_10d3b300`.
- Owner decisions: may `cluster` store prompt-derived strings on disk (default: none); may a `validate` judge call
  ride on the caller's credentials; who runs the billing probe for `validate`; apply the `validate` seam patch;
  purge git history of the earlier spend figures.
- Not verified: CI on these layers, any real traffic through a wired layer, and the `constrain` wiring.
