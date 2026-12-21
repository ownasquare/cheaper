# Runtime model catalog and account-aware routing plan

> Execution plan for the 2026-09-09 request to keep Cheaper current as model providers release new models, without requiring a new npm/desktop release for every catalog change.

## Frozen product promise

- Cheaper refreshes its model catalog from the official `ownasquare/cheaper` catalog channel at runtime and keeps a validated last-known-good local copy.
- A catalog refresh never blocks a routed request, never sends prompt or usage data, and never replaces the local copy when download, parsing, schema, identity, safe-tier, quarantine, or price validation fails.
- The gateway intersects quality-approved catalog routing candidates with the models exposed to the caller's API credential. Provider availability proves entitlement, not quality: every catalog entry must explicitly declare `routingEligible`, and newly catalogued models remain quarantined (`false`) until a reviewed catalog explicitly approves them for automatic routing.
- Quarantined models remain priceable, visible, and explicitly pinnable; they cannot become an automatic tier target or discovery candidate merely because a provider labels them latest.
- Explicit `ROUTER_MODEL_*` and `OPENAI_MODEL_*` operator overrides keep precedence over automatic selection.
- Anthropic and the configured OpenAI-compatible provider are the routing surfaces in scope. OpenAI, xAI, and Mistral use provider model discovery; Google/Gemini remains catalogued for pricing and ready for a future native protocol adapter, but this change does not pretend the current gateway can rewrite Gemini-native requests.
- Existing exact-match pricing remains fail-closed: an unknown model is unpriceable and is never assigned a sibling's rate.
- Historical calls continue to use their call-day pricing windows; runtime refresh changes future routing and makes newly catalogued calls priceable without rewriting old event identities.
- No provider key is persisted, logged, or sent anywhere except that provider's own model-list and inference endpoints.

## Current contract read

- `cli/src/peek/models.js` is the authored bundled catalog and exact-id resolver.
- `cli/src/peek/pricing.js` owns family/tier route targets and prospective savings.
- `cli/scripts/sync-prices.js` projects those values into `cli/assets/gateway/app/model_prices.json`.
- `cli/assets/gateway/app/pricing.py` loads that generated file only at process import.
- `cli/assets/gateway/app/app.py` currently holds a second OpenAI model map and exposes Anthropic plus one OpenAI-compatible Chat Completions route.
- `cli/assets/gateway/app/router.py` performs the same-family, requested-tier, quality-floor, and dollar-ceiling checks.
- The provider Models APIs expose account availability. They do not provide enough uniform pricing/capability metadata to replace the reviewed Cheaper catalog for every provider.

## Implementation tasks

1. Add strict catalog-document validation and runtime selection to the Node catalog owner.
   - Keep the bundled catalog as the always-available floor.
   - Load `~/.cheaper/catalog/current.json` (or a test/operator path) only when it is valid and not older than the bundled floor.
   - Export catalog source/trust metadata for status and tests.

2. Add a zero-dependency catalog refresh command and automatic gateway refresh loop.
   - `cheaper catalog refresh|status`.
   - Download over HTTPS with byte and time bounds.
   - Validate before an atomic `0600` write.
   - Keep failures in status while leaving the active catalog untouched.
   - Refresh asynchronously when the gateway starts and every 24 hours thereafter; keep ordinary CLI/tagline latency unchanged.

3. Make the Python gateway consume the same runtime catalog.
   - Validate and activate a newer cached catalog at startup.
   - Check only the local file's mtime on the request path and parse only after a change.
   - Atomically replace catalog globals and invalidate resolution caches.
   - Expose active catalog metadata and resolved model maps in `/healthz`.

4. Add account-aware model discovery.
   - Query Anthropic `/v1/models` and the configured OpenAI-compatible provider `/v1/models` with only the provider auth/version headers.
   - Cache by a non-reversible in-memory credential fingerprint and provider, with a bounded TTL.
   - Select the first catalog candidate in each tier that the credential can access.
   - Preserve explicit per-tier environment overrides.
   - Fail open to the already validated bundled/runtime route map when discovery is unavailable; never fail the user's inference request because discovery failed.

5. Generalize the OpenAI-compatible lane.
   - Infer or accept `OPENAI_COMPAT_FAMILY=openai|xai|mistral|deepseek`.
   - Use that family's catalog map, availability endpoint, and health metadata while retaining the same Chat Completions forwarding contract.
   - Keep Gemini accurately documented as pricing/catalog coverage only until a native adapter exists.

6. Refresh the bundled floor using current first-party documentation.
   - OpenAI: GPT-6 Astra plus corrected GPT-5.6 Sol pricing.
   - Anthropic: Claude Fable/Mythos 5.1 and permanent Sonnet 5 pricing.
   - Google: Gemini 3.8 Flash launch/standard window.
   - xAI: Grok 4.6.
   - Add the newest models as priceable but quarantined until their capability and behavior are reviewed, then regenerate the Python JSON projection.

7. Update help, README, and completion documentation.
   - Explain update cadence, privacy, cache/fallback behavior, overrides, account entitlements, and the native Gemini boundary.
   - Record local validation separately from hosted/catalog-channel deployment.

## Focused validation matrix

| ID | Phase | Surface | Assertion | Evidence |
|---|---|---|---|---|
| CAT-1 | PREPARE | Node catalog loader | valid newer runtime catalog wins; malformed/older/duplicate/unsafe catalog loses to bundled floor | focused Node catalog tests |
| CAT-2 | PREPARE | refresh writer | success writes atomically; timeout/non-2xx/oversize/invalid payload leaves current bytes unchanged | focused Node catalog tests |
| CAT-3 | PREPARE | gateway refresh loop | startup refresh is non-blocking; refresh repeats at most daily; failure preserves last-good routing | focused gateway/catalog tests |
| CAT-4 | PREPARE | Python catalog loader | newer cached catalog activates and cache invalidation makes new IDs resolvable; invalid catalog does not activate | focused Python pricing/catalog tests |
| DISC-1 | PREPARE | Anthropic discovery | newest quality-approved accessible candidate is selected; quarantined/inaccessible models fall back to the next approved accessible candidate | pure discovery tests plus HTTP integration mock |
| DISC-2 | PREPARE | OpenAI-compatible discovery | OpenAI/xAI/Mistral/DeepSeek response envelopes select only approved candidates within the configured family | pure discovery tests plus HTTP integration mock |
| DISC-3 | PREPARE | credentials | cache identities are fingerprints only; provider auth is not written or exposed by health | source assertion and focused tests |
| ROUTE-1 | PREPARE | router | explicit environment override beats discovery; same-family, quality-floor, and dollar ceilings remain enforced | router and app tests |
| ROUTE-2 | PREPARE | quality quarantine | unapproved models are priceable and explicitly pinnable but rejected as automatic targets/candidates | Node/Python catalog and discovery tests |
| PARITY-1 | PREPARE | Node/Python pricing | generated table is current and both runtimes resolve/price every catalog ID identically | sync-prices and policy parity gates |
| DOC-1 | PREPARE | help/README | command, default channel, privacy, fallbacks, supported provider lanes, and Gemini limitation agree | CLI help tests and residual text scan |
| HOST-1 | POSTCHECK | remote catalog channel | merged `main` raw catalog serves the exact candidate bytes and a clean client refresh adopts it | unrun until push/merge is explicitly authorized |
| LIVE-1 | POSTCHECK | real provider accounts | real Anthropic/OpenAI/xAI/Mistral credentials list models and route to the expected accessible candidate | unrun unless credentialed provider validation is explicitly authorized and available |

## Test selection by blast radius

- Changed owners: catalog loader/refresher, pricing route map, gateway pricing loader, provider discovery, gateway handlers, CLI dispatcher/help.
- Computed importers: `peek` pricing/classification/tagline/store/report surfaces, sync-prices, policy parity, gateway router/app/metrics/reporting/store.
- Selected local proof will use syntax checks first, then explicit Node test files and explicit Python test files only. No bare full-suite or whole E2E run.
- Browser/visual cells are N/A: no rendered UI is changed.
- Deployment/provider cells remain explicitly unrun in this task unless separately authorized.
