# Gemini / Antigravity capability-matched routing (router v2)

Date: 2026-12-20. Branch `wt/gemini-router` off `origin/dev` 8c9df97.

## What changed

| File | Change |
| --- | --- |
| `cli/assets/gateway/app/fingerprints_gemini.py` | New. Gemini model fingerprints, effort ceilings, dated price/quota schedule, plan gating, per-account error state, task classifier and `decide_gemini()`. Pure: no I/O, no globals. |
| `cli/assets/gateway/app/router.py` | Append-only: `decide_for_vendor()`. `decide()` is untouched (0 lines removed). |
| `cli/assets/gateway/tests/test_router_gemini_parity.py` | New. 35 tests: the spec's seven parity assertions, the failure modes, the router invariants, and the dispatch seam. |

## Why

Cheaper's goal is the lowest model tier and thinking level that closes the task on the first
attempt. Until now the gateway routed one vendor family (Claude) and passed any Gemini
request through unchanged (the vendor guard in `decide()`). Gemini's lineup has a model
with no top thinking level (Carbon), a model whose quota weight inside Antigravity is 3x its
API price, and a dated price cliff (Flash, 2027-01-01). A router that ignores those either
sends an unsupported effort or undercounts cost by 3x.

## Policy implemented (spec section 6)

| Task class | Route |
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

1. `fingerprints_claude.py`, `fingerprints_codex.py` and `fingerprints_grok.py` do not exist on
   any ref (checked with `git ls-tree` over every remote branch). Claude routing is the
   haiku/sonnet/opus cascade in `router.py`. `fingerprints_gemini.py` is therefore the first
   vendor module, and `decide_for_vendor()` is the only seam.
2. No "Codex parity test" exists. The existing router tests are `test_router.py` (84 tests)
   and, on another branch, `test_router_rubric_parity.py`.
3. `app.py` has no Google-facing route and calls `decide()` directly. Nothing forwards to
   Google, so this layer is **not reachable from live traffic**. It is exercised by tests only.
4. No session-clock / 5-hour meter exists for Claude, so none was extended. The weekly Carbon
   meter is an explicit input (`carbon_weekly_used_frac`).
5. The catalog tiers `*-flash` as `sonnet` by price; the spec calls Flash tier 5 / triage.
   The catalog was not re-tiered. `GeminiDecision.tier` is a separate capability band.

## Facts this module takes on the owner's word

Every model id, price, benchmark, quota weight and plan rule comes from the spec and was not
independently verified. The Flash price step is the one fact also present in
`model_prices.json`; a test pins the two together. Assumptions the spec left open are listed
in `fingerprints_gemini.UNSPECIFIED` (Helium/Flash on Pro and Ultra, Hydrogen's
default effort, Carbon's Antigravity context cap, `carbon_guard_frac=0.85`, `demote_after=2`).

## Validation (local only)

- `test_router_gemini_parity.py`: 35 passed. `test_router.py` at `origin/dev` before the change: 84 passed.
- Importers of `router`/`app` (`test_app`, `test_auth`, `test_forward_usage`, `test_reporting`) plus the two router files: 337 passed.
- `node cli/scripts/check-policy-parity.js --check`: 153,900 decisions agree. `sync-prices.js --check`: in sync.
- Mutation check (red-green-red): 7 deliberate breaks (Carbon weight 3x to 1x, Carbon-xhigh redirect removed, Argon alias removed, Flash Jan-1 step removed, Helium/Hydrogen order swapped, Orchestrator effort set, Flash-solver price guard bypassed) each turned a named test red; the module was restored afterwards.
- The corpora prove the policy table, not classification accuracy.
- Not run: any call to Google. Hosted/production proof: N/A, nothing is deployed or wired.

## Follow-ups

- Add a Google-facing route in `app.py` (auth, upstream URL, usage accounting), then run
  `decide_for_vendor` from it. Until then the Gemini layer is dormant.
- Decide the HARD default. The spec's per-attempt API figures put Carbon High ($4.12) below
  Neon XHigh ($5.82), yet the policy routes hard work to Neon xhigh. On Antigravity Carbon is
  3x, which reverses that. The table follows the spec; revisit with real retry data.
- Add Carbon, Neon, Helium, Hydrogen to `model_prices.json` via `sync-prices.js` if dashboards
  need to price them; this change deliberately did not edit the catalog.
