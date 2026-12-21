# Layer 6, cost-based early exit (`early_exit`): feasibility and a shadow-only library

Date: 2026-12-21. Branch `wt/layers-c-early-exit`, merged with `origin/dev` at `9d6554a`. Spec:
[`2026-12-21-layers-c-spec.md`](2026-12-21-layers-c-spec.md) section 6; survey:
[`2026-12-21-layers-c-survey.md`](2026-12-21-layers-c-survey.md) section 5, item 6. Phase two: this ends at a
feasibility doc and a shadow-only library. **Nothing is wired, no body is ever changed, no handler is touched.**

Labels: **observed** = read in this repo or measured by a script named here. **inferred** = follows from
observed facts, no control run. **unverified** = not checked.

## 1. Bottom line

@@BOTTOM_LINE@@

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

A round is **low-value** when its novel tokens are under `max(100, 0.002 x cost)` and the open count did not
fall. Both numbers are starting values, not measured optima, exactly like the sentinel's 200 and 0.25.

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

@@MEASUREMENT@@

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
- **CI.** Gateway pytest ran through `heavy-run --local`; the result is in section 7's proof table below. CI on
  `dev` has been red on unrelated tests (the board's known debt), so a red CI run says nothing about this change
  until the failing test names are compared.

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
/Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py --local --reason early-exit-proof -- /Library/Frameworks/Python.framework/Versions/3.11/bin/python3 -m pytest -q -p no:cacheprovider -rfs cli/assets/gateway/tests/test_early_exit.py cli/assets/gateway/tests/test_early_exit_analysis.py cli/assets/gateway/tests/test_layer_kit.py cli/assets/gateway/tests/test_features.py cli/assets/gateway/tests/test_features_api.py cli/assets/gateway/tests/test_layers_endpoint.py
```

```bash
python3 scripts/early_exit_analysis.py --since 2026-08-01 --summary
python3 scripts/early_exit_mutants.py
```

The blast radius is the importers of `layer_kit`, `features` and `more_layers` (computed by grep): the 22 test
files listed in section 7's proof record. The two scripts need only the standard library plus pytest for the second.

## 14. Lock-step record (sprint-reporter)

| Phase | State | Evidence or reason |
|---|---|---|
| issue-reporter, backlog-groomer, sprint-planner | done | the spec, the survey, and this doc's sections 1 to 5 |
| dev-implementer | done | the library, the analyzer, the shadow row |
| reviewer | **partial** | one advisor read of the transcript before the build; no independent reviewer of the finished diff |
| qa-runner | see section 7 | the proof record |
| reviewer-qa | **not run** | no independent read of the test selection |
| uat-releaser | N/A | nothing is deployed or user-visible; the layer is off, unwired and has no reader |
| auditor | partial | documentation lane only: each claim names its source |
| sprint-reporter | this table | |

The plan sub-agents (requirements, teams) and the team MANIFESTO reads were **not run**: the change is a
shadow-only library, a read-only script and a doc, with no handler, routing, billing or customer surface. Each is
N/A, not done.
