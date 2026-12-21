# Layer: speculative pre-fetching (`prefetch.py`)

Date: 2026-12-21. Part of `2026-12-21-six-more-layers-feasibility.md`. Status: **library only, default off,
no caller, and it never makes a call.**

## What it does

`Prefetcher.pre_forward(body, session=..., ...)` classifies the request (`task_class.py`), scores the previous
prediction for that session against it (hit or miss), updates a bigram table of task-class transitions,
predicts the next class, and returns a `PrefetchPlan`. The plan is `fire` only when every guard passes;
otherwise `noop` with a named reason. The body is never changed. Nothing here performs a call: the module
imports no HTTP client (a test parses its imports).

## Why it cannot fire today (observed)

1. No managed key. The gateway only forwards the caller's credential (`_FWD_EXACT`, `app.py`). The spec says
   a speculative call must never run on a paid key and must be a no-op when no managed key exists.
2. No semantic cache to store the result in (phase 3 of the sibling plan, default off, unbuilt).
3. A predicted request type is not a request, so a stored result for "a summarize call" cannot match an unseen
   prompt. This is the premise I could not repair, and the reason the skeleton prompt was not built.
4. The spec's data source has no request type: `decisions` stores tier, model, reason. The predictor counts its
   own classifications.

## Rules it implements

- Confidence threshold 0.6 (`THRESHOLD`). A bigram needs 5 observations (`MIN_SUPPORT`) before it can predict;
  without that a pair seen once has confidence 1.0.
- Auto-disable: miss rate above 70 % over a **full** window of 50 predictions, latched until `reset()`.
  Exactly 70 % does not trip. Only predictions at or above the threshold are scored.
- Per-session sunk-cost budget (2,000 tokens). Spend that was not reported is counted in `sunk_unknown`, never
  guessed.
- Never predicts a critical class (code_fix, code_gen): a speculative call without the content is meaningless.
- Kill switch: `CHEAPER_LAYER_PREFETCH=off|shadow|on`, `CHEAPER_LAYERS_DISABLE=1`,
  `x-cheaper-layers-off: prefetch|all`. `shadow` never fires, even with a key.
- Credentials: headers are read for the kill header only; the managed key is read for presence only. A test
  feeds a secret in both places and searches every stored and emitted object for it.

## What it is good for now

In `shadow` mode it answers the question that has to be answered before the rest is worth building: **how
predictable is this traffic?** `tracker.miss_rate` is the hypothetical hit rate of the predictions it would
have fired. If that is poor, the layer should be dropped, not wired.

## What else it touches

New files only: `app/prefetch.py`, `tests/test_prefetch.py`. Depends on `layer_kit.py`, `task_class.py`.
State is in memory and bounded (2,000 sessions); it is lost on restart.

## Proof

`test_prefetch.py`: 27 tests; with the kit, classifier and budget tests, 151 passed via heavy-run `--local`,
Python 3.11. Covers the bigram arithmetic, order 2, tie-break, the exact 70 % boundary, latching, each guard
on its own, shadow scoring, a credential search, the import scan and a p95 overhead bound.

## Not verified

- Any hit rate on real traffic. No caller exists, so nothing has been scored.
- That the task-class keywords describe the harness traffic. The classifier is a heuristic report.
