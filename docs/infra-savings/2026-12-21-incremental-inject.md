# Incremental tool-result injection (`incremental_inject`)

Written 2026-12-21. Module `cli/assets/gateway/app/incremental_inject.py` (from branch `claude/layer-incremental-tools-add073`,
commit `4ef8123`, renamed). Catalog: `layer_catalog.NEW_ROWS` + `ADOPTED_DIRECT`, group Tools. Not the advisor
`incremental_tools` (see `2026-12-21-incremental-tools.md`): that one only records what a manifest WOULD save and edits
nothing; this one, in `on`, replaces the result.

## What it does

A large `Read` or `Grep` result (2,000+ estimated tokens, characters over four) is replaced by a short manifest (numbered
read outline, search hits, paths, JSON summary, or lines) and the SAME manifest is replayed on every later turn of the
session, so the provider's cached prefix stays stable. The model fetches a part with the harness's own Read (offset and
limit) or a narrower Grep. A result fetched after a manifest is pinned and never condensed again, so a manifest cannot loop.

## Why it runs in the generic stage, with no `app.py` call

The first version of this work added `incremental_tools.apply_request` to `messages()`. `more_layers.apply_more` now does
every part of that: order (after resize, before hoist and delta), the ORIGINAL request headers for `x-cheaper-layers-off`,
`session`/`sink`/`env`, and `post_usage` after a 200 with reported usage. So the layer is `pre_forward` + `post_usage` and
`app.py` is unchanged. A fault is counted (`more.error`) and the request goes on with the caller's body.

## Guardrails as built

Default off (`CHEAPER_LAYER_INCREMENTAL_INJECT` = off|shadow|on, `x-cheaper-layers-off: incremental_inject`,
`CHEAPER_LAYERS_DISABLE`). Shadow runs the decision and returns the caller's own body. Errors, non-text blocks, atomic
tools (`Edit`, `Write`, `Task` ...), unknown tools, results under 2,000 tokens, any request that asks for thinking or holds
a thinking block, and any session the gateway did not see from its first request, pass through. A full re-fetch after a
manifest counts as a miss; above 10 percent per tool (20 samples) the tool is switched off for that tool.
Memory only, nothing on disk, events carry counts and short fingerprints, never text.

## Honest numbers

Estimates only. First appearance is valued at the fresh-input rate (basis `est_chars_div4_fresh`), a re-sent block at the
cache-read rate (`est_chars_div4_cache_read`, layer `incremental_inject_resent`); a follow-up turn is booked as spent. A
shadow row books 0 avoided with the hypothetical figure in `detail`. The gateway cannot run a slice request itself
(phase two), so the saving depends on the model fetching a part, not the whole: the follow-up rate, the share of traffic
without thinking and the quality effect are unmeasured. The harness tool field names are the documented Claude Code
schemas and are unverified against a live harness (`ROUTES`).

## Tests

`tests/test_incremental_inject.py` (99: gate, atomic, kill switch, shadow, ledger, health, and the generic stage entry) and
`tests/test_incremental_inject_route.py` (8: the real `/v1/messages` route, byte-identical off, shadow equals off, kill
header, thinking, ledger rows, and a layer that raises in `pre_forward` and in `post_usage`).
