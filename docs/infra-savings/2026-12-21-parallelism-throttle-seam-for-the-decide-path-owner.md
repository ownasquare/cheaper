# parallelism_throttle: wiring patch for the decide-path owner (not applied)

Feasibility and design: `docs/infra-savings/2026-12-21-parallelism-throttle.md`. Patch:
`docs/infra-savings/2026-12-21-parallelism-throttle-seam.patch`. Board hard rule 1: nothing in this PR edits
`app.py`, `decompose.py` or `more_layers.py`; this is the change that would, written and checked, for the owner
to apply or refuse.

## What the patch does (16 source lines added, 2 removed, in two files; plus one new test file)

| File | Change |
|---|---|
| `tests/test_parallelism_throttle_seam.py` (new, 140 lines) | pins the two call sites: `apply_more` counts calls and returns the caller's own objects, gives the slot back when the call failed or reported no usage, survives a fault in the observer; `decompose` runs 4 wide with the throttle off, in shadow, with a high or unknown budget, and 1 wide in `on` with a low budget |
| `more_layers.py` | imports the module; adds `parallelism_throttle` to the `modes` tuple in `apply_more`; one observer stage after the `prefetch` stage (same shape: never changes `cur`); `parallelism_throttle.post_usage(ctx_t)` as the FIRST line of `on_complete` |
| `decompose.py` | imports the module; the semaphore width is `advised_concurrency(CONCURRENCY, ...)` instead of the constant |

`app.py` is not touched: `apply_more` already receives `session`, `req_headers`, `family` and `env`.

## Three things to read before applying

1. **`post_usage` is first on purpose.** `on_complete` returns early when `status` is not 200 or `usage_source`
   is not `body`. A call that failed, or reported no usage, is still finished; if the release sat below those
   returns, its in-flight slot would be held until the 900 s staleness drop. (`_forward` fires `on_complete`
   exactly once, but not at all when it raises before the upstream answers or when the Meta fallback answers
   instead. Those slots expire; nothing reads the count to throttle.)
2. **It changes no byte of a request.** `pre_forward` returns the body it was given; the stage's return value
   is discarded. In `on` the only effect is that the `decompose` semaphore may be narrower than 4, and
   `decompose` has no caller yet. `body` is not rebound, so the Meta fallback still sees the caller's own body.
3. **`session` is `""` today.** `messages()` reads `x-session-id` (`app.py:1034`) and nothing in this repo sends it,
   so the observer counts one anonymous gateway-wide bucket and says so in every event (`session_known: false`).
   Setting `CHEAPER_LAYER_PARALLELISM_THROTTLE=shadow` still answers the first question, how often a second call is
   in flight, for the whole gateway. It cannot say per session until a client sends the header.

## Checks run on the patched tree

Recorded in the feasibility doc, section 7 (the patch applied to a clean copy of this branch, the blast-radius
files run, then the patch reverted and `git status` read back clean).

## What this does not do

No delay, queue, reject or rewrite. No `tool_choice` edit (the provider lists that as a Messages-cache
invalidation, feasibility section 1). No dollar or token saving is recorded: there is no baseline for a call that
did not happen. No dashboard or tagline category (spec section 7: one follow-up after two layers log cleanly).
To apply: `git apply docs/infra-savings/2026-12-21-parallelism-throttle-seam.patch`, then run the files in the
feasibility doc's section 7.
