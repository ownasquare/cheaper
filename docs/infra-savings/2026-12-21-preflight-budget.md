# preflight_budget: estimate the whole request; over the soft threshold, mark the lowest-priority blocks

Written 2026-12-21. Kind `advise`, group `Context`, spec "dead-branch 5, phase two" (owner layer specs digest, section D).
Engine, block splitting, reference detector, keep-set, history provider and events:
`cli/assets/gateway/app/context_advice.py` (see `2026-12-21-context-advice-engine.md`). Module:
`cli/assets/gateway/app/preflight_budget.py`. Tests: `cli/assets/gateway/tests/test_context_advice_layers.py`.

## What it does

Estimates the tokens of the whole request before it is sent and, when that is over the model's soft threshold, records how many of the lowest-priority blocks it would drop to get under it.

It is ADVISORY. `pre_forward` always returns the caller's own body object and records counts, sizes and
estimated tokens in the event (never text). The existing pruning layers stay the deciders.

## How it decides

estimate = chars / 3.5 over every text, tool_use and tool_result block plus the tool schema (images and documents are not counted). Threshold: `soft_tokens` if set, else `longContext.over` for the model in `model_prices.json`; neither is `skip:unknown_model`, and at or under it is `skip:under_threshold`. Candidates are ordered fewest references first, then oldest, then densest, and marked `drop` until the freed estimate covers the excess. `still_over` and `shortfall` say when the keep-set leaves the request over the threshold.

## Guardrails as built

- Never edits the request, in `shadow` or in `on`.
- Never marks a keep-set block: the current turn (the last human message and everything after it), a user
  directive, an error, an open item, a block with `cache_control`, a block marked `[keep]` or `[required]`
  (or carrying a `keep` / `required` flag), the unresolved half of a tool exchange and the partner of a
  protected tool block, and system blocks (the two system-reorder layers read them). The engine re-checks
  every mark a scorer returns, so a scorer fault cannot mark one.
- A tool_use and its tool_result are marked together or not at all.
- It errs toward keeping required blocks: `[keep]` / `[required]`, directives, errors, open items, the current turn, `cache_control` and open tool exchanges are never marked, even if that leaves the request over (the detail reports `protected_tokens`).

## Kill switch and modes

`CHEAPER_LAYER_PREFLIGHT_BUDGET` = `off` (default) | `shadow` | `on`. Also the `x-cheaper-layers-off` header
(this name or `all`), `CHEAPER_LAYERS_DISABLE`, and `x-cheaper-literal` (the request is skipped, counted as
`skip:literal`). `on` records the action `advise`, `shadow` the action `shadow`; neither changes the body.
A request over 400 blocks, a non-Anthropic provider or a body of another shape records a `skip:` reason.

## Parameters

Every threshold the owner did not give is a PLACEHOLDER. It is read from the variable named below and
clamped to its range; none of them was tuned on real traffic.

| variable | default | range | status |
| --- | --- | --- | --- |
| `CHEAPER_PREFLIGHT_BUDGET_MIN_TOKENS` | 20 | 1 to 100000 | PLACEHOLDER |
| `CHEAPER_PREFLIGHT_BUDGET_RARE_DF` | 3 | 1 to 50 | PLACEHOLDER |
| `CHEAPER_PREFLIGHT_BUDGET_REF_OVERLAP` | 2 | 1 to 20 | PLACEHOLDER |
| `CHEAPER_PREFLIGHT_BUDGET_MAX_MARKS` | 50 | 1 to 400 | PLACEHOLDER |
| `CHEAPER_PREFLIGHT_BUDGET_SOFT_TOKENS` | 0 | 0 to 10000000 | PLACEHOLDER |

## Honest numbers

`model_prices.json` has no context window, only the long-context pricing threshold (23 of 106 models), so the soft threshold is that or an explicit override. The estimate ignores images and the provider's own formatting. Tokens are chars / 3.5, there is no tokenizer in the gateway, and the event says so
(`est_basis` is `chars_over_3.5_no_tokenizer_advisory`). No measured saving exists. The event detail carries `marked`, `by_action`,
`marked_tokens`, `protected` (counts by keep-set reason), `refused`, `params`, `thresholds: "placeholder"`.

## Tests

- `test_preflight_budget_drops_lowest_priority_blocks_to_get_under_the_threshold`
- `test_preflight_budget_never_marks_a_required_block_even_when_still_over`
- `test_preflight_budget_counts_the_tool_schema_and_stands_down_when_it_cannot_decide`
- `test_soft_limit_reads_model_prices_json`

Also covered for every layer in the same file: the body returned untouched in `shadow` and `on`, `off`
recording nothing, kill switches, and the keep-set.

## What it touches

A catalog row in `layer_catalog.py` (kind `advise`, group `Context`) is its whole registration: the generic
stage in `more_layers.apply_more` calls its `pre_forward`. It changes no routing, fingerprint, effort or
`decide` path, and no file outside its module, its row, its test and this doc.
