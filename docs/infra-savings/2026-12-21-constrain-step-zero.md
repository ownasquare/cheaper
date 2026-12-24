# Layer 2, constrained decoding (`constrain`): step zero and decision

Date: 2026-12-21. Lane: layer 2 of the unique-layers set (`docs/infra-savings/2026-12-21-unique-layers-spec.md`,
section 2; survey section 4, premise 2). Phase two: this lane ends at a feasibility result and wires nothing.
Base: `origin/dev` `eff7b99` when the code was read.

Labels: **observed** = read or run in this lane, with the place named. **inferred** = follows from observed
facts, no control run. **unverified** = not checked. Provider facts were read from the provider's own docs
(platform.claude.com, through the docs connector) on 2026-12-21, not recalled. No model call was made.

## 0. Result

| | |
|---|---|
| **Decision** | **No-go as specified. The layer stays off, and nothing is wired.** |
| Why, in one line | The gateway sees streamed text, not logits, so "suppress invalid tokens" cannot be done; the provider already does constrained decoding itself for callers who ask; and on the owner's real traffic the only tokens a stream-side detector could ever save, those after the last grammar-valid token, are **0 of 28,973** tool-call turns and **about 0.0065 % of output tokens** overall. |
| Ceiling, measured | Output is **9.8 %** of spend. Of all output tokens, the savable part is **0.0065 %**, so the ceiling is about **0.0006 % of spend**. A seam is worth reviewing only above about 1 % of spend (my bar, not the owner's), roughly **1,500 times** more than this. |
| What ships | A read-only measurement script (`scripts/constrain_measure.py`) with 23 tests and a mutation check, the evidence it produced, and this doc. No `constrained_decode.py`, no `LAYERS` entry, no `Feature` row (section 6 says why and gives the row to add if the layer is ever revived). |
| What this does not say | That structured output is worthless. It says a **watching** layer, one that reads a stream it cannot steer, has nothing to save. The request-side route (provider structured outputs) is a different layer and belongs to `structured_output` (section 5). |

## 1. The spec's premises, one by one

Section 2 of the spec: "apply a local grammar or finite-state constraint during streaming. Invalid tokens
are suppressed or the stream is steered back onto the grammar."

| # | Spec premise | What I found | Verdict |
|---|---|---|---|
| 1 | Invalid tokens can be suppressed locally | **Observed:** the stream is relayed byte for byte: `async for chunk in upstream.aiter_raw(): sniffer.feed(chunk); yield chunk` (`app.py:1430-1432`), and the sniffer only reads `message_start`, `message_delta`, `content_block_start`, `content_block_delta` and `message_stop` events (`app.py:1301-1354`). There is no decoder, no logits and no sampling step in the gateway. **Observed:** the provider's Create a Message reference lists 17 top-level request parameters (section 3.1) and none gives token-level control; `logprobs`, `logit_bias` and `logit` match 0 times in its 4,819 lines, with `stop_sequences`, `tool_choice`, `output_config` and `max_tokens` matching as positive controls. | **Fails.** Not possible from a proxy. |
| 2 | The stream can be "steered back onto the grammar" | **Inferred from 1:** the only steering a proxy has is to cancel and re-ask, which bills the cancelled generation and the second call. | **Fails.** A second billed call is a cost, not a saving. |
| 3 | There are "task classes that already prefer structured output" | **Observed:** `task_class.py:28-36` defines `summarize`, `explain`, `review`, `code_fix`, `code_gen` and `default`. Every one is free text or code; none says an answer is a label, an object or a form. The brief asked me to take classes from this file, and none has a grammar. | **Fails.** No class to constrain. |
| 4 | A "high historical success rate under constraint" can gate it | **Observed:** the sniffer reads usage from `message_delta` and never reads a stop reason or a conformance outcome (`app.py:1323-1330`), so no success rate can be learned. The sibling doc `structured_output` reaches the same finding independently. | **Fails.** No signal to gate on. |
| 5 | Models "emit filler tokens before and after the required structure" | **Observed:** measured on real assistant turns in section 4. Before the structure: in tool-call turns, text ahead of the first tool call is common (25.1 % of turns) but is 0.81 % of output tokens, and it is generated **before** any grammar-valid token, so a watcher cannot save it. After the structure: **none** in 28,973 tool-call turns, because a tool call ends the turn. | **Mostly fails.** The filler exists only where it cannot be saved. |
| 6 | The expensive model "emits fewer total tokens for the same valid result" | **Observed:** the only locally savable tokens are those after the last valid token. Measured at 1,859 estimated tokens in 28.5 million (0.0065 %). | **Fails on size.** |
| 7 | Savings logged as `tokens_avoided` and `dollars_avoided`, p95 under 200 ms | **Not applicable:** nothing is built or wired, so there is nothing to log or time. A detector over `text_delta` would be a linear scan; its latency was not measured. | **Unverified.** |

## 2. What the gateway can reach (observed, `origin/dev` `eff7b99`)

| Place | What a layer can do there | Owner |
|---|---|---|
| `more_layers.apply_more`, called from `messages()` | Change the **request** body before the call. Anthropic family only. | Layers 1 and 5 of this set; the `structured_output` sibling would stage here. |
| `_SseUsageSniffer` in `_forward` (`app.py:1248-1368`) | **Read** each streamed event after it is relayed. It has no cancel. The shipped `layers.ShadowSentinel` is its one consumer (`app.py:1281`, `1339-1347`). | Handler code: board rule 1, decide-path owner. |
| `_forward` itself (`app.py:1382-1455`) | Close the upstream connection early (the only way to stop a hosted model). | Handler code: board rule 1. |

The gateway never reads `output_config`, `tool_choice`, `stop_sequences` or `strict` (0 matches for
those names across `cli/assets/gateway/app/*.py`; the one hit for the pattern group is `samesite="strict"`
in `auth.py:455`, which shows the pattern works). It forwards the caller's body, so a caller who sends a
grammar field already gets the provider's behaviour with no layer involved.

## 3. What the provider already offers (observed in its docs, read 2026-12-21)

### 3.1 The request, enumerated

The Create a Message reference lists these top-level body parameters, and no others: `max_tokens`,
`messages`, `model`, `cache_control`, `container`, `diagnostics`, `inference_geo`, `metadata`,
`output_config`, `service_tier`, `speed`, `stop_sequences`, `stream`, `system`, `thinking`, `tool_choice`,
`tools`. That is the whole surface. Nothing in it exposes token probabilities or a token ban list, and the
sampling parameters are gone on newer models. The one place a grammar enters is `output_config.format`.

### 3.2 The four things the brief asked about

| Offer | What the docs say | Consequence for this layer |
|---|---|---|
| **Structured outputs** (`output_config.format`, `type: json_schema`) | The provider compiles the schema into a grammar and the response is guaranteed schema-valid, with no retries needed for a schema violation. The text block holds only the JSON. It applies to the final text, not to tool calls or thinking. Costs: the first request with a schema pays grammar compilation; the model receives an extra system prompt about the format (input tokens); **changing `output_config.format` invalidates the prompt cache for that thread**; not compatible with citations or prefill; parse only when `stop_reason` is `end_turn`, since a refusal or `max_tokens` can end an unconforming reply. | This **is** constrained decoding, done where the logits are. A local layer cannot add to it. Where it is used, filler before and after the JSON is already gone. |
| **Strict tool use** (`strict: true`) | Same grammar pipeline, for tool names and inputs. | Same: nothing left to constrain. |
| **`tool_choice` forced** (`tool` or `any`) | A forced response begins with the `tool_use` block, with no explanation first. **A 400 error** on Fable 5.1 and 5.2, Mythos 5.1 and 5.2, **Opus 5.5 and Sonnet 5.5**; accepted on other models; errors with manual extended thinking. Changing `tool_choice` between requests invalidates cached messages. | Removes the "before" text, but not on the models this gateway mostly routes to, and it costs cache. A request-side choice, not a stream-side one. |
| **Prefill** (a final assistant message) | Accepted only on Claude 4.5 and earlier models; **a 400 on every other model**. Not allowed together with structured outputs. The docs' own alternatives are structured outputs, or a system prompt, which unlike a prefill does not guarantee how the response starts. | Not available for the current models. |
| **`stop_sequences`** | Custom strings that make the model stop; `stop_reason` becomes `stop_sequence`. For a closing delimiter such as `}` it would fire on the first nested brace (so a marker has to be agreed in the prompt: that is what `structured_output` plans). | A request-side field. Whether the matched text comes back, and whether its tokens are billed, I did not verify. |

The docs also say, in plain terms, that when tools are used the model often explains what it is doing
before it calls a tool, and they present that as the natural style, not a defect. That commentary is the
"before" text measured in section 4.

## 4. What was measured on real traffic

Two populations, both the owner's own Claude Code usage on this Mac, because the gateway has served almost
nothing itself (`~/.cheaper/metrics.db` holds 94 rows from about one day in August, per the step-one doc), so
there is no gateway-served text to shadow. Neither population is representative of other Cheaper users.

### 4.1 The ceiling, from the ledger (`constrain_measure.py ledger --since 2026-08-01`)

Source: `~/.cheaper/events`, folded through the product's own `store.fold`; same population as the step-one
traffic doc (137,749 Claude Code calls, provider-reported usage, 2xx), which this run reproduces: mean output
876 tokens per call, output 9.82 % of spend. Dollars are list-price equivalents from the catalog, not billed.
It holds tokens and dollars, never text, so it can bound the question but not answer it.

| Output tokens per call | Calls | Share of calls | Share of total spend |
|---|---|---|---|
| 0 to 8 | 10,215 | 7.4 % | 0.002 % |
| 9 to 32 | 3,187 | 2.3 % | 0.004 % |
| 33 to 128 | 3,832 | 2.8 % | 0.025 % |
| 129 to 512 | 52,580 | 38.2 % | 1.18 % |
| 513 to 2,048 | 55,969 | 40.6 % | 4.47 % |
| over 2,048 | 11,966 | 8.7 % | 4.14 % |
| **all** | **137,749** | 100 % | **9.82 %** |

- A label or a short JSON object lives in the short buckets. Calls of 128 tokens or fewer are **12.5 % of
  calls and 0.031 % of spend**; of the 17,234 of them, 11,884 ran on Opus, 5,006 on Sonnet and 7 on Haiku. They
  are short agent turns on the main models, not a cheap-model classification stream.
- Even if **every** token of every call up to 512 were removable, the ceiling would be **1.2 % of spend**. That
  treats a whole answer as filler, which no constraint achieves.
- Half of all calls (68,957) are sub-agent calls.

### 4.2 The filler itself, from assistant turns (`constrain_measure.py transcripts`)

The harness's own session transcripts hold the text. The reader is a sanitizer in the sense of the secret-safe
rule: it opens only `assistant` lines, keeps per response the order and character count of its blocks, and emits
counts only; the tests plant a sentinel string in every block kind and assert it never reaches the output.
Sample: **335 transcript files, 2.0 GB (the byte cap; 65 more files were skipped over it), the newest within 30
days, 70,310 assistant lines, 31,485 API responses, 28.5 million output tokens** (mean 906 per response, close
to the ledger's 876). Responses are merged by `message.id`.

A response is split around its **grammar-valid span**: the tool-call blocks of a tool-call turn, or the first
JSON object (or array of two or more) in a text-only turn. Text ahead of the span is **pre**, text after it is
**post**. Pre was generated and billed before the first valid token, so a stream watcher cannot save it. Post
is the only thing a watcher could save, by closing the stream at the end of the span.

| Class | Responses | Share | Carry any pre | Carry any post | Pre, est. tokens | Post, est. tokens | Pre / all output | Post / all output |
|---|---|---|---|---|---|---|---|---|
| tool call (any tool use) | 28,973 | 92.0 % | 25.1 % | **0 %** (0 of 28,973) | 232,114 | **0** | 0.814 % | **0 %** |
| prose with no JSON value | 2,505 | 8.0 % | n/a | n/a | n/a | n/a | n/a | n/a |
| JSON value inside prose | 6 | 0.019 % | 100 % | 100 % | 1,157 | **1,859** | 0.004 % | **0.0065 %** |
| JSON value and nothing else | 0 | 0 % | | | | | | |
| no visible text | 1 | | | | | | | |

Token figures are characters divided by 4, the same coarse estimate the shipped sentinel uses.

- **After the last valid token there is nothing to save.** A tool-call turn ends at its last tool call (inferred:
  the model stops after emitting it), and none of 28,973 had text after it. The one place post text exists is six replies
  where a JSON snippet sits inside an explanation, and those overstate filler: the surrounding prose is
  usually what the reader asked for, and a fenced snippet counts its fence markers.
- **Before the first valid token there is some text, and no watcher can touch it.** 25.1 % of tool-call turns
  (27.3 % on the main thread, 4.4 % in sub-agents) begin with a sentence of narration, 0.81 % of all output
  tokens. Removing it would need a request-side instruction. It is user-visible progress text, and even if
  it all went, it is 0.08 % of spend.
- Pure JSON-only replies, the case a grammar exists for, did not occur in this traffic at all.

### 4.3 Whether any recorded call carried a grammar field (`constrain_measure.py requests`)

The transcripts also record one `api-request` line per call with a `params` object. Counted over **27,859
recorded requests** (340 files, 2.0 GB, the newest within 30 days, 60 files skipped over the byte cap; a later
pass than 4.2, so the newest-file window differs by a few files). Only a fixed allowlist of parameter names
is ever reported.

- **All 27,859 carry `output_config`, and its only key is `effort`. 0 carry `output_config.format`.** No
  recorded call used the provider's grammar feature.
- The recorded `params` hold six keys only (`betas`, `context_management`, `max_tokens`, `model`,
  `output_config`, `thinking`). `tools`, `tool_choice` and `stop_sequences` are not recorded in these files, so
  strict tools, forced tool choice and stop sequences are **unknown here, not zero**.
- Read with 4.2: in this population nobody asked the provider for a grammar, and no reply was a bare JSON value.
  There is no structured-output workload for a grammar layer to act on. This says nothing about other users of
  the gateway, who may send `output_config.format`; the gateway does not count that field today (section 2).

### 4.4 Chain to spend

output share of spend (4.1) 9.82 % x post share of output (4.2) 0.0065 % = **0.00064 % of spend**. The bar I
used for "worth a seam review" is 1 % of spend (my choice, not the owner's), which needs post filler of about
10 % of all output. The measured figure is about 1,500 times below it.

## 5. Overlaps and boundaries (observed on `origin/dev` and in the sibling worktrees on 2026-12-21)

| Layer | State | Boundary with `constrain` |
|---|---|---|
| `structured_output` (third-wave layer 1; worktree `kimi-upstream-6fbba2`, branch `claude/layer-structured-output-0b0ebf`) | One local commit (`95c8036`: registers the layer name and relaxes the two `test_features.py` and `test_layer_kit.py` pins) plus five untracked files; nothing landed. I read its doc to avoid duplicating it and rely on none of its claims except where I re-checked the provider docs myself. | It owns the **request side**: an opt-in header, an appended instruction and a `stop_sequences` marker. `constrain` would have been the **response side**. The provider route (`output_config.format`) belongs to whoever builds forcing, not to a stream watcher. Both want `stop_sequences`; that sibling stands down on a caller's own `stop_sequences`, and whichever lands second must do the same. |
| `short_answer` (batch C layer 5, spec only: `2026-12-21-layers-c-spec.md` section 5) | No code seen. | Its design says the constraint is "applied locally or via provider stop sequences". Premises 1 and 2 above fail for it in the same way, and its "common query classes" have the same absent-class problem as premise 3. That thread should read this doc before building a local constraint. |
| `stop_opt` (import-prune set, board row) | Dispatched, no code seen. | Shares the `stop_sequences` field. |
| `terminate_shadow` (shipped, `layers.py:283-451`) | Off by default; its real-traffic share is unknown because the flag has not run. | It measures the text after a closing fence plus a stable tail, for answers in a fence. Section 4.2 is an independent offline measure of the same "after" quantity for tool-call and JSON answers, and finds none. |
| `budget` (shipped) | Request-side length hint. | Disjoint: it shortens the answer; it does not look for grammar. |
| `cheap_validate` (layer 3 of this set) | Not read. | The stream-cancel action is the same handler seam; nothing here changes that thread's scope. |

## 6. Where this lane departs from the brief, and why

1. **No `constrained_decode.py`.** The brief says to build only if the filler is measurable. The savable part
   (post) is 0 of 28,973 tool-call turns and 0.0065 % of output tokens overall. A detector would be a
   measurement instrument for a quantity already measured offline.
2. **No `Feature(...)` row.** The registry says it lists the features the gateway **has**. Two tests pin it:
   `test_features.py:53` requires every row whose states are the three modes to be in `layer_kit.LAYERS` and the
   reverse, and `:58` pins the set of `wired=False` rows to `{"cascade", "decompose"}`. A row for a layer
   that does not exist would need both pins relaxed, in lines the sibling lanes also edit, for a switch that
   does nothing. (The `structured_output` sibling's local commit `95c8036` already reworks those pins into a
   pending-rows list; that is its change to land, not mine to build on.) If the layer is ever built, this is
   the row, with `"constrain"` added to `LAYERS` in the same commit:

   ```python
   Feature(
       id="constrain", label="Grammar-completion detector (constrain)", group="Output length",
       summary="Observer only: notes when a streamed JSON answer closed and how much text followed. "
               "It cannot suppress tokens; at most it could close the stream.",
       states=MODES, env="CHEAPER_LAYER_CONSTRAIN", live=True, wired=False,
       proof="A library with no caller. Savable filler was 0.0065 % of output tokens on one user's "
             "traffic (docs/infra-savings/2026-12-21-constrain-step-zero.md); not measured on gateway traffic.",
       docs="docs/infra-savings/2026-12-21-constrain-step-zero.md"),
   ```
3. **No separate layer doc.** There is no layer to describe; this doc is the record.
4. **No `LAYERS` entry**, per the brief ("unless something calls it").
5. **Extra code.** `scripts/constrain_measure.py` and its tests are mine, added because a no-go needs
   evidence a reader can re-run. They touch no gateway module.

## 7. Not verified, and where this no-go could be wrong

- **The blind spot that matters most.** Transcripts record the conversation turns. I did not check whether
  they also record small side calls that a harness makes for itself (a title, a classification, a command
  prefix), which are exactly the structured jobs a grammar would suit. The ledger is also transcript-derived
  (all 645,014 event rows, per the step-one doc), so it shares the blind spot. If such calls exist and are
  absent, the real filler could be larger than measured; it would still be capped by output being 9.8 % of
  spend and by those calls being short.
- **One user, one harness.** Claude Code on this Mac, about 30 days, the newest 335 files up to a 2 GB cap, 65
  files skipped. Other users of the gateway and other harnesses are not in it. No gateway-served text exists
  to shadow, so the in-gateway shadow measurement the brief describes **was not run**; section 4.2 is an
  offline replay of the owner's own turns, not a shadow.
- **Estimates.** Text tokens are characters divided by 4. Thinking text is not visible in the transcripts, but
  its tokens are in `output_tokens`, so every "of all output" share divides an estimate of visible text by a
  total that includes thinking and tool input. That is the right denominator for a spend share and the wrong
  one for "share of the visible reply".
- **Classification.** A response is a merge of the lines sharing `message.id` (about 3.4 lines each); the
  transcripts' own `stop_reason` reads `tool_use` on every line, an artifact, so classes come from the blocks.
  The JSON probe tries the first 8 start positions; a fenced snippet counts its fence markers as filler.
- **Provider behaviour** is as the docs say, read once on 2026-12-21; no request was sent. Not checked:
  whether a matched stop sequence is returned in the text, and whether its tokens are billed.
- **Detector latency** (the 200 ms p95 rule) was not measured, because no detector was built.
- **CI and Windows** were not run. Gateway pytest ran locally through heavy-run on this Mac only.

## 8. Reproduce

Numbers move with the window; the evidence files are the snapshot taken 2026-12-21, about 01:00 UTC, in
`docs/infra-savings/2026-12-21-constrain-evidence/`. They hold counts, shares and fixed key names only (checked for
paths, session ids and file names: none); dollar amounts are left out because this repository is public.

```bash
python3 scripts/constrain_measure.py ledger --since 2026-08-01
```

```bash
python3 scripts/constrain_measure.py transcripts --since-days 30 --max-files 400 --max-bytes 2000000000
```

```bash
python3 scripts/constrain_measure.py requests --since-days 30 --max-files 400 --max-bytes 2000000000
```

Tests: `cli/assets/gateway/tests/test_constrain_measure.py` (23 tests; hand-computed expectations, a
sentinel-string privacy test for the transcript and request readers, bucket-edge and cap cases), run with the
21 tests of its nearest neighbour `test_traffic_analysis.py` (the shared `Call` type): **44 passed**, through
heavy-run with `--local` because the remote hosts have no pytest. Mutation check: **17 mutations, 18 checks
(the byte-cap mutation is checked against both readers' tests), all caught**, each by the test that names the
defect (a slice that leaks text into `pre` or `post`, a one-item array accepted as JSON, the probe bound, a
wrong counter, a lost sidechain split, the maximum usage replaced by the last, the line-type check dropped,
the window and byte caps ignored, bucket-edge and percentile errors, an un-allowlisted key name, a leaked
root path). One mutant survived the first run (two counters read the same field because the fixture gave
both the same count); the fixture was changed so the counts differ and the rerun caught it.

## 9. Task-support lock-step

| Phase | State | Evidence or reason |
|---|---|---|
| issue-reporter | done | sections 1 and 7 |
| backlog-groomer | done | section 10 |
| sprint-planner | done | the scope: step zero, then measure, then decide |
| dev-implementer | done, scoped | the measurement script and its tests; the library was not built (section 6) |
| reviewer | **not run** | the advisor was rate-limited when called; no independent read of the plan or this doc |
| qa-runner | done, scoped | section 8: 44 passed, 17 mutations caught; nothing ran in CI or on Windows |
| reviewer-qa | **not run** | no independent review of the test selection or the mutants |
| uat-releaser | N/A | nothing is wired, deployed or user-visible |
| auditor | partial | section 7 lists what was not verified; no separate audit pass |
| sprint-reporter | this table, section 10 and the board row | |

Not run: the account, ads, community and notification team manifests and the two AI plan sub-agents. Those are
skipped phases, not completed ones.

## 10. Decisions for the owner, and follow-ups I recorded and did not start

**Decisions**

1. **Accept the no-go?** The layer stays unbuilt and off. The alternative is a shadow-only detector anyway; I
   would not spend the reviews on it at 0.0006 % of spend.
2. **No `Feature` row for an unbuilt layer** (section 6, item 2). Say so if the brief's row is wanted regardless;
   the pins in `test_features.py` would then be relaxed in the same commit.

**Follow-ups (proposed, nothing started)**

1. **Count the grammar fields at the gateway.** One counters-only hook in `messages()` that records whether a
   request carried `output_config.format`, `tool_choice`, `stop_sequences` or a `strict` tool. It is the only
   way to learn whether anyone who uses the gateway sends a grammar, which is the one fact that could reopen
   this layer. It is handler code (board rule 1), so it would be a patch plus a cover note for the decide-path
   owner. Revive `constrain` only if those counters show gateway callers sending grammar fields and a
   shadow replay of their replies finds post filler above about 10 % of their output.
2. **Nothing else in this scope lowers cost per request.** The ceiling for any stream-side output layer is
   9.8 % of spend before any measurement; the measured savable share is under a thousandth of that. The next
   saving is on the input side, in other threads' ground.

