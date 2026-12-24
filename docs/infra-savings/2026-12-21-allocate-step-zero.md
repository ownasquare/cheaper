# Layer 5 `allocate`: step zero (session token-budget allocator)

Date: 2026-12-21. Branch `claude/sad-elion-5dcf8b`, cut from `origin/dev` `b128b26`. Spec:
`2026-12-21-unique-layers-spec.md` section 5. Survey: `2026-12-21-unique-layers-survey.md`. This is
the step-zero record the brief asks for: **observed** means I ran or read it on that commit,
**inferred** means I did not check it. Each spec premise that fails is named in section 3.

## 1. The five questions, answered

**(a) How `messages()` derives the session, and what per-session spend the ledger can give.**

- Observed: `app.py:1034` is `session = request.headers.get("x-session-id") or ""`, and `app.py:1507`
  is the same line in `chat_completions`. The comment above it says `x-cheaper-session` was retired and
  must not be re-added. That string goes to `layers.apply_request` and `more_layers.apply_more` as
  `session=`.
- Observed: nothing in this repo sends that header. `grep -rIn -i "x-session-id" cli` finds 7 lines in
  4 files, `app.py` and three gateway tests, and none under `cli/src`. Positive control, same command
  and root: `x-router-bypass` finds 11. Which header Claude Code or another harness really sends is
  outside this repo and **not verified**.
- Observed on the real ledger (`~/.cheaper/metrics.db`, read-only): **94 rows, 94 with `session = ''`**
  (`count(distinct session)` is 1). 90 are `testclient`, 2 `cursor (openai)`, 1 `claude-cli`, 1
  `claude-cli subagent`; `usage_source` is NULL and status 200 on all. The gateway ledger on this
  machine holds no real per-session spend. The board's row for the step-one thread already says the
  ledger holds 94 rows; this adds that none of them has a session.
- Observed: `Metrics.logs(session=...)` and `summary(session=...)` do filter `WHERE session = ?`
  (`metrics.py:947`), and price only rows that pass `row_is_priceable` (not `usage_source ==
  'estimate'`, not a non-2xx status; status 0 or NULL is unknown, priced, and counted separately).
  Both walk SQLite, and `summary` caps at 5,000 rows, so neither belongs on a 200 ms request path.
  The allocator therefore keeps its own in-memory per-session sums, updated from `on_complete(usage)`
  with `pricing.cost_of_model` under the same exclusions, and counts the rows it cannot price
  (`SessionState.unpriced`) instead of guessing.
- Consequence, observed from the code: with `session == ""` the layer stands down (`no_session`), the
  same rule `cache_prefix` already applies. An empty id would pool every chat into one budget.

**(b) The output-budget layer, and why the ceiling is advice.**

- Observed (`output_budget.py`, `2026-12-21-more-layers-budget.md`): `plan_budget` appends one brevity
  sentence to the last user turn and never writes `max_tokens`. It stands down for a non-Anthropic
  provider, any request with `tools`, a `tool_result` turn, a critical class (`code_fix`, `code_gen`),
  a class outside `hint_classes` (default `summarize`, `explain`, `review`), a request already hinted,
  and a client `max_tokens` at or below the target. The board's finding is that `max_tokens` caps waste
  billed turns, so the shipped layer is hint-based.
- Observed: `pre_forward(body, *, ..., budgets=None, hint_classes=None)` already accepts a per-class
  target map. So the allocator's ceiling reaches the request through `budgets_with_ceiling`, which
  lowers one class target and can never raise it, and **`output_budget.py` needs no edit**.
- The effect path, written out: a session id is present, a budget is set (user or derived), at least 3
  turns have been seen, the class is hinted, the request has no `tools`, and the ceiling is below the
  class target. Section 3 says how often real traffic satisfies that.

**(c) Which "pruning layers" exist today.** Observed: none. `git ls-tree -r --name-only origin/dev --
cli/assets/gateway/app` lists no file with `prun`, `resize` or `elid` in its name, and `grep -il
"prune\|pruning"` over `app/*.py` is empty. What shrinks input today: `layers.py` trim (a provider-side
`context_management` edit with no size parameter) and the cache layers, which move breakpoints and do
not change size. So nothing can consume a dollar allowance yet. The interface is `Ceiling.allowance_usd`
(dollars per remaining turn) and `Ceiling.remaining_turns`; a pruning layer converts dollars to input
tokens with its own price. A sibling worktree (`layer-prune-97cba8`) holds one untracked measurement
script and no commits, and I did not read it.

**(d) Where a budget comes from, and how to turn it off.** Observed: `_fwd_headers` is an ALLOWLIST
(`app.py:479-509`; `authorization`, `x-api-key`, `content-type`, `accept`, `user-agent`, and the
`anthropic-`, `openai-`, `x-stainless-` prefixes). Every `x-cheaper-*` header and `x-session-id` are
deliberately absent, so a per-request value must be read from `req_headers`, as `output_budget` does. The layer reads `x-cheaper-session-budget: <usd>|off` first,
then `CHEAPER_SESSION_BUDGET_USD=<usd>|off`; `off` (also `0`, `none`, `false`) disables it; an
unparseable or out-of-range value is ignored and the next source tried. With neither set there is a
derived default, the p90 of the previous sessions' total spend, which needs five finished sessions and
lives in this process only. Every other layer's kill switch (`CHEAPER_LAYER_ALLOCATE`,
`CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off`) applies unchanged.

**(e) How session spend is distributed on the real traffic.** Section 4.

## 2. Overlap check (observed 2026-12-21, before and after writing code)

| Worktree | State | Overlap with `allocate` |
|---|---|---|
| `layer-quota-d2d98f` | 1 commit (a feasibility doc), uncommitted `quota_scheduler.py` | None in mechanism: headroom from upstream rate-limit headers, no per-session spend. Its doc, section 7, quotes output at 10.5% of priced spend. |
| `layer-prune`, `-rewrite`, `-race`, `-toolsubset`, `-patterns`, `-packing`, `-template-select`, `-external-memory`, `-incremental-tools`, `-tool-result-reuse` | 0 to 1 commits, mostly uncommitted | None read. A pruning layer would be the consumer of `allowance_usd`; none has landed. |
| layer 1 `resize` (separate session) | not seen | The spec's threshold "tightens as the session's cumulative spend rises", which is the state `SessionState.spent_usd` already holds. I did not message that session (routine cross-session messages are off). If it lands after this, it can read `BOOK` rather than keep a second sum. Not verified that it will. |
| `layers-c` set, `short_answer` | docs only | Adjacent to the shipped budget layer, not to this one. |

## 3. Spec premises that fail, each with its evidence

1. **"Track remaining session budget" assumes a session id.** The gateway has none in practice (section
   1a: 94 of 94 ledger rows empty; nothing in `cli/` sends the header). Until a real key exists the
   layer stands down on every request. This is the finding that decides everything else.
2. **"User-set budget" has no existing surface.** No config key, flag or header carries one. This
   layer introduces `x-cheaper-session-budget` and `CHEAPER_SESSION_BUDGET_USD`; both are new and
   need the owner's nod if a different name is wanted.
3. **"Passed to the output-budget and pruning layers."** The output-budget layer stands down on every
   request that carries `tools`, which is every agent turn; and no pruning layer exists (1c). The one
   consumer cannot act on agent traffic.
4. **"Never below the task class's minimum viable size" has no number.** `task_class.py` names classes
   and holds no sizes. The floor is `ceil(0.61 x T)` of the budget layer's own class target T, where
   0.61 is 1 minus the 39% output cut the provider measured. A floor equal to T would let the ceiling
   change nothing; this one leaves the band `[0.61 T, T]`, which is the whole of what the layer can add.
5. **"A per-turn token ceiling" cannot hold a session to a dollar budget.** Output is a minority of a
   turn's cost: 9.8% of priced spend on the real store (step-one doc), cache reads and writes the rest.
   In that regime the arithmetic returns the floor (`input_dominates`), which is correct and useless.
6. **"Log tokens avoided and dollars avoided."** No counterfactual exists for a length hint, and
   `Metrics.record_layer_event` values avoided tokens only as `cache_read` or `in_tok`, never output.
   The layer therefore claims no saving and writes no ledger row; it logs allocations as events and
   counters. A future saving claim needs an `out_tok` token class in `metrics.py` first, or the
   dollars would be priced at the wrong rate.

<<MEASURED>>

## Update: the overlap test that kills `script-leaks-running-sessions`

The derived default must use only sessions that had ended before a session started. `test_allocate_session_spend.py` now includes a session that starts at the last call of a running session and expects no default (the mutant that orders by first call gives one). `scripts/mutate_budget_allocator.py`: 33 of 33 caught, control 51 passed (heavy-run `--local`). No source changed.
