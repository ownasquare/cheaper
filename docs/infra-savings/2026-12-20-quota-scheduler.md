# Quota- and waste-aware scheduling (layer 6): what v1 is

Code: `cli/assets/gateway/app/quota_scheduler.py`. Tests: `cli/assets/gateway/tests/test_quota_scheduler.py`.
Why it stops at observation and pure decisions, with the numbers: `2026-12-20-quota-scheduler-feasibility.md`.
Spec: `2026-12-20-net-new-layers-spec.md` section 6.

## What it is

Four pieces, none of which touches the wire on its own.

| Piece | What it does |
|---|---|
| `HeadroomTracker` | Keeps the latest rate-limit reading per model (the pool), in memory, from the allow-listed upstream headers. A reading expires at its reset time or after 60 s. Also counts the NAMES of rate-limit headers seen, never their values. |
| `decide(headroom, class, urgent)` | Pure. Returns `none`, `delay`, `downgrade` or `soft_stop`, each with a reason. Unknown, stale or healthy headroom is `none`. |
| `WasteDetector` | Pure watcher over a streamed answer's `text_delta`s. Reports `abort` only when two independent signals hold. |
| `pre_forward` / `post_usage` | Observe-only recording: an event per request and one ledger row under the layer name `quota`, with `tokens_avoided = 0`. |

## The decision, in one table

Headroom is the smallest remaining/limit over the dimensions the upstream reported. Low is at or under 10%,
critical at or under 3% or exhausted (a 429, or a `retry-after`). Both thresholds and the 30 s delay cap are
configurable: `CHEAPER_QUOTA_LOW`, `CHEAPER_QUOTA_CRITICAL`, `CHEAPER_QUOTA_MAX_DELAY_S`.

| Request | Low | Critical |
|---|---|---|
| marked `x-cheaper-background`, not urgent, wait fits the cap | `delay` for the wait | `delay` for the wait |
| anything else (the default, interactive), or urgent | `soft_stop` | `downgrade` |

`delay` is returned only for a request positively marked `x-cheaper-background` and never for one marked
`x-cheaper-urgent` (a test walks the whole input grid). Interactive calls are a median 5.6 s apart and a third
under 2 s, so a delay would be wall-clock time the user waits; the spec's own 200 ms bound rules it out for them.
`downgrade` names an action and a reason only: the model is a routing decision and this module imports nothing
from the router.

## The waste detector

* **R, a loop shape:** the end of the text is one block of 80 or more characters repeated three or more times in a
  row, covering 400 or more characters, and it still holds at two consecutive 1,000-character checkpoints.
* **C, a position fact:** a sign-off phrase ("let me know if", "hope this helps", and a few more, English only)
  was written and 600 or more characters followed it.
* `abort` needs both. Either alone is `watch`. A stream with a `tool_use` block is `skipped`. Checkpoints sit at
  fixed character offsets, so the verdict does not depend on how the stream was chunked. Memory is bounded
  (a 4,000-character window) and checks stop at 400,000 characters.

## Recording

`quota` events go through the layer sink. One ledger row per request is written by `post_usage` only when there is
something to say: a decision other than `none`, or a waste verdict of `abort` or `watch`. The row carries
`tokens_avoided = 0`, basis `shadow_decision`, and a detail of numbers and short codes: the decision and its reason,
the headroom (fraction, limiting dimension, reset, retry-after), the request class, and the waste verdict.
No prompt or response text is stored, ever.

## What it does not do

* It sees no headroom until the handler patch lands. The request seam (`more_layers.apply_more`) calls it, after
  budget, and its completion callback feeds the tracker before the callback's 200-only guard (so a 429 counts), but
  the upstream's headers reach `usage` only through the patch (`2026-12-20-quota-scheduler-handler-seam.md`).
  Until then every decision is `none` and nothing is recorded. The feature row is `wired: true`, so the admin
  switch works and changes only that unfed stage.
* It does not delay, switch a model, or abort a stream. Those are handler code (board rule 1).
* In `on` mode the only body change is the soft-stop hint, appended to the last user turn exactly where the budget
  layer's hint goes, with the same skips (a request with `tools`, a `tool_result` turn) and never stacked with it.

## Not measured, not verified

* How often headroom is low, a stream loops, or a sign-off is followed by more text. The ledger holds none of them
  and live traffic has not transited this gateway (feasibility doc, sections 2 and 7).
* Which rate-limit header family real traffic carries. Only the documented `anthropic-ratelimit-*` and
  `retry-after` are read.
* Whether the provider stops billing when a client disconnects mid-stream.
* The false-positive rate of the two signals on real answers: the tests use constructed text. Shadow rows will
  measure it.
