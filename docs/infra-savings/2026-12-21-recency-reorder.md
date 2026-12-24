# recency_reorder: blocks ordered by the turn they were last referenced

Written 2026-12-21. Kind `advise`, group `Context`, spec "format 5, phase two" (owner layer specs digest, section D).
Engine, block splitting, reference detector, keep-set, history provider and events:
`cli/assets/gateway/app/context_advice.py` (see `2026-12-21-context-advice-engine.md`). Module:
`cli/assets/gateway/app/recency_reorder.py`. Tests: `cli/assets/gateway/tests/test_context_advice_layers.py`.

## What it does

Records how many text blocks would change slot if the blocks were ordered with the most recently referenced first.

It is ADVISORY. `pre_forward` always returns the caller's own body object and records counts, sizes and
estimated tokens in the event (never text). The existing pruning layers stay the deciders.

## How it decides

The pool is the unprotected, non-position-sensitive TEXT blocks with at least `min_tokens` estimated tokens. They are sorted by `(-last_ref_turn, original index)`; each block whose slot changes is marked `reorder`. Fewer than `min_moved` moved blocks records nothing. The detail carries the advised order (indexes only), the largest shift and `original_order_kept: true`.

## Guardrails as built

- Never edits the request, in `shadow` or in `on`.
- Never marks a keep-set block: the current turn (the last human message and everything after it), a user
  directive, an error, an open item, a block with `cache_control`, a block marked `[keep]` or `[required]`
  (or carrying a `keep` / `required` flag), the unresolved half of a tool exchange and the partner of a
  protected tool block, and system blocks (the two system-reorder layers read them). The engine re-checks
  every mark a scorer returns, so a scorer fault cannot mark one.
- A tool_use and its tool_result are marked together or not at all.
- Position-sensitive blocks are never in the pool: an ordered step (`1.`, `Step 2`, `First,`), any tool_use or tool_result, the first non-system block of the request, and a block marked `[position]`.
- Saves no tokens by itself (`saved_estimate` is 0): the value is attention and cache placement, which this layer does not measure.

## Kill switch and modes

`CHEAPER_LAYER_RECENCY_REORDER` = `off` (default) | `shadow` | `on`. Also the `x-cheaper-layers-off` header
(this name or `all`), `CHEAPER_LAYERS_DISABLE`, and `x-cheaper-literal` (the request is skipped, counted as
`skip:literal`). `on` records the action `advise`, `shadow` the action `shadow`; neither changes the body.
A request over 400 blocks, a non-Anthropic provider or a body of another shape records a `skip:` reason.

## Parameters

Every threshold the owner did not give is a PLACEHOLDER. It is read from the variable named below and
clamped to its range; none of them was tuned on real traffic.

| variable | default | range | status |
| --- | --- | --- | --- |
| `CHEAPER_RECENCY_REORDER_MIN_TOKENS` | 40 | 1 to 100000 | PLACEHOLDER |
| `CHEAPER_RECENCY_REORDER_RARE_DF` | 3 | 1 to 50 | PLACEHOLDER |
| `CHEAPER_RECENCY_REORDER_REF_OVERLAP` | 2 | 1 to 20 | PLACEHOLDER |
| `CHEAPER_RECENCY_REORDER_MAX_MARKS` | 50 | 1 to 400 | PLACEHOLDER |
| `CHEAPER_RECENCY_REORDER_MIN_MOVED` | 2 | 1 to 400 | PLACEHOLDER |

## Honest numbers

A reorder moves bytes, so on a provider prefix cache it is only free on a cold cache; that decision belongs to the layer that applies it, not to this advisory scorer. Tokens are chars / 3.5, there is no tokenizer in the gateway, and the event says so
(`est_basis` is `chars_over_3.5_no_tokenizer_advisory`). No measured saving exists. The event detail carries `marked`, `by_action`,
`marked_tokens`, `protected` (counts by keep-set reason), `refused`, `params`, `thresholds: "placeholder"`.

## Tests

- `test_recency_reorder_puts_the_most_recently_referenced_block_first`
- `test_recency_reorder_never_moves_a_position_sensitive_block`

Also covered for every layer in the same file: the body returned untouched in `shadow` and `on`, `off`
recording nothing, kill switches, and the keep-set.

## What it touches

A catalog row in `layer_catalog.py` (kind `advise`, group `Context`) is its whole registration: the generic
stage in `more_layers.apply_more` calls its `pre_forward`. It changes no routing, fingerprint, effort or
`decide` path, and no file outside its module, its row, its test and this doc.
