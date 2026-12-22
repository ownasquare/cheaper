# Feature Evidence, work package A1: the pure verdict engine and its inputs (2026-12-21)

Status: built and committed on branch `wt/fe-a1-verdict`. Spec: the Feature Evidence final design (scratch file
`design-final.md`, sections 5.6, 7 and 8) and its executable prototype. Frozen rules: `docs/attribution/policy-v1.md`.
Nothing here calls a model, a provider or a network; every module is pure and imports nothing from `app`, `router`, `store`
or `metrics`.

## What and why

The Feature Evidence build answers, per token-saving feature, "did it fire, did it help, should it be switched off" from
counts, never from chat content. This package is the part with no gateway state: the verdict function and its static inputs.
The capture funnel and the report (built by the parent) call these functions; none of them touches a database, a header or
a request.

## Files

| File | Role |
|---|---|
| `cli/assets/gateway/app/feature_verdict.py` | `verdict(inputs, policy)`, `rank(rows, profile)`, thresholds, closed vocabularies, fixed wording |
| `cli/assets/gateway/tests/test_feature_verdict.py` | the 32 ported known answers plus the zero-bound check, 45 boundary rows, 11 order rows, two totality grids (50,000 samples), wording and policy tests, rank tests |
| `scripts/mutate_feature_verdict.py` | 33 threshold, comparison, ladder-order, totality and wording mutants applied to a COPY; each must turn a NAMED test red |
| `docs/attribution/policy-v1.md` | the frozen thresholds with the reason for each, the ladder, the gates, the limits |

## The verdict function (summary; the rules are in policy-v1.md)

`verdict(inputs, policy=None)` is total: every input yields one of 22 codes in 6 families and the function never raises.
It returns `code, family, action, confidence, sunset_candidate, sunset_blockers, reasons[{code,text}], label, progress`.
`sunset_candidate` is true exactly when `sunset_blockers` is empty. A bad threshold override falls back to the default and is
reported by `policy_problems()`. Unknown enum strings and counts that do not add up never produce a sunset flag.

## How it is proved

- Known answers ported by value from the prototype (`final_proto_check.py`), each run with the DEFAULT policy passed
  explicitly so an ambient `CHEAPER_ATTR_POLICY_*` cannot flip it.
- A boundary table: every threshold is tested on both sides of its line, so `>=` against `>` is a different row.
- Totality: a 30,000-sample grid of consistent counts and a 20,000-sample grid of garbage values and garbage policies; the
  structural invariants (closed sets, key shape, JSON-serialisable, no sentinel echoed, no "saved") hold on all of them.
- Red-green-red: `scripts/mutate_feature_verdict.py` breaks one line in a copy (the original's sha256 is checked before and
  after) and requires the named test to fail; it also requires the unmutated copy to pass them first and the module-identity
  test to pass on every mutant, so a red can only come from the mutation.

## Unverified (stated, not assumed)

- No threshold is calibrated on real traffic; they are PROPOSED starting points.
- Twelve of the 22 labels are authored here (listed in policy-v1.md section 6); the design gives wording for ten.
