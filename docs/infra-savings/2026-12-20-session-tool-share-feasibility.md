# Layer 2, intra-session tool-result sharing: step-zero feasibility read

Read on `origin/dev` `0b1894e` (2026-12-20). Layer name `session_tool_share`. This is the spec's own
step zero: each premise of spec section 2 is marked VERIFIED, FALSE or UNVERIFIED with the file and
line re-read. Nothing here is inherited from the earlier feasibility docs without a re-read.

## 1. Verdict

**The premise as written is false, and a smaller thing survives.**

- The gateway does not execute tools, so it cannot "return the existing result immediately without
  re-execution". No tool-result cache exists on `origin/dev` for this layer to be a superset of.
- A saving is possible only by rewriting a `tool_result` that is byte-identical to an earlier one. That
  is a request rewrite, not a cache hit, and it has two hard constraints: it must be derivable from the
  request body alone, and it must repeat identically on every later request (section 4). A per-session
  in-memory map cannot guarantee either, so the spec's map is the wrong shape for anything that rewrites.
- **Built: an observer, shadow only.** It counts, per request, how many tool results in the newest user
  message are byte-identical to an earlier one, so the real-traffic size of the prize becomes a number.
  It changes no byte, records `tokens_avoided = 0`, and claims no saving.
- **Phase two, not built: the rewrite (`on`).** It needs the shadow number first, the thinking-prefix
  rule, and the "answer cannot change" proof the earlier branch also stopped at (section 6).
- **Not measured: how often this happens on real traffic.** `unverified` (section 7).

## 2. Premise table

Verdicts, one per spec premise. The evidence column is the next chunk of this file.

| # | Spec premise | Verdict |
|---|---|---|
| 1 | A duplicate call "is returned immediately without re-execution" | **FALSE** |
| 2 | Identical tool calls recur inside one session | **UNVERIFIED** |
| 3 | An in-memory map of fingerprint to result, kept for the session | **FALSE as a requirement** |
| 4 | "The map is cleared at session end" | **FALSE** |
| 5 | Disabled for tools with side effects | **VERIFIED as buildable** (allowlist) |
| 6 | A hit is logged as a distinct savings category | **VERIFIED** |
| 7 | "Strict superset of the earlier semantic tool-result cache" | **FALSE** |
| 8 | Adds under 200 ms p95 | **VERIFIED as buildable** |
| 9 | Spec section 0 lists "tool dedup" as already built | **Not the same thing** |

### Evidence, premises 1 to 4

1. **No re-execution.** `app.py:1025` `messages()` parses the body, calls `decide`, forwards. `_forward`
   (`app.py:1382`) relays upstream bytes and the SSE sniffer (`app.py:1267`) reads usage only. The
   command `grep -n "subprocess\|create_subprocess" app/*.py` finds nothing, and the same command over
   `tests/` finds `test_metrics.py:924` and `test_store_parity.py:26`, so the query form works. The
   harness runs tools: the gateway sees a `tool_use` in a response and its `tool_result` in the NEXT
   request.
2. **Recurrence is unmeasured.** The only traffic number on file is
   `step-one-traffic-measurement.md` section 3.3: 0.45% of calls are whole-request duplicates inside a
   session, found by prompt size, and the store holds no content (its section 7 says the files re-read
   question was not run). That is not tool-call recurrence, so it is not cited as such.
3. **A map is not needed.** Every request already carries the whole history, so "seen before" is
   answerable from the body alone with no state (section 4). A map adds eviction, restart and flip
   hazards that the provider's prefix check turns into 400s.
4. **No session end.** `grep -in "session.end\|session_end\|SessionEnd\|end_session\|on_session"` over
   `app/*.py` and `cli/src/*.js` is empty. `session` is `request.headers.get("x-session-id") or ""`
   (`app.py:1034`), empty for any client that sends none.

### Evidence, premises 5 to 9

5. **Side effects.** The tool name is readable from the `tool_use` block matched by `tool_use_id`.
   Built as an ALLOWLIST of names, default empty. A blocklist cannot be complete: MCP tool names are
   not known to the gateway.
6. **A distinct category.** `layer_events` is its own table (`metrics.py:578`), kept apart from
   `decisions` by design (`metrics.py:572-576`). A shadow row stores `tokens_avoided = 0` and keeps the
   hypothetical figure in `detail` (`layers.py:493-499`), so `layer_summary` (`metrics.py:822`) cannot
   total it. This layer follows that pattern.
7. **No earlier cache.** `origin/dev` has no semantic tool-result cache. `features.py:106` says "there
   is no semantic cache"; `prefetch.py:15` says the same. The sibling branch
   `claude/layer-tool-result-reuse-6d8d19` (checked out under `.claude/worktrees/`) is at `671fc74`, 0
   commits ahead of and 0 behind `origin/dev`: it holds no code. The nearest prior art is the unmerged
   `wt/gateway-optimizer`, `optimize.py` `t_dedupe` (section 6).
8. **Latency.** The observer compares lengths first and compares text only between results of
   equal length (no hashing). It stands down after 100 ms. It is timed with `lk.timed()` and tested on a 2 MB body.
9. **"Tool dedup".** The earlier feasibility doc dropped tool-DEFINITION dedup
   (`six-layer-feasibility.md:119`, section 4.2), which is about the `tools` schemas. It says nothing
   about tool RESULTS, so that drop is not evidence against this layer.

## 3. What the gateway can observe

`tool_use` (name, input, id) arrives in a response; `tool_result` (id, content) arrives in the next
request's last user message, and every later request re-sends both. So:

- **Call recurrence** (same name and input seen earlier) is visible from the history.
- **Result identity** (same bytes as an earlier result) is visible from the history.
- The two differ. A call can repeat and return different bytes (the file changed). Only identical
  RESULT bytes make a stub lossless, so the observer records both and reports repeat-but-changed
  separately. That count is the reason a call fingerprint is the wrong key for a rewrite.

## 4. Economics and the two constraints

Provider facts, re-read 2026-12-20: cache read is 0.1x and a 1-hour write 2x of the base input rate
(platform.claude.com `prompt-caching`, pricing paragraph); the 5-minute write is 1.25x in this repo's
catalog (`pricing.py:983`).

- **The newest result is the only uncached byte** in the usual agent request, and the client re-sends
  the original next turn. A stub on that one request saves about 0.1x of the result on the following
  pair (the original is then written instead of read) and nothing more: tiny, not worth a rewrite.
  This is derived from the multipliers above, not measured. It assumes the client puts its breakpoint on
  the newest block, which `optimize.py`'s docstring says Claude Code does; the observer records it.
- **A durable saving needs the stub to repeat on every later request.** Then the upstream prefix is the
  same stubbed bytes each time, the cache stays warm, and the duplicate's tokens leave every later
  resend (0.1x per remaining turn plus the one write). That is a deterministic, causal rewrite of the
  history, which is what `t_dedupe` does.
- **The provider's prefix check makes that mandatory.** "A prefix check fails if `system`, `tools`, or
  an earlier message changed after Claude produced a block" (`preserved-thinking/prefix-checks`). On
  Fable 5.2 and Mythos 5.x the result is a 400; on Opus 5.5, Sonnet 5.5 and Haiku 5.5 a "possible 400",
  or the invalid thinking reaches the model and is billed. Changing, inserting or deleting an earlier
  message counts "whatever its role". A rewrite that stops repeating (a kill switch, a header, a
  Features toggle, a restart, a map eviction) breaks live sessions that carry thinking blocks. Any `on`
  mode must stand down for every request with a thinking block, or be provably sticky. That is why `on`
  is phase two.

## 5. What is built, and what is not

Built (this PR): `session_tool_share.py`, a stateless observer behind the `more_layers` seam. Off by
default; `shadow` observes; `on` is refused and counted (`on_unsupported`) because no rewrite exists.
It reads the caller's own `body` and never rebinds it, keeps no state between requests, and writes one
`layer_events` row per request whose newest user message carries a tool result.

Not built: the rewrite; any change to `app.py`,
`router.py` or `fingerprints_*`.

## 6. Prior art and why it stopped

`wt/gateway-optimizer` (tip `ec99d4c`, 336 commits behind `0b1894e`, local only, "reused as source" per the
board decision log) has `t_dedupe`: stateless, causal, stubs only the LATER byte-identical copy,
minimum 1,024 characters, and refuses to touch anything at or before the client's last cache
breakpoint. It ships off, with the note that the backlog "requires proof the ANSWER cannot change
before a content rewrite ships on". That proof does not exist yet. The observer is the cheapest way to
learn whether the prize is big enough to ask for it.

## 7. Measured and unmeasured

- **Measured: none.** No real-traffic number exists for result recurrence.
- **No offline pass was run.** The harness transcripts (about 19 GB under the Claude projects folder)
  are raw session history, which this workspace's secret-safe rule allows only through a named, tested
  sanitizer. The step-one report left a sanitized re-read pass as an owner decision (its section 7,
  decision 2) and the board calls it moot. It was not authorised, so it was not run.
- **How the number arrives:** set `CHEAPER_LAYER_SESSION_TOOL_SHARE=shadow` (or use the Features tab)
  and read the rows with the report command in the layer doc. The gateway ledger held 94 rows with no
  provider-reported usage when last read, so expect it to need real routed traffic before it says
  anything.
