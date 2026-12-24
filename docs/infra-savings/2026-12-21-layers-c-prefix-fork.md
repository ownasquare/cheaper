# Layer 3, `prefix_fork`: step-zero feasibility (phase two, shadow only)

Spec section 3 of `2026-12-21-layers-c-spec.md`; survey section 5 item 3. Written 2026-12-21 on a branch cut
from `origin/dev`, then merged with `origin/dev` `fdc5659`. Labels: **observed** = read in a file or a provider
page this session, source named. **inferred** = follows from observed facts, no control run. **unverified** = not
checked. **measured** = a number a command produced on the real store (section 6).

## 1. Verdict

**Not possible as specified, and mostly already captured.** Nothing can be sent "by reference", so the spec's
"cached once and forked by reference" has no wire form. The part that survives, a byte-identical prefix shared
across sessions, is what the provider already does: its cache key is a hash of the prefix, not of a session
(section 2). What is left is a small, named residue (section 3), and none of it is reachable by a body edit in
the current seam for the client this gateway mostly serves. So this lane ships a **shadow-only observer** that
measures the residue on live traffic, and wires nothing.

**Measured on the real store (section 6.2):** the provider already shares the head for 79% of first calls that
have a live peer. What is left, as a ceiling over about three months of one developer's traffic ([amount omitted] list
price): **[amount omitted] (0.26% of spend) across sessions** and **[amount omitted] (0.59%) across sibling sub-agents**, or [amount omitted] (0.05%)
and [amount omitted] (0.22%) if only the head is recoverable. The sub-agent part needs followers held for seconds, which the
200 ms rule forbids. **Recommendation: leave it off and unwired.** It is "already captured" for sessions and
"not worth the latency" for fan-out; the observer exists so live traffic can overturn that.

| Spec premise | Verdict |
|---|---|
| "The prefix is cached once and forked by reference to each agent" | **FALSE.** No provider accepts a reference (`cache_prefix.py` docstring; the caching page below). |
| "Only agent-specific deltas are sent in full" | **FALSE.** The full bytes go on the wire on every call. |
| "The fork reuses the same cache key" | **ALREADY TRUE** with no help from us, when the prefix and the breakpoint line up (section 2). |
| "Enabled only when the prefix is byte-identical" | **VERIFIED as the right guard**, and it is what the observer measures. |
| "Identify a shared prefix across agent instances" | **Blocked today** by the session key (section 4). |
| "Logged with tokens saved per agent" | **Buildable** as a shadow ceiling only; the saving is not measurable without a marked group. |

## 2. What the provider already does (observed)

Source: platform.claude.com "Prompt caching", read through the docs tool on 2026-12-21.

- **The key is the prefix, not the session.** A write happens only at a `cache_control` breakpoint and stores
  one entry: a hash of the prefix that ends at that block. A later request computes the hash at its own
  breakpoint, then walks back at most 20 block positions looking for an entry some earlier request wrote.
- **Sharing scope.** Caches are isolated per organisation, and on the Claude API also per workspace. Hits need
  100 percent identical segments up to and including the marked block. One gateway usually holds one key, so
  two sessions behind it share a cache when their prefixes match.
- **Order and invalidation.** Prefixes build in the order `tools`, `system`, `messages`. A change to tool
  definitions invalidates everything; `speed`, web search, citations and a thinking or effort change invalidate
  system and message caches, and on some models the tool cache too. So "same bytes in `tools` and `system`" is
  necessary but not sufficient for sharing: speed, effort and thinking settings must also match.
- **Availability.** An entry becomes readable only after the first response starts, so requests sent in parallel
  cannot read each other's write. Lifetime is 5 minutes (refreshed on use) or 1 hour (writes at 2x).
- **Minimum length.** 512 tokens on the 5.x models up to 4,096 on the 4.5 and 4.6 Opus and Haiku 4.5. A shorter
  prompt is processed uncached with no error. `cache_prefix.min_cacheable_tokens` already encodes the table.

## 3. The residue, and who owns each part (inferred from section 2 plus the code read)

Two sessions send the same `tools` and `system`. The provider shares the head when an entry exists at the head
boundary and the request reaches it. That leaves four cases where a head that is byte-identical is still paid
for twice. Only the first is a body edit.

| Case | Why the provider does not share it | Lever | Owner |
|---|---|---|---|
| **A. No breakpoint at the head end.** The client marks nothing, or only a late block. | A write happens only at a breakpoint, so no entry sits at the head boundary and the 20-position look-back cannot find one. | Mark the head end on call 1 of a session whose head another session sent inside the TTL. Today `hoist` waits for call 2 (`first_call`) and tracks one session at a time. | **This lane, shadow only.** Zero for Claude Code: it sets its own breakpoints, so `hoist`, `delta` and this layer stand down (`client_has_breakpoints`). |
| **B. Parallel fan-out.** Sub-agents spawned in one tick. | An entry is readable only after the first response starts, so each sibling writes its own. | Hold followers until the first response starts. That is seconds of latency against the 200 ms budget. | **Not this lane.** A handler seam with a latency cost; nothing to ship here. |
| **C. Cold, no live peer.** | Nothing was written inside the TTL. | A keep-alive ping, which costs a read per ping. | A different layer. |
| **D. Same head text, different cache knobs.** | Speed, effort and thinking settings are rendered into the cached prefix on some models, and the model itself differs. | Align the knobs. The router chooses model and effort, so this is its call. | **Not this lane** (router, effort code: never edited here). |

The observer counts A, B and D from live traffic so the table can be filled with numbers, not guesses.

## 4. The session key is not what the gateway reads (observed)

- `messages()` reads `request.headers.get("x-session-id") or ""` (`app.py:1034`, `:1507`). The repo's own
  tagline doc (`docs/savings-tagline/2026-08-06-cheaper-savings-tagline.md`, "Known follow-ups") says Claude
  Code and Codex do not forward `x-session-id`.
- The Claude Code gateway protocol page (code.claude.com/docs/en/llm-gateway-protocol, read 2026-12-21; the
  first 39,935 of 65,535 characters verbatim, the rest summarised) lists `x-claude-code-session-id`, and
  `x-claude-code-agent-id` and `x-claude-code-parent-agent-id` only on requests from a spawned agent. It never
  names a plain `x-session-id`. Sub-agent ids are "generated fresh each time". Hint headers such as
  `x-claude-code-request-class` are off by default on a custom base URL (`CLAUDE_CODE_GATEWAY_HINT_HEADERS=1`);
  whether the three identity headers share that gate is **unverified**.
- Consequence (inferred): behind this gateway Claude Code sessions arrive with `session == ""`, so `hoist` and
  `delta` return `no_session` and no layer can tell two agents apart. **Whether a sub-agent reuses its parent's
  session id is unverified** (the page does not say).
- So the observer takes a scope key as an argument, never counts `""` as a session, and reads
  `x-session-id`, then `x-claude-code-session-id`, plus `x-claude-code-agent-id`, from the caller's headers.
  Wiring those into the handler is the decide-path owner's seam, and the same gap hits `hoist` and `delta`.

## 5. Boundary with the layers around it

Read on `origin/dev` after fetching on 2026-12-21, and again before the PR: **`tool_subset` has landed** (a
shadow observer called from `more_layers.apply_more`), and `model_switch` is in `LAYERS`. `substring_hoist.py`
and `session_tool_share.py` have not landed. Their branches were read (`git log origin/dev..HEAD`), nothing was
copied, and nothing here depends on any of them.

| Layer | What it does | Boundary with `prefix_fork` |
|---|---|---|
| `hoist` (landed) | One breakpoint at the end of the head, from a session's SECOND call, tracked per session. | Mine is per head across sessions and agents, and observes only. It would only act on call 1, and only when a peer already marked the head. |
| `delta` (landed) | One breakpoint at the end of the run identical to the previous call, per session. | Within one session. No overlap. |
| `cache_prefix.analyze` (landed) | The digests both use. | Reused as is: `fingerprint` digests only `{tools, system}`, so the cost is the size of the head. |
| `tool_subset` (landed, shadow, wired into `apply_more`) | Decides which tool schemas it would keep, and never edits a request. Its step zero notes Claude Code already defers most tools. | If it ever acts, two sessions can send different `tools` for one prompt and stop sharing a head. The observer hashes what it is given, so it must run after any such edit. Its wiring (a mode in `apply_more`, a `count` hook in the sink, `post_usage` from `on_complete`) is the precedent a later `prefix_fork` wiring would follow. |
| `substring_hoist` (branch) | Replaces text repeated inside one session with a pointer. | Within one session, and in messages. No overlap with the head. |
| `session_tool_share` (branch) | Counts byte-identical tool results inside one session. | Same. |

## 6. Measurement

### 6.1 Bound from the step-one report (inferred; the arithmetic is shown so it can be redone)

`2026-12-21-step-one-traffic-measurement.md` (observed there, 137,749 Claude Code calls, 264 sessions): 177 of
264 first calls (67.05%) already read a cached prefix of 1,000 or more tokens. So the provider shares the head
across sessions for two thirds of session starts with no help from us. That leaves **87 cold first calls**.

- A cold first call can gain at most its head, rewritten from a write to a read: 1.15 x head tokens at the
  5-minute write rate, 1.9 x at the 1-hour rate, in fresh-input-token equivalents.
- The population's total, in the same unit (tokens x 1.0 fresh, x 0.1 read, x 1.25 write, output at 5x the
  input price): 137,749 calls x 339,466 mean prompt = 4.68e10 tokens; reads 98.19% x 0.1 = 4.59e9; writes
  1.77% x 1.25 = 1.0e9; fresh 1.9e7; output 137,749 x 876 x 5 = 6.0e8. Total about **6.25e9**.
- Even if all 87 had a live peer with the same head, and every write were 1-hour: 87 x 1.9 x H / 6.25e9 is
  **0.05% of spend at H = 20,000 tokens and 0.53% at H = 200,000**. H is an assumption here; the probe below
  measures it from the first calls that did read.

### 6.2 Probe on the real event store (measured)

`scripts/prefix_share_analysis.py`, run through heavy-run (`--local`, run exit 0, peak 372.5 MB) on
2026-12-21 over `~/.cheaper/events` (645,014 lines folded to 180,903 calls; Claude Code, provider-reported
usage, 2xx, from 2026-08-01). It reproduces step one exactly: **137,749 calls, 264 sessions, 177 of 264 first
calls warm (67.05%)**, so the instrument reads the same population. Dollars are catalog list-price
equivalents, total **[amount omitted]**; a premium is write price minus read price on the call's own mix of 5-minute
and 1-hour writes. Every dollar figure is a **ceiling**: the store has no prefix hash, so a live peer is
necessary, never sufficient.

| Question | Result |
|---|---|
| Median head the provider already shared (cache read of the 177 warm first calls) | **40,721 tokens**. An upper bound on a head: a resumed session also reads its own earlier conversation. |
| Warm rate of a first call with a live peer session inside 5 min | **146 of 184 = 79.35%** |
| ... peer only inside 1 hour (so the 5-minute entry is gone) | 9 of 49 = 18.37% |
| ... no peer inside 1 hour in this store | 22 of 31 = 70.97% (resumed sessions or peers outside this store; unresolved) |

| Case | Calls | Written tokens | Premium ceiling | Share of spend | Head-only (40,721) | Share |
|---|---|---|---|---|---|---|
| **A** cold first calls, any | 87 | 18,702,883 | [amount omitted] | 0.67% | [amount omitted] | 0.13% |
| A with a peer session inside 5 min | **38** | 7,618,557 | **[amount omitted]** | **0.26%** | [amount omitted] | 0.05% |
| A with a peer session inside 1 h | 78 | 16,550,677 | [amount omitted] | 0.61% | [amount omitted] | 0.12% |
| **B** cold sub-agent calls, any | 730 of 68,957 | 90,580,104 | [amount omitted] | 1.44% | [amount omitted] | 0.46% |
| B with a sibling sub-agent call inside 5 min | **334** | 34,524,067 | **[amount omitted]** | **0.59%** | [amount omitted] | 0.22% |

- **Case A** is smaller than the step-one bound predicted (section 6.1) and agrees with it: 87 cold first
  calls (264 - 177, matching), and at most **[amount omitted] (0.26% of spend)** with a live peer, **[amount omitted] (0.05%)** if only the
  head is recoverable. Provider sharing already works: a first call with a peer inside the TTL is warm four
  times in five, and with the peer past it only one time in five.
- **Case B** is the larger of the two and still small: **[amount omitted] (0.59%)** whole-write ceiling, **[amount omitted] (0.22%)**
  head-only, over about three months on one developer's traffic. The gap to the nearest sibling (response-logged
  time): 183 of 334 within 2 s, 89 within 10 s, 27 within 60 s, 35 within 300 s, so about four in five are
  within 10 s, which is what fan-out looks like. It is **consistent with** parallel spawns, not proof of them.
- **What B would take.** The only lever is to make the followers wait for the first response to start, which is
  seconds against the 200 ms latency rule (spec section 8). That is a handler change with a latency waiver, for
  at most 0.22 to 0.59% of spend. Not recommended.
- **Sibling definition.** The store carries no agent id and a sub-agent shares its parent's session id there,
  so a "sibling" is any earlier sub-agent call of the session, including the same agent's own. That can only
  overstate B. Sub-agents may also run a different head from the main thread, so the 40,721-token head-only
  figure is borrowed from first calls and is not a sub-agent measurement.

## 7. What is built (shadow only, wires nothing)

`cli/assets/gateway/app/prefix_fork.py`, tests `test_prefix_fork.py`, one `Feature` row (`wired=False`) and the
layer name. No stage in `more_layers.apply_more`, nothing in `app.py`, no edit to `router.py`, `fingerprints_*`
or effort code. `pre_forward` returns the caller's own body object in every mode, `on` included (counted as
`on_unsupported`, behaves as `shadow`); a fault is counted and swallowed; no text, nothing on disk.

- **Fingerprint.** `cache_prefix.analyze` over `{tools, system}` only: position-aware digests that exclude
  `cache_control`, so moving a marker never changes the identity. Kept: a head hash, a tools-only hash (so a
  shared tools prefix is not hidden by a different system block), the head token estimate, the marker
  positions as a separate layout signature, and a hash of the cache knobs (model, speed, thinking, effort).
- **Registry.** Bounded: 512 heads (LRU), 16 parties per head, expiry at the 300 s TTL. A party is
  (session, agent); an empty scope is never a session (`no_session`).
- **Classes.** Each first sighting of a head is one of `own_repeat` (hoist's case), `first_of_head`,
  `peer_other_model`, `peer_other_knobs`, `parallel_peer` (a peer under 5 s, an assumption, every event carries
  the real gap), `peer_unmarked`, `layout_mismatch`, `already_captured`, `client_has_breakpoints`,
  `would_align`. Only `would_align` could ever become a body edit.
- **Provider outcome.** `post_usage` records whether the provider read at least 80% of the head estimate, per
  class. That is the number the store cannot give: of requests with a live peer, how many the provider already
  served, measured live and per class.

### Proof of record (heavy-run `--local`, 2026-12-21)

- **Gateway pytest at `c2b5d27`, 13 files** (the readers and importers of `layer_kit` and `features`, plus
  the two new files): **271 passed, 4 failed.** One failure was this lane's: the probe test compared a
  rounded premium with a rounded total on a 26-cent fixture (fixed in `7febf6f`, the probe rounds to six
  places). Three were environmental: `test_layers_endpoint::test_the_body_shape_and_defaults` and two
  `test_more_layers_seam` tests read the real `~/.cheaper/features.json`, which holds `{"overrides":
  {"hoist": "on"}}` (assertion output: `{'hoist': 'on'} != {'hoist': 'off'}`, `{'hoist.skip:first_call': 1}
  == {}`).
- **The same three files at `7febf6f` with `CHEAPER_FEATURES_FILE` pointed at a nonexistent path: 24 passed.**
  That is the falsifier for the cause above: the three would have kept failing if the override file were not
  the cause. No control at a tree without this change was run.
- **Mutation check at `092614b`: control 29 passed, 18 of 18 mutants caught, each by the test predicted for
  it.** The first run (at `7febf6f`) caught 17 of 17 required mutants; its 18th, which digests the whole body
  instead of the head, was caught by a different test than the latency one it was aimed at. The latency
  assertion cannot show head-only digesting, so `test_only_the_head_is_digested_never_the_messages` (a spy on
  `cache_prefix.analyze`) now does, and the mutant is required.
- **After merging `origin/dev` (216 commits, which landed `tool_subset` and `model_switch`), at `1ecf11e`:
  23 files, 909 passed, 0 failed**, with `CHEAPER_FEATURES_FILE` pointed at a nonexistent path. The 23 are
  every test file that names `LAYERS`, `FEATURES` or `BY_ID`, plus the `more_layers`, `hoist` and
  `delta_context` tests and the two new files. This is the proof of record for the final code tree.
- **CI on the same head (read back with `gh pr checks 74`):** the Windows launcher and parity jobs pass; the
  Linux "Test suite" fails at "Gateway pytest suite" with `18 failed, 4380 passed, 2 xfailed`: 17 ids in
  `test_max_tokens_adapt.py` and `test_except_extract::test_p95_added_latency_is_under_the_budget_on_large_blocks_and_on_many_blocks`.
  **The 18 ids are identical by name to dev run 50785239415**, and dev runs 50785312511 and 50784913731 show
  the same 17 without the latency test, which is therefore a timing flake and not this change. Playwright is
  skipped behind the red step. The 17 are the dev baseline recorded in the lane notes; this lane touches
  neither file, and the cause of the 17 is not isolated here.
- **Not run:** the rest of the gateway suite outside CI, and anything on live traffic.
- **Latency:** the test asserts p95 under a quarter of the 200 ms budget on a request with about 2 MB of
  messages; the figure was not recorded, and it is not measured on live traffic.

## 8. Accounting

- **Net, as a ceiling, a floor and a break-even, never a guess.** A marker that hits turns a fresh head into a
  read: +0.9 x head tokens. One that misses pays the 5-minute write premium for nothing: -0.25 x head tokens.
  It pays only above a hit rate of 0.25 / 1.15 = **21.7%**. `report()` gives the ceiling and the floor from the
  `would_align` tokens; `net_estimate(hit_rate)` needs a rate the caller names and is `None` otherwise.
- **Shadow events carry `est_tokens_avoided=None`.** The hypothetical figures sit in `detail`, so nothing that
  totals the ledger can read a shadow as a saving (the way `hoist` and `delta` set it only for a call they marked).
- **Dollars.** `Metrics.record_layer_event` (`metrics.py` about 744 to 812) values `dollars_avoided` on write
  from `model`, `tokens_avoided` and `token_class`, and stores NULL for a model outside the catalog. It prices
  only `cache_read` and `in_tok`, so whoever wires this passes a write-to-read conversion as fresh-input
  equivalents with `token_class="in_tok"` and the routed model. Nothing is derived in a reader. (The batch
  survey's "no dollar column" line was corrected by the dispatcher; this doc follows the code.)
- **Latency.** Only the head is digested, not the messages. The test runs a request with about 2 MB of
  messages and asserts p95 well under the 200 ms budget; the figure was not recorded (see the proof of record).

## 9. Not verified

- **Whether Claude Code sends the identity headers through this gateway**, and whether the three share the
  hint-header gate (`CLAUDE_CODE_GATEWAY_HINT_HEADERS`). The protocol page was read from a fetch whose last
  25,600 characters were a model summary. The session-key consequence for `hoist` and `delta` is **inferred**.
- **Whether a sub-agent reuses its parent's session id** (the page does not say), and so whether two agents of
  one session are two parties in the real gateway.
- **The 5 s availability guard** is an assumption; the observer records the real gap on every event.
- **Live shared-head rates and the provider outcome per class**: nothing calls the observer, so none exist.
- **Per-model cache scope.** The caching page lists model, speed, thinking and effort among what invalidates
  a cache, but never says in a line I read that entries are per model. The observer keys on the model that goes
  upstream (`apply_more` is passed `decision.model`) and counts a different model apart.
- **OpenAI-family `prompt_cache_key`**: from a search summary, not read from the page, and `apply_more` is
  Anthropic-only, so it is out of scope here. It is the one place "the same cache key" has a wire form; Codex
  rows in the store have no cache split, so it cannot be sized from this data.
- **Whether the first system block differs between conversations** (the protocol page calls it stable only for
  one conversation). The tools-only hash is kept apart so a shared tools prefix still shows.
- **Latency on the live path.** Measured only by the test (about 2 MB of messages, p95 asserted under a quarter
  of the budget), not on traffic.

## 10. Reproduce

```bash
python3 scripts/prefix_share_analysis.py --since 2026-08-01 --summary
python3 scripts/prefix_fork_mutations.py
```

Gateway tests need Python 3.11 with pytest and go through heavy-run (`--local`, the remote hosts lack pytest;
the first command reads `~/.cheaper/events` and is local too). Explicit files, derived from the importers and
readers of `layer_kit` and `features`: `test_prefix_fork`, `test_prefix_share_analysis`, `test_layer_kit`,
`test_features`, `test_features_api`, `test_layers_endpoint`, `test_template_select_apply`,
`test_more_layers`, `test_more_layers_order`, `test_more_layers_seam`, `test_more_layers_meta`, `test_hoist`,
`test_delta_context`. Unrun by choice: the other layer suites (they use their own mode names, inferred
unaffected by a new name), and the rest of the gateway.

## 11. Task-support lock-step

Run: the implement and test steps, a hand call of the test functions (a scratch check, not a pytest result),
and one advisor consult before the build. Not run, N/A and not done: the account and community teams, both plan
sub-agents, an independent reviewer, UAT and the auditor lanes. The reason is scope: a feasibility doc, a
read-only probe and a library nothing calls. Wiring it would need the full lock-step (board, process
deviations).
