# freq_compress: rarely referenced blocks get a stronger compression pass

Written 2026-12-21. Kind `advise`, group `Context`, spec "center 5, phase two" (owner layer specs digest, section D).
Engine, block splitting, reference detector, keep-set, history provider and events:
`cli/assets/gateway/app/context_advice.py` (see `2026-12-21-context-advice-engine.md`). Module:
`cli/assets/gateway/app/freq_compress.py`. Tests: `cli/assets/gateway/tests/test_context_advice_layers.py`.

## What it does

Records blocks whose logged reference frequency is under a threshold as candidates for a stronger compression pass.

It is ADVISORY. `pre_forward` always returns the caller's own body object and records counts, sizes and
estimated tokens in the event (never text). The existing pruning layers stay the deciders.

## How it decides

Rate from the history provider only: `fn('ref_rate', '<task class>:<block sha>')` with `n >= min_n`. A block below `max_rate` (0.1) is marked `compress`; the saving is `1 - keep` (0.4 survives).

## Guardrails as built

- Never edits the request, in `shadow` or in `on`.
- Never marks a keep-set block: the current turn (the last human message and everything after it), a user
  directive, an error, an open item, a block with `cache_control`, a block marked `[keep]` or `[required]`
  (or carrying a `keep` / `required` flag), the unresolved half of a tool exchange and the partner of a
  protected tool block, and system blocks (the two system-reorder layers read them). The engine re-checks
  every mark a scorer returns, so a scorer fault cannot mark one.
- A tool_use and its tool_result are marked together or not at all.
- No provider records `skip:no_history`. Blocks without a record are left alone.

## Kill switch and modes

`CHEAPER_LAYER_FREQ_COMPRESS` = `off` (default) | `shadow` | `on`. Also the `x-cheaper-layers-off` header
(this name or `all`), `CHEAPER_LAYERS_DISABLE`, and `x-cheaper-literal` (the request is skipped, counted as
`skip:literal`). `on` records the action `advise`, `shadow` the action `shadow`; neither changes the body.
A request over 400 blocks, a non-Anthropic provider or a body of another shape records a `skip:` reason.

## Parameters

Every threshold the owner did not give is a PLACEHOLDER. It is read from the variable named below and
clamped to its range; none of them was tuned on real traffic.

| variable | default | range | status |
| --- | --- | --- | --- |
| `CHEAPER_FREQ_COMPRESS_MIN_TOKENS` | 40 | 1 to 100000 | PLACEHOLDER |
| `CHEAPER_FREQ_COMPRESS_RARE_DF` | 3 | 1 to 50 | PLACEHOLDER |
| `CHEAPER_FREQ_COMPRESS_REF_OVERLAP` | 2 | 1 to 20 | PLACEHOLDER |
| `CHEAPER_FREQ_COMPRESS_MAX_MARKS` | 50 | 1 to 400 | PLACEHOLDER |
| `CHEAPER_FREQ_COMPRESS_MIN_N` | 50 | 1 to 10000000 | PLACEHOLDER |
| `CHEAPER_FREQ_COMPRESS_MAX_RATE` | 0.1 | 0.0 to 1.0 | PLACEHOLDER |
| `CHEAPER_FREQ_COMPRESS_KEEP` | 0.4 | 0.0 to 1.0 | PLACEHOLDER |

## Honest numbers

No provider is installed today, so in production it records `skip:no_history`. Tokens are chars / 3.5, there is no tokenizer in the gateway, and the event says so
(`est_basis` is `chars_over_3.5_no_tokenizer_advisory`). No measured saving exists. The event detail carries `marked`, `by_action`,
`marked_tokens`, `protected` (counts by keep-set reason), `refused`, `params`, `thresholds: "placeholder"`.

## Tests

- `test_freq_compress_marks_only_blocks_with_a_low_logged_rate`
- `test_history_provider_default_is_no_data_and_can_be_installed`

Also covered for every layer in the same file: the body returned untouched in `shadow` and `on`, `off`
recording nothing, kill switches, and the keep-set.

## What it touches

A catalog row in `layer_catalog.py` (kind `advise`, group `Context`) is its whole registration: the generic
stage in `more_layers.apply_more` calls its `pre_forward`. It changes no routing, fingerprint, effort or
`decide` path, and no file outside its module, its row, its test and this doc.
