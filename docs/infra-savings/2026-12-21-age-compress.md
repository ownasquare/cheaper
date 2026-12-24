# age_compress: blocks older than a turn threshold get an extra compression pass

Written 2026-12-21. Kind `advise`, group `Context`, spec "class-hoist 5, phase two" (owner layer specs digest, section D).
Engine, block splitting, reference detector, keep-set, history provider and events:
`cli/assets/gateway/app/context_advice.py` (see `2026-12-21-context-advice-engine.md`). Module:
`cli/assets/gateway/app/age_compress.py`. Tests: `cli/assets/gateway/tests/test_context_advice_layers.py`.

## What it does

Records blocks that have gone unreferenced for more than a turn threshold as candidates for an additional compression pass (summarize or truncate).

It is ADVISORY. `pre_forward` always returns the caller's own body object and records counts, sizes and
estimated tokens in the event (never text). The existing pruning layers stay the deciders.

## How it decides

A block is marked `compress` when it is unprotected, has at least `min_tokens` (80) estimated tokens and `age >= min_age` (6 turns since last referenced). The saving is `1 - keep` of the block.

## Guardrails as built

- Never edits the request, in `shadow` or in `on`.
- Never marks a keep-set block: the current turn (the last human message and everything after it), a user
  directive, an error, an open item, a block with `cache_control`, a block marked `[keep]` or `[required]`
  (or carrying a `keep` / `required` flag), the unresolved half of a tool exchange and the partner of a
  protected tool block, and system blocks (the two system-reorder layers read them). The engine re-checks
  every mark a scorer returns, so a scorer fault cannot mark one.
- A tool_use and its tool_result are marked together or not at all.
- Age counts from the last REFERENCE, so an old block that a recent turn mentions is young again and is not marked.

## Kill switch and modes

`CHEAPER_LAYER_AGE_COMPRESS` = `off` (default) | `shadow` | `on`. Also the `x-cheaper-layers-off` header
(this name or `all`), `CHEAPER_LAYERS_DISABLE`, and `x-cheaper-literal` (the request is skipped, counted as
`skip:literal`). `on` records the action `advise`, `shadow` the action `shadow`; neither changes the body.
A request over 400 blocks, a non-Anthropic provider or a body of another shape records a `skip:` reason.

## Parameters

Every threshold the owner did not give is a PLACEHOLDER. It is read from the variable named below and
clamped to its range; none of them was tuned on real traffic.

| variable | default | range | status |
| --- | --- | --- | --- |
| `CHEAPER_AGE_COMPRESS_MIN_TOKENS` | 80 | 1 to 100000 | PLACEHOLDER |
| `CHEAPER_AGE_COMPRESS_RARE_DF` | 3 | 1 to 50 | PLACEHOLDER |
| `CHEAPER_AGE_COMPRESS_REF_OVERLAP` | 2 | 1 to 20 | PLACEHOLDER |
| `CHEAPER_AGE_COMPRESS_MAX_MARKS` | 50 | 1 to 400 | PLACEHOLDER |
| `CHEAPER_AGE_COMPRESS_MIN_AGE` | 6 | 1 to 1000 | PLACEHOLDER |
| `CHEAPER_AGE_COMPRESS_KEEP` | 0.5 | 0.0 to 1.0 | PLACEHOLDER |

## Honest numbers

Both numbers are placeholders. The estimate is chars / 3.5; no tokenizer is available and nothing was measured on live traffic. Tokens are chars / 3.5, there is no tokenizer in the gateway, and the event says so
(`est_basis` is `chars_over_3.5_no_tokenizer_advisory`). No measured saving exists. The event detail carries `marked`, `by_action`,
`marked_tokens`, `protected` (counts by keep-set reason), `refused`, `params`, `thresholds: "placeholder"`.

## Tests

- `test_age_compress_marks_block_unreferenced_for_six_turns`
- `test_age_compress_leaves_recent_and_short_blocks`

Also covered for every layer in the same file: the body returned untouched in `shadow` and `on`, `off`
recording nothing, kill switches, and the keep-set.

## What it touches

A catalog row in `layer_catalog.py` (kind `advise`, group `Context`) is its whole registration: the generic
stage in `more_layers.apply_more` calls its `pre_forward`. It changes no routing, fingerprint, effort or
`decide` path, and no file outside its module, its row, its test and this doc.
