# Layer: system-prompt hoisting (`hoist.py`)

Date: 2026-12-21. Part of `2026-12-21-six-more-layers-feasibility.md`. Status: **library only, default off,
no caller.** Reuses `cache_prefix.CacheLayer` from the delta commit.

## What it does

When a session's HEAD (tools, then system) is byte-identical to the previous call's, it adds one
`cache_control` breakpoint on the last markable block of the head. The head then caches on its own,
independent of the conversation after it, so an edit or compaction later in the transcript does not evict it.

## How it differs from the spec

- "Invariant" is decided by observation. The spec extracts the invariant instructions up front; the layer
  cannot know which parts vary, and marking a head that carries a timestamp or a request id would pay the
  1.25x write premium every call and read nothing. A head that changes is `head_changed` and is marked only
  once it repeats. Cost: the first marked call is the second call of a session, the first read is the third
  (the spec said "from the second call").
- No Cheaper-owned instructions are hoisted: the gateway injects none (checked in `app.py`; the only
  gateway-originated prompt is the triage classifier call, which is not part of a client request).
- It is not a hash on the wire: it is `cache_control`, the provider-native mechanism, Anthropic shape only.
  Other providers get a `provider` skip (OpenAI caches prefixes automatically and has nothing to mark).

## Rules it implements

Shared with delta: at most 4 breakpoints (adds none when the client set any), no marker on an empty or
thinking block, the model's minimum cacheable length, a 5-minute gap skip, string-to-list conversion only when
no thinking block exists, and self-disable after two marked calls with no cache read. Kill switch:
`CHEAPER_LAYER_HOIST=off|shadow|on` (default off), `CHEAPER_LAYERS_DISABLE=1`, `x-cheaper-layers-off: hoist|all`.
Cache write cost and cache read hits are both recorded from provider usage (`cache_create_5m`, `cache_create_1h`,
`cache_read`), and the net estimate subtracts the write premium.

`cache_prefix.run_cache_layers([hoist, delta], ...)` runs both against one analysis and one count of the
client's breakpoints, so the pair adds at most two markers (head end, request end).

## What else it touches

New files only: `app/hoist.py`, `tests/test_hoist.py`. State shared in kind with delta (separate tracker
instance per layer).

## Proof

`test_hoist.py`: 14 tests; with `test_cache_prefix.py` and the two delta files, 84 passed via heavy-run
`--local`, Python 3.11. Covers a repeated head, a changed head and its recovery, a head with a per-request
value (never marked), no head, client breakpoints, a short head, the gap boundary, string and tool-only heads
with and without thinking blocks, shadow, every off switch, the pair, and the self-disable.

## Not verified

- Headroom on real traffic (Claude Code sets its own breakpoints).
- That a head breakpoint beats the single delta breakpoint once the conversation is edited. Reasoned, not run.
