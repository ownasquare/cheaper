# window_slide: near capacity, the oldest low-relevance blocks are marked

Written 2026-12-21. Kind `advise`, group `Context`, spec "tuple 5, phase two" (owner layer specs digest, section D).
Engine, block splitting, reference detector, keep-set, history provider and events:
`cli/assets/gateway/app/context_advice.py` (see `2026-12-21-context-advice-engine.md`). Module:
`cli/assets/gateway/app/window_slide.py`. Tests: `cli/assets/gateway/tests/test_context_advice_layers.py`.

## What it does

When the estimated request is close to the model's soft input threshold, records the oldest blocks that have little to do with the current turn as drop or summarize candidates, until the request would be back under a target share of the threshold.

It is ADVISORY. `pre_forward` always returns the caller's own body object and records counts, sizes and
estimated tokens in the event (never text). The existing pruning layers stay the deciders.

## How it decides

Threshold: `soft_tokens` if set, else `longContext.over` for the model in `model_prices.json` (`skip:unknown_model` when neither). It acts at `fill >= capacity_frac` (0.8). Candidates are taken oldest first; relevance is the share of the current human turn's words the block contains; below `cutoff` (0.05, halved for the critical classes code_fix and code_gen from `task_class.py`) a block is marked `drop` at zero relevance and `summarize` otherwise, until the freed estimate reaches `request - target_frac * limit` (0.7). `still_over` records a shortfall.

## Guardrails as built

- Never edits the request, in `shadow` or in `on`.
- Never marks a keep-set block: the current turn (the last human message and everything after it), a user
  directive, an error, an open item, a block with `cache_control`, a block marked `[keep]` or `[required]`
  (or carrying a `keep` / `required` flag), the unresolved half of a tool exchange and the partner of a
  protected tool block, and system blocks (the two system-reorder layers read them). The engine re-checks
  every mark a scorer returns, so a scorer fault cannot mark one.
- A tool_use and its tool_result are marked together or not at all.
- `model_prices.json` carries no context window. The only size it holds is the long-context pricing threshold, so that is the soft threshold used, and it exists for only some models.

## Kill switch and modes

`CHEAPER_LAYER_WINDOW_SLIDE` = `off` (default) | `shadow` | `on`. Also the `x-cheaper-layers-off` header
(this name or `all`), `CHEAPER_LAYERS_DISABLE`, and `x-cheaper-literal` (the request is skipped, counted as
`skip:literal`). `on` records the action `advise`, `shadow` the action `shadow`; neither changes the body.
A request over 400 blocks, a non-Anthropic provider or a body of another shape records a `skip:` reason.

## Parameters

Every threshold the owner did not give is a PLACEHOLDER. It is read from the variable named below and
clamped to its range; none of them was tuned on real traffic.

| variable | default | range | status |
| --- | --- | --- | --- |
| `CHEAPER_WINDOW_SLIDE_MIN_TOKENS` | 40 | 1 to 100000 | PLACEHOLDER |
| `CHEAPER_WINDOW_SLIDE_RARE_DF` | 3 | 1 to 50 | PLACEHOLDER |
| `CHEAPER_WINDOW_SLIDE_REF_OVERLAP` | 2 | 1 to 20 | PLACEHOLDER |
| `CHEAPER_WINDOW_SLIDE_MAX_MARKS` | 50 | 1 to 400 | PLACEHOLDER |
| `CHEAPER_WINDOW_SLIDE_CAPACITY_FRAC` | 0.8 | 0.05 to 1.0 | PLACEHOLDER |
| `CHEAPER_WINDOW_SLIDE_TARGET_FRAC` | 0.7 | 0.05 to 1.0 | PLACEHOLDER |
| `CHEAPER_WINDOW_SLIDE_CUTOFF` | 0.05 | 0.0 to 1.0 | PLACEHOLDER |
| `CHEAPER_WINDOW_SLIDE_SOFT_TOKENS` | 0 | 0 to 10000000 | PLACEHOLDER |
| `CHEAPER_WINDOW_SLIDE_SUMMARY_KEEP` | 0.25 | 0.0 to 1.0 | PLACEHOLDER |

## Honest numbers

Relevance is word overlap with the current turn, a coarse stand-in for relevance; the placeholders are guesses. Tokens are chars / 3.5, there is no tokenizer in the gateway, and the event says so
(`est_basis` is `chars_over_3.5_no_tokenizer_advisory`). No measured saving exists. The event detail carries `marked`, `by_action`,
`marked_tokens`, `protected` (counts by keep-set reason), `refused`, `params`, `thresholds: "placeholder"`.

## Tests

- `test_window_slide_drops_the_old_irrelevant_block_near_capacity`
- `test_window_slide_stands_down_under_capacity_and_for_an_unknown_model`

Also covered for every layer in the same file: the body returned untouched in `shadow` and `on`, `off`
recording nothing, kill switches, and the keep-set.

## What it touches

A catalog row in `layer_catalog.py` (kind `advise`, group `Context`) is its whole registration: the generic
stage in `more_layers.apply_more` calls its `pre_forward`. It changes no routing, fingerprint, effort or
`decide` path, and no file outside its module, its row, its test and this doc.
