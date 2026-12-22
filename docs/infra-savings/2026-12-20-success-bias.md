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
   `window` of 50 looks, `z` 2.326, `min_n` 50. `scripts/success_bias_sim.py` prices the literal rule.
4. Observational rates are confounded (the cascade already sends easy work to the cheap tier), so only a randomized
   comparison can say. A fraction of eligible requests is served the cheaper tier, chosen by a hash of (conversation,
   cell); rows without an `arm` label are never read.

## Defaults (`Params`)

`margin` 0.03, `window` 50, `z` 2.326, `min_n` 50, `horizon` 2000, `step` 0.10, `decay` 0.05, `cap` 0.50, `explore`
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
  `tokens_avoided` 0 and a labelled gross dollar estimate in `detail`. It is never added to routing savings.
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
