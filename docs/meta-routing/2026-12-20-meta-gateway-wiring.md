# Meta route wired into the gateway (opt-in)

Date: 2026-12-20 · Branch: `wt/meta-wiring` · Builds on `2026-12-20-meta-router.md` · Default: **off**

## What changed

| File | Change |
| --- | --- |
| `cli/assets/gateway/app/meta_gateway.py` | New, pure (no FastAPI/httpx). Parses `ROUTER_META_UPSTREAMS`, builds the upstream URL, headers and body, keeps passive provider health, and decides whether a response is a quota signal. |
| `cli/assets/gateway/app/app.py` | `/v1/messages` and `/v1/chat/completions` serve a request that **names a Meta model** through `decide_meta`; `_forward` gains an optional `fallback` hook that runs once, before any byte is relayed, on a quota signal. `/healthz` reports `meta` (ids and flags only). |
| `cli/assets/gateway/app/fingerprints_meta.py`, `router.py` | `select_provider` / `decide_meta` / `meta_fallback_route` take a `usable(model, provider)` filter so only providers the operator configured are candidates. `decide()` is still untouched. |
| `tests/test_meta_gateway.py`, `tests/test_app_meta_wiring.py` | New: 36 pure tests and 21 wire-level tests against a mocked upstream. |

## Switches (all unset = the gateway behaves exactly as before)

* `ROUTER_META_UPSTREAMS` — JSON, provider id → `{url, key_env, api, models}`. `key_env` is the **name** of the variable holding the key. `api` is `openai-chat` (default) or `anthropic-messages`; the operator is the authority on what each upstream speaks. `models` maps a canonical route-target id to that provider's own model id. Bad entries are ignored with a logged reason; the gateway never fails to start over it.
* `ROUTER_META_FALLBACK=true` — also overflow another vendor's quota-exhausted answer to Meta.
* `ROUTER_META_UNHEALTHY_TTL_S` (300), `ROUTER_META_FALLBACK_MIN_RETRY_AFTER_S` (30).

## Behaviour

* **Meta-named request** → `decide_meta` → the cheapest usable healthy provider, with the provider's own key and model id. If nothing is usable it is **passed through untouched** to the normal upstream; it never enters `decide()`, which would read an unrecognised model as "no ceiling" and answer it with a Claude model.
* **No translation.** A request is only sent to a provider declared to speak the format it arrived in. There is no Anthropic ⇄ OpenAI conversion, so a Claude-format (`/v1/messages`) overflow needs an `anthropic-messages` provider.
* **Credential isolation.** The caller's `Authorization` / `x-api-key` / org headers are never forwarded to a Meta provider (`MetaGateway.headers` takes no request). `reasoning_effort`, `reasoning` and `thinking` are stripped.
* **Provider stays internal.** Response headers carry tier/model/reason as before, plus `x-router-meta-fallback: 1` on an overflow. The provider id never reaches the caller; `/healthz` lists provider ids but no URL, key name or model mapping.
* **Quota signal** (`is_quota_signal`): 402, or 429 unless `retry-after` is under 30 s. **This is a heuristic**: 429 is used for both a per-minute rate limit and an exhausted allowance, and the status cannot tell them apart; 5xx/529 never count. The original quota-failed call is neither recorded nor returned when a fallback happens; the Meta call is recorded with `original_model` set to the model it replaced.
* **A fallback that fails costs nothing**: any exception is logged and the caller gets the original response.
* **Health** is passive: a 5xx, 401 or 403 (or a connection error) marks that provider unhealthy for 300 s; a 429 says nothing; other statuses mark it healthy. The next request then ranks past it. There is no in-request retry on a second provider and no daily probe job.

## Validation (observed)

* 519 passed, 2 skipped across the new files, `test_router_meta_parity`, `test_router`, the Mistral and Grok parity files, `test_app`, `test_auth`, `test_forward_usage` and `test_reporting` (heavy-run, local).
* `pricing.py` self-test passed; `check-policy-parity.js`: 155,520 decisions in sync.
* Six mutations on a scratch copy each turned named tests red: forwarding caller credentials, treating every 429 as exhaustion, ignoring the fallback flag, letting a Meta-named passthrough reach `decide()`, not stripping effort fields, letting a fallback exception propagate. Restored: 122 passed.

## Not verified

* No real Meta provider was contacted. URLs, key names, provider-side model ids, and whether a provider really speaks `anthropic-messages` are operator-supplied; prices and benchmarks remain the owner's unverified spec figures.
* Wonder is "fixed at max" in the fingerprint table, but no effort field is sent because the provider-side field name is unknown.
* `test_auth.py`'s route-gating checks passed, but no new authenticated route was added (`/healthz` stays unauthenticated and now includes `meta`).

## Follow-ups

1. Try it against one real provider (OpenRouter is the likeliest `openai-chat` candidate) and record the actual model ids.
2. Daily provider-health probe (the spec's "refreshed daily"); until then health is passive.
3. Anthropic ⇄ OpenAI translation if overflow across wire formats is wanted.
