# Layer 6, `context_pack`: a boundary result, three findings for its siblings, and a reference implementation kept off `dev`

Import-prune set, phase two. Spec section 6 of `2026-12-21-import-prune-set-spec.md`; survey in
`2026-12-21-import-prune-set-survey.md`. Written 2026-12-21 against `origin/dev` `88ae41a`.

Labels: **observed** = I ran it or read it in this session (with file and line where it matters); **relayed** = a sibling doc or
the board says it and I did not re-derive it; **inferred** = reasoning, not checked. No session transcript was read: every
number about live traffic is relayed from `2026-12-21-step-one-traffic-measurement.md`.

## 1. Result (the page to read)

1. **The scorer is covered by a sibling, so no code goes to `dev` from this lane.** At step zero (about 22:30) no sibling had
   code, and I built the scorer the brief asked for. At the re-check before a PR (about 22:55) `relevance_decay` had **8 commits**
   on `claude/layer-relevance-decay-5808ef`, with a 703-line scorer library, 495 lines of tests, a mutation script and a
   `to_scores(plan)` adapter "for prune"; and `layer-prune-97cba8` held a 770-line, uncommitted `importance_prune.py` that scores
   whole exchanges and acts on a cold cache (observed; section 2). The survey's rule is that the earlier spec owns the mechanism,
   so a third scorer on `dev` would be a copy. The module I wrote stays on this branch
   (`claude/ip-context-pack-267858`, section 7) as a reference implementation and as evidence. **No PR is open.** If
   `relevance_decay` does not land, or the owner wants it anyway, opening one is a single command.
2. **The spec's "pack" cannot be done as written at the gateway.** It sees a finished `messages` array: it cannot reorder it
   (that breaks `tool_use`/`tool_result` order and the cached prefix) and it cannot summarize (no model runs locally). The one
   operation that keeps the structure is the one the provider's own `clear_tool_uses` edit does: replace a `tool_result`'s
   `content` with a marker, leaving every message, id and role. Any scorer here is a scorer of tool results.
3. **Three things this lane found that the sibling code does not have** (section 6): the cache read price is **per model**, so a
   fixed 0.1 understates break-even by about 2x on Opus 5.5 and Sonnet 5.5 and about 4x on Fable 5.2, Fable 5.1, Mythos 5.2 and Mythos 5.1; the
   provider's **thinking prefix check** bars any rewrite of an earlier message that sits before a thinking block, cache cold or
   not; and a request with **no `cache_control` at all** has no prefix to lose.
4. **Recommendation.** Do not build an `on` mode for tool results: the shipped trim asks the provider for the same replacement
   with no prefix-check or thinking cost. The useful follow-up is to feed the protected set (section 4.1) to trim's
   `exclude_tools`, which is a seam change for the decide-path owner.
5. **Decisions for the owner** (section 8): accept this as the result, or have this branch opened as a PR; and have the three
   findings relayed to the `relevance_decay` and `prune` threads.

## 2. Step zero, and the same check again before a PR

Read-only throughout: `git fetch origin dev`; `git grep` on `origin/dev`; `git -C <worktree> log origin/dev..HEAD --stat`,
`status --porcelain` and `rev-list --count`. Nothing in any sibling worktree was edited, committed or removed.

| Sibling | Spec | Where | At step zero (~22:30) | At the re-check (~22:55) | Covers the scorer? |
|---|---|---|---|---|---|
| `relevance_decay` | `2026-12-21-ast-diff-set-spec.md` 2 | `layer-relevance-decay-5808ef` | 0 ahead, clean | **8 ahead**: step-zero doc, `relevance_decay.py` (703 lines), `test_relevance_decay.py` (495 lines), a mutation script, and a commit registering the layer name and a `Feature` row (`960036b`, edits `layer_kit.py`, `features.py` and the two tests that pin them). Not on `origin/dev` | **Yes.** Scores `tool_result` payloads and assistant text by decay since last reference, with a keep-set, a cold-checkpoint gate, a replay memo, a net calculation and `to_scores(plan)` for `prune` |
| `prune` (importance-weighted pruning) | `2026-12-20-net-new-layers-spec.md` 3 | `layer-prune-97cba8` | one untracked `scripts/prune_ceiling.py` | **untracked `importance_prune.py` (770 lines)** | **Yes, for whole exchanges.** Scores each human-turn exchange against the current request, drops under a threshold on a cold cache only, replays the same prune, stands down on any thinking |
| layers-c `branch_prune` | `2026-12-21-layers-c-spec.md` 4 | `wt/branch-prune` (also `layers-c-branch-prune-a02f4d`) | 0 ahead | 1 ahead: a step-zero doc (`751c400`), no code | A definition over the same array; no scorer yet |
| `packing` | board row 75 | `layer-packing-a44a1e` | 0 ahead, clean | untracked `packing.py`, its test and a replay script | **No.** Provider-specific cache layout; it never ranks or drops. Name collision only |
| shipped trim | `2026-12-21-six-layer-feasibility.md` 4.5 | `origin/dev` (`layers.py`) | `plan_trim`, `apply_trim` | unchanged | The act, provider-side, for tool results |
| dead-branch set `preflight_budget` | `2026-12-21-dead-branch-set-survey.md` row 5 | none | spec only | spec only | A size gate that "never ranks turns"; it would call a ranker |

`origin/dev` has no file named for any of them (observed: `git ls-tree` over `cli/assets/gateway/app` matched only `layer_kit.py`,
the positive control). Contents of `importance_prune.py` were read for its header only (about 60 lines) and `relevance_decay.py`
through its step-zero doc, its function list and the greps in section 6; neither was read end to end.

## 3. Premises checked

**1. The gateway does not assemble context.** Observed: `layers.py` lines 6-14 say the gateway is a pass-through proxy and the
harness resends the whole transcript every call. `app.py:1075` and `:1084` call `layers.apply_request` and
`more_layers.apply_more` on the finished body; the session comes from `x-session-id` at `app.py:1034`. There is nothing to
reorder.

**2. Rewriting an earlier message can invalidate thinking.** Observed in the provider docs
(`/docs/en/build-with-claude/preserved-thinking/prefix-checks`, read 2026-12-21): a request fails the prefix check when `system`,
`tools` or an earlier message changed after the model produced a thinking block, and changing, inserting, moving or deleting an
earlier message counts whatever its role. That is a 400 on Fable 5.2 and Mythos 5.x, and a possible 400 or invalid thinking that
is billed and sent on Opus 5.5, Sonnet 5.5, Haiku 5.5 and Fable 5.1. Only the thinking that *follows* the change is invalidated.
Context editing and server-side compaction do not count (they change what the model reads, not what was sent).

**3. Dropping a block can orphan a `tool_use` or `tool_result`.** Observed in the provider docs
(`/docs/en/agents-and-tools/tool-use/handle-tool-calls`): every `tool_use` needs its `tool_result` in the very next user message,
results first. True of dropping a *message*; false of replacing a result's `content`, which keeps the block, its id, the message
and the order. A scorer should still fail closed on any unmatched pair.

**4. A drop breaks the cache, and the price of that depends on the model.** Observed in the provider docs
(`/docs/en/build-with-claude/prompt-caching`) and `model_prices.json`: a changed block invalidates the cache from there to the
end; 5-minute writes cost 1.25x input; reads cost 0.1x, except 0.05x on Opus 5.5 and Sonnet 5.5 and 0.025x on Fable 5.2, Mythos
5.2, Fable 5.1 and Mythos 5.1. Relayed (step one): cache reads are 98.19% of input tokens and 76% of input spend; 99.15% of later
calls come within five minutes of the previous one, and of the 0.85% that come later, 95.27% still read the cache, so a time gap
is a weak "cold" signal (a 1-hour lifetime is in play).

**5. No "explicitly required" marker exists.** Observed: `git grep -i -E 'keep.set|keepset|x-cheaper-(required|literal|keep)'`
over `cli/assets` found nothing, and the gateway strips `x-cheaper-*`. "Never drop what the user marked required" can only hold by
construction: text, thinking, `system` and `tools` are never candidates, and anything unclassifiable is protected.

**6. "Prior success correlation" has no data.** Observed: `learning_store.py` records one row per human turn (model, tier,
effort, task class, hop and error counts, status, a sketch similarity to the next turn), off unless `ROUTER_LEARNING=record`. No
block id, so no row can say whether one tool result helped. The input stays `None`. A real one needs a per-block id, a record of
whether the same call was issued again after a drop, and an `on` arm with a holdout.

**7. The client's compaction and the shipped trim already act near the limit.** Observed: trim defaults are a 100,000-token
trigger, keep 3, and a 20,000-token minimum clear (`layers.py` 61-64). Relayed: server-side compaction defaults to 150,000 input
tokens. Not verified here: what any specific client's own compaction does. The catalog holds no context window (observed: no
match for `context.?window` in `model_prices.json`, `pricing.py` or `app.py`; positive control `cacheRead` matched 108 times in
the same file), so a "fits the window" decision needs the window as an argument.

## 4. What each score input means (no model)

A block is a tool exchange. Every weight and threshold is a **starting value, not a measured optimum**.

### 4.1 Protected: never a candidate

`thinking_prefix` (before the last message that carries a thinking or redacted-thinking block); `recent` (the last 3 exchanges,
as trim keeps); `error` (`is_error`, or an error pattern in the first 4,000 characters: over-protective on purpose);
`open_item` (`TODO`, `FIXME`, `- [ ]`, `in_progress`, `pending`); `keep_tool` (a caller-supplied name list, like trim's
`exclude_tools`); `client_breakpoint` (a `cache_control` the client set); `non_text` (an image or document in the result);
`too_small` (under 200 tokens, low estimate). Human text, assistant text, thinking, `system` and `tools` are not blocks at all.

### 4.2 The inputs, all in [0, 1]

- **`recency`** = `0.5 ** (age / 8)`, `age` in exchanges after this one.
- **`user_reference`** = `min(1, hits / 3)`: how many of the exchange's *keys* appear in user-role text after it, or in the
  **latest human turn wherever it sits** (the model is still acting on that request). Keys are the `tool_use` input strings and
  the specific tokens of the result's first 2,000 characters; *specific* means a path, a snake_case or dotted name, a digit or
  camelCase, 6 or more characters, never a plain word. A key is mentioned by itself, by the file name of a path or by a long part
  of a snake_case name. A key in more than 30% of exchanges is dropped as common.
- **`model_reference`**: the same against assistant text and later `tool_use` inputs, leaving out the assistant message right
  after the result (it quotes the result and says nothing about later need). A later `Edit` naming an earlier `Read`'s path is
  the case this exists for (the survey's exact-match edit hazard).
- **`density`** = `min(1, zlib_ratio / 0.5)` on the first 4,000 characters: repetition, not value.
- **`outcome`**: `None`, weight 0 (premise 6).

`score` is the weighted mean (`recency 0.35, user_reference 0.30, model_reference 0.20, density 0.15`). Selection is lowest first,
by threshold (default 0.35) or until a stated number of tokens would go.

## 5. The net accounting

`R` = tokens removed (4 characters per token, so a saving is under-counted); `T` = tokens from the first changed message to the
end after the change (3 characters per token, so the penalty is over-counted); rates per token `in`, `read`, `write` (5-minute)
for the **model on the request**:

| Cache state | This call | Each later call (same drops repeated) |
|---|---|---|
| `none`: no `cache_control` anywhere | `R * in` | `R * in` |
| `cold`: the gap exceeds the lifetime (3600 s if any `cache_control` asks for `1h`, else 300) | `R * write` | `R * read` |
| `warm`, or `unknown` (priced as warm: a free drop would flatter the layer) | `R * read - T * (write - read)` | `R * read` |

Break-even is the number of **later** calls `n` with `this + n * later >= 0`. With `k = (write - read) / read` it is
`ceil(k * T / R) - 1`. Computed from `model_prices.json`, not recalled: `k` is **11.5** for most Anthropic models (read 0.1x),
**24.0** for `claude-opus-5-5` and `claude-sonnet-5-5` (0.05x) and **49.0** for `claude-fable-5-2`, `claude-mythos-5-2`,
`claude-fable-5-1` and `claude-mythos-5-1` (0.025x). Removing 20,000 tokens with 40,000 behind them needs 22, 47 and 97 later calls
respectively. The cheaper the read, the slower a drop pays: weakest exactly where each token matters most. This assumes the same
drops are repeated on every later call; a decision that flips moves the prefix again and restarts the count.

## 6. Findings for the sibling threads (observed in their code; each is theirs to act on)

1. **The cache price is fixed at 0.1 and 1.25.** `relevance_decay.py:37` is `READ_EQ, WRITE_EQ = 0.1, 1.25`, and `_price`
   (`:542-559`) computes the warm break-even from them; in `importance_prune.py` the same two numbers appear only in the header.
   Neither file matches `pricing|rates_for|cacheRead|cacheWrite` (my grep did not match; positive control: my module matches
   `cacheRead` twice). On the models above the warm break-even is then understated by about 2x (0.05x reads) and 4x (0.025x
   reads). `pricing.rates_for(pricing.resolve_model(model))` already returns `in`, `cacheRead` and `cacheWrite` for the request's model.
2. **The thinking prefix check is not a stand-down in `relevance_decay`.** Its only thinking handling is to exempt thinking
   blocks as items (`:152`, `:227-228`, `:346`), and no line matches `prefix.check|preserved`. Its cold-checkpoint decision
   replaces earlier `tool_result` payloads, and the cache being cold does not matter to premise 2: any thinking block after the
   change is invalidated, a 400 on Fable 5.2 and Mythos. Inferred, not run: a cold-checkpoint decision on a request that carries
   thinking blocks after the replaced item fails the check. `importance_prune.py` already stands down on any thinking, citing the
   same page. The softer option, which the reference implementation takes, is to protect only what sits before the last
   thinking-bearing message.
3. **A request with no `cache_control` has no prefix to lose** (state `none` above), and a 1-hour lifetime makes a 300-second gap
   not cold. `relevance_decay` handles the lifetime in its own way (3600 until usage shows no 1-hour write); `none` is absent
   from both.

Lines are from the sibling files as they stood at 22:55; both may change before they land.

## 7. The reference implementation (on this branch, not offered for `dev`)

`cli/assets/gateway/app/context_pack.py` (689 lines) and `cli/assets/gateway/tests/test_context_pack.py` (44 functions, 65
cases). A pure library: `segment` (exchanges, or a `blocked` reason; fails closed on any unmatched pair), `score_exchanges`,
`select`, `reference_hits`, `cache_state`, `net_effect`, `shadow_plan` (a `Plan`, never a body; `None` unless `mode` is `shadow` or
`on`, which behave the same), `plan_event` (a `LayerEvent` with `applied=False` and `est_tokens_avoided=None`; the hypothetical
numbers sit in `detail`) and `preview_body` (a changed copy, for the tests that prove the structure survives). It imports
`layer_kit` and `cache_prefix`; nothing imports it (a test pins that). It edits no shared file: the mode is an argument, because
registering a layer name breaks the tests that pin `LAYERS` (`test_layer_kit.py:30-31`, `test_features.py:50-53`,
`test_layers_endpoint.py:61`), which is what `960036b` on the `relevance_decay` branch already does for its own name.

**Proof, labelled by what it is.** (a) *Hand loop, observed:* a 30-line scratchpad script that calls each test function directly
reports **65 passed, 0 failed** on the committed module. It is a debugging aid, **not** the proof of record. (b) *Proof of record,
not obtained:* `heavy-run.py --local` pytest sat in line behind about 40 runs while this Mac was at memory pressure 2 with 16 GB
of swap (the start limit is pressure 1 and swap under 8 GB), and `fmp-2022-1` (Python 3.9.6) has no pytest (observed). A reader
who wants it can run `pytest` on the three files `test_context_pack.py`, `test_layer_kit.py` and `test_cache_prefix.py`
through heavy-run. (c) *Mutation checks, hand loop, scratch copy of the gateway (repo files never edited):* 22 mutations of the
form "break the line the assertion reads"; the control with none is clean (65 passed, 0 failed); **none survived**. They cover each
protection, `reference_hits`, the rewrite penalty, the break-even count, unknown priced as warm, the `none` state, the 1-hour
lifetime, the estimator direction, the unmatched-pair check, the preview not mutating its input, the off switch, the common-key
filter, the latest-human-turn rule, the model's immediate comment not counting, and the event claiming no saving.
(d) *Latency, observed on a loaded Mac (load average 18 to 40; a quiet one should be faster, inferred):* a profile found 0.15 s of
a 0.27 s run in the error and open-item regexes; a substring precheck and one precompiled search cut **400 exchanges (2.4 million
characters) from 212-247 ms to 65-70 ms** and **150 exchanges (0.9 million) from 78-85 ms to 24-25 ms**, against a 200 ms budget.
The fixture is random lowercase words; real code may differ (unverified).

## 8. Not verified, and decisions

Not verified: any behaviour on real traffic (nothing wired, no transcript read); the weights, thresholds and the error and
open-item patterns' false-protect rate; whether any client's compaction acts as the brief says; that a client with no
`cache_control` exists in practice; whether harness text in user-role messages inflates `user_reference`; findings 2 and 3 of
section 6 are inferred from reading the siblings' code and the provider page, not from running them; whether the sibling files
change before they land. Shadow can never say a drop was *wrong*: that needs an `on` arm with a holdout.

Decisions: (1) **This result, or a PR?** The scorer is covered by `relevance_decay` (and, for whole exchanges, `prune`). The
branch can become a PR on the owner's word. (2) **Relay the three findings** to the `relevance_decay` and `prune` threads: this
lane does not message other threads. (3) **Feed trim's `exclude_tools`** from the protected set (premise 7 and recommendation 4).
