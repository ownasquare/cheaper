# Meta (Llama / Muse) route — `decide_meta` and `meta_fallback_route`

Date: 2026-12-20 · Branch: `wt/meta-router` (from `origin/dev` 8c9df97) · Status: implemented, tested locally, **not wired into the gateway**

## What changed

| File | Change |
| --- | --- |
| `cli/assets/gateway/app/fingerprints_meta.py` | New. Pure data and pure helpers: `MODEL_FINGERPRINTS` (7 models), route targets, `resolve_meta_model`, `effort_for`, `unit_cost`, `rank_providers`, `select_provider`. No router/pricing import, no network. |
| `cli/assets/gateway/app/router.py` | Additive only (+213 / −0), appended after `decide()`: `MetaRoute`, `decide_meta`, `meta_fallback_route`, shared `_meta_core`. `decide()` is not modified. |
| `cli/assets/gateway/tests/test_router_meta_parity.py` | New. 65 tests: a 16-row case table plus fingerprint, ceiling, provider and fallback tests. |

## Why it is shaped this way

The spec asked for "a meta branch in the vendor-dispatch layer, consistent with claude, codex, grok, gemini" and a `classify` meta branch. **Neither exists in this repo** (read: `router.py` in full, `app.py` around line 181, `pricing.py` `_FAMILY_PATTERNS`). `router.py` is a three-tier (`haiku|sonnet|opus`) core whose only vendor logic is a *guard* that refuses cross-vendor substitution. So Meta got its own entry point that reuses the shared classifier (`_content_tier`, `routable_text`) and applies the same two invariants as `decide()`:

* `allow_upgrade_above_requested=False` is a ceiling, in tier **and** dollars.
* A hard classification is never walked below its quality floor.

A sibling `fingerprints_grok.py` landed on `origin/dev` while this was being written. It deliberately stores no prices because the xai family is already in the catalog and routed by `decide()`; Meta is the opposite case (not in the catalog, by design), which is why this module carries its own price sheet and its own entry point.

Meta prices are **not** in `model_prices.json` and `detect_family` is **not** changed: `pricing.py` asserts `llama-4-maverick` is unpriceable (`router.decide()` relies on that), and `detect_family`'s meta pattern (`llama`) cannot match `meta/muse-*`; changing either is a lock-step change with `pricing.js` and `classify.js`. The fingerprint table is the Meta route's own price sheet.

Tier mapping: `opus → muse-wonder-full`, `sonnet → muse-ember-1.1`, `haiku → llama-4-maverick` when the body carries `tools`/`functions`, else `llama-4-scout`. Spark, Glimmer and 3.3-70B are fingerprints only; a request naming them is recognised and gets a ceiling, but they are never selected. No effort is invented: Wonder is fixed at `max`, everything else sends none.

**Price rank and tier rank disagree**, which is why the dollar ceiling matters: on the 1M-in/1M-out basket Scout is $0.40, Ember $0.42, Maverick $1.25, Wonder $24. An Ember caller with light, tool-using content would pay *more* on Maverick, so that case passes through (`ceiling-disagree` row). The tier cap alone would have routed it.

## Resolved spec contradictions (one reading each)

| Contradiction in the spec | Reading used |
| --- | --- |
| Maverick on AWS: $0.25 in (table) vs $0.240 (section 4) | List price 0.25 (ceiling comparisons); provider quote 0.240. |
| Scout cheapest: $0.10 OpenRouter (table) vs $0.085 Architect, $0.18 DeepInfra (section 4) | All three listed. Architect and DeepInfra have **no output price**, so they rank after fully quoted providers rather than on a guess. |
| Section 4 "provider is invisible to the caller" vs section 6 "return the provider ID" | Provider is on `MetaRoute.provider` (internal); the caller-facing `Decision` has no provider field. |
| Section 6 `effort_levels` "(empty for Llama, for Wonder)" is cut off | Wonder = `("max",)` (consistent with "fixed at max"), others `()`. |
| "Sixteen cases" are not enumerated | 16-row table, one row per assertion family; prompts are rubric examples whose tier is identical on `origin/dev` and on `fix/router-rubric-parity-six`. |

Other internal inconsistencies seen in the paste (not acted on, only recorded): Ember "within three points" of Wonder is 3.6 on its own table; "forty times cheaper on input" is 57×; Wonder is called price-identical to "Claude Opus 5.5" but this repo's catalog prices `claude-opus-5` at $5/$25 (unit cost 30) vs Wonder 24.

## `meta_fallback` and the vendor guard

`decide()` documents silent cross-vendor substitution as the worst failure mode and refuses it. `meta_fallback_route` does not overturn that: the flag defaults to `False`, it also needs the caller to report `quota_exhausted`, the caller's own tier and dollar price are the ceiling (so it can only be equal-or-cheaper and a hard request is not walked below its floor), and **a substitution is never silent** — it sets `.substitution` and logs a record (`from/to model, provider, tier, unit costs`) through an injected sink or the `cheaper.meta_fallback` logger.

**It is not called from `app.py`.** The gateway has no Meta upstream and no quota signal, so there is nothing to wire it to yet; a test pins that `app.py` does not reference it. Provider health is an injected table (`ProviderHealth`), not a fetch; `HEALTH_MAX_AGE_S` = 26 h (daily refresh + 2 h grace) is this module's choice, not the spec's. No daily health-refresh job exists.

## Data provenance

Every Meta price, benchmark and context figure is from the owner-supplied spec pasted 2026-12-20 and is **unverified** against Meta or provider pages. `fingerprints_meta.PROVENANCE` / `AS_OF` carry that. No cache-read prices were quoted, so `cache_read_price` is `None` throughout.

## Validation (observed)

* `test_router_meta_parity.py` + `test_router.py` + `test_app.py` + `test_forward_usage.py`: **186 passed** (heavy-run, local — the remote's python has no pytest). New file alone: 65 passed. After merging the concurrent Grok work from `origin/dev` and adding `test_router_grok_parity.py`: **229 passed, 1 skipped** (the skip is not in the Meta file), pricing self-test passed, policy parity gate 155,520 decisions in sync.
* `python3 cli/assets/gateway/app/pricing.py`: self-checks passed.
* `node cli/scripts/check-policy-parity.js`: 153,900 decisions agree, routing policy in sync across both runtimes.
* Red-green-red on a scratch copy: disabling the dollar ceiling reddens `ceiling-disagree`; removing the quota gate reddens `test_meta_fallback_needs_quota_to_actually_be_exhausted`; ignoring staleness reddens the two stale-provider tests; making the legacy model a target reddens six case rows. Restored → 65 passed.
* Not run: `test_auth.py`, `test_reporting.py` (import `app` only), the Playwright suite.

## Follow-ups (not done)

1. Verify the Meta prices/benchmarks against primary sources before anything customer-facing quotes them.
2. Decide whether Meta should enter the shared catalog; that is a lock-step change in `model_prices.json`, `pricing.py`/`pricing.js` (`detect_family` for `muse-*`) and `classify.js`, and flips the `llama-4-maverick`-is-unpriceable assertion.
3. Wire `decide_meta` / `meta_fallback_route` into `app.py` once a Meta upstream and a quota-exhaustion signal exist; add the daily provider-health refresh.
