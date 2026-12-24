# Layer 2, `session_tool_share`: a shadow-only observer

Branch `wt/session-tool-share`. Read the premise table first:
`docs/infra-savings/2026-12-20-session-tool-share-feasibility.md`. This page says what was built,
why, and what it does and does not prove.

## What changed

| File | Change |
|---|---|
| `cli/assets/gateway/app/session_tool_share.py` | New. `analyse` (pure), `pre_forward`, `post_usage`, `summarize`, and a read-only report (`main`). |
| `cli/assets/gateway/app/layer_kit.py` | One name appended to the closed `LAYERS` tuple. |
| `cli/assets/gateway/app/more_layers.py` | One stage: reads `body`, never rebinds it; one `post_usage` call in `on_complete`. No `app.py` change. |
| `cli/assets/gateway/app/features.py` | One registry row, states `off` and `shadow` only. |
| `cli/assets/gateway/tests/test_session_tool_share.py` | New, the layer's tests. |
| `test_layer_kit.py`, `test_layers_endpoint.py`, `test_features.py`, `test_features_api.py` | Four pins updated for the seventh name. |

It touches no `router.py`, no `fingerprints_*`, no `app.py` handler, no tagline and no dashboard code,
so there is no decide-path patch to deliver. The `more_layers.py` stage is a new layer on the landed
seam, which the board asks the decide-path owner to review.

## Why an observer and not the layer the spec describes

The gateway does not run tools and keeps no tool results, so "return the stored result without
re-execution" cannot happen here. The only saving left is a rewrite of a `tool_result` that is
byte-identical to an earlier one. That rewrite must be derivable from the request and must repeat on
every later request, or the provider's thinking prefix check can fail the request; a per-session map
cannot promise that. So the rewrite is phase two, and this PR builds the measurement it needs.

## What it does

For the `tool_result` blocks in the NEWEST user message, against the history the same request carries:

- **duplicate:** same bytes as an earlier result of at least 1,024 characters. Counted with the tool
  name. Comparison is length first, then string equality, so there is no hash and no stored copy.
- **repeat call:** same tool name and input as an earlier call, and whether it returned different bytes.
- **context:** a thinking block in history or requested, and where a `cache_control` marker sits.
- Plain-text results only; errors, images and documents are counted as excluded. Over 4,000 messages or
  20,000 blocks or 256 new results it stands down (`too_large`), and past 100 ms of analysis
  (`too_slow`). Those requests get no row. Only the newest 64 same-length results, and the newest 64
  earlier calls with the same input, are compared. Bytes are not bounded: a very large tool input is
  serialised once before the deadline can be checked.

Modes: `off` (default) reads nothing; `shadow` observes; `on` is not a rewrite and is treated as
`shadow` (counter `session_tool_share.on_unsupported`). `x-cheaper-layers-off`, `CHEAPER_LAYERS_DISABLE`
and the Features tab apply as for every layer. `CHEAPER_SESSION_TOOL_SHARE_TOOLS` is an allowlist of
exact tool names (default empty) that only labels a count `eligible`.

One `layer_events` row per request that carries a tool result and whose upstream answer was a 200:
`tokens_avoided = 0`, `basis = shadow_estimate`, figures in `detail`. `layer_summary` therefore totals
it as zero tokens and no dollars, and it cannot be added to a routing saving.

## Reading the numbers

```bash
python3 cli/assets/gateway/app/session_tool_share.py --db ~/.cheaper/metrics.db
```

The key result is `dup_share_of_new_chars`: the share of newly arriving tool-result characters that
were byte-identical to an earlier result in the same request. It is NOT a saving. What it could become
depends on how long a duplicate stays in context, which this layer does not measure.
`dup_tokens_est` is characters over four, a deliberately low estimate (`est_basis: chars_div_4`).
`cc_newest_requests` and `thinking_requests` say how many requests had a cache marker on the newest
message and a thinking block: the two facts that decide whether a rewrite could be safe.

## Proof, and what is not proven

- Reviewed after landing by two fresh reviewers (code, then tests). No blocker. Fixed: the candidate
  cap compared the OLDEST 64 results; parallel identical calls read as a "changed" repeat; no bound
  on new results or time; tool names stored unsanitised; a result with no id could borrow a name;
  nested cache markers were missed; four tests could not fail or pinned too little.
- Run at `24855512` through heavy-run: 19 derived test files, 1622 passed. Mutation check: 31 mutants,
  30 failed the named test. The other (`?mode=ro` to `rwc`) fails the newer missing-database test, not
  the one the script names; a direct call confirmed that mutant creates the file.
- Some smaller guards (boundary off-by-one, key ordering, `redacted_thinking`) still have no test.
- The 200 ms figure covers analysis only. The ledger write runs in the completion callback, once per
  request with a tool result, and its p95 on a real disk is not measured.
