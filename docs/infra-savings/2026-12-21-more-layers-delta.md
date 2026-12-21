# Layer: delta context (`delta_context.py`, engine `cache_prefix.py`)

Date: 2026-12-21. Part of `2026-12-21-six-more-layers-feasibility.md`. Status: **library only, default off,
no caller.** Nothing in `app.py` imports it.

## What it does

Per session it hashes every request segment (tools, system blocks, message blocks) and compares them with the
previous call. When the leading run is unchanged, it adds ONE `cache_control` breakpoint: at the request's own
last block when the request merely extends the previous one, otherwise at the end of the unchanged run. The wire
bytes are not reduced.

## Why it is not "send a hash"

Spec section 3 sent unchanged blocks by hash reference. No provider accepts a reference; prompt caching is a
prefix cache and the full bytes are sent each time (provider docs, read 2026-12-21). The diff survives as the
decision of where the one breakpoint goes. Marking the request's own last block, not the end of the previous
one, should be cheaper per call: the newest turn is read next time instead of billed fresh, at the 0.1x read and
1.25x write multipliers (reasoned in the `delta_context.py` comment, not measured).

## Rules it implements

- Spec guardrails: skip the first call; skip when more than half the context changed (`DELTA_LIMIT`). Digests
  include the position (the spec's "sequence number"), are 64-bit, and ignore `cache_control` itself.
- Provider rules: at most 4 breakpoints, so it adds none when the client set any (including the top-level
  one); never on an empty text block or a thinking block; a prefix under the model's minimum cacheable length
  (512 / 1,024 / 2,048 / 4,096 by model, unknown = 4,096) is skipped; a `str` is converted to a one-block
  list only when the body holds no thinking block, because rewriting an earlier message would break the
  preserved-thinking prefix check.
- A gap over the 5-minute cache lifetime is skipped: nothing would be read.
- Self-disable: a layer that marked two calls in a row and read nothing back turns itself off for the session.
- Kill switch: `CHEAPER_LAYER_DELTA=off|shadow|on` (default off), `CHEAPER_LAYERS_DISABLE=1`,
  `x-cheaper-layers-off: delta|all`. `shadow` records what it would have marked and, in `post_usage`, the cache
  usage of the unmarked call (the control group).
- Numbers: `observed` is the provider's `cache_read` / `cache_create_*` only. `est_tokens_avoided` is net of
  the write premium and names its basis; it is produced only for a call the layer marked.

## What else it touches

New files: `app/cache_prefix.py`, `app/delta_context.py`, `tests/layer_fixtures.py`,
`tests/test_cache_prefix.py`, `tests/test_delta_context.py`, `tests/test_delta_context_usage.py`.
State: 8 bytes per segment per session, 500 sessions, in memory, lost on restart.
`cache_prefix.CacheLayer` is the base class `hoist.py` reuses.

## Proof

70 tests passed via heavy-run `--local`, Python 3.11, explicit paths (`test_cache_prefix`,
`test_delta_context`, `test_delta_context_usage`). They include: input never mutated and earlier messages shared,
every skip reason, a client breakpoint at each of four places, string conversion with and without a thinking
block, the self-disable and its reset, and a 1.8 MB conversation under the 200 ms budget.

## Not verified

- Headroom: Claude Code already caches (98 % cache reads, sibling doc), so this layer should stand down on it.
  The share of traffic with no `cache_control` is unmeasured.
- That a marker at the request's last block beats the stable-run boundary on real traffic. It is reasoned from
  the price multipliers; no run exists.
- Minimum cacheable length applies per the docs table; behaviour below it is "processed without caching".
