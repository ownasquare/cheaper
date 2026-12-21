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
