# Importance-weighted history pruning (layer 3 of 6): the layer

Library: `cli/assets/gateway/app/importance_prune.py`. Tests: `cli/assets/gateway/tests/test_importance_prune.py`
(the layer) and `test_prune_ceiling.py` (the ledger script). Why it is built this way and what it can save:
`docs/infra-savings/2026-12-20-importance-prune-feasibility.md`. Spec: section 3 of
`2026-12-20-net-new-layers-spec.md`. Labels: **observed** means read or run in this thread, **inferred**
means reasoned and not checked, **unverified** means not checked at all.

**State: a library with no caller.** Nothing in `layer_kit.LAYERS`, `features.py`, `more_layers.apply_more` or
`app.py` references it, so the gateway behaves exactly as before. The wiring is a small separate change that
the feasibility doc says to hold for the owner (section 0 there).

## What it does

The harness resends the whole transcript on every call. This layer splits that history into **exchanges** (a
human turn and everything up to the next human turn, so every `tool_use` and its `tool_result` sit inside one),
scores each earlier exchange by how much it has to do with the current request, and drops whole exchanges that
score under a threshold. One deterministic digest line per run of dropped exchanges is prepended to the next
kept human message: the start of each dropped human turn and the file paths it named. No model is called.

Score = the idf-weighted share of the request's words the exchange also uses (so a rare shared word counts more
than a common one), plus 0.2 for an error result and 0.2 for an open task or TODO. Threshold 0.15. The request's
words come from the current exchange (the human turn, the assistant's text, the tool inputs it used, never a
tool result) and, when that is a bare "continue", from the exchange or two before it.

## Why it acts only on a cold cache, and replays its decision

Provider caching is a prefix cache. Dropping a middle exchange moves every byte after it. On a request whose
cache is alive the tail is written again (1.25x, 2x for a 1-hour entry) instead of read (0.1x); that one-time
cost is near 1.15 x the tokens after the change, and the saving is 0.1 x the removed tokens per later call, so
it takes dozens of calls to repay (feasibility doc, section 4). On a request whose cache is already cold the whole
prompt is written anyway, so removing part of it costs nothing.

So the layer decides only when the gap since the conversation's previous call is past the cache lifetime plus a
margin (default 300 s plus 30 s; 3,600 s plus 30 s once any request of the conversation carried a
`cache_control` with `ttl: "1h"`, which the layer remembers). It then stores the decision (message positions, a
hash of the dropped messages, the digest text) and on every later request **replays** it: it verifies the hash,
removes the same messages and prepends the same digest, so the new prefix is byte-stable and the provider's
cache for it is reused. `cache_control` markers are ignored by that hash, because the client moves them every turn.

If the new request is about what was dropped (an idf-weighted overlap of 0.5 or more with the dropped run's
most distinctive words) the memo is dropped and the full history goes through: one cache miss, accepted, because
the quality of the answer outranks the saving. A history that no longer matches the memo (the harness compacted
or edited it) also drops the memo (`memo_stale`).

State is per conversation, keyed by the session id plus a hash of the **first message** (a sub-agent shares the
session id but starts from another first message). It lives in memory, bounded to 500 conversations. A restart
or an eviction loses it, and the layer then fails closed: `first_sight`, no prune, until the next cold gap.

## When it stands down

Every request that does not prune gets a counted reason on its `layer_events` row (action `skip:<reason>`).

| reason | means |
|---|---|
| `shape`, `no_session`, `no_first_message`, `provider` | not an Anthropic Messages request, no `x-session-id`, nothing to key the memo on |
| `literal` | the caller sent `x-cheaper-literal: 1`. The clock moves on and the memo is dropped, because the request used the cache with the full history |
| `context_management` | an edit is already on the body (the trim layer's or the caller's). Clearing and pruning are not stacked until someone measures it |
| `thinking_requested`, `thinking_blocks` | **hard stand-down.** The provider's prefix check fails a thinking block when an earlier message is changed, inserted or deleted after it was produced (400 on Fable 5.2 and Mythos 5.x, invalid thinking billed and sent on Opus 5.5, Sonnet 5.5, Haiku 5.5; docs: preserved-thinking/prefix-checks, read 2026-12-21). A memo lost to a restart would do exactly that |
| `unsafe_block` | a `compaction` block is in the history |
| `invalid_input` | the history is not a valid, alternating, tool-paired transcript |
| `first_sight` | the first request seen for this conversation: its cache state is unknown |
| `cache_warm` | the gap is inside the cache lifetime plus the margin |
| `too_small`, `query_too_short`, `nothing_to_prune` | under 30,000 estimated tokens, fewer than 3 words to judge by, or nothing scored under the threshold or the net saving is under 8,000 estimated tokens |
| `restored`, `memo_stale` | see above |
| `memo_not_applied` | the memo was decided in shadow (or the last request went out unpruned) and the layer is now `on`: the provider's cache holds the full prefix, so replaying would move it on a warm cache. The memo is dropped and the next cold call decides |
| `invariant_violation` | the pruned list failed validation: the caller's own body goes through |
| `error:<Type>` | a fault inside the layer: the caller's own body goes through |

Kill switches: `CHEAPER_LAYER_PRUNE=off|shadow|on` (default off), `CHEAPER_LAYERS_DISABLE=1`, the request header
`x-cheaper-layers-off: prune|all`, and `x-cheaper-literal: 1`. `layer_kit.layer_mode` returns `off` for a name that
is not in `layer_kit.LAYERS`, so until the wiring change adds `prune` there, no environment value switches it on.
**Shadow** runs the whole decision (including the memo and its replays), records what it would have done and
never changes a request: it is the control group for the `on` group.

## The keep-set (never pruned)

The first exchange (it usually frames the task), the last `keep_recent` (default 4), the current exchange, any
exchange whose **human** text carries a standing instruction ("always", "never", "must", "do not", "remember",
"from now on", ...), any that records a decision ("we decided", "let's go with", ...), and, in the default `human`
mode, any whose human text names a file path. **A deliberate narrowing of the spec:** the spec's keep-set lists
"file paths". Read literally (any exchange that mentions a path, tool results included) it protects nearly every
exchange of a coding session and leaves nothing to prune. A path in a tool result does not protect an exchange
here (`CHEAPER_PRUNE_KEEP_PATHS=any` restores the literal reading, `off` disables the rule); a dropped exchange's
digest keeps the paths it named.

## Invariants (checked on every output, not only in tests)

`validate_messages` runs on the final list: first message from the user, strictly alternating roles, every
assistant `tool_use` answered by exactly those `tool_result`s in the very next message, no orphan result, no
repeated tool id, no dangling call. A failure returns the caller's own body (`invariant_violation`). Pruning removes
whole exchanges, so no call is cut from its result and the current exchange is never touched. The input list and
its messages are never mutated; untouched messages are the same objects. The same history gives the same output,
and a longer history that extends it gives the same pruned prefix (property tests over 400 and 120 and 60
generated histories, seeded, no extra dependency).

## What is recorded

One `layer_events` event per request with counts and scores only: exchanges, kept per reason, pruned, a ten-bucket
score histogram, the threshold, the scorer id (`idf_overlap_v1`), the gap and lifetime, estimated tokens removed
and the digest's estimated tokens, and the overhead in milliseconds from the `layer_kit` timer. A request that
prunes then gets an `observe` event with the provider's usage. **No prompt text is logged anywhere** (a test puts
a sentinel string in a dropped exchange and requires it absent from every event). The per-conversation memo, which
lives in memory only, is never written to disk and is bounded to 500 conversations, does hold each dropped run's
digest text (an excerpt of the dropped human turns and the file paths they named) and its most distinctive words,
because replaying and the restore check need them. The digest is also part of the request body. In `on` mode the `observe` event carries `est_tokens_avoided`, valued in fresh-input
equivalents: removed tokens (characters / 4, which under-states) less the digest, times 1.25 or 2.0 on the cold call
that decided the prune (write rate), 0.1 on a later call that replayed it (read rate), 1.0 where nothing was
cached. A figure the response did not allow is left unknown. **No cache-miss penalty is charged in this estimate:**
the layer cannot tell a wrong "cold" call (the feasibility doc measures how often the clock is wrong). The check is
the provider-reported `cache_read` of a pruned request against an unpruned (shadow) one.

## Configuration (all `CHEAPER_PRUNE_*`, a bad value falls back to the default)

`THRESHOLD` 0.15, `KEEP_RECENT` 4, `KEEP_FIRST` 1, `KEEP_PATHS` human, `MIN_HISTORY_TOKENS` 30000,
`MIN_SAVING_TOKENS` 8000, `MIN_RUN_TOKENS` 1500, `MIN_QUERY_WORDS` 3, `COLD_MARGIN_S` 30, `RESTORE_OVERLAP` 0.5,
`DIGEST_CHARS` 90, `W_OVERLAP` 1.0, `W_ERROR` 0.2, `W_OPEN` 0.2. The scoring function is a parameter of
`PruneConfig` (default `default_score`); its id is logged. These are starting values, not measured optima.

## What it touches

- `layer_kit`: read only (`layer_mode`, `header`, `has_thinking`, `LayerEvent`, `timed`). Not edited.
- `cache_prefix`: read only (`TTL_SECONDS`). Not edited.
- The planned wiring (not done): `layer_kit.LAYERS` gets `"prune"` (one line), `features.py` gets one `Feature`
  row, `more_layers.apply_more` gets one stage after the tool-subset stage and before hoist, delta and budget, and
  its sink writes the `observe` estimate under the layer name `prune` with its own basis string (the sink's
  `BASIS` constant is `net_cache_estimate`, which is not this layer's).
- Interaction with the other layers: the trim layer and this one are mutually exclusive in v1 (`context_management`
  stand-down). Hoist and delta digest the body they are given, which is the pruned body, and replay makes it
  stable. `tool_subset` changes `tools`, which is a full cache break by itself, so a call it breaks is a cold call
  for this layer anyway.
- Never touched: `router.py`, `fingerprints_*.py`, effort code, `decide`, the handlers in `app.py`, `tagline.js`,
  `dashboard.html`.

## Not verified

- The share of real traffic that is thinking-free (so eligible at all), and the share of a real history that is
  irrelevant to the next turn. The ledger holds tokens, not content; the shadow counters (`skip:thinking_*`,
  `counts.pruned` against `counts.exchanges`) measure both on live traffic, counts only.
- That the digest and the dropped exchanges do not lower the quality of an answer. Nothing here measures answer
  quality; `restored` is a lexical guard, not a quality check.
- Any live provider call: no key is used in this thread.
- The overhead at p95 on a real 300,000-token history (see the feasibility doc for the figure measured on a
  synthetic one).
