# fieldentropy_truncate: High-entropy unreferenced field advice (fieldentropy_truncate)

Written 2026-12-21 (Batch 4, family CONTEXT, from the owner's "Cheaper 3" paste). Kind `advise`, group Tools. Inventory
section: drop / summarize / compress / truncate / evict by one signal. Family doc: `2026-12-21-batch4-context-layers.md`.

## What it does

High-entropy fields (identifiers, digests, encoded blobs) nobody referenced, in results over 40 tokens.

Catalog summary: ADVISORY. In a JSON-object tool result of over 40 estimated tokens, an unreferenced field whose characters have 4.5+ bits of entropy (placeholder; hashes, tokens, base64) is recorded as a truncation candidate with counts and tokens only. Never edits the request.

## Signal, thresholds and guardrails as built

- Metrics come from the request body alone (`b4_context.metrics`): the reference detector of `context_advice.py`
  gives each block the turns and blocks that refer to it; frequency, recency, tool-reference rate, cumulative cost,
  dependency strength and information density are derived from that. The gateway is stateless, so nothing is
  remembered between requests; a history provider is read only where the layer says so.
- **Every threshold below is a PLACEHOLDER**: the owner gave none. They are clamped overrides, not tuned numbers.

| env override | default (placeholder) | range | meaning |
| --- | --- | --- | --- |
| `CHEAPER_FIELDENTROPY_TRUNCATE_MIN_TOKENS` | 41 | 1 to 100000 | estimated tokens a block needs to be a candidate |
| `CHEAPER_FIELDENTROPY_TRUNCATE_FIELD_MIN_TOKENS` | 8 | 1 to 100000 | estimated tokens a field must hold to count |
| `CHEAPER_FIELDENTROPY_TRUNCATE_MIN_ENTROPY` | 4.5 | 0.0 to 8.0 | bits per character over which a field value counts as high entropy |
| `CHEAPER_FIELDENTROPY_TRUNCATE_{RARE_DF,REF_OVERLAP,MAX_MARKS,MIN_N}` | 3, 2, 50, 50 | shared | the engine's reference detector, mark cap and history size |

- The keep-set is never marked: directive, error, open item, cache_control, current turn, a [keep] / [required]
  marker, an open tool exchange, and the other half of a protected tool pair. The engine refuses such a mark even if a
  scorer returned one (the `refused` counts in the event show it).
- Reads only the top-level keys and value sizes of a JSON-object tool result; neither a key nor a value is written to the event. A truncation of one result never pulls in its tool_use partner.
- ADVISORY ONLY: `pre_forward` returns the caller's own body object, unmodified, in every mode.

## Kill switch

`CHEAPER_LAYER_FIELDENTROPY_TRUNCATE` = `off` | `shadow` | `on`, default `off`. Also the `x-cheaper-layers-off` header (this id or
`all`) and `CHEAPER_LAYERS_DISABLE=1`. `shadow` and `on` both only record the advice, so `on` behaves like `shadow`.
The `x-cheaper-literal` header skips the layer for the request.

## Honest numbers

- Token figures are estimates (`chars_over_3.5_no_tokenizer_advisory`): the gateway has no tokenizer.
- The saving is what a pruning layer MIGHT free if it acted on the advice. Nothing is applied, so nothing is billed
  less: it is advice, a separate category from routing savings, and carries `est_basis` in the event.
- The layer reads at most 400 blocks and clips a block to its two ends; its p95 overhead has not been measured
  (unverified; the target is under 200 ms and the work is a few passes over the blocks).

## Tests

`cli/assets/gateway/tests/test_b4_context.py::test_fieldentropy_truncate`: the block the criterion selects is marked, a recently or often
used block is not, keep-set blocks are never marked, the request is byte-identical after `pre_forward`, and
off / shadow / on behave through the kill switch. Not yet run: the owner ordered every layer implemented first and
tested last.

## What it touches

Reads the request body only. Imports `context_advice` (engine) and `b4_context` (shared metrics). Registered by the row in
`app/rows_b4_context.py`; the Features tab and `GET/PUT /api/v1/features` list it from that row. No edit to `app.py`,
routing, effort or `decide`.
