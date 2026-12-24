# Provider gap audit — OpenRouter, Hugging Face, TGI, and bring-your-own models

Date: 2026-12-15. Base: `origin/dev` at `c35196e`. Branch: `wt/provider-coverage`.

This audit covers whether Cheaper works when a user picks a model provider or model that is not
Anthropic-direct or OpenAI-direct. It records what was **read** in the code and what was
**observed** from the providers' public model lists. Anything inferred is marked as inferred.

## What was read

- Gateway (`cli/assets/gateway/app`, symlinked as `gateway/`): `app.py`, `router.py`,
  `pricing.py`, `model_discovery.py`, `metrics.py` (`record`, `summary`), `store.py`
  (`derive_row`), `auth.py`.
- CLI: `cli/src/peek/models.js`, `cli/src/peek/pricing.js`, `cli/src/freshness.js`, and the
  `ANTHROPIC_BASE_URL` hints in `install.js`, `gateway.js` and `logs.js`.
- Tests: `test_router.py` (the vendor guard), `test_forward_usage.py` and `test_app.py` (the
  `httpx.MockTransport` pattern), and `test_store_parity.py` (the Node and Python cross-runtime
  check).

## What was observed (public endpoints, no credentials)

- `GET https://openrouter.ai/api/v1/models` returned 473 models.
  - `pricing` is given in **USD per token, as strings** (`"0.000002"` means $2 per million tokens).
  - Optional pricing keys: `input_cache_read`, `input_cache_write`, `input_cache_write_1h`,
    `request`, `image`, `web_search`, `internal_reasoning`, `audio`, and `overrides` (long-context
    tiers, gated on `min_prompt_tokens`).
  - 116 ids carry a variant suffix: 89 `:batch`, 14 `:free`, 13 `:tee`.
  - Some entries charge per request (for example `google/lyria-4`: prompt 0, completion 0,
    request 0.1).
- `GET https://router.huggingface.co/v1/models` returned 106 models. Each one lists `providers[]`
  with `pricing: {input, output, input_cache_read?}` in **USD per million tokens, as numbers**. 442
  provider rows, every one priced. The same model costs different amounts at different providers.

## Gaps found (before this change)

| # | Gap | Where | Effect |
|---|---|---|---|
| G1 | There is no OpenRouter or HF upstream. The only option is the single `OPENAI_UPSTREAM_URL` switch, and family detection knows only openai, xai, mistral and deepseek. | `app.py` `_compatible_family` | A user cannot run Anthropic and OpenRouter side by side, and OpenRouter traffic is filed under "openai". |
| G2 | A routed id is rewritten into the wrong namespace. `decide()` returns bare catalog ids (`gpt-5.4-mini`, `claude-haiku-4-5`). OpenRouter expects `openai/gpt-5.4-mini` and dotted Anthropic slugs (`anthropic/claude-haiku-4.5`). | `app.py` `chat_completions` | With `OPENAI_UPSTREAM_URL` pointed at OpenRouter, every downgrade becomes an "unknown model" error. |
| G3 | `extract_available_ids` strips the vendor prefix, so "available" cannot tell `openai/x` from `x`. | `model_discovery.py` | Discovery reports a bare id as available on OpenRouter when it is not. |
| G4 | **Credentials cross providers.** The `/{path}` catch-all always forwards to the Anthropic upstream with the caller's `Authorization`. | `app.py` `passthrough` | An OpenRouter or HF client pointed at the gateway that calls `/v1/models` sends its OpenRouter or HF key to `api.anthropic.com`. |
| G5 | **Foreign-namespace ids fail open.** By design, `decide()` routes ids it does not recognise (pinned by `test_the_vendor_guard_is_narrow`). That holds for `totally-made-up`, but an id that names its vendor explicitly (`z-ai/glm-4.6`, `scaledown/toolcall:free`) also has no family, no tier and no price. So no ceiling applies, and on `/v1/messages` it can be swapped for a paid Claude model. | `router.py` `decide`, `app.py` | A bring-your-own model (including Claude Code with a custom `ANTHROPIC_MODEL`) can be silently substituted. A `:free` model can be replaced by a paid one. |
| G6 | `:free`, `:batch` and `:tee` are separate SKUs. The catalog never matches them, which is correct, but nothing else prices them either. | `pricing.py`, `models.js` | Each such call lands in `unpriced.model_not_in_catalog`. That is honest but uninformative. |
| G7 | HF repo ids (`org/Model:provider`) resolve against the vendor catalog whenever the stripped name happens to collide with an entry. That prices a hosted open-weight call at the model author's first-party API price. | `normalize_id` | Inferred: no colliding HF id exists in today's catalog, so this is latent. |
| G8 | TGI and Inference Endpoints bill per hour. No per-token price exists. | — | Any figure would be invented. Such calls must stay unpriced. |
| G9 | The row carries no provider, so peek, the ledger and reports cannot tell an OpenRouter call from an Anthropic-direct call of the same model. | `metrics.record` (`source` only) | Attribution is lost. |
| G10 | The JS `rate(ref, tier)` falls back to a family representative when a model is unknown. | `pricing.js` `rate` | This needs watching. It is not on the ledger path (`costOfModel` is), so no change was made. |
| G11 | Streamed OpenAI-compatible responses carry usage only when the client sends `stream_options.include_usage`. | `_SseUsageSniffer` | Inferred from the OpenAI-compatible spec, not verified against OpenRouter or HF live. Without that flag the row stays `usage_source=estimate`, which is excluded from dollars. That is correct and honest. |

## What this change does (summary; details are in the provider docs)

- **Per-provider mounts** (G1, G4): `/openrouter/v1/*`, `/hf/v1/*`, `/tgi/v1/*`. Each has its own
  catch-all, so a credential only ever goes to the upstream its client named.
- **Provider-marked row ids** (G9): rows store `openrouter:<id>`, `hf:<id>` or `tgi:<id>`. The
  provider and the model are now separate fields in the CLI (`splitProviderModel`).
- **Dated provider price sheets** (G6, G7, G8):
  - Snapshots of the public lists are written to `~/.cheaper/provider-prices/<provider>/<day>.json`
    and read by **both** runtimes.
  - Lookup is by exact id. Variant suffixes are separate SKUs.
  - Entries with a per-request charge, more than one override, or a separate reasoning rate are
    refused (left unpriced).
  - HF is priced only when the serving provider is known and listed, or when every provider charges
    the same price.
  - `tgi:` is never priced.
  - A row is priced from the snapshot dated on or before the row's day, so a later list cannot
    restate history.
- **Namespace guard** (G2, G5): an id that names a vendor namespace (`x/y`) passes through on
  `/v1/messages` and `/v1/chat/completions`. On `/openrouter`, routing is **opt-in per vendor**
  (`CHEAPER_OPENROUTER_ROUTE_VENDORS`). The routed target must be:
  - a real slug in OpenRouter's own list;
  - priced from the same reviewed catalog as the requested model;
  - no more expensive than the requested model.

  Otherwise the call passes through. A call Cheaper passes through claims no savings.
- **Not done: server-side key injection.** The gateway's `/v1/*` routes are unauthenticated on
  loopback, so a local web page could POST to them. Adding the user's key on the server would let
  such a page spend the user's money. Keys stay in the client's own environment.

## Backlog items B12 (#5, #6, #7, #15, #123) handled in the same branch

| Item | What shipped | Honesty rule |
|---|---|---|
| #5, #6: open and `:free` models for low-stakes work | `CHEAPER_OPENROUTER_LOW_STAKES_MODEL` (opt-in) | Only for requests in the classifier's cheap band. Both models must have a published price, and the target must cost no more. |
| #7: local models | `/local/v1` mount (`CHEAPER_LOCAL_URL`), rows `local:<model>` | Recorded as $0 **billed** spend with the price source `local`. |
| #15: the cheapest provider for a model | `CHEAPER_HF_CHEAPEST_PROVIDER` (opt-in) | Pins the cheapest **live** HF provider, but claims no saving: an unpinned request has no single price to compare against. |
| #123: spend by provider | `summary()["by_provider"]` | Unpriced calls are shown for each provider, so a mostly-unpriced provider never reads as cheap. |

For OpenRouter, #15 is **not** implemented. Its list gives one price per model, and the price at
each upstream endpoint was not verified, so asking it to sort providers by price could not be
priced honestly.

The cross-provider part of **B10** (falling back to another provider on a 429) is recorded as a
proposal in [2026-12-15-b10-cross-provider-fallback.md](2026-12-15-b10-cross-provider-fallback.md).
It needs gw-cache-guard's same-vendor tier walk to land first.

## Remaining gaps (not fixed here)

- HF routing between models is not offered. Prices are per provider, and the router has no
  reviewed HF tier map.
- G10 is noted but unchanged.
- OpenRouter's Anthropic-compatible `/v1/messages` is mounted (passthrough-only by default). It has
  **not been verified against the live OpenRouter API**.
- The report and dashboard UIs do not yet show the price source ("catalog", "openrouter", "hf").
  The data is available through `pricing.price_source()`.
