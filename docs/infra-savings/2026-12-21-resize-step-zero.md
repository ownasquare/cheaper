# Layer 1 (resize): step zero

Spec: `docs/infra-savings/2026-12-21-unique-layers-spec.md` section 1. Survey:
`docs/infra-savings/2026-12-21-unique-layers-survey.md`. Written 2026-12-21 against `origin/dev`
`541bb6c` and re-merged since. **Observed** means read in the code or measured on this Mac's real
ledgers. **Inferred** means not checked, and is labelled where it is used.

## 1. The answer first

**The ceiling is small, and zero on what actually happened.**

* **History.** Of 137,755 priced Claude Code calls ([amount omitted]), 13 ran on a model with a long-context
  tier (`gpt-6-astra`, tier at 272,000, largest prompt 214,492) and none crossed it. No call ran on
  `claude-haiku-5-5`, the one Claude model with a tier. Recovered: $0.
* **If the router had sent every call to `claude-haiku-5-5`** (it is the router's anthropic haiku target,
  `model_prices.json` `route_targets`), 96.24% of calls would be over its 100,000 tier and the cliff
  would have cost [amount omitted] (8.2% of what was spent). That is not recoverable money: the median call
  would have to shed **62.29%** of its prompt to get back under. Only 9,223 calls need 30% or less;
  their premium is [amount omitted] and the most a shed of that size could return, gross of every rewrite, is
  **[amount omitted], 0.42% of spend**. Net of the cache rewrite (charged on every call, so a floor) it is [amount omitted].
  And that assumes 30% of each prompt can be dropped without hurting the answer, which this ledger
  cannot show.

So the layer stays off. It is built, tested and shadow-capable so the question can be re-asked on real
request bodies (the ledger holds tokens, not content), and in case the catalog changes.

## 2. The five step-zero questions

### (a) Does crossing `over` reprice the whole request or only the tokens above it? Observed: the whole request.

`pricing.rates_for` (`pricing.py:652`, the long-context block at `:665`) swaps every rate when the
call's prompt is over `over`: `in`, `out`, `cacheRead`, `cacheWrite` and `cacheWrite1h` all become
the long sheet. `cost_of_model` (`pricing.py:830`) passes `total_in = in_tok + cache_read +
cache_create_5m + cache_create_1h`, so cached tokens count toward the cliff. So the saving is a
**cliff**: dropping blocks pays only when the drop brings the call back under `over`, and then it
reprices the output too. A drop that leaves the call over `over` saves only the slope.

The catalog (`model_prices.json`, 106 models) gives 23 of them a tier: 14 GPT ids (over 272,000),
2 Gemini and 6 Grok ids (over 200,000, 2x) and **one Claude id, `claude-haiku-5-5`: over 100,000,
`in` 0.1 to 0.5, `out` 0.5 to 2.5, `cacheRead` 0.01 to 0.05 (5x on all three)**. The other 22 are
not reachable from the seam: `more_layers.apply_more` returns the caller's own body for any family
other than `anthropic`. A test (`test_the_real_catalog_gives_a_tier_to_exactly_one_claude_model...`)
fails if a refresh gives a second Claude model a tier, so the reach is re-read when it changes.

### (b) The cached prefix. Observed.

`cache_prefix.py`: the prefix is tools, then system, then messages; the cache lifetime is
`TTL_SECONDS = 300`; the client re-sends its original history every turn. Dropping a middle block
moves the prefix, and everything after the block is written again at 1.25x instead of read at 0.1x
(one-time extra about 1.15 T for a tail of T tokens, `six-layer-feasibility.md` section 4.5, inferred
there from the table ratios). So a drop must be **memoized per session** (same bytes on every later
turn) and taken only when the **net** is positive. The layer keeps a per-session memo keyed by
(message index, block index, content digest), only ever adds to it, and nets the rewrite out.

A second constraint the spec does not mention. **Observed** (`six-layer-feasibility.md` section 4,
"Preserved-thinking prefix check"): the provider fails a request whose earlier message changed after
a thinking block was produced (400 on some models, invalid thinking billed on others); provider-side
context editing never counts as a change. Two consequences. A gateway-side rewrite is unsafe on any
request that asks for thinking or carries a thinking block, so such a request gets **no new drop**.
And a memo that already exists must keep being applied on such a request, because the model's thinking
was produced against the dropped history, and sending the original history back later is exactly the
change the provider refuses. (The sibling `importance_prune.py` reaches the same conclusion: "a memo
lost to a restart would do exactly that, so any thinking is a hard stand-down".) The share of sessions
that use thinking is not measurable here (the store has no such flag), so the reachable population is
smaller than the tier arithmetic suggests. **Inferred.**

### (c) Block types, and the keep-set. Observed for the wire, inferred for what a harness puts in them.

An Anthropic request holds `system`, `tools` and `messages`; message content blocks are `text`,
`tool_use`, `tool_result`, `thinking`, `redacted_thinking`, `image`, `document`. The wire has **no
marker** for a "history summary" or a "memory record": a compaction summary is a user text block and a
memory record is a `<system-reminder>` text block. So v1 can identify exactly one spec block type, the
`tool_result`, and keeps the other two.

The keep-set (never touched): `system`, `tools`, the first user message, the last 12 messages, a
result that is an error, a result with no matching `tool_use`, a result holding an image or document, a
block with its own `cache_control`, a block containing the literal `cheaper:keep`, a result of a tool
named in `CHEAPER_RESIZE_KEEP_TOOLS`, a result under 1,500 characters. A candidate is **replaced in
place** by a one-line pointer, never removed, so `tool_use`/`tool_result` pairing and role alternation
survive.

The value rule. Density is 0.30 x 0.5^(age in messages / 20); a block is eligible when its density is at
most a per-model threshold, `0.11 + 0.05 x (premium - 1)` (0.16 for a 2x tier, 0.31 for haiku-5-5's
5x), multiplied by `1 + session spend / $5` and capped at 0.45. At spend 0 a 2x-tier model holds back
results younger than about 19 messages; spend widens that. A test shows the threshold binding (eligible
11 of 15, so it drops nothing) and a rising spend admitting the rest. These are starting values, not
measured optima.

What this misses: a large old result the model still depends on (it is replaced, the model may run the
tool again, which costs more); an open decision whose evidence is an old result. "Open decision" has no
detector: assistant and user text are never dropped, which protects a decision stated in text, not one
resting on a tool result.

### (d) The session-spend source and the session id. Observed.

`messages()` reads the session from `x-session-id` (`app.py:1034`) and it can be `""`. The gateway's own
ledger has 94 decision rows and **none carries a session id**. Nothing in `cli/src` or `cli/test` sets
that header (`grep -rln x-session-id cli/src cli/assets/gateway/app cli/test` finds only `app.py`; a
control for another header in the same file found 3 hits). That the harnesses do not send it is
**inferred** from the 0 of 94. A layer that needs a per-session memo therefore stands down with
`no_session`, as hoist and delta do.

The ledger holds per-session dollars (`Metrics.summary(session=...)`), but `apply_more` receives `session`
and `record_event` only, not `Metrics`, so the seam cannot read it. The layer sums the priced spend of the
calls it sees, from `post_usage`, in process. That resets on a restart and counts only this gateway's
traffic; the "tighten as spend rises" rule is a rule on that number.

### (e) How many real requests exceed any model's `over`? Measured.

`scripts/resize_ceiling.py --summary`, through heavy-run on this Mac's event store (137,755 priced
Claude Code calls from 645k log lines folded the way `traffic_analysis` folds them; Codex rows are
excluded because their usage is estimated):

| quantity | value |
|---|---|
| priced calls / total spend | 137,755 / [amount omitted] |
| calls on a model with a long-context tier | 13 (0.01%), all `gpt-6-astra` (over 272,000, largest 214,492) |
| calls over the threshold, premium paid | **0**, $0.00 |
| calls on a haiku id | 43, all `claude-haiku-4-5` (no tier in the catalog); `claude-haiku-5-5`: 0 |
| served models | `claude-opus-5` 107,806; `claude-sonnet-5` 16,882; `claude-opus-4-8` 8,294; `claude-fable-5-1` 3,935; `gemini-3.8-flash` 779 |

Prompt-size exposure (any served model; what could hit a tier at that size):

| prompt over | calls | share of calls | spend | share of spend |
|---|---|---|---|---|
| 100,000 (haiku-5-5's tier) | 132,575 | 96.24% | [amount omitted] | 98.79% |
| 200,000 (Gemini, Grok) | 90,503 | 65.70% | [amount omitted] | 82.37% |
| 272,000 (GPT) | 64,432 | 46.77% | [amount omitted] | 69.49% |

The what-if: the SAME tokens priced as if `claude-haiku-5-5` had served each call (132,575 calls over
its tier, premium [amount omitted], median share to shed 62.29%), by the share of the prompt that would have to
go to get back under 100,000:

| shed at most | calls | cliff premium | gross saving | net of rewrite (a floor) |
|---|---|---|---|---|
| 2% | 196 | [amount omitted] | [amount omitted] | -[amount omitted] |
| 5% | 545 | [amount omitted] | [amount omitted] | -[amount omitted] |
| 10% | 1,175 | [amount omitted] | [amount omitted] | -[amount omitted] |
| 20% | 2,563 | [amount omitted] | [amount omitted] | -[amount omitted] |
| 30% | 9,223 | [amount omitted] | [amount omitted] | [amount omitted] |
| 50% | 42,072 | [amount omitted] | [amount omitted] | [amount omitted] |
| 100% | 132,575 | [amount omitted] | [amount omitted] | [amount omitted] |

"Gross" ignores the cache rewrite the drop causes; "net of rewrite" charges it on every call, but it is
one-time per fire, so the truth is between the two. Small sheds lose money net, which is why the layer
needs a net gate. Whether 30% of a real prompt is removable is not known.

The gateway's own ledger (`~/.cheaper/metrics.db`, 94 rows from 2026-08-06): five served ids
(`gpt-4o-mini` 31, `claude-haiku-4-5` 31, `claude-opus-4-6` 30, `gpt-4o` 1, `claude-opus-4` 1), none a
tiered model, three rows over 100,000. No `layer_events` rows at all.

**Observation for the decide-path owner, not acted on:** the router's haiku target is a model whose price
steps 5x at 100,000 tokens, and 96% of real prompts are over that. Whether the router's price comparison
accounts for it was not read; it is not this layer's to change.

## 3. Spec premises that fail

1. **"Estimate the cost of each candidate block against the model's current pricing tier."** The tier
   does not price a block; it reprices the whole call. The decision is about a SET of blocks and one
   boundary, not a per-block value threshold. A per-block "cost over value" rule has no cliff in it and
   would drop blocks that leave the call over `over`, which loses money on a warm cache.
2. **"Models with long-context pricing charge significantly more per token beyond certain thresholds."**
   Per token beyond: no. Per token everywhere, once over: yes (a cliff).
3. **"History summary, tool result, memory record."** Only the `tool_result` is identifiable on the wire.
4. **"The threshold can be tightened as the session's cumulative spend rises."** The spend source is not
   reachable from the seam; the layer keeps its own in-process sum.
5. **"All resize decisions are logged with tokens and dollars saved."** `record_layer_event` values
   `dollars_avoided` as avoided tokens times one rate of the served model. A cliff saving is a repricing
   of the remaining tokens and the output, so that column would misstate it. The stage PR adds an
   optional explicit `dollars_avoided` argument; this PR logs the net estimate in the event detail.
6. **Reach.** The seam is Anthropic-only; one Anthropic model has a tier; it served no calls; and the
   median call over that tier would have to shed 62% of its prompt. Ceiling: $0 realised, at most about
   [amount omitted] gross on a routing and removability assumption nobody has verified.

## 4. Overlap with work already landed or in flight

* **Trim (`layers.py`, landed):** asks the provider to clear old tool results at `trigger: input_tokens`,
  default 100,000 (`DEFAULT_TRIGGER_TOKENS`, `layers.py:61`), keep 3, `clear_at_least` 20,000. That is the
  same number as haiku-5-5's `over`. For tool results on that one model, provider-native clearing at the
  cliff is a safer actuator than a gateway rewrite: it never counts as a change to the thinking prefix.
  Whether the provider judges the tier on the tokens before or after clearing is **unverified**. The
  resize stage adds no new drop when `context_management` is on the body. What resize adds is the net
  accounting, the keep-set and the memo.
* **`layer-prune-97cba8`** (`importance_prune.py`, untracked when read, nothing on `origin/dev`): scores
  whole exchanges against the current request and acts only on a COLD cache, replaying its prune from a
  memo. It rewrites history too, so the two must not both be on for a session until someone measures them
  together; neither knows about the other.
* **Batch C `branch_prune`:** drops abandoned branches only (`layers-c-survey.md`).
* **`layer-quota-d2d98f`** has uncommitted edits to the same registration files (`layer_kit.LAYERS`,
  `features.py`, two tests); expect a keep-both conflict.

## 5. Not measured, and why

Block sizes and types in real request bodies (the store holds none; reading harness transcripts is not
done here); the share of sessions that use thinking; the calibration of tokens per character on real
history (the layer measures it per session from provider usage, in shadow first); whether the provider
judges the tier before or after its own context clearing.
