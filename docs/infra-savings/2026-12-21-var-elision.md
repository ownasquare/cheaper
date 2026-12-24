# Layer: unchanged-block elision (`var_elision`)

Date: 2026-12-21. Spec: `2026-12-21-code-text-set-spec.md` section 3. Survey: `2026-12-21-code-text-set-survey.md`
section 4 items 2 and 5. Phase one-b. Status: **step zero, written before any code.** The library, tests and results
are appended below as they land. Default off; nothing in `app.py` or `more_layers.py` calls it.

Labels: **observed** = read on `origin/dev` (files named). **inferred** = follows from observed facts, no control run.
**unverified** = not checked. A grep that matched nothing is written "my grep did not match".

## 1. What a "variable" is on the wire

The spec says "track the state of variables mentioned in the session". The gateway does not see program state.

- **Observed:** `messages()` receives an Anthropic Messages body (`system`, `tools`, `messages[]` of `text`, `tool_use`,
  `tool_result`, `thinking` blocks). The session id is the `x-session-id` header, or `""` (`app.py:1034`). My grep over
  `cli/assets/gateway/app/*.py` for a variable table or a hash reference did not match.
- **Observed:** no provider accepts a reference to an earlier block, so "send a hash" cannot work (`cache_prefix.py`
  module docstring; `2026-12-21-six-layer-feasibility.md` section 4).
- **Consequence:** the only sound reference is a pointer **to an earlier block that is still in the same request**, which
  the model can read because it is in its context. The spec's "full state stays in the local cache" does not help: the
  model cannot fetch from our cache.

**Definition used by this layer.** A **state block** is one `tool_result` block, in a user message, that

1. has a text payload (a `str`, or a list of plain `text` blocks), no `is_error`, no `cache_control`, no image;
2. has at least `MIN_BLOCK_TOKENS = 200` estimated tokens (`layer_kit.est_tokens`, chars/3.5, a size gate only);
3. classifies as `json` (the payload parses as a JSON object or array) or `listing` (at least 5 non-empty lines and at
   least 70 % of them look like `name = value`, `name: value` or `export NAME=value`).

Its **identity** is its exact text. A BLAKE2b-128 digest is only the index; equality is `==` on the two strings, both of
which are in the request. It is **unchanged** when an earlier block in the same request has identical text and
**changed** for any other difference, even one character: a partly changed listing is sent in full (diffing a block is
`ast_diff` and `diff_context` ground, not this layer). Its **name** is the tool call that produced it (tool name plus a
digest of the call's input, read from the `tool_use` with the matching id). The name feeds the volatile list and the
"asked again" count and never the equality test.

A third kind, `other` (prose, code, logs), is **counted in shadow and never elided by default**: identical `tool_use`
plus identical `tool_result` in history is the `tool-result-reuse` layer's ground (section 5). The shadow counters give
the owner the split, so widening `kinds` is decided on numbers.

Never candidates: assistant text, user-typed text, `system`, `tools`, thinking blocks, images, error results, a block
carrying the client's own `cache_control`, a block containing the literal `cheaper:volatile`.

## 2. What `delta_context.py` already covers, and the boundary

- **Observed (`delta_context.py`, `cache_prefix.py`):** delta places ONE `cache_control` breakpoint at the end of the run
  of leading blocks identical to the previous call. Wire bytes are not reduced. Its digests include the segment's
  position (`_digest(len(digs), ...)`), so identical text at two positions never compares equal. It also stands down
  when the client set its own breakpoints.
- **So delta covers** the same block at the SAME position on the next call: the re-sent prefix, already the 0.1x
  cache-read rate when the prefix is cached.
- **Delta cannot see, by construction,** a block identical to an earlier block that sits at a NEW position, in the tail
  of this request. That copy is part of no cached prefix. It is billed fresh or at the cache-write rate (1.25x for the
  5-minute write; `model_prices.json`) on the call that introduces it, then re-read at 0.1x on every later call until
  the session ends or the cache expires.
- **Boundary in one line:** delta = same content, same position, across calls. `var_elision` = same content, different
  position, inside one request.
- **Per duplicate block of s tokens replaced by a marker of m tokens** (reasoned from the multipliers, not measured):
  the first call saves 1.25 (s - m) at the write rate and each later cached call saves 0.1 (s - m). Over T later calls
  that is (1.25 + 0.1 T)(s - m).

## 3. Why "elide only the newest copy" needs a replay rule

The harness re-sends its ORIGINAL history on every call; it never sees what the gateway sent. If call N elides the newest
block and call N+1 sends the original again, the cache entry written at N (the elided form) does not match, so the block
is written again at 1.25x. Over N and N+1 that saves 1.25 (s - m) and loses 1.15 s, which is 0.1 s - 1.25 m: about zero
or negative. Elision is only worth anything if it is **replayed byte-identically on every later call** (survey section 3,
rule 1).

- The decision for a block depends only on the blocks before it and on a per-session **watermark** `W`. It is a pure
  function of that prefix, so replaying it needs no stored decision.
- `W` is the index of the newest message on the first call the layer sees in a session (`n - 1`). Messages before `W` are
  never rewritten: the provider already has them in full. Messages at or after `W` get their decision when they first
  appear and keep it. This is the layer's reading of "never touch an earlier turn": **no position the provider has
  already seen changes**; a position elided on call N is elided identically on call N+1.
- The first copy of a block is never elided. A copy is elided only when an earlier FULL copy is in the body, and the
  marker names the nearest earlier full copy by its `tool_use_id`. An elided copy is never a reference.
- Re-reference rule: after `MAX_ELISIONS_PER_REF = 3` elisions against one reference, or when the reference is more
  than `MAX_REF_GAP = 40` messages back, the next copy is sent in full and becomes the new reference. This bounds how
  far back the model must look and gives a re-ask loop (section 4) a way out. Both are functions of positions only.
- Session memory (in memory, 500 sessions, LRU, lost on restart, never on disk): the watermark, the previous message
  count, a digest of the previous last message (to tell an extension from a compaction), and the producing-call digests
  of the blocks elided last call (for the re-ask count). No prompt text is kept.
- When the history is not an extension of the previous call (compaction, an edit by an earlier stage) a new epoch
  starts: `W = n - 1` again, and a counter notes it.

**Known cost:** a gateway restart, an LRU eviction, or switching the layer off mid-session sends the original blocks again
once, so the cached prefix is re-written once from the first elided position.

## 4. Gates, hazards, and what is not verified

| Gate (skip reason) | Why |
|---|---|
| `provider`, `shape`, `no_session` | Only an Anthropic Messages body with a session id is analysed. |
| `context_management` on the body | Server-side clearing can remove the earlier block a marker points at. `more_layers` stands down for the cache layers on the same signal. |
| thinking requested or present in history, **while the session has not applied yet** | See the thinking hazard below. Once the layer has applied in a session it keeps replaying. |
| `x-cheaper-volatile: all`, a tool name in it, or `cheaper:volatile` in the text | The spec's volatile marker. A volatile block is neither elided nor a reference. A tool name that cannot be resolved (no matching `tool_use`) fails closed: the block is skipped. |
| `is_error`, `cache_control`, non-text content | Never elided. |
| under 200 estimated tokens, or a kind outside `kinds` (default `json,listing`) | Marker overhead; scope. |

- **Thinking hazard (unverified).** The provider rejects, or bills invalid thinking for, a request whose earlier messages
  changed after a thinking block was produced (feasibility doc, preserved-thinking prefix check). A thinking block
  generated against an elided prefix is only valid if the same elision is replayed. So the layer never starts in a
  session that requests or holds thinking, and once started it keeps replaying. Whether switching it off can 400 a
  session that gained thinking after elision began is not verified.
- **Re-ask loop (inferred).** A model that cannot use the marker may re-run the tool that produced the block, get the
  same output and get the marker again. The re-reference cap bounds that to three markers per reference. The layer counts,
  per session, how often the next call repeats the producing call of a block it elided (`on`) or would have elided
  (`shadow`). In `shadow` that is the model's natural repeat rate: an upper bound on re-asks, since it saw the full text.
- **Model fidelity (unverified).** Nobody has measured whether the model reads "unchanged, identical to tool call X above"
  as well as the full text. A wrong reading costs a retry, which can cost more than it saved. `on` stays off until shadow
  numbers exist and the owner decides.
- **Stage order (decision for the wiring PR).** The survey puts this stage before `toolsubset`, `prune`, `branch_prune`.
  A later stage that drops the message holding a reference leaves a marker pointing at nothing. Recommended: run this
  stage AFTER `prune` and `branch_prune`, before `substring_hoist` and hoist. The library only references a block present
  in the body it is given and cannot know what a later stage removes.

## 5. Overlaps settled

Inferred from the board rows and earlier surveys. My `ls` of `cli/assets/gateway/app/` at `541459a` shows no
`incremental_tools.py`, `tool_result_cache.py`, `elide`, `substring_hoist` or `ast_diff` module, and sibling branches
were not copied, per the survey.

| Layer | What it does (per its board row or spec) | Boundary |
|---|---|---|
| `delta_context.py` (landed) | one breakpoint on the stable prefix | section 2 |
| `tool-result-reuse` (`tool_result_cache.py`) | identical `tool_use` input plus identical `tool_result` body inside one request's history | Theirs keys on the call and the body, any kind of block. Mine keys on the body alone, state blocks only. If both land they act on the same block; who owns `other` blocks is the owner's call. v1 here never touches `other`. |
| `incremental-tools` | changes what a tool returns (manifest and slice); the loop needs a harness tool (phase two) | No shared code: that layer changes what a tool returns, this one changes what is re-sent. |
| `elide` (predictive tool elision, shadow) | counts repeated read-only calls | It measures the call; this measures the repeated result. Same repeat, two counters. |
| `substring_hoist` | pulls repeated substrings of session text into a table | Sub-block, and the model must resolve a table. Here: whole-block pointers to a live earlier block. |
| `ast_diff`, `diff_context` | send a changed block as a diff | A changed block is sent in full here; they own the partly changed case. |
| `prune`, `branch_prune` | drop messages | Stage order, section 4. |

## 6. The ceiling is not measured

- The event store holds counts only (the `tool-result-reuse` board row says the same; I did not re-read `emit.js`).
  I did not scan raw transcripts: no sanitizer that hashes tool-result bodies and emits only counts is authorised
  (step-one doc section 7).
- **Not known:** the share of tool-result tokens that are exact repeats, by kind. Let d be the share of tail tokens
  (fresh plus cache-write) that are exact repeats of an earlier state block. The write-rate saving is about d of that
  tail, and the cache-read saving follows at 0.1 per later call. Everything here is a formula, not a result.
- `shadow` reports it: per request `candidates`, `would_elide` and net tokens by kind; the same numbers split by the gate
  that blocked them (so the thinking gate's cost is visible); and `post_usage` records the provider's `input_tokens`,
  `cache_create_*` and `cache_read` for the same request, so d is would-elide net tokens over fresh plus cache-write.
- **Proposed rule for the owner (not a result):** if, over at least 30 sessions, the share is under 1 % of fresh plus
  cache-write input tokens, the layer stays a shadow library and `features.py` keeps `wired=False`.

## 7. Build order

1. This doc, committed first.
2. `app/var_elision.py`: a pure library with scan, plan, apply, session memory, counters, `pre_forward`, `post_usage`.
3. Tests that fail without the change, a mutation check, a latency test.
4. A tiny last commit: the name in `layer_kit.LAYERS` and one `features.py` row (`wired=False`).
5. The `apply_more` stage is its own small PR, after this one lands and the stage order is decided.

Results, files touched, proof, and what is still unverified are appended below as each step lands.

## 8. What landed

| File | What it is |
|---|---|
| `cli/assets/gateway/app/var_elision.py` | The library: `scan` (the pure decision), `plan_request`, `apply_plan`, per-session memory, `pre_forward`, `post_usage`, `snapshot`. About 490 lines. Called by nothing. |
| `cli/assets/gateway/tests/var_elision_cases.py` | 31 behavioural cases, each taking the module under test, shared by the two test files. |
| `cli/assets/gateway/tests/test_var_elision.py` | The cases against the real module, a latency test on a 1.8 MB history, the registration test, an off-costs-nothing test. |
| `cli/assets/gateway/tests/test_var_elision_mutation.py` | 23 mutants of the source, each breaking one protection; a control and an identity mutant that must stay green. |
| `cli/assets/gateway/app/layer_kit.py`, `app/features.py` | One name on its own line in `LAYERS`; one `Feature` row, `wired=False`. |

Not touched: `app.py`, `more_layers.py`, `router.py`, `fingerprints_*`, effort code, the tagline, the dashboard.

## 9. The interface the wiring PR needs

- `pre_forward(body, *, provider, headers, session, sink, env) -> (body, ctx | None)`, the same shape as
  `output_budget.pre_forward`; `post_usage(ctx, usage, *, sink)`; `snapshot()` (the counters plus `ask_again_rate` and
  `would_elide_share_of_tail`).
- Stage position: after `prune` and `branch_prune`, before `substring_hoist` and hoist (section 4). `apply_more` would pass
  `session` from `x-session-id`; with no session the layer stands down (`no_session`), so how many requests carry one is
  itself a number the counters give (`skip.no_session`).
- Events: an `apply` event carries `est_tokens_avoided` (first-time elisions only, net of the marker) with
  `est_basis = "chars_div_3.5_net_of_marker"`, valued as fresh input (`token_class = "in_tok"`), which under-credits a
  block that would have been cache-read later. A `shadow` event carries counts in `detail` and no saving. A replay is
  counted (`replayed`) and never credited again.
- `more_layers._Sink` writes a ledger row only for `delta` and `hoist` today. Recording `var_elision` rows is one more
  entry there, plus `snapshot()` on `GET /api/v1/layers`. That is the wiring PR's job and is not done here.

## 10. Proof

- **Pytest of record:** not obtained when this section was first committed. `heavy-run --local` was queued behind about
  30 other local runs at memory pressure 2, and the remote host has no pytest. The result of the queued run, or of the
  PR's CI run, is appended at the end of this section as "Pytest result". Nothing below is a pytest result.
- **Hand loop (a debugging aid, not the proof of record):** the 31 cases run one by one against the real module,
  31 of 31 pass; the 23 mutants plus the control and the identity mutant, 23 of 23 killed, the control and identity clean.
  The first run found a real hole, not a flake: the volatile-marker case used text that failed JSON parsing, so the kind
  gate stopped it and the mutant that ignores `cheaper:volatile` survived. The case now keeps the block valid JSON and
  has a control with the marker removed (commit `b96bbb8`).
- **Latency (observed, `pre_forward` in `on`, extension calls, 21 calls per row, this Mac):**

  | History | Median | p95 | Max | Elisions in the last call |
  |---|---|---|---|---|
  | 30 steps, 0.12 MB | 0.2 ms | 1.1 ms | 2.0 ms | 4 |
  | 60 steps, 0.50 MB | 0.8 ms | 2.1 ms | 2.3 ms | 4 |
  | 120 steps, 1.88 MB | 4.1 ms | 6.1 ms | 6.5 ms | 4 |
  | 120 steps, 1.87 MB, no repeats | 2.6 ms | 4.0 ms | 4.3 ms | 0 |

  Against the 200 ms budget (`layer_kit.LATENCY_BUDGET_MS`). The scan also carries its own 150 ms deadline (`DEADLINE_MS`):
  past it the request goes through unchanged and `skip:deadline` is counted. The pytest latency test asserts
  p95 under 200 ms on a 1.8 MB history.
- **Prefix stability (observed, a test of the layer's own output):** for 8 growing histories of one repeated block the output
  of call k is a byte prefix of the output of call k+1, and the pattern is full, elided, elided, elided, full, elided,
  elided, elided. This proves the layer replays itself. That the provider's cache then HITS on the replayed bytes is
  reasoned from the prompt-caching docs (a byte-identical prefix) and was not run against a provider.
- **Blast radius run through heavy-run:** the two new files plus `test_features`, `test_features_api`, `test_layer_kit`,
  `test_layers_endpoint` (they read the registry and `LAYERS`), `test_more_layers`, `test_more_layers_order` (the consumer
  of the layer modules), `test_delta_context` and `test_output_budget` (the nearest siblings). Result in the first line of
  this section.

## 11. Not verified

1. **The ceiling.** The share of tail tokens that are exact repeats of an earlier JSON or listing block is unmeasured
   (section 6). Without it the layer may be worth nothing; the shadow counters are how it gets measured.
2. **That the model reads the pointer as well as the text.** No model was asked. A wrong reading is a retry.
3. **Thinking.** The rule that the layer never starts in a request that asks for or holds thinking comes from the
   provider's prefix-check page, not from a request that was sent. Models that think without a `thinking` parameter, and
   a switch-off in a session that gained thinking after the layer started, are untested against a provider.
4. **That the provider's cache hits on the replayed bytes.** Reasoned, and tested only as byte-stability of our own output.
5. **How many requests carry `x-session-id`.** Without one the layer stands down; `skip.no_session` counts it.
6. **Forked lineages and concurrent calls.** Two calls that share a first message but not a history start a new epoch
   (`new_epoch` counts them); what real harnesses do here was not observed.
7. **The cost of a restart.** In-memory state is lost on restart or after 500 sessions; the next call re-sends the
   original blocks once (section 3). The size of that cost on real sessions is unmeasured.
8. **`kinds` beyond `json,listing`.** `other` is counted and never elided; whether it belongs to this layer or to
   `tool-result-reuse` is the owner's decision.

## 12. Decision for the owner

Recommended: keep `var_elision` a shadow library with `wired=False`. The ceiling is unknown, the thinking gate may
close most of Claude Code traffic (the counter `blocked.thinking.would_elide_net_tokens` would say how much), and
every further step costs a cache-prefix risk. If the owner wants the number, the next step is a small wiring PR: one
shadow-only stage in `apply_more` after `prune`, plus the ledger row and `snapshot()` on `/api/v1/layers`; run it for
at least 30 sessions and apply the rule in section 6. `on` is a separate decision after that, with the thinking
probe and a model-reads-the-pointer check first.
