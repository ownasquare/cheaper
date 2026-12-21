# success_bias: success-rate model preference (library only, not wired)

Feature row `success_bias` (`features.py`), module `cli/assets/gateway/app/success_bias.py`, tests
`cli/assets/gateway/tests/test_success_bias.py` (50 test functions), simulation `scripts/success_bias_sim.py`.
This page is the doc the Feature row has pointed at since the layer first merged; it was never committed, and
`test_every_doc_path_in_the_registry_exists` found it missing on 2026-12-21.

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

## Status, stated plainly

- The layer is `live=True, wired=False`: a library with no caller. The seam that would call it is a patch to the
  `decide` path (`router.py` and `app.py`), which the alignment board's hard rule 1 reserves for the router row's owner.
  The branch `success-bias-patch` carries it and is deliberately not merged.
- The Features API therefore refuses a switch for it with `not_wired` (409). No saving is measured; shadow mode would
  only count eligible requests.
- The module's test docstring names `scripts/success_bias_mutants.py` as the red-green-red check for each guard. That
  script is not on `origin/dev` as of 2026-12-21, so the guards have tests but no recorded mutation run.

## Open before this layer can be switched on

1. The decide-path owner applies the seam patch from `success-bias-patch`.
2. An operator validates an outcome threshold and sets `CHEAPER_SUCCESS_BIAS_TAU`.
3. The mutation script is restored or rewritten and run against the guards.
