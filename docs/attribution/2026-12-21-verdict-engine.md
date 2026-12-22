# Feature Evidence, work package A1: the pure verdict engine and its inputs (2026-12-21)

Status: built on branch `wt/fe-a1-verdict`. Spec: the Feature Evidence final design (scratch file `design-final.md`, sections 5.6, 7 and
8) with its executable prototype, as changed by the design critic. Frozen rules: `docs/attribution/policy-v1.md`. Nothing here calls a
model, a provider or a network; every module is pure and imports nothing from `app`, `router`, `store` or `metrics`.

## What and why

The Feature Evidence build answers, per token-saving feature, "did it fire, did it help, should it be switched off" from counts, never
from chat content. This package is the part with no gateway state: the verdict function and the static inputs it needs. The capture
funnel and the report (the parent's packages) call these functions; none of them touches a database, a header or a request.

## Files

| File | Role |
|---|---|
| `cli/assets/gateway/app/feature_verdict.py` | `verdict(inputs, policy)`, `rank(rows, profile)`, thresholds and their env overrides, closed vocabularies, fixed wording |
| `cli/assets/gateway/app/attribution_value.py` | `value_interval(model, day, token_class, est_tokens, stored_dollars, basis)`, `invariant_ok`, `sum_intervals`, `spend_fraction` |
| `cli/assets/gateway/app/attribution_classes.py` + `skip_reasons.json` | `feature_traits`, `token_class`, `skip_class`, `normalize_reason`; every class DERIVED from `features.FEATURES` and `layer_catalog` |
| `cli/assets/gateway/app/attribution_harness.py` + `harness_ua.json` | `classify_harness(user_agent, x_cheaper_source)`; names come from `brand.py` and `brand_registry.json`, never from a second table |
| `cli/assets/gateway/tests/test_feature_verdict.py`, `test_attribution_value.py`, `test_attribution_classes.py`, `test_attribution_harness.py` | known answers, boundaries, totality grids, probes, negative controls |
| `cli/assets/gateway/tests/attribution_classification_survey.tsv` | the survey's per-feature table, the CHECK for the derivation (compared by id) |
| `scripts/mutate_feature_verdict.py` | 66 mutants of the four modules applied to COPIES; each must turn a NAMED test red |

Shipping: `cli/package.json` `files` carries `assets/gateway/app/*.py` and `assets/gateway/app/*.json`, so the four new modules and both
data files ship with no list edit; `app._code_sha()` and `freshness.js` (`GATEWAY_CODE = /^app[/\\][^/\\]+\.(py|json|html)$/`) hash every
`.py`, `.json` and `.html` in `app/`, so a stale gateway is detected for the new files too (READ both).

## Public signatures

    feature_verdict.verdict(inputs=None, policy=None) -> {code, family, action, confidence, sunset_candidate, sunset_blockers,
                                                          reasons[{code, text}], label, progress}
    feature_verdict.rank(rows, profile="balanced") -> {profile, ids[], excluded[{id, reason, code}]}
    feature_verdict.VerdictInputs(...)  effective_policy(env=None)  policy_problems(env=None)  cp_zero_upper(n)
    attribution_value.value_interval(model, day, token_class, est_tokens, stored_dollars=None, basis=None) -> {lo, hi, status}
    attribution_value.invariant_ok(...)  sum_intervals(list)  spend_fraction(lo_hi_total, billed_dollars)
    attribution_classes.feature_traits(fid) -> {books, trait, risk}      token_class(fid) -> in_tok | out_tok | cache_read
    attribution_classes.skip_class(reason, layer=None) -> plumbing | workload | error | unclassified     normalize_reason(reason)
    attribution_harness.classify_harness(user_agent, x_cheaper_source) -> (harness, src)

## What was read, and what it showed

- `pricing.rates_for` returns dollars per MILLION tokens under `in`, `out`, `cacheRead`, `cacheWrite` (5m) and `cacheWrite1h`; a missing
  cache rate is back-filled from the same model's input rate, so a "missing rate" is an unresolved model. The design flagged the
  cache-write keys UNVERIFIED: they exist. `Metrics.record_layer_event` prices a row on the long-context sheet once the ROW's own tokens pass
  the threshold, and a stratum is a sum of rows, so for the 23 models with a long-context sheet the valuation covers both sheets (the
  invariant test counts 2,656 exact and 1,104 bracketed cases over the catalog, 0 violations).
- The derivation of `books` reproduces the survey exactly (189 / 129 / 19 / 6 / 4 / 2 / 2 at this base) with 0 disagreements by id.
  Overrides (18) cite the emitter file and line; `pre_inject` is blocked because its module-level `pre_forward(**kw)` receives only
  headers, env, session and sink from `layer_catalog._pick`, so `record_event` is None (the survey's claim, now read and probed).
- A real positive-control run of every stage layer (5 bodies, 2 providers, 2 modes) emitted 56 distinct `skip:` reasons; all are
  classified or declared unclassified on purpose, and a test fails when a new one appears. The session-state reasons
  (`first_call`, `first_request`, `warmup`, `warm_no_memo`) are NOT classified: a client whose session id changes on every call would
  show them on every call and read as "the traffic offered nothing" (a false `mismatch` and sunset flag).
- The ledger writer's own default token class is `cache_read`. Self-booking layers are valued at what their site states: `ast_diff`,
  `loop_unroll`, `partial_eval`, `substring_hoist` and `trim` say `cache_read`; `tool_diet`, `incremental_inject` (first-appearance
  row) and the stage's own writer say `in_tok`. A test reads each site. `incremental_inject` also writes a second row under the
  unregistered layer id `incremental_inject_resent` (class `cache_read`), which the report will see in `unregistered[]`.
- `ast_diff`, `tool_diet` and `incremental_inject` ARE reached by the stage: their `pre_forward` or `post_usage` name `record_event`,
  `model` and `request_id`, and their usage guard accepts the stage's normalised usage (`usage_source` None); the four row-blocked
  layers do not (`!= "body"`, or no `record_event` through `**kw`).

## Unverified (stated, not assumed)

- No threshold is calibrated on real traffic; they are PROPOSED starting points, as are `MIN_DAY_CALLS` and the twelve authored labels.
- Of the user-agent rules only `claude-cli`, `cursor` and `testclient` have evidence in this repository's ledger; the others are public
  formats or guesses (`grok`, `pi`) and are marked so in `harness_ua.json`; the header probe will replace the guesses.
- `skip_reasons.json` covers the reasons this reading and the probe reached; reasons built dynamically that were not traced to a line
  (`no_python_fence`, `nothing_to_fold`, ...) and the ambiguous ones are listed as not classified on purpose.
- The observer rule for a clamped `on` was verified by reading 13 modules (markers in `CLAMPED_ON`); a later change to a module that
  drops its marker fails a test, but a new clamping layer is only caught by the wording rule.
- Test results and the mutation run are recorded below when they exist.
