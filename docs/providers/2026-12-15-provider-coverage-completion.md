# Provider coverage — completion record (2026-12-15)

Branch `wt/provider-coverage`, cut from `origin/dev` `c35196e`. It merged `origin/dev` `8c9df97`
(the harness-adapters landing) before the proof runs. The gap list behind this work is in
[2026-12-15-provider-gap-audit.md](2026-12-15-provider-gap-audit.md).

## What changed and why

| Surface | Change | Why |
|---|---|---|
| `cli/assets/gateway/app/provider_prices.py` (new) | Parses the `openrouter:` / `hf:` / `tgi:` id markers. Normalises the public OpenRouter list (USD per token, as strings) and HF list (USD per million, as numbers) into $/M sheets. Writes and reads dated snapshots, and refreshes them without credentials. | Prices aggregator SKUs from the provider's own published price, failing closed. |
| `pricing.py` `resolve_model` | Handles provider-marked ids first. OpenRouter ids go to the reviewed catalog, then the OpenRouter sheet. HF ids use the HF sheet only. TGI ids get no price. | Every reader (`metrics`, `store`, `reporting`, `router`) gets the same answer with no other change. |
| `app.py` | Adds the `/openrouter/v1`, `/hf/v1` and `/tgi/v1` mounts, each with its own catch-all, plus `/openrouter/v1/messages`. Other changes: <ul><li>opt-in OpenRouter routing (`CHEAPER_OPENROUTER_ROUTE_VENDORS`);</li><li>the namespace guard on `/v1/messages` and `/v1/chat/completions`;</li><li>capture of the HF `x-inference-provider` header (charset-clamped);</li><li>a `providers` block in `/healthz`.</li></ul> | Gaps G1 to G5 and G9 in the audit. |
| `cli/src/peek/provider_prices.js` (new), `models.js`, `pricing.js` | Node reader for the same snapshots, `resolveModel` marker handling, `splitProviderModel` and `priceSource`. | The CLI prices gateway rows exactly as Python does, and can tell the provider and the model apart. |
| Tests | `gateway/tests/test_providers.py` (new), `cli/test/provider_prices.test.js` (new), `conftest.py` (an isolated price directory and no fetch). | Contract tests per provider with mocked upstreams, plus Node/Python parity to the cent. |
| B12 (#5, #6, #7, #15, #123) | `/local/v1` with `local:` ids priced at $0 billed (both runtimes); `CHEAPER_OPENROUTER_LOW_STAKES_MODEL`; `CHEAPER_HF_CHEAPEST_PROVIDER` (live providers only); `metrics.summary()["by_provider"]`. | Provider breadth from the backlog. The cross-provider part of B10 is a proposal only (`2026-12-15-b10-cross-provider-fallback.md`). |
| Docs | `docs/providers/*.md`, a README section, and a CHANGELOG entry. | Setup instructions and the honesty rules for each provider. |

`model_prices.json` was **not** edited. The catalog-refresh lane owns it, and discovered prices
never go into it.

## Validation

Results are recorded in the proof receipts and copied below by the merge step.

- Python, explicit paths, run through heavy-run:
  - `test_providers.py`
  - `test_app.py`
  - `test_forward_usage.py`
  - `test_router.py`
  - `test_auth.py`
  - `test_metrics.py`
  - `test_catalog_runtime.py`
  - `test_store_parity.py`
  - `test_reporting.py`
- Node, explicit paths, run through heavy-run:
  - `sync-prices.js --check` (the Node/Python catalog parity check);
  - `check-policy-parity.js --check`;
  - `node --test` on `provider_prices`, `catalog`, `peek`, `policy_parity`, `store` and
    `peek_reconciliation`.

## Proof boundaries

- **Observed:** the shapes and units of the public OpenRouter and HF model lists, fetched
  2026-12-15 with no credentials.
- **Mocked only:** every forward, stream, error and routing path. No real or paid call was made.
- **Unverified:**
  - the live OpenRouter `/v1/messages` (Anthropic-format) endpoint;
  - whether HF always sends `x-inference-provider`;
  - whether OpenRouter and HF include streaming usage without `stream_options.include_usage`.
- **Not deployed or published.** There is no hosted surface: the gateway runs locally on the
  user's machine. Nothing was sent to npm.
