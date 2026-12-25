# Layer: model cascade (`cascade.py`)

Date: 2026-12-21. Part of `2026-12-21-six-more-layers-feasibility.md`. Status: **library only, default off,
no caller.** `decide` is not touched and not imported.

## What it does

`run_cascade(body, call=..., ladder=[cheapest, next, ...], baseline_model=...)` asks the cheapest rung first,
appends an instruction to end the reply with `<confidence>0.00</confidence>`, strips that tag, and returns the
answer when the confidence is at or above the floor (0.7, tunable per class). Below the floor, or when the
confidence is missing, the reply is empty or `stop_reason` is `max_tokens`, it re-fires the original request one
rung up with the draft attached and returns that answer. `result.response is None` always means "serve the
request the normal way": layer off or ineligible, or a call failed. It never returns a half answer and never
returns a draft it doubted.

## Why it is narrower than the spec

- It needs the whole first response, so it cannot stream. Claude Code streams and sends `tools`, so it is
  ineligible by construction. What remains is tool-free, non-streaming requests.
- An escalation is a second full upstream call, which cannot meet spec section 8 (200 ms at p95). The caller
  must opt in per request with `x-cheaper-cascade: 1`; without it nothing changes even when the layer is on.
- Eligible classes are explain, summarize and review only (spec: never code_fix or code_gen). The task class is
  a keyword report from `task_class.py` and fails toward the critical classes.
- It does not choose the rung. The caller passes the ladder and the router's chosen model as the baseline; a
  request the router already sent to the cheapest rung is skipped (`already_cheapest`).

## Thinking stand-down (2026-12-24)

Both sentences cascade adds (the confidence instruction and the escalation preamble) go on the newest turn, and the
client resends that turn without them, so a thinking block signed over it is refused. Reproduced with `run_cascade`
against the strict stand-in (400 on the following turn). `plan_cascade` now asks `output_budget.thinking_skip` for
both models that can answer, and skips with `thinking` or `thinking_checked_model`.
Proof: `tests/test_cascade.py`, `test_a_thinking_conversation_is_still_accepted_on_the_turn_after_a_cascade`.

## Rules it implements

- Cost guard (spec 4.3): per class, a window of 20 calls compares cascade cost with the counterfactual single
  call on the baseline model; above 1.30x the class latches off until `CascadeState.reset()`. Costs come from an
  injected `price_fn(model, usage)`; without one the guard cannot run and `state.unpriced` counts the calls.
  The baseline figure is an estimate (the same final usage priced on the baseline model) and is recorded under
  `detail.cost_baseline_est`, never as `est_tokens_avoided`.
- Provider-reported usage of each call goes in `observed` (`cheap`, `final`).
- Kill switch: `CHEAPER_LAYER_CASCADE=off|shadow|on` (default off), `CHEAPER_LAYERS_DISABLE=1`,
  `x-cheaper-layers-off: cascade|all`. `shadow` plans and records and calls nothing.
- No HTTP client and no credential: `call` is injected, and header values are never stored or emitted (tested).

## What else it touches

New files: `app/cascade.py`, `tests/test_cascade.py`. `layer_kit.py` gained `append_to_last_user` and
`message_text` (three tests added to `test_layer_kit.py`); `output_budget.py` still carries its own copy of the
append logic and was not edited.

## Proof

`test_cascade.py` with `test_layer_kit.py` and `test_task_class.py`: 117 passed via heavy-run `--local`,
Python 3.11. Covers the confidence parser (including out-of-range and non-trailing tags), each ineligibility
reason, the inclusive floor, escalation with the draft attached, four unverifiable replies, failed and error
calls, the 20-call window latching off at 1.33x (and not before the window is full), a mostly-accepted class
staying on, unpriced calls, and a large-prompt overhead bound.

## Not verified

- That a model's own confidence tracks correctness for these classes. The guard measures cost, not accuracy.
- Whether any real caller sends tool-free, non-streaming requests through the gateway at all.
- Behaviour against the real provider: every call in the tests is a scripted fake.
