# Real-world baseline protocol: how to run each tier

Status: the RUNNER side is built and self-tested against a local fake provider. **Nothing has been run against a real model and nothing has been
spent.** Running it spends money and needs the owner's go-ahead (section "What the owner must authorise"). The protocol is section 13 of the Feature
Evidence design; the analysis side (A5) reads the bundle this runner writes. Dollar and token figures in `baseline-cost-estimate.md` are estimates.

## What each tier proves, and what the runner does for it

| Tier | Tool | Spend | Proves | Cannot prove |
|---|---|---|---|---|
| T-replay | `baseline_replay.py` (also run by every dry run) | none | each designed feature fires on its designed fixture (positive control); `shadow` changes no byte; a control task is quiet with every wired layer on | billing, cache, quality |
| smoke (self-test) | `baseline_runner.py --tier smoke --execute --fake` | none (fake provider) | the whole pipeline: one short run per arm kind through a sandbox gateway, the cache split, the bundle, every fence | anything about a real model |
| T-pilot | `--tier pilot` | small cap | cost per run, variance of paired differences, the plumbing; 4 tasks x 4 arms (A0, A1, A2, the top F_k) x 3 reps = 48 runs | any efficacy claim (underpowered by design) |
| T-paired | `--tier paired` | cap set after the pilot | billed cost with the cache split per feature, with the analysis (A5) | the user's own traffic |
| T-wire, T-count, T-dogfood, T-holdout | not built here | | | |

The runner never launches the real Claude Code. Its harness is the SCRIPTED MESSAGES DRIVER (`baseline_driver.py`): a stdlib `http.client` loop of
fixed request bodies whose tool-use turns are driven by the fixture's deterministic tool simulator. Results from a real Claude Code harness, when one is
added, must be reported separately and never pooled with these.

## Commands that spend nothing

```
python3 scripts/baseline/baseline_runner.py --tier pilot --bundle-dir <BUNDLE-DIR>
python3 scripts/baseline/baseline_runner.py --tier smoke --execute --fake --confirm-spend --cap-usd 5 --bundle-dir <BUNDLE-DIR>
python3 scripts/baseline/baseline_cost_estimate.py --write-doc docs/attribution/baseline-cost-estimate.md
```

The first is the dry run (the default): it builds the plan, makes no network call and writes only `plan.json`. The second is the zero-spend
self-test against the fake provider (a dummy key, a loopback upstream). The third regenerates the estimate document. Run the tests and the red-green-red
mutation driver through heavy-run, with explicit paths: `cli/assets/gateway/tests/test_baseline_runner.py` and `scripts/baseline/baseline_mutation_check.py`.

A real run (inline code, on purpose: do not run it before the owner authorises it) is
`python3 scripts/baseline/baseline_runner.py --tier pilot --seed 1 --execute --confirm-spend --cap-usd <CAP> --upstream https://api.anthropic.com --arm-key-env A0=<NAME-OF-ENV-VAR-FOR-A0> --analysis-sha <ANALYSIS-SHA> --created-at <TIMESTAMP-IN-THE-REGISTER> --bundle-dir <BUNDLE-DIR>`
with one `--arm-key-env ARM=NAME` for every arm.

## The spend fences (each is a tested behaviour with a red-green-red mutation)

1. A provider-side spend limit on a dedicated workspace key (the owner sets it; the runner cannot).
2. Default `--dry-run`: no network call. A non-dry run (`--execute`) needs `--confirm-spend --cap-usd N`; a missing flag exits 2 with a message and writes nothing.
3. An upstream host that is not literally `127.0.0.1`, `localhost` or `::1` is refused unless both flags are present AND `--upstream` is explicit. No DNS lookup is
   made to decide, a look-alike (`127.0.0.1.evil.com`, `user@host`) is non-loopback, and `connection_for` re-checks before it opens the only socket.
4. The plan aborts at 80% of N from provider-reported usage priced through `pricing.cost_of_model` after every call (exit 3). A resumed bundle keeps its
   spend: a rerun after an abort sends nothing. Ceilings `--max-runs`, `--max-calls` (checked before a call is sent, never call max+1), `--max-turns`.
5. The spend meter fails closed: a served model with no catalog price is priced at the MAXIMUM known rate of every class, and a 200 answer with no usage
   block aborts the plan. Per-run kills: projected spend (`--max-run-usd`) and wall clock (`--max-run-seconds`); a killed run stays in the bundle as aborted.
6. The API key arrives only through an environment variable NAME, one per arm (`--arm-key-env ARM=NAME`, distinct names and distinct keys, so the provider's
   own totals are per arm). It is never printed, stored or put in argv.
7. A real run is refused unless its manifest hash is in `docs/attribution/baseline-manifests.json`, as committed at HEAD
   (`git show HEAD:<file>`; an entry that exists only in the working copy does not count). The manifest is frozen: a changed manifest is refused and the frozen bundle is untouched.

## Changes from the design critic (all applied)

* The per-run nonce opens the SYSTEM prompt, before any system text (the provider caches in the order tools, system, messages). The earlier claim that a
  nonce in the first user message isolates arms is removed. `test_a_shared_system_head_would_be_read_by_a_later_run_unless_the_nonce_opens_it` shows the
  hazard in the fake and `test_stateful_layers_fire_through_a_sandbox_gateway_and_runs_stay_cold` shows a second run does not read the first run's head.
* The report gives cache read, cache write (5m + 1h) and fresh input per arm (`baseline_summary.arm_cache_summary`, printed at the end of a run), and a
  pre-registered check that A1 and A2 have the same cache-read share within `thresholds.cache_share_tol` (an ASSUMED 0.05) or the instrument is invalid.
  A feature whose rewrite changes the tools or the system is flagged `prefix_edit` (`tools` or `system`) in the manifest and is judged on billed cost only.
* Intention to treat: every started run counts, an aborted run stays as aborted, an incomplete block is dropped whole (`complete_blocks`), and an infrastructure
  re-run (`--rerun RUN_ID`) is allowed only for a run whose `infra_code` is `infra_gateway_start`, `infra_connection` or `infra_provider_5xx` (the manifest lists them in `infra_rerun_codes`) and only for the last attempt; it appends `<RUN_ID>.rN` with `attempt` N+1 and the same seed, the original stays.
* A0 has one usage source: the driver log (the response usage of each call). The manifest says so (`usage_sources`).

## Cleanup (same session)

Every process the runner starts (the sandbox gateway, the eval proxy, the fake provider) is stopped by its own handle, and each run's sandbox home is deleted.
After a real run: confirm no listener remains on the sandbox ports, delete fixture working copies and transcripts once the report is verified (the bundle
keeps counts only), revoke or zero the dedicated keys' limits, remove temporary files and logs.

## What the owner must authorise (nothing here is implied)

(1) real Claude Code locally against a fake upstream; (2) capturing request bodies from fixture-task runs to a local ephemeral directory; (3) an API key for
`count_tokens`; (4) a dedicated spend-limited workspace, one key per arm, and the cap (preflight, then pilot, then full); (5) the model tier and run counts;
(6) the opt-in holdout and calibration sampler; (7) publication of results; (8) the dogfood shadow run. This runner needs (4) and (5); the rest are other tiers.

## Unverified

The real API accepting `thinking: {"type": "disabled"}` for the chosen model (the layers stand down on a thinking-checked model, so the driver sends it);
that `claude-haiku-5-5` can carry the tool-use and edit tasks; the provider's minimum cacheable length for that model (the repo's `cache_prefix` table says 512
tokens); the `request-id` header name on the real API; any behaviour of a real model, since only the fake provider has answered.
