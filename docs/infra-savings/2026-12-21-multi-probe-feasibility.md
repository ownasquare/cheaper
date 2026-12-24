# multi_probe: feasibility, cost model and decision

Written 2026-12-21 against `origin/dev` `a1ea203`. Spec: `2026-12-21-ast-diff-set-spec.md` section 3. Step zero:
`2026-12-21-multi-probe-step-zero.md`. **observed** = read or run in this session; **inferred** = not checked. Every
table below is printed by `python3 scripts/multi_probe_cost_model.py` from the real catalog and the real Meta quotes.

## Result: NO-GO for wiring. No handler patch is delivered.

Shipped instead: a pure library (`multi_probe.py`), tests, the cost-model script, and a `Feature` row with
`wired=False`. Nothing in the gateway calls it.

1. **A probe can never avoid a token.** Every leg bills its whole input and every leg has its own cache, so with equal
   prices the cost is the single call plus (k-1) times (input plus what the loser had generated). The library books it
   as `tokens_avoided=0` and the extra tokens as `tokens_spent`. It is a latency or availability hedge that has to
   stay inside a cost cap, not a saving. With unequal prices the overhead against leg 0 can be slightly negative
   (a leg with a cheaper output rate wins: -0.5 % in the catalog table), but a probe never costs less than its
   cheapest leg called alone (a property test over 300 random price and usage shapes), so that is choosing a
   provider, not probing.
2. **On the measured harness call it costs +99 % to +100 % for k=2 even if the loser is cancelled instantly**
   (input is 99.2 % of the cost at the one fully priced Meta quote), and +926 % on catalog prices, because the
   baseline reads a warm cache and every extra leg pays the plain input rate.
3. **The 15 % cap is reachable in one corner only:** an output-heavy request (input under about 8 % of the cost for
   k=2) whose losers are cancelled within about 7 % of their output. A quality check on a complete answer cannot do
   that (the loser has generated most of its answer by then); only a first-event liveness gate on a stream can, and
   that picks the fastest leg, not the best, and still costs 5 % to 15 % for no token saved.
4. **The data to price a real pair does not exist here.** 0 of 7 Meta models have two fully priced providers;
   the catalog prices no Meta model; the local ledger has 0 Meta rows of 94; no failure counter is kept.
5. **What would flip it** is a measured baseline failure rate above the break-even in section 3 that also bills the
   failed attempt. None is measurable today (section 9).

## 1. What the spec asks, and what the code can do (observed)

- **"The cheapest available providers configured" has one meaning in this repo.** The gateway holds no managed key
  (`_FWD_EXACT`, `app.py:498`, forwards the caller's own credential; `prefetch.py:11`). The one exception is the Meta
  route: `meta_gateway.py` reads `ROUTER_META_UPSTREAMS`, each provider with a `key_env`, and never forwards the
  caller's headers to it. So a probe pool is the providers an operator configured for ONE named Meta model, serving
  the same weights. A cross-vendor pool has no keys and no wire translation ("There is NO translation between the
  two"), and a caller's key must not go to another vendor.
- **Same weights means the quality check judges the provider, not the model.** What can differ between two providers
  of one model is availability, truncation, an error envelope or an empty answer, never capability. Nothing here can
  see correctness.
- **Which requests reach it.** Only a request that names a Meta model (`app.py:1046`, `chat_completions` `:1517`),
  then `_forward_meta` (`:959`) sends it to one provider (`:998`). The probe replaces that call, so it is a handler
  seam (board rule 1).
- **Eligible task classes.** `task_class.CRITICAL` is code_fix and code_gen; `default` means nothing matched. Eligible:
  summarize, explain, review, at single-class confidence 0.9, the same set `cascade` uses (a test pins them equal).
  Tools, thinking, a stream, a tool-result turn and an unmatched class are refused.
- **Eligible traffic today is zero.** The local ledger (read-only, counts only) has 94 rows, none with a `(meta)`
  source; the models are `claude` 62 and `gpt-4o` 32. The class share is unmeasured: the log carries no class.

## 2. The cost model

For a request with fresh input I, cached input C and output O, one leg priced `in`, `cache`, `out` per million tokens
costs `(I*in + C*cache + O*out) / 1e6`. A **warm** leg (the provider a plain call would have used) bills C at its cache
rate when it quotes one. A **cold** leg, every extra leg, bills C at the plain input rate; a cache-write premium is
ignored, which understates a probe. The winner bills its whole output and each loser bills `g` of it:

    overhead = probe / baseline - 1,   baseline = leg 0, warm, on the winner's usage
    equal prices, k legs:  overhead = (k-1) * (s + g * (1 - s)),   s = input share of the baseline cost
    extra tokens = (k-1) * (input + g * output)

- **`g` is not observed.** An aborted stream never sends the final `message_delta`, so `_SseUsageSniffer`
  (`app.py:1248`) records the row as an estimate; the gateway cannot read what a cancelled leg generated or billed.
  The library counts an unobserved loser as `g = 1` (`UNKNOWN_LOSER_FRACTION`) and a mutation check proves the guard
  stops firing if that becomes 0. Whether a provider bills a call you cancel, and for how much, is **inferred,
  unverified**; `cancel_billing="full"` models the worst case.
- **Break-even on failures.** A failed attempt that bills a fraction phi of a call and is retried makes the single
  call cost `c * (1 + phi * f / (1 - f))`. A probe at `+overhead` repays when `f > x / (1 + x)`, `x = overhead / phi`.
  A failure that bills nothing (a 5xx or a 429 before any output) repays nothing in tokens, only in latency.
- **Sequential hedge.** Send the second leg only when the first has produced nothing by a delay: overhead is
  `p_hedge * (k-1) * (s + g * (1 - s))`, so 5 % of requests hedged cost 5 % whatever the input share. The existing
  quota fallback (`_forward(fallback=...)`, `app.py:1412`) is already a sequential cross-provider retry at about the
  baseline cost.

## 3. The numbers (script output, run on the catalog and quotes of `a1ea203`)

Request shapes: `harness` is the measured mean Claude Code call (prompt 339,466 tokens, 98 % cache read, output 876;
step-one doc). The other four are round figures spanning the range, not measurements. The equal-price legs use the one
fully priced scout quote (`openrouter`, $0.10 in and $0.30 out per million), which has no cache price, so all input
bills at the plain rate.

### Equal prices (the best case for a probe), overhead over the single call

| request | k | input share | g=0 | g=0.05 | g=0.5 | g=1 |
|---|---|---|---|---|---|---|
| harness turn (observed mean, 98% cached) | 2 | 99.2% | 99.2% | 99.3% | 99.6% | 100.0% |
| harness turn (observed mean, 98% cached) | 3 | 99.2% | 198.5% | 198.5% | 199.2% | 200.0% |
| small question | 2 | 62.5% | 62.5% | 64.4% | 81.2% | 100.0% |
| small question | 3 | 62.5% | 125.0% | 128.8% | 162.5% | 200.0% |
| document summary | 2 | 89.3% | 89.3% | 89.8% | 94.6% | 100.0% |
| document summary | 3 | 89.3% | 178.6% | 179.6% | 189.3% | 200.0% |
| long answer | 2 | 7.7% | 7.7% | 12.3% | 53.8% | 100.0% |
| long answer | 3 | 7.7% | 15.4% | 24.6% | 107.7% | 200.0% |
| output-heavy | 2 | 0.8% | 0.8% | 5.8% | 50.4% | 100.0% |
| output-heavy | 3 | 0.8% | 1.7% | 11.6% | 100.8% | 200.0% |

### Catalog haiku-class legs (hypothetical: no keys, no translation)

| leg | in | out | cache read |
|---|---|---|---|
| mistral-5-nano | 0.105 | 0.3 | 0.0125 |
| deepseek-v4-flash | 0.14 | 0.28 | 0.0028 |
| gemini-2.5-flash-lite | 0.1 | 0.4 | 0.01 |

| request | k | g=0.05 best winner | g=0.05 worst winner | g=1 (any winner) |
|---|---|---|---|---|
| harness turn (observed mean, 98% cached) | 2 | 925.6% | 925.9% | 930.5% |
| harness turn (observed mean, 98% cached) | 3 | 1587.1% | 1589.1% | 1598.5% |
| small question | 2 | 84.2% | 86.5% | 118.8% |
| small question | 3 | 147.3% | 161.1% | 227.9% |
| document summary | 2 | 119.5% | 120.1% | 129.2% |
| document summary | 3 | 205.6% | 209.5% | 228.4% |
| long answer | 2 | 9.2% | 15.0% | 96.6% |
| long answer | 3 | 23.0% | 57.9% | 226.8% |
| output-heavy | 2 | -0.5% | 5.8% | 93.7% |
| output-heavy | 3 | 6.9% | 44.6% | 226.7% |

### Baseline failure rate above which a probe repays its overhead

| overhead | billed fraction 1 | billed fraction 0.5 | billed fraction 0.1 |
|---|---|---|---|
| 5.0% | 4.8% | 9.1% | 33.3% |
| 15.0% | 13.0% | 23.1% | 60.0% |
| 100.0% | 50.0% | 66.7% | 90.9% |
| 200.0% | 66.7% | 80.0% | 95.2% |

### Sequential hedge overhead (k=2, loser output unknown)

| input share | 1% hedged | 5% hedged | 10% hedged |
|---|---|---|---|
| 0.99 | 1.0% | 5.0% | 10.0% |
| 0.5 | 1.0% | 5.0% | 10.0% |

### Meta provider quotes

| model | providers | with output price | priceable pair |
|---|---|---|---|
| meta/muse-wonder-full | 1 | 1 | False |
| meta/muse-ember-1.1 | 1 | 1 | False |
| meta/muse-spark-open | 1 | 1 | False |
| meta/muse-glimmer-1.5 | 0 | 0 | False |
| meta/llama-4-maverick | 2 | 1 | False |
| meta/llama-4-scout | 3 | 1 | False |
| meta/llama-3.3-70b | 1 | 1 | False |

### Reading the tables

- **Harness traffic** (the only measured shape): input is 99.2 % of the cost, so `k=2` is +99 % to +100 % and `k=3` is
  +199 % to +200 % whatever `g` is. Against a warm cache the catalog legs are far worse (+926 % at `k=2`): the baseline
  pays $0.0125 per million for 98 % of its input and each extra leg pays $0.105.
- **The lowest column can go negative** (output-heavy, `k=2`: -0.5 %): a leg with a cheaper output rate wins
  (deepseek's $0.28 against mistral's $0.30), which is choosing a provider; it still costs more than that leg
  called alone, which a property test over 300 shapes pins.
- **The corner under 15 %** is `s + g * (1 - s) <= 0.15` at `k=2`. `long answer` (`s = 7.7 %`) needs `g <= 7.9 %`
  (12.3 % at `g = 0.05`); `output-heavy` needs `g <= 14 %`. At `k=3` the bound halves to 7.5 %, which `long answer`
  (`s = 7.7 %`) cannot meet at any `g`. Everything else, including every summary and every question, is over.
- **Break-even is high.** At a 15 % overhead and a failure that bills the whole call, the baseline must fail 13 % of
  calls; at 100 % overhead, 50 %. A provider that fails that often is not a provider to route to in the first place.

## 4. How streaming changes the arithmetic

- **The winner must be chosen before byte one.** `_forward` relays raw bytes as they arrive (`app.py:1430`), so after
  the first relayed byte there is no switching to another leg, and a mid-stream failure has no failover.
- **A check on a complete answer means buffering.** The loser has then generated `t_win / t_loser` of its answer; with
  similar speeds that is most of it, so `g` is near 1 and the overhead is near `(k-1)`. It also removes streaming.
- **A first-event gate shrinks `g` to about the time to first byte over the whole generation (a few percent)** and
  the overhead to roughly `(k-1) * s`, but the gate is `liveness_check`: the leg answered 200 and its first event is
  not an error. That makes the probe a latency hedge. The winner is the fastest leg, not the best or the cheapest.
- **Input is billed in full either way.** Only the output term can be cut, and on a request that is 99 % input there is
  nothing to cut.

## 5. The 15 % guard against a baseline the gateway can observe

- **Baseline** = the cheapest leg priced warm on the WINNER's observed usage (observed tokens, modelled price). It is
  the cost of the call a plain request would have made. There is no per-request holdout, so a true single-provider
  cost is never observed.
- **Two gates.** `plan_probe` refuses a request whose PREDICTED worst-case overhead (worst over every possible winner,
  unknown loser at worst case) is above the cap, before any probe is made. `ProbeState` then keeps a rolling window
  per task class (20 probes) and latches a disable when the summed probe cost passes 1.15 times the summed baseline,
  or when more than half the window could not be priced (`blind`: a guard that cannot measure fails closed).
- **Shadow.** In `shadow` the layer sends nothing. It models what a probe would have cost on the single call that
  was really made and writes one `layer_events` row (`tokens_avoided=0`, `tokens_spent` the extra tokens, counts
  only). The ledger values dollars only for avoided tokens on catalogued models, so no dollar figure is stored.

## 6. A quality check that needs no model, and what it cannot do

`quality_check` accepts a complete answer only if it has a natural stop (`end_turn`, `stop`, `stop_sequence`), is not
truncated (`max_tokens`, `length`), is not an error envelope, carries no tool call, is not empty or under 8 characters,
and is not a repetition loop (more than 65 % of word trigrams repeated, 40 words or more). It never judges correctness.
`cascade`'s check (a confidence tag the model writes) costs output tokens, so it is not reused. Because every leg
serves the same weights, the check guards against a provider failing, not against a worse model.

## 7. Overlaps (observed, re-read before the PR)

- **`race`** (`2026-12-20-net-new-layers-spec.md` section 4): the same machinery over a different candidate set (a
  cheaper model and the next tier, 20 % cap). Its worktree had 0 commits and a clean tree when read, so nothing was
  folded or duplicated. `Leg`, `probe_cost`, `ProbeState` and `break_even_failure_rate` are written over any list of
  priced legs, so a race can import them and set its own cap. Its eligible classes are the same set.
- **`race`, re-read at PR time (read-only).** Its worktree is still 0 commits ahead but now holds two untracked files,
  `scripts/race_cost_model.py` (303 lines) and `tests/test_race_cost_model.py`: a catalog cost model for a cheap model
  against the next tier with a pass rate `p` and a loser fraction `f`, reading the event store. I read its docstring
  and function list only. It reaches the same structural point (every leg bills the full prompt, each with its own
  cache) over a different candidate set, so the two do not duplicate each other. They share no new file; the shared lines
  are the ones every layer touches (`layer_kit.LAYERS`, the `features.py` tuple, the four relaxed pins), which a
  merge resolves by keeping both. Mine adds same-model provider legs, the unknown-loser rule, the 15 % window and
  the planner. Whoever lands second
  should check that `Leg`, `probe_cost` and `break_even_failure_rate` are not rebuilt there.
- **`validate`** (unique-layers spec section 3): watches one stream and cancels it. A different mechanism, no code to
  share, and I found no worktree, branch or PR by that name.
- **`cascade`**: sequential by design, so it pays one extra call only when confidence is low. It is the cost-bounded
  cousin of a probe and already shares the eligible set and the window-and-latch pattern.

## 8. Decision and what would flip it

No `git apply` patch is written: board rule 1 says a handler seam ships only if the numbers say go, and they do not.
Re-open only when all of these hold:

1. **A priceable pair exists.** Two providers for one Meta model, each with input and output prices from a provider
   page (the repo's figures are an owner paste, not verified), and a Meta route that carries real traffic.
2. **A baseline failure rate is measured.** A per-provider counter of failed or truncated calls and what each billed
   (none is kept: `MetaGateway.mark` holds only the last status). It must exceed the break-even in section 3.
3. **A provider's billing on a cancelled call is verified** (inferred, unverified here), and `g` is observed for a
   cancelled leg, which today it cannot be.
4. **The owner signs off on k-fold prompt exposure.** A probe sends one prompt to every leg; v1 therefore requires the
   `x-cheaper-probe` opt-in on top of operator config.
5. **If the goal is tail latency, not tokens,** the sequential hedge in section 2 costs the share of requests it
   hedges and needs no quality gate; that is a different layer with a different claim.

## 9. Unverified

- Provider billing on a cancelled call, and how much a loser had generated (no streamed leg reports it).
- Every Meta provider price and the cache behaviour of each provider (`fingerprints_meta.py:40`: owner paste).
- The share of real traffic that is a non-critical class: no class is logged. Meta-sourced rows: 0 of 94.
- Latency of a real fan-out: nothing here makes a network call; only planning time is measured.
- A real provider call, the handler seam and streamed behaviour were not built or run.

## 10. What shipped, and how it was checked

- `cli/assets/gateway/app/multi_probe.py` (pure, 561 lines): `Leg`, `Usage`, `probe_cost`, `predicted_overhead`,
  `equal_price_overhead`, `hedged_overhead`, `break_even_failure_rate`, `select_legs`, `ProbeState`, `quality_check`,
  `liveness_check`, `plan_probe`, `shadow_estimate`, `event_kwargs`. Imports only `layer_kit`, `task_class` and the
  standard library (a test reads the module's own imports and fails on anything else, and on any `async`).
- `scripts/multi_probe_cost_model.py` prints section 3; known-answer tests work two cells out by hand.
- `layer_kit.LAYERS` gains `multi_probe`; `features.py` gains one row, `wired=False`, so the switch is listed and
  refused with `not_wired` (the API writes nothing for it). Four pinned tests are relaxed: two in `test_layer_kit.py`
  ("the original six first", "the layers that are on are a set"), one in `test_features.py` ("unwired are cascade,
  decompose and multi_probe") and `len(modes) == 6` in `test_layers_endpoint.py` (now `>= 6`).
- **Kill switches** (tested): `CHEAPER_LAYER_MULTI_PROBE` (off by default, `shadow`, `on`; a typo is off),
  `CHEAPER_LAYERS_DISABLE=1`, and the per-request `x-cheaper-layers-off: all|multi_probe`. A control case first proves
  the layer is registered and goes `on`, so none of the kill tests is vacuous.
- **Tests:** 114 passed across the two new files, run through heavy-run (`--local`) on Python 3.11. The mutation
  check applied 20 one-line mutants (unknown loser as zero, blind window removed, cap `>` to `>=`, unpriced leg kept,
  truncated answer accepted, stream not refused, extra legs priced warm, extra tokens without input, shadow applies,
  saving booked as avoided, worst winner replaced by the best, a fault not counted, best winner pinned to leg 0, an
  unreadable cost raising, a NaN cost accepted, opt-in not required, wrong break-even, full billing ignored, layer not
  registered, class gate removed): **20 killed, 0 survived**, each by a named test; files restored and 114 pass again.
- **Faults are counted.** `plan_probe`, `select_legs`, `quality_check`, `liveness_check`, `probe_cost`,
  `shadow_estimate`, `ProbeState.record` and a malformed quote each bump `multi_probe.COUNTERS` (`fault.*`,
  `legs.malformed_quote`) as well as returning a refusing result; counts only, never text.
- **Final proof at the tip, feature overrides cleared:** the 21 derived files give 892 passed and 17 failed, the same
  17 `test_max_tokens_adapt.py` names as the merge base; `node --test cli/test/html.test.js` gives 179 of 179.
- **Latency:** planning a 400 KB request measured p95 0.79 ms (max 0.91 ms, 200 runs, `layer_kit.timed`). A real
  fan-out adds the wait for the first passing leg, which no test here measures.
- **Not run:** the whole gateway suite (only the new files, `layer_kit`/`features` and their importers), the handler,
  a real provider call, the Features tab in a browser.

## 11. Mandate pillars (backend: Speed, Reliability, Consistency, Redundancy)

- **Speed:** a probe cannot be faster at equal cost without paying for the extra legs; planning is under a
  millisecond. Wiring would add the first-passing-leg wait, which is unbounded without its own deadline.
- **Reliability:** every gate refuses by default, nothing raises into a caller, an unobserved loser and an unpriceable
  window fail closed, and the auto-disable is latched. The opt-in header and the operator config both must hold.
- **Consistency:** the same eligible classes as `cascade`; a probe is booked as `tokens_spent`, never blended into
  routing savings; the ledger gets counts and percentages only.
- **Redundancy:** N/A for the library, it calls nothing. The existing quota fallback already moves a request to
  another configured provider after a quota signal, at about the baseline cost.

## 12. Blast radius, and what else turned up

- **Derived set.** 19 files: every test that imports `layer_kit` or `features` (computed with `git grep`), plus the
  `more_layers` and seam tests that reach them through `app`, plus my two new files (21 in all, 906 tests).
- **First result: 20 failed, 886 passed.** I did not call them mine or old. The same 19 explicit files, flags and
  interpreter in a detached sparse worktree at the merge base `a1ea203` (which lacks `multi_probe.py` and the
  `LAYERS` entry; both checked) failed the **same 20 tests by name**, and each of the three failing files fails the
  same way alone in a fresh process.
- **Three of the 20 depend on this Mac.** `~/.cheaper/features.json` holds `{"hoist": "on"}` and the suite does not
  redirect `CHEAPER_FEATURES_FILE`, so `test_layers_endpoint::test_the_body_shape_and_defaults` and two tests in
  `test_more_layers_seam.py` read hoist as on. With `CHEAPER_FEATURES_FILE` pointing at a path that does not exist, the
  baseline fails 17 and so does this branch, the same 17 by name (772 passed at the baseline, 889 here).
- **The red-green on my own pin.** With overrides cleared and before the fix, this branch failed 18: the 17 plus
  `test_the_body_shape_and_defaults`, whose second assertion `len(modes) == 6` my registration breaks (it had been
  hidden behind the hoist failure). After relaxing it to `>= 6`: 17, the same names as the baseline.
- **The 17** are all in `test_max_tokens_adapt.py`: 16 cases of `test_layer_mode_agrees_with_layer_kit_for_every_
  switch_combination` (kill header `budget`) and `test_the_cap_is_fixed_when_the_request_is_planned_...` (30 samples
  where 31 are expected). They fail at the merge base and alone. Their cause is **unverified** and the module is another
  thread's; I did not touch it.
- **Follow-up, not done:** `conftest.py` should `setdefault("CHEAPER_FEATURES_FILE", <tmp>)` beside the three paths
  it already redirects, so a developer's own switches cannot change a test result.
