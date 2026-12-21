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

1. decides a block only when it is in the **last user message**, and keeps the decision under a
   digest of the `tool_use_id` AND the text, with the output shape it had (a str stays a str).
   Two conversations that reuse an id with different output never share a decision. The store is
   process memory: digests, tool names and counts, never text, and bounded (entries, key size and
   tool names; evictions are counted);
2. stages every decision while the request is planned and commits it only after the new body has
   been built, so a fault can never leave a decision on record for a request that went out whole;
3. re-produces the shortened text from the original on every later request (a pure function), and
   never decides a block it first meets in the history;
4. **stands down** on a thinking-checked model unless `thinking` is explicitly disabled and no
   thinking block is in the body (an unrecognised model id counts as checked), on a body that
   carries `context_management`, for any provider but Anthropic, and when the body holds more than
   3,000,000 characters of tool-result text (a latency valve; the history only grows, so a
   conversation stays down);
5. never shortens an error result, a result with a non-text block, with any inner key but `type`
   and `text`, or with a `cache_control` on an inner block, anything under 4,000 characters, or a
   tool on the full-fidelity list (`Read`, `Edit`, `MultiEdit`, `Write`, `NotebookEdit`, `TodoWrite`,
   plus `CHEAPER_NONLLM_FULL_TOOLS`).

The shortening keeps the first 40 and the last 40 lines and up to 40 error-looking lines from the
middle (errors before warnings; with more errors than slots, the first and the last of them), and
the marker says how many were kept of how many. It tells the model "if running the same call again
is safe, re-run it for the full output; otherwise run a narrower read-only command": a `terraform
apply` or a `git push` is not safe to repeat, and `Bash` is where most large results come from.

## The miss signal, defined exactly (an inference, labelled)

The model cannot ask the gateway for the full result, so a "compression miss" is **inferred**: a
tool result whose `tool_use` has the same tool name and input digest as a `tool_use` whose result
this layer shortened earlier **in the same conversation** (the session header plus the first
message). That result is passed through whole, counted once against the tool, and every later repeat
of that call in the conversation is passed through whole too, uncounted. The tool is switched off
when it has at least 20 shortened results and more than 10% misses (the counts halve past 400, so
old history cannot pin the rate). Two identical calls in one request are not a miss of each other.
A legitimate re-run (running the tests twice) counts too, so the rate errs high and the switch errs
off. The switch-off lives in process memory, is counted (`nonllm_compress.sum.tools_disabled`), and
lasts until a restart or `State.reset_tool`.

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
characters per token: low for code and logs, which tokenize at three or fewer, but it can be HIGH
for output that is mostly whitespace, dashes or table rules). It is not a measurement of any
request the gateway served. (The sanitizer now reports only built-in tool names and buckets every
MCP tool as `mcp`; the per-tool figures above were read before that change and name only `Read` and
`Bash`, which are built in.)

## What the layer records, and how to read it

* `on`: one `layer_events` row per request that shortened a result, only when the provider
  reported usage. `tokens_avoided` is the characters removed over four: a result decided in this
  request counts in full (fresh-input rate); one decided earlier and re-sent counts at 0.1 when the
  provider reported a cache read in the same response, else in full. Basis `gross_est_chars_div_4`:
  it is GROSS, the cost of a re-run after a miss is not netted (the row's detail carries `misses`,
  `gross: true`, the tools and the weight). Tokens and dollars stay out of the routing savings.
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
* Latency: the work is synchronous on the request path and scales with the tool-result text in the
  body (a fresh reviewer's probe measured about 35 to 40 ms per megabyte before the valve existed,
  161 ms for 4.1 MB). The 3,000,000-character valve keeps it inside the 200 ms budget; the unit
  test pins a 40-step conversation far under it. A per-digest memo would cut it further and is not built.
* `Bash` output is most of what could be shortened, and a command such as `terraform apply` or
  `git push` must not be run twice. The marker says so, but a model can ignore it; add such tools
  to `CHEAPER_NONLLM_FULL_TOOLS`, or leave the layer in shadow.
* A sibling library, `array_trunc` (shortens one JSON array in a tool result), is registered and
  not wired. If it is wired later, the two edit the same blocks and need an agreed order.
* A change to `nonllm_text` that alters its output is a prefix change for every live session.
  `VERSION` is in the marker; bump it, and expect one cache rewrite per session.
* **Not verified:** any real provider call; the quality effect of the shortening (nothing measures
  whether the next step still succeeds); the share of eligible traffic anywhere but the owner's
  sessions; the `thinking` parameter of the sampled requests; that no model id outside the pattern
  runs without the check (an unknown id is treated as checked, so the error is toward standing down).
* The stand-down on checked models is the provider's own advice ("shorten a tool result before you
  first send it") applied conservatively. It is not a measured failure: no request was sent to the
  provider with a changed history.
