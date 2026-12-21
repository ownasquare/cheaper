# Layer 6, predictive next-tool-result pre-injection (`pre_inject`): step zero

Written 2026-12-21 on `origin/dev`. Spec: `2026-12-21-ast-diff-set-spec.md` section 6. Survey:
`2026-12-21-ast-diff-set-survey.md`. **observed** = read or run in this session; **inferred** = reasoned, not
checked; **unverified** = said plainly rather than guessed.

## 1. Go / no-go

| Question | Answer |
|---|---|
| Inject a fabricated `tool_use` + `tool_result` pair in the gateway | **No-go** (section 4). |
| Inject a predicted result **payload** in the gateway | **No-go**: no source for a result the request does not already hold (section 3). |
| A short **pointer note** in the last user turn, naming a result already in the same request | **Sound in form, conditional in value.** Shadow only. It is `tool_result_reuse` seen from the other side, so the value is the call predictor and the measured ceiling. |
| A shadow-only call predictor, injectability classifier, outcome definitions and break-even maths | **Go.** Wires nothing; ends at the feasibility doc. |

## 2. Insertion point (observed)

- `messages()` calls `more_layers.apply_more(...)` at `app.py:1084`; `session` is
  `request.headers.get("x-session-id") or ""` at `app.py:1034`. `apply_more` is `more_layers.py:103` (stages: hoist,
  delta, budget, prefetch). `pre_inject` is **not a stage**: its only seam would be the `prefetch`-style observer,
  which never changes the body. An `app.py` or `more_layers.py` hunk is not mine (board hard rule 1).
- `layer_kit.LAYERS` is one line at `layer_kit.py:43`; `layer_mode()` returns `off` for an unregistered name.
  Registering `pre_inject` trips five pins, three seen in advance and two only as red runs: `test_features.py:50`
  and `:53` (name in `LAYERS`), `:58` (not-wired set is `{cascade, decompose}`), `test_layer_kit.py:30` and `:31`
  (the tuple and its length), `test_per_request_header_kills_only_the_named_layers` (hard-codes the layers left on)
  and `test_layers_endpoint.py:61` (`len(modes) == 6`). A repo-wide `git grep` for the layer env names finds no
  README or CLI table that lists them (the positive control, `CHEAPER_LAYER_HOIST`, hits only gateway code, tests and
  `docs/infra-savings`); PR #38 (`multi_probe`, the same shape as this layer) also edits the refusal cases in
  `test_features.py` and `test_features_api.py` and the "Not wired" row of
  `docs/feature-toggles/2026-12-21-features-tab.md`, so this branch does too. The registration is one commit
  (`LAYERS`, the `Feature` row, the pin edits) plus the two later pin fixes the runs forced; it conflicts line for
  line with any sibling that registers, and a conflict keeps both names.
- A text note on the last user turn has a precedent, `layer_kit.append_to_last_user` (`layer_kit.py:271`), but
  `output_budget` **refuses** a request with `tools` or a trailing `tool_result` turn. `pre_inject` lives exactly
  there, so nothing shipped has appended to a `tool_result` turn.
- Recording precedent: `layers.py:495` to `499` (`terminate_shadow`): `tokens_avoided=0`, hypotheticals in `detail`,
  `basis="shadow_estimate"`. `metrics.py:744` values only `tokens_avoided > 0` and `layer_summary` sums them, so a
  shadow row must carry 0 there or it reads as a realised saving.

## 3. Where a predicted result could come from (the question that decides it)

| Source | Exists? | Verdict |
|---|---|---|
| The gateway runs the tool | **No.** A grep for `subprocess`, `os.system`, `Popen`, `exec(` over `cli/assets/gateway/app/*.py` returned nothing (positive control: `grep -c "^import\|^from" app.py` = 35). Reading a file the model did not ask for would also bypass the client's permission prompts and send local data to the provider. | closed |
| A gateway-side result cache | **No.** `tool_result_cache.py` is on a branch only: untracked (`?? cli/assets/gateway/app/tool_result_cache.py`) in `layer-tool-result-reuse-6d8d19` when first read, one commit ahead of `origin/dev` when re-read; not on `origin/dev`; it keeps digests and sizes, never a body. | closed |
| The request's own history | **Yes**: a repeated `(tool, input)` with no mutating call between has its result in the same body. | pointer note only; the model already sees the content |
| A harness hook | The CLI installs `SessionStart` and `UserPromptSubmit` hooks that `cat` a policy file (`cli/src/install.js:97` to `106`), no `PreToolUse` hook. Hook output is client-held, so it stays in the next history. | the only sound route for a **payload**; not gateway work; owner decision |

A gateway "pre-injection" can only repeat what the model already has. The saving is an avoided round trip, not the
result's tokens, and only when the model would otherwise have repeated the call.

## 4. Why a fabricated pair is unsound

1. **It vanishes.** The stream is passed through raw (`app.py`, `aiter_raw`), so the client never receives the pair
   and the next request drops it; the model's answer, written against evidence no longer in the history, is
   unsupported. (observed: the pass-through; inferred: a client re-sends only what it holds.)
2. **Client state.** This harness's own tool definitions say "You must Read the file in this conversation before
   editing, or the call will fail" (Edit) (observed in this session's tool list). A payload the client never ran
   leaves that false, so the next `Edit` costs a round trip. Other clients: unverified.
3. **Prefix.** `cache_prefix.py` lines 9 to 12 and 19 to 22: byte-identical-prefix caching, and "rewriting an earlier
   message would" invalidate preserved thinking. A turn inserted before the last user turn is such a rewrite.
4. **Thinking.** A synthetic assistant turn has no thinking block (inferred; `layer_kit.has_thinking` is the stand-
   down). Not needed for the verdict.

## 5. The one sound form, and what it needs

A plain text block appended to the last user turn. Legal: "In the user message containing tool results, the
tool_result blocks must come FIRST in the content array. Any text must come AFTER all tool results"
(platform.claude.com, "Handle tool calls", via `search_docs` 2026-12-21). It stays in the uncached tail only when the
client's last breakpoint is **explicit** and earlier than the note. With a top-level automatic `cache_control`
("applies the cache breakpoint to the last cacheable block", "Prompt caching") the note becomes that block and the
next request pays the write again (inferred). v1 stands down on a body with a top-level `cache_control`, as
`more_layers` does for `context_management`; the break-even function prices the shift.

## 6. Overlap and the one predictor

| Sibling | State read | Decision |
|---|---|---|
| `elide` (`optimistic-dijkstra-62c7af`: step zero `5c7fb01`; shadow library `elision.py` `9674de0`, 513 lines, landed after my first draft) | Step zero read in full; `elision.py` docstring, constants and the scan, pair and `predict` code (lines 1 to 140 and 200 to 430) read, the rest by its `def` list. Key `(tool name, hash of the input)`; allowlist `Read`, `Glob`, `Grep`; "any call not on the allowlist bumps a per-conversation epoch"; never key on the raw `session` (94 of 94 ledger rows empty); a pure function of conversation state; skipping a call and injecting a same-size result saves **no tokens**. | **Agree on that contract; own only the call predictor.** `elide` asks whether a call's result is the same as before; I ask which call comes next. **One part is duplicated until one of us lands:** my `history` class is the same predicate as its candidate rule (`elision.py` `_scan` and `_pair`: allowlisted tool, the same key seen earlier with a non-error result, no non-allowlisted call since, a mixed turn skipped, an error voiding the earlier result), differing only in scope (it keeps per-conversation state across requests under a salted opener hash and also compares result digests; mine is a pure function of one body). Its `predict(key, tool, input)` could answer my class for a predicted call. Only the next-call rules, the outcome definitions and the break-even maths are mine alone. Its pointer is 24 tokens, mine 48. Key, allowlist and epoch agree in meaning, not byte for byte: its `READ_ONLY_ALLOWLIST` (`elision.py`, commit `9674de0`, read 2026-12-21) holds the same three names, but its digests are salted and mine are not, so whichever lands second adapts `make_call` rather than importing it. My saving is an avoided request, not an avoided execution, so its "no tokens saved" does not carry over; the feasibility doc prices mine. |
| `tool_result_reuse` (`layer-tool-result-reuse-6d8d19`) | `tool_result_cache.py`, 563 lines, **uncommitted**: `call_key`, `READ_ONLY_DEFAULT`, `scan_history`. | Not copied (survey rule). Defer: its `call_key` (SHA-256 over tool, canonical input and cwd; `None` when unkeyable) and `READ_ONLY_DEFAULT` (five names, mine has three) differ from mine, so the swap is an adaptation of `make_call`, not an import. It owns the in-history duplicate scan. Re-read 2026-12-21: now committed on its branch (1 ahead). |
| `incremental-tools` | Board row; 0 commits, clean tree. | Different problem (slicing a result). |

Not messaged (rule); the key contract is in the shared notes folder. Queries for `elide`: worktree names and
branches, `git branch -r`, `gh pr list --state all` (no elide PR in the first 60 rows), and a scan of every
worktree's `docs/infra-savings` for `elid|elision|step-zero` (positive control: it also finds the `ast-diff`,
`dead-code`, `relevance-decay` and `validate` step-zero docs). Re-run before the PR (2026-12-21): `git ls-tree` of
`origin/dev` `cli/assets/gateway/app/` matches none of `elid|elision|tool_result_cache|incremental|pre_inject`
(positive control, the same command on `prefetch|layer_kit`: 2 matches); the worktree scan finds `elision.py` on
`optimistic-dijkstra-62c7af` (2 commits ahead), `tool_result_cache.py` on `layer-tool-result-reuse-6d8d19` (1 ahead)
and `incremental_tools.py` in `layer-incremental-tools-add073` (0 ahead); no PR mentions any of them.

## 7. Premise checks

| Premise | Result |
|---|---|
| Gateway cannot run a tool; the client will not hold a gateway-made turn | **Holds**, sections 3 and 4. |
| A text note is the only sound form | **Holds, narrowly**: it carries no new information, only a pointer. |
| "Used" and "false injection" measurable from the next request alone | **False side yes, used side no**: a repeated call is visible in the next history; a saved call is only an absence. Defined with a shadow control group in the feasibility doc. |
| The spec's 10 % rule is enough | **No.** It watches the override rate; a note nobody needed never trips it. A net-cost gate is added. |
| A session key | **Not used.** The ledger holds no session ids (`elide` step zero, 94 of 94 empty); scoring is a pure function of one body. |
| A real repeat or accuracy rate | **Unmeasurable here.** The event store holds no tool name or hash (`elide` step zero, section 5). No transcript was read. Accuracy is on seeded fixtures: a mechanics check, not a traffic figure. |

## 8. Not verified

- That a model heeds a pointer note, and how often it still repeats the call.
- That the harness sends `x-session-id`, and the real tool names (`Read`, `Glob`, `Grep` are inferred).
- The API's behaviour for an inserted assistant turn under thinking.
- Real-traffic predictor accuracy and the real duplicate-call rate.
