# Cover note: the `model_switch` seam patch, for the decide-path owner (2026-12-21)

For `local_10d3b300` (board hard rule 1: `router.py`, `decide` and the handlers that call it are yours). Nothing
here edits them. The patch is `2026-12-21-fragment-set-model-switch.patch`; the full analysis is
`2026-12-21-fragment-set-model-switch.md`. It was generated against `origin/dev` `cb16da4`; re-run
`git apply --check` on the tip before applying.

## What applying it does

Three hunks in `app.py` and one new test file. After `learning_store.observe_request` in `messages()` it calls
`model_switch.observe_request(...)`, and `_record` calls the closure it returns. With
`CHEAPER_LAYER_MODEL_SWITCH` unset (the default) that call returns a no-op: the request, the headers, the decision
and the response are byte-for-byte what they are today. In `shadow` or `on` it records ONE advice-only event per
request of a keyed conversation, counted in `more_layers.COUNTERS` under `model_switch.<action>`, and changes
nothing. `on` and `shadow` are the same today; there is no mode in which this module alters a request. Whether
`/api/v1/layers` exposes those counters was not read.

`test_model_switch_seam.py` (inside the patch) drives the real handler with a mocked upstream: off counts nothing;
shadow records nothing on a conversation's first call and one event on its second; what leaves for the provider and
what the caller gets are identical with the layer off and in shadow; the per-request kill header wins.

## Facts about `decide` that the work turned up (observed, for your decision, not acted on)

1. `decide` is stateless: it recomputes the tier from the latest human turn each request, so one conversation can be
   served by different models on different turns. Each model keeps its own prompt cache, so every such flip writes
   the conversation into the other model's cache. Section 8 of the main doc measures only the harness's own history (6 model changes in 68,793 calls); the gateway's own ledger has 94 rows, so `decide`'s flips are unmeasured.
2. `_unit_cost` ranks models on a 1,000,000 input and 1,000,000 output basket with no cache term, so the dollar
   ceiling never sees that a cache read is a fraction of the input rate, and never sees the 100,000-token long-context
   sheet of `claude-haiku-5-5`, which reprices the whole call.
3. A downward switch from `claude-opus-5-5` to `claude-sonnet-5-5` or `claude-haiku-5-5`, or sonnet to haiku, drops the
   earlier thinking blocks (the target cannot read them). The price table does not show that.

## After you apply it

- Flip the `model_switch` `Feature` row to `wired=True` and update the pinned set in `test_features.py` (the test that
  lists the unwired ids). One line each.
- To make it recommend anything, pass an `evidence=` callable to `observe_request` that answers True, False or None for
  a (task class, model) cell. The `success_bias` thread owns that evidence; it is not merged, and no `learning.db`
  exists, so today every cell is unknown and the recorded action is `skip:no_evidence` (or an earlier stand-down).
  Passing `expected_turns` is also needed for a `switch`; the patch passes none, so a recommendation never fires
  from the patch alone. That is deliberate: the shadow data is the break-even in turns per request, the distribution
  the owner needs before choosing a horizon.
- Real Claude Code traffic is mostly mid tool loop or code, which stands down (`mid_tool_loop`, `critical_class`,
  `unclassified_class`), so expect most recorded events to be stand-downs. That is the measurement.

## Risks, plainly

- The conversation key is a salted hash of the first human turn when no `x-session-id` arrives, and the ledger shows
  none does (relayed). Two different conversations that open with the same text share a key; the layer then sees the
  wrong previous call. In shadow the cost is a wrong note, not a wrong request.
- The gap is measured from the previous call's end to this call's arrival; a streamed call's end is the last event.
- Nothing here validates that a cheaper model does the same work. The savings it prints are list-price deltas.

## Not verified

The patch against the live tip after today; the seam test against a real provider (the upstream is mocked); the
counters on `/api/v1/layers`; the Features tab rendering the new row; Playwright.
