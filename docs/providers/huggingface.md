# Hugging Face Inference Providers through Cheaper

## Setup

1. Point your OpenAI-compatible tool's base URL at `http://localhost:8787/hf/v1`. Calls go to
   `https://router.huggingface.co/v1`.
2. Keep your HF token where your tool reads it (for example `HF_TOKEN`). The tool sends it as
   `Authorization: Bearer …`. It is forwarded to Hugging Face only, and never stored or logged.

Model ids take any of these forms:

- `org/Model`
- `org/Model:provider` (pin an inference provider, such as `:together` or `:novita`)
- `org/Model:fastest`, `org/Model:cheapest` or `org/Model:preferred` (a selection policy)

## What gets recorded

- Rows are stored as `hf:<org/Model>[:provider]`.
  - If you did not pin a provider and HF reports which one served the call (the
    `x-inference-provider` response header), the row records that provider.
- **Price** comes from HF's own public list, snapshotted daily to
  `~/.cheaper/provider-prices/hf/<day>.json`. HF publishes $/M per provider.
  - A pinned or reported provider is priced at that provider's row.
  - An unpinned model is priced only when **every** provider charges the same. Otherwise the
    call is **unpriced**: without knowing the provider, the price is unknown.
  - HF calls are **never** priced from the vendor catalog. A hosted open-weight model does not
    cost the same as the model author's first-party API.

## Routing

No model substitution happens. Calls on `/hf/v1` keep the model you asked for. Routing between
models would need a reviewed HF tier map and a price that is stable across providers, and
neither exists yet.

### Cheapest provider for your model (opt-in)

```bash
export CHEAPER_HF_CHEAPEST_PROVIDER=true
```

An unpinned model, or one with the `:cheapest` policy, is pinned to the **live** provider with
the lowest price in today's sheet, compared on a fixed basket. Ties go to the alphabetically
first provider name.

- Your bill is the lowest listed price.
- Cheaper **claims no saving** for it. An unpinned request has no single price to compare
  against, so the row is recorded as a passthrough at the provider that actually served it.
- A provider you pinned yourself is never changed.
- Providers that are not `live` are never quoted and never picked.

## Configuration

| Variable | Default |
|---|---|
| `CHEAPER_HF_URL` | `https://router.huggingface.co/v1` |
| `CHEAPER_HF_MODELS_URL` | `https://router.huggingface.co/v1/models` |
| `CHEAPER_HF_CHEAPEST_PROVIDER` | *(unset: off)* |
