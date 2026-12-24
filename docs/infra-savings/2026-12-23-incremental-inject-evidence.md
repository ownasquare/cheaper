# Incremental tool-result injection: what the landed layer was missing (evidence, premises, economics)

Date: 2026-12-23. Lane: second-wave layer 4, branch `claude/layer-incremental-tools-add073`. Companion to
`2026-12-21-incremental-inject.md` (the layer) and `2026-12-21-incremental-tools.md` (the advisor).

Labels: **observed** = read in this repo or measured from the real event store, with the place named.
**inferred** = follows from observed facts, no control run. **unverified** = not checked.

## 0. Reconcile: where everything is

| Thing | Where it is now | How I know |
|---|---|---|
| This lane's library (manifest per shape, slice extractor, sticky ledger, per-tool miss health, memory cache) | on `origin/dev` as `app/incremental_inject.py`, harvested from my commit `4ef8123` and renamed | its own doc says so; a name-normalised diff against my file is 49 lines (usage handling, two basis constants, and the removed `apply_request`) |
| Its tests | `tests/test_incremental_inject.py` (58 functions, 99 cases), `tests/test_incremental_inject_route.py` (8) | same normalised diff: 53 lines, the stage entry |
| The shadow-only advisor | `app/incremental_tools.py` over `tool_layer_core.py`, untouched by this lane | it keeps the name `incremental_tools`; it edits nothing and records what a manifest would save |
| The `app.py` seam and the `LAYERS` plus `features.py` registration I had drafted as patches | **not needed, dropped** | `layer_catalog.NEW_ROWS` and `ADOPTED_DIRECT` register the layer and `more_layers.apply_more` runs it; `app.py` has no call of its own |
| My old-name copy | local branch `backup/layer4-incremental-tools-4ef8123` | nothing on dev is overwritten |

So this lane's code adds nothing beyond what is on dev. **What this change adds is what was missing around it:** the
premise checks, the measurement from the real store, the economics, a mutation check that can be re-run
(`scripts/incremental_inject_mutations.py`, 30 mutants, with a guard test that its anchors stay valid), and the latency
numbers. The layer is wired but, on the traffic this repository measures, almost certainly inert (premise 8).

## 1. Premises that fail against the code (observed unless marked)

1. **The gateway answers no slice request.** `messages()` (`app.py:1218`) rewrites the body and calls `_forward`
   (`app.py:1685`), which relays upstream bytes untouched (`upstream.aiter_raw()`, `app.py:1741`; `StreamingResponse`,
   `app.py:1769`). The stream observer only observes and stands down on any `tool_use` (`app.py:1591`). The harness
   runs the tool and sends the result in its NEXT request. A gateway-answered slice needs the stream intercepted and a
   second upstream call: new infrastructure, a model round trip, far over 200 ms. **Phase two.**
2. **The model cannot ask the gateway for anything.** It can call only tools in the `tools` array the harness sent; a
   gateway-added tool changes `tools`, the FIRST block of the cached prefix (`tool_subset.py:10`), and the harness
   would get a `tool_use` it does not define. The only route that needs no new infrastructure is the harness's own
   range tool (Read with `offset` and `limit`, Grep run narrower), which the manifest names. **Whether a model follows
   that sentence is unverified**: no model has seen a manifest, and shadow mode cannot show it.
3. **"The full result stays in a local cache for later requests"** has no wire path: nothing can ask the gateway for it.
   The cache is filled in `on` so a phase-two loop and the tests can read it; in v1 nothing does.
4. **A manifest must be replayed on every later turn, forever.** The harness resends every earlier result unchanged
   (the analyzer's resend factor is 273.7 overall, 112.2 per session at the median:
   `2026-12-21-step-one-traffic-measurement.md` section 3.4). One turn with the full text turns the cached prefix into a miss
   from that block on, so each decision is made once, recorded, and never revisited. A changed decision on a thinking
   session is worse than a miss: the preserved-thinking prefix check rejects an earlier message that changed after a
   thinking block (`importance_prune.py:26`; a 400 on some models), and a ledger lost to a restart would do exactly
   that. So a request that asks for thinking, or carries a thinking block, is left alone. How much traffic that
   excludes is unmeasured; shadow counts it.
5. **No "atomic" marker exists** in a tool definition or result. The rule becomes a named list plus a default-deny route
   table (only `Read` and `Grep`); the harness field names are the documented Claude Code schemas, unverified against a live harness.
6. **The store cannot say how big tool results are or how often a part is enough.** The gateway ledger holds tokens, tier,
   model, reason and a session id; the event rows the analyzer folds hold the same kind of fields. No tool-result body,
   size, tool name or offset is stored. Reading the harness transcripts for them is a credential-bearing read that needs
   a sanitizer nobody has built or authorised. Section 2 measures the one thing the store can give.
7. **The 10 % rule has no denominator and counts only full re-fetches.** A slice also costs an extra agent turn. Section 3
   prices both.
8. **The layer's first check is a session id, and Claude Code does not send one.** `session` is read from `x-session-id`
   (`app.py:1227`), and the gateway's own comments say a client that does not send it includes Claude Code
   (`app.py:904`; `cli/src/peek/tagline.js:434`). No layer derives a key: a search of `app.py`, `more_layers.py`,
   `layer_kit.py`, `learning_store.py` and `cache_prefix.py` for `user_id`, `metadata` and a session fallback found
   nothing. With no session the layer skips (`incremental_inject.py:777`, reason `no_session`; the cache layers do the same,
   `cache_prefix.py:398`). **Inferred consequence: on Claude Code traffic, which is all of the measured traffic, the
   layer does nothing in `on` and in `shadow`.** Unverified: whether a live Claude Code request carries the header (two
   comments say it does not; I sent no live request), and whether `metadata.user_id` could serve as a key.

## 2. Measurement: how much does one turn add to a conversation (observed, the real event store, 2026-12-23)

**What the store can give, and what it cannot.** Per call it holds provider-reported tokens. So the only size signal is the
growth between two consecutive calls of one conversation: `growth = prompt(k+1) - prompt(k)`, where prompt is fresh input
plus cache reads plus cache writes, and `content = max(0, growth - output(k))` because the previous reply is part of the
next prompt. It measures a TURN, not one tool result: parallel results add up, so "a result of 2,000 tokens or more" is an
upper bound on how often one result clears the gate. It cannot say which tool, whether the content was a Read, or whether
a later turn needed only part of it.

**Method.** `~/.cheaper/events`, 5 segments, 651,743 log lines, 0 bad, folded through the product's `store.fold`
(`scripts/traffic_analysis.py`). Population: Claude Code calls with provider-reported usage and a 2xx status since
2026-08-01: 143,178 calls in 309 sessions. Main thread only (72,104 calls): sub-agent calls (71,074) are excluded because
their histories interleave. 71,422 turns between consecutive calls; a prompt that shrinks by more than 1,000 tokens
starts a new context (373 seen, not counted). The script ran through heavy-run and prints aggregates only.

| | p50 | p75 | p90 | p95 | p99 |
|---|---|---|---|---|---|
| growth per turn, tokens | 1,211 | 2,063 | 3,665 | 5,645 | 13,148 |
| content per turn (growth minus the reply), tokens | 280 | 731 | 1,890 | 3,369 | 10,437 |

- **9.3 % of turns** (6,631 of 71,422) add 2,000 tokens or more of content: an upper bound on how often the size gate opens.
  26.1 % of turns grow by 2,000 or more counting the reply.
- Those 9.3 % of turns carry **83 %** of all appended content tokens: the distribution is a long tail.
- **The tail is not credible as single results.** 309 turns add 25,000 tokens or more, holding 99.9 M of the 129.2 M
  content tokens (77 %); the 99th percentile of an eligible turn is 460,000 tokens. Two readings, neither checked:
  calls missing from the store make a long gap look like one turn, or a conversation loaded a huge context at once.
  Below, the 25,000-token turns are clamped to 25,000 (and a second run drops them).
- Eligible turns by size (clamped run): 2k to 5k: 4,484; 5k to 10k: 1,382; 10k to 25k: 456; 25k and up: 309 (clamped).
  A context lives a median of **63 more calls** before it resets (p10 4, p90 315).
- The bucket token sums equal the by-month token totals in all three runs (129.2 M, 37.1 M, 29.3 M), a check on the
  script's bookkeeping, not on its premise. An earlier run mislabelled its buckets by one; this one is the corrected script.
- **Not measured, and not measurable here:** the share that are Read or Grep results, the share a later turn needs only
  part of, the share of requests with thinking (a stand-down), and quality. Shadow mode is the instrument for the first
  and third, and only if the layer has a session id (premise 8).

## 3. Economics after cache pricing (observed inputs, modelled outcome)

Each eligible turn j with content T tokens, replaced by a manifest of M = 200 tokens (an assumption), is priced with the
catalog's own rates for that call (`pricing.rates_for`: the call's cache-write mix and its blended input rate).

- **First appearance.** The new tail is billed as a cache write (more than the fresh rate). Saving = (T - M) x the call's write rate.
- **Re-sent.** The same tokens ride in every later call of that context at the cache-read rate, and the manifest rides
  instead. Saving = (T - M) x the blended input rate of each later call, until the context resets.
- **A follow-up turn.** If the model asks for a part (or the whole), the harness runs a tool and the next request reads
  the entire prompt again. Cost = the prompt's tokens x the blended input rate at that turn. A slice costs this too.

| Share of the population's spend | uncapped | turns of 25k+ clamped to 25k | those turns dropped |
|---|---|---|---|
| ceiling if the model never asks again | 9.4 % | **6.9 %** | 6.5 % |
|   of which first appearance | 3.4 % | 1.1 % | 0.9 % |
|   of which re-sent in later calls | 5.9 % | 5.8 % | 5.6 % |
| cost if EVERY eligible result were followed up | 8.7 % | 8.7 % | 8.1 % |
| break-even follow-up rate, all turns | 52 % | **44 %** | 44 % |
| break-even, per result: p10 / p50 / p90 | 14 / 43 / 84 % | 14 / 41 / 80 % | 14 / 41 / 80 % |

Reading it:
1. **It is a ceiling, not a forecast.** It assumes the manifest always suffices, no answer gets worse, and the context
   survives the median 63 calls. Re-sent cache reads are 84 % of the clamped ceiling: the saving is mostly the cheap
   per-call reads of tokens that were never put in the context, so it grows with session length and shrinks with every
   compaction or clear.
2. **73 % of the uncapped first-appearance figure (2.5 of 3.4 points) comes from the 309 outlier turns**; do not quote
   the uncapped 9.4 %.
3. **What the 10 % rule protects.** A follow-up rate above about 44 % loses money on average, so 10 % is conservative
   on average. It is not conservative for every result: for the tenth of results with the lowest break-even (14 % or
   less) a 10 to 14 % follow-up rate already loses. The 2k to 5k bucket (68 % of eligible turns) breaks even at 38 %.
   And the rule counts full re-fetches only, while a slice costs the same extra turn.
4. **No quality effect is in these numbers.** A manifest that hides a detail the model needed shows up as a wrong
   answer, which no miss tracker sees.

## 4. Evidence on the landed module (`incremental_inject.py` at `origin/dev` `b9badd6`)

- **Tests, stand-in runner (observed):** `test_incremental_inject.py` 99 passed, 0 failed on `fmp-2022-1`, using a stdlib
  stand-in for the three pytest features the file uses (remote hosts have no pytest). Heavy-run record
  `20261223T225918-13687` (the control of the mutation run); the latency run is `20261223T225821-10967`.
- **Tests, real pytest (observed):** **140 passed in 1.8 s** with real pytest (Python 3.11, `CHEAPER_FEATURES_FILE` pointed at an absent file; heavy-run `--local`, 2026-12-23): `test_incremental_inject.py` (99 cases), `test_incremental_inject_route.py` (8, the real `/v1/messages` route), `test_incremental_inject_mutations.py` (3, the anchor guard added here) and `test_tool_layers.py` (30, the advisor's tests: its doc said they had not been run under pytest, and they pass).
- **Mutation check:** 30 single-line breaks of a guard, each applied once to a scratch copy; control green first.
  **30 of 30 killed by the named test** (stand-in runner, `fmp-2022-1`). Real pytest, through the landed script:
  **30 of 30 killed by the named test**, control 99 passed (heavy-run `--local`, the same slot as the line above). The guards broken: the 2,000-token gate made inclusive, atomic skip, route check, error results, the pin on a
  re-fetch, the 10 % limit made inclusive, the 20-manifest floor made exclusive, a disabled tool still condensed, the kill
  header, a typo meaning `on`, `CHEAPER_LAYERS_DISABLE`, shadow rewriting the request, history not replayed, a resumed
  session not exempt, an unseen history result decided late, both thinking stand-downs, the full text not cached, a
  follow-up turn not recorded as spent, a shadow row claiming a saving, the resent row sharing the layer name,
  `context_management` stacked, no session accepted, an image result condensed, a reversed line range, an untruncated
  slice, FIFO for LRU, an unbounded manifest, a missed flip, a narrowed fetch counted as a miss.
  **Two defects were found in the first version of that check and fixed in the landed script.** (1) Two mutants of the
  same source size written in the same second reused one `.pyc` (Python's cache key is mtime and size), so a kill was
  measured against the wrong mutant: the script now writes and reads no bytecode. (2) The manifest size cap survived,
  because every part of a manifest is clipped and no real input reaches the cap: a test now passes it a 5,000-character
  label. A guard test (`test_incremental_inject_mutations.py`) fails at once if an anchor moves, so the check cannot go stale.
- **Latency (observed, `fmp-2022-1`, the gateway's own timer):** a 1.59 MB history with 100 re-sent results is **p50 0.61 ms,
  p95 0.66 ms** per request; the first appearance of a 100,000-character result costs about 1.2 ms, a 1 MB one (about 250,000
  tokens) about 8.7 ms and a 4 MB one about 15 ms. The ceiling is 200 ms at p95. The suite also asserts the ceiling.
- **Not run:** the whole gateway suite, CI, any live request, any model that saw a manifest.

## 5. What this layer adds beyond the others (observed, read in the code)

| Layer | What it does to a tool result | Relation |
|---|---|---|
| `incremental_tools` (the advisor) | records what a manifest would save and a per-tool re-ask rate; edits nothing | the same idea without the edit; keeps its name and its catalog row |
| `layers.py` trim (`context_management`) | the provider clears old results by count and age | not stacked: with an edit on the body this layer stands down |
| `array_trunc`, `field_prune` | one JSON array, one JSON object | a numbered file read or a search-hit list is neither |
| `importance_prune`, `branch_prune` | drop whole earlier exchanges or abandoned read-only rounds, on a cold cache, replayed from a memo | the same discipline (decide once, replay, stand down on thinking); this layer condenses ONE result on its first turn and keeps the round. Neither is ordered against the other; whoever lets both act on one request must fix an order so each digests the bytes the other leaves (unverified) |
| `delta_context`, `hoist` | place one `cache_control` breakpoint on the stable prefix | the generic stage runs this layer first, so they digest the bytes that are sent |

## 6. Open items and decisions (none blocks anything that has landed)

1. **A session key.** The layer needs one and Claude Code, per the repo's own comments, sends none (premise 8). Options:
   derive a key from a stable field the harness does send (`metadata.user_id`, whose shape is **unverified** here), or leave
   every per-session layer inert on Claude Code. This is the first thing to settle: it decides whether any of the
   per-session layers act on the traffic measured in section 2. It touches the callers of `decide`, so it is the
   decide-path owner's call.
2. **Turn it on only through `shadow` first.** `CHEAPER_LAYER_INCREMENTAL_INJECT=shadow` records what a manifest would
   save and, from repeat fetches, how often a session asks again. Do not set `on` until those numbers, the share of
   requests without thinking, and a live-harness test that a model follows the manifest's sentence exist.
3. **After an auto-disable** (above 10 % misses over at least 20 manifests) a tool stays off until a restart or a reset.
   Say whether it should return by itself after some time.
4. **The 10 % limit.** It is the spec's number. Section 3 shows it is conservative on average and not for every result;
   keep it or set it from a measured break-even once the follow-up rate is known.
5. **Phase two** (not built): a gateway-owned tool injected from a session's first request, stream interception, a second
   upstream call spliced into the same reply (thinking blocks, signatures and usage across two calls must survive), a
   per-request opt-in for the latency, and a persisted ledger so a restart does not end the layer for a running session
   (a privacy question: fingerprints on disk). Then shell output and MCP results could be served, because the gateway,
   not the harness, would serve the slice. `extract_slice`, `serve_slice`, the cache and the manifest shapes for JSON and
   plain lines already exist and are tested.
6. **A restart ends the layer for a running session** (one prefix rewrite, then stable). Accepted for now.

## 7. Task-support lock-step status

Application code and docs, so the full lock-step applies. This lane has no independent reviewer.

| Phase | State | Evidence or reason |
|---|---|---|
| issue-reporter | done | section 1: eight premises with their evidence |
| backlog-groomer | done | section 6 |
| sprint-planner | done | the order: reconcile with dev, measure, check, document |
| dev-implementer | done | the library (now on dev under `incremental_inject`), the mutation script, its guard test, this doc |
| reviewer | **not run** | author only; an advisor consult was refused (rate limit) |
| qa-runner | done, scoped | section 4; scope stated there |
| reviewer-qa | **not run** | no independent review of the test selection or the mutants |
| uat-releaser | N/A | nothing here changes a request or a screen |
| auditor | partial | overlap in section 5 and premises in section 1; no separate audit pass |
| sprint-reporter | this table | what ran and what did not |

Not run: the account and ads teams and the two AI plan sub-agents (requirements, teams): a skipped phase, not a completed one.
