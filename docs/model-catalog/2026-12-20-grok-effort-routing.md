# Grok / Grok Build routing: effort advice, Composer 2.5, and what the brief got wrong

Date: 2026-12-20. Branch: `wt/grok-routing` (off `origin/dev` 8c9df97). Status: implemented
and tested locally; **not deployed, not merged to `dev`** (see "Status").

## What changed

| File | Change |
| --- | --- |
| `cli/assets/gateway/app/fingerprints_grok.py` (new) | Per-model fingerprints (effort levels, default, context), the pure effort rules `advise_effort`, and `inject_effort` with every guard. |
| `cli/assets/gateway/app/app.py` | `/v1/chat/completions` calls `inject_effort` on the xai route. Off unless `ROUTER_GROK_EFFORT_ROUTING=1`. `requested_effort` is measured **before** injection. Sets `x-router-effort` only when a value was written. |
| `cli/src/peek/models.js`, `model_prices.json` (generated) | `composer-2.5` catalogued: xai, haiku, $0.5 in / $0.2 cached / $2.5 out, Fast $3/$0.5/$15, `routingEligible: false`. |
| `cli/src/peek/pricing.js`, `cli/assets/gateway/app/pricing.py` | `detectFamily` / `detect_family` recognise `composer-N` as xai, in lock-step. |
| `cli/assets/gateway/tests/test_router_grok_parity.py` (new) | 43 tests. |
| `cli/test/peek.test.js` | JS-side family assertion. |

`router.py` is **not touched**. The brief asked for a "vendor-dispatch entry"; `decide()` is
already vendor-neutral (the vendor guard plus a catalogue-driven map), so there was nothing to
dispatch. Two other sessions have uncommitted/unmerged edits to `router.py`, which is a second
reason not to add to it.

## Why

`router.decide()` already routes the xai family. The two gaps were: (1) it has no notion of
reasoning effort, and (2) `composer-2.5` had no family. (2) is a correctness hole, not a
nicety: `detect_family("composer-2.5")` was `None`, so an xai route map containing it made
`_map_family` return `None` and the cross-vendor guard stopped firing for the **whole route**.
`test_composer_in_an_xai_map_does_not_switch_the_vendor_guard_off` pins it (mutation-checked:
removing `composer-\d` turns exactly that test red).

## Where the brief and the vendor docs disagree (docs win)

Read 2026-12-20 on docs.grok.com (docs.x.ai and cursor.com/docs now redirect there).

| Brief | Vendor docs | Handled |
| --- | --- | --- |
| "Fast variants double the per-token cost" | Composer 2.5 Fast is **$3 / $15** vs $0.5 / $2.5: 6x. | Priced 6x; pinned in a test. |
| `grok-4.7-fast` at $4/$12 | No fast id or price for any Grok model on the page read. | **Not catalogued.** |
| 4.7 = opus, 4.6 = sonnet, 4.5 = haiku "equivalent" | Catalogue (reviewed) has 4.5 = opus, 4.6 = opus and quarantined. | Catalogue kept. Re-tiering 4.5 to haiku would change the ceiling for every existing 4.5 caller, and 4.7/4.6/4.5 are all $2/$6, so the dollar ceiling (which accepts `<=`) would rewrite a 4.7 caller to 4.5 for $0 saved. |
| grok-4.7 context "256k standard / 500k long" | 500k. | 500k. |
| Composer is routable | The Composer page documents it only as an in-product model; no HTTP API is mentioned. | Catalogued and priced but `routingEligible: false`: nothing routes **to** it, a request **naming** it is priced and tier-capped. |
| Spec cites `decide` line 397 | Stale (guard is ~line 678). | Anchored on the code, not the number. |

Unverified and labelled so in code: whether `grok-build-0.1` accepts any effort, grok-4.6/4.5
context windows, and the VulcanBench numbers themselves (the owner's, not re-run).

**Verified live (2026-12-20):** the chat-completions wire name is `reasoning_effort`. On both
`api.grok.com` and `api.x.ai`, `grok-4.7` with `"low"` returned 200 and reported reasoning
tokens; `"bogus"` returned 400 `Invalid reasoning effort.` (the control: an ignored field would
have been 200). Only `low` was sent live. xAI's own `cost_in_usd_ticks` also matched the
catalogue price exactly ($2 in / $0.50 cached / $6 out, 1 USD = 1e10 ticks: 15,080,000 and
11,780,000 recomputed to the tick), which confirms grok-4.7's price and that reasoning tokens
bill at the output rate.

## The effort rules, and the one place this differs from the brief

Caller effort is a **ceiling**; advice only lowers it; an explicit value is never overwritten.

* Default `high` (vendor default and the benchmark's efficiency peak).
* `low` only when the caller asked for it (low spent 4.76M tokens/task vs 2.85M at high).
* `xhigh` is advised down to `high` unless the router's own auto-escalate classifier fired.
  **Deviation:** the brief says "formal proof, distributed-systems correctness, multi-day run".
  The router has no multi-day signal, and its classifier is documented as a measured coin flip
  (AUC ~0.5), so the gate is the existing auto-escalate class (a superset: proofs,
  concurrency, security, distributed systems). It is a downgrade veto, not a difficulty claim.
* `medium` is advised for requests with no hard and no moderate signal. **Unverified saving:**
  the supplied benchmark gives token spend for low and high only, so it is not known that
  medium is cheaper than high; the rule trades a measured 0.41-point quality gap for an
  unmeasured saving. That is why injection is **opt-in and default off**.
* `grok-4.5` + `xhigh` is resolved to `high` (vendor behaviour).
* Composer 2.5, `grok-build-0.1`, and any id without an exact fingerprint (including
  `grok-4.7-build` / `-mini`): no claim.

### Practical reach, stated plainly

With the shipped xai route map (`grok-build-0.1` / `grok-4.3` / `grok-4.5`) injection almost
never fires: a quiet request is served `grok-build-0.1` (no fingerprint), and a hard one is
served `grok-4.5` at its default `high`. It matters when an operator pins a fingerprinted model
into a lower tier (`OPENAI_MODEL_CHEAP=grok-4.7`), which is the configuration the end-to-end
test uses.

## Not implemented

* **Section 7, the retry-rate learning loop.** Not built. It reaches `metrics.py`, `store.py`
  and the JS store parity gate, needs a definition of "retry that forced a re-run" the gateway
  does not currently observe, and there is no traffic to learn from yet. Nothing here claims it.
* **`grok-4.7` catalogue entry.** Branch `wt/catalog-refresh` (unmerged, another session) already
  adds it at $2/$6, $0.5 cached, matching the vendor page. Adding it here would duplicate the id and
  conflict. `catalog_gaps()` reports it; one parity test skips, visibly, until that branch lands.
* Desktop-app Agents Window / cloud agents (out of scope in the brief). The TUI / SDK surface is
  the existing OpenAI-compatible `/v1/chat/completions` with `OPENAI_COMPAT_FAMILY=xai`.

## Observation for the maintainers

`router._RANK_BASKET` prices 1,000,000 input tokens, which exceeds the 200k long-context
threshold, so every Grok model with a `longContext` tier is ranked at its **doubled** rate while
`composer-2.5` (no such tier) is ranked at its base rate. Pre-existing and not changed here; it
makes Composer look relatively cheaper in the dollar ceiling than the same call would be.

## Validation

Selected by blast radius (state of the derived list: the new parity file, the router/catalog/
discovery/app suites that import `router`, `pricing` or `app`, and the JS gates that read
`models.js`/`pricing.js`). Explicit paths, through heavy-run, no full suite, no Cypress.

| Check | Result |
| --- | --- |
| `pytest` `test_router_grok_parity.py` `test_router.py` `test_catalog_runtime.py` `test_model_discovery.py` `test_app.py` | 158 passed, 1 skipped (the visible `grok-4.7` catalogue gap), 0 failed |
| `node cli/scripts/sync-prices.js --check` | price tables in sync; cross-runtime parity, 89 ids agree |
| `node cli/scripts/check-policy-parity.js` | 135 prompts x 96 models x 12 combos = 155,520 decisions agree; no exclusions |
| `node --test cli/test/peek.test.js cli/test/catalog.test.js` | 74 pass, 0 fail |

Red-green-red (mutate the line the test reads, confirm the NAMED test goes red, restore, confirm
the file is byte-identical and green):

* drop `composer-\d` from `pricing.py` -> `test_composer_in_an_xai_map_does_not_switch_the_vendor_guard_off` red.
* drop it from `pricing.js` -> `family detection ...` and `the gateway price table is in sync ...` red.
* disable the explicit-effort guard in `inject_effort` -> `test_an_effort_the_caller_wrote_is_never_overwritten` red
  (the first version of that test used a case the vendor-default guard also covered and stayed
  green under this mutant; it was sharpened and re-run).
* make the quiet rule choose `low` -> four tests red, including the exhaustive
  `test_low_is_never_chosen_by_the_router_only_by_the_caller`.

Not run: the rest of `cli/test` and `cli/assets/gateway/tests` (blast-radius selection, not a
baseline), Playwright. Live xAI calls: two valid-effort and two invalid-effort requests, one pair
per host, `low` only (see above); medium/high/xhigh were not sent.

## Status

Committed on `wt/grok-routing`. Not deployed; no hosted-dev surface exists for this repo's gateway
beyond the local package, so hosted proof is N/A. Follow-ups: the wire name is now confirmed (see above); land the `grok-4.7` entry (via the catalogue
refresh branch) and re-run `test_every_fingerprinted_model_is_priced_except_the_ones_named` so
its skip becomes a pass; decide whether to measure medium-effort token spend before enabling
injection by default.

## Observed 2026-12-20: xAI usage does not fold reasoning into `completion_tokens`

The same live responses report `completion_tokens: 1` next to
`completion_tokens_details.reasoning_tokens` of 119 (api.grok.com) and 64 (api.x.ai), and
`total_tokens` equals prompt + completion + reasoning (1258 + 1 + 119 = 1378). xAI's billed cost
matches output = completion + reasoning exactly. The gateway's usage normaliser
(`app.py`, the `output_tokens` / `completion_tokens` fallback) treated reasoning as already inside
`completion_tokens`, which is true for OpenAI and is not true here, so an xAI reasoning call was
recorded with its reasoning tokens missing from output.

**Fixed in `wt/xai-reasoning-usage`** (reasoning is added only when `total_tokens` proves it was
left out). The Grok CLI collector in `adapters.js` was measured and is correct as written. Details,
tests, mutations and the unverified edges: `2026-12-20-xai-reasoning-usage.md`.
