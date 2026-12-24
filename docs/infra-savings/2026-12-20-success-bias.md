# success_bias: success-rate model preference (wired, default off)

Feature row `success_bias` (a seam row in `layer_catalog.SEAM_ROWS`, states off/shadow/on, env
`CHEAPER_LAYER_SUCCESS_BIAS`), module `cli/assets/gateway/app/success_bias.py`, seam in `router.decide` (keyword-only
`bias_tier`) and in the `/v1/messages` handler of `app.py` (`success_bias.seam`), arm labels in
`learning_store.py`. Tests: `cli/assets/gateway/tests/test_success_bias.py` (the library) and
`cli/assets/gateway/tests/test_success_bias_seam.py` (the seam, against the real `decide`). Negative controls:
`scripts/success_bias_seam_mutants.py`. Simulation: `scripts/success_bias_sim.py`.

## What the spec asked for

Track rolling success per (task class, model); when a cheaper model stays within 3 % of a dearer one for 50
consecutive observations, raise the cheaper model's preference.

## What survived contact with the code

The module header records four premises that fail on the code as it is:

1. There is no preference score. `router.decide` picks a content tier from a regex cascade and then caps it. A bias can
   only lower that tier by one step on a request the cascade did not mark auto-escalate, so the consumer is one optional
   argument to `decide`, not a score table.
2. There is no validated outcome label. The only candidate is the retry-rate proxy in `learning_store` (`sim_next`).
   Success is read from that store only, and only once an operator supplies `CHEAPER_SUCCESS_BIAS_TAU`. Without it the
   layer is inert.
3. "Within 3 % for 50 observations" is below the noise: at 50 per arm the 95 % interval on a difference of two success
   rates near 0.9 is about +-12 points. The rule shipped is a one-sided Newcombe-Wilson non-inferiority bound at a
   `window` of 50 looks, `z` 2.576, `min_n` 50. `scripts/success_bias_sim.py` prices the literal rule.
4. Observational rates are confounded (the cascade already sends easy work to the cheap tier), so only a randomized
   comparison can say. A fraction of eligible requests is served the cheaper tier, chosen by a hash of (conversation,
   cell); rows without an `arm` label are never read.

## Premise verdicts (read at `671fc74`, 2026-12-20; the simulation was re-run on 2026-12-24)

| # | Spec premise | Verdict | Evidence |
|---|---|---|---|
| 1 | The router's static preferences do not tighten toward cheaper models. | **Only in effect.** FALSE in form | `router.decide` holds no preference per (class, model). `_content_tier` returns opus only for an auto-escalate match, sonnet for two or more moderate signals, haiku for everything else; `decide` then applies the requested-model cap, `min_tier`, the quality floor and the dollar ceiling. Haiku is already the default, so the only band a bias can lower is the moderate sonnet band. |
| 2 | A preference score can be raised. | **FALSE** | No score exists. The consumer is one keyword-only tier argument. |
| 3 | Success per (task class, model) can be tracked. | **UNVERIFIED, not today** | The gateway has no outcome label. The only candidate is `learning_store` `turns.sim_next` (record-only, off unless `ROUTER_LEARNING=record`). No `~/.cheaper/learning.db` exists on the maintainer's machine (`ls`, 2026-12-20). `metrics.db` holds 94 decisions (62 haiku, 31 opus, 1 sonnet), no sessions, every status 200: no variance to label anything. Phase B gate items 1 and 2 are `NOT_EVALUABLE`. |
| 4 | "Within 3 % for 50 consecutive observations" is evidence. | **FALSE** | At 50 per arm and rates near 0.9 the 95 % interval on the difference is +-0.127 (`newcombe_diff(45, 50, 45, 50, 1.96)`), four times the margin. The literal rule fires when the cheap tier is truly 5 points worse (table below). |
| 5 | Rates of the cheaper and the dearer model can be compared as they occur. | **FALSE (confounded)** | The cascade picks the tier from the request's content, so the tiers see different work. In a stylised case with assumed strata the observed gap is -0.012 on a true -0.08, and the literal rule fires in every run. Only a randomised arm can compare. |
| 6 | The adjustment is advisory; the router stays the final decision maker. | **VERIFIED** | `bias_tier` is applied before the floor and the ceilings, never to an auto-escalate or triage classification, never up, never two steps (`test_success_bias_seam.py`, 14 seam mutants). |
| 7 | It never overrides an explicit user model choice. | **VERIFIED as a reading; owner may want a stricter one** | In this product a named model is a CEILING, not a pin: `decide` caps the content tier at it and routinely serves something cheaper. The bias can only lower a routed sonnet to haiku; it never raises, a passthrough never moves, `x-router-bypass` never reaches routing, `x-cheaper-layers-off: success_bias` kills it per request. Whether naming a model should pin it is the owner's call (decision 3). |
| 8 | All bias changes are logged. | **VERIFIED** | `emit_changes` writes one `layer_events` row per change (basis `bias_change`, idempotent request id). |
| 9 | Savings are attributed separately from routing. | **FALSE as asked; handled by labelling** | This layer changes the model, so `decisions` already prices the downshift as a routing saving. The layer row's dollars (`detail.est_dollars_avoided`) are a SUBSET of that figure and carry `in_routing_savings: true`. `tokens_avoided` is 0 by design: the same tokens go to a cheaper rate. Do not add the two. |

## The trigger, priced by simulation

`scripts/success_bias_sim.py` runs the literal rule (`spec_trigger`: rolling 50, within 3 points, 50 steps in a row) and
the shipped rule (`fold_cell`) over simulated outcomes with assumed success rates. **Simulated, not measured from any
traffic.** 300 runs of 2,000 paired outcomes, seed 11, run 2026-12-24, true success 0.90 for the dearer tier unless
noted. Each cell is the share of runs in which the rule fired (promoted the cheaper tier); sampling error is about
+-1 point near 4 % and +-3 points near 50 %.

| True difference (cheap minus dear) | Literal rule, one-sided | Literal rule, two-sided | Shipped, z 2.326 | **Shipped, z 2.576 (default)** |
|---|---|---|---|---|
| 0.00 (equal) | 100 % | 47.0 % | 88.0 % | **82.7 %** |
| -0.03 (the margin itself) | 100 % | 26.3 % | 8.7 % | **3.7 %** |
| -0.05 | 99.7 % | 15.3 % | 1.7 % | **0.3 %** |
| -0.10 | 75.0 % | 2.7 % | 0 % | **0 %** |
| -0.20 | 1.0 % | 0 % | 0 % | **0 %** |
| equal, dearer at 0.70 | 100 % | 0 % | 53.7 % | **42.0 %** |

* The literal rule promotes a cheap tier that is truly 5 points worse in 99.7 % of runs, and one that is 10 points
  worse in 75 %. The one-sided reading has no statistical content at n=50.
* At the margin itself the shipped rule falsely promotes 3.7 % of runs at z 2.576 (8.7 % at 2.326, which is why the
  default moved up). Two or more points inside the worse side it is 0.3 % or less.
* The price of that safety is sample size. For 80 % power when the two tiers are equal at 0.90, one-sided: about 2,336
  outcomes per arm at a 3-point margin, 841 at 5 points, 211 at 10 points (z 2.576). The shipped rule's median first
  passing look at equal rates came after about 950 outcomes per arm. At a 5-point margin and z 2.576 the equal case
  fires in 100 % of runs and the boundary in 3.7 %, so a 5-point margin is the cheap lever if the owner wants speed.
* These assume independent outcomes. A conversation contributes one observation per arm (`dedupe`), which removes the
  worst correlation but not all of it; real intervals are somewhat wider than simulated.

## Overlap with the retry-rate learning loop (reported, not duplicated)

`docs/learning-loop/2026-12-20-retry-rate-learning-loop-design.md`, phase C (a randomised 5 % downward arm,
`ROUTER_LEARNING_HOLDOUT`) is the same experiment as `explore` here, and phase D (raise a floor) is the opposite
direction: it spends more. Neither is built (no code mentions `ROUTER_LEARNING_HOLDOUT` or `ROUTER_LEARNING_FLOOR`
on `origin/dev`, 2026-12-24). This layer reads only rows whose `arm` is `bias:<cheap>><base>` or `ctrl:<cheap>><base>`;
if phase C lands, its labels must either use the same vocabulary or be read by a second loader, and only one of the
two may randomise a request. The phase B gate (hand labels for `tau`) is a prerequisite for both.

## Decisions for the owner

1. **The experiment's cost** (the design's section 12.3 again): with a validated `tau` and the store on, 5 % of
   eligible conversations are served haiku before any evidence exists. Until this is approved nothing runs: `on` needs
   `CHEAPER_SUCCESS_BIAS_TAU` and `ROUTER_LEARNING=record`, and `tau` needs the phase B gate.
2. **The margin**: 3 points (as specified) needs about 2,300 labelled conversations per arm per cell; 5 points about
   840; 10 points about 210. Left at 3.
3. **Whether naming a model should pin it** (premise 7). Today it does not; it is the ceiling.
4. **Dollars in the ledger**: `layer_events.dollars_avoided` is computed from `tokens_avoided`, so this layer's figure
   lives in `detail`. A caller-valued dollar argument on `record_layer_event` (a `metrics.py` change, shared file, not
   made here) would make it queryable.

## Defaults (`Params`)

`margin` 0.03, `window` 50, `z` 2.576, `min_n` 50, `horizon` 2000, `step` 0.10, `decay` 0.05, `cap` 0.50, `explore`
0.05, `stale_days` 14, `tau` None. These are the module's own constants; none has been validated on real traffic.

## What is live (2026-12-21)

The owner lifted board hard rule 1 (one owner of the decide path) for this seam, and it landed on `dev`.

- **`router.decide(..., *, bias_tier=None)`.** Keyword-only, default None. None, or any value that is not a tier
  name, is a no-op. A tier exactly one step below the content tier is taken as the content tier only when the content
  tier came from the heuristic cascade (no triage verdict) and is not an auto-escalate classification. It is applied
  after `effort` is fixed and before the floor, so `min_tier`, the requested-model cap, the vendor guard and the dollar
  ceiling all still apply after it. It can never raise a tier or move two steps.
- **`success_bias.seam(...)` in the `/v1/messages` handler**, in place of the bare `decide` call. It computes the
  unbiased decision once, with exactly the arguments the handler used before, and serves it whenever the layer is
  off, in shadow, ineligible, in the control arm, unarmed or faulty. A fault in the layer (the mode read included) is
  counted in `success_bias.COUNTERS["errors"]` and serves the unbiased decision; only an exception from `decide` itself
  on the unbiased call propagates, as it did before.
- **Labelled arms.** The handler passes the plan's arm label to `learning_store.observe_request(arm=)`, written to the
  existing `arm` column on the turn's first hop. An unlabelled turn uses the INSERT statement it always used. A database
  created by a schema without `arm` gets the column added on open (`LearningStore._migrate`); if that ever fails, the
  unlabelled path still records. With `ROUTER_LEARNING` off nothing is opened or written.
- **The ledger.** `success_bias.post_usage` writes one `layer_events` row per eligible request after the response, with
  `tokens_avoided` 0 and a labelled gross dollar estimate in `detail`. The estimate is a SUBSET of the routing
  ledger's saving for the same request (the downshift is also priced there), marked `in_routing_savings: true`:
  never add the two.
- **The Features tab.** The row is `wired=True`, states off/shadow/on, so the Features API accepts a switch for it.

Defaults: off. Off is a byte-identical no-op: one `decide` call with the same arguments, `arm=None` to the store (the
old statement), no ledger row and no counter.

## Which requests it can change when switched on

All of these must hold for a request to be served a different model:

1. `CHEAPER_LAYER_SUCCESS_BIAS=on` (environment or Features override), not killed by `CHEAPER_LAYERS_DISABLE` or the
   `x-cheaper-layers-off` header.
2. `CHEAPER_SUCCESS_BIAS_TAU` set to a number in (0, 1] and `ROUTER_LEARNING=record` (the learning store open). Without
   either, `on` serves the unbiased decision and says why (`proxy_not_validated`, `no_learning_store`).
3. An Anthropic `/v1/messages` request that reached routing: not `x-router-bypass`, not an unparseable body, not a
   Meta-named model. `/v1/chat/completions` and every other route are never touched.
4. The unbiased decision is a routed tier above haiku. With the shipped cascade an opus content tier is always an
   auto-escalate one, so in practice only a **sonnet** decision (two or more moderate signals, no hard signal, the
   caller's model at or above sonnet, `min_tier` haiku) can move, and only to **haiku**. A passthrough, a triage verdict
   (`ROUTER_MODE=triage`) or an auto-escalate request never moves.
5. The latest human turn's task class is `summarize`, `explain` or `review`; never `code_fix`, `code_gen`, `default` or
   unknown.
6. A haiku model is configured and differs from the sonnet model, and `decide` itself accepts the advice (the probe call
   returns haiku).
7. The conversation's hash falls in the bias arm: 5 % of eligible conversations before any evidence (`explore`), up to
   50 % (`cap`) after passing looks. Every hop and turn of one conversation lands in the same arm.

In `shadow` the same eligibility is computed and counted, the unbiased decision is always served and no arm label is
written.

## Evidence (2026-12-21)

- Seam tests: `test_success_bias_seam.py`, known-answer tiers derived by hand (see its docstring), including an off
  parity grid of 936 inputs (13 texts x 6 requested models x 3 configs x 4 triage values) each called with five
  non-tier advice values.
- Off parity against the previous code: every string literal in the router test files, crossed with 7 requested
  models, 3 configs and 4 triage values, compared `origin/dev`'s `decide` (at `b1fd367`) with this branch's `decide`,
  field by field (tier, model, reason, vendor, rung, effort), and also against `bias_tier=None` passed explicitly.
  Result: 1,156 texts, 97,104 comparisons, 0 differences.
- Negative controls: `scripts/success_bias_seam_mutants.py` breaks 14 guard lines in a scratch copy (the `not hard`
  and triage exclusions, the one-step rule, the floor order, the seam's fault handling and memo, the shadow and
  critical-class guards, the store's migration and unlabelled statement, and the handler's two wiring points); each
  named test went red and each clean copy was green.

## Honest limits

- The thresholds are placeholders: margin, window, z, step, decay, cap and explore are the module's constants, not
  tuned on anything.
- The outcome proxy (retry similarity `sim_next` against `tau`) is unvalidated; the phase B gate that would validate a
  `tau` has not run.
- There is no real-traffic data: no learning store with labelled arms exists on any machine, so no saving and no
  quality effect is measured. The per-request dollar figure is a gross estimate (same usage priced at the base model).
- With a validated `tau` and the store on, 5 % of eligible conversations are served haiku before any evidence exists.
  That is the experiment's cost and it is why `on` requires all three settings.

## Verification (2026-12-24, at `83946430`)

2,756 tests passed over the lane files; 14 of 14 seam mutants and 22 of 23 library mutants were caught. The survivor,
"old evidence never ages out", was a weak test (the verdict is the same without trimming); it now reads the window.
