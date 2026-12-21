# Layer 4, `nonllm_compress`: shorten a large tool result once, then keep it shortened

Spec section 4. Step zero and the premise table: `2026-12-20-layer-nonllm-compress-feasibility.md`.
Default **off**. `shadow` records what it would do and changes nothing. **Do not switch it on**
until the shadow counters show eligible calls: on the only traffic measured, it would stand
down on every call (below).

## What changed

| File | Change |
|---|---|
| `cli/assets/gateway/app/nonllm_text.py` (new) | The pure text rules: head, tail and error-looking lines, an explicit marker, a 25% saving floor, a 4,000-character (1k-token) floor. No clock, no state. |
| `cli/assets/gateway/app/nonllm_compress.py` (new) | The planner, the kept decisions, the stand-downs, the miss signal, `pre_forward` and `post_usage`. |
| `cli/assets/gateway/app/more_layers.py` | One stage after the cache layers and before budget; `nonllm_compress` in `ESTIMATED_LAYERS`; a per-layer row basis; an optional `sums` dict a layer can hand the counters; an optional `row` dict merged into the row's detail. Existing layers' rows are unchanged. |
| `layer_kit.py`, `features.py` | The name in `LAYERS`; a Features-tab row (`CHEAPER_LAYER_NONLLM_COMPRESS`). |
| `scripts/tool_result_share.py` (new) | A sanitizer that measures tool-result sizes in raw transcripts and emits only counts. |
| tests | 5 new files plus a fixtures module, and two one-line pins updated (`test_features.py` `LIVE`, `test_layers_endpoint.py` `estimated_layers`). |

No edit to `app.py`, `router.py`, `decide` or any `fingerprints_*`. The seam already existed
(`app.py:1084` calls `more_layers.apply_more`), so there is **no decide-path patch**.

## Why it is shaped this way

The client re-sends every original tool result on every turn, and the provider matches a
byte-identical prefix. On Fable and Mythos 5.1+, Opus 5.5, Sonnet 5.5 and Haiku 5.5 it also checks
the prefix against what the model saw when it wrote its reasoning, and a changed earlier message
fails the request (provider docs, "Change tools or instructions without failing the prefix check").
So a result may be shortened only the first time it is sent, and the same bytes must go out every
time after. The layer therefore:

1. decides a block only when it is in the **last user message**, and keeps the decision by
   `tool_use_id` plus a digest of the text (process memory; ids, digests, names and counts, never text);
2. re-produces the shortened text from the original on every later request: a pure function;
3. never decides a block it first meets in the history;
4. **stands down** on a thinking-checked model unless `thinking` is explicitly disabled and no
   thinking block is in the body (an unrecognised model id counts as checked), on a body that
   carries `context_management`, and for any provider but Anthropic;
5. never shortens an error result, a result with a non-text block or a `cache_control` on an inner
   block, anything under 4,000 characters, or a tool on the full-fidelity list (`Read`, `Edit`,
   `MultiEdit`, `Write`, `NotebookEdit`, `TodoWrite`, plus `CHEAPER_NONLLM_FULL_TOOLS`).

## The miss signal, defined exactly (an inference, labelled)

The model cannot ask the gateway for the full result, so a "compression miss" is **inferred**: a
tool result whose `tool_use` has the same tool name and input digest as a `tool_use` whose result
this layer shortened earlier. That result is passed through whole (the marker told the model to
re-run the call), counted once against the tool, and the tool is switched off when it has at least
20 shortened results and more than 10% misses. A legitimate re-run (running the tests twice) counts
too, so the rate errs high and the switch errs off. The switch-off lives in process memory.

## What was measured, and what the layer would have saved (offline)

`scripts/tool_result_share.py --shorten` ran the layer's own text rules in memory on every large
result in a sample and kept only lengths. Sample: the 300 most recently modified transcript files
of the last 14 days, read 2026-12-21 (27,145 distinct API calls, 13.03 billion prompt tokens;
the owner's own sessions). The step-zero table used an earlier read of the same window
(24,109 calls); the shares agree to within two points.

| Measure | Value |
|---|---|
| Large results (4,000+ characters) re-sent in history, as a share of billed prompt tokens | at most **7.8%** (upper bound) |
| Of that, `Read` (full fidelity, never shortened) | 517 M of 1,021 M tokens |
| Of that, `Bash` | 428 M; the rules would remove 165 M (38.6%) |
| Characters the rules remove from the shortenable results, as a share of billed prompt tokens | at most **1.6%** (upper bound, tokens at 4 characters each) |
| That, valued at the cache-read rate (cache reads are 98.2% of input tokens and 76.3% of input spend) | at most about **1.3% of input spend** (estimate: 1.6% x 76.3 / 98.2) |
| Calls on a thinking-checked model | **all of them** (0 on a model without the prefix check) |
| Calls the layer could therefore have acted on | **0 in this sample**, unless a request had `thinking` explicitly disabled, which a transcript does not record |

So the figure to quote is **"at most 1.3% of input spend, and none of it reachable on this
traffic"**. It is an upper bound for three reasons (the transcript keeps the original output and
the harness may already clear old results; the saving assumes every history token is a cache
read at its observed average; the stand-downs remove the rest) and an estimate for one (four
characters per token). It is not a measurement of any request the gateway served.

## What the layer records, and how to read it

* `on`: one `layer_events` row per request that shortened a result, only when the provider
  reported usage. `tokens_avoided` is the characters removed over four: a result decided in this
  request counts in full (fresh-input rate); one decided earlier and re-sent counts at 0.1 when the
  provider reported a cache read in the same response, else in full. Basis `compress_est_chars_div_4`;
  tokens and dollars stay out of the routing savings. The row's detail names the tools and the weight.
* `shadow`: no saving row. `GET /api/v1/layers` shows `counters.more`:
  `nonllm_compress.shadow` (requests it would have changed), `.skip:thinking_checked_model` and the
  other skip reasons (how much traffic is eligible at all), and
  `nonllm_compress.sum.est_tokens_would_avoid`, `.sum.blocks_new`, `.sum.misses`.
* To measure: set `CHEAPER_LAYER_NONLLM_COMPRESS=shadow`, send traffic, and read the ratio of
  `.shadow` to the sum of `.shadow` and every `.skip:*`. If it is near zero the layer has nothing to do.

## Limits and what is not verified

* Process memory only: after a restart the first request sends a shortened block whole once (a
  cache rewrite on a model without the prefix check), and the per-tool switch-off is forgotten.
* Changing `CHEAPER_NONLLM_FULL_TOOLS` mid-conversation affects only blocks decided afterwards.
  **Turning the layer off in any way (mode `off` or `shadow`, `CHEAPER_LAYERS_DISABLE`, the
  `x-cheaper-layers-off` header) sends every block it had shortened whole again**: the earlier
  bytes change once, a cache rewrite on a model without the prefix check. That is what a kill
  switch means here; switch at a session boundary when you can.
* A change to `nonllm_text` that alters its output is a prefix change for every live session.
  `VERSION` is in the marker; bump it, and expect one cache rewrite per session.
* **Not verified:** any real provider call; the quality effect of the shortening (nothing measures
  whether the next step still succeeds); the share of eligible traffic anywhere but the owner's
  sessions; the `thinking` parameter of the sampled requests; that no model id outside the pattern
  runs without the check (an unknown id is treated as checked, so the error is toward standing down).
* The stand-down on checked models is the provider's own advice ("shorten a tool result before you
  first send it") applied conservatively. It is not a measured failure: no request was sent to the
  provider with a changed history.
