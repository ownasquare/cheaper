# Layer 2: dynamic tool-schema subsetting (`tool_subset.py`), shadow-only

Spec: section 2 of `2026-12-20-net-new-layers-spec.md`. Why it is not a removal layer, with the provider
pages and the ledger ceiling: `2026-12-20-tool-subset-feasibility.md` (read that first).

## What it does

For every Anthropic Messages request that carries `tools`, it decides which tools it **would** keep, estimates
what dropping the rest would be worth **net of the cache break a change of the set causes**, and records counts.
It returns the caller's own body, unchanged, in every mode: `shadow` observes, and `on` is read as `shadow`
(counted as `on_ignored`). Default `off`. Nothing here edits a request, `router.py`, `decide`, a fingerprint
table, effort code, `app.py`, the tagline or the dashboard.

Files: `cli/assets/gateway/app/tool_subset.py`, `tool_relevance.json` (the static map, like
`output_budgets.json`), `cli/assets/gateway/tests/test_tool_subset.py`, and for the ceiling
`scripts/tool_subset_ceiling.py` with `test_tool_subset_ceiling.py`.

## The decision (pure, deterministic, the same on every turn)

| Part | Rule |
|---|---|
| Candidates | Plain custom tools only. A dated `type`, a toolset, an MCP toolset, a tool with `defer_loading`, a tool with `cache_control` (the breakpoint) and any entry without a usable name are never candidates and are never counted as savings. |
| Base | Top `k` candidates (default 4, clamped 1 to 12, `CHEAPER_TOOL_SUBSET_K`) by score against the **first user message**: name words x3, the first 240 characters of the description x1, the static map x4 per hit. Ties go to the client's order. The static always-on tools do not use a slot. **No overlap, no base, nothing is dropped** (`no_signal`). |
| Keep | Base, the static always-on tools (`tool_relevance.json` `always`), `x-cheaper-always-tools`, every tool named by a `tool_use` anywhere in history, every tool named by a `tool_reference`, and the `tool_choice` tool. Kept tools stay in the client's own order. |
| Sticky | A registry keyed by (session, digest of the incoming `tools`) pins the base, bounded at 500 entries. A lost entry is re-derived from the first user message and gives the same base (tested). A sub-agent that shares the session with another `tools` array is another key. |
| Floor | A drop under 1,000 estimated tokens is `below_min_drop` (`CHEAPER_TOOL_SUBSET_MIN_DROP`). |

Skip reasons (the event `action` is `skip:<reason>`): `provider`, `shape`, `no_tools`, `no_session` (nothing can
be sticky without `x-session-id`), `client_defers` (any `defer_loading` tool or a `tool_search_tool_*` entry),
`no_candidates`, `no_signal`, `nothing_to_drop`, `below_min_drop`, `error:<Exception>`.

## The accounting

Tokens are estimated at 4 characters each: a **low** count, so a saving is understated, never overstated. Each
response is folded in by `post_usage` in fresh-input-token equivalents (read 0.1x, 5-minute write 1.25x, 1-hour
write 2x), valued at the **call's own class**:

| Turn | Gross | Loss |
|---|---|---|
| Warm, set unchanged | `0.1 x min(dropped, cache_read)` | 0 |
| Cold, set unchanged | `w x min(dropped, cache writes)` | 0 |
| No cache | `1.0 x min(dropped, input)` | 0 |
| **The set changed** | 0 (claims no saving) | `(w - 0.1) x cache_read` |

A response with no cache split records no estimate: unknown stays unknown. No row is written to `layer_events`
with `tokens_avoided`: a shadow estimate is not a saving, so nothing reaches the savings totals, the tagline or
the dashboard.

## Switches and per-request markers

- `CHEAPER_LAYER_TOOL_SUBSET=off|shadow|on` (default `off`; `on` is read as `shadow`). `CHEAPER_LAYERS_DISABLE=1`
  and the request header `x-cheaper-layers-off: tool_subset` (or `all`) turn it off, and the header wins.
- `x-cheaper-always-tools: A,B` keeps those tools (at most 64 names of 128 characters). It is a request header,
  read from `req_headers` because `_fwd_headers` strips every `x-cheaper-*`.
- `CHEAPER_TOOL_SUBSET_K`, `CHEAPER_TOOL_SUBSET_MIN_DROP`: see the table above.

## How to read the result

Counters live under `tool_subset.` in `GET /api/v1/layers` once the wiring change is in. They are counts and sums
only: no prompt text, no tool name and no session id is stored. The three questions of the feasibility doc:

| Question | From the counters |
|---|---|
| (a) Share of input that the candidate schemas are | `tools_tokens_est_with_usage_sum / input_tokens_with_usage_sum` (same requests on both sides) |
| (b) How often the tool set changes | `digest_new / requests` per (session, digest); `changed / requests` for the kept set |
| (c) Whether the client already defers | `deferred_sum`, `search_tool_requests`, and `skip:client_defers` over `requests` |
| Would-be miss rate | `miss / requests`, split `miss.history_use`, `miss.reference`, `miss.tool_choice` |
| Net shadow value | `shadow_net_pos_est_sum - shadow_net_neg_est_sum`, with `shadow_breaks` and `shadow_loss_est_sum` |

## Latency and failure

Pure Python over the body: no network, no disk beyond one `stat` of `tool_relevance.json`. The decision is
timed with the `layer_kit` timer (`overhead_ms` on each event); the test pins a 150-tool request under the
200 ms budget. A fault inside the decision is caught, counted as `skip:error:<Exception>`, and the caller's
body is returned untouched.

## How it fits with the other layers

- `hoist` and `delta` digest the client's original `tools` and place a breakpoint; this layer never changes
  `tools`, so their anchor does not move. Its wiring stage runs before them, as the survey fixes the order
  (rewrite, tool subset, prune, then hoist, delta, budget).
- `budget`, `cascade` and `decompose` already skip any request that carries tools.
- Layer 1 (query rewrite) runs before this stage, but the stage scores the caller's **original** `body`, not
  the rewrite's output, so a rewrite of the first user message cannot move the base.
- `learning_store` reads `body`, not the layer-edited body, and this layer edits nothing.

## Tests

`test_tool_subset.py` (known answers, hand-computed from the fixture): the body is returned untouched in every
mode and for twelve kinds of malformed input; the kill switches; previous-turn tools, `tool_reference` names,
the `tool_choice` tool, the always header and the static always-on tools are never dropped; provider tools,
toolsets, deferred tools and the breakpoint tool are never candidates; the kept order is the client's; the set
is identical on the next turn whatever the new text says, after a restart, and after compaction; a sub-agent's
other tools array is its own key; misses and changes are counted apart and a need is counted once; the net
accounting charges the turn the set changes and claims no saving that turn; unknown usage is unknown; no tool
name or prompt text reaches an event; a 150-tool request is decided inside the latency budget.
`test_tool_subset_ceiling.py`: the ledger script priced by hand per call class.

## Not verified

- Any live provider call. No key is used here.
- The size of real tool schemas, the rate of tool-set changes, and how many clients defer: unknown until the
  shadow flag has run on real traffic.
- The quality of `tool_relevance.json`: starting data.
- `on` is not implemented, by design. What would justify it is in section 7 of the feasibility doc.
- Windows: not run.
