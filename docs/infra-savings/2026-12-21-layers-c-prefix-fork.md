# Layer 3, `prefix_fork`: step-zero feasibility (phase two, shadow only)

Spec section 3 of `2026-12-21-layers-c-spec.md`; survey section 5 item 3. Written 2026-12-21 on a branch cut
from `origin/dev`, then merged with `origin/dev` `fdc5659`. Labels: **observed** = read in a file or a provider
page this session, source named. **inferred** = follows from observed facts, no control run. **unverified** = not
checked. Measurement of real traffic is in section 6 and is **pending** until it is filled in.

## 1. Verdict (draft until section 6 is filled)

**Not possible as specified, and mostly already captured.** Nothing can be sent "by reference", so the spec's
"cached once and forked by reference" has no wire form. The part that survives, a byte-identical prefix shared
across sessions, is what the provider already does: its cache key is a hash of the prefix, not of a session
(section 2). What is left is a small, named residue (section 3), and none of it is reachable by a body edit in
the current seam for the client this gateway mostly serves. So this lane ships a **shadow-only observer** that
measures the residue on live traffic, and wires nothing.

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
