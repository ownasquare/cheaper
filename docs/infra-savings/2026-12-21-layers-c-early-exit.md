# Layer 6, cost-based early exit (`early_exit`): feasibility and a shadow-only library

Date: 2026-12-21. Branch `wt/layers-c-early-exit`, merged with `origin/dev` at `9d6554a`. Spec:
[`2026-12-21-layers-c-spec.md`](2026-12-21-layers-c-spec.md) section 6; survey:
[`2026-12-21-layers-c-survey.md`](2026-12-21-layers-c-survey.md) section 5, item 6. Phase two: this ends at a
feasibility doc and a shadow-only library. **Nothing is wired, no body is ever changed, no handler is touched.**

Labels: **observed** = read in this repo or measured by a script named here. **inferred** = follows from
observed facts, no control run. **unverified** = not checked.

## 1. Bottom line

**Not possible as specified; buildable only as advice, and the advice has no reader. The layer ships as a shadow-only
library, off and unwired, with no handler seam.**

| Question | Answer |
|---|---|
| Can the gateway "exit the loop and return the best result so far"? | **No.** The loop is the client's, and a returned result would be a model answer nobody gave. The only product is advice (section 2). |
| Who reads the advice? | **Nothing today.** The one channel that could end a loop is a harness-side hook, which is unverified; the only reader that exists is the model, through a body change this lane forbids (section 3). |
| Does it fold into `depth_limit` or the sentinel? | **Into `depth_limit`, for the signals** (the same loop reads, a different decision rule); **not into the sentinel**, which skips every stream with a `tool_use` and so never sees this traffic (section 4). If both land, one shared extractor. |
| What did real traffic say? | On 137,749 Claude Code calls the size proxy marks 18.9% of main-thread steps low (`net` under 100). After two low steps the next is low 42% of the time (base 19%). A 3,000-token step follows the would-exit point within three steps in 6% of cases and later in the run in 26%. The 18% to 41% "ceiling" depends on how long a loop is assumed to last and is not a saving (section 6). |
| What was built? | `early_exit.py`, 52 library and analyzer tests, a 35-mutant check, the analyzer, one `Feature` row (`wired=False`) and the `LAYERS` name (section 7). |
| Correction to the brief | `layer_events` has `dollars_avoided`, valued on write from `tokens_avoided`; a shadow row books `tokens_avoided=0` (section 7). |
| Next | Nothing to wire. Revisit when advice has a reader and a shadow run on a seam shows the signals are real (section 11). |

## 2. What the spec asks, and the premise it cannot meet (observed)

Spec 6.2: track each step's marginal value (novelty of tool results, reduction in open items, progress
signals) against its token cost; after two consecutive steps whose expected value is under their cost, "the loop
is exited early and the current best result is returned".

- **The exit is the client's.** The loop and the tool execution run in the harness. `messages()` receives one
  request: the history so far, ending in the results of the tools the client just ran
  (`cli/assets/gateway/app/more_layers.py` docstring; the survey, section 5 item 6). By the time request N
  arrives, the tools of step N-1 have already run and been billed.
- **Returning a result is out.** "Return the best result so far" from the gateway would be a response the model
  never wrote. That is a fabricated model answer, and this layer does not do it in any mode.
- **So the only thing the gateway can produce is advice**: "the last two steps were low value for their cost; a
  client could stop here". Everything below is about that advice: how to compute it without a model, who could
  read it, and how much it could be worth.

## 3. What advice the gateway can give, and who reads it (observed, then inferred)

| Channel | Does anything read it today? | Verdict |
|---|---|---|
| A `layer_events` row (`terminate_shadow` precedent) and `/api/v1/layers` counters | Only a human or the dashboard's own reader. Nothing acts on it. | **v1.** This is how the layer measures itself. |
| A response header (for example `x-cheaper-advise-stop`) | No harness reads it (**inferred**: nothing in `cli/src/harnesses.js` or the plugin does; a client would have to be written to). | Needs a handler edit in `_forward`: board hard rule 1. Not built. |
| A harness-side hook that polls the gateway | The shipped plugin has `SessionStart`, `UserPromptSubmit` and `Stop` hooks (`cli/assets/plugin/hooks/hooks.json`), all about the tagline and routing policy. None reads advice. Whether a harness lets a hook end a loop is **unverified**: the harness docs were not read here. | The only channel that could end a loop. Phase three, and the harness vendor's protocol decides. |
| A hint appended to the last user turn ("consider wrapping up") | The model reads it. | **Out.** That changes the body, which this lane forbids, and it asks the model to change its output. It is `depth_limit` and `budget` territory, and a nudge is not an exit. |
| A synthetic final answer | The user would read it. | **Out.** Fabricates a model response. |

The model is the only reader that exists today, and the only channel it reads is a body change. That is why
the layer stays advisory and measurement-only.

## 4. Boundaries with the other layers

| Layer | State on `origin/dev` | The boundary |
|---|---|---|
| `ShadowSentinel` (`layers.py` 283 to 451; [layer3 doc](2026-12-21-layer3-shadow-sentinel.md)) | Landed, observe-only, off by default. | It watches **one streamed answer** for a closing code fence plus a stable tail, and it **skips any stream containing a `tool_use` block** (`note_unsafe_block`). Agent loops are full of those, so the sentinel never sees this layer's traffic. `early_exit` decides **between requests of one loop** and reads the results the client sent back, not the stream. They share no state and no signal. |
| `depth_limit` (batch C, in flight) | Not landed. Its draft was read in its worktree and **nothing was copied**. | Both read the same loop signals (trailing tool rounds, result novelty, completion phrases, open items). `depth_limit` turns them into a ceiling on depth; this applies a two-in-a-row rule against the step's cost and keeps count of what followed. The duplicate extraction is real: if both land, the extractor should become one shared module, and that is the dispatcher's call. |
| `midstream_cap` (in flight) | Not landed (observer, unmerged). | Works inside one stream. No overlap with a decision between requests. |
| `validate`, `race`, `multi_probe` | **Nothing landed** (no file of those names under `origin/dev`, checked at `40f2550`). `multi_probe` is a branch with 10 commits (`claude/layer-multi-probe-971588`): a pure library, a cost model and a **no-go for wiring** (a probe never avoids a token, so it books `tokens_avoided=0`). `race` has an uncommitted cost model only. No `validate` worktree was found under either worktree root. | They act inside one request or replace the upstream call (a judge, two models, first-success cancel). `multi_probe`'s first-success cancel and this layer's two-in-a-row exit are different decisions on different objects: one request versus a run of requests. Nothing was imported from any of them. |

Re-checked against `origin/dev` before the PR; see section 10 for the date and result.

## 5. Marginal value and cost, without a model

**A step** is one request of the loop: the model's response and the tools the client then runs. Request R(k+1)
carries the results of step k, so the value of step k is visible in the body of R(k+1) and its cost in the
usage the provider reports for R(k). The library therefore judges each round when the next request arrives and
matches it to a cost by request depth.

**Value** (all computed from the request body; only counts, sizes and 8-byte digests are kept):

1. **Novelty by digest.** The estimated tokens (characters / 4) of the round's results whose `blake2b` digest has
   not appeared earlier in the same turn. A result the loop already saw brings nothing, however long it is.
2. **Open items.** The count of non-completed items in the latest `TodoWrite` call. A fall is progress, even
   when the result text is short.
3. **Completion phrase.** "All tests pass", "is now complete", "nothing left to do" in the assistant's words
   makes a round **low**, unless an item is still open or a result was an error. It is a confirmation, not
   progress. **The phrase list is three patterns of mine, not validated.**

A round is judged **only when every tool in it is read-only** (`Read`, `Grep`, `Glob`, `LS`, `NotebookRead`,
`WebFetch`, `WebSearch`, `TodoWrite`). Such a round is **low-value** when its novel tokens are under
`max(100, 0.002 x cost)` and the open count did not fall. Both numbers are starting values, not measured optima,
exactly like the sentinel's 200 and 0.25.

**Why the read-only gate.** A successful `Edit`, `Write` or `Bash` returns one short line ("ok", "File updated") and
may be exactly the productive step. The first version of this library, without the gate, would have advised exit
after two successful edits; review caught it, and a test (`test_a_run_of_successful_writes_is_never_advised`) and a
mutant now guard it. The cost: the layer says nothing about loops that mostly write.

**Cost** is input-equivalent tokens of the step's request from **provider-reported usage only**
(`on_complete(usage)` in `more_layers.py` already passes `usage_source`, `status`, `input_tokens`,
`output_tokens`, `cache_read`, `cache_create_5m`, `cache_create_1h`): input + 0.1 x read + 1.25 x write(5m) + 2 x
write(1h) + 5 x output. These ratios are list-price defaults and **are not read from the catalog** (the survey
notes `claude-fable-5-1` reads at 0.025); an estimate (`usage_source != "body"`) is never turned into a cost.

**The exchange rate between novelty and cost does not exist.** Novelty is a count of new tokens and cost is
money, and nothing here can say what a new token is worth. The two-in-a-row rule against a floor and a small
cost-scaled ratio is a stand-in, and the real-traffic numbers in section 6 are the only evidence about whether
it separates anything.

**Advise** when two consecutive rounds are low. The estimated avoided figure at that moment is the mean cost of
the turn's known steps (`mean_step_cost_input_equiv`), or **unknown** when no usage was reported. After the
advice, `post_usage` adds up what the loop actually spent from the advising request on, and a `loop_end` record
carries that observed figure (`observed_cost_after_advice`): an upper bound, because it assumes every later step
was worthless.

## 6. Real-traffic measurement

**Source (observed).** `python3 scripts/early_exit_analysis.py --since 2026-08-01` over `~/.cheaper/events`, run through
`heavy-run --local` on 2026-12-21: 645,014 log lines folded to 180,903 rows; population **137,749 Claude Code calls**
with provider-reported usage and a 2xx status, all priced (43,148 Codex rows excluded: estimated usage). Dollars are
the catalog's **list price**, (amount omitted, the repo is public) over the population, not what was billed. The output holds counts and dollars
only; no session id, path or text (tested).

**What the store can and cannot say.** It holds tokens and times, no content. A "step" is a call. `growth` is a call's
prompt size minus the previous call's in the same stream; `net` is growth minus the previous call's output tokens,
floored at 0, which is the closest thing to the size of the tool result. A **run** is calls of one stream at most
`gap` seconds apart, ending at a prompt that shrank. A step is **low** when its value is under the floor. Digest
novelty, open items and completion phrases are **not measurable here**.

**Main thread, gap 60 s** (68,792 steps in 5,374 runs, median run 6 steps; 5,068 runs ended by the gap and 42 by a
shrinking prompt, so the stream is clean). Step size: `growth` p10 429, p50 1,157, p90 3,131 tokens; `net` p10 66, p50
262, p90 1,536.

| signal, floor | low steps | P(low) after one low | after two lows | would-exit points | big step within 3 / anywhere later | ceiling, share of all spend |
|---|---|---|---|---|---|---|
| growth, 100 | 0.13% | 0.12 | 0.22 | 6 | 20% / 80% | 0.05% |
| growth, 300 | 4.1% | 0.21 | 0.39 | 228 | 12% / 55% | 4.5% |
| growth, 1,000 | 42% | 0.55 | 0.60 | 2,362 | 17% / 48% | 32% |
| **net, 100** | **18.9%** | **0.32** | **0.42** | **1,220** | **6% / 26%** | **18.0%** |
| net, 300 | 54% | 0.64 | 0.68 | 2,947 | 7% / 24% | 37.8% |
| net, 1,000 | 84% | 0.88 | 0.90 | 3,660 | 9% / 26% | 45.6% |

"Big step" is one that added 3,000 tokens or more. The floors were fixed before the run (100, 300, 1,000, 3,000); the
bold row is the closest to the library's default of 100 estimated tokens of result. Sweep of the gap for that row:
18.0% of spend at 60 s, **31.0% at 300 s, 40.9% at 1,800 s** (1,220, 853 and 569 would-exit points).

**What it shows (observed, then inferred).**

1. **The library's default floor is almost never reached by whole-prompt growth** (0.13% of steps): the median main-thread
   step adds 1,157 tokens of context. By the closer size proxy (`net`, about a tool result) 18.9% of steps are under 100.
2. **Two low steps in a row predict the next one only weakly.** At `net`/100 the base rate is 0.19; after one low step it is
   0.32 and after two it is 0.42. So the rule carries information (about 2.2 times the base rate), and still **58% of the
   steps after two low ones are not low**.
3. **A stop at those points would have cut off a large result about a quarter of the time.** A 3,000-token step follows the
   would-exit point within three steps in 6% of cases and somewhere later in the run in 26% (`net`/100). That is a size
   proxy for regret: a big result is not necessarily a useful one, and a small one may be (a one-line "tests pass").
4. **The ceiling is not a saving.** 18.0% of all spend at a 60 s gap, 31.0% at 300 s and 40.9% at 1,800 s is the cost of
   every step after the first would-exit point of a run, and it moves with how long a run is assumed to last, so it
   measures that assumption. It also assumes the 58% of later steps that were not low were worthless. Any real saving is
   some unmeasured fraction of it, and only for a client that honours advice, which none does (section 3).
5. **The sub-agent stream cannot be used.** 24,666 of its 68,957 steps start a new run at the 60 s gap (24,905 at 1,800 s)
   because the prompt shrank (several
   sub-agents of one session pooled), median run 2 steps. Its numbers are in the JSON and support no conclusion.
6. **The size proxy cannot tell a write from a read.** The 18.9% includes successful edits and shell commands, which the
   library never judges (read-only gate), so it over-states the set the library would act on; by how much is unmeasured
   because the store holds no tool names. A completion phrase can also make a read-only round low even when its result
   is large ("X is fixed" narration mid-loop); that rate is unmeasured too.
7. **Persistence may be a mix across runs, not a decline within one.** Runs that are mostly low would raise P(low | low)
   on their own. The analyzer does not report low-share by step position, so the two readings are not separated.
8. **Not measured at all:** digest novelty (a loop reading the same file again), open items, completion phrases, task
   class, and where a loop really ends. The size proxy is the weakest of the library's signals.

**Reading.** The size signal alone neither supports nor kills the layer: it finds a real, clustered tail of low steps and
cannot say that tail is worthless. The deciding evidence (digest repeats and completion phrases) needs the library to run
on a seam, which section 11 argues against until advice has a reader.

## 7. What was built, and what it affects

| File | What |
|---|---|
| `cli/assets/gateway/app/early_exit.py` | The library: `EarlyExit.pre_forward` (read a body, judge new rounds, record one `LayerEvent`), `post_usage` (book the provider-reported cost of the request), `finish`, `step_cost`, `shadow_row`. Bounded in-memory state per session; counts, sizes and 8-byte digests only. |
| `cli/assets/gateway/tests/test_early_exit.py` | The spec's test (a diminishing-returns loop advises, a productive one continues), one low step is not enough, the full-completion marker, critical classes, the other signals, the measurement after the advice, the body never changes, kill switches, bounds, determinism, faults, no text kept, and a shadow row that cannot be priced. |
| `scripts/early_exit_analysis.py`, `cli/assets/gateway/tests/test_early_exit_analysis.py` | The read-only ceiling over the local event store (section 6) with known-answer tests. |
| `scripts/early_exit_mutants.py` | The mutation check. |
| `cli/assets/gateway/app/layer_kit.py`, `features.py` | The name `early_exit` in `LAYERS` (one per line) and one `Feature` row, `wired=False`, `proof=` saying what is not measured. |
| `tests/test_layer_kit.py`, `test_features.py`, `test_layers_endpoint.py` | Four assertions that pinned the old six-name tuple, the unwired set and the endpoint's mode count now follow `LAYERS`. |

**Not touched:** `app.py`, `_forward`, `more_layers.apply_more` (this is not a body stage: it never transforms a
request), `router.py`, `fingerprints_*`, effort code, the tagline and the dashboard.

**What adding the name changes.** `GET /api/v1/layers` lists `modes` for every name in `LAYERS`, so it now shows
`early_exit: off`. `layer_mode("early_exit")` reads `CHEAPER_LAYER_EARLY_EXIT`, `CHEAPER_LAYERS_DISABLE` and the
`x-cheaper-layers-off` header like every other layer. Because `wired=False`, the features endpoint refuses a
write for it (`not_wired`): a switch for a layer nothing calls does nothing.

**The marker.** `x-cheaper-full-completion: 1` marks a request whose loop must run to its end; it is skipped
and no state is kept. No existing marker means that: `x-cheaper-atomic` (`decompose.py`) means "do not split",
which is a different promise, and `x-cheaper-literal` does not exist on `origin/dev`. The header is read from the
caller's request headers; `_fwd_headers` strips every `x-cheaper-*` before the upstream call.

**Dollars.** The brief said no dollar column exists. It does: `layer_events.dollars_avoided`
(`metrics.py:583`), and `record_layer_event` (`metrics.py:744` to `812`) values it **on write** from `model`,
`tokens_avoided` and `token_class`, NULL when the model is not in the catalog. That is exactly why a shadow
layer must never pass a positive `tokens_avoided`: it would be priced as a saving. `early_exit.shadow_row`
returns the arguments with `tokens_avoided=0` and the estimate in `detail`; a reader that wants dollars values
`est_tokens_avoided` at the model's input rate itself and calls it an estimate. A test writes such a row through
the real `Metrics` and reads `dollars_avoided` back as NULL.

### Proof record (2026-12-21; `heavy-run --local`, Python 3.11, `CHEAPER_FEATURES_FILE` pointing at a missing file)

- **Selection (computed by grep, not recalled):** the test files that import `layer_kit`, `features` or `more_layers`
  or name `api/v1/layers`, `api/v1/features`, `FEATURES` or `LAYERS`: 33 files at branch head `1e0b43e`. An earlier run
  at a previous head (22 files) agreed.
- **Branch:** 18 failed, 1,805 passed. **Control:** a detached worktree at `e4a5a32` (the `origin/dev` commit the branch
  merged; no `early_exit` in `layer_kit.py`), the same files that exist there: 18 failed, 1,765 passed.
- **The 18 failing ids are identical by name** (`comm` of the two sorted lists is empty both ways). They are 16 cases of
  `test_layer_mode_agrees_with_layer_kit_for_every_switch_combination` and
  `test_the_cap_is_fixed_when_the_request_is_planned_and_the_turn_is_learned_afterwards` (both in
  `test_max_tokens_adapt.py`, which is **byte-identical** in the two trees together with `max_tokens_adapt.py`), and
  `test_the_listing_shape_and_defaults`. The cause is not isolated here; the point is that they fail without this change.
- **CI at the same head (`1e0b43e`):** "Gateway pytest suite" **ran** (it was not skipped) over the whole gateway suite:
  18 failed, 3,936 passed, 2 xfailed, and its 18 failing ids are the **same 18 names** (compared by `comm`). `CI (Windows)`
  passed. The Linux job's Playwright step is `skipped` because the pytest step failed before it, so CI holds no
  browser evidence either way.
- **CI at the next head (`57a3fd5`, docs and a docstring only):** the gateway pytest step ran again: 17 failed, 4,397
  passed, 2 xfailed. All 17 failing names are in the control's 18. The 18th, `test_the_listing_shape_and_defaults`,
  failed at `1e0b43e` and passed at `57a3fd5` with no code change between them, so it is **flaky or
  environment-dependent** (cause unverified). CI totals differ between the two runs (3,954 and 4,414 tests) probably because
  a pull-request run builds the PR merged with the **current** `dev` (standard GitHub behaviour; the workflow file was
  not read here), which other lanes keep moving; the local control is
  pinned to one commit and is the cleaner comparison.
- **Tests run (reconciled by id).** A collect-only job listed the test ids on both sides: 1,823 on the branch and 1,783 at the
  control. **None is only in the control**; 40 are only in the branch: 36 from `test_early_exit.py` and 4 cases of
  `test_layer_kit.py` that run once more because `LAYERS` has one more name. My earlier expectation of 52 was wrong:
  `test_early_exit_analysis.py` (16 tests) imports none of the modules the selection grep names, so it is **not in that
  selected set**. It ran in the first job's explicit list and in the mutation control (52 tests with the library file), and
  the CI whole-suite run includes it.
- **Mutants (`scripts/early_exit_mutants.py`):** control passes (52 tests); **35 of 35 caught**; the predicted test was among
  the failures for 34 (one prediction was stale and has been corrected). On the **first** run 33 of 34 were caught: the
  survivor changed the "two lows before" count and exposed a fixture that could not tell it from the real rule; the test
  that now guards it is `test_two_lows_before_means_both_of_the_two_steps_before`.
- **Not covered:** the JavaScript suites, a real provider stream, real harness bodies (no `tool_use` shape or `TodoWrite`
  shape was checked against one), latency on a large body, and the hosted surfaces (there are none).

## 8. The survey's premise check for layer 6 (result)

| Premise (survey section 5, item 6) | Result |
|---|---|
| "Exit the loop and return the best result so far" is the client's decision, not the gateway's. | **Confirmed** (section 2). The gateway sees one request and the history; the tools of the previous step have run. |
| Returning a synthetic final answer fabricates a model response. | **Confirmed, and excluded** in every mode. The body is returned as the caller's own object (tested by identity and equality, in `shadow` and `on`). |
| v1 is a pure decision library plus shadow ("would have advised stopping at step N"). | **Built**, with a measurement of what followed the advice (`loop_end`). |
| Reads the same novelty signal the shipped sentinel reads. | **Not true as stated.** The sentinel reads a stream's closing fence and the novelty of its last 200 characters, and **skips any stream with a `tool_use`**. The loop signal is a different one: novelty of the tool results the client sends back, by digest. They do not share an input. |
| Define the boundary with `ShadowSentinel`. | Section 4. |
| Phase two. | Honoured: a feasibility doc and a shadow-only library; nothing is wired. |

## 9. Not measured, not verified

- **Whether any of the three value signals predicts that more steps are worthless.** The store has no content, so
  digest novelty, open items and completion phrases cannot be measured on the 2026 traffic. The library is the
  instrument that would measure them, and only once a seam calls it. Until then the size proxy in section 6 is the
  only real evidence, and it is weak.
- **The completion-phrase patterns** (three, written for this layer) and the **`TodoWrite` shape** (`input.todos[]`
  with a `status`) are unverified against real harness bodies.
- **The cost weights** (0.1, 1.25, 2, 5) are list-price defaults, not read from the catalog per model.
- **The two starting values** (floor 100 estimated tokens, ratio 0.002) are not calibrated.
- **Per-request latency** is recorded (`LATENCY_MS`, `latency_p95()`) and tested to be far under 200 ms on small
  bodies. It was **not measured on a real 300k-token body**. The scan reads only the rounds added since the last
  request, but it walks the tail of the message list to find the human turn on every request.
- **Whether sub-agents send their own `x-session-id`** is unread, so a sub-agent's loop and its parent's may share
  one turn state (the turn key includes the human message, which differs, so they should not collide; unverified).
- **Whether a harness will honour advice at all** (section 3).
- **CI.** Gateway pytest ran through `heavy-run --local`; the result is in the proof record in section 7. CI on
  `dev` has been red on unrelated tests (the board's known debt), so a red CI run says nothing about this change
  until the failing test names are compared.

## 10. Re-check against `origin/dev` and the board (2026-12-21)

- **Files.** At `origin/dev` `4a7d033` (537 files in the tree) no path has a base name containing `validate`, `race`,
  `multi_probe`, `multi-probe`, `depth_limit`, `depth-limit`, `midstream`, `early_exit` or `early-exit`
  (`git ls-tree -r --name-only | grep -iE`), and none contains `validate` or `/race`. Positive controls with the same
  command: `layer_kit` matches 1, `hoist` matches 1. That is a search of names, not of contents.
- **Board.** The board names `multi_probe` (an open PR, no-go for wiring) and the batch dispatchers. It has no row that
  names `validate` or `race` as a layer.
- **Worktrees (read-only, nothing copied):** `depth-limit` holds a staged, uncommitted `depth_limit.py` and
  `scripts/depth_analysis.py`; `midstream-cap` has commits and is unmerged; `multi-probe` has 10 commits; `race` has an
  uncommitted cost model.
- **Nothing landed that this layer could reuse.** If `depth_limit` lands first, its loop-signal extractor should replace
  the duplicate here (section 4).
- **CI** at head `1e0b43e`: see the proof record in section 7. The gateway pytest step ran; its 18 failures are the same
  18 names as the control's.

## 11. The handler seam: not delivered, and why

The brief allowed a `git apply` patch for the decide-path owner if a seam was justified. **It is not.** A seam
would call `early_exit.pre_forward` in `messages()` and `post_usage` from the same `on_complete` that `apply_more`
returns. It would produce only counters and rows nobody reads, on a signal that section 6 shows is weak, with no
reader for the advice. That is a hot-path edit for no measurable gain. Revisit when (a) a reader for advice
exists (a harness hook that may end a loop) and (b) a shadow run through a seam shows that the
signals are real.

If it is ever wanted, the call is one line each side and needs no change to the library:

- before the upstream call: `_, exit_ctx = early_exit.pre_forward(body, headers=request.headers, session=session, sink=sink)`
- in the completion callback: `early_exit.post_usage(exit_ctx, usage)`

## 12. Pillars (App Development Mandate, backend)

- **Speed:** a small per-request scan, no network, no disk. Recorded in `LATENCY_MS`; not measured on a real body (section 9).
- **Reliability:** never raises (tested with a body that raises on every read and a sink that raises); a fault leaves the caller's body untouched and is counted; bounded state.
- **Consistency:** digests are `blake2b`, so the same input gives the same answer in any process (tested against a constant); one `LayerEvent` per request.
- **Redundancy:** N/A. No write path; state is rebuilt from the next request's own body, so losing it costs only the cost history.

## 13. Reproduce

Gateway pytest needs the Python 3.11 that has pytest and runs through `heavy-run --local` (the remote hosts have no
pytest). `CHEAPER_FEATURES_FILE` points at a path that does not exist, because `test_layers_endpoint.py` otherwise
reads the real `~/.cheaper/features.json`.

```bash
export HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run
export CHEAPER_FEATURES_FILE=/nonexistent/none.json
/Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py --local --reason early-exit-proof -- /Library/Frameworks/Python.framework/Versions/3.11/bin/python3 -m pytest -q -p no:cacheprovider -rfs $(grep -lE "import layer_kit|from layer_kit|import features|from features|layer_kit as|features as|import more_layers|from more_layers|more_layers as|api/v1/layers|api/v1/features|FEATURES|LAYERS" cli/assets/gateway/tests/*.py | sort -u)
```

```bash
python3 scripts/early_exit_analysis.py --since 2026-08-01 --summary
python3 scripts/early_exit_mutants.py
```

The blast radius is computed by the grep in the command above (33 files at head `1e0b43e`). The two scripts need only the standard library plus pytest for the second.

## 14. Lock-step record (sprint-reporter)

| Phase | State | Evidence or reason |
|---|---|---|
| issue-reporter, backlog-groomer, sprint-planner | done | the spec, the survey, and this doc's sections 1 to 5 |
| dev-implementer | done | the library, the analyzer, the shadow row |
| reviewer | **partial** | two advisor reads of the transcript (before the build and before the proof rerun; the second found the write-round flaw in section 5); no independent reviewer of the finished diff |
| qa-runner | see section 7 | the proof record |
| reviewer-qa | **not run** | no independent read of the test selection |
| uat-releaser | N/A | nothing is deployed or user-visible; the layer is off, unwired and has no reader |
| auditor | partial | documentation lane only: each claim names its source |
| sprint-reporter | this table | |

The plan sub-agents (requirements, teams) and the team MANIFESTO reads were **not run**: the change is a
shadow-only library, a read-only script and a doc, with no handler, routing, billing or customer surface. Each is
N/A, not done.
