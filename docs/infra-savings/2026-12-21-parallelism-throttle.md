# Adaptive parallelism throttling by remaining session budget (phase two): feasibility and what ships

Written 2026-12-21 against `origin/dev` `03a043b` and later, before any code. Spec section 6 of
`docs/infra-savings/2026-12-21-code-text-set-spec.md`; survey section 4 item 8 of the `-survey.md`.
Labels: **observed** = read in this thread (source named); **inferred** = reasoned, not checked;
**not measured** = this thread could not measure it, and why. A grep that matched nothing is written
"my grep did not match", never "there is no X".

## 0. The answer

1. **The gateway controls one concurrency limit, and nothing calls it.** `decompose.CONCURRENCY = 4`
   (`decompose.py:62`, an `asyncio.Semaphore` at `:291`, `asyncio.gather` at `:310`) sits in a library
   with no caller. Every other parallel call is made by the harness, outside a proxy.
2. **The one request field that limits parallel tool calls is not used.** `tool_choice.disable_parallel_tool_use`
   is binary, and the provider lists changing it as a Messages-cache invalidation (section 1).
3. **No honest per-session budget source exists on `dev`.** `quota` and `allocate` have landed nothing, the
   ledger's per-session read is heavy, and `session` is `""` for all traffic today (section 2). The budget is
   therefore an argument, with an optional user-set total or remaining from a header or an env var.
4. **Shipped: advice and an observer, nothing that acts.** `throttle(remaining, total, base, floor=1,
   override=None) -> int`, always at least 1; an in-memory per-session in-flight table; in `shadow` and `on`
   an event saying "this call arrived as call N, advised width was M" without delaying, dropping or editing
   anything; and `advised_concurrency(base, ...)` for the `decompose` semaphore. It claims no token or dollar
   saving and writes no ledger row.
5. **Wiring is a patch and a cover note, not applied** (`app.py` is the decide-path owner's, `decompose.py` was
   named off limits): `docs/infra-savings/2026-12-21-parallelism-throttle-seam.patch`.
6. **Not measured:** how often a session has more than one call in flight, and whether the 0.5 high-water mark is
   right. The observer is the instrument for the first; the second is a judgment (section 5).

## 1. What parallelism can the gateway control?

Searched `cli/assets/gateway/app/*.py` and `cli/src/gateway.js` for `Semaphore|asyncio.gather|httpx.Limits|
max_connections|limit_concurrency|ThreadPool|CapacityLimiter|workers|run_in_executor|to_thread`. Positive control:
it finds `decompose.py:291` and `:310`. The other hits are 15 `asyncio.to_thread` calls in `app.py` that move
blocking work (ledger reads, exports, feature-store writes) off the event loop; none sets a limit. `cascade.py`
has no concurrency primitive (my grep for `Semaphore|gather|concurrent` there did not match).

| Place | Whose | Can a proxy set its width? |
|---|---|---|
| Running the tool calls in one assistant turn | the harness. The provider's parallel-tool-use page: "How you run those calls is your decision" (read 2026-12-21) | **No.** The gateway never sees a tool run. |
| How many `tool_use` blocks the model emits in one turn | the request: `tool_choice.disable_parallel_tool_use` | Only on or off. With `auto`, `true` means at most one; a width of 2 or 3 cannot be expressed. See below. |
| The gateway's own sub-calls | `decompose.CONCURRENCY` | **Yes, if wired.** It is the only controller found. |
| Delaying a request before `_forward` | the handler | It would throttle upstream concurrency, but it is a sleep on the critical path (spec section 8: no more than 200 ms at p95) and handler ground. Not built. |

**Why `disable_parallel_tool_use` is not written by this layer** (provider docs, read 2026-12-21):
- it lives inside `tool_choice` and is not a top-level parameter (parallel-tool-use page);
- "Set it on the request that returns tool_use. Setting it on a later request has no effect on earlier tool
  calls" (troubleshooting page, "disable_parallel_tool_use seems ignored");
- the cache table on the "Tool use with prompt caching" page lists "Changing `disable_parallel_tool_use`" and
  "Changing `tool_choice`" as invalidating the **Messages cache**. Cache reads are 98.2% of input tokens and
  76.3% of input spend (board, step-one report), so every flip would re-bill the whole history at the write rate
  to save, at most, one batched tool call;
- it is documented as unsupported with programmatic tool calling.
A throttle that flips it mid-session costs far more than it could save. If a client wants one tool call per
turn, it can set the field itself from the first request, where there is no cache to lose.

**What the gateway can observe:** its own in-flight upstream calls. `messages()` enters the seam before
`_forward` and `on_complete` fires after the last byte (`app.py:1386-1408`, "EXACTLY ONCE", and from
`body_iter`'s `finally` on a client disconnect). Observed gaps: an exception before `_fire` (a connect error in
`_client.send` or `_client.post`) and the Meta fallback return (`app.py:1412-1417`, `:1458-1462`) never fire
it. So the in-flight table drops an entry after 900 s instead of trusting `on_complete`, and the advice path
never reads the table (a leaked slot could otherwise over-throttle).

## 2. Where would "remaining session token budget" come from?

| Candidate | What I read | Verdict |
|---|---|---|
| `quota` (`layer-quota-d2d98f`) | `git log origin/dev..HEAD` is empty; `git status` shows one untracked feasibility doc, which I read and did not copy. It proposes reading `anthropic-ratelimit-tokens-remaining/limit` response headers. | Nothing landed. If it does, those two numbers are exactly `(remaining, total)` for `throttle`. A rate-window headroom, not a session budget. |
| `allocate` (spec `2026-12-21-unique-layers-spec.md` section 5) | No worktree or branch of that name (`git worktree list` and `git branch -a`: my grep for `alloc` did not match). | Nothing to read. Its spec says it tracks remaining session budget and hands a ceiling to the output-budget and prune layers. |
| `multi_probe`, `layers-c-depth-limit` | both worktrees clean, 0 commits ahead of `origin/dev` | Nothing landed. |
| The ledger | `Metrics.summary(session=...)` (`metrics.py:1042`) returns per-session `in_tokens` and `out_tokens` sums by tier, but runs four queries and a Python pass over up to 5,000 rows. | A spent figure exists, uncached tokens only. Its cost on the request path is **not measured**, so nothing here calls it. A caller may pass `spent=`. |
| The user | a total or remaining token budget in a header or an env var | The only source that is honestly "the session budget", because the user is the one who has one. |

**Re-read at `origin/dev` `3ef873e` (2026-12-21, after merging it into this branch):** still no session-token
budget source. New on `dev` since I started: `max_tokens_adapt.py` (an output `max_tokens` estimator, not a
budget) and `docs/session-budget/2026-12-21-session-memory-budget.md` (it is about the Claude app's RAM, not
tokens). My grep for `remaining.*budget|session budget|budget_tokens|session_budget` over `app/*.py` hit
`app.py`, `fingerprints_qwen.py`, `prefetch.py` (the speculative-spend cap), `router.py` and this module; I did
not open the first, second and fourth hits for that phrase.

**How `messages()` derives `session`:** `request.headers.get("x-session-id") or ""` (`app.py:1034`, and `:1507`
for chat completions). Producers of `x-session-id` in `cli/src`, `cli/bin`, `cli/assets` and `cli/scripts`:
none (my grep matched only the two reads and a comment at `app.py:496`). The ledger's session comes later from
the transcript joined on the provider request id (comment at `app.py:1031-1033`), which is not available at
request time. So for traffic today `session` is `""`, and the observer's per-session count is one anonymous,
gateway-wide bucket (flagged `session_known: false` in every event). Per-session budgets need a client that
sends the header. **Not verified:** whether the harness itself sends any session header the gateway does not read.

Inputs `throttle` accepts, in order: an argument (a real source), then `x-cheaper-budget-remaining`, then
`total - spent`, where the total is `x-cheaper-budget-tokens` or `CHEAPER_SESSION_BUDGET_TOKENS`. An unknown
budget returns the base: unknown is never "low". `x-cheaper-parallelism` is an explicit advised width that wins.

## 3. What ships

`cli/assets/gateway/app/parallelism_throttle.py`, imports only `layer_kit` and the stdlib (a test pins no
network client, no `sleep`, no task creation).

| Name | Does |
|---|---|
| `throttle(remaining, total, base, floor=1, override=None, *, high=0.5)` | pure; override wins; unknown budget or fault returns `base`; otherwise `ceil(base * frac / high)` below `high`, clamped to `[max(1, min(floor, base)), base]`; non-increasing as `frac` falls; an unusable `base` returns 1 |
| `resolve_budget`, `user_total`, `advise` | where the numbers came from, named (`arg`, `header`, `env`, `total_minus_spent`) |
| `InFlight` | per-session in-flight table, thread-safe, bounded (512 sessions, 64 entries each, 900 s staleness) |
| `pre_forward`, `post_usage` | the observer pair, shaped like `prefetch`; never changes the body; actions `observe`, `parallel`, `would_throttle`, `skip:error` |
| `advised_concurrency(base, ...)` | `off`: the base, silent. `shadow`: the base plus an `advise` event. `on`: the advice |

`layer_mode('parallelism_throttle')` is `off | shadow | on`, default off, with `CHEAPER_LAYERS_DISABLE` and
`x-cheaper-layers-off`. **`on` changes nothing on the wire**; it differs from `shadow` only in that
`advised_concurrency` returns the advice. Events carry counts only (width, base, in-flight, fraction, where the
budget came from); a test feeds a secret and prompt text through every input and searches the events.

## 4. Overlaps settled

| Layer | Same input? | Same action? | Settlement |
|---|---|---|---|
| `quota` | its headroom is a `(remaining, total)` | no: `decide` returns none, downgrade, delay or abort; this returns a width | Quota owns the headroom, this owns the width. It accepts the numbers as arguments and builds no tracker. |
| `allocate` | its remaining session budget is the same pair | no: a per-turn token ceiling, handed to other layers | Same. If it lands a tracker, its numbers feed `throttle`. This module keeps no token ledger, only a count of calls in flight. |
| `multi_probe` (and `race`) | the same budget | they **add** parallel calls | A probe is the first thing to drop at low budget. A controller that fires probes should size them with `advised_concurrency` and treat a width of 1 as "no probe". No code here. |
| `depth_limit` | the same budget | it limits depth (serial tool chains), this limits width | Orthogonal axes. Both read a budget; neither writes the other's state. |
| `early_exit` | cost-based | it stops one stream | Unrelated to width. Both may read the same budget. |
| `decompose.CONCURRENCY` | the base | the only real controller | `DEFAULT_BASE` equals it, pinned by a test. The patch reads the advice there. |

## 5. Limits, stated up front

- **The ceiling is not measured.** The event store row has `ts`, `sess` and `sub` but no start, end or duration
  (`cli/src/peek/emit.js`, read), so "how often are two calls in flight" cannot be computed from it. The
  observer's counters (`parallelism_throttle.observe|parallel|would_throttle`) are the instrument, once wired and
  set to `shadow`. If `parallel` is rare the layer stays off; that is an acceptable result.
- **`HIGH_WATER = 0.5` and `DEFAULT_BASE = 4` are judgments**, not measurements. Both are arguments.
- **No saving is claimed.** Advice that no controller reads saves nothing, and the one controller is unwired.
- **Latency** of the layer's own work is measured in the tests (section 7). The caller's budget read is the
  caller's cost and is not measured.
- **Per-session scope needs `x-session-id`.** Until a client sends it, the observer is gateway-wide.

## 6. Wiring (not applied)

`docs/infra-savings/2026-12-21-parallelism-throttle-seam-for-the-decide-path-owner.md` and
`-seam.patch`: one stage in `more_layers.apply_more` (the observer, with `post_usage` at the top of
`on_complete`, before its early returns) and one line in `decompose.run_decomposition`, plus the seam test.
Registration (`layer_kit.LAYERS`, a `features.py` row with `wired=False`, four pinned tests made
registry-derived) is the last commit of this PR.

## 7. What was run (heavy-run `--local`, Python 3.11, 2026-12-21)

| Check | Result |
|---|---|
| The two new test files | **177 passed**, 0 failed. The first run had one wrong expectation of mine (base 8 at 10% remaining advises 2, since 8 * 0.1 / 0.5 = 1.6 rounds up; I had written 1). The module was right; the test was fixed. |
| Mutation check on the module | **27 of 27 mutants caught**, each by a named test: floor ignored, floor above base, ceil to floor, rounding removed, override ignored, unknown budget throttles, high-water mark 1.0, non-monotone, unusable base returns 0, bool read as a number, fault raises, remaining argument ignored, `leave` a no-op, no stale purge, both tables unbounded, a `sleep` in the observer, body copied, event marked applied, shadow applies the advice, off-by-one at the throttle boundary, provider gate removed, off gate removed, headers leaked into an event, `post_usage` and `advised_concurrency` raising, unknown budget read as empty. Restored source sha256 equal. |
| Latency | the observer's `pre_forward` plus `post_usage`, on a full table (512 sessions of 64 entries) with a 2 MB body: the test asserts p95 per call under 5 ms and under the 200 ms budget. The figure itself is not recorded; the call never reads the body. |
| Registry blast radius | 20 files (every importer of `layer_kit`, `features`, `more_layers` or `decompose`, found by grep, plus the two new files), with `CHEAPER_FEATURES_FILE` pointed at a missing path: **960 passed, 17 failed** |
| The 17 | all in `test_max_tokens_adapt.py` (16 `test_layer_mode_agrees_with_layer_kit_for_every_switch_combination[budget-...]` and `test_the_cap_is_fixed_when_the_request_is_planned_and_the_turn_is_learned_afterwards`). **Control:** a detached checkout of `3ef873e` (the base this branch merged; `parallelism_throttle.py` absent and the name absent from `layer_kit.py`, both read back) gives **17 failed, 418 passed over 435 tests**; this branch gives the same 17 failed and 418 passed over 435, with identical failure names and nothing only in either. They are not caused by this change. Their cause is not isolated here. |
| Patch applied to a clean copy of this branch | 12 files, **365 passed**; 3 of 3 seam mutants turn the seam test red (`post_usage` below the early return, the observer stage skipped, `decompose` ignoring the advice); the patch then reverts and both source files and the removed test file match byte for byte |

**Not run:** the whole gateway suite (blast-radius rule), the JS tests, CI, Playwright, a real gateway with
real traffic, any real provider. The lock-step phases `reviewer`, `reviewer-qa`, UAT and `auditor` were not
run as separate phases; the board's Process-deviations table says so. Pytest queued 10 to 12 minutes per
heavy-run call behind other sessions, so the checks above ran as three chained calls.

## 8. Open for the owner

1. **Decide-path owner:** apply or refuse the patch (cover note). Nothing in this PR depends on it.
2. **Per-session scope needs a client that sends `x-session-id`.** Until then the observer is gateway-wide.
3. **Measure before building more.** Run the gateway with `CHEAPER_LAYER_PARALLELISM_THROTTLE=shadow` once the
   patch is applied and read `parallelism_throttle.observe|parallel|would_throttle` from `GET /api/v1/layers`.
   If `parallel` is rare, this layer has no ceiling worth a controller and stays off. A proposed follow-up, not
   started: size the `parallel` share against the ledger's `sub` (subagent) rows once a start or duration field exists.
4. **If `quota` or `allocate` lands a tracker,** pass its `(remaining, total)` to `throttle`; no change here.
