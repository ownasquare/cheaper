# Baseline run bundle, schema v1 (the contract between the runner (A2) and the analyzer (A5))

A bundle is a directory: `manifest.json`, `runs.jsonl`, `calls.jsonl`, `plan.json`. All content-free: ids, enums, integers, timestamps.
No prompt or response text, no tool names or arguments, no file paths, no keys.

`manifest.json` (hashed, canonical JSON with sorted keys, sha256 hex, called `manifest_sha`):
`schema` 1; `created_at`; `purpose`; `features` [{id, why}] (the shortlist); `tasks` [{task_id, family, grader, expected_features}];
`arms` [{arm, kind: direct|gateway_neutral|aa|feature_on|shadow_check|negative_control|bundle|known_harm, features_on:[], features_shadow:[]}];
`repetitions` int; `seed` int; `model_id` (a catalog id, never invented); `harness` ("scripted-messages-driver" or the real harness name);
`harness_version`; `gateway_code_sha`; `catalog_sha`; `primary_metric` "billed_usd_per_success"; `quality_margin_pts` 10; `thresholds` {alpha, power, null_band};
`analysis_sha` (git sha of the analysis script); `stopping_rule`; `cap_usd`; `max_runs`; `max_calls`; `max_turns`.

`runs.jsonl` one row per run:
`run_id`, `manifest_sha`, `arm`, `task_id`, `rep`, `block`, `order` (position inside the block), `seed`, `started_at`, `ended_at` (epoch s), `gateway_sha`,
`harness_version`, `model_id`, `served_model_id` (what the provider reported), `n_calls`, `n_turns`, `n_tool_errors`, `stop_reason`, `success` (bool),
`grader_exit` int, `wall_ms`, `ttft_ms_median`, `tokens` {`in`, `out`, `cache_read`, `cache_c5`, `cache_c1`} (provider-reported usage, summed over the run's calls,
parsed from the harness transcript or the fake provider log for EVERY arm), `gateway_tokens` (same keys, from the gateway rows; null for the direct arm),
`feature_est_tokens` {feature_id: {`in_tok`,`out_tok`,`cache_read`}} (sum of the layers' own estimates for that run; null for non-gateway arms),
`routing_neutral_frac` (share of gateway calls with served == requested model), `cold_nonce` (the arm-independent run nonce), `exit_status` ("ok"|"aborted_cap"|"error").

`calls.jsonl` one row per provider call: `run_id`, `call_idx`, `request_id` (provider id), `ts`, `status`, `tokens` {same keys}, `t_first_ms`, `t_total_ms`, `stop_reason`.

`plan.json` (written by a dry run): per arm and task the number of runs, calls per run (assumed), input and output token estimates labelled estimates, the
priced total through the repo pricing catalog at the manifest's `model_id`, the proposed cap, the total call count.

Dollars are never stored in `runs.jsonl`: the analyzer prices tokens with the pinned catalog at analysis time (`pricing.cost_of_model`, `catalog_sha` recorded).

---

## Analyzer notes (A5; how `scripts/baseline/baseline_analyze.py` reads the contract)

Everything above this line is the contract as the runner (A2) received it. What follows is how the analyzer interprets it, so the
two sides can be checked against each other. Where a rule is a choice the contract left open, it says so.

- **Manifest hash.** `manifest_sha` is the sha256 hex of the manifest as compact canonical JSON (`json.dumps(sort_keys=True,
  separators=(",", ":"))`, UTF-8). The analyzer also accepts the spaced form (`", "` and `": "` separators) and ASCII-escaped
  variants, and reports which one matched, because the contract does not fix the separators. Every run row must carry the hash of the manifest
  in the bundle: a changed manifest is `manifest_hash_mismatch`, rows stamped by another manifest are `rows_from_other_manifest`, a pre-registered
  hash passed with `--expect-manifest-sha` that is not the manifest's is `expected_manifest_sha_mismatch`.
- **Token classes.** `tokens.in` is the fresh (uncached) input; `cache_read`, `cache_c5` and `cache_c1` are disjoint from it and from each other
  (the provider usage meaning). The analyzer prices the five classes separately with `pricing.cost_of_model` (`in_tok`, `out_tok`, `cache_read`,
  `cache_create_5m`, `cache_create_1h`) at the run's own UTC day. A run, a gateway vector or a call row missing any of
  `cache_read`, `cache_c5`, `cache_c1` (absent or null) refuses the whole bundle (`missing_cache_split`): no cost claim is made without the cache split.
- **What is priced.** `served_model_id` (what the provider billed), falling back to the manifest `model_id` only when the row has none. A model the catalog
  cannot price refuses the bundle (`unpriceable_model`); a completed run priced at zero or less refuses it (`nonpositive_cost`).
- **Arms the analyzer needs.** Exactly one `gateway_neutral` arm (A1, the paired control for everything) or the bundle is refused (`no_baseline_arm`).
  The instrument checks need a `direct` arm (A0), an `aa` arm (A2) and a `known_harm` arm (H); without one the report is `instrument_invalid` (the check
  is `missing`, never skipped). `shadow_check`, `negative_control` and `bundle` arms are optional. A `feature_on` arm must switch exactly one feature on, and
  that feature must be on the manifest shortlist.
- **Pairing.** A block is one run per arm for the same `(task_id, rep)`. The analyzer pairs by that key, not by `block` or `order`. Only runs with
  `exit_status == "ok"` are analysed; a pair with an incomplete side is dropped from that comparison and counted. `(arm, task_id, rep)` and `run_id`
  must be unique (`duplicate_run`).
- **calls.jsonl.** Required for every run with `n_calls > 0`. The first call of a run (lowest `call_idx`) is the cold start, the rest the steady state; the
  call rows must also sum to the run's `tokens` within the reconciliation tolerance (a check, not an assumption).
- **Per-feature risk class (the contract has none).** The analyzer reads an optional `risk_class` on a manifest `features` entry
  (`lossless_rewrite`, `lossy_rewrite`, `output_shaping`, `param_change`, `routing`, `observer`, ...), else a `--risk-classes` JSON file `{feature_id: class}`,
  else `unknown`. `lossy_rewrite`, `output_shaping`, `param_change`, `routing` and `unknown` carry the quality gate; unknown is gated on purpose.
- **Estimates.** `feature_est_tokens[feature_id]` of the feature arm is the layer's own estimate; its sum over `in_tok`, `out_tok` and `cache_read` is the
  denominator of the calibration ratio, and a positive value on the feature's designed tasks is the positive control.
- **Nonce.** `cold_nonce` should differ for every run (duplicates warn: a shared nonce would let one arm warm another's cache prefix).
- **Catalog.** `catalog_sha` is compared with the analysis catalog digest (`pricing.catalog_status()["digest"]`, with or without the `sha256:` prefix, at
  least 12 hex characters to match); a difference warns, and invalidates the instrument only under `--strict-catalog`.
- **Thresholds.** `alpha`, `power` and `null_band` (a relative band, `0.05` is plus or minus 5%) come from the manifest `thresholds`; `quality_margin_pts` is the
  non-inferiority margin in percentage points. `cache_share_tol` (optional, default 0.05, absolute) is the largest allowed difference between A1 and A2 in the
  cache-read share of the input side (`cache_read` over `in` + `cache_read` + `cache_c5` + `cache_c1`); a larger difference is `instrument_invalid`.

### Protocol additions from the design critic (the analyzer reads these; the runner has to write them)

- **Intention to treat and re-runs.** Every started run is a row. A run that was started again after an infrastructure failure keeps its row and gets
  `attempt` 1, 2, ... (default 1) and, on every superseded attempt, `infra_code` (a code listed in the manifest `infra_rerun_codes`, default none); the
  re-run carries the same `seed`. The last attempt is the one analysed; superseded attempts stay in the spend and the report. A superseded attempt with an unlisted
  code, another seed or a gap in the attempt numbers refuses the bundle (`rerun_not_allowed`). A run aborted at the cap keeps `exit_status` `aborted_cap`
  and stays in the report. A block (the same `task_id` and `rep` across every arm) in which any arm has no completed run is dropped whole from every comparison.
- **Manifests register.** `docs/attribution/baseline-manifests.json`, committed before the first call:
  `{"schema": 1, "manifests": [{"manifest_sha", "registered_at" (epoch s), "label", "status" ("registered", "started", "completed" or "aborted"),
  "spend_usd" (number or null)}]}`. The analyzer needs it (`--manifests-register`, else this path when it exists), requires this bundle's `manifest_sha` to be
  listed with `registered_at` not after the first run's `started_at`, lists every started manifest with its spend, and adds this bundle's own priced spend.
- **Per-feature manifest fields (optional).** `risk_class` and `prefix_edit` (`tools`, `system` or `none`) on a `features` entry. A prefix edit is
  judged on billed cost only.
- **Cold-cache isolation.** The runner puts a per-run nonce at the start of the system prompt (not the first user message, which would leave tools and
  system shared across arms). The analyzer cannot see prompts: it checks only that nonces are unique per run (a warning) and that A1 and A2 agree on the
  cache-read share (required).
- **A0.** The direct arm has one usage source (transcript or driver log) and null `gateway_tokens`; the report states it and never calls it reconciled.
