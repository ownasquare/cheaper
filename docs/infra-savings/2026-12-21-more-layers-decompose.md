# Layer: token-aware decomposition (`decompose.py`)

Date: 2026-12-21. Part of `2026-12-21-six-more-layers-feasibility.md`. Status: **library only, default off,
no caller.** `decide` is not touched and not imported.

## What it does

`plan_decomposition(body, cheap_model=, mid_model=, windows=)` sizes one single-turn, tool-free, non-streaming
request. If it fits the cheap model's usable window there is nothing to do; if it does not fit the mid model
either it is left alone; if it fits mid but not cheap it is split into chunks that each fit cheap.
`run_decomposition(..., call=)` sends each chunk to the cheap model (4 at a time), checks each reply for
completeness, retries only a missing piece (twice at most), then stitches on the cheap model, or on the mid model
when the partial results do not fit the cheap window. Splitting prefers file headers (`diff --git`), then
headings and rules, then top-level code, blank lines and sentence ends, and only then a hard cut at whitespace.
The chunks concatenate back to the payload exactly; a test pins that for seven text shapes.

## Why it is in the gateway directory, not the CLI

The spec put it in the CLI. `cli/src` and `cli/bin` contain no model-call site (grep: only comments mention
`/v1/messages`) and see no incoming task; tasks reach the gateway. So it is a pure library next to the other
layers. The window table is a required argument because this repo has none; nothing was invented.

## Limits, and the rules it implements

- One call becomes N+1, so it cannot meet spec section 8 (200 ms at p95). The caller opts in per request with
  `x-cheaper-decompose: 1`.
- Only summarize, explain and review. code_fix and code_gen are atomic (the classifier says so), and
  `x-cheaper-atomic: 1` marks any request atomic (spec 6.3). Multi-turn requests and any with `tools`,
  `stream`, or a `tool_result` turn are skipped.
- Map-then-merge is lossy at chunk boundaries compared with one long-context call. Quality is not measured here.
- A piece still failing after its retries abandons the whole attempt (`result.response is None`, serve
  normally); it never stitches around a hole. A failed merge does the same.
- The saving is a price difference on the same tokens: `cost_decomposed` and `cost_baseline_est` come from an
  injected `price_fn`, are recorded in `detail`, and are labelled estimates. `est_tokens_avoided` stays None.
- Kill switch: `CHEAPER_LAYER_DECOMPOSE=off|shadow|on` (default off), `CHEAPER_LAYERS_DISABLE=1`,
  `x-cheaper-layers-off: decompose|all`. `shadow` plans and records and calls nothing.
- No HTTP client, no credential: `call` is injected; header values are never stored (tested).

## What else it touches

New files only: `app/decompose.py`, `tests/test_decompose_split.py`, `tests/test_decompose_run.py`.

## Proof

38 tests in the two decompose files, plus `test_layer_kit.py`: 101 passed via heavy-run `--local`, Python 3.11.
A first run failed one test (three bad replies for one piece, expecting success): the test was wrong, since
`MAX_RETRIES` is 2 and so three failures exhaust a piece; it now checks each failure type separately and checks
that the last allowed retry succeeds. Planning a 1.2 MB task into about 50 chunks runs under the 200 ms budget.

## Not verified

- Any real model: every call in the tests is a scripted fake.
- The window table the caller will pass; usable tokens are `(window - 2000) * 0.9`, a conservative guess.
- That the split loses nothing that matters for a given task class.
