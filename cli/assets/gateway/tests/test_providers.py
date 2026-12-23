"""Provider mounts (OpenRouter, Hugging Face, TGI) and provider price sheets.

Every upstream is an ``httpx.MockTransport``: no real network, no paid call. Each
provider gets the same five contracts -- forward, stream, error, unknown model, and
pricing fallback -- plus the honesty rules the whole feature rests on:

  * a call Cheaper passed through claims NO saving;
  * an id with no published price is UNPRICED, never $0 and never a neighbour's rate;
  * a variant SKU (``:free``/``:batch``) is never priced as, or routed to, its base model;
  * a key only ever reaches the upstream its client named.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import httpx  # noqa: E402
import pytest  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402

import pricing  # noqa: E402
import provider_prices as pp  # noqa: E402

# Yesterday (UTC), not today: a ledger row is priced by its LOCAL day, which west of UTC is still the day before for
# part of every evening, and a sheet dated after the row's day does not apply to it.
DAY = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y-%m-%d")


def _dotted(bare: str) -> str:
    """OpenRouter spells Anthropic versions with a dot: claude-haiku-4-5 -> claude-haiku-4.5."""
    import re
    return re.sub(r"-(\d+)-(\d+)$", r"-\1.\2", bare)


# Derived from the live route map, so the fixture keeps meaning the same thing after a
# catalog refresh moves the tier targets.
HAIKU_SLUG = f"anthropic/{_dotted(pricing.ROUTE_TARGETS['anthropic']['haiku'])}"
OPUS_REQUEST = f"anthropic/{pricing.ROUTE_TARGETS['anthropic']['opus']}"

# Shaped exactly like the observed public payloads (2026-12-15): OpenRouter publishes
# USD PER TOKEN as strings; HF publishes USD PER MILLION as numbers, per provider.
OR_PAYLOAD = {"data": [
    {"id": HAIKU_SLUG, "pricing": {
        "prompt": "0.000001", "completion": "0.000005", "input_cache_read": "0.0000001",
        "input_cache_write": "0.00000125", "web_search": "0.01"}},
    {"id": "anthropic/claude-sonnet-9.9", "pricing": {
        "prompt": "0.000002", "completion": "0.00001", "input_cache_read": "0.0000001",
        "input_cache_write": "0.0000025", "input_cache_write_1h": "0.000004"}},
    {"id": "anthropic/claude-sonnet-9.9:batch", "pricing": {
        "prompt": "0.000001", "completion": "0.000005"}},
    {"id": "meta-llama/llama-3.3-70b-instruct", "pricing": {
        "prompt": "0.00000013", "completion": "0.0000004"}},
    {"id": "meta-llama/llama-3.3-70b-instruct:free", "pricing": {
        "prompt": "0", "completion": "0"}},
    {"id": "google/lyria-4", "pricing": {"prompt": "0", "completion": "0", "request": "0.1"}},
    {"id": "acme/split-reasoner", "pricing": {
        "prompt": "0.000001", "completion": "0.000002", "internal_reasoning": "0.000004"}},
    {"id": "openai/gpt-5.6-sol", "pricing": {
        "prompt": "0.000005", "completion": "0.00003",
        "overrides": [{"min_prompt_tokens": 272000, "prompt": "0.00001",
                       "completion": "0.000045"}]}},
]}
HF_PAYLOAD = {"object": "list", "data": [
    {"id": "deepseek-ai/DeepSeek-V4.1-Flash", "providers": [
        {"provider": "baseten", "status": "live", "pricing": {"input": 0.3, "output": 1.2,
                                                              "input_cache_read": 0.007}},
        {"provider": "together", "status": "live", "pricing": {"input": 0.5, "output": 1.5}},
        # Cheapest on paper, but not serving: must never be quoted or picked.
        {"provider": "cheapco", "status": "offline", "pricing": {"input": 0.01, "output": 0.01}}]},
    {"id": "Qwen/Qwen3-Coder", "providers": [
        {"provider": "novita", "status": "live", "pricing": {"input": 0.2, "output": 0.8}},
        {"provider": "nebius", "status": "live", "pricing": {"input": 0.2, "output": 0.8}}]},
]}


@pytest.fixture()
def sheets(tmp_path, monkeypatch):
    """An isolated price-sheet directory holding today's OpenRouter and HF snapshots."""
    monkeypatch.setenv("CHEAPER_PROVIDER_PRICES_DIR", str(tmp_path / "pp"))
    pp.invalidate()
    pp.write_snapshot("openrouter", DAY, pp.normalize_openrouter(OR_PAYLOAD), "fixture")
    pp.write_snapshot("hf", DAY, pp.normalize_hf(HF_PAYLOAD), "fixture")
    yield tmp_path / "pp"
    pp.invalidate()


# ---- normalisation: units, SKUs, refusals ----------------------------------------

def test_openrouter_per_token_strings_become_exact_dollars_per_million():
    m = pp.normalize_openrouter(OR_PAYLOAD)
    assert m["anthropic/claude-sonnet-9.9"]["in"] == 2.0
    assert m["anthropic/claude-sonnet-9.9"]["out"] == 10.0
    assert m["anthropic/claude-sonnet-9.9"]["cacheRead"] == 0.1
    assert m["anthropic/claude-sonnet-9.9"]["cacheWrite1h"] == 4.0
    assert m["meta-llama/llama-3.3-70b-instruct"]["in"] == 0.13


def test_variant_skus_are_separate_rows_and_never_merged():
    m = pp.normalize_openrouter(OR_PAYLOAD)
    assert m["meta-llama/llama-3.3-70b-instruct:free"] == {"in": 0.0, "out": 0.0}
    assert m["meta-llama/llama-3.3-70b-instruct"]["in"] == 0.13
    assert m["anthropic/claude-sonnet-9.9:batch"]["in"] == 1.0


def test_entries_our_token_split_cannot_price_are_refused():
    m = pp.normalize_openrouter(OR_PAYLOAD)
    assert "google/lyria-4" not in m, "a per-request charge is not a $0 token price"
    assert "acme/split-reasoner" not in m, "reasoning billed apart from output"
    assert m["openai/gpt-5.6-sol"]["longContext"] == {"over": 271999, "in": 10.0, "out": 45.0}


def test_hf_per_million_numbers_and_the_uniform_price_rule():
    m = pp.normalize_hf(HF_PAYLOAD)
    assert m["deepseek-ai/deepseek-v4.1-flash:baseten"] == {
        "in": 0.3, "out": 1.2, "cacheRead": 0.007}
    assert m["deepseek-ai/deepseek-v4.1-flash:together"]["in"] == 0.5
    assert "deepseek-ai/deepseek-v4.1-flash:cheapco" not in m, "an offline provider is not a price"
    # Providers disagree: an unpinned id cannot know its price.
    assert "deepseek-ai/deepseek-v4.1-flash" not in m
    # Providers agree: the unpinned id is priced.
    assert m["qwen/qwen3-coder"] == {"in": 0.2, "out": 0.8}


# ---- resolution through pricing.resolve_model ------------------------------------

def test_marker_split_and_mark_are_inverse_and_idempotent():
    assert pp.split_marker("openrouter:openai/gpt-5:free") == ("openrouter", "openai/gpt-5:free")
    assert pp.split_marker("hf:Qwen/Qwen3-Coder:novita") == ("hf", "Qwen/Qwen3-Coder:novita")
    assert pp.split_marker("claude-opus-5") == (None, "claude-opus-5")
    assert pp.mark("openrouter", "openrouter:x/y") == "openrouter:x/y"
    assert pp.mark("tgi", "my-model") == "tgi:my-model"


def test_openrouter_vendor_ids_resolve_to_the_reviewed_catalog_first(sheets):
    ent = pricing.resolve_model("openrouter:anthropic/claude-sonnet-5")
    assert ent is not None and ent["id"] == "claude-sonnet-5"
    assert "priceSource" not in ent
    assert pp.price_source("openrouter:anthropic/claude-sonnet-5") == "catalog"


def test_the_provider_sheet_fills_only_what_the_catalog_lacks(sheets):
    free = pricing.resolve_model("openrouter:meta-llama/llama-3.3-70b-instruct:free")
    assert free["priceSource"] == "openrouter" and free["in"] == 0.0
    assert pricing.cost_of_model("openrouter:meta-llama/llama-3.3-70b-instruct:free",
                                 in_tok=1000, out_tok=1000) == 0.0
    batch = pricing.resolve_model("openrouter:anthropic/claude-sonnet-9.9:batch")
    assert batch["priceSource"] == "openrouter" and batch["in"] == 1.0
    cost = pricing.cost_of_model("openrouter:anthropic/claude-sonnet-9.9",
                                 in_tok=1_000_000, out_tok=1_000_000)
    assert cost == pytest.approx(12.0)


def test_unknown_ids_are_unpriced_never_zero(sheets):
    for mid in ("openrouter:nobody/never-heard-of-it",
                "openrouter:google/lyria-4",
                "hf:deepseek-ai/DeepSeek-V4.1-Flash",          # providers disagree
                "hf:deepseek-ai/DeepSeek-V4.1-Flash:fastest",  # policy, not a provider
                "hf:meta-llama/Llama-3.3-70B-Instruct",        # not on the HF list
                "tgi:my-finetune"):                            # hourly billing
        assert pricing.resolve_model(mid) is None, mid
        assert pricing.cost_of_model(mid, in_tok=1000, out_tok=1000) is None, mid
        assert pp.price_source(mid) == "unpriced", mid


def test_hf_never_borrows_the_vendor_catalog(sheets):
    # `openai/gpt-5.5` is catalogued; through HF it is a hosted SKU we hold no price for.
    assert pricing.resolve_model("gpt-5.5") is not None
    assert pricing.resolve_model("hf:openai/gpt-5.5") is None
    ent = pricing.resolve_model("hf:deepseek-ai/DeepSeek-V4.1-Flash:baseten")
    assert ent["priceSource"] == "hf" and ent["in"] == 0.3
    assert pricing.resolve_model("hf:Qwen/Qwen3-Coder:cheapest")["in"] == 0.2


def test_a_later_snapshot_never_restates_an_earlier_day(sheets):
    pp.write_snapshot("openrouter", "2099-01-01",
                      {"meta-llama/llama-3.3-70b-instruct": {"in": 99.0, "out": 99.0}},
                      "future")
    today = pricing.resolve_model("openrouter:meta-llama/llama-3.3-70b-instruct", DAY)
    assert today["in"] == 0.13 and today["sheetDay"] == DAY
    # A day before the first snapshot has no price at all.
    assert pricing.resolve_model("openrouter:meta-llama/llama-3.3-70b-instruct",
                                 "2000-01-01") is None


# ---- cross-runtime parity: the Node reader prices the same ids identically -------

_PARITY_IDS = [
    "openrouter:anthropic/claude-sonnet-5",
    "openrouter:anthropic/claude-sonnet-9.9",
    "openrouter:anthropic/claude-sonnet-9.9:batch",
    "openrouter:meta-llama/llama-3.3-70b-instruct:free",
    "openrouter:openai/gpt-5.6-sol",
    "openrouter:google/lyria-4",
    "hf:deepseek-ai/DeepSeek-V4.1-Flash:baseten",
    "hf:deepseek-ai/DeepSeek-V4.1-Flash",
    "hf:Qwen/Qwen3-Coder:fastest",
    "tgi:my-finetune",
    "local:llama3.2:3b",
]


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_node_and_python_price_provider_ids_to_the_cent(sheets):
    repo_cli = Path(__file__).resolve().parents[3]
    toks = {"inFresh": 300_000, "cacheRead": 50_000, "outTok": 20_000}
    script = (
        "const p=require(process.argv[1]);const ids=JSON.parse(process.argv[2]);"
        "const t=JSON.parse(process.argv[3]);const o={};"
        "for(const i of ids){const c=p.costOfModel(i,t,{at:process.argv[4]});"
        "o[i]=[c==null?null:Math.round(c*1e10)/1e10,p.priceSource(i,{at:process.argv[4]})];}"
        "process.stdout.write(JSON.stringify(o));")
    out = subprocess.run(
        ["node", "-e", script, str(repo_cli / "src" / "peek" / "pricing.js"),
         json.dumps(_PARITY_IDS), json.dumps(toks), DAY],
        capture_output=True, text=True, check=True, timeout=60,
        env={**os.environ, "CHEAPER_PROVIDER_PRICES_DIR": str(sheets)})
    node = json.loads(out.stdout)
    py = {}
    for i in _PARITY_IDS:
        c = pricing.cost_of_model(i, in_tok=300_000, cache_read=50_000, out_tok=20_000, at=DAY)
        py[i] = [None if c is None else round(c * 1e10) / 1e10, pp.price_source(i, DAY)]
    assert node == py
    # Non-vacuous: the comparison covered priced AND unpriced ids from every source.
    sources = {v[1] for v in py.values()}
    assert {"catalog", "openrouter", "hf", "local", "unpriced"} <= sources


# ---- the mounts: forward / stream / error / unknown model / pricing fallback -----

@pytest.fixture()
def recorded(monkeypatch):
    import app as app_module
    calls = []
    monkeypatch.setattr(app_module.METRICS, "record", lambda **kw: calls.append(kw))
    return calls


def _client(monkeypatch, handler):
    import app as app_module
    monkeypatch.setattr(app_module, "_client",
                        httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    from fastapi.testclient import TestClient
    return TestClient(app_module.app)


def _ok_body(model, usage=None):
    return {"id": "gen-1", "object": "chat.completion", "model": model,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "hi"}}],
            "usage": usage or {"prompt_tokens": 1000, "completion_tokens": 200}}


PROVIDER_CASES = [
    ("openrouter", "https://openrouter.ai/api/v1/chat/completions",
     "meta-llama/llama-3.3-70b-instruct"),
    ("hf", "https://router.huggingface.co/v1/chat/completions", "Qwen/Qwen3-Coder"),
]


@pytest.mark.parametrize("provider,url,model", PROVIDER_CASES)
def test_forward_reaches_the_named_upstream_with_the_callers_own_key_and_bytes(
        monkeypatch, recorded, sheets, provider, url, model):
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = request.content
        seen["cookie"] = request.headers.get("cookie")
        return httpx.Response(200, headers={"x-request-id": "rid-1"}, json=_ok_body(model))

    c = _client(monkeypatch, handler)
    raw = json.dumps({"model": model, "messages": [{"role": "user", "content": "hi"}]})
    r = c.post(f"/{provider}/v1/chat/completions", content=raw,
               headers={"authorization": "Bearer user-own-key", "content-type":
                        "application/json", "cookie": "cheaper_token=local-secret"})
    assert r.status_code == 200
    assert seen["url"] == url
    assert seen["auth"] == "Bearer user-own-key"
    assert seen["cookie"] is None, "the local dashboard cookie must never leave the machine"
    assert seen["body"] == raw.encode(), "a passthrough must forward the caller's bytes"
    assert r.headers["x-router-tier"] == "passthrough"
    assert r.headers["x-router-provider"] == provider
    kw = recorded[0]
    assert kw["model"] == kw["original_model"] == f"{provider}:{model}"
    assert kw["tier"] == "passthrough"
    assert kw["in_tokens"] == 1000 and kw["out_tokens"] == 200
    assert kw["request_id"] == "rid-1"
    assert kw["source"].endswith(f"({provider})")


@pytest.mark.parametrize("provider,url,model", PROVIDER_CASES)
def test_stream_relays_bytes_and_books_the_terminal_usage_chunk(
        monkeypatch, recorded, sheets, provider, url, model):
    chunks = [
        b'data: {"id":"gen-2","choices":[{"delta":{"content":"he"}}]}\n\n',
        b'data: {"id":"gen-2","choices":[{"delta":{"content":"llo"}}]}\n\n',
        b'data: {"id":"gen-2","choices":[],"usage":{"prompt_tokens":40,'
        b'"completion_tokens":7,"prompt_tokens_details":{"cached_tokens":10}}}\n\n',
        b"data: [DONE]\n\n",
    ]

    async def body():
        # An async iterator, not bytes: httpx marks a bytes body consumed, and the relay
        # reads the upstream with aiter_raw().
        for chunk in chunks:
            yield chunk

    def handler(request):
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body())

    c = _client(monkeypatch, handler)
    r = c.post(f"/{provider}/v1/chat/completions",
               json={"model": model, "stream": True,
                     "stream_options": {"include_usage": True},
                     "messages": [{"role": "user", "content": "hi"}]})
    assert r.status_code == 200 and r.content == b"".join(chunks)
    kw = recorded[0]
    assert kw["usage_source"] == "body"
    assert kw["in_tokens"] == 40 and kw["out_tokens"] == 7 and kw["cache_read"] == 10


@pytest.mark.parametrize("provider,url,model", PROVIDER_CASES)
def test_an_upstream_error_is_relayed_and_never_priced(
        monkeypatch, recorded, sheets, provider, url, model):
    def handler(request):
        return httpx.Response(429, json={"error": {"message": "rate limited"}})

    c = _client(monkeypatch, handler)
    r = c.post(f"/{provider}/v1/chat/completions",
               json={"model": model, "messages": [{"role": "user", "content": "hi"}]})
    assert r.status_code == 429
    from metrics import row_is_priceable
    ok, why = row_is_priceable(recorded[0]["status"], recorded[0]["usage_source"])
    assert ok is False and why


@pytest.mark.parametrize("provider", ["openrouter", "hf", "tgi"])
def test_an_unknown_model_passes_through_and_lands_unpriced(
        monkeypatch, recorded, sheets, provider):
    import app as app_module
    monkeypatch.setitem(app_module.PROVIDER_UPSTREAMS, "tgi", "http://tgi.local:8080/v1")
    model = "nobody/never-heard-of-it"

    def handler(request):
        assert json.loads(request.content)["model"] == model
        return httpx.Response(200, json=_ok_body(model))

    c = _client(monkeypatch, handler)
    r = c.post(f"/{provider}/v1/chat/completions",
               json={"model": model, "messages": [{"role": "user", "content": "prove a deadlock fix"}]})
    assert r.status_code == 200
    kw = recorded[0]
    assert kw["model"] == kw["original_model"] == f"{provider}:{model}"
    assert pricing.resolve_model(kw["model"]) is None


def test_pricing_fallback_is_the_served_hf_provider_named_by_the_router(
        monkeypatch, recorded, sheets):
    def handler(request):
        return httpx.Response(200, headers={"x-inference-provider": "baseten"},
                              json=_ok_body("deepseek-ai/DeepSeek-V4.1-Flash"))

    c = _client(monkeypatch, handler)
    c.post("/hf/v1/chat/completions",
           json={"model": "deepseek-ai/DeepSeek-V4.1-Flash",
                 "messages": [{"role": "user", "content": "hi"}]})
    kw = recorded[0]
    assert kw["model"] == kw["original_model"] == "hf:deepseek-ai/DeepSeek-V4.1-Flash:baseten"
    ent = pricing.resolve_model(kw["model"])
    assert ent["priceSource"] == "hf" and ent["in"] == 0.3


def test_a_hostile_inference_provider_header_never_reaches_the_stored_id(
        monkeypatch, recorded, sheets):
    def handler(request):
        return httpx.Response(200, headers={"x-inference-provider": "evil\nx:y/../z"},
                              json=_ok_body("Qwen/Qwen3-Coder"))

    c = _client(monkeypatch, handler)
    c.post("/hf/v1/chat/completions",
           json={"model": "Qwen/Qwen3-Coder", "messages": [{"role": "user", "content": "hi"}]})
    assert recorded[0]["model"] == "hf:Qwen/Qwen3-Coder"


def test_tgi_without_a_configured_url_refuses_instead_of_guessing(monkeypatch, recorded):
    import app as app_module
    monkeypatch.setitem(app_module.PROVIDER_UPSTREAMS, "tgi", "")
    c = _client(monkeypatch, lambda request: pytest.fail("must not forward"))
    r = c.post("/tgi/v1/chat/completions", json={"model": "x", "messages": []})
    assert r.status_code == 503 and recorded == []


# ---- credential isolation ----------------------------------------------------------

@pytest.mark.parametrize("provider,host", [("openrouter", "openrouter.ai"),
                                           ("hf", "router.huggingface.co")])
def test_a_provider_models_list_never_goes_to_the_anthropic_upstream(
        monkeypatch, provider, host):
    seen = []

    def handler(request):
        seen.append((request.url.host, request.headers.get("authorization"),
                     dict(request.url.params)))
        return httpx.Response(200, json={"data": []})

    c = _client(monkeypatch, handler)
    r = c.get(f"/{provider}/v1/models?token=local-dash-token&limit=5",
              headers={"authorization": "Bearer provider-key"})
    assert r.status_code == 200
    assert seen == [(host, "Bearer provider-key", {"limit": "5"})]


# ---- namespace guard on the first-party endpoints ------------------------------------

@pytest.mark.parametrize("model", ["z-ai/glm-4.6", "scaledown/toolcall:free",
                                   "openai/gpt-5.5"])
def test_a_namespaced_id_on_v1_messages_is_never_substituted(monkeypatch, recorded, model):
    sent = []

    def handler(request):
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": []})
        sent.append(json.loads(request.content)["model"])
        return httpx.Response(200, json={"id": "m", "content": [], "usage": {
            "input_tokens": 5, "output_tokens": 5}})

    c = _client(monkeypatch, handler)
    r = c.post("/v1/messages", headers={"x-api-key": "k"},
               json={"model": model, "max_tokens": 8,
                     "messages": [{"role": "user", "content": "prove this deadlock fix"}]})
    assert r.status_code == 200
    assert sent == [model]
    assert r.headers["x-router-tier"] == "passthrough"
    assert recorded[0]["model"] == recorded[0]["original_model"] == model


def test_a_namespaced_id_on_chat_completions_is_never_rewritten_to_a_bare_id(
        monkeypatch, recorded):
    sent = []

    def handler(request):
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": []})
        sent.append(json.loads(request.content)["model"])
        return httpx.Response(200, json=_ok_body("openai/gpt-5.6-sol"))

    c = _client(monkeypatch, handler)
    c.post("/v1/chat/completions", headers={"authorization": "Bearer k"},
           json={"model": "openai/gpt-5.6-sol",
                 "messages": [{"role": "user", "content": "rename this variable"}]})
    assert sent == ["openai/gpt-5.6-sol"]


# ---- OpenRouter routing: opt-in, real slug, same sheet, provably cheaper -------------

def _route_case(monkeypatch, recorded, vendors, model, text="rename this variable"):
    import app as app_module
    monkeypatch.setattr(app_module, "OPENROUTER_ROUTE_VENDORS", frozenset(vendors))
    sent = []

    def handler(request):
        m = json.loads(request.content)["model"]
        sent.append(m)
        return httpx.Response(200, json=_ok_body(m))

    c = _client(monkeypatch, handler)
    r = c.post("/openrouter/v1/chat/completions", headers={"authorization": "Bearer k"},
               json={"model": model, "messages": [{"role": "user", "content": text}]})
    return r, sent


def test_openrouter_routing_is_off_by_default(monkeypatch, recorded, sheets):
    r, sent = _route_case(monkeypatch, recorded, [], OPUS_REQUEST)
    assert sent == [OPUS_REQUEST]
    assert r.headers["x-router-tier"] == "passthrough"
    assert recorded[0]["model"] == recorded[0]["original_model"]


def test_opted_in_routing_lands_on_the_real_openrouter_slug(monkeypatch, recorded, sheets):
    slug = HAIKU_SLUG
    assert slug in pp.load_sheet("openrouter", DAY)[1], "fixture must list the slug"
    r, sent = _route_case(monkeypatch, recorded, ["anthropic"], OPUS_REQUEST)
    assert sent == [slug]
    assert r.headers["x-router-tier"] == "haiku"
    kw = recorded[0]
    assert kw["original_model"] == f"openrouter:{OPUS_REQUEST}"
    assert kw["model"] == f"openrouter:{slug}"
    # Both sides priced from ONE sheet (the reviewed catalog), so the saving is real.
    assert pp.price_source(kw["model"]) == pp.price_source(kw["original_model"]) == "catalog"
    assert (pricing.cost_of_model(kw["model"], in_tok=1000, out_tok=1000)
            < pricing.cost_of_model(kw["original_model"], in_tok=1000, out_tok=1000))


def test_routing_never_touches_a_variant_sku_or_an_uncatalogued_model(
        monkeypatch, recorded, sheets):
    for model in ("anthropic/claude-sonnet-9.9:batch", "anthropic/claude-sonnet-9.9",
                  "meta-llama/llama-3.3-70b-instruct:free"):
        recorded.clear()
        r, sent = _route_case(monkeypatch, recorded, ["anthropic", "meta-llama"], model)
        assert sent == [model], model
        assert r.headers["x-router-tier"] == "passthrough", model


def test_routing_without_a_slug_in_the_sheet_passes_through(monkeypatch, recorded, tmp_path):
    monkeypatch.setenv("CHEAPER_PROVIDER_PRICES_DIR", str(tmp_path / "empty"))
    pp.invalidate()
    r, sent = _route_case(monkeypatch, recorded, ["anthropic"], OPUS_REQUEST)
    assert sent == [OPUS_REQUEST]
    assert "no OpenRouter slug" in r.headers["x-router-reason"]


def test_openrouter_messages_mount_forwards_anthropic_format(monkeypatch, recorded, sheets):
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"id": "msg_1", "type": "message", "content": [],
                                         "usage": {"input_tokens": 9, "output_tokens": 3}})

    c = _client(monkeypatch, handler)
    r = c.post("/openrouter/v1/messages", headers={"x-api-key": "k"},
               json={"model": "anthropic/claude-sonnet-5", "max_tokens": 8,
                     "messages": [{"role": "user", "content": "hi"}]})
    assert r.status_code == 200
    assert seen["url"] == "https://openrouter.ai/api/v1/messages"
    assert recorded[0]["model"] == "openrouter:anthropic/claude-sonnet-5"
    assert recorded[0]["in_tokens"] == 9


# ---- savings honesty through the real ledger ------------------------------------------

def test_passthrough_rows_book_spend_but_never_a_saving(tmp_path, sheets):
    from metrics import Metrics
    m = Metrics(db_path=str(tmp_path / "m.db"))
    for i, mid in enumerate(["openrouter:anthropic/claude-sonnet-9.9",
                             "hf:Qwen/Qwen3-Coder:novita",
                             "openrouter:nobody/never-heard-of-it",
                             "tgi:my-finetune"]):
        m.record(tier="passthrough", model=mid, original_model=mid, requested_tier="None",
                 reason="passthrough", source="t", in_tokens=1_000_000, out_tokens=100_000,
                 status=200, request_id=f"r{i}", usage_source="body")
    s = m.summary()
    assert s["counts"]["examined"] == 4
    assert s["dollars"]["saved"] == 0.0
    assert s["dollars"]["spent"] == pytest.approx((2.0 + 1.0) + (0.2 + 0.08))
    # The two ids nobody publishes a price for are COUNTED as unpriced, not booked at $0.
    assert s["counts"]["unpriced"]["model_not_in_catalog"] == 2
    assert s["counts"]["priced"] == 2
    # Spend by provider (#123): every provider present, unpriced traffic visible as such.
    byp = {r["provider"]: r for r in s["by_provider"]}
    assert set(byp) == {"openrouter", "hf", "tgi"}
    assert byp["openrouter"]["calls"] == 2 and byp["openrouter"]["priced"] == 1
    assert byp["openrouter"]["unpriced"] == 1
    assert byp["openrouter"]["spent"] == pytest.approx(3.0)
    assert byp["hf"]["spent"] == pytest.approx(0.28) and byp["hf"]["unpriced"] == 0
    assert byp["tgi"] == {"provider": "tgi", "calls": 1, "priced": 0, "unpriced": 1,
                          "spent": 0.0, "saved": 0.0}
    assert all(r["saved"] == 0.0 for r in s["by_provider"])


# ---- #7 local models -------------------------------------------------------------------

def test_local_mount_refuses_until_configured_then_forwards_and_books_zero_billed_spend(
        monkeypatch, recorded):
    import app as app_module
    monkeypatch.setitem(app_module.PROVIDER_UPSTREAMS, "local", "")
    c = _client(monkeypatch, lambda request: pytest.fail("must not forward"))
    assert c.post("/local/v1/chat/completions", json={"model": "x"}).status_code == 503
    monkeypatch.setitem(app_module.PROVIDER_UPSTREAMS, "local", "http://127.0.0.1:11434/v1")
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(200, json=_ok_body("llama3.2:3b"))

    c = _client(monkeypatch, handler)
    r = c.post("/local/v1/chat/completions",
               json={"model": "llama3.2:3b", "messages": [{"role": "user", "content": "hi"}]})
    assert r.status_code == 200
    assert seen == ["http://127.0.0.1:11434/v1/chat/completions"]
    kw = recorded[0]
    assert kw["model"] == kw["original_model"] == "local:llama3.2:3b"
    assert pricing.cost_of_model(kw["model"], in_tok=10**6, out_tok=10**6) == 0.0
    assert pp.price_source(kw["model"]) == "local"


# ---- #5/#6 operator-chosen low-stakes (often :free) model on OpenRouter ----------------

FREE = "meta-llama/llama-3.3-70b-instruct:free"


def _low_case(monkeypatch, recorded, model, text, target=FREE):
    import app as app_module
    monkeypatch.setattr(app_module, "OPENROUTER_LOW_STAKES_MODEL", target)
    return _route_case(monkeypatch, recorded, [], model, text=text)


def test_a_simple_request_goes_to_the_low_stakes_model_and_the_saving_is_priced(
        monkeypatch, recorded, sheets):
    r, sent = _low_case(monkeypatch, recorded, OPUS_REQUEST, "rename this variable")
    assert sent == [FREE]
    assert r.headers["x-router-tier"] == "haiku"
    kw = recorded[0]
    assert kw["original_model"] == f"openrouter:{OPUS_REQUEST}"
    assert kw["model"] == f"openrouter:{FREE}"
    assert pricing.cost_of_model(kw["model"], in_tok=1000, out_tok=1000) == 0.0
    assert pricing.cost_of_model(kw["original_model"], in_tok=1000, out_tok=1000) > 0


@pytest.mark.parametrize("model,text,target", [
    # a hard request keeps the model the caller chose
    (OPUS_REQUEST, "prove this lock-free queue has no race condition", FREE),
    # no published price for the requested model -> no counterfactual -> no substitution
    ("nobody/never-heard-of-it", "rename this variable", FREE),
    # the configured target is not on today's list
    (OPUS_REQUEST, "rename this variable", "nobody/missing:free"),
    # the target would cost MORE than what was asked for
    ("meta-llama/llama-3.3-70b-instruct", "rename this variable", "anthropic/claude-sonnet-9.9"),
])
def test_the_low_stakes_model_is_never_used_outside_its_conditions(
        monkeypatch, recorded, sheets, model, text, target):
    r, sent = _low_case(monkeypatch, recorded, model, text, target)
    assert sent == [model]
    assert r.headers["x-router-tier"] == "passthrough"


def test_the_low_stakes_model_is_off_unless_named(monkeypatch, recorded, sheets):
    r, sent = _low_case(monkeypatch, recorded, OPUS_REQUEST, "rename this variable", "")
    assert sent == [OPUS_REQUEST]


# ---- #15 cheapest live HF provider for a model ------------------------------------------

def test_hf_pins_the_cheapest_live_provider_and_claims_no_saving(
        monkeypatch, recorded, sheets):
    import app as app_module
    monkeypatch.setattr(app_module, "HF_CHEAPEST_PROVIDER", True)
    sent = []

    def handler(request):
        sent.append(json.loads(request.content)["model"])
        return httpx.Response(200, json=_ok_body(sent[-1]))

    c = _client(monkeypatch, handler)
    for model in ("deepseek-ai/DeepSeek-V4.1-Flash", "deepseek-ai/DeepSeek-V4.1-Flash:cheapest"):
        recorded.clear()
        r = c.post("/hf/v1/chat/completions",
                   json={"model": model, "messages": [{"role": "user", "content": "hi"}]})
        assert r.status_code == 200
        # baseten ($0.30/$1.20) beats together ($0.50/$1.50); the offline $0.01 row is ignored.
        assert sent[-1] == "deepseek-ai/DeepSeek-V4.1-Flash:baseten"
        kw = recorded[0]
        assert kw["model"] == kw["original_model"] == "hf:deepseek-ai/DeepSeek-V4.1-Flash:baseten"
        assert kw["tier"] == "passthrough"
    # An explicitly pinned provider is the caller's choice and is left alone.
    c.post("/hf/v1/chat/completions",
           json={"model": "deepseek-ai/DeepSeek-V4.1-Flash:together",
                 "messages": [{"role": "user", "content": "hi"}]})
    assert sent[-1] == "deepseek-ai/DeepSeek-V4.1-Flash:together"


def test_hf_cheapest_provider_is_off_by_default(monkeypatch, recorded, sheets):
    sent = []

    def handler(request):
        sent.append(json.loads(request.content)["model"])
        return httpx.Response(200, json=_ok_body(sent[-1]))

    c = _client(monkeypatch, handler)
    c.post("/hf/v1/chat/completions",
           json={"model": "deepseek-ai/DeepSeek-V4.1-Flash",
                 "messages": [{"role": "user", "content": "hi"}]})
    assert sent == ["deepseek-ai/DeepSeek-V4.1-Flash"]
