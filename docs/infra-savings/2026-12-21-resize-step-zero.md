# Layer 1 (resize): step zero

Spec: `docs/infra-savings/2026-12-21-unique-layers-spec.md` section 1. Survey:
`docs/infra-savings/2026-12-21-unique-layers-survey.md`. Written 2026-12-21 against `origin/dev`
`541bb6c` (the branch was merged with it at `79caf6b`). **Observed** means read on that tree or
measured on this Mac's real ledger. **Inferred** means not checked, and is labelled where it is used.

## 1. The answer first

**On this ledger the layer's ceiling is $0.** Of 137,755 priced Claude Code calls ([amount omitted]), 13
ran on a model that has a long-context tier (`gpt-6-astra`, tier at 272,000, largest prompt
214,492) and none of them crossed it. No call ran on `claude-haiku-5-5`, the one Claude model with a
tier. The layer stays off. The library is built, tested and shadow-capable so the question can be
re-asked on real request bodies, which the ledger cannot show (it holds tokens, not content).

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

A second constraint that the spec does not mention. **Observed** (`six-layer-feasibility.md`
section 4, "Preserved-thinking prefix check"): the provider fails a request whose earlier message
changed after a thinking block was produced (400 on some models, invalid thinking billed on
others); provider-side context editing never counts as a change. So a gateway-side rewrite is unsafe
on any request that asks for thinking or carries a thinking block, and the layer skips both. Claude
Code uses thinking in many sessions; the share is not measurable here (the store has no such flag), so
the reachable population is smaller than the tier arithmetic suggests. **Inferred.**

### (c) Block types, and the keep-set. Observed for the wire, inferred for what a harness puts in them.

An Anthropic request holds `system`, `tools` and `messages`; message content blocks are `text`,
`tool_use`, `tool_result`, `thinking`, `redacted_thinking`, `image`, `document`. The wire has **no
marker** for a "history summary" or a "memory record": a compaction summary is a user text block and a
memory record is a `<system-reminder>` text block. So v1 can identify exactly one spec block type, the
`tool_result`, and keeps the other two.

The keep-set (never touched): `system`, `tools`, the first user message, the last 12 messages, a
result that is an error, a result with no matching `tool_use`, a result holding an image or document, a
block with its own `cache_control`, a block containing the literal `cheaper:keep`, a result of a tool
named in `CHEAPER_RESIZE_KEEP_TOOLS`, a result under 1,500 characters, and every request that holds a
thinking block. A candidate is **replaced in place** by a one-line pointer, never removed, so
`tool_use`/`tool_result` pairing and role alternation survive.

What this misses: a large old result the model still depends on (it is replaced, the model may run the
tool again, which costs more); an open decision whose evidence is an old result. "Open decision" has no
detector: assistant and user text are never dropped, which protects a decision stated in text, not one
resting on a tool result. The constants are starting values, not measured optima.

### (d) The session-spend source. Observed.

`messages()` reads the session from `x-session-id` (`app.py:1034`) and it can be `""`. The ledger holds
per-session dollars (`Metrics.summary(session=...)`), but `apply_more` receives `session` and
`record_event` only, not `Metrics`, so the seam cannot read it. The layer therefore sums the priced
spend of the calls it sees, from `post_usage`, in process. That resets on a restart and counts only this
gateway's traffic; the "tighten as spend rises" rule is a rule on that number.

### (e) How many real requests exceed any model's `over`? Measured: none that could be repriced.

`scripts/resize_ceiling.py --summary`, run through heavy-run on this Mac's event store (137,755 priced
Claude Code calls, 645k log lines folded the way `traffic_analysis` folds them; the Codex rows are
excluded because their usage is estimated):

| quantity | value |
|---|---|
| priced calls / total spend | 137,755 / [amount omitted] |
| calls on a model with a long-context tier | 13 (0.01%) |
| calls over the threshold | **0** |
| premium paid for crossing | $0.00 |
| the 13 calls | `gpt-6-astra`, over 272,000, largest prompt 214,492 |
| calls on `claude-haiku-5-5` | 0 |

The same script reports the prompt-size exposure, what the cliff would cost if a call of that size were
served by a tiered model:

| prompt over | calls | share of calls | spend | share of spend |
|---|---|---|---|---|
| 100,000 (haiku-5-5's tier) | 132,575 | 96.24% | [amount omitted] | 98.79% |
| 200,000 (Gemini, Grok) | 90,503 | 65.70% | [amount omitted] | 82.37% |
| 272,000 (GPT) | 64,432 | 46.77% | [amount omitted] | 69.49% |

The prompts are served by `claude-opus-5`, `claude-sonnet-5`, `claude-opus-4-8` and `claude-fable-5-1`,
none of which has a tier in the catalog. So the cliff is real in the price table and absent from the
traffic: the sensitivity table (calls that must shed at most 2% to 100% of the prompt to get back under)
is zero in every row. **Observation for the decide-path owner, not acted on:** 96% of real prompts are
over haiku-5-5's tier, so a request routed there pays the 5x sheet on all of it. Whether the router's
price comparison accounts for that was not read; it is not this layer's to change.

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
6. **Reach.** The seam is Anthropic-only; one Anthropic model has a tier; it served no calls. Ceiling $0.

## 4. Overlap with work already landed or in flight

* **Trim (`layers.py`, landed):** asks the provider to clear old tool results at `trigger: input_tokens`,
  default 100,000 (`DEFAULT_TRIGGER_TOKENS`, `layers.py:61`), keep 3, `clear_at_least` 20,000. That is the
  same number as haiku-5-5's `over`. For tool results on that one model, provider-native clearing at the
  cliff is a safer actuator than a gateway rewrite: it never counts as a change to the thinking prefix.
  Whether the provider judges the tier on the tokens before or after clearing is **unverified**. The
  resize stage stands down when `context_management` is on the body, as the cache layers do. What
  resize adds is the net accounting, the keep-set and the memo.
* **`layer-prune-97cba8`:** `scripts/prune_ceiling.py` (uncommitted when read, nothing on `origin/dev`)
  measures the cold-call pool for importance-weighted history pruning. That is the slope regime, which
  this layer does not act in.
* **Batch C `branch_prune`:** drops abandoned branches only (`layers-c-survey.md`).

## 5. Not measured, and why

Block sizes and types in real request bodies (the store holds none; reading harness transcripts is not
done here); the share of sessions that use thinking; the calibration of tokens per character on real
history (the layer measures it per session from provider usage, in shadow first).
