# Baseline harness (runner side), 2026-12-21

Work package A2 of the Feature Evidence build. Built so it can be self-tested with a LOCAL FAKE PROVIDER and so that it spends nothing until the owner
approves. How to run each tier: `baseline-protocol.md`. Estimates: `baseline-cost-estimate.md` (generated). The bundle it writes is the contract with the
analysis (A5): `manifest.json`, `runs.jsonl`, `calls.jsonl`, `plan.json`, all content-free.

## Why it exists

`value: estimated` becomes `measured` only against a real baseline. The protocol (design section 13) needs a harness that can run the same fixed tasks under
many arms, price every call from provider-reported usage, and refuse to spend by accident. The real Claude Code binary is NOT launched; the harness is a
scripted Messages driver, so a run is exactly reproducible. Every fence is a function that decides before a socket exists, and every fence has a test and a
planted defect that turns the named test red.

## Files (all under `scripts/baseline/`, stdlib only; the tests import them by path)

| file | what it is |
|---|---|
| `fake_provider.py` | the loopback Anthropic-compatible fake: JSON and SSE, `request-id`, usage with the cache split from a simulated prefix cache, planted latency, a content-free log |
| `fx_text.py`, `baseline_fixtures.py` | seeded synthetic text; 16 versioned fixtures in 5 families with deterministic graders; the fake's per-task pass or fail plans |
| `baseline_replay.py` | T-replay: replays every fixture's bodies through the gateway's own `more_layers.apply_more` in a sandbox subprocess (positive control, shadow byte equality, control quietness, prefix-change flag) |
| `baseline_manifest.py` | build, validate, canonical-hash and freeze the manifest; a changed manifest is refused |
| `baseline_plan.py`, `baseline_tiers.py` | arms (K + 8), cyclic Latin-square blocks from the seed, pilot sizing, feature ranking, tier definitions |
| `baseline_fences.py` | the pure fence functions: loopback check, flags, the only socket opener, the 80% cap guard |
| `baseline_driver.py` | the scripted driver: nonce, tool loop, SSE parse, per-call usage |
| `baseline_sandbox.py` | per-run sandbox env (own HOME and every Cheaper store path), the sandbox gateway process, the arm H pad proxy, read-only gateway rows |
| `baseline_exec.py` | the executor: per-arm keys, the fail-closed meter, per-run kills, ceilings, error codes, bundle rows |
| `baseline_summary.py`, `baseline_register.py` | cache split per arm, the A1/A2 instrument check, intention to treat; the git-verified manifest register |
| `baseline_prices.py`, `baseline_cost_estimate.py`, `baseline_runner.py` | the pinned catalog and the cheapest-model rule; the estimate document; the CLI |
| `baseline_mutation_check.py` | red-green-red: 25 planted defects, each must turn its named test red |

Also `docs/attribution/baseline-manifests.json` (the register; empty: nothing is authorised) and `cli/assets/gateway/tests/test_baseline_runner.py` (56 tests).

## What was measured offline (observed, with the fake provider, no spend)

* The positive control: all 16 fixtures pass. Each designed feature fires on its fixture, `shadow` changes no byte on any of them, and the two control tasks are
  quiet with all 328 wired layers on at once.
* The smoke run (8 runs, one per arm kind) and the pilot plan (48 runs, 120 calls, run through per-run sandbox gateways) both exit 0. A1, A2, N, S and A0 report the
  same tokens, F_k fewer, H more by the planted pad, and `hoist` produced a non-zero cache split (a write, then reads) inside one run through a sandbox gateway.
* The layer's own estimate for `nonllm_compress` on `tr-log-01` was 1,276 input tokens against a measured 1,296 fewer in the fake: a calibration ratio near 1 on the
  fake only. It says nothing about a real tokenizer.

## Findings the parent should know

* A nonce in the first user message does NOT isolate runs: the cached head (tools, system) stays shared. The nonce now opens the system prompt.
* The runner writes what the analysis (A5, `baseline_analyze.py`) reads from the critic's protocol additions: `attempt` and `infra_code` on every run row, the
  manifest `infra_rerun_codes`, `features[].prefix_edit` (`tools`, `system` or `none`, measured by the replay: `hoist`, `delta`, `synonym_compress` and `url_short` edit the
  system, so they are judged on billed cost only) and `risk_class` (`observer` for the negative control), `thresholds.cache_share_tol` (ASSUMED 0.05; the analysis reads
  the same key) and a register entry `{manifest_sha, registered_at, label, status, spend_usd}`. `catalog_sha` is `pricing.catalog_status()["digest"]`, which is what
  the analysis compares. Observed: the analysis ran on a smoke bundle and, with a register entry, its only failed required check was `known_harm_detected` (one pair is too
  few to see the planted harm), which is the smoke tier's size and says nothing about a real run.
* Keys outside the schema in the manifest: `tasks[].fixture_sha`, `max_run_usd`, `max_run_seconds`, `usage_sources`. `thresholds.null_band` (0.03) is an ASSUMED default.
* `manifest.sha` is not written: the frozen manifest is `manifest.json`, hashed canonically (the hash is in every run row). The fake provider's log sits beside the
  bundle (`<bundle>.fake_provider.jsonl`), not inside it. A re-run row has `run_id` `<id>.rN` and `attempt` N+1; the superseded row keeps its `infra_code`. Ceilings and
  per-run kills use `exit_status` `aborted_cap`.
* The catalog's maximum rate is $150 / $600 per million tokens (some model sheet), so one call served by an unpriced model costs about 1,000 times a normal one in
  the meter: by design it trips the cap quickly rather than under-count.

## Not verified

No real model has answered: the real API's acceptance of `thinking: disabled`, the chosen model's ability to carry the tasks, the real minimum cacheable length,
the `request-id` header, and the dedicated key's behaviour are all unverified. The harness classification of a real Claude Code run (T-wire) is not built.
