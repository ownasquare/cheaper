# Gemini / Antigravity capability-matched routing (router v2)

Date: 2026-12-20. Branch `wt/gemini-router` off `origin/dev` 8c9df97.

## What changed

| File | Change |
| --- | --- |
| `cli/assets/gateway/app/fingerprints_gemini.py` | New. Per-model effort ceilings, context caps, plan gating, the dated Antigravity quota weight, per-account 400 state, task classifier and `decide_gemini()`. Pure: no I/O, no globals. **Holds no prices.** |
| `cli/src/peek/models.js`, `cli/assets/gateway/app/model_prices.json` (generated) | Four ids catalogued, quarantined (`routingEligible: false`): `gemini-4-carbon` (opus, $4/$20, window to 2026-11-30 at $2/$10, alias `gemini-4-argon`), `gemini-4-neon` (opus, $3/$15), `gemini-helium` and `gemini-4-hydrogen` (sonnet, $1.5/$7.5). No cache rates (the spec gives none). |
| `cli/assets/gateway/app/router.py` | Append-only: `decide_for_vendor()`. `decide()` is untouched (0 lines removed). |
| `cli/assets/gateway/tests/test_router_gemini_parity.py` | New. 39 tests: the spec's seven parity assertions, the failure modes, the router invariants, the catalog link and the dispatch seam. |
| `cli/test/policy_parity.test.js` | One recalibrated pin (see "A pin that moved"). |
| `CHANGELOG.md` | Unreleased entry. |

## Why

Cheaper's goal is the lowest model tier and thinking level that closes the task on the first
attempt. Until now the gateway routed one vendor family (Claude) and passed any Gemini
request through unchanged (the vendor guard in `decide()`). Gemini's lineup has a model
with no top thinking level (Carbon), a model whose quota weight inside Antigravity is 3x its
API price, and a dated price cliff (Flash, 2027-01-01). A router that ignores those either
sends an unsupported effort or undercounts cost by 3x.

## Policy implemented (spec section 6)

| Task class | Preferred route (served effort is capped at the ceiling below) |
| --- | --- |
| triage | Hydrogen low (Flash low only with `flash_solver=True` and only while cheaper than Hydrogen) |
| implement | Hydrogen medium |
| repo_iteration | Helium xhigh, then Hydrogen xhigh |
| plan | Carbon high, then Neon xhigh, then Hydrogen xhigh |
| hard | Neon xhigh, then Carbon high, then Hydrogen xhigh |
| orchestrate | Orchestrator, effort never set; sequential Carbon-high then Hydrogen-high after a recorded handoff 400 |

Invariants carried from `router.decide()`: the requested model is a spend ceiling unless
`allow_upgrade_above_requested`; a ceiling that cannot be priced is a passthrough; only the
latest user turn is read. The ceiling compares quota-equivalent dollars, so Carbon on
Antigravity reads $12/$60 (3x), not $4/$20.

## Where the spec and the repo disagreed

1. The spec calls `fingerprints_claude.py`, `fingerprints_codex.py` and `fingerprints_grok.py`
   existing siblings. When work began none existed on any ref (checked with `git ls-tree` over
   every remote branch). `fingerprints_grok.py` landed on `origin/dev` during this work
   (0a512f7) and its convention was adopted: **no price table in a fingerprint** (prices live in
   `models.js`), and tiers come from the catalog. There is still no `fingerprints_claude.py`
   or `fingerprints_codex.py`; Claude routing is the haiku/sonnet/opus cascade in `router.py`.
2. The Grok module only advises an effort inside `router.decide()`, which already routes xai.
   Gemini needs its own model-and-effort decision, so it has its own `decide_gemini()` and the
   `decide_for_vendor()` seam. Grok's doc argues against touching `router.py`; the change here
   is an append at the end of the file, so it merges cleanly with the uncommitted mid-file edits
   another session holds in the main checkout.
3. No "Codex parity test" exists. The existing router tests are `test_router.py` (84),
   `test_router_grok_parity.py`, and on another branch `test_router_rubric_parity.py`.
4. `app.py` has no Google-facing route and calls `decide()` directly. Nothing forwards to
   Google, so this layer is **not reachable from live traffic**; it is exercised by tests only.
5. No session-clock / 5-hour meter exists for Claude, so none was extended. The weekly Carbon
   meter is an explicit input (`carbon_weekly_used_frac`).
6. The spec calls Flash "tier 5 / triage"; the catalog tiers it `sonnet` by price. The catalog was
   not re-tiered, and `GeminiDecision.tier` is the catalog tier.

## What is live and what is not

- **Not reachable:** `decide_gemini` / `decide_for_vendor`. `app.py` accepts only openai, xai,
  mistral or deepseek as the OpenAI-compatible family, and the Anthropic route's vendor guard
  passes a Gemini request through. No wire path serves a google route map.
- **Live in the catalog:** the four ids are now priced and tier-capped on both runtimes. The
  CLI's estimator counts them (Carbon/opus -> `gemini-3.1-pro`, Helium and Hydrogen ->
  `gemini-3.6-flash`; see the pin below). Catalog price is the API price, not Antigravity quota.
- **Hazard for whoever adds a Google route:** `router.decide()` with a google map serves a
  Gemini 4 caller an OLDER model (measured: easy text -> `gemini-2.5-flash-lite`; hard text from
  Helium/Hydrogen -> `gemini-3.6-flash` at the same price). A Google route must call
  `decide_for_vendor` or `decide_gemini`, never `decide()`. The opt-in route in
  `2026-12-21-app-wiring.md` calls `decide_gemini` directly.

## Effort ceiling (owner decision 2026-12-20: "cap at caller effort")

The policy table above is the effort a class *prefers*. What is served is the lesser of that
and a ceiling: the effort the caller sent, else the default of the model the caller named
(the convention `fingerprints_grok.py` already uses). A route may lower effort and never
raise it, because effort multiplies output tokens. So a Neon caller who sends no effort and
asks something hard is served Neon at `medium`, not the spec's `xhigh`; a caller who sends
`xhigh` gets `xhigh`.

- A named model with no default effort (Hydrogen) and no effort sent has no provable ceiling,
  so effort is left unset and the reason says so. The model choice is unaffected.
- `allow_upgrade_above_requested=True` lifts the effort ceiling together with the model
  ceiling, as before.
- The Orchestrator still never carries an effort.
- Proved by `test_effort_never_exceeds_the_callers_ceiling`,
  `test_no_decision_ever_serves_more_effort_than_the_ceiling` (a property over the corpus x
  requested model x requested effort x plan), `test_a_model_with_no_default_effort_and_no_request_gets_no_effort`
  and `test_allow_upgrade_lifts_the_effort_ceiling_with_the_model_ceiling`. Four deliberate
  breaks (cap only when the caller sent effort, keep route effort for a no-default model, cap
  ignoring the upgrade flag, take the ceiling from the wrong model) each turn a named test red.
- Consequence for callers: to get the spec's Neon `xhigh` on hard work, send `xhigh`.

## A pin that moved

`policy_parity.test.js` "a same-tier route is priced as the SUBSTITUTION it is" pins
catalog-wide counts and says a catalog edit must not move them silently. Catalogued callers
move them. Control at `92559ba` reproduces the old 71 / 59 / $2,039.50 exactly; with the four
ids it is 76 / 60 / $2,041.50, reconciled to the cent in the test's own comment: Carbon/opus ->
`gemini-3.1-pro` +$2.00 (its >200k long tier), four Helium/Hydrogen pairs onto
`gemini-3.6-flash` at $0.00, Neon none (its target is dearer, so the ceiling stops it).

## Facts this module takes on the owner's word

Every model id, price, benchmark, quota weight and plan rule comes from the spec and was not
independently verified. The Flash price step is the one fact also present in
`model_prices.json`; a test pins the two together. Assumptions the spec left open are listed
in `fingerprints_gemini.UNSPECIFIED` (Helium/Flash on Pro and Ultra, Hydrogen's
default effort, Carbon's Antigravity context cap, `carbon_guard_frac=0.85`, `demote_after=2`).

## Validation (local only)

- `test_router_gemini_parity.py`: 39 passed. `test_router.py` at `origin/dev` before the change: 84 passed.
- Python blast radius (router, grok, gemini, meta and mistral parity, catalog runtime, metrics, reporting, store parity, app) on the tree merged with `origin/dev` 06e1343: 562 passed, 2 skipped (the skips were not individually examined).
- Node blast radius (catalog, peek, peek_adapters, plugin_model_ids, policy_parity, savings, reports): 157 of 157. Control at `92559ba` with the identical selection: 157 of 157. An earlier run showed 5 failures; four were my own sparse checkout lacking `cli/assets/plugin` (passed once added) and one was the pin above.
- `check-policy-parity.js --check`: 162,000 decisions agree. `sync-prices.js --check`: 93 ids agree, in sync.
- Mutation check (red-green-red): 9 deliberate breaks (Carbon weight 3x to 1x, Carbon-xhigh redirect, Argon alias, Flash window moved in the catalog, Carbon window broken in the catalog, Helium/Hydrogen order, Orchestrator effort, Flash price guard, private tier band) each turned a named test red; every file was restored.
- The corpora prove the policy table, not classification accuracy.
- Not run: any call to Google. Hosted/production proof: N/A, nothing is deployed or wired.

## Follow-ups

- Add a Google-facing route in `app.py` (auth, upstream URL, usage accounting), then run
  `decide_for_vendor` from it. Until then the Gemini layer is dormant.
- Decide the HARD default. The spec's per-attempt API figures put Carbon High ($4.12) below
  Neon XHigh ($5.82), yet the policy routes hard work to Neon xhigh. On Antigravity Carbon is
  3x, which reverses that. The table follows the spec; revisit with real retry data.
- Cache-read rates for the four Gemini 4 ids are not catalogued (the spec gives none).
