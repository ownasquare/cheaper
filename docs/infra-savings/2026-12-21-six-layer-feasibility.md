# Six infrastructure token-saving layers: step-one feasibility read

Date: 2026-12-21. Branch: `dev`. Status: **read complete, no code written, owner decision needed
before phase one.** This is the "step one" the spec requires: read the gateway's per-request log and
the context-assembly path, then confirm which of the six layers the current architecture can
support. The answer changes the design of two layers and removes a third, so it is written down
before any build.

Labels used below: **observed** = I read it in this repo, in the local event store, or in the
provider docs, and cite where. **inferred** = follows from observed facts, no control run.
**unverified** = not checked.

## 1. Bottom line

| # | Layer | As specified | Verdict |
|---|---|---|---|
| 1 | Prompt compression | Gateway rewrites old turns into a Haiku-written summary | **Do not build as specified.** Rewriting history breaks the provider's thinking prefix check on current models. Build it as a request-time `context_management` edit the provider applies itself (section 4.1). |
| 2 | Tool-definition dedup | Send a hash instead of the schemas, or reuse cached bytes | **Cannot save tokens.** No provider hash reference exists in the docs, and formatting does not matter to the provider (section 4.2). Recommend dropping it. |
| 3 | Early termination | Cancel the stream when two signals agree | **Buildable, lowest value, real risk.** Ship in shadow mode (log only) first (section 4.3). |
| 4 | Request batching | Fold independent requests in a 200 ms window | **Not buildable on today's traffic.** Needs a tagging protocol no harness speaks (section 4.4). Phase three, blocked. |
| 5 | Context trimming | Replace old tool output with a digest | **Buildable, and the provider already has it:** `clear_tool_uses` with `exclude_tools` as the keep-set and `clear_at_least` as the cache guard (section 4.5). |
| 6 | Semantic cache | Exact-hash first, embeddings later | **Buildable as phase one, expected hit rate on agent traffic is near zero (inferred).** Last, default off (section 4.6). |

## 2. What the architecture actually is (observed)

- **The gateway is a pass-through proxy, not a context assembler.** `messages()`
  (`cli/assets/gateway/app/app.py:690`) parses the body, calls `decide`, sets `body["model"]`
  (line 719), re-serialises with `json.dumps(body)` (line 720) and forwards. `chat_completions()`
  (line 1015) does the same, plus Grok effort injection (lines 1059 to 1064). Nothing else in the
  body is touched.
- **The CLI has no context-assembly path.** `cli/src/harnesses.js:17-21` states that nothing in the
  codebase sets `ANTHROPIC_BASE_URL`; `cheaper install` only appends an instruction block to a
  harness's instructions file. The harness (Claude Code, Codex and so on) builds the context and
  resends the full transcript every call. My read covered `harnesses.js` and the `cli/src` file
  list; I did not read `install.js` or `autostart.js` line by line.
- **Any gateway-side layer only reaches traffic the user routes through it.** On this machine the
  gateway's own ledger (`~/.cheaper/metrics.db`, table `decisions`) holds 94 rows, none with
  `usage_source = 'body'`. So I cannot measure gateway-side effects here, and the traffic numbers
  in section 3 describe harness traffic as the transcripts record it.
- **Per-request log schema** (`metrics.py:488-565`, written by `Metrics.record`, `metrics.py:591`):
  `decisions(ts, tier, model, original_model, requested_tier, reason, source, in_tokens,
  out_tokens, status, requested_effort, cache_read, cache_create_5m, cache_create_1h, session,
  request_id, message_id, usage_source, tzo)`. Writes are `INSERT OR IGNORE` on a partial unique
  index over `request_id`, retried three times, then counted and raised. Columns are added by
  `ALTER TABLE` inside try/except, so a new column or table is additive.
- **No column records an infrastructure saving**, and rows with `usage_source = 'estimate'` are
  excluded from every dollar figure (`row_is_priceable`, `metrics.py:243`).
- **Stream handling exists and is observe-only.** `_forward` (`app.py:924`) relays
  `upstream.aiter_raw()` bytes unchanged while `_SseUsageSniffer` (`app.py:828`) reads usage from
  `message_start` and `message_delta`. A stream that ends before `message_delta` leaves the row at
  `estimate` (`app.py:973-975`).
- **A gateway-originated model call already has a precedent:** `_triage_tier` (`app.py:420`) posts a
  Haiku call with the caller's forwarded credential.

## 3. Real traffic mix (observed, harness side)

Source: `~/.cheaper/events/*.jsonl`, 645,015 rows across six monthly files, aggregated by field name
only (`in`, `cr`, `c5`, `c1`, `out`, `harness`, `sess`); no content was read.

| Month, harness | Calls | Cache-read share of input | Cache-write share | Fresh share | Mean input tokens per call | Mean output tokens per call |
|---|---|---|---|---|---|---|
| 2026-09 claude-code | 296,330 | 98.3 % | 1.7 % | 0.0 % | 342,843 | 953 |
| 2026-11 claude-code | 74,274 | 98.8 % | 1.2 % | 0.1 % | 501,977 | 968 |

- Weighting those token counts with the table ratios for `claude-opus-4-8` (read 0.1x, 5-minute
  write 1.25x, output 5x; `model_prices.json`), spend splits roughly: **reads 74 to 79 %, writes 12
  to 16 %, output 8 to 10 %.** Caveats: the real model mix is unverified, other rows in the table
  use different ratios (`claude-fable-5-1` reads at 0.025x), and I assumed every write was the
  5-minute kind.
- **Reading the prefix is the dominant cost, so shrinking the prefix is the right lever.** Output is
  under a tenth of spend, so anything that trims output tokens has a small ceiling (section 4.3).
- Codex rows show 100 % fresh input and no cache split. Whether that is real or an adapter gap is
  unverified, so I make no claim about non-Claude traffic.
- Long sessions dominate: in both months, 99 % or more of Claude Code calls sit in sessions with at
  least 50 calls (the `sess` field). That makes a one-time cache rewrite affordable (section 4.5).

## 4. Layer by layer

### Provider facts the design has to respect (observed, provider docs, 2026-12-21)

- **Preserved-thinking prefix check** (`/docs/en/build-with-claude/preserved-thinking/prefix-checks`):
  a request fails if `system`, `tools` or an earlier message changed after the model produced a
  thinking block. Result: 400 on Fable 5.2 and Mythos 5.x; "possible 400, or invalid thinking
  billed and sent to the model" on Opus 5.5, Sonnet 5.5 and Haiku 5.5. The page names proxies and
  gateways and says server-side compaction and context editing "never count" as a change. It does
  not count JSON formatting, key order, `model`, `max_tokens` or `cache_control`.
- **Server-side compaction** (`compact_20260112`, beta header `compact-2026-01-12`): trigger default
  150,000 input tokens, minimum 50,000; custom `instructions`; the **same model** summarises ("no
  option to use a cheaper model"); the response carries a `compaction` block the client must send
  back; top-level `usage` **excludes** the compaction pass, so cost must be read from
  `usage.iterations`.
- **Context editing** (`clear_tool_uses_20250919`, `clear_thinking_20251015`, beta header
  `context-management-2025-06-27`): applied before the prompt reaches the model, the client keeps
  its full history, `trigger`, `keep`, `clear_at_least`, `exclude_tools`. The docs state that
  clearing invalidates the cached prefix and `clear_at_least` exists to make that worth it. The
  response reports `context_management.applied_edits[].cleared_input_tokens` (final `message_delta`
  when streaming).
- **Tool definitions:** prompt caching of tools and `defer_loading` tool search exist. My doc search
  found no feature that replaces the tools list with a hash reference.

### 4.1 Prompt compression

- The spec's design is a gateway rewrite of old turns. Two blockers, both from section 2 and the
  provider facts above:
  1. The harness resends the full history every call, so the gateway would have to hold per-session
     state and reproduce the same rewrite byte for byte on each request to keep the cache warm.
  2. The rewrite changes earlier messages, which fails the prefix check on the models this product
     routes to. That turns a saving into 400 errors for users.
- Spec section 1.3 requires a Haiku summary. The provider's own compaction cannot use another model.
  The gateway can still call Haiku itself (as `_triage_tier` does), but then it is the rewrite
  design again.
- **Recommended:** inject the provider's compaction edit (Anthropic route only, flag off by default)
  and measure from `usage.iterations`. Open risk, **unverified**: the harness must send the
  `compaction` block back. If it drops it, every request over the trigger compacts again and pays
  for a new summary each time. This needs a per-harness probe before enabling.
- **Ledger defect to fix first:** `_usage_from_body` (`app.py:775`) reads top-level usage only, so a
  request that compacts would record a cost that omits the compaction pass.

### 4.2 Tool-definition dedup

- Tokens for tool schemas are billed on the parsed content, already at the cache-read rate when
  caching is on. JSON formatting does not reach the provider's comparison, so the spec's
  "serialization drift" does not exist for billing.
- Bytes saved on the wire are not tokens or dollars saved, and spec section 8 says a layer that
  cannot prove its savings does not ship.
- **Recommended:** drop the layer. If wanted, keep a measure-only report of tool-definition tokens
  per session, to show whether recommending `defer_loading` to harness vendors is worth it.

### 4.3 Early termination

- Buildable: the stream loop is in the gateway and `upstream.aclose()` is already called there.
- Ceiling: output is 8 to 10 % of spend (section 3), so even a 10 % cut of output tokens is about 1 %
  of spend.
- Risks: (a) a cancelled stream has no `message_delta`, so the row stays `estimate` and is excluded
  from every dollar figure, making the saving unmeasurable; (b) the harness sees a stream with no
  `message_stop`, which may read as an error and retry, which costs more; (c) a cut inside a
  `tool_use` block would corrupt an agent step. Whether a client-side cancel bills only the tokens
  already generated is **unverified** (my doc search did not surface a statement).
- **Recommended:** shadow mode only. Log when the sentinel would have fired and how many tokens
  followed. No cancellation until that data exists.

### 4.4 Request batching

- The gateway reads two request-level hints today (`x-cheaper-source`, `x-session-id`). No harness
  sends independence tags, which the spec's validator needs.
- Agent calls carry `tools` and form dependent sequences, so they fail the independence test by
  nature (inferred). The 200 ms hold adds latency on every request that waits for a partner.
- The provider's Message Batches API is asynchronous, so it does not fit interactive harness calls.
- **Recommended:** keep as phase three, blocked on a harness-adapter tagging protocol. First count
  how many independent small requests actually exist.

### 4.5 Context trimming

- The spec's design (digest, keep-set, aggressive or conservative) maps one-to-one onto
  `clear_tool_uses_20250919`: `keep` is the "last N turns", `exclude_tools` is the keep-set, and the
  provider reports what it cleared. It never invalidates thinking blocks.
- **Cache arithmetic (inferred, from the table ratios):** clearing C tokens that sit before a tail
  of T tokens forces the tail to be re-written at 1.25x instead of read at 0.1x, a one-time extra of
  about 1.15 T. Each later call saves about 0.1 C. Break-even is about 11.5 T / C calls. With
  C = 20,000 and T = 40,000 that is about 23 calls, and section 3 shows most calls are in sessions
  that long. `clear_at_least` must be set so small clears are skipped.
- **Implementation notes:** the gateway forwards `anthropic-*` headers (`app.py:333`), so it must
  append to the client's `anthropic-beta` value, not replace it; it must not override a
  `context_management` the harness already set; Anthropic route only.
- **Keep-set anomaly logging** (spec 5.3): the provider will not clear tools listed in
  `exclude_tools`, so a keep-set item cannot be trimmed silently. The gateway still logs the keep-set
  it sent.

### 4.6 Semantic response cache

- Phase one (exact hash after normalisation) can sit before `_forward` and be scoped per credential
  with `_credential_fingerprint` (`app.py:353`).
- Agent requests contain the whole growing transcript, so identical prompts should be rare
  (inferred). Hit rate must be measured before the cache is trusted.
- Must not cache `tool_use` responses, errors, or anything with `stream` unless the cached body is
  replayed as a valid event sequence.
- **Privacy decision needed:** the cache stores user prompts and answers at rest under `~/.cheaper`.
  Default off.

## 5. Measurement and attribution (spec section 7)

- Add a separate additive table, for example `layer_events(ts, request_id, layer, tokens_avoided,
  dollars_avoided, calls_avoided, detail)`, rather than columns on `decisions`. That keeps layer
  savings out of the routing dollar math and out of `row_is_priceable`.
- **Disjoint token sets (inferred, must be proven by a test):** routing savings are priced on the
  tokens the row actually sent. A layer saving is priced on tokens not sent (for trimming,
  `cleared_input_tokens`, valued at the served model's cache-read rate). Those are disjoint by
  construction, but a unit test must fail if one row is counted in both.
- The peek tagline already reads the gateway's session-filtered summary. A per-layer line means a
  change in `cli/src/peek/tagline.js`, which is behind the pre-commit gate and board rule 2.

## 6. Conflict with the alignment board (read at `b1aced6`)

- **Board rule 1:** one thread owns the router `decide` function and its callers. `messages()` and
  `chat_completions()` are callers. Any layer hook in them is an edit to that path. The decision log
  names `local_10d3b300` (Codex, PR #3, merged) as owner. Layers must therefore enter through **one
  seam**, requested from or approved by that owner. Proposed shape: a single call after `decide`
  that returns the possibly changed body and headers plus a response callback, all behind env flags
  that default to off, with each layer in its own module.
- **Spec section 9 ("no routing logic modified")** is met by the seam: `decide`, the fingerprints and
  effort selection are not edited.
- Known debt K1 to K4 (board) still fails CI on `dev`. A layer PR will inherit that red; the waiver
  on the board covers PR #3 only.

## 7. Proposed phase plan (replaces spec section 8, pending the owner)

Each phase is its own PR against `dev`, with its own `layer_events` rows from day one and a flag
that defaults off.

- **Phase 0, seam and measurement:** the seam (owner-approved), the `layer_events` table, the
  `usage.iterations` ledger fix, and shadow counters for 4.2 and 4.3. No behaviour change.
- **Phase 1, context trimming (4.5):** inject `clear_tool_uses` with `exclude_tools`, `keep` and
  `clear_at_least`; log `cleared_input_tokens`. Then compaction (4.1) only after a per-harness
  round-trip probe passes.
- **Phase 2, early termination:** shadow results reviewed, then a decision.
- **Phase 3, exact-match semantic cache:** default off, hit rate logged for a week before phase two of
  the cache (embeddings) is considered, as spec section 9 requires.
- **Dropped or blocked:** tool dedup (no token saving) and batching (needs a tagging protocol).

## 8. Decisions needed from the owner

1. Approve replacing gateway-side history rewriting with provider-native `context_management` for
   layers 1 and 5, and dropping layer 2.
2. Ask `local_10d3b300` to land (or authorise) the single seam in `messages()` and
   `chat_completions()`.
3. Accept that the summariser for layer 1 is the routed model, not Haiku, on the provider path.
4. Decide whether the response cache may store prompts on disk at all.

## 9. Not verified

- Whether Claude Code, Codex or any harness sends back a `compaction` block, or sets its own
  `context_management`.
- Whether a cancelled stream bills only generated tokens.
- Whether the share of spend by token class holds for the real model mix.
- Whether the OpenAI-compatible families (xai, mistral, deepseek) have counterparts to
  compaction or context editing; I read only the Anthropic docs.
- The test and CI state of any file named here; nothing was run.

## 10. Correction, 2026-12-21: existing work I did not read

Sections 1 to 10 were written from `origin/dev` only. After the owner approved the plan I listed
the repository's worktrees and branches, which I had not done. Observed:

- `wt/gateway-optimizer` (tip `ec99d4c`) and `wt/gw-safeguards` (tip `0b28677`) exist on this
  machine only (`git ls-remote --heads origin` returns nothing for either), cut from `origin/dev`
  `8c9df97`, each 83 commits behind today's `origin/dev`.
- `docs/strategy/2026-12-15-token-savings-catalog.md` is on `origin/dev` and already lists the
  ideas in this spec: Batch API (item 10), compaction at a threshold (33), stale tool output (34),
  loading tool schemas on demand (42), cancelling early (66), batching small questions (71).
- From the first lines of each branch's doc (I did not read their code or run their tests):

| Layer | What the branches already have | Effect on my plan |
|---|---|---|
| 3 early termination | `gw-safeguards`: cancel the upstream call when the last listener leaves | Different mechanism (client disconnect, not a content sentinel). The shadow-mode idea stands. |
| 4 batching | `gw-safeguards`: Batch API routing for `x-cheaper-batch: 1`, plus routing and booking of client-submitted batches | The async Batch API route exists; my "fold requests in a window" design is a different thing and still blocked. |
| 5 trimming | `gateway-optimizer`: `stale_tool_results` and `log_truncate`, lossy, **off**, and they refuse any request that carries prompt caching because rewriting earlier bytes forces a cache write | Agrees with my finding that rewriting history costs the cache. It does not use the provider's `context_management` edit, so phase 1 is still new. |
| 6 semantic cache | `gw-safeguards`: an exact-response cache (on, `temperature: 0` only), a trigram semantic index (off), coalescing, idempotency keys | **Phase one of my layer 6 is largely built.** I should reuse it, not write another. |
| ledger | `gw-safeguards` adds a `service_tier` column and a `batch_routes` table to `metrics.py`; `gateway-optimizer` has its own savings audit | Both touch `metrics.py` and `app.py`; expect merge work with this change. |

This also means my line "No column records an infrastructure saving" (section 2) was true of
`origin/dev` only. The two other live sessions titled "Token-saving caching, search, and indexing
layers" and "Speculative prefetch and token-saving layers spec" are in the same folder and may be
working on the same ground; I did not read them.

**What stays valid:** the architecture read, the traffic mix, the provider constraints, and the
phase 0 ledger plus the trimming core in this change (neither branch has a `layer_events` table or
a provider-native `context_management` edit). **What I am holding:** layers 3 to 6 until the owner
says whether the two branches are landed, rebased, or retired.

### Owner decision and reuse map (2026-12-21)

The owner chose **reuse as source**: neither branch is landed, neither is deleted, and code is
ported layer by layer into new, tested modules on today's `dev`. Module inventories below are from
`git diff --name-status` and `grep` of `def` and `class` lines; I have **not** read the line-level
code of `optimize.py`, `safeguards.py`, `coalesce.py` or `budgets.py`, or run any of their tests.

| Layer | Reuse | Not reused, and why |
|---|---|---|
| 6 response cache | `wt/gw-safeguards` `cache.py` (561 lines, mostly pure): `ExactCache` (LRU by entries and bytes), `request_key` (tenant, URL, headers, body), `cache_eligible`, `sampling_is_deterministic`, `buffered_is_complete`, `stream_is_complete`. Port as a new module with its own tests. | `SemanticIndex` (trigram, off by default), `PrefixTracker` and TTL advice (a different concern), and `safeguards.py`'s handler wiring. A cache that answers **before** the upstream call needs a second seam that can return a response, which `apply_request` cannot. |
| 3 early termination | Nothing directly. `coalesce.py` cancels an upstream call when the last listener leaves, a different mechanism from a content sentinel. | The sentinel is new work, in shadow mode first. |
| 5 trimming | Nothing. `optimize.py` `stale_tool_results` is lossy, off, and refuses requests that carry prompt caching. | The provider-native edit in PR #9 replaces it. |
| 4 batching | `safeguards.py` Batch API routing (`batch_create`, `book_batch_results`) is for non-interactive work. | Not the 200 ms folding the spec describes, which stays blocked. Port only if the owner wants Batch API routing as its own item. |
| ledger | None. | The branch's `service_tier` column and `batch_routes` table are not needed by any layer here. |

Ported code is re-tested on current `dev` (the branches are 83 commits behind), and their test files
are used as a source of cases, not as proof.

## 11. Task-support lock-step status

This document is the issue-reporter, backlog-groomer and sprint-planner output for the spec. It is a
read-only analysis with no source change, so no tests apply. Application code in the phases above
still needs the full ten-phase lock-step, with the account and community teams, and is not claimed
done here.
