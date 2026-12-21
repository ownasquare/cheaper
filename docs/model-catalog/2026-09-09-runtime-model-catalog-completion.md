# Runtime model catalog and quality quarantine completion

Status: `CANDIDATE_READY` (local candidate only; not pushed or deployed)

## Outcome

Cheaper can now receive reviewed model, price, tier, and routing changes without an npm
or desktop release. The gateway refreshes the official repository catalog at startup and
every 24 hours, while `cheaper catalog refresh|status` provides an explicit operator path.
Node and Python validate the same document, reject rollbacks and unsafe targets, install
atomically, retain last-good state, and expose the active catalog identity.

Provider model-list APIs are used only as account-entitlement evidence. They cannot make
a model an automatic route candidate. Every catalog row must explicitly declare
`routingEligible`; an omitted flag rejects the refresh, and a false flag keeps the model
priceable and explicitly pinnable while excluding it from automatic targets and discovery.

The 2026-09-09 bundled floor contains 81 models: 75 approved for automatic routing and
six quarantined pending quality review:

- `claude-fable-5-1`
- `claude-mythos-5-1`
- `gpt-6-astra`
- `gemini-3.8-flash`
- `gemini-3.7-flash`
- `grok-4.6`

## Implemented surfaces

- Runtime catalog loader, validator, HTTPS refresh command, atomic last-good install,
  rollback protection, human/JSON status, and approved/quarantined visibility.
- Gateway background refresh and hot reload without request-path downloads.
- Account-scoped Anthropic and OpenAI-compatible `/models` discovery, partitioned by a
  non-reversible in-memory credential fingerprint with explicit operator pins taking
  precedence.
- OpenAI-compatible family selection for OpenAI, xAI, Mistral, and DeepSeek.
- Catalog-driven gateway route maps and dynamic `/healthz` catalog/model/family data.
- Active-catalog provenance: reporting, metrics, and the catalog digest now read the
  same in-memory catalog that prices calls, including when a malformed refresh leaves
  last-good data active.
- Updated current OpenAI, Anthropic, Google, xAI, and Mistral rows and regenerated the
  single shipped Python JSON projection.
- Gemini remains pricing/catalog coverage only; a native Gemini protocol adapter was
  deliberately not implied or added.

## Safety invariants verified

- Unknown model ids remain unpriceable; exact matching never borrows a sibling's rate.
- A catalog with an omitted approval flag, invalid/reversed date window, duplicate
  canonical id, cross-family target, unsafe tier substitution, quarantined target, or
  divergent representative map is rejected in both runtimes.
- The one reviewed missing-tier fallback remains DeepSeek's middle slot because its
  current catalogued lineup has no middle-class model. A fallback cannot point upward,
  bypass an available exact tier, or use a quarantined model.
- A catalog-only promotion from quarantined GPT-6 Astra to an approved OpenAI top target
  activates without a package release in the runtime-loader test.
- A provider response listing quarantined Claude Fable 5.1 does not promote it; discovery
  chooses the next approved accessible candidate.
- Provider credentials are not persisted or returned from health/status data, and cache
  entries are partitioned by credential plus organization/project identity.

## Local validation evidence

- `node cli/scripts/sync-prices.js --check`
  - 18 route targets resolve.
  - 0 unratcheted tier mismatches.
  - 88 Node/Python pricing identities agree.
  - Generated table is current.
- Selected Node regression matrix, serial execution: 310/310 passed.
  - Catalog, CLI/help, freshness, gateway, install/stop-trippin, peek, policy parity,
    reports, savings, and tagline files.
- Selected Python regression matrix: 379/379 passed.
  - App, forwarding, catalog runtime, router, reporting, store parity, metrics, and
    model discovery files.
- Python pricing self-check passed for catalog date `2026-09-09`.
- Node syntax checks and Python `py_compile` passed for every changed runtime module.
- `git diff --check` passed.
- `npm --cache /private/tmp/cheaper-npm-cache pack --dry-run --json` passed and included
  both new shipped modules: `src/catalog.js` and `assets/gateway/app/model_discovery.py`.
  The first dry run using the user's default npm cache was not a product result: npm
  could not open its root-owned cache path. The isolated writable cache rerun is the
  completed packaging proof.
- Manual CLI readback passed:
  - Catalog source: bundled.
  - Catalog date: `2026-09-09`.
  - Model counts: 81 total, 75 approved, 6 quarantined.

The only test warning is Starlette's existing TestClient/httpx deprecation notice; the
selected suites had no test failures or skips.

## Acceptance cells not run

- `HOST-1` — remote raw-catalog readback and clean-client adoption: unrun because this
  task did not authorize push, merge, npm publication, or deployment.
- `LIVE-1` — real Anthropic/OpenAI/xAI/Mistral/DeepSeek account discovery and inference:
  unrun because no provider credentials were requested or used.
- Native Gemini routing: not applicable to this candidate; only pricing/catalog support
  exists until a native Gemini protocol adapter is implemented.
- Rendered browser/viewport proof: not applicable; no rendered UI changed.

## Release boundary

This candidate is ready for review and publication, but it is not a production or hosted
acceptance claim. After an authorized push/merge, read back the exact raw catalog bytes
from `ownasquare/cheaper` `main`, refresh from a clean client, confirm the active digest
and quarantine list, then run credentialed provider discovery/inference checks for each
configured provider family before declaring release acceptance.
