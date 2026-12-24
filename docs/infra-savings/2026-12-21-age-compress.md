# age_compress: blocks older than a turn threshold get an extra compression pass

Written 2026-12-21. Kind `advise`, group `Context`, spec "class-hoist 5, phase two" (owner layer specs digest, section D).
Engine, block splitting, reference detector, keep-set, history provider and events:
`cli/assets/gateway/app/context_advice.py` (see `2026-12-21-context-advice-engine.md`). Module:
`cli/assets/gateway/app/age_compress.py`. Tests: `cli/assets/gateway/tests/test_context_advice_layers.py`.

## What it does

Records blocks that have gone unreferenced for at least a turn threshold as candidates for an additional compression pass (summarize or truncate).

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
- The engine reads the keep-set in a block's first 4,000 and last 1,000 characters only. This module reads a longer
  block whole, so a `[keep]` or `[required]` marker, error, directive or open item in its middle keeps it.
- That re-reading stops at `read_chars` (300,000 characters per request). A long block that does not fit is kept
  (reason `unread`) and never marked, so very large blocks get no advice.
- A tool pair is left alone when either half is protected or younger than `min_age`, and the mark cap never
  leaves one half marked.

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
| `CHEAPER_AGE_COMPRESS_READ_CHARS` | 300000 | 0 to 10000000 | PLACEHOLDER |

## Honest numbers

Both numbers are placeholders. The estimate is chars / 3.5; no tokenizer is available and nothing was measured on live traffic. Tokens are chars / 3.5, there is no tokenizer in the gateway, and the event says so
(`est_basis` is `chars_over_3.5_no_tokenizer_advisory`). No measured saving exists. The event detail carries `marked`, `by_action`,
`marked_tokens`, `protected` (counts by keep-set reason), `refused`, `params`, `thresholds: "placeholder"`.

## Tests

- `test_age_compress_marks_block_unreferenced_for_six_turns`
- `test_age_compress_leaves_recent_and_short_blocks`

In `cli/assets/gateway/tests/test_age_compress.py` (written 2026-12-24):

- `test_a_marker_in_the_middle_of_a_long_block_keeps_it` (five markers)
- `test_a_required_marker_inside_a_long_tool_result_spares_both_halves`
- `test_a_recently_referenced_half_spares_both_halves`
- `test_the_mark_cap_never_splits_a_tool_pair`
- `test_a_long_block_over_the_read_budget_is_kept`
- `test_the_event_carries_the_counter_sums`
- `test_the_age_threshold_includes_the_sixth_turn` (pins current behaviour; it passes without this change)

Also covered for every layer in the same file: the body returned untouched in `shadow` and `on`, `off`
recording nothing, kill switches, and the keep-set.

## What it touches

A catalog row in `layer_catalog.py` (kind `advise`, group `Context`) is its whole registration: the generic
stage in `more_layers.apply_more` calls its `pre_forward`. It changes no routing, fingerprint, effort or
`decide` path, and no file outside its module, its row, its test and this doc.

## Audit against the class-hoist spec (2026-12-24)

Spec: `2026-12-21-classhoist-set-spec.md` sections 5, 7 and 8. Read before the 2026-12-24 history
rewrite; the module, engine and this doc were byte-identical after it. "Observed" means read in the code or an
existing test; run results are under "Runs" below.

| requirement | verdict | basis |
| --- | --- | --- |
| age = turns since last reference, per block | met | observed: `context_advice._references` |
| age tracked across turns (section 7) | met without stored state: derived from the message array | observed: same |
| blocks older than a threshold get a stronger pass | advice only: marked, never compressed; inclusive (`>=` 6) | observed |
| advisory to the existing compression layers | **open**: no compression layer reads the advice | observed: `git grep` of `cli` finds only its module, engine docstring, catalog and class rows and tests, and no outside `advise` caller |
| never on user-required blocks | **gap, closed here** (marker in the middle of a long block) | observed in `_probe`; fix tested, see Runs |
| old marked, recent not (unit test) | **gap, closed here**: a recent tool partner was pulled in | observed: `close_pairs`; `test_context_advice_layers.py`; fix tested, see Runs |
| all compressions are logged | met as counters (action, marked blocks, estimated tokens); no per-block record and no ledger row, since nothing is compressed | observed: `more_layers._Sink.record`; `sums` added here, tested |
| tokens and dollars distinct, attributed apart from routing | nothing to attribute while it never edits: the estimate stays in the event and books no saving | observed: `record` returns before any row for `advise` and `shadow` |
| kill switch, env and header | met | observed: `layer_kit.layer_mode`, `x-cheaper-literal` in the engine |
| p95 at most 200 ms | met at 0.2 and 1 MB (80 and 115 ms); **exceeded at 4 and 8 MB** (255 and 231 ms), the same as the old module on the current engine | measured, see Runs |
| no routing, fingerprint or effort change | met | observed: the module imports only `context_advice` |
| thresholds | placeholders (6 turns, 80 tokens, 0.5 kept), all overridable by env | observed |

### Patch notes for read-only files (not applied)

1. `context_advice` now finds `[keep]`, `[required]` and position markers anywhere in a block (`3378b715`, another
   thread). Errors, directives and open items are still read from a long block's two ends only, so advisory layers
   that do not read the block whole still miss them. Which layers compensate is unverified.
2. `layer_catalog.py`, `age_compress` summary: "more than 6 turns" should read "6 or more turns".
3. Wiring the advice into a compression layer needs the stage in `more_layers.py` and an owner for that layer.

### Runs (2026-12-24, FMP, Python 3.11.0, at `cd504ad9`)

- `test_age_compress.py` and `test_context_advice_layers.py`: 46 passed.
- Control at `4add8472`: `test_age_compress.py` against the module from before this work, 9 failed and 1 passed (the
  age-boundary test, as expected). The cap test fails against the module without the cap (1 failed).
- Timing of `advise`, 20 samples each, p95. First run (`4add8472`, no cap): 72, 253, 766 and 1039 ms at 0.2, 1, 4 and
  8 MB against 24, 62, 153 and 8 ms for the old module, so the cap was added.

| request | old module | with the cap | blocks marked (old, with cap) |
| --- | --- | --- | --- |
| 0.2 MB, 20 blocks | 26 ms | 80 ms | 20, 20 |
| 1 MB, 20 blocks | 136 ms | 115 ms | 20, 5 |
| 4 MB, 40 blocks | 263 ms | 255 ms | 40, 2 |
| 8 MB, 1 block | 232 ms | 231 ms | 1, 0 |

The old module's times rose between the two runs because the engine change in patch note 1 scans whole blocks. The
cap costs coverage on large requests. One host, synthetic log text: not production latency.
