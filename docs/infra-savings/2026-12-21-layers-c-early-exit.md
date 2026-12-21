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
| `validate`, `race`, `multi_probe` | **Nothing landed** (no file of those names under `origin/dev`; the `race` and `multi-probe` worktrees hold no commit and no change; no `validate` worktree was found under either worktree root). | They act inside one request or replace the upstream call (a judge, two models, first-success cancel). `multi_probe`'s first-success cancel and this layer's two-in-a-row exit are different decisions on different objects: one request versus a run of requests. |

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
