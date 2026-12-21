# Layer 6, `context_pack`: step-zero check, feasibility and the shadow scorer

Import-prune set, phase two. Spec section 6 of `2026-12-21-import-prune-set-spec.md`; survey in
`2026-12-21-import-prune-set-survey.md`. Written 2026-12-21 against `origin/dev` `07c98a8`.

Evidence labels: **observed** = I ran it or read it in this session; **relayed** = a sibling doc or the board says it and I
did not re-derive it; **inferred** = reasoning, not checked. No session transcript was read: every number about live
traffic is relayed from `2026-12-21-step-one-traffic-measurement.md`.

## 1. Result

1. **No sibling has a scorer in code.** `prune`, `relevance_decay`, `branch_prune` and `packing` have specs (the first three)
   or a board row (the fourth) and nothing committed. So this lane builds the scorer, as the dispatcher asked, and states below
   which functions the siblings should import instead of writing their own.
2. **The spec's "pack" cannot be done as written at the gateway.** The gateway sees a finished `messages` array. It cannot
   reorder it (a reordered array breaks `tool_use`/`tool_result` order and the cached prefix) and it cannot summarize (no model
   runs locally). The one operation that is safe in structure is the one the provider's own `clear_tool_uses` edit performs:
   replace the `content` of a `tool_result` block with a short marker and leave every message, id and role in place.
   The unit v1 scores is therefore a **tool exchange** (one `tool_use` plus its `tool_result`), and nothing else.
3. **Every drop moves the cached prefix, and on current models it also breaks thinking.** Net saving needs a number of
   later calls that grows with the tail behind the drop (section 5.3): about 11.5, 24 or 49 times tail over removed tokens,
   depending on the model's read price. A request whose messages carry thinking blocks can only be touched after its last
   thinking block (section 3, premise 2).
4. **v1 is a pure library, off by default, wired to nothing.** `cli/assets/gateway/app/context_pack.py` scores exchanges,
   protects what must never go, and reports shadow numbers: "would have removed N tokens, net of the cache write it would
   cause". It has no `apply`. A `preview_body` function exists only so the tests can prove that the structure survives; no
   gateway path calls it.
5. **Recommendation (the owner's call, section 8):** do not build an `on` mode for tool results. The shipped trim already
   asks the provider to do the same replacement without any prefix-check or thinking cost. The useful follow-up is to
   feed this scorer's *protected set* to trim's `exclude_tools`, and to use the shadow numbers to decide whether a
   gateway-side drop could ever beat provider-native clearing.

## 2. Step zero: what exists on `origin/dev` and in sibling worktrees

Commands run (all read-only): `git fetch origin dev`; `git grep -n -i -E 'context_pack|relevance_decay|branch_prune|packing'`
on `origin/dev`; `git -C <worktree> log origin/dev..HEAD --stat`, `git -C <worktree> status --porcelain` and
`git -C <worktree> rev-list --count HEAD..origin/dev` for each sibling worktree.

| Sibling | Spec | Worktree (at the time) | Commits ahead / behind `origin/dev` | In it | Verdict for this lane |
|---|---|---|---|---|---|
| `prune` (importance-weighted history pruning) | `2026-12-20-net-new-layers-spec.md` section 3 | `layer-prune-97cba8` | 0 ahead, 20 behind | one untracked file, `scripts/prune_ceiling.py` (398 lines, 2026-12-20 22:24): a read-only ledger ceiling that models a cold-cache prune. It cites `docs/infra-savings/2026-12-20-importance-prune-feasibility.md`, which is on neither `origin/dev` nor that worktree's tracked files (observed: not found) | **No scorer exists.** Its spec scores turns by lexical overlap with the current request, open tasks or errors, and explicit user markers. That is the same primitive as this layer's "reference" input (section 4.2). It keeps ownership of the act: dropping or digesting turns, the keep-set, and the cold-cache gate |
| AST set `relevance_decay` | `2026-12-21-ast-diff-set-spec.md` section 2 | `layer-relevance-decay-5808ef` | 0 ahead, 14 behind, clean | nothing | **No code.** Its spec says "advisory to the existing pruning layers" and its survey says "a scorer only; it must not drop or edit". Decay of an importance score by turns since last reference is the `recency` input here |
| layers-c `branch_prune` | `2026-12-21-layers-c-spec.md` section 4 | `layers-c-branch-prune-a02f4d`, also `wt/branch-prune` | 0 ahead (291 and 0 behind), clean | nothing | **No code.** It detects abandoned runs of turns; it is defined over a linear array by the survey ("a run of turns whose tool results are never referenced later"), which is this layer's `reference` input applied to a run |
| `packing` (provider-specific prompt packing, second wave) | board row 75 | `layer-packing-a44a1e` | 0 ahead, 4 behind, clean | nothing | **Different mechanism, same word.** Its row says the provider order is fixed (tools, system, messages) and that only `cache_control` placement, count and TTL are free. It lays out fixed blocks per provider; it never ranks or drops. Name collision only |
| shipped trim (`layers.py`) | `2026-12-21-six-layer-feasibility.md` 4.5 | on `origin/dev` | n/a | `plan_trim`, `apply_trim`: adds a `clear_tool_uses` edit (trigger 100,000 input tokens, keep 3, `clear_at_least` 20,000) | **Covers the act for tool results**, on the provider side, with no prefix-check cost. This layer cannot beat it on structure; it can only inform it (section 8) |
| dead-branch set `preflight_budget` | `2026-12-21-dead-branch-set-survey.md` row 5 | none yet | n/a | spec only | A size gate that fires when a request would not fit and "never ranks turns". It may call this layer's `plan` for the ranking when it needs one. It found no context window in the catalog; so did I (observed: no match for `context.?window` in `model_prices.json`, `pricing.py` or `app.py`; positive control `cacheRead` matched 108 times in the same file). Window size is therefore an **argument** here, not a lookup |

Nothing on `origin/dev` contains `context_pack` outside docs (observed). The survey's rule applies: the earlier spec owns a
mechanism. `prune` owns dropping and digesting; this lane owns the **scorer's inputs, the protected set and the net
accounting**, and offers them to `prune`. If `prune` lands its own scorer first, this lane's `score_exchanges` is withdrawn and
the accounting (`net_effect`) and the protected set are what remain.

## 3. Premises checked

**Premise 1: the gateway does not assemble context.** Observed: `layers.py` lines 6-14 say the gateway is a pass-through proxy
and the harness resends the whole transcript every call. `app.py:1075` and `:1084` call `layers.apply_request` and
`more_layers.apply_more` on the finished body, with the session read from `x-session-id` at `app.py:1034`. There is no
assembly step to reorder. A packer can only subtract from, or rewrite parts of, an array the client already chose.

**Premise 2: rewriting an earlier message can invalidate thinking.** Observed in the provider docs
(`/docs/en/build-with-claude/preserved-thinking/prefix-checks`, read 2026-12-21): a request fails the prefix check when `system`,
`tools` or an earlier message changed after the model produced a thinking block; changing, inserting, moving or deleting an
earlier message counts whatever its role. On Fable 5.2 and Mythos 5.x that is a 400; on Opus 5.5, Sonnet 5.5, Haiku 5.5 and
Fable 5.1 it is a possible 400, or invalid thinking that is billed and sent to the model. A change invalidates only the thinking
that comes after it. Context editing and server-side compaction do not count, because they change what the model reads and not
what was sent. Consequence: a gateway rewrite is only safe **after the last thinking block** of the array, or on a request
that carries none. The scorer computes that boundary and protects every exchange before it (`thinking_prefix`).

**Premise 3: dropping a block can orphan a `tool_use` or `tool_result`.** Observed in the provider docs
(`/docs/en/agents-and-tools/tool-use/handle-tool-calls`): every `tool_use` needs a `tool_result` in the very next user message,
results first, and the API rejects the request otherwise. True for dropping a *message*. False for the operation this layer
scores: replacing a result's `content` keeps the block, its `tool_use_id`, the message and the order. The scorer also fails
closed: if any `tool_use` has no result in the next message, or any result has no `tool_use` before it, the whole request is
`blocked: malformed_tool_pairs` and nothing is scored.

**Premise 4: a drop breaks the cache and the price of that depends on the model.** Observed in the provider docs
(`/docs/en/build-with-claude/prompt-caching`) and in `model_prices.json`: a changed block invalidates the cache from that block
to the end; 5-minute writes cost 1.25x input; reads cost 0.1x, except 0.05x on Opus 5.5 and Sonnet 5.5 and 0.025x on Fable 5.2,
Mythos 5.2, Fable 5.1 and Mythos 5.1 (the catalog agrees: ratios computed from the file, section 5.3). Relayed (step one): cache
reads are 98.19% of input tokens and 76% of input spend; 99.15% of later calls arrive within five minutes of the previous one
(136,323 of 137,485), so a time-gap "cold" test fires on about 0.85% of calls, and of those 95.27% still read the cache, so even
that gap is a poor cold signal (the lifetime may be an hour). Inferred: the share of calls on which a drop is free is under 1%.

**Premise 5: no "explicitly required" marker exists.** Observed: `git grep -i -E 'keep.set|keepset|x-cheaper-(required|literal|keep)'`
over `cli/assets` found nothing. No client sends one and the gateway strips `x-cheaper-*` before forwarding. The guardrail
"never drop what the user marked required" is therefore met in v1 **by construction**: user and assistant text, thinking, images
and every exchange the scorer cannot classify are never candidates (section 4.1). The only control is an argument, `keep_tools`,
the same idea as trim's `exclude_tools`.

**Premise 6: "prior success correlation" has no data.** Observed: `learning_store.py` records one row per human turn (model,
tier, effort, task class, hop and error counts, status, a MinHash sketch similarity to the next turn), off unless
`ROUTER_LEARNING=record`. There is no block id, so no row can say whether a particular tool result helped. The input exists in
the score as a slot that is `None` and carries weight 0; what would be needed is in section 4.4.

**Premise 7: the client's compaction and the shipped trim already act near the limit.** Observed: trim's defaults are a 100,000
token trigger, keep 3, and a 20,000 token minimum clear (`layers.py` lines 61-64). Relayed (the six-layer feasibility doc, read by
that thread from the provider docs): server-side compaction defaults to 150,000 input tokens. Not verified here: what any
specific client's own compaction does or when. So "the window is full and the packer must choose" mostly describes a state the
client and the provider have already left by the time a request is large.

## 4. What each score input means

A **block** here is a tool exchange. All inputs are in [0, 1], pure string and arithmetic work, no model. Every weight and
threshold is a **starting value, not a measured optimum**; the calibration the spec calls "phase two" cannot be done without
outcome data (premise 6).

### 4.1 Protected (never a candidate, never scored low)

An exchange is protected when any of these hold; the reasons are returned so a reader can see why:

- `thinking_prefix`: it sits before the last message that carries a thinking or redacted-thinking block (premise 2);
- `recent`: it is one of the last `keep_recent` exchanges (default 3, the same as trim's conservative keep);
- `error`: the result has `is_error: true`, or its first 4,000 characters match an error pattern (a traceback, `error:`, a
  non-zero exit code, `permission denied` and similar). This over-protects on purpose;
- `open_item`: the result's first 4,000 characters hold `TODO`, `FIXME`, `- [ ]`, `in_progress` or `pending`;
- `keep_tool`: its tool name is in `keep_tools`;
- `client_breakpoint`: the block carries a `cache_control` marker the client set;
- `non_text`: the result holds an image, document or other non-text block, whose size this layer cannot estimate;
- `too_small`: under `min_block_tokens` (default 200, a low estimate), where a marker saves too little to matter.

Human text, assistant text, thinking and `system`/`tools` are **not blocks at all**, so they cannot be dropped: that is how
"never drop a user directive or an open decision" holds without a marker.

### 4.2 The inputs

- **`recency`** = `0.5 ** (age / half_life)`, where `age` counts the exchanges after this one (0 for the latest) and
  `half_life` defaults to 8 exchanges. Counting exchanges, not messages, means a human turn does not age everything.
- **`user_reference`** = `min(1, hits / 3)`, where `hits` is the number of the exchange's *keys* found in user-role text that comes
  **after** it, or in the **latest human turn wherever it sits** (a user message with text and no `tool_result`): the model is
  still acting on that request, so an exchange that serves it counts even though the request came first. Keys are the string
  arguments of the `tool_use` (paths, patterns, commands, each cut to 300 characters) and the path-like and identifier-like tokens
  of the first 2,000 characters of the result. Only *specific* tokens are keys: a path, a snake_case or dotted name, or anything with
  a digit or camelCase, six characters or more; plain prose words never are. A key counts once, case-insensitive, and is mentioned
  by itself, by the file name of a path, or by a long part of a snake_case name. A key that appears in
  more than 30% of the exchanges is dropped as common (document frequency, applied only when there are at least 5 exchanges).
  User-role text includes harness text that rides in the same user message as a `tool_result` (system reminders); that can only
  add hits, which keeps more, the safe direction. This is the same primitive `prune` calls "lexical overlap with the current
  request" and `relevance_decay` calls "referenced"; it is exposed as `reference_hits(keys, later_tokens)` so they import it.
- **`model_reference`**: the same count against assistant text and later `tool_use` inputs, so a file the model keeps editing
  stays. The assistant message right after the result is left out: the model's immediate comment quotes the result and says
  nothing about later need. It exists because the exact-match edit hazard (survey section 4) is real: a later `Edit` names the
  path of an earlier `Read`.
- **`density`** = `min(1, zlib_ratio / 0.5)`, the compressed over raw size of the first 4,000 characters of the result, a
  content-entropy proxy.
  Repeated log lines and padding score near 0; code and prose score around 0.5 to 1. It says "how much of this is repetition",
  not "how valuable it is".
- **`outcome`**: `None` in v1, weight 0.

`score` = weighted mean over the inputs that are present, weights `recency 0.35, user_reference 0.30, model_reference 0.20,
density 0.15`. Selection is lowest score first. Two modes: `threshold` (select every candidate below `threshold`, default 0.35,
for cost) and `fit` (select lowest first until `must_remove_tokens` are removed, for a request over a stated window).

### 4.3 The marker

A selected result's content would become `[cheaper context_pack: result omitted, ~N tokens, sha <8 hex>]`, a pure function of
the original content, so the same block gets the same bytes on every request. That stability only matters once a drop is acted
on; in shadow nothing is rewritten.

### 4.4 What a real `outcome` input would need (not built)

A per-block id (a hash of tool name plus input), a record of whether that exact call was issued again later in the session (a
re-read after a drop is the cost of a wrong drop), and an `on` arm with a holdout so the re-read rate can be compared with the
control. Nothing of that exists, and the learning store is off by default.

## 5. What the module does

### 5.1 Surface

`cli/assets/gateway/app/context_pack.py`, tests in `cli/assets/gateway/tests/test_context_pack.py`. It imports `layer_kit` and
`cache_prefix` (both landed) and nothing from `app`, `router`, `metrics`, `store` or `pricing` at import time.

- `segment(body)`: the exchanges, or a `blocked` reason.
- `score_exchanges(...)`: protection reasons, inputs and score per exchange.
- `select(scored, threshold=, must_remove_tokens=)`: candidates, lowest score first (larger first on a tie). `threshold` takes
  every candidate under it; `must_remove_tokens` takes candidates until that many tokens would go and reports the shortfall.
- `reference_hits(keys, later_tokens)`: the shared primitive.
- `cache_state(body, gap_seconds)`: `none`, `unknown`, `warm` or `cold`, with a 1-hour `cache_control` lifetime honoured.
- `net_effect(...)`: the net accounting (5.2).
- `shadow_plan(body, *, mode, rates, gap_seconds, ...)`: returns a `Plan`, or `None` when `mode` is `off`. Never raises, never
  returns or modifies a body.
- `plan_event(plan, session)`: a `layer_kit.LayerEvent` with `applied=False` and `est_tokens_avoided=None`; the hypothetical
  numbers go in `detail["shadow"]` and are **never** written into an avoided-tokens field.
- `preview_body(body, plan)`: a new body with the selected results replaced, for tests only.

`mode` is an argument: `layer_kit.layer_mode` returns `off` for a name not in `LAYERS`, and registering one breaks three
tests that pin the tuple (survey section 3, and the `packing` row): `test_layer_kit.py:30-31`, `test_features.py:50-53` and
`test_layers_endpoint.py:61`. That registration is the owner's patch (section 9), not part of a library that wires nothing.

### 5.2 The net accounting

Let `R` be the tokens removed (low estimate: 4 characters per token, so a saving is under-counted) and `T` the tokens from
the first changed message to the end after the change (high estimate: 3 characters per token, so a penalty is over-counted).
`net` is therefore a lower bound. With the model's per-token rates `in`, `read`, `write` (5-minute):

| Cache state | Saving on this call | Later calls (decisions repeated) |
|---|---|---|
| `none`: the request has no `cache_control` anywhere | `R * in` | `R * in` each |
| `cold`: the gap since the session's previous call is over the TTL | `R * write` (the whole prompt is rewritten anyway) | `R * read` each |
| `warm` or `unknown` (the default when the gap is not supplied) | `R * read - T * (write - read)` | `R * read` each |

Break-even is the number of later calls `n` with `this_call + n * later >= 0`; `None` when it never pays. `unknown` is priced
as warm, because assuming a free drop would flatter the layer.

### 5.3 Break-even, observed from the catalog

`(write - read) / read` is the multiplier on `T / R`. From `model_prices.json` (computed, not recalled): 11.5 for most
Anthropic models (read 0.1x), **24.0** for `claude-opus-5-5` and `claude-sonnet-5-5` (read 0.05x), **49.0** for
`claude-fable-5-2`, `claude-mythos-5-2`, `claude-fable-5-1` and `claude-mythos-5-1` (read 0.025x). Example: removing 20,000
tokens with 40,000 behind them on Opus 5.5 takes `40,000 / 20,000 * 24 = 48` calls in all to break even, which is **47 later
calls** after the one that made the change (the change call saves `R * read` and pays `T * (write - read)`). The same drop
needs 22 later calls at a 0.1x read and 97 at a 0.025x read with an 8-dollar input price (the tests pin these three).
The cheaper the read, the longer a drop takes to pay, so the layer is weakest on exactly the models where each token matters
most. All of this assumes the same drops are repeated on every later call; a decision that flips back moves the prefix again
and starts the count over, so an `on` mode would need a memo that only ever adds drops (not built).

## 6. Boundary

| With | What this lane does | What it leaves alone |
|---|---|---|
| `prune` | exports `reference_hits`, the protected set and `net_effect`; offers `score_exchanges` | dropping or digesting of any turn, the keep-set semantics, the cold-cache gate, any config knob |
| `relevance_decay` | its decay is the `recency` input; if it lands first, import its function instead | any act on the array |
| `branch_prune` | `reference_hits` defines "referenced later" for a run of exchanges | grouping exchanges into branches |
| `packing` | none: a different mechanism | cache layout, templates |
| trim (`layers.py`) | proposes feeding the protected set to `exclude_tools` (section 8) | `plan_trim`, `apply_trim`, `context_management` |
| `preflight_budget` | `shadow_plan(..., must_remove_tokens=)` is the ranking it said it would not do | the "does it fit" gate and the window lookup |
| `router.py`, `fingerprints_*`, effort code, `app.py` handlers, `tagline.js`, `dashboard.html` | nothing | everything |

## 7. Tests, mutations and latency

**Files.** `cli/assets/gateway/app/context_pack.py` (689 lines) and `cli/assets/gateway/tests/test_context_pack.py` (44
test functions, 65 cases once parametrized). Nothing else is edited: no `layer_kit.py`, `features.py`, `app.py`, `router.py`,
`fingerprints_*`, effort code, `tagline.js` or `dashboard.html`.

**Blast radius, derived by grep and not recalled.** The module is imported by nothing (a test pins that). It imports `layer_kit`
and `cache_prefix`, which it does not change. So the selected set is its own file plus the two modules it reads, as a sanity
check: `test_context_pack.py`, `test_layer_kit.py`, `test_cache_prefix.py`. Not run: the rest of the gateway suite, the CLI
tests, any browser check; none of them can reach this file.

**What the tests pin** (every protection has a negative control: the same array without the trait IS selected):
the pairing and fail-closed rule (6 malformed shapes, plus one bad pair among good ones); the spec's own test (a high-priority
block is kept and a low-priority one is dropped when space is tight, by threshold and by `must_remove_tokens`); each score input
(a later user mention, the latest human turn before the exchange, a later `Edit`, the model's immediate comment not counting, a
common key not counting, filler scoring low, recency halving); each protection (error by flag and by text, open item, keep tool,
client breakpoint, non-text, too small, recent, thinking prefix with both thinking block types); that a preview keeps every pair,
role, untouched message (the same object), the thinking block and the text riding with a parallel result, and does not mutate
its input; that text, system and tools are never candidates; the net arithmetic for each cache state, the break-even counts
(22, 47, 97), unknown priced as warm, unknown rates staying unknown; the cache state from the gap and from a 1-hour lifetime; the
plan tying its own `net` to its own fields; the off switch reading nothing; `on` equal to `shadow`; a fault swallowed into a
blocked plan; the size bounds; that no gateway file imports the module; that the event claims no saving and holds no text from
the request; and the 200 ms budget.

**Proof of record.** `heavy-run.py --local` pytest on those three files, summary line read unpiped. **Status at this writing:
not yet run to completion.** The local line held about 40 runs behind a Mac at memory pressure 2 with 16 GB of swap (the
heavy-run start limit is pressure 1 and swap under 8 GB), and the remote host (`fmp-2022-1`, Python 3.9.6) has no pytest
(observed). The result is recorded in the board row and the PR, not here.

**Hand loop (a debug aid, not the proof of record).** A 30-line script in the scratchpad calls each test function directly
(parametrize and `monkeypatch` handled) and reports pass or fail. Observed: **65 passed, 0 failed** on the committed module.

**Mutation checks (same hand loop, on a scratch copy of the gateway; the repo files were never edited).** 22 mutations, each of
the form "break the line the assertion reads"; the control with no mutation is clean (65 passed, 0 failed); **none survived**.
Mutations and the first test each turned red:

| Mutation | A test that went red |
|---|---|
| thinking-prefix protection removed | `test_nothing_before_the_last_thinking_block_is_touched_and_what_follows_is_eligible` |
| `reference_hits` always 0 | six, among them `test_a_later_user_mention_keeps_an_old_block_that_an_unmentioned_twin_loses` |
| warm rewrite penalty removed | `test_net_effect_warm_pays_the_rewrite_and_breaks_even_after_the_documented_number_of_later_calls` |
| error, open-item, client-breakpoint, keep-tool, non-text, too-small, recent protections removed (7 runs) | `test_each_protection_holds_and_its_absence_lets_the_block_go` (the parametrized case of that reason), or `test_the_most_recent_exchanges_are_never_candidates` |
| unmatched-pair check disabled | `test_an_unmatched_pair_blocks_the_whole_request_and_nothing_is_selected` |
| preview mutates the caller's list | `test_a_preview_keeps_every_pair_role_and_untouched_message_and_only_replaces_selected_content` |
| `none` cache state never returned; 1-hour lifetime ignored | `test_cache_state_none_unknown_warm_cold_and_the_one_hour_lifetime` |
| tail estimator no longer high | `test_the_estimator_undercounts_the_saving_and_overcounts_the_tail` |
| latest human turn no longer seeds references | `test_the_latest_human_turn_counts_even_when_it_comes_before_the_exchange` |
| unknown priced as a free drop | `test_net_effect_unknown_is_priced_as_warm_and_labelled_unknown` |
| event claims an avoided-tokens figure | `test_the_event_is_a_shadow_row_that_claims_no_saving_and_holds_no_text` |
| mode gate lets any mode through | `test_anything_but_shadow_or_on_does_nothing_and_reads_nothing` |
| common-key filter removed | `test_a_key_in_most_exchanges_is_not_a_reference_to_any_of_them` |
| break-even counts the change call too | `test_a_cheaper_read_makes_the_drop_slower_to_pay` |
| the model's immediate comment counted | `test_the_models_immediate_comment_on_a_result_is_not_a_reference` |

**Latency (`layer_kit.timed`, observed on a Mac under heavy load, load average 18 to 40, so a quiet machine should be
faster: inferred).** A profile first found 0.15 s of a 0.27 s run in the error and open-item regexes, and `_specific` called
62,232 times; a substring precheck and one precompiled search fixed both. Wall time per `shadow_plan`, ten runs each:
**400 exchanges, 2.4 million characters: 65 to 70 ms** (was 212 to 247 ms); **150 exchanges, 0.9 million characters: 24 to
25 ms** (was 78 to 85 ms). The 400-exchange array is about 600,000 tokens, so past any window: a stress case, not a typical
request. The test asserts the p95 of twelve runs of it is under 200 ms (`layer_kit.LATENCY_BUDGET_MS`). The fixture is random
lowercase words, which gives many candidate tokens; real code may behave differently (unverified).

**What shadow cannot measure.** Whether a drop would have been *wrong*. That needs the call to be repeated after a real drop
(section 4.4), which needs an `on` arm and a holdout. The shadow numbers say how much mass the scorer would move and what it
would net; they say nothing about quality.

## 8. Not verified, and decisions for the owner

Not verified: any behaviour on real traffic (no live wiring, no transcripts read); the weights and thresholds; the error and
open-item patterns' false-protect rate; whether clients' own compaction acts as the dispatcher's brief states; that a client
which sends no `cache_control` exists in practice (the `none` row is a branch the tests exercise, not an observation); whether
Claude Code's harness text in user-role messages inflates `user_reference`.

Decisions: (1) **Stop at shadow, or continue?** The accounting says a gateway drop is a loss for the first 11 to 49 later calls
and is barred by the thinking prefix check unless the array has no thinking; trim does the same job provider-side. This doc
recommends no `on` mode for tool results. (2) **Feed trim's `exclude_tools`** from the protected set: a per-request list is a
seam change for the decide-path owner. (3) **Register the layer** (a `LAYERS` name, a `Feature(...)` row with `wired=False`,
and the three pinned tests) once someone calls it.

## 9. Phase-three seam sketch (not applied, not tested against `app.py`)

After `more_layers.apply_more` at `app.py:1084`, in `messages()` only, observing the original body and never rebinding it:

```
plan = context_pack.shadow_plan(body, mode=mode, rates=rates, gap_seconds=gap, session=session)
```

and `context_pack.plan_event(plan, session)` to the existing sink. `rates` is `pricing.rates_for(pricing.resolve_model(model),
input_tokens)` (a test pins that its output has the three keys `net_effect` reads); `gap` is the age of the session's last
`PrefixTracker` state (`cache_prefix.py:276-310`). Because it only observes, it can run after the upstream call has started
(for example inside the `on_complete` closure that `apply_more` already returns), so its 25 to 70 ms never sits on the
critical path; that is a suggestion for the seam's owner, not something tested. The decide-path owner decides whether this
goes in (board rule 1), and `test_nothing_in_the_gateway_calls_the_module_yet` must then be updated.
