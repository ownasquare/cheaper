# Dynamic tool-schema subsetting: feasibility (step zero)

Written 2026-12-20 by the thread that builds layer 2 of 6 (spec section 2 of
`2026-12-20-net-new-layers-spec.md`; premise checks in section 4 of `2026-12-20-net-new-layers-survey.md`).
Labels: **observed** means read in this tree or on a provider page during this thread; **measured** means a
number a command produced; **inferred** means neither; **unverified** means not checked at all.

## 0. Verdict

Phase one ships `tool_subset.py` as a **shadow-only** layer: it decides which tools it would keep, estimates
what that is worth net of the cache break a change causes, and never changes a request. It does not remove a
tool from a request in any mode. Five reasons, each below:

1. The ledger **cannot measure** the three things the spec's premise rests on: how big the tool schemas are,
   how often a session's tool set changes, and whether the client already defers tools (section 3). The shadow
   counters are the instrument that can, so building the instrument is the first deliverable.
2. `tools` is the first block of the cached prefix and the provider says that modifying tool definitions
   invalidates the entire cache (section 2). On this traffic one such break costs 485 to 1,939 calls' worth of
   saving (section 4), more than the median session runs (203 calls), so the layer could only win if the set
   were chosen once and essentially never widened.
3. The spec's "when the model asks for a missing tool, re-send the full set" has **no sound signal** for plain
   removal (section 6): the model can only call a tool it was sent.
4. The provider already ships the cache-safe mechanism (`defer_loading` plus a tool-search tool, and
   mid-conversation `tool_addition` / `tool_removal`). Using it is a different, larger change with blockers
   that cannot be tested here (section 7). It is the phase-two route.
5. This Claude Code client, observed in this very session, already defers most of its tools behind a
   `ToolSearch` tool, so the ceiling for any gateway-side subset is the tools the client still sends in full.

`on` is accepted in the environment variable and treated as `shadow` (counted as `on_ignored`); the Feature
row offers `off` and `shadow` only.

## 1. What the gateway sees (observed)

- `messages()` (`cli/assets/gateway/app/app.py:1025`) parses the body, runs `decide`, then
  `layers.apply_request` and `more_layers.apply_more`, each returning `(body, headers, on_complete)`.
  `tools` and `tool_choice` ride in that body untouched. `app.py` contains no reference to `tools`.
- **The router requires no tool.** `router.py` mentions `tools` in five lines (964, 965, 989, 1001, 1006) and
  all are the Meta route reading only whether any tools are present (`_body_has_tools`), to pick a Meta target.
  The Claude `decide` path never reads `tools`, and a Meta-named request returns before `apply_more`. So no tool
  is sent "because the router requires it", and none is invented.
- History refers to tools by **name only**: `tool_use.name` (paired with `tool_result.tool_use_id`), and
  `tool_reference.tool_name` inside a `tool_result` or a search result. `tool_choice` names one tool as
  `{"type": "tool", "name": ...}`.
- Three existing layers already skip a request that carries tools (`lk.has_tools`: `output_budget`, `cascade`,
  `decompose`). A request with tools is exactly the one most layers leave alone.
- `session` is `request.headers.get("x-session-id") or ""` (`app.py:1034`), empty when the client sends none.
  `_fwd_headers` strips every `x-cheaper-*` header, so `x-cheaper-always-tools` is read from `req_headers`.
- `cache_prefix.analyze` models `tools` as the leading "head" segments of the prefix and `hoist` places a
  breakpoint at the end of the head, so a layer that edits `tools` upstream of them moves their anchor too.

## 2. What the provider says (read 2026-12-20 on platform.claude.com)

| Claim | Page | What it means here |
|---|---|---|
| The cache follows `tools`, then `system`, then `messages`. "Modifying tool definitions" invalidates the **entire cache**; changing `tool_choice` invalidates only the messages cache. | Tool use with prompt caching, "What invalidates your cache" | A subset that changes between turns costs a full rewrite. A `tool_choice` change alone leaves the tool block alone. |
| On models with preserved thinking, editing the tools can make a request that sends the thinking blocks back fail with a **400**. | same page, "Changes that can also cause a 400 error" | The set must not be introduced or changed in the middle of a conversation that already has thinking. |
| `defer_loading: true` keeps a tool out of the prefix; a discovered tool is appended inline as a `tool_reference`; every definition is still sent in `tools` on every request; one tool at least stays non-deferred; a deferred tool cannot carry `cache_control` (400); a `tool_reference` to an undeclared tool is a 400. | Tool search tool; Tool use with prompt caching | The provider-native route (section 7). A `tool_reference` in history is also a reason to keep that tool. |
| "Editing the `tools` array invalidates the prompt cache for the entire conversation." With the `inline-tools-2026-09-15` beta the full set stays in `tools` and `tool_addition` / `tool_removal` blocks in a `role: system` message change what is offered. | Mid-conversation system messages and tool changes | A second cache-safe route, in beta, with placement rules. |
| Tool search "typically reduces [definition size] by over 85 percent"; best for 10 or more tools or over 10k tokens of definitions. | Tool search tool | The provider's own figure for the same goal. Not measured on this traffic. |
| **Not stated in the pages read:** whether a `tool_use` block in history needs its tool still defined in `tools`. | searched "tool_use history tools parameter", "tool_choice must be defined", "tools previous turns removed tool tool_use": no matching passage | Treated as "yes, keep it". No live call was made: the gateway holds no key of its own and this thread does not use credentials. |

## 3. The three questions, and what can answer them

| Question | The ledger | The instrument |
|---|---|---|
| (a) What share of input tokens are the tool schemas? | **Cannot.** The store holds provider token counts per call, never a request body or a `tools` array (`store.py`; the header of `traffic_analysis.py`). It carries the cache split, which is enough to price a saving, not to size a schema. Section 4 therefore **sweeps the schema size as an input**; it is a model, not a measurement of the size. | Shadow counters `tools_tokens_est_with_usage_sum` over `input_tokens_with_usage_sum`: the same requests on both sides of the ratio, tool tokens at 4 characters each (a low count). |
| (b) How often does the tool set change between turns of one session? | **Cannot.** | `digest_new` over `requests`, counted per (session, tools digest), so a sub-agent that shares the session and sends another array shows once as new and then as repeat, never as a change on every turn. `changed` counts the kept set differing from the previous request's. |
| (c) Does the client already defer tools? | **Cannot.** | `deferred_sum`, `search_tool_requests` and the `client_defers` skip (a request with any `defer_loading` tool or a `tool_search_tool_*` entry is left alone). |

For (c) there is one observation, and it is about this client only: the tool list of this very Claude Code
session names well over a hundred tools with no schema, to be loaded through a `ToolSearch` tool before use,
beside the dozens it sends in full. **Observed in the session's own context; not measured at the gateway.** It
means that for this client the candidates are only the tools it still sends in full, which are the core tools a
conversation reaches for first. Whether the wire carries `defer_loading` or the client withholds the schemas
some other way is **unverified**: both leave the same candidates.

## 4. The ceiling on the real ledger

**Measured on 2026-12-21, on this Mac's event ledger,** by `scripts/tool_subset_ceiling.py` through heavy-run
`--local` (exit 0): 137,755 priced in-session calls over 267 sessions, total spend [amount omitted] (input
[amount omitted]). The script prices, per call class, what dropping `D` tool-schema tokens is worth (a call that read
its prefix saves `D` at 0.1x, one that wrote it at 1.25x or 2x) and what one change of the tool block costs
(that call's own rewrite exposure). **`D` is an input, not a measurement**: the ledger cannot size the schemas
(section 3). Calls per session: median 203, p90 1,201; 356 calls came after a gap over an hour. A session's
first call carries 78,299 (p05) to 194,008 (median) prompt tokens, so the schemas are some slice of a large
cached prefix; that is an upper bound, not a size. To reproduce:

```bash
python3 scripts/tool_subset_ceiling.py --summary
```

| `D` dropped from every call | Ideal saving, share of total spend | share of input spend | Calls to repay ONE break | Net if widened once on call 2 | on call 10 | on call 40 |
|---|---|---|---|---|---|---|
| 2,000 | +0.43% | +0.48% | 1,939 | -1.40% | -1.08% | -1.05% |
| 4,000 | +0.86% | +0.96% | 969 | -1.39% | -1.07% | -1.02% |
| 8,000 | +1.72% | +1.93% | 485 | -1.38% | -1.04% | -0.95% |

"Ideal" is a subset chosen on call 1 and never changed: no break and no capability lost. "Widened once" sends the
full set from call `k`: calls before `k` save `D`, call `k` pays its own rewrite exposure, calls after save
nothing. 195 to 263 of the 267 sessions have more than `k` calls and so widen.

**Reading.** Even if the schemas were 8,000 tokens and the choice were never wrong, the ceiling is about 1.7%
of spend. One break costs 485 to 1,939 calls of that saving, and the median session runs 203 calls (p90 1,201),
so most sessions cannot repay a single break. Widening once per session turns every row negative, by about 1.0%
to 1.4% of total spend, which is more than the ideal case gains. A subset would have to be wrong less than
about once in 485 to 1,939 calls to break even, which is gate 3 of section 7.

**Caveats, none of which flatters shipping.** The break is priced at the 5-minute write rate (traffic_analysis'
rewrite exposure); a client that writes 1-hour caches pays 2x, so the table understates the loss. I did not
measure the 1-hour share. Every call is assumed to carry the whole tool block, so a sub-agent with fewer tools
would save less. The verdict in section 0 does not rest on this table: it rests on the provider pages
(section 2) and on the missing miss signal (section 6). What the table adds is the size of the prize.


## 5. The cache risk, and why "sticky" is necessary but not enough

Cache reads are 98.2% of input tokens and 76.3% of input spend on the real ledger (the figures the board
records for `local_21c881f1`'s run of `scripts/traffic_analysis.py`; **this thread has not re-run it**).
Dropping `D` tool tokens from a call that reads its prefix saves `0.1 x D` fresh-token equivalents. One change
of the tool block rewrites everything cached behind it: `(w - 0.1) x C` for a cached prefix of `C` tokens, with
`w` 1.25 (5-minute) or 2 (1-hour). At `D` 4,000 and `C` 100,000 that is 400 saved per call against 115,000 lost
per break, so one break needs about 290 calls to repay. That is arithmetic on invented sizes, not data: the
smoke run of the library shows the same shape (a 20,000-token cached prefix, 1,364 droppable tokens: 136
saved per warm turn, 23,000 lost on the turn the set changes), and section 4 will carry the ledger's own figure.

What the code does about it (each is a test in `test_tool_subset.py`):

- The base subset comes from the **first user message**, the one text identical on every turn because the
  client re-sends its history. It is never re-scored on the current turn's text, so it cannot flap.
- The set widens only through the keep rules (a tool used in history, named by a `tool_reference`, forced by
  `tool_choice`, or listed in `x-cheaper-always-tools`). Each widening is a would-be break, counted as `changed`,
  and charged on the turn it happens.
- A small registry keyed by (session, digest of the incoming `tools`) pins the base, so a compacted history
  does not move it. A lost entry is re-derived from the first user message and gives the same base.
- A sub-agent that shares the session with another `tools` array has its own key, so it is a different prefix,
  not a change in the first.
- Nothing is applied without a session id: nothing can be sticky without one.

None of that makes removal safe. It makes the shadow estimate honest. The thinking-400 rule above means the set
could not be introduced or widened mid-conversation on a thinking model, and nothing in the gateway can tell
which models preserve thinking. That alone keeps removal out of this version.

## 6. The miss signal

The spec: "if the model later asks for a missing tool, re-send the full set and count a subset-miss."

| Candidate signal | Sound? | What it detects |
|---|---|---|
| The model "asks for" a tool it was not sent | **No.** The model can only call a tool it received; asking is prose, not a call. | Nothing the gateway can read. |
| A `tool_use` of a name outside the subset that was sent, read from the next request's history | Sound, narrow | A hallucinated call, after the fact. It is the one case where the model did **not** work around the gap, so it is the rare case. |
| Text such as "I do not have a tool for" | **No.** A language heuristic with false positives and negatives. | Not used. |
| In **shadow**, the full set was sent, so a later `tool_use` of a tool the scorer would have dropped is a real would-be miss | Sound as a measurement, not as a live signal | How often a model that has every tool uses one the base did not choose: counters `miss`, `miss.history_use`, `miss.tool_choice`, `miss.reference`. |
| A tool-search call (`server_tool_use` of `tool_search_tool_*`) under provider-native deferral | Sound and complete for that mechanism | Every search is a visible miss and costs no cache break. |

**Conclusion.** For plain removal there is no sound live capability-loss signal, so the layer stays
**shadow-only**, and this paragraph is the reason recorded in its `Feature` row. The shadow `miss` counters are
the next best thing: they measure the miss rate while the model can still use every tool. **Inferred, not
measured:** under a real subset the rate of needing a dropped tool would be at least that high for the tools the
model truly needed, and some of the rest would be silent workarounds that nothing counts.

## 7. Decision, and the phase-two route

Phase one (this version): the shadow-only library, wired behind `CHEAPER_LAYER_TOOL_SUBSET` (off, shadow).

Phase two, **only if the shadow counters clear these gates** (proposed here; the owner decides):

1. The candidate schema tokens are a real share of input: `tools_tokens_est_with_usage_sum` over
   `input_tokens_with_usage_sum`, large enough that the section 4 table clears the owner's bar at that size.
2. `client_defers` and `deferred_sum` show the clients in use do not already do this.
3. `miss` per session is low enough that one would-be break is repaid: misses per request below the reciprocal
   of the `calls_to_repay_one_break` figure in section 4.
4. The mechanism is the provider's, not removal: keep the full set in `tools`, defer the dropped tools with
   `defer_loading`, add a `tool_search_tool_*`, and read a search call as the miss. **Blockers recorded, none
   tested here:** the gateway would inject a server tool; the client must round-trip `server_tool_use` and
   `tool_search_tool_result` blocks unchanged (unverified for any client); a deferred tool cannot carry
   `cache_control`, so the breakpoint tool must stay non-deferred; flipping `defer_loading` on an existing tool
   is itself a tool-definition change, so it is safe only at the first request of a conversation; the same
   thinking-400 rule applies; and a client with its own tool search would be doubled (hence `client_defers`).

## 8. Not verified

- Any live provider call: no key is used here, so every provider statement above is from the pages, not a test.
- The size of the tool schemas, the rate at which a session's tool set changes, and how many clients defer
  tools: none of these is measured until the shadow flag has run on real traffic.
- That the static relevance map (`tool_relevance.json`) is a good map. It is starting data.
- Anything about a client other than Claude Code, and anything about Claude Code beyond this session's own tool
  list.
