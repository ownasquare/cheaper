# Phase 0: the layer ledger and the pure trimming core

Date: 2026-12-21. Branch: `wt/infra-layers-p0`. Plan: [six-layer feasibility](2026-12-21-six-layer-feasibility.md),
approved by the owner on 2026-12-21 (board decision log). **This change is inert: nothing in it
runs on a request until the seam (below) is landed by the owner of the router decide path.**

## What changed

| File | Change |
|---|---|
| `cli/assets/gateway/app/layers.py` (new) | Pure, flag-gated core of the trimming layer: config from env, `plan_trim`, `apply_trim`, `extract_applied_edits`, in-process counters. Imports nothing from `app`, `router`, `metrics` or `pricing`. |
| `cli/assets/gateway/app/metrics.py` | New additive table `layer_events` with `Metrics.record_layer_event` and `Metrics.layer_summary`. `summary()` and `logs()` do not read it. |
| `cli/assets/gateway/app/app.py` | `_SseUsageSniffer` and `_forward` copy the provider's `context_management.applied_edits` into the `usage` dict handed to `on_complete`. Four small edits, none inside `messages()`, `chat_completions()` or `decide`. |
| `cli/assets/gateway/tests/test_layers.py`, `test_layer_events.py`, `test_layer_applied_edits.py` (new) | The proof, described below. |

## Why it exists

The gateway forwards what the harness sends. Rewriting earlier messages in a proxy fails the
provider's preserved-thinking prefix check, so the trimming layer asks the provider to clear old
tool results itself (`clear_tool_uses_20250919`) and reads back what it cleared. This change is the
half that does not touch a request: the ledger that records the saving and the code that builds the
edit and reads the answer. Spend is about 74 to 79 % prefix reads, so trimming the prefix is the
right lever (feasibility doc, section 3).

## Rules and procedures it implements

- **Alignment board rule 1.** `messages()` and `chat_completions()` are callers of `decide`; they
  are not edited here. No routing logic, fingerprint or effort code is read or written.
- **Spec section 9.** Every layer has a silent fallback: all flags default off, a bad environment
  value falls back to its default, `plan_trim` and `extract_applied_edits` never raise, and a body
  the layer cannot handle is returned untouched with a counted reason.
- **Spec section 7, attribution.** Layer savings are in their own table, valued by the served
  model's own cache-read rate on the row's own local day, and never added to routing savings.
- **Provider constraints** (docs read 2026-12-21): never override a `context_management` the
  caller sent; append to, never replace, a caller's `anthropic-beta`; Anthropic route only.

## Configuration (all off by default)

| Variable | Default | Meaning |
|---|---|---|
| `CHEAPER_LAYER_TRIM` | off | `1`, `true`, `yes` or `on` enables the layer. Anything else is off. |
| `CHEAPER_LAYER_TRIM_MODE` | `conservative` | `conservative` keeps 3 tool uses, `aggressive` keeps 1. |
| `CHEAPER_LAYER_TRIM_TRIGGER` | 100000 | Input tokens at which the provider starts clearing. |
| `CHEAPER_LAYER_TRIM_AT_LEAST` | 20000 | Minimum tokens a clear must remove, or the provider skips it. Guards the cache. A first guess, not a measured optimum. |
| `CHEAPER_LAYER_TRIM_EXCLUDE` | none | Comma-separated tool names never cleared (the keep-set). |

## What else it affects

- `app.py` now imports `layers`; the gateway fails to start if the file is missing from an install.
  Checked: `cli/package.json` `files` lists `assets/gateway/app/*.py` and the Dockerfile runs
  `COPY app ./app`, so the new module ships on both paths. I found no explicit module list in the
  installer sources.
- `Metrics.__init__` creates one table and two indexes with `IF NOT EXISTS`. An older database gains
  them without touching its rows (tested).
- The usage dict passed to `on_complete` can now carry an `applied_edits` key. The existing
  `_record` closures ignore unknown keys.

## Known gaps, stated plainly

- **Gross, not net.** `cleared_input_tokens` is what the provider removed on that request.
  Clearing invalidates the cached prefix, so the first request after the cleared set grows pays a
  cache write. Nothing here nets that out; a holdout arm is needed to prove the net saving.
- **Compaction is not built.** Its cost sits in `usage.iterations`, which `_usage_from_body` does
  not read; that fix belongs with the compaction change.
- **Other model families.** Only the Anthropic route is planned. I read only the Anthropic docs.
- **Not wired.** No request is changed until the seam lands.

## Overlap found after the plan was approved

Two unmerged, **local-only** branches from 2026-12-15 already implement parts of layers 3 to 6:
`wt/gateway-optimizer` (`optimize.py`, an opt-in request optimizer) and `wt/gw-safeguards`
(`safeguards.py`, an exact-response cache, coalescing, Batch API routing and cancel-on-disconnect).
Neither is on `origin`, and both are 83 commits behind `origin/dev`. This change does not touch
them and does not depend on them; the feasibility doc, section 10, says what it changes for the
later phases. `wt/gw-safeguards` also replaces the two `_forward` calls in the handlers, so the seam
cannot be finalised until the owner decides how the two lines of work are reconciled.

## The seam (for the router decide-path owner)

One call after `decide` in each handler that returns the edited body and headers plus a completion
hook. It is prepared on a separate branch, `wt/infra-layers-seam`, kept out of this change on
purpose so that merging this change cannot alter the decide path.

## Proof, and what it does not cover

Selected by blast radius (the three new test files, the suites of the two changed modules
`test_metrics.py` and `test_forward_usage.py`, and the importers of `app.py`, `test_app.py` and
`test_auth.py`), run through `heavy-run --local` on the Python 3.11 that has pytest, httpx and
fastapi:

- **240 passed**, 1 deprecation warning from the test client, in 16.5 s.
- The first run had **2 failures, neither in the layer code**. `test_summary_is_unchanged_by_layer_events`
  failed on its own control because `summary()` carries two wall-clock fields; the test now strips
  `timeseries.now` and `freshness.age_seconds` and asserts the decision row is actually counted.
  `test_the_cache_state_rule_is_identical_in_both_runtimes` failed because the sparse worktree had no
  `cli/src/peek/derive.js`; with `cli/src` added to the sparse set the same test passes. That is the
  control: same test, same code, file present or absent.
- **Mutation check, 7 of 7 caught**, each in a scratch copy with the anchor asserted to occur once and
  the new text asserted present: caller-owned `context_management` ignored, `anthropic-beta` replaced
  instead of appended, stream sniffer dropping `applied_edits`, `token_class` ignored when valuing,
  thinking clearing counted as a trim saving, replay no longer idempotent, `apply_trim` mutating the
  caller's body. Each run failed and named its guarding test; the pristine control passed (87 tests).

Not covered: the rest of the gateway suite, the JavaScript suites, CI (known debt K1 to K4 on `dev`
still fails there), any handler-level behaviour with the seam in place (the seam is not built), and
speed (no benchmark). Nothing was deployed.

## Pillars (App Development Mandate, backend)

- **Speed:** the layer is a dict copy and a few comparisons per request, and does no I/O.
  Unmeasured; no benchmark was run.
- **Reliability:** every function fails open and counts the reason; a ledger write failure is
  retried, counted and raised into the existing swallow-everything callback.
- **Consistency:** one idempotency key per (request, layer); savings valued on the same price-date
  frame as the routing ledger.
- **Redundancy:** N/A for this change. It adds no new write path beyond the local SQLite file the
  gateway already owns.
