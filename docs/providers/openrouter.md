# OpenRouter through Cheaper

## Setup

1. Start the gateway as usual: `cheaper gateway start`.
2. Point your OpenAI-compatible tool's base URL at `http://localhost:8787/openrouter/v1`.
3. Keep your OpenRouter key where your tool already reads it (for example
   `OPENROUTER_API_KEY`). The tool sends it as `Authorization: Bearer …`. The gateway forwards
   that header **to openrouter.ai only** and never stores or logs it.

The gateway does **not** read a key from its own environment. Its proxy routes accept
unauthenticated requests on loopback, so a key held by the gateway could be spent by any web
page that POSTs to `localhost`.

The Anthropic-format endpoint is also mounted at `http://localhost:8787/openrouter/v1/messages`,
for Claude Code in bring-your-own-model mode. See
[Claude with your own models](claude-byo-models.md). It is **not yet verified against the live
OpenRouter API**.

## What gets recorded

- Rows are stored as `openrouter:<vendor>/<model>[:variant]`.
  - `cheaper peek`, the ledger and reports show the provider and the model separately
    (`splitProviderModel`).
- **Price:**
  1. The reviewed catalog first, for vendor models it knows (`anthropic/claude-sonnet-5`).
  2. Otherwise OpenRouter's own public price list, snapshotted daily by the gateway (without
     your key) to `~/.cheaper/provider-prices/openrouter/<day>.json`.
- **Variants are separate SKUs.** `:free` is $0 because OpenRouter publishes $0. `:batch` has
  its own price. A variant is never priced as its base model.
- **Refused (unpriced):**
  - entries with a per-request charge;
  - more than one long-context override;
  - reasoning billed apart from output;
  - any id not on the list.
- **Streaming usage** is recorded only if your tool sends
  `stream_options: {"include_usage": true}`. Without it the row is marked `estimate` and left
  out of every dollar figure.

## Routing (opt-in)

By default every call passes through unchanged. A call Cheaper did not change claims no saving.

To let Cheaper downgrade within one vendor:

```bash
export CHEAPER_OPENROUTER_ROUTE_VENDORS=anthropic,openai
```

A routed call must meet all of these:

- the requested model is in the reviewed catalog;
- the requested model is not a variant SKU;
- the target is a real slug in OpenRouter's list (Anthropic ids are dotted there);
- the target is no more expensive on the same reviewed price sheet.

If any condition fails, the call passes through. The response headers
`x-router-tier`, `x-router-model` and `x-router-reason` say what happened.

## Low-stakes model (opt-in, often a `:free` SKU)

```bash
export CHEAPER_OPENROUTER_LOW_STAKES_MODEL=meta-llama/llama-3.3-70b-instruct:free
```

A request you send on `/openrouter/v1` goes to that model instead only when all of these hold:

- the router's classifier finds **no** escalation signal and too few moderate ones (the cheap
  band);
- the model you asked for has a published price, so there is a real figure to compare against;
- the low-stakes model is on today's OpenRouter list and costs no more than your model.

The saving is the difference between the two published prices, both taken on the call's own day.
This is a **cross-vendor** substitution, which Cheaper otherwise refuses. That is why it only
happens when you name the model yourself.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `CHEAPER_OPENROUTER_URL` | `https://openrouter.ai/api/v1` | Upstream base |
| `CHEAPER_OPENROUTER_MODELS_URL` | `https://openrouter.ai/api/v1/models` | Public price list |
| `CHEAPER_OPENROUTER_ROUTE_VENDORS` | *(empty: no routing)* | Vendors you allow Cheaper to route within |
| `CHEAPER_OPENROUTER_LOW_STAKES_MODEL` | *(empty: off)* | Exact OpenRouter id used for low-stakes requests |
| `CHEAPER_PROVIDER_PRICES_DIR` | `~/.cheaper/provider-prices` | Snapshot directory (read by gateway and CLI) |
| `CHEAPER_PROVIDER_PRICES_DISABLE_REFRESH` | *(unset)* | `true` stops the daily fetch |
