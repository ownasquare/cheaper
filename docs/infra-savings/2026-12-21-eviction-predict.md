# eviction_predict: low-reference-rate blocks are marked for earlier eviction or summarization

Written 2026-12-21. Kind `advise`, group `Context`, spec "constant-propagation 5, phase two" (owner layer specs digest, section D).
Engine, block splitting, reference detector, keep-set, history provider and events:
`cli/assets/gateway/app/context_advice.py` (see `2026-12-21-context-advice-engine.md`). Module:
`cli/assets/gateway/app/eviction_predict.py`. Tests: `cli/assets/gateway/tests/test_context_advice_layers.py`.

## What it does

Predicts which blocks will not be referred to again, from their logged reference rate and the turns since they were last referenced.

It is ADVISORY. `pre_forward` always returns the caller's own body object and records counts, sizes and
estimated tokens in the event (never text). The existing pruning layers stay the deciders.

## How it decides

Pool: unprotected blocks with `age >= min_age` (3). Rate from the history provider only (`ref_rate`, `<task class>:<block sha>`, `n >= min_n`). A block under `min_rate` (0.05) is marked `evict` when under half of it and `summarize` otherwise.

## Guardrails as built

- Never edits the request, in `shadow` or in `on`.
- Never marks a keep-set block: the current turn (the last human message and everything after it), a user
  directive, an error, an open item, a block with `cache_control`, a block marked `[keep]` or `[required]`
  (or carrying a `keep` / `required` flag), the unresolved half of a tool exchange and the partner of a
  protected tool block, and system blocks (the two system-reorder layers read them). The engine re-checks
  every mark a scorer returns, so a scorer fault cannot mark one.
- A tool_use and its tool_result are marked together or not at all.
- No provider records `skip:no_history`; an empty pool records `skip:empty_pool`.

## Kill switch and modes

`CHEAPER_LAYER_EVICTION_PREDICT` = `off` (default) | `shadow` | `on`. Also the `x-cheaper-layers-off` header
(this name or `all`), `CHEAPER_LAYERS_DISABLE`, and `x-cheaper-literal` (the request is skipped, counted as
`skip:literal`). `on` records the action `advise`, `shadow` the action `shadow`; neither changes the body.
A request over 400 blocks, a non-Anthropic provider or a body of another shape records a `skip:` reason.

## Parameters

Every threshold the owner did not give is a PLACEHOLDER. It is read from the variable named below and
clamped to its range; none of them was tuned on real traffic.

| variable | default | range | status |
| --- | --- | --- | --- |
| `CHEAPER_EVICTION_PREDICT_MIN_TOKENS` | 40 | 1 to 100000 | PLACEHOLDER |
| `CHEAPER_EVICTION_PREDICT_RARE_DF` | 3 | 1 to 50 | PLACEHOLDER |
| `CHEAPER_EVICTION_PREDICT_REF_OVERLAP` | 2 | 1 to 20 | PLACEHOLDER |
| `CHEAPER_EVICTION_PREDICT_MAX_MARKS` | 50 | 1 to 400 | PLACEHOLDER |
| `CHEAPER_EVICTION_PREDICT_MIN_N` | 50 | 1 to 10000000 | PLACEHOLDER |
| `CHEAPER_EVICTION_PREDICT_MIN_RATE` | 0.05 | 0.0 to 1.0 | PLACEHOLDER |
| `CHEAPER_EVICTION_PREDICT_MIN_AGE` | 3 | 1 to 1000 | PLACEHOLDER |
| `CHEAPER_EVICTION_PREDICT_SUMMARY_KEEP` | 0.25 | 0.0 to 1.0 | PLACEHOLDER |

## Honest numbers

No provider is installed today, so in production it records `skip:no_history`. Tokens are chars / 3.5, there is no tokenizer in the gateway, and the event says so
(`est_basis` is `chars_over_3.5_no_tokenizer_advisory`). No measured saving exists. The event detail carries `marked`, `by_action`,
`marked_tokens`, `protected` (counts by keep-set reason), `refused`, `params`, `thresholds: "placeholder"`.

## Tests

- `test_eviction_predict_evicts_low_rate_blocks_unreferenced_for_three_turns`

Also covered for every layer in the same file: the body returned untouched in `shadow` and `on`, `off`
recording nothing, kill switches, and the keep-set.

## What it touches

A catalog row in `layer_catalog.py` (kind `advise`, group `Context`) is its whole registration: the generic
stage in `more_layers.apply_more` calls its `pre_forward`. It changes no routing, fingerprint, effort or
`decide` path, and no file outside its module, its row, its test and this doc.
