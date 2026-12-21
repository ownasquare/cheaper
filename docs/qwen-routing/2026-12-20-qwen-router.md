# Router v2: Qwen capability-matched routing

One commit on `origin/dev` `5a4cccd`. Labels: **observed** (a command was run and read),
**spec** (from the task specification of 2026-12-20, not independently checked),
**unverified**.

## What changed

- `cli/assets/gateway/app/fingerprints_qwen.py` (new): pure data and helpers (no router or
  pricing import, no network, no clock). Nine-model table, ladder, a (provider, model) price
  book, Coding Plan rules, effort presets, pattern lists copied from Claude's.
- `cli/assets/gateway/app/router.py`: **+233 lines, 0 removed** (observed). One block appended
  after the Gemini seam: registers `"qwen"` in the v2 vendor tables *after* their literals and
  adds `QwenRoute` + `decide_qwen()`. `decide()` and every existing line are untouched.
- `cli/assets/gateway/tests/test_router_qwen_parity.py` (new, 144 cases).

## Why this shape

`dev` has two conventions and Qwen follows both. The v2 registry (`fingerprints_claude/codex`,
`decide(vendor=)`, `Decision.vendor/rung/effort`): Qwen is registered, so
`_fingerprint_for("qwen")` is not the silent Claude fallback and the decision carries the
`(vendor, model, effort)` triple. The standalone routes (Meta, Gemini): Qwen has its own entry
because a tier -> model map cannot carry a provider-dependent price, a flat-rate subscription
quota, or named effort presets; `QwenRoute` mirrors `MetaRoute` (the Decision is caller-facing
and has no provider). Neither edits `decide()` or its callers, so the decide-path owner rule
(alignment board, hard rule 1) is untouched. The base moved four times while this was written;
every number below is from the final base.

## Rules and their tests

| Rule (spec) | Where | Test |
| --- | --- | --- |
| Implementation -> `qwen4-max` at `xhigh`, never `qwen3.8-max-0902` | `TIER_TARGET`, `never_select` | `test_a_well_scoped_implementation_task_routes_to_qwen4_max_at_xhigh` |
| Classification -> `qwen3.8-flash` | `TIER_TARGET` | `test_a_classification_task_routes_to_qwen3_8_flash` |
| Open-weight bulk compares providers, takes the cheaper | `cheapest_quote` | `test_an_open_weight_bulk_task_compares_providers_and_picks_the_cheaper_one` |
| Coding Plan: own quota, excluded models refused, direct API banned | `plan_refusals` | the plan and quota tests |
| 27B no-reasoning beyond classification -> `low`, logged | `effort_for` | `test_a_no_reasoning_27b_request_for_implementation_is_overridden_to_low_with_a_logged_reason` |
| Retries step effort down, never up | `effort_for` | `test_retries_step_effort_down_never_up` |
| Prefer a third-party harness over Qwen Code (advisory) | `QWEN_CODE_NOTE` | `test_qwen_code_with_an_open_weight_model_is_advised_against_but_still_routed` |

## Decisions the specification did not make

1. Prices stay out of `model_prices.json`: it is generated and parity-checked, and `models.js`
   excludes open weights on purpose (no single list price).
2. Two rungs carry three tiers: Qwen has nothing above Qwen4 Max; a hard request served there
   says it is not an Opus substitute.
3. Open-weight models are kept, never swapped for closed ones; only the provider is chosen.
4. The dollar ceiling uses live quotes (a live quote can make the target dearer than the
   caller's model); it walks down not below the quality floor, else passes through.
5. No-reasoning is allowed only for an explicit `task_kind="classification"`; the router cannot
   recognise classification and no regex was added.
6. `high` is read as `xhigh` (assumption). An unlisted Qwen id is passed through (no ceiling).
7. `refused` is not a passthrough: a Coding Plan request the plan would reject has
   `refused=True`, and a dispatcher must not forward it.
8. The Qwen pattern lists equal Claude's, so "uses the Claude fingerprint" is an equivalent
   mutant for real text; one test gives Qwen a distinguishing pattern to pin the wiring.

## Specification discrepancies (recorded, not resolved)

- The 27B has two prices ($0.06/$1.96 OpenRouter, $0.50/$3.00 "list"); both are rows.
- "The 27B scores higher on Terminal-Bench 2.1": the spec's table gives 79.775% for it and
  86.1% for a *Flash-Next variant*, a different model.
- Covered Coding Plan models are not listed, only the exclusion; the rest is **assumed**
  covered, and Prime's exclusion is inferred from "3.8 Max".
- The spec names `fingerprints_deepseek.py`; it is on no merged branch (PR #4 is open).

## Evidence

- **observed:** baseline at `58b4ee7` (control proven: no `fingerprints_qwen.py`), full gateway
  suite: `766 passed, 2 skipped`. With this change, same base: `910 passed, 2 skipped` (+144,
  same Grok and Mistral skips, 0 failed). Re-run after rebasing onto `5a4cccd`: `910 passed`.
- **observed:** 24 single-line mutations, each turned a named test red, files restored
  byte-identical, control and post-restore `144 passed`. The first run had one survivor
  (fingerprint wiring); it was fixed with a test.
- **observed:** `check-policy-parity.js --check`: 170,400 decisions agree, no exclusions.
  `node --test` on `policy_parity`, `freshness`, `gateway`, `install`, `parity_gate_launcher`,
  `catalog`: 182 of 182.
- **discarded (instrument faults, not evidence):** a baseline run on `fmp-2022-1` whose
  `python3` has no pytest, and a JS run on a sparse checkout missing `cli/assets/plugin`.
- **not claimed:** that Qwen routing saves money, or that any price or benchmark is correct.
- **unverified:** the installer's copy path for a new `app/*.py` (the Dockerfile copies
  `app/` and the freshness regex covers it, and install/freshness tests pass); Linux and
  Windows CI have not run. The board lists K1 (the parity gate fails on Windows) as already
  failing on `dev`.

## Not live

`decide_qwen` is **not called from `app.py`**: the gateway has no Qwen upstream, and where live
quotes, plan counters and the retry number come from is a separate change. Effort is emitted,
never applied; `xhigh`/`max` collapse to `high` in `metrics.normalize_effort`.
