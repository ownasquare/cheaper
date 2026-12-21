# recency_reorder2: Last-access-recency reorder advice (recency_reorder2)

Written 2026-12-21 (Batch 4, family CONTEXT, from the owner's "Cheaper 3" paste). Kind `advise`, group Context. Inventory
section: reorder. Family doc: `2026-12-21-batch4-context-layers.md`.

## What it does

A near-duplicate of recency_reorder (last-access recency first). It differs only in the tie-break: blocks last referenced in the same turn are ordered by how many later blocks referred to them, instead of by request order.

Catalog summary: ADVISORY. Records how many text blocks would change slot if they were ordered by the turn they were last referenced, ties broken by how many blocks referred to them, highest first. Text blocks only; an ordered step, a tool block, the first block of the request and a [position] marker are never moved. The original order is kept. Never edits the request.

## Signal, thresholds and guardrails as built

- Metrics come from the request body alone (`b4_context.metrics`): the reference detector of `context_advice.py`
  gives each block the turns and blocks that refer to it; frequency, recency, tool-reference rate, cumulative cost,
  dependency strength and information density are derived from that. The gateway is stateless, so nothing is
  remembered between requests; a history provider is read only where the layer says so.
- **Every threshold below is a PLACEHOLDER**: the owner gave none. They are clamped overrides, not tuned numbers.

| env override | default (placeholder) | range | meaning |
| --- | --- | --- | --- |
| `CHEAPER_RECENCY_REORDER2_MIN_TOKENS` | 40 | 1 to 100000 | estimated tokens a block needs to be a candidate |
| `CHEAPER_RECENCY_REORDER2_MIN_MOVED` | 2 | 1 to 400 | fewer moved blocks than this is not worth a reorder |
| `CHEAPER_RECENCY_REORDER2_{RARE_DF,REF_OVERLAP,MAX_MARKS,MIN_N}` | 3, 2, 50, 50 | shared | the engine's reference detector, mark cap and history size |

- The keep-set is never marked: directive, error, open item, cache_control, current turn, a [keep] / [required]
  marker, an open tool exchange, and the other half of a protected tool pair. The engine refuses such a mark even if a
  scorer returned one (the `refused` counts in the event show it).
- A reorder mark says which blocks would change slot; the original order is kept in the detail. Position-sensitive blocks (ordered steps, tool blocks, the first block of the request, a [position] marker) are never in the pool.
- ADVISORY ONLY: `pre_forward` returns the caller's own body object, unmodified, in every mode.

## Kill switch

`CHEAPER_LAYER_RECENCY_REORDER2` = `off` | `shadow` | `on`, default `off`. Also the `x-cheaper-layers-off` header (this id or
`all`) and `CHEAPER_LAYERS_DISABLE=1`. `shadow` and `on` both only record the advice, so `on` behaves like `shadow`.
The `x-cheaper-literal` header skips the layer for the request.

## Honest numbers

- Token figures are estimates (`chars_over_3.5_no_tokenizer_advisory`): the gateway has no tokenizer.
- The saving is what a pruning layer MIGHT free if it acted on the advice. Nothing is applied, so nothing is billed
  less: it is advice, a separate category from routing savings, and carries `est_basis` in the event.
- The layer reads at most 400 blocks and clips a block to its two ends; its p95 overhead has not been measured
  (unverified; the target is under 200 ms and the work is a few passes over the blocks).

## Tests

`cli/assets/gateway/tests/test_b4_context.py::test_recency_reorder2`: the block the criterion selects is marked, a recently or often
used block is not, keep-set blocks are never marked, the request is byte-identical after `pre_forward`, and
off / shadow / on behave through the kill switch. Not yet run: the owner ordered every layer implemented first and
tested last.

## What it touches

Reads the request body only. Imports `context_advice` (engine) and `b4_context` (shared metrics). Registered by the row in
`app/rows_b4_context.py`; the Features tab and `GET/PUT /api/v1/features` list it from that row. No edit to `app.py`,
routing, effort or `decide`.
