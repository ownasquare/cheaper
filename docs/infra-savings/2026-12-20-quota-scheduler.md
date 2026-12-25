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

* It sees almost no headroom until the handler patch lands. The request seam (`more_layers.apply_more`) calls it,
  after budget, and its completion callback feeds the tracker before the callback's 200-only guard (so a 429
  counts), but the upstream's headers reach `usage` only through the patch (`2026-12-20-quota-scheduler-handler-seam.md`).
  Without them a 429 alone still marks that model exhausted for 60 s (the status is already in `usage`), so the next
  request for that model records a `downgrade` decision in shadow. Low-but-not-exhausted headroom needs the
  headers, so no soft-stop hint can be added until the patch lands. The feature row is `wired: true`, so the admin
  switch works. (The `features.py` proof text still says "today it records nothing"; that is too strong and is a
  follow-up edit to source.)
* It does not delay, switch a model, or abort a stream. Those are handler code (board rule 1).
* In `on` mode the only body change is the soft-stop hint, appended to the last user turn exactly where the budget
  layer's hint goes, with the same skips (a request with `tools`, a `tool_result` turn, thinking) and never
  stacked with it.

## Thinking stand-down (2026-12-24)

The hint is added to one request only, so the client resends that turn without it, and a thinking block signed
over the hinted turn is refused. Reproduced through the real gateway against the strict stand-in: a tool-free
conversation with thinking, `quota` on and low headroom answered `[200, 400]` (part `messages`). The soft stop now
uses `output_budget.thinking_skip`, the same test as `budget`: it stands down when thinking is asked for or a
thinking block is in the history (`thinking`), and on a model that can think unasked unless thinking is disabled
(`thinking_checked_model`). The event's action is `skip:<that reason>`, so it is counted under its own name; the
ledger row still records the `soft_stop` decision with `applied` false. The second reason is parity with `budget`:
the stand-in only signs thinking when it is requested, so the unasked case was not reproduced.
Proof: `tests/test_quota_thinking.py`, which also shows the same conversation without thinking is still hinted.
The conformance run cannot show this defect by itself, because the stand-in sends no rate-limit headers.

### Other modules that add a sentence to the newest turn

* `cascade` (library, no caller in the gateway): same defect, reproduced with `run_cascade` against the stand-in
  (the turn after it got a 400). Fixed the same way, checked against both models that can answer
  (`tests/test_cascade.py`).
* `structured_output` (connected, needs the `x-cheaper-structured` header): stands down when thinking is
  requested, but not on a model that can think unasked. Observed: it appends to a `claude-sonnet-5-5` request with
  no `thinking` field. That the next request would then be refused rests on the provider's 5.5 behaviour, which the
  stand-in does not model, so it is **not reproduced and not changed**.
* `external_memory` (library, no caller): stands down on requested thinking and on thinking in the history, with
  the same unasked-thinking gap. Read from the code; not reproduced and not changed.
* `template_select` (no caller found) rewrites the wording of the `budget` and `cascade` sentences; it adds none of
  its own to a request that has neither.

This list comes from a search of `app/*.py` for `append_to_last_user`, `last_user_index` and list or string
concatenation into a turn. Modules that rewrite text already in the newest turn were not audited here.

## Not measured, not verified

* How often headroom is low, a stream loops, or a sign-off is followed by more text. The ledger holds none of them
  and live traffic has not transited this gateway (feasibility doc, sections 2 and 7).
* Which rate-limit header family real traffic carries. Only the documented `anthropic-ratelimit-*` and
  `retry-after` are read.
* Whether the provider stops billing when a client disconnects mid-stream.
* The false-positive rate of the two signals on real answers: the tests use constructed text. Shadow rows will
  measure it.

## Status and proof (2026-12-23)

The layer, its tests, the feature row and the `apply_more` stage are on `origin/dev` (a harvest merge brought both
branches in, `cb855ebf` and `b309203e`, while this thread waited on its proof run; it opened no PR). The handler patch is **not** applied and was rebuilt
against `09151ef3ab`; see `2026-12-20-quota-scheduler-handler-seam.md`. Proof, heavy-run `--local` at that commit:
1,782 tests passed over 15 selected files (the layer's own two, those that pin the layer list or the features
listing, and 8 of the roughly 23 test files that import `more_layers`; the rest were not run); 217 passed with the patch applied to a
copy; the mutation check caught 19 of 19. The first proof run (2026-12-21) found two defects in this thread's own tests
(a bytes-built mock response that cannot stream, and `test_features_api` not expecting the new editable id), both fixed
before landing.
