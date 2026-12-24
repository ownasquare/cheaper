# age_density_drop: old, dense, unreferenced blocks are marked for dropping or summarization

Written 2026-12-21. Kind `advise`, group `Context`, spec "lstrip 5, phase two" (owner layer specs digest, section D).
Engine, block splitting, reference detector, keep-set, history provider and events:
`cli/assets/gateway/app/context_advice.py` (see `2026-12-21-context-advice-engine.md`). Module:
`cli/assets/gateway/app/age_density_drop.py`. Tests: `cli/assets/gateway/tests/test_context_advice_layers.py`.

## What it does

Looks for blocks that are both OLD (turns since last referenced) and DENSE (estimated tokens per distinct word) and that nothing later in the request refers to, and records them as drop or summarize candidates.

It is ADVISORY. `pre_forward` always returns the caller's own body object and records counts, sizes and
estimated tokens in the event (never text). The existing pruning layers stay the deciders.

## How it decides

A block is marked when it is unprotected, has at least `min_tokens` estimated tokens, `ref_count == 0`, `age >= min_age` and `density >= min_density`. At twice the density threshold the action is `drop`, between one and two times it is `summarize`. The saving is all of the block for a drop and `1 - summary_keep` of it for a summary.

## Guardrails as built

- Never edits the request, in `shadow` or in `on`.
- Never marks a keep-set block: the current turn (the last human message and everything after it), a user
  directive, an error, an open item, a block with `cache_control`, a block marked `[keep]` or `[required]`
  (or carrying a `keep` / `required` flag), the unresolved half of a tool exchange and the partner of a
  protected tool block, and system blocks (the two system-reorder layers read them). The engine re-checks
  every mark a scorer returns, so a scorer fault cannot mark one.
- A tool_use and its tool_result are marked together or not at all.
- For errors, user directives and open items the shared engine reads only the first 4000 and last 1000 characters
  of a block (required markers it reads everywhere). Before this layer marks a longer block it reads the whole of it, up to 300,000 characters per
  request; what is over that budget is kept (`protected.unchecked`). A pair is also left alone when one half is
  kept or is mentioned in a later turn, and the mark cap never splits it.
- A block that any later message refers to (shared identifier, or two shared rare words) is never marked, however old.

## Kill switch and modes

`CHEAPER_LAYER_AGE_DENSITY_DROP` = `off` (default) | `shadow` | `on`. Also the `x-cheaper-layers-off` header
(this name or `all`), `CHEAPER_LAYERS_DISABLE`, and `x-cheaper-literal` (the request is skipped, counted as
`skip:literal`). `on` records the action `advise`, `shadow` the action `shadow`; neither changes the body.
A request over 400 blocks, a non-Anthropic provider or a body of another shape records a `skip:` reason.

## Parameters

Every threshold the owner did not give is a PLACEHOLDER. It is read from the variable named below and
clamped to its range; none of them was tuned on real traffic.

| variable | default | range | status |
| --- | --- | --- | --- |
| `CHEAPER_AGE_DENSITY_DROP_MIN_TOKENS` | 40 | 1 to 100000 | PLACEHOLDER |
| `CHEAPER_AGE_DENSITY_DROP_RARE_DF` | 3 | 1 to 50 | PLACEHOLDER |
| `CHEAPER_AGE_DENSITY_DROP_REF_OVERLAP` | 2 | 1 to 20 | PLACEHOLDER |
| `CHEAPER_AGE_DENSITY_DROP_MAX_MARKS` | 50 | 1 to 400 | PLACEHOLDER |
| `CHEAPER_AGE_DENSITY_DROP_MIN_AGE` | 4 | 1 to 1000 | PLACEHOLDER |
| `CHEAPER_AGE_DENSITY_DROP_MIN_DENSITY` | 3.0 | 1.0 to 1000.0 | PLACEHOLDER |
| `CHEAPER_AGE_DENSITY_DROP_SUMMARY_KEEP` | 0.25 | 0.0 to 1.0 | PLACEHOLDER |

## Honest numbers

Density is chars / 3.5 over distinct words of 3+ characters: varied prose sits near 2, a repeated log or table well above 10. The saving is an estimate with basis `chars_over_3.5_no_tokenizer_advisory`; nothing was measured on live traffic. Tokens are chars / 3.5, there is no tokenizer in the gateway, and the event says so
(`est_basis` is `chars_over_3.5_no_tokenizer_advisory`). No measured saving exists. The event detail carries `marked`, `by_action`,
`marked_tokens`, `protected` (counts by keep-set reason), `refused`, `params`, `thresholds: "placeholder"`.

## Tests

- `test_add_marks_old_dense_unreferenced_block_only`
- `test_add_leaves_referenced_block_alone`
- `test_add_summarizes_moderate_density`
- `test_keep_set_reasons`
- `test_tool_pair_is_protected_together_and_marked_together`

Also covered for every layer in the same file: the body returned untouched in `shadow` and `on`, `off`
recording nothing, kill switches, and the keep-set.

## What it touches

A catalog row in `layer_catalog.py` (kind `advise`, group `Context`) is its whole registration: the generic
stage in `more_layers.apply_more` calls its `pre_forward`. It changes no routing, fingerprint, effort or
`decide` path, and no file outside its module, its row, its test and this doc.

## Spec conformance (2026-12-24)

Audited against `2026-12-21-lstrip-set-spec.md` sections 5 and 8. Tests: `tests/test_age_density_drop_spec.py`.

| promise | verdict | evidence |
| --- | --- | --- |
| tracks age and token density of each block | holds, per request | `context_advice.split_blocks` (density) and `_references` (age) derive both from the resent history; nothing is stored between turns |
| old and high-density blocks are marked to drop or summarize | holds | `age_density_drop.score` |
| advisory to the existing pruning layers | **fails in part: open gap** | it never edits, but no pruning layer reads its marks; `more_layers` keeps a context only for adopted layers, so a catalog `advise` layer's result is discarded |
| never applied to a required block | failed, **fixed** | the engine's `_probe` skipped the middle of blocks over 5000 characters, so a `[keep]` there was marked; fixed in the engine by `3378b715` (another lane) |
| test: old high-density marked, recent low-density not | holds | `test_old_dense_is_marked_and_recent_low_density_is_not` |
| all drops are logged | failed for counts, **fixed** | nothing is dropped; the event had a token estimate only. `detail.sums` now counts flagged, drop and summarize blocks, also past the mark cap (`GET /api/v1/layers`, `counters.more`) |
| kill switch | holds | env, `CHEAPER_LAYERS_DISABLE`, header; tested through `apply_more` |
| under 200 ms p95 added | **holds to about 400,000 characters, fails above: open gap** | on the FMP (Python 3.9.6): p95 107 ms at 384,973 characters (`c8e1596e`); slowest of 12 calls 262 ms at 809,410 and 279 ms at 2,042,603 characters (`8067a633`). Most of that is the shared engine. `layer_timing` switches a layer off for 300 s after three calls over 200 ms in 60 s |
| tokens and dollars avoided separate, never blended into routing savings | holds | the event carries a would-save token estimate only; `more_layers._Sink` books no `layer_events` row for it, so no dollars exist; the per-call record files an `advise` event as observed (`attribution_codec.classify`), which `attribution_fold` adds to the would-save total and never to the applied one |
| no routing, fingerprint or effort code touched | holds | the module imports `context_advice` only |
| no prompt text stored | holds | counts, sizes, parameters; in memory or in the content-free call record |

Also fixed, from this doc's own claims: a tool result mentioned later could be pulled into the marks by its call,
and `MAX_MARKS` could cut a call from its result.

**Prefix cache and thinking.** The layer returns the caller's own body, so it cannot break either. Anything that
later ACTS on a mark would: editing an earlier block changes the cached prefix from that point and the history a
thinking signature was made over (inferred, not sent to a provider). The estimate is gross; it does not subtract
that cache cost.

**Density.** Estimated tokens (characters / 3.5) divided by the block's distinct words of 3 or more characters.
It differs from `sum_trigger`, which ranks `tokens / (1 + references)`; this layer needs zero references.

**Open gaps (not fixed here).**
- No pruning layer consumes the marks.
- Latency in the shared engine (`context_advice.py`) passes 200 ms on large requests; it serves every advisory scorer.
- A request with more than 400 blocks is skipped whole (`skip:too_many_blocks`), which is where old blocks pile up.
- Age counts human turns, so a long tool loop inside one turn never ages, and a client compaction resets it.
- The middle-of-block blind spot for errors, directives and open items, and the cap splitting a pair, remain in `context_advice.py` for its other scorers.
- Not measured: any saving on real traffic.

**How it was run.** No remote machine had pytest and this Mac was held at memory-pressure level 2, so the fixture-free
tests ran on the FMP through a temporary stdlib runner (not committed). Not run, because they import pytest:
`test_features`, `test_layer_catalog_family_rows`, `test_attribution_classes`, `test_layer_kit`.

At `c8e1596e`: 102 passed, 0 failed over `test_age_density_drop_spec` (15), `test_context_advice_layers` (35),
`test_b4_context` (35), `test_layer_adoption` (13) and `test_layer_held_rows` (4); 6 of 6 mutants caught.

