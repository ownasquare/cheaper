# Attribution policy v1: the frozen thresholds, the ladder and the sunset gates

Status: implemented in `cli/assets/gateway/app/feature_verdict.py` (`POLICY_V = 1`). Source of the rules: section 7 (evidence
contract) and section 8 (verdict engine) of the Feature Evidence final design (a scratch document,
`design-final.md`, 921 lines; the brief called it "part1/part2" but only that one file exists). Every threshold below is
PROPOSED, not derived from data: no real-traffic layer data existed when it was frozen. They are fixed here BEFORE any real
data is read (evidence-contract rule 12). A change to any number, to the order of the ladder or to the wording bumps
`POLICY_V`, and every stored verdict records the `policy_v` it was computed under.

Nothing in this policy switches anything off. A verdict advises; the Off/Shadow/On control stays the user's.

## 1. Thresholds

Every name is overridable by the environment variable `CHEAPER_ATTR_POLICY_<NAME>`. A bad value (not a number, not a whole
number where one is required, out of range, NaN, infinity, a bool) falls back to the default and is listed by
`policy_problems()` as `{name, problem}` with a closed problem word; the offending text is never echoed. Division-safe
ranges are enforced: a count threshold is at least 1 and a share is in (0, 1], so no override can divide by zero.

| Name | Default | Used by (ladder row) | Why this number |
|---|---|---|---|
| `MIN_FOR_FLAGS` | 50 calls | 6, 7, 8 | Fewer calls cannot show a plumbing, error or silence share; at 50 zero events still allow up to 5.8% (95%). A fixable defect is worth flagging early. |
| `MIN_SEEN` / `MIN_DAYS` | 300 calls / 3 days | 10 | A verdict needs both volume and spread over time, so one busy afternoon is not a verdict. |
| `MIN_ELIG` | 300 eligible calls | 10, 11 to 13 | Exact one-sided 95% upper bound after 0 events in 300 is 0.994%: "under 1%" is the smallest claim worth a sunset flag (299 is the first n under 1%). |
| `SUNSET_DAYS` / `SUNSET_AGE_DAYS` | 7 / 14 days | sunset gate | A week of calendar spread, and two weeks in the current mode, so a layer just fixed or just switched on is not judged on old history. |
| `PLUMB_SHARE` | 0.5 | 6 | Half the calls stopped by a fixable gap means the verdict says nothing about the feature. |
| `ERR_SHARE` | 0.05 | 7 | A layer that fails on 1 call in 20 and falls back is a defect to investigate. |
| `SILENT_SHARE` | 0.5 | 8 | It ran and emitted nothing on half the calls: cannot be told from a silent stand-down. |
| `BOOK_MIN` / `BOOK_GAP` | 10 applied with an estimate / 0.2 | 9 | Ten applications make a gap visible; a fifth unbooked is a booking defect, not noise. |
| `WORK_SHARE` | 0.8 | 12 | Four in five eligible calls offered nothing to act on: "does not match how you use Cheaper". |
| `FIRE_MIN` | 20 applications | 17 | Under twenty applications a value judgement is a guess. |
| `LOSS_ROWS` | 20 booked loss rows | 18 | A pattern of net-loss rows, not one. |
| `SPEND_N` / `SPEND_NEGL` / `SPEND_MARG` | 300 successful calls / 0.1% / 1% | 15, 19, 20 | Judged on the MOST generous valuation (`s_hi`), so a feature is called negligible only when it is negligible at the highest plausible rate. |
| `EFFECTIVE_APPLIED` | 100 applications with `s_lo >= 1%` | 22 | `saving` needs volume and a lower-bound value, never `s_hi` alone. |
| `OVERHEAD_TUNE_MS` / `OVERHEAD_FLAG_MS` | 100 ms / 200 ms p95 | 21 / `slow` reason | Half and all of the 200 ms `LATENCY_BUDGET_MS`. |
| `PARTIAL_PLUMB` | 0.3 | 21 | A third of calls stood down for fixable reasons deserves a tune, not a verdict of failure. |
| `WINDOW_DEFAULT` | `all` (`7d`, `30d`, `90d` allowed) | all | The report window; the ladder itself does not read it. |

`INSTR_V_MIN = 1` is the instrumentation level the sunset flag needs (below).

## 2. The ladder (first match wins; every input reaches exactly one code)

Definitions: `seen = seen_on + seen_shadow`; `plumb = S_plumb + S_unclass` (an unlisted stand-down reason is NEVER workload, it can
only block); `n_elig = seen - plumb - E - M`; `n_fired = A + O_est`, plus `O_zero` for an observer (an observer is class
`row_observation` or trait `observer`). Keying the ladder on `A` alone would mark every shadow-only and observer feature
"never fired" and recommend sunsetting about a hundred layers.

| # | Code | Family | Rule | Action | Confidence |
|---|---|---|---|---|---|
| 1 | `not_wired` | inactive | class `not_wired` | none | none |
| 2 | `routing` | inactive | class `routing_switch` | none | none |
| 3 | `exposure_unknown` | waiting | `seen = 0` and value rows exist | collect_more | none |
| 4 | `never_on` | inactive | `seen = 0`, no rows, state `off` | try_in_shadow | none |
| 5 | `no_traffic` | waiting | `seen = 0`, state `on` or `shadow` | none | none |
| 6 | `blocked_plumbing` | fix_first | `seen >= 50` and `plumb / seen >= 0.5` | fix_plumbing | confirmed |
| 7 | `faulting` | fix_first | `seen >= 50` and `E / seen >= 0.05` | investigate | confirmed |
| 8 | `uninstrumented` | fix_first | `seen >= 50` and `M / seen >= 0.5` | fix_events | confirmed |
| 9 | `booking_defect` | fix_first | class `row_on_apply` or `row_blocked`, `A_est >= 10`, `(A_est - booked_A) / A_est >= 0.2` | fix_booking | confirmed |
| 10 | `collecting` | waiting | `seen < 300`, or `days < 3`, or (`n_fired = 0` and `n_elig < 300`) | wait | none |
| 11 | `shadow_found_nothing` | decide | `n_fired = 0`, `seen_on = 0` | leave_off | confirmed |
| 12 | `mismatch` | decide | `n_fired = 0`, `S_work / n_elig >= 0.8` | turn_off | confirmed |
| 13 | `silent_inert` | decide | `n_fired = 0` otherwise (also reason `possible_defect`) | turn_off | confirmed |
| 14 | `observer_active` | unmeasured | `n_fired > 0` and an observer | none | none |
| 15 | `shadow_would_save` | decide | `n_fired > 0`, `seen_on = 0`, acting: `try_on` when `s_hi >= 1%`, `leave_off` below, `collect_more` when unknown | try_on / leave_off / collect_more | candidate |
| 16 | `unmeasurable` | unmeasured | acting, on, class `counters_only` | make_measurable | none |
| 17 | `collecting` | waiting | acting, on, `A < 20` (reason `few_applications`) | wait | none |
| 18 | `net_negative` | decide | `loss_rows >= 20` and `tok_spent >= tok_avoided`, or a guardrail breach (action `investigate`) | turn_off / investigate | candidate |
| 18b | `unmeasurable` | unmeasured | `A >= 20`, no row 18, `tok_avoided - tok_spent <= 0` | make_measurable | none |
| 19 | `negligible` | decide | `s_hi < 0.1%` with `n_ok >= 300` | turn_off | candidate |
| 20 | `marginal` | decide | `s_hi < 1%` with `n_ok >= 300` | tune | candidate |
| 21 | `tune` | decide | overhead p95 `>= 100 ms`, or `0.3 <= plumb / seen < 0.5` | tune | candidate |
| 22 | `saving` | working | `A >= 100` and `s_lo >= 1%` | keep | candidate |
| 23 | `modest` | working | otherwise (net tokens above 0) | keep | candidate |

Rows 10 and 17 are one code, and rows 16 and 18b are one code, so the closed set is 22 codes in 6 families (working 2, decide 8,
fix_first 4, unmeasured 2, waiting 3, inactive 3). `inconclusive` and a separate `rare` verdict are not in the ladder on purpose.
A feature the system cannot see (a booking defect, counters only, no session id) is never read as one that does nothing.

## 3. Evidence grades

`none` (counts only or no data), `estimated` (a layer's own token estimate, basis stated), `observational` (before and after
across mode epochs, stratified, confounded), `measured` (randomised holdout or paired exact deltas with provider-reported
usage), `lab` (a pre-registered real-model run shipped as data with a module digest; goes stale when the digest differs).
Counting applications is `measured` for the apply dimension even when the value is `estimated`. Grades are never added; routing
savings, layer estimates and measured deltas are never summed; nothing is summed across features. `verdict()` itself returns the
confidence (`confirmed` only when counts alone decide it, `candidate` whenever an estimate is involved, `none` otherwise); the
report layer carries the grade per figure.

## 4. Sunset gates and the one invariant

`SUNSET_CODES = (mismatch, silent_inert, shadow_found_nothing, negligible, net_negative)`. For these the flag needs
`days >= 7`, `age_days >= 14`, `instr_v >= 1` and sound inputs; each missing gate is a closed blocker word (`min_days`, `min_age`,
`instr_v`, `bad_input`). Every other code carries a blocker naming why it cannot be a sunset candidate (`blocked` for the four
fix-first codes, `waiting`, `inactive`, `unmeasured`, `working`, `not_sunset_code`). The invariant, grid-tested on 50,000 samples:

    sunset_candidate  is true exactly when  sunset_blockers == []

The one exception to "needs the gates" is the lab overlay: a pre-registered lab run that found net harm (`lab = "harm"`) sets the
flag on any wired feature regardless of this user's exposure and of the age gate, and says so (`lab_net_negative`). `negligible`
and `net_negative` rest on estimates, so their confidence is `candidate` and the label says "confirm with a baseline run".

`verdict()` receives `instr_v` as an input (default 1). The design says the `instr_v` gate is "enforced at the call site and
tested, not inside `verdict()`"; the work package brief put it inside, and it is inside, as a blocker. The call site (the report)
must pass the real build level.

## 5. Safe handling of bad input (totality)

Every number is coerced (None is 0; a bool, a negative, NaN, infinity, a non-numeric string, a list is 0 and flags the input;
counts cap at 10^12). An unknown `cls` reads as `counters_only`, an unknown `trait` as `observer`, an unknown `state_now` as `on`
and an unknown `lab` is ignored, so no unknown value can produce a saving claim, an "inert" claim or advice to switch anything.
Counts that fail the identities (the outcome counts add up to `seen`, `A <= seen_on`, `A_est <= A`, `booked_A <= A`,
`n_ok <= seen`) keep the ladder's answer but block the sunset flag (`bad_input`, reason `counts_inconsistent`). Nothing
user-supplied is echoed: labels and reasons are fixed templates filled only with numbers computed in the module.

## 6. Wording

Ten templates are the design's (8.6): `saving`, `modest`, `silent_inert`, `shadow_would_save`, `blocked_plumbing`,
`booking_defect`, `unmeasurable`, `never_on`, `collecting`, `mismatch` (whose `{top reasons}` has no source in the inputs, so it
reads "your requests offered nothing for it to act on in X% of eligible calls"; `blocked_plumbing`'s `{reason}` likewise reads
"stood down on X% of calls for fixable setup reasons"). PROPOSED, authored here because the design gives no wording for them:
`not_wired`, `routing`, `exposure_unknown`, `no_traffic`, `faulting`, `uninstrumented`, `shadow_found_nothing`, `observer_active`,
`net_negative` (two forms), `negligible`, `marginal`, `tune`, plus the few-applications form of `collecting` and the lab-harm
headline. The word "saved" never appears (a test scans every label and reason for it), every estimated figure is labelled an
estimate, and the `waiting` family is neutral.

## 7. Ranking lenses

`rank(rows, profile)` is a filter plus a sort, never a composite score, and only for `saving`, `modest`, `tune`, `marginal`
(every other row is returned unranked in `excluded` with a closed reason): `balanced` sorts by `s_lo` then net tokens; `speed`
needs overhead coverage >= 0.5 and p95 <= 20 ms and sorts by net tokens per ms; `quality` keeps risk class `observer` or
`lossless_rewrite`; `cost` sorts by `s_hi` (an upper bound, labelled). A missing figure sorts last and never raises.

## 8. Honest limits (design 8.8; MEASURED arithmetic, assumed coefficients of variation)

Exact one-sided 95% upper bound after 0 events in n eligible calls, `1 - 0.05^(1/n)`: n=20 13.911%, 50 5.816%, 100 2.951%,
200 1.487%, 299 0.997%, 300 0.994%, 500 0.597%, 1000 0.299%. The two-sided Wilson bound crosses 1% only at n=381, a stricter
variant the owner may choose. One user's field A/B (about 264 chats, 50/50) can resolve only very large effects: 17.2%, 34.5%
and 51.7% at cv 0.5, 1.0 and 1.5; a 10% holdout needs 57.9% at cv 1.0. So the field verdict answers "does it fire on my traffic,
at what latency, is anything alarming"; "does it work" is answered only by pre-registered real-model lab runs. A null result is
"no effect larger than X (95%)", never "no effect". The thresholds are starting points chosen so a feature on for a week of
ordinary use reaches a verdict; re-calibrate after the first 1,000 real calls with features on or two weeks of dogfood.
