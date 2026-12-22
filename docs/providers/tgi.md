# Text Generation Inference (TGI) and HF Inference Endpoints through Cheaper

## Setup

```bash
export CHEAPER_TGI_URL=http://<your-host>:8080/v1   # the endpoint's OpenAI-compatible base
```

Then point your tool at `http://localhost:8787/tgi/v1`. If `CHEAPER_TGI_URL` is unset, the mount
answers **503 provider_not_configured** rather than forwarding anywhere.

## What gets recorded

- Rows are stored as `tgi:<model>`, with token counts when the endpoint reports usage.
- They are **always unpriced**. Endpoints bill per hour of hardware, not per token, so any
  per-call dollar figure would be invented. These calls count under `counts.unpriced` and never
  under spend or savings.

## Routing

None. Calls always pass through.
