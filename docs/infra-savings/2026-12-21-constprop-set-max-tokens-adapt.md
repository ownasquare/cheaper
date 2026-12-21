# Layer 2 of the constant-propagation set: adaptive max_tokens (`max_tokens_adapt`)

Date: 2026-12-20 (Pacific). Branch `claude/cp-max-tokens-706b6e`, from `origin/dev`. Spec: section 2 of
`docs/infra-savings/2026-12-21-constprop-set-spec.md`; survey rules: `-constprop-set-survey.md` sections 3, 4 and 6.
**observed** = I read it or ran it in this session. **inferred** = follows from observed facts, no control run.
**unverified** = not checked. A grep that matched nothing is written "my grep did not match".

## 1. Verdict

1. **The premise is overturned, and the reason is arithmetic, not only the provider's advice.** A finished turn stops
   by itself and is billed for the tokens it generated, not for the cap. A cap therefore saves exactly the tail it cuts
   off, token for token, and a cut-off tail is a truncated answer. The saving and the harm are the same tokens. A p90 cap
   truncates about one turn in ten by construction (section 3).
2. **Nothing writes `max_tokens`.** What ships is a pure rolling-percentile estimator, a shadow tally of the harm, kill
   switches, and `scripts/max_tokens_output_shape.py` to measure the same thing on the recorded store. `on` behaves as
   `shadow`. `pre_forward` returns the caller's own body object in every mode, and no code path adds, lowers or raises a
   client's `max_tokens`.
3. **No saving is claimed anywhere, and no `layer_events` row is written.** The ledger cannot price an avoided output
   token (section 5), and in shadow nothing is avoided.
4. **One owner decision is proposed, not taken** (section 8): feed the hint target of the shipped `budget` layer from
   this estimator, as a hint and never as a cap.

## 2. Step zero: the two sources, re-read

| Source | What I read | Result |
|---|---|---|
| `output_budget.py` docstring (shipped `budget`) | It quotes the provider and sends a brevity hint instead of a cap; it never touches `max_tokens` | **observed**, as the survey says |
| Provider page "Optimizing for cost and intelligence", section "Set budgets and output caps", fetched through the platform docs tool in this session (996 lines; I read lines 506-531 and the turn-length note at line 802, and grepped the rest for every `max_tokens` line) | `max_tokens` caps one response, invisibly to the model, so lowering it does not make the model economize; the turns that needed the room are discarded and still billed; retrying a capped attempt rarely helps; you pay for tokens generated, not for the cap; thinking counts toward the cap; the provider recommends 64,000 for agentic work | **observed**: the quote in `output_budget.py` is accurate |
| Same page, the cap table | Opus 5.5: at 16,384, 25 % of attempts ended by the cap and 57.6 % of tasks solved; at 64,000, 0 % and 75.6 %. Fable 5.2: at 16,384, 85 % ended and 20.3 % solved; at 64,000, 2 % and 77.4 %. Only 1.7 % of Fable 5.2 turns passed 16,384 tokens, and that was enough to end 85 % of attempts | **observed**. It is the provider's measurement of what a tight cap does to a single-attempt agent loop |
| Board row 71 (`midstream_cap`) and `app.py` 1410-1411 | `_client.build_request("POST", url, headers=headers, content=raw)` then `send(req, stream=True)`: the upstream request is built once and sent | **observed** at `origin/dev` `0a751d3`: a request is fixed once sent |
| Every `app/*.py` for `max_tokens` (my grep) | The only write is `app.py:601`, the gateway's own Haiku classifier call (`"max_tokens": 5`). `cascade.py` and `decompose.py` read `stop_reason` on their own calls and `decompose._one_body` sets a limit on a body it builds itself | **observed** (positive control: `output_tokens` matches 11 lines in `app.py`). No gateway path rewrites a client's `max_tokens` |
| `docs/savings-tagline/2026-08-07-reasoning-aware-routing-spec.md` lines 64-92 | An earlier spec states the same rule in stronger form: "Cheaper never modifies `max_tokens`", with `max_tokens` the authorization ceiling | **observed** (a spec, not code) |

**Inferred:** the survey's expectation holds. The three independent sources (the repo's own doc, the provider's page and
board row 71) agree, and none of them was found to be wrong.

## 3. The arithmetic of a cap

For one turn the model would write `L` tokens. A cap `C` changes what is billed to `min(L, C)`.

| Case | Billed output | Against no cap |
|---|---|---|
| `L <= C` | `L` | no change; the cap did nothing |
| `L > C`, truncation accepted | `C` | saves `L - C`, and the answer is cut at `C` |
| `L > C`, the turn is run again uncapped | `C + L` | **loses `C`** |

So a saving exists only in the second row and equals the truncated tail. Counted over a population:
`saving ceiling = sum of (L - C) over cut turns`, `harm = number of cut turns`. With `C` at the p90 plus a 20 % buffer,
the tail above `C` is the 10 % of turns by the percentile, less the part the buffer absorbs. The spec's wording ("many task
classes finish well before the limit, yet the parameter still allows the model to continue") describes something the
provider does not do: a turn that is finished is not generated further.

Two more facts make the estimator unsafe to feed on its own cap:

- **Right-censoring.** Once a cap is applied, later observations stop at the cap. The p90 of censored data sits at the
  cap, the buffer lifts it, and the next round cuts again. The estimator is valid only while nothing is capped, so any
  future write needs a permanent uncapped control group (what `budget` keeps with `shadow`). **inferred**, from the
  definition; not simulated.
- **Thinking.** `max_tokens` includes thinking (`layer_kit.has_thinking`'s docstring and the provider page), so a request
  with `thinking` is never judged.

## 4. What the gateway can see

| Quantity | Visible? | Where (observed) |
|---|---|---|
| The client's `max_tokens`, `tools`, `thinking`, the last user turn | yes, on the request | `layer_kit` readers, `task_class.classify` |
| Output tokens of a finished call | yes, provider-reported | `more_layers.on_complete(usage)`: `input_tokens, output_tokens, cache_read, cache_create_5m, cache_create_1h` |
| `stop_reason` | **no** | `on_complete` carries counts only; `app.py` reads `message_delta` usage only (1323-1326); board row 69 reached the same reading independently. So "the client's own cap already cut this turn" is visible only as `output_tokens >= max_tokens` |
| A `stop_reason` counter once wired | **always `unknown`** | `post_usage` takes `stop_reason`, but `on_complete` never supplies one, so `stop_reason.*` will read `unknown` until the usage dict carries it (an `app.py` change, the decide-path owner's ground) |
| The task class of a stored call | **no** | `store.py` and `traffic_analysis.KEEP` hold tokens, `sub`, `served`, `harness`; no text, no class. Step one says the same |
| The request `max_tokens` of a stored call | **no** | not in the store |

**Task class of agent traffic (observed from the code, share unmeasured).** `task_class.classify` reads the text blocks
of the last user turn and `layer_kit.content_text` drops `tool_result` blocks, so a request whose last user turn is only a
tool result classifies as `default` with confidence 0.0. `test_tool_result_turn_is_class_default` pins that. Every turn
after the first inside an agent loop is such a request, and `plan()` also stands down for any request that carries
`tools`. **inferred:** on Claude Code traffic the share in `default` is close to all of it and the share this layer would
judge is close to none. The gateway's own ledger holds 94 rows and none with provider usage (step one, section 7), so
there is no gateway traffic to count on this machine. The shadow tally counts exactly this (`plan.has_tools`,
`plan.class_default`, `reach` in `report()`), so a gateway that has seen real traffic answers it with one call.

## 5. What is built

`cli/assets/gateway/app/max_tokens_adapt.py`, `tests/test_max_tokens_adapt.py`, `scripts/max_tokens_output_shape.py`,
`tests/test_max_tokens_output_shape.py`, and one row in `features.py` with `wired=False`.

- **`Estimator`**: per task class, the last 500 completion lengths; p90 by nearest rank; plus 20 % (integer arithmetic, no
  float drift); never below 64. A class with fewer than 30 samples, `default`, or a name that is not a task class returns
  `None` and keeps the client's own value. In memory only; nothing is written to disk. A call whose output reached the
  client's own `max_tokens` is counted (`client_cap_reached`) and not learned, because that length is a lower bound.
- **`plan` and `pre_forward`**: judge a request only when the provider is Anthropic, there are no `tools`, no `thinking`,
  the last user turn is not a tool result, and the class is one of `summarize`, `explain`, `review` (the critical classes
  `code_fix` and `code_gen` are left alone, as in `budget`). A client's own `max_tokens` at or below the would-be cap is
  recorded as `client_cap_lower` and never raised (`would_set`). The body returned is always the caller's own object.
- **`post_usage` and `report`**: a finished call is judged against the cap it would have had, then learned. Counters per
  class: `judged`, `would_cap` (the harm), `out_sum`, `capped_out_sum` (the output the harmed turns spent),
  `cut_sum` (the saving ceiling, which is the truncated content), `cap_sum` (what a redo would waste), plus
  `client_cap_reached`, `stop_reason.*`, `usage_unreported` and `plan.<reason>`. `report()` puts the harm beside the
  ceiling in one table. Counters and token counts only; no text.
- **No ledger row.** `Metrics.record_layer_event` values an avoided token as `cache_read` or, for any other
  `token_class`, at the INPUT rate (`metrics.py:787`: `kw = {"cache_read": ...} if ... else {"in_tok": ...}`). An output
  token would be priced several times too low, and in shadow nothing is avoided anyway, so the layer writes none.
- **Switches** (spec section 8): `CHEAPER_LAYER_MAX_TOKENS_ADAPT` `off|shadow|on` (default `off`, a typo is `off`),
  `CHEAPER_LAYERS_DISABLE=1`, and the header `x-cheaper-layers-off: all|max_tokens_adapt`. The name is not in
  `layer_kit.LAYERS`, because appending breaks `test_layer_kit.py`, `test_features.py` and `test_layers_endpoint.py`
  (survey section 3) and is the wiring PR's tiny last commit. `layer_mode` reads the same switches itself, and
  `test_layer_mode_agrees_with_layer_kit_for_every_switch_combination` pins it equal to `layer_kit.layer_mode` over
  8 x 6 x 8 combinations.
- **Registry row**: `features.py` gets `max_tokens_adapt` with `states=("off", "shadow")`, `wired=False`, so the Features
  tab lists it, refuses a write with `not_wired`, and shows the state the env var would give (`on` shows as `shadow`).
  `_state_of` gains one branch for that state set. Three assertions in `test_features.py` change (the unwired set, a
  refusal row, two new tests).
- **Latency**: 600 requests with full 500-sample windows, p95 of `overhead_ms` against the 200 ms budget
  (`test_p95_overhead_is_far_under_the_200ms_budget_with_full_windows`). The number is in section 7.

## 6. Measured: the output shape of the recorded store

`scripts/max_tokens_output_shape.py` reads `~/.cheaper/events` through the same loader and fold as step one and prints
aggregates only. It cannot split by task class (the store has no class), so it measures the whole population, main thread
against sub-agent, and month.

**Not run yet (observed).** The first attempt, queued 22:25 Pacific through heavy-run `--local`, ended `NOT RUN: ...
swap at 8 GB or more. Report this rather than retrying`, after 30 minutes in a line of about 24 jobs from sibling sessions.
Its shell wrapper printed `exit code 0` because the command was piped through `tail`; the runner itself did not run
anything. There are no store numbers in this doc until that command runs, and none are estimated here. The command is
in section 10.

## 7. Tests and mutation check

**Not run yet (observed).** The tests and the mutation check are queued behind the same memory gate as section 6. Until
they run, every claim in section 5 about behaviour rests on reading the code and the tests I wrote, not on a green run.
This section is replaced by the summary lines when they do.

## 8. Boundary with the neighbours, and the owner decisions

| Neighbour | What it owns | What this layer does not do |
|---|---|---|
| `budget` (shipped) | A one-line length hint per class on tool-free requests, with a shadow control group that already records `budget.out_n.shadow.<class>` and `budget.out_sum.shadow.<class>` (`more_layers.py` 77-86) | Never hints. Overlaps only by reading the same classes and gates (`has_tools`, tool-result turn, critical class) |
| `midstream_cap` (`local_484a3dff`, `wt/midstream-cap`) | An observer of the stream sentinel's would-have-stopped result | Reads a request parameter and a finished count, never the stream |
| `stop_opt` (`local_61879b3f`) | Per-vendor stop sequences appended to a request | Never edits a request field |
| `short_answer`, `early_exit` | Layers-c: a request-side short-answer hint, and the loop-exit decision library | Never decides an answer's form or whether a loop continues |

**Owner decisions (none taken here).**

1. **Whether any `max_tokens` write is ever acceptable.** Recommendation: no. The provider's table shows that a cap that
   cut 1.7 % of turns ended 85 % of attempts, and a percentile cap cuts about 10 % by construction. If the owner says yes
   for tool-free, thinking-free, non-critical requests only, the estimator needs a permanent uncapped control group first
   (section 3, right-censoring) and an output-priced ledger row.
2. **Feed `budget`'s hint target from this estimator.** `output_budgets.json` holds hand-picked targets (400, 800, 600 for
   `summarize`, `explain`, `review`), not measured ones. The estimator, fed only from `budget`'s unhinted `shadow` group,
   could suggest a target at the class's p50 to p75 completion length. It stays a hint, never a cap, and learning from the
   hinted group would ratchet the target down, so the unhinted group is the only valid feed. The provider's own table says
   shorter answers asked for in the prompt saved about 13 % of cost from 39 % fewer output tokens. Nothing here measures
   whether a measured target beats a hand-picked one: that is unverified.
3. **Wiring.** A three-line stage in `more_layers.apply_more` after `budget` (`pre_forward`) and one line in `on_complete`
   (`post_usage`), plus the `LAYERS` entry and its three pinned tests. Not done: wiring is its own small PR (survey
   section 3), and `more_layers.py` is shared with the layers batch.

## 9. What is unverified

- The per-class output shape on live traffic: no gateway has run with this layer, and the store has no class.
- The share of Claude Code requests that carry `tools` (inferred from the harness, as `midstream_cap` also says).
- Whether the p90 of a class drifts enough month to month to move the harm rate above 10 %: section 6 reports the
  out-of-sample rows for the whole population only.
- The CI result for this branch: see the board row.

## 10. Reproduce

The gateway suite needs the Python 3.11 interpreter that has pytest, through the heavy-run runner on this Mac:

```bash
/Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py --local --reason max-tokens-adapt-tests -- /Library/Frameworks/Python.framework/Versions/3.11/bin/python3 -m pytest cli/assets/gateway/tests/test_max_tokens_adapt.py cli/assets/gateway/tests/test_max_tokens_output_shape.py cli/assets/gateway/tests/test_features.py -q -p no:cacheprovider -rs
```

```bash
/Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py --local --reason max-tokens-output-shape -- /Library/Frameworks/Python.framework/Versions/3.11/bin/python3 scripts/max_tokens_output_shape.py --since 2026-08-01
```
