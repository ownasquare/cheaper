# `tool_compress` (constant-propagation set, layer 4): boundary doc, no module

Spec: `2026-12-21-constprop-set-spec.md` section 4. Survey: `2026-12-21-constprop-set-survey.md`. Read against
`origin/dev` `43591b5` on 2026-12-21. **observed** = I read it or ran it this session. **relayed** = a sibling's doc says
it and I did not re-run it. **inferred** = reasoning, no control run.

## 1. Result

**No `tool_compress.py`, no test file and no `Feature` row. Nothing in this layer survives the boundary check.**
`nonllm_compress` (layers3 set, layer 4, "Non-LLM Tool-Output Compression") is the same mechanism and came first. Its
step-zero doc on `origin/wt/nonllm-compress` `fe7e108` (docs only, no module on that branch) specifies the same pure,
deterministic shortening of one text result, by head, tail and error-looking lines, with an elision marker, keyed on
the tool name from the earlier `tool_use`. The survey rule is "the earlier spec owns the mechanism", and a boundary doc
is a valid result.

The slice I could add is a by-type adapter (count list items instead of lines, keep only warning lines of a log). Both
are parameters of that compressor, so I leave them to its owner. Section 5 lists what I found that its owner can use.

## 2. Boundary, row by row

| Neighbour | What it owns | Verdict for `tool_compress` |
|---|---|---|
| `nonllm_compress` (`local_3918f8dc`, doc `fe7e108`) | shortens one text result: head, tail, error lines, marker, tool name from the earlier `tool_use`, stands down on thinking-checked models | **Owns the mechanism.** I build nothing. I asked its owner once whether it covers lists and logs and whether `tool_result_share.py` has results; no reply had arrived when this was written, so this doc does not depend on one |
| `array_trunc` (array-trunc set) | its survey starts with "a JSON array in a non-file-read `tool_result`", first three, last three, count | The same list reducer. Not on `origin/dev` (0 files). I do not build a JSON-array reducer |
| `schema_delta` (`local_9d8403eb`) | cross-turn JSON schema delta, never touches values | JSON objects and schemas are its ground. "Large object to keys plus a size note" is not built here. I sent one message saying so; no reply needed |
| `dup_line` (`local_6cb9ec8f`) | run detection for identical lines | Not landed (0 files). A log reducer would import its run-finder, never carry a copy. Nothing to import yet |
| shipped trim (`layers.py`) | the provider's `clear_tool_uses_20250919` edit clears whole OLD results provider-side | Does not shrink one result |
| `incremental-tools`, `tool-result-reuse`, `elide`, `pre_inject`, `prune`, `session_tool_share` | decide whether or which part of a result is sent, or reuse a repeated one | Different question: whether to send, not how to shrink the one that is sent |

**observed** at `43591b5`: `git grep -l -F -i` over `cli/assets/gateway` and `cli/src` matched 0 files for each of
`tool_compress`, `nonllm_compress`, `array_trunc`, `schema_delta`, `dup_line`, `tool_result_cache`, `incremental_tools`,
`session_tool_share` and `x-cheaper-literal`. The positive control, `hoist`, matched 6 files in the gateway app.

## 3. The four hazards the brief named, settled

1. **No tool loop (observed).** `app.py` mentions `tool_use` only in stream analysis (line 1332 in my grep), and there
   is no tool execution. "The full result stays in the local cache" gives the model nothing to ask. A re-run of the
   tool is the only way back and it costs the full result again (hazard 4).
2. **Lossy by design.** Default deny, an allowlist of idempotent read-only tools and result types (`Glob`, `Grep`,
   `LS`); never a file read, never `is_error`, never a result holding a non-text block; skip under the larger of 200
   tokens and the marker's own cost; the marker states the omitted count. No full-fidelity marker exists
   (`x-cheaper-literal` matched 0 files); it is not proposed here because nothing is built. **Disagreement with
   `nonllm_compress` (relayed):** its exempt tools are a denylist (`Read`, `Edit`, `Write`, `NotebookEdit` plus operator
   additions). Its own table says Bash is 69% of the large results re-sent. Bash can be a test run, a deploy or a
   migration, so under default deny it is out unless a command predicate proves it read-only.
3. **Prefix stability (observed in the provider's prefix-checks page, read 2026-12-21).** The check fails if "an
   earlier message changed after Claude produced a block"; "changing, inserting, moving, or deleting an earlier
   message counts, whatever its role". Claude Fable 5.2 and Mythos 5.1 and 5.2 answer 400; Fable 5.1, Opus 5.5, Sonnet 5.5 and Haiku 5.5 may. A pure function of the block's bytes (memoized by hash) is stable only while its inputs never
   change. Three things flip it, and the brief's "pure function" does not cover them: the layer going from off to on
   in a live session, a threshold or allowlist change, and `x-cheaper-layers-off` on alternate calls. Each re-sends
   results already seen in full as shortened ones, after thinking blocks exist. The cache write is the smaller loss.
   **The first-send paradox (inferred):** on a thinking-checked model the only safe moment to shorten a result is the
   request in which the model first sees it, which is also when it is most likely to need all of it. Shortening later
   moves the prefix and invalidates the thinking after it.
4. **Net tokens.** Count on a basis that errs LOW: `layer_kit.est_tokens` (chars / 3.5 + 1) is "deliberately high",
   right for a size gate and wrong for a saving claim or for the 200-token skip. Price from `pricing.py`, not memory.
   Catalog rates, 2026-12-15, per Mtok: Opus 5.5 in 4, out 20, cache read 0.2, 5-minute cache write 5; Sonnet 5.5 in 2,
   out 10, read 0.1, write 2.5 (**observed**, `pricing.resolve_model` and `rates_for`). A block of T omitted tokens that
   rides k later requests saves `T (w + k r)`, with w the cache-write rate and r the cache-read rate. A model that
   needed the omitted part pays an extra turn, `C r + R o + F (w + k' r)`: C the context, R the re-issue's output
   tokens, o the output rate, F the full result, k' the later requests that carry it. Shortening pays only while the
   need rate p stays under `S / extra`.
   **Worked example (inferred arithmetic, Opus 5.5):** T 5,000, k 20, C 256,000 (the step-one median prompt), F 6,000,
   R 300, k' 10 gives S = 5,000 x 9 = 45,000 and extra = 51,200 + 6,000 + 42,000 = 99,200, so p must stay under about
   0.45. No one has measured p. The re-issue proxy (Bash 0 of 2,212, Read 7 of 669, relayed) cannot, because a model
   can proceed on the part it was shown. Quality loss is not in this figure.

## 4. Premise check: is the tool name in the request

**observed**, provider page "Handle tool calls" (read 2026-12-21): a `tool_use` block carries `id`, `name` and `input`;
a `tool_result` carries `tool_use_id`; results must immediately follow their `tool_use`. So the name is in the same
body, in the preceding assistant turn, and an orphaned result is rejected. One edge: for an async tool, later results
for a call go in later messages, so look the name up across every earlier assistant turn, not only the previous one.
Only the `anthropic` family is covered (`apply_more` returns early for any other); an OpenAI-style `role: tool`
message is out of scope.

## 5. What the `nonllm_compress` owner can use

- A stateless alternative to a stored decision (relayed: its design stores decisions by `tool_use_id` and a restart
  loses them). A pure function of the bytes needs no store and survives a restart. Its only flips are the three in
  hazard 3, so pin the mode, threshold and allowlist per session, or fail closed on a change.
- Denylist to allowlist (hazard 2). By its own numbers this moves the ceiling from about 4.3% to about 0.3% of billed
  prompt tokens (token share, an upper bound, not dollars): Bash plus the rest is about 74% of 5.8%, and the rest
  alone is about 5% of 5.8%, since 69% and 26% leave about 5%. Its sample also found 24,067 of 24,109 calls (99.8%)
  with a thinking block in the history, so a layer that stands down there acts on 42 calls of that sample.
- The break-even formula (hazard 4) and the async name lookup (section 4).
- The same hand-over is in the shared notes folder of the dispatching session.

## 6. Not verified

I did not run `scripts/tool_result_share.py` and never read raw transcripts; every share above is relayed from the
`nonllm_compress` doc. Not measured: the need rate p, any quality effect, other harnesses, a request's `thinking`
setting, and whether Claude Code puts `cache_control` on a result block (a rewrite would have to keep it). The
`dup_line` run-finder and the full-fidelity marker are unlanded, so neither was reused. This change is a doc, so there
is no test, mutation or p95 result. Touches no `decide`, `router.py`, `app.py`, `features.py`, tagline or dashboard code.

## 7. Owner decisions that would reopen it

1. Allowlist or denylist for tool results, and whether Bash is admitted by a command predicate.
2. Whether `nonllm_compress` stays fail-closed on every thinking-checked model, or runs only from the first send with a
   pinned configuration (the provider's rule allows it; a flip costs a 400).
3. A quality measure for p before any `on`: counts and sizes only, from shadow, never text.
