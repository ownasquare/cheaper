# Layer 4, `nonllm_compress`: step zero, feasibility

Spec section 4 ("Non-LLM Tool-Output Compression") and section 0 step zero. Read on
`origin/dev` `19ebfd7`. A line number below is a line I re-read in this worktree.

## Verdict

**Build the narrow part that survives, default off, shadow first. Do not switch it on.**
Two premises are false and one measurement removes most of the traffic:

* the gateway cannot keep "the full result for the model to ask for" (it does not run tools);
* rewriting a tool result the provider already saw breaks the cache prefix, and on a
  thinking-checked model can fail the request with a 400;
* every one of 24,109 calls in the owner's last-14-day sample ran on a thinking-checked model,
  99.8% with thinking blocks in the history, so the layer would stand down on all of them.

## Premises

| # | Premise (spec section 4) | Verdict | Evidence |
|---|---|---|---|
| 1 | Large tool outputs are injected in full (4.1) | **VERIFIED** (sizes) | Results of 4,000+ characters are 66.0% of all result characters (table below). "A summary would suffice for the next step" is **UNVERIFIED**: no quality measure exists. |
| 2 | A module can transform results before they enter the context (4.2) | **VERIFIED, with a limit** | The body carries every `tool_result`: `app.py:1075-1087` runs `layers.apply_request` then `more_layers.apply_more(up_body, ...)`; `_forward` sends `new_raw`. But the client re-sends the whole history every turn, so every turn must re-produce the same bytes. |
| 3 | The full result stays in a local cache if the model asks later (4.2) | **FALSE** | The model talks to the harness, not the gateway. `app.py` has no tool execution (`tool_use` appears only in stream analysis, line 1332). The full text survives only in the harness's history. |
| 4 | Skip results under 1k tokens; full fidelity by tool (4.3) | **VERIFIED** | The tool name is on the earlier `tool_use` block with the same id, in the same body. `Read` must stay whole: the harness's `Edit` needs exact text. |
| 5 | A request for the full result is logged as a miss (4.3) | **FALSE as written; an inference survives** | Nothing sees "a request for the full result". A later `tool_use` with the same name and input digest as one we shortened is the proxy. A legitimate re-run counts too, so it errs toward disabling. |
| 6 | Above 10% misses the feature disables for that tool (4.3) | **VERIFIED as an implementation** | On the inferred signal, with a minimum sample (1 of 2 is noise). |
| 7 | (implied) Rewriting a result costs nothing else | **FALSE** | `cache_prefix.py:19-22`: the provider matches a byte-identical prefix; earlier bytes changed means a cache write. `gateway-optimizer` `log_truncate` (local branch, never landed) reached the same point and refuses any request carrying `cache_control`. Shortened at first send and identically every time after is cache-neutral; a flip is not. |
| 8 | (implied) The provider accepts a changed history | **FALSE on thinking-checked models** | Provider docs, "Change tools or instructions without failing the prefix check": shorten "before you first send it"; code that "shortens ... something it already sent" makes the thinking after it invalid; a gateway's rewrites change the caller's history. The check runs on Fable 5.1+, Mythos 5.1+, Opus 5.5, Sonnet 5.5, Haiku 5.5; "other models, such as Claude Opus 5, don't run it" (prefix-checks page). Failure is a 400 on Fable and Mythos 5.x, possibly a 400 on the rest. |
| 9 | (implied) There is traffic to act on | **MEASURED: none in this sample** | Below. |

## What was measured (offline, no content kept)

`scripts/tool_result_share.py` is a sanitizer: it reads raw Claude Code transcripts and emits
only counts, sizes and tool names; a test plants canaries in every text field. Sample: the 300
most recently modified transcript files of the last 14 days, 389,621 lines, 24,109 distinct API
calls, 10.9 billion prompt tokens.

| Measure | Value |
|---|---|
| Tool results; of those, 4,000 characters or more | 27,633; 3,055 (11.1%) |
| Characters in results of 4,000+ as a share of all result characters | 66.0% |
| Large results re-sent in history, as a share of billed prompt tokens | at most **5.8%** (an upper bound: the transcript keeps the original and the harness may clear old results before the call) |
| That share, by tool | Bash 69%, Read 26%, all others under 5% |
| Calls on a thinking-checked model | **24,109 of 24,109** (Opus 5.5 15,409; Sonnet 5.5 8,269; Haiku 5.5 431) |
| Calls with a thinking block in the history | 24,067 of 24,109 (99.8%) |
| Large results asked for again with the same name and input | Bash 0 of 2,212; Read 7 of 669 (1.0%); a proxy, not the layer's miss rate |

Cache reads are 98.2% of input tokens and 76.3% of input spend (`2026-12-21-step-one-traffic-measurement.md`
line 94), so a shortened result sitting in the history is mostly billed at the cache-read rate:
a token's dollar value is a fraction of its token share.

**Not measured:** the request's `thinking` parameter (a transcript does not store it); anyone's
traffic but the owner's; what share the compressor would actually remove (added to the layer
doc once it exists); any quality effect.

## What survives, and the design it forces

1. **Decide at the first send; never change a decision.** A block is shortened only when it is
   in the last user message, and the decision is stored under a digest of the `tool_use_id` and
   the text (with the output shape), staged and committed only after the body is built, so every
   later request reproduces it. A block first seen in the history is left alone. A
   restart loses the store: one request then sends full text (a cache rewrite, on a model that
   does not check the prefix).
2. **Stand down on every thinking-checked model**, unless `thinking` is explicitly disabled and
   no thinking block exists anywhere in the body. Fail closed: an unrecognised model id counts
   as checked.
3. **Stand down when `context_management` is on the body** (the provider-native trim owns it;
   `layers.py:187` does the same) and for any family but Anthropic.
4. **Text only.** No result with an image or document block, no error result, nothing under
   4,000 characters (1k tokens at four characters per token, which under-counts code), no tool
   on the full-fidelity list (`Read`, `Edit`, `Write`, `NotebookEdit`, plus operator additions).
5. **The compressor is a pure function** of the text and a version constant: head, tail and
   error-looking lines from the middle, with an explicit elision marker. No clock, counter or
   model. Changing its output bumps the version and is a prefix flip for live sessions.
6. **A re-issue is the miss signal and is served in full.** A result whose call repeats one we
   shortened, in the same conversation, passes through unshortened and is counted once against
   the tool; later repeats are served whole and not counted.

## Phase two, not built

* Persisting the decision store and the per-tool disable set across a restart.
* A quality measure (does the next step still succeed on the shortened text).
* Pricing the cache rewrite when a decision flips; this layer avoids flips, it does not price them.
* `count_tokens` for exact sizes (needs the caller's key, which the gateway does not hold).
