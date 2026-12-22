# Baseline analysis (work package A5): the analyzer for the real-Claude run bundle

Date 2026-12-21. Status: built and tested on synthetic bundles only. No real run exists, no model was called, nothing was spent.
Spec: design-final section 13.2 items 8 to 17 (the analysis half), section 8.8 (statistics), section 7 (evidence contract), section 8.4 (lab
overlay), and the design critic's baseline-protocol changes (intention to treat, manifests register, cache-share check, prefix edits, lab wording).

## What it is and why it exists

`scripts/baseline/baseline_analyze.py` turns a run bundle (schema: `docs/attribution/baseline-bundle-schema.md`) into a report and a
`feature_evidence_lab.json`. It is deterministic (no model, no network, no clock; the same bundle, parameters and seed give the same bytes), stdlib
only, and it prices tokens at analysis time with `cli/assets/gateway/app/pricing.py` (`cost_of_model`, imported by path, catalog digest recorded). It
is tested before any spend because a wrong analyzer is how an agent "confirms" a saving that is noise, or misses a feature that costs money.

## How to run it

    python3 scripts/baseline/baseline_analyze.py <BUNDLE-DIR> --manifests-register <REGISTER-JSON> --out <OUT-DIR>

Options: `--seed N` (default the manifest seed), `--bootstrap N` and `--permutations N` (10,000 each), `--reconcile-tol X` (0.02),
`--neutrality-min X` (0.99), `--risk-classes FILE` (`{feature_id: class}` or `{feature_id: {risk_class, prefix_edit}}`), `--expect-manifest-sha HEX`,
`--strict-catalog`, `--pricing PATH`, `--summary` (text instead of JSON). Without `--out` the report goes to stdout. Exit codes: 0 a report was
issued, 3 `instrument_invalid` (no feature label is issued), 2 refused or bad input.

## What it does, in order

1. **Refuses** a bundle it must not analyse, naming why and making no cost claim: unknown schema, a manifest whose hash is not the one on the rows,
   rows from another manifest, a pre-registered hash that differs, any run, gateway vector or call row missing the cache split (`cache_read`,
   `cache_c5`, `cache_c1`), duplicate runs, an unlisted re-run, no A1 arm, an unpriceable model, calls missing or orphaned.
2. **Instrument checks first.** Required: A0 versus A1 within noise, A2 versus A1 inside the null band (a relative band from the manifest), the
   known-harm arm H cost ratio above 1 with its 95% interval above 1, provider usage versus gateway rows within tolerance, call rows versus run
   totals, routing neutrality at least 99% per arm (and the served model equals the requested one), shadow arms and the negative control inside the
   null band, A1 and A2 with the same cache-read share (tolerance 0.05, absolute), and the manifest hash present in the committed manifests register
   with a registration time before the first call. A missing arm or register is `missing`, never skipped. Advisory (warn): unique cold nonces, run
   completeness, catalog digest equal to the manifest's (required under `--strict-catalog`). Any failed required check makes the report
   `instrument_invalid`, every feature `not_issued`, and the lab file carries no records.
3. **Intention to treat.** Every started run is counted in the spend and listed (aborted runs stay in the report as aborted). A block (task, repetition)
   is analysed only when every arm completed it; an incomplete block is dropped whole from every comparison, not pairwise. A re-run (`attempt`
   above 1) is allowed only when the superseded attempt carries an `infra_code` listed in the manifest `infra_rerun_codes` and has the same seed;
   superseded attempts stay in the report and the spend.
4. **Per feature, against A1, paired by task.** Billed cost per block: the log ratio of each block, mean over blocks (ratio of geometric means),
   a studentised cluster bootstrap over tasks (interval and primary p), a sign-flip permutation test over blocks (second opinion), Holm across the K
   feature arms (the family counts every feature arm, including one that fails its positive control). Cost per successful task (total billed over total
   successes) with a cluster bootstrap interval, success rate with Wilson, the difference with Newcombe, the non-inferiority gate at the manifest margin for
   `lossy_rewrite`, `output_shaping`, `param_change`, `routing` and `unknown`, the calibration ratio (measured token delta over the sum of the feature's own
   estimates, flagged `overstated` under 0.5 and `understated` over 1.5), cold-start (first call) and steady-state reported separately, and sizing
   (`pairs_for_10_pct`, `pairs_for_5_pct`, minimum detectable saving).
5. **Label**: `confirmed`, `inconclusive`, `contradicted`, `lab_net_negative`, `fails_positive_control` (or `not_issued`). `confirmed` needs the bootstrap
   Holm p at most alpha AND the permutation Holm p at most 2 x alpha AND a cost saving AND cost per success not increased. `contradicted` is the same test with a
   cost increase. `lab_net_negative` is a significant saving whose quality gate failed. A null result says "no cost saving larger than X% and no cost increase
   larger than Y% (95% interval); minimum detectable saving Z%", never "no effect".
6. **Lab file** (`feature_evidence_lab.json`, one record per feature plus `bundle`): label, overlay hint (`lab_effective`, `measured_small`,
   `no_detectable_effect`, `lab_net_negative`), cost ratio and saving with intervals, Holm p-values, calibration ratio and flag, quality gate and lower bound,
   positive control, run id (`lab-` and the first 12 hex of the manifest hash), `module_digest: null` (the slot the lab packager fills), `judged_on`, and the
   scope: the wording "on lab tasks built to trigger it, not on your traffic" with the share of lab tasks where the feature did not fire.
7. **Prefix edits.** A feature whose manifest entry (or risk file) says `prefix_edit` `tools` or `system` is judged on billed cost only: its calibration
   is not computed (`flag: billed_cost_only`) because a token delta says nothing about billed cost when an edit turns cache reads into cache writes.
8. **A0** has a single usage source (the harness transcript or driver log); the report says so on the arm and does not call it reconciled.

## Decisions I made where the spec left room (the owner may overturn any)

- **Decision rule.** The spec names the bootstrap as primary and the permutation as second opinion. Requiring both at alpha measured 2.7% to 3.2% false
  positives at 16 tasks, under the 3.5% floor of the spec's own band. The rule is bootstrap p at alpha and permutation p within 2 x alpha (`concordance`).
  Measured size of that rule: 4.17% over 6,000 seeded datasets (the first 2,000 happened to give 2.95%, which is why the simulation uses 4,000).
- **Quality gate.** The gate passes when the Newcombe lower bound of (feature minus A1) is above minus the margin. With 36 pairs it cannot pass at p 0.9
  (about 252 runs per arm are needed). A gate that fails carries `evidence`: `inferior` (upper bound below the margin) or `not_shown`. Both give
  `lab_net_negative` when the saving is significant, as design section 12 says; design section 8.4 then makes that a sunset candidate, so the owner may
  prefer to read `not_shown` as inconclusive. The record carries the field so a reader can.
- **Unknown risk class is gated** (the bundle has no risk class; absent one is `unknown`).
- **A/A and A0 "within noise"** mean the point estimate of the cost ratio is inside plus or minus the manifest `null_band` (not that the interval contains 1).
- **Pairing key** is `(task_id, rep)`; `block` and `order` are not used.
- **The register is required.** The runner (A2) owns writing `docs/attribution/baseline-manifests.json`; its format is in the schema doc.

## Files

`scripts/baseline/baseline_analyze.py` (analyzer), `scripts/baseline/mutate_baseline_analyze.py` (mutation driver, 27 mutants, each must turn its named tests
red; it hashes the analyzer before and after), `cli/assets/gateway/tests/test_baseline_analyze.py` (known answers, refusals, instrument, features, label
rules, intention to treat, register, lab scope, determinism, command line, seeded simulations), `docs/attribution/baseline-bundle-schema.md`, this file.
Nothing else in the repository imports the analyzer; it imports `pricing.py` read-only, so a change to `cost_of_model`'s signature breaks it (a pricing
test in the module pins the five token classes).

## Measured (this Mac, Python 3.11.0, synthetic data: 16 tasks x 3 repetitions, task scale sd 0.6, run noise sd 0.10, 199 resamples)

| Simulation | Result |
|---|---|
| Null, no effect, equal success (4,000 datasets) | 3.90% flagged over the first 4,000 (6,000: 4.17%, SE 0.26%); band 3.5% to 6.5% |
| Null with random success rates (500) | 3.6% (the cost-per-success guard only removes savings) |
| Planted 20% saving, K = 4 with Holm (400) | found in 99%; false positives among the 3 null features 1% |
| Planted +10% cost | `contradicted` in 99%, never `confirmed` |
| Planted quality drop (90% to 50%, lossy, 20% saving) | `lab_net_negative` in 100% of 100 |
| Four null features (500) | family-wise error 1.8% with Holm (the drop-Holm mutant is a named test target) |
| Default 10,000 resamples | planted 4 of 4 found; null 2 of 8 flagged (small sample, see below) |

Heavy-run record (local lane, one request each). Request 2 ran the whole test file at the 2,000-dataset size: 82 passed, 1 failed ("1 failed, 82 passed in
36.63s"), the failure being the null false-positive rate of 2.95% over the first 2,000 seeds, under the 3.5% floor; its other simulation lines are the numbers in
the table above (the same seeds). The same request ran the mutation driver: "control: ran 31 of 31 named tests, failed []", "27 mutants, 0 survivors", original analyzer
sha256 c0e75985b0c5 unchanged. The cause of the miss was the simulation size, so the test now runs 4,000 datasets (3.90% in a direct measurement over the same
seeds). Request 3 reran the whole file at that size: "83 passed in 155.40s", with the line `SIM null_false_positive {"datasets": 4000, "rate": 0.039,
"resamples": 199}`; the other simulation lines were identical to request 2.

## Not verified

- No real bundle has been analysed; A2's runner output has not been read. The schema doc lists every reading I made of its contract.
- The simulations use lognormal synthetic costs, so they show the arithmetic is right, not that real Claude costs behave so.
- The size at the default 10,000 resamples was measured on 300 datasets (2.0%) and 8 (2 flagged); the 4,000-dataset test runs at 199 resamples.
- `catalog_sha` format, the `infra_code` and `attempt` fields, the register format and `risk_class` and `prefix_edit` in the manifest are my reading, to be matched by A2.
- Python versions other than 3.11 may draw different random streams, so the report bytes would differ (the labels should not).
- App Development Mandate: Speed: 14 s for four features and nine arms (384 runs, 1,152 calls) at the default 10,000 resamples, 0.02 s at 400 (one synthetic bundle, not a real one), Reliability: fails closed on
  refusals and unknown arms, Consistency: one pricing function and one decision helper, Redundancy N/A (an offline script).
