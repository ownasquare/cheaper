# Fragment set, layer 6: `model_switch` (phase two), step zero and feasibility

Date: 2026-12-21. Base `origin/dev` `cb16da4`. Worktree `fs-model-switch`, branch `claude/fs-model-switch`. Spec
(owner text, verbatim): `2026-12-21-fragment-set-spec.md` section 6. Survey: `2026-12-21-fragment-set-survey.md`
(section 2 verdict: partial; section 4 item 6; section 3 collision rules). **Observed** means I read it or ran it;
**relayed** means a sibling doc or board row says it and I did not re-read the code; **inferred** is not checked.
A grep that matched nothing is written "my grep did not match".

**Status of this file:** final. The proof results are in section 10.

## 0. Verdict: partial, and not ruled out by the cache

- **(a) The cache.** It does not carry across models, so a switch pays one cache write. On the real traffic that cost
  is small and repaid fast (section 8), so the cache economics do NOT rule the switch out. The traffic sits on
  `claude-opus-5` (cache read 0.50 per MTok) and the targets read at 0.10 and 0.01.
- **(b) The evidence.** None exists, so the layer can recommend nothing today. That, not price, is the gate.
- **(c) The anchor.** The gateway has no "current model for the session"; the library advises about the next request
  of a keyed conversation only.
- **Shipped:** a pure library, a shadow recorder, a read-only ledger replay, a patch for the decide-path owner and a
  cover note. **Not shipped:** any wiring, and any claim that a cheaper model does the same work.

## 1. What the spec asks, and the three premises it rests on

Spec 6.2: monitor the estimated remaining context against a per-model cost curve; when the projected cost of the
next turn on the current model exceeds a configurable multiple of the cost on a cheaper model that has previously
succeeded on the same task class, select the cheaper model for the rest of the session. Advisory to the router.
Spec 6.3: never apply it to a task class with a recorded failure on the cheaper model; log every recommendation.
Spec 7: phase two, because it needs cost-curve calibration and success-rate data.

Three premises, each checked below: (a) the cheaper model starts from the current model's cache; (b) there is data
that says a cheaper model "previously succeeded"; (c) there is a "current model" and a "rest of the session" to
switch.

## 2. Check (a): does a cached prefix survive a change of model? No.

- **Observed.** The provider's fallback-credit page says each model has its own prompt cache, and that a retry on
  another model writes the conversation into that model's cache, at a write price above the read price. Source:
  `platform.claude.com/docs/en/build-with-claude/fallback-credit`, section "What fallback credit does".
- **Observed, and a limit of the search.** My grep over the saved prompt-caching page (1,293 lines) for a
  model-scoping statement did not match one: that page's "Cache storage and sharing" lists organization isolation,
  workspace isolation and exact matching only. The model scoping is stated on the fallback-credit page. The caching
  page does say the cache holds KV representations (inferred: those are the producing model's, so cannot be reused
  by another).
- **Observed: fallback credit cannot refund a cost-driven switch.** It is a token returned with a refusal, redeemed
  within 5 minutes on a retry with the beta header `fallback-credit-2026-07-01`. A voluntary switch has no refusal
  and no token, so the new model's cache write is paid in full.
- **Observed: the catalog agrees with the provider's price table** for every Claude row I printed
  (`model_prices.json`: opus-5-5 in 4, read 0.20, write 5.00; sonnet-5-5 in 2, read 0.10, write 2.50; haiku-5-5 in
  0.10, read 0.01, write 0.125, and a long-context sheet over 100,000 tokens of in 0.50, read 0.05, out 2.50).
  `pricing.rates_for` reprices the WHOLE call at the long sheet once the prompt is over `over`.
- **The comparison is therefore** the current model's cache READ price against the cheaper model's cache WRITE
  price for the one turn on which the switch happens, then read against read afterwards. It is not "cost on the
  current model" against "cost on the cheaper model".

## 3. The cache-correct cost curve, computed from the catalog

Observed: `pricing.rates_for(pricing.resolve_model(id), input_tokens=C)` for each pair, `C` the prompt size.
Switch-turn penalty = `C x (write_new - read_old)`. Recovery per later turn = `C x (read_old - read_new)` for the
context, plus `out x (out_rate_old - out_rate_new)`. The output term assumes 1,000 output tokens per turn on both
models, which is an assumption (the new model may think or write more). Break-even is penalty / recovery.

| Pair (old to new) | C | Switch-turn penalty $ | Context recovery $/turn | Output recovery $/turn | Break-even turns, context only / with output |
|---|---|---|---|---|---|
| opus-5-5 to sonnet-5-5 | 60,000 | 0.138 | 0.006 | 0.010 | 23.0 / 8.6 |
| opus-5-5 to sonnet-5-5 | 300,000 | 0.690 | 0.030 | 0.010 | 23.0 / 17.2 |
| opus-5-5 to haiku-5-5 | 99,000 | -0.007 | 0.019 | 0.020 | pays on the switch turn |
| opus-5-5 to haiku-5-5 | 101,000 | 0.043 | 0.015 | 0.018 | 2.8 / 1.3 |
| sonnet-5-5 to haiku-5-5 | 99,000 | 0.003 | 0.009 | 0.010 | 0.3 / 0.1 |
| sonnet-5-5 to haiku-5-5 | 101,000 | 0.053 | 0.005 | 0.008 | 10.5 / 4.2 |
| fable-5-2 to opus-5-5 | 60,000 | 0.288 | 0.000 | 0.020 | never / 14.4 |

The break-even column is penalty over per-turn recovery. The library also counts the switch turn, so 23.0 here is 25 turns in total at zero growth.

## 4. What the curve says about the spec's design (observed arithmetic, inferred consequences)

1. **The spec's trigger direction is not the curve's.** Penalty and context recovery both scale with `C`, so the
   context-only break-even is the same number at every `C` inside one pricing regime (23.0 turns for opus-5-5 to
   sonnet-5-5 at 60,000 and at 300,000). The output saving does not scale with `C`, so with output counted a larger
   context LENGTHENS the break-even (8.6 turns at 60,000, 17.2 at 300,000). "A large context triggers a switch
   recommendation and a small context does not" (spec 6.3 test) is the wrong direction for that pair.
2. **There is a cliff at 100,000 tokens for the main cheap target.** Below it, a switch to haiku-5-5 costs less
   than reading the old cache (write 0.125 against read 0.20), so it pays on the switch turn. Above it the whole call
   is repriced (write 0.625, read 0.05) and the break-even is 2.8 turns from opus-5-5. The resize row on the board
   relays that 96% of real prompts are over 100,000 tokens, so in practice the over-cliff row is the one that applies.
   A recommender must be tested on both sides of 100,000, and must price a context that grows across it.
3. **Some pairs never recover on context.** fable-5-2 and opus-5-5 have the same read rate (0.20), so only the
   output rate (40 against 20) can repay the write: 14.4 turns at 60,000 with the output assumption.
4. **Remaining turns are unknown.** Break-even in turns is computable; "the next turn costs a multiple" is not the
   right test. The recommendation must expose the break-even and the evidence it needs, and must not invent a yes.
5. **The cheapest moment is a cold cache.** If the gap since the last call exceeds the TTL (5 minutes by default,
   1 hour for 1h writes), the current model's cache is already gone and the penalty is write against write, so the
   switch costs nothing extra. The provider's own cost guide says to make cache-invalidating changes at a natural
   break such as the first request after a compaction.

## 5. Check (b): there is no success data, and "a recorded failure" needs a definition

- **Observed.** `learning_store.py` is off unless `ROUTER_LEARNING=record`, nothing in `app/` calls it (its own
  docstring says "NOT WIRED"), and no `learning.db` exists on this machine
  (`docs/learning-loop/2026-12-21-phase-b-validation-gate.md`: "There is nothing to validate yet"). The store holds a
  similarity to the next turn (`sim_next`), not a label, and no token columns.
- **Observed, read only, not copied.** The `success_bias` thread (worktree `success-bias`, branch `wt/success-bias`,
  uncommitted `success_bias.py`) defines the one outcome rule: `outcome(sim_next, status, tau)` is False for a non-2xx
  status or a next turn at least `tau` similar, True for a dissimilar next turn, and None for no next turn or no
  validated `tau`. Silence is never success. It also finds `decide()` has no per-(class, model) score.
- **My definition.** A *recorded failure* for a (task class, cheaper model) cell is one or more labelled turns for
  which that outcome rule returned False. A cell that has labelled successes and no failure is *previously
  succeeded*. A cell with no labelled turns is *unknown*, and unknown never recommends a switch. I build none of that
  logic: the library takes an injected evidence callable returning True, False or None, and today every real cell
  is None, so today it recommends nothing. That is the honest result, not a gap I could close.
- **Boundary.** `success_bias` owns the per-cell evidence and its threshold. I consume its answer once it lands and
  do not copy it from the unmerged worktree.

## 6. Check (c): there is no "current model for the rest of the session" to switch away from

- **Observed.** `router.decide` is stateless. Its `routable_text` docstring says the tier is recomputed from the
  latest human turn so that "a stateless gateway decides once per user turn without holding per-turn state". So the
  router can already serve different models on different human turns of one conversation, and each flip writes the
  conversation into the other model's cache (section 2).
- **Observed: the router's price comparison is cache-blind.** `router.py` prices every candidate on a fixed basket,
  `_RANK_BASKET = 1,000,000 in and 1,000,000 out`, through `cost_of_model` with no cache-read or cache-write term.
  Real traffic is cache-read dominated (relayed: 98.2% of input tokens). How often it flips is measured in section 8 only for the harness's own history.
- **Relayed.** The gateway ledger has 94 rows and none carries a session id (resize row), so a per-session layer
  has no key. The learning store derives a conversation key from the first human message plus a salt; that is the
  only existing candidate, and it is the learning loop's, not mine.
- **Consequence.** `model_switch` can only be advice about the NEXT request of a keyed conversation. It cannot
  hold "the cheaper model for the remainder of the session" without a session key and without the decide owner.

## 7. Thinking blocks: a downward switch drops reasoning the price table does not show

Observed, provider "Preserved thinking" page, table "Which model switches keep the reasoning": opus-5-5 to
sonnet-5-5, opus-5-5 to haiku-5-5 and sonnet-5-5 to haiku-5-5 are all "not read". The API drops the unreadable
blocks for that request, bills nothing for them and returns no error, so the cheaper model answers without the
earlier reasoning. Upward moves (haiku or sonnet to opus-5-5) keep it. That is a quality cost on exactly the
switches the spec wants, and it is a second reason the recommender needs outcome evidence rather than a price rule.

## 8. What the real event store says (`scripts/model_switch_ceiling.py`)

Observed. Run through heavy-run `--local` on 2026-12-21, exit 0, peak 391 MB, at the script of `a7a695f`; output kept
in the lane's scratchpad. **Population:** 68,793 main-thread calls in 264 sessions (claude-code rows with
provider-reported usage and a 2xx status; 68,959 sub-agent calls excluded), main-thread spend [amount omitted]. **Control:**
the replay's own re-pricing of those calls equals the analyzer's cost, ratio 1.0000.

- **The traffic sits on one model.** Spend by served model: `claude-opus-5` [amount omitted] (82.9%), `claude-opus-4-8` [amount omitted],
  `claude-fable-5-1` [amount omitted], everything else [amount omitted]. So the "current model" is opus-5 (read 0.50, write 6.25), not
  opus-5-5. From the catalog its break-even to sonnet-5-5 is about 5 turns on context alone, and to haiku-5-5 under one
  turn below 100,000 tokens.
- **Model changes inside a session are rare.** 6 of 68,793 calls changed the served model (3 of them warm), an
  estimated [amount omitted] of extra cache rewrite. These rows come from the event store the peek CLI writes; I did not verify
  whether any passed through the gateway. If `decide` had flipped tiers per human turn on this traffic far more than 6
  changes would show, so either it was not routing these sessions or it rarely flips (inferred). The gateway's own
  ledger has 94 rows (relayed), so `decide`'s flips are unmeasured.

**Price ceiling for a downward switch** (same output tokens, no quality loss assumed; dollars at today's catalog):

| Target | Oracle (best switch point, foresight) | Literal spec trigger (ratio at least 1.5) | Online, horizon 3 / 10 / 30 | Online, cold boundaries only |
|---|---|---|---|---|
| sonnet-5-5 | [amount omitted] (74.8% of spend), 258 of 264 sessions positive | [amount omitted]; fired in 257 sessions, 22 lost money ([amount omitted] in all) | [amount omitted] / [amount omitted] / [amount omitted] | [amount omitted]; fired in 166, 2 lost ([amount omitted]) |
| haiku-5-5 | [amount omitted] (90.0%), 264 of 264 positive | [amount omitted]; fired in 263, none lost money | [amount omitted] / [amount omitted] / [amount omitted] | [amount omitted]; fired in 172, 1 lost ([amount omitted]) |

What it says (the reading is inferred; the numbers are observed):
- **The cache write is not the obstacle.** The first-opportunity rule loses money in 22 of 257 sessions and [amount omitted] in
  total against about [amount omitted] gained, so the horizon barely matters (3, 10 and 30 turns pick the same sessions).
- **The ceiling is the price gap between tiers applied to the same work**, the premise the router already rests on. It
  is an upper bound on a price effect. No data here shows that the cheaper model does the same work, which is why
  the layer needs outcome evidence before it can recommend anything.
- Switching only when the cache is already cold keeps about 76% of the first-opportunity figure for both targets.
- **Not run:** a cheaper model that emits more output tokens (`--out-mult` above 1.0), fast mode and service tiers.

## 9. Boundary with the siblings (read, not assumed)

| Sibling | What it owns | Where `model_switch` stops |
|---|---|---|
| `resize` (PRs #49 and #53, open) | Shrinking the prompt of a long request, mostly to get a call back under a pricing tier. Its own measurement: 0 real calls crossed a tier. | It changes the prompt; I change nothing and only advise on the model. I price the same 100,000 cliff and do not reuse its code. |
| `cascade` (`cascade.py`, merged, off) | Asking a cheap model first inside ONE tool-free, non-streaming request and re-firing one tier up when its confidence is low. Opt-in header. | It is per request and escalates up; I advise a downward move across turns of a conversation. |
| `quota` (branch `layer-quota-d2d98f`, doc only) | Scheduling on rate-limit headers and the ledger's limits. | It reacts to a limit; I react to price. A quota signal could be one more input, not built. |
| `allocate` (unique-layers layer 5, not on `origin/dev`) | A per-session token budget that sets output ceilings by remaining budget. | It sets `max_tokens`; I never touch it. |
| `success_bias` (second-wave layer 6, uncommitted) | Per-(class, model) outcome evidence and the threshold. | I take its answer through an injected callable and build no score. |
| `router.py` / `decide` | The decide path, one owner (board rule 1). | I never import it; the patch is a proposal for that owner. |

## 10. Proof, and what is not verified

- **Proof of record** (heavy-run `--local`, Python 3.11, explicit paths, at `origin/dev` `09b4757`). The six files whose
  pins I touched, `test_features`, `test_layer_kit`, `test_layers_endpoint`, `test_max_tokens_adapt`, `test_model_switch`
  and `test_model_switch_ceiling`: 593 passed, 17 failed. All 17 are in `test_max_tokens_adapt.py` and are identical by
  id to the 17 failures of the same file on the pristine base `cb16da4` (a `git archive` control with the same flags and
  environment: 17 failed, 418 passed). Nothing fails outside that file. An earlier 24-file blast radius at `838a7d3` (those
  six plus 18 importers) gave 978 passed and the same 17; its one other failure, `test_every_doc_path_in_the_registry_exists`,
  was two existing doc paths missing from my sparse worktree, and it passed once those folders were checked out.
- **The patch.** `git apply` to a clean copy of the tree exits 0. With it applied, the seam test and the learning-loop
  seam test give 11 passed; the same seam test on the tree WITHOUT the patch is red (1 failed of 4, the one that needs
  the patch to record an event).
- **Mutation check.** 25 of 25 mutants killed by a named test, the control green before and after. The first run killed
  24: the survivor flipped the lost-money predicate in the replay's fold, which the fixture could not tell apart.
  The fixture now has a second winning session.
- **CI.** The only failing CLI test on this branch and on dev's own run is `not ok 462 - no script spawns a LITERAL
  interpreter name` (`thread-watchdog.js`, which this work does not touch). The gateway pytest step does not run behind
  it, so the local runs above are the record.
- Behaviour against a real provider and a real gateway request; `/api/v1/layers` showing the counters; the Features
  tab rendering the new row; Playwright.
- Whether a cheaper model does the same work; a cheaper model that emits more output tokens; fast mode and service tiers.
- The patch against a tip later than 2026-12-21; the conversation key under real traffic (no `x-session-id` arrives).
- How often `decide` flips a conversation through the gateway: the gateway's own ledger is 94 rows.

## 11. What ships on this branch (library, tests, replay script)

All of it is off by default, advisory, and called by nothing. `router.py`, `app.py`, `metrics.py`, `store.py`,
`tagline.js` and `dashboard.html` are untouched.

| File | What it is |
|---|---|
| `cli/assets/gateway/app/model_switch.py` | Pure library. `analyse` prices the switch turn and every later turn through `pricing.rates_for`: penalty, steady saving, break-even in turns, net and ratio at a horizon, the spec's cache-blind ratio, whether the context crosses a price sheet, whether the target drops the current model's thinking. `recommend` adds the stand-downs and the injected evidence. `shadow` records one advice-only `LayerEvent` and never raises. `resolve_mode` is the kill switch. |
| `cli/assets/gateway/tests/test_model_switch.py` | Known-answer tests on fake rate sheets (hand-computed), the direction of the spec's trigger, every stand-down reason, the cliff, a cold cache, evidence faults, shadow, kill switches, latency. |
| `scripts/model_switch_ceiling.py` | Read-only replay of the local event store (main-thread calls only): spend by served model, the router's own model changes inside a session, and oracle, online and literal-spec ceilings for a downward switch, priced cache-correctly. |
| `cli/assets/gateway/tests/test_model_switch_ceiling.py` | The replay arithmetic against a brute force, and its pricing against the library's. |

**Rules it implements.** Spec 6.2 and 6.3 (a configurable multiple; never apply to a class with a recorded
failure); the layers-c rule that code_fix, code_gen and unclassified turns are left alone; the decide path's
"once per human turn, never mid tool loop"; spec section 8 (a kill switch, 200 ms); and the house rule that a
figure the gateway did not measure is unknown, so the saving is a price delta in `detail`, never `tokens_avoided`.

**What a recommendation needs.** A session key, a turn that is not mid tool loop, an eligible class (summarize,
explain, review), the caller's expected remaining turns, positive evidence for that (class, target), and a
cache-correct cost over the horizon, penalty included, at least `multiple` times cheaper with a net saving above
`min_net_usd`. Every stand-down has a named reason in `Recommendation.reason`.

## 12. The seam, the patch and the registration

- **Seam in the library.** `observe_request(body, headers=, session=, model=, sink=)` is the one call a handler makes.
  It keys the conversation (`x-session-id` when sent, else a salted hash of the first human turn, kept in memory
  only), remembers each finished call's usage in a bounded `Tracker` (2,048 conversations, one hour), and on the next
  request records one advice-only event from that usage and the gap since the call finished (so a cold cache is
  detected from the call's end, not its start). It stands down on a router flip between the two calls
  (`skip:model_changed`), a mid tool loop, a critical or unclassified class and a missing key, and it remembers a call
  only if its usage was provider-reported and the status was 2xx.
- **Patch.** `2026-12-21-fragment-set-model-switch.patch` is for the decide-path owner (board rule 1): three small
  hunks in `app.py` (the import, one `observe_request` after the learning call, one `_switch_done(u)` in `_record`)
  and `test_model_switch_seam.py`, which only passes with the patch applied. Cover note:
  `2026-12-21-fragment-set-model-switch-cover-note.md`.
- **Registration.** One name in `layer_kit.LAYERS`, one `Feature` row (`wired=False`, group "Model choice", so the admin
  control exists and says it does nothing yet), and the three pinned assertions generalised exactly as the resize
  layer's PR #49 generalised them, so the two branches merge cleanly on those lines.
