"""The Meta route as the gateway actually serves it: what reaches which upstream.

Every test replaces `app._client` with an httpx MockTransport that records each request by
host, so the assertions are about the bytes a real upstream would have received, not about
mocks of our own helpers.

WHAT IS PROVEN HERE AND WHAT IS NOT. These prove routing, credential isolation, the quota
fallback and its guards against a FAKE upstream. They do not prove any real Meta provider
accepts the request: URLs, model ids and wire formats come from operator config, and the
provider data in `fingerprints_meta` is the owner's unverified spec.
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import httpx  # noqa: E402
import pytest  # noqa: E402

import fingerprints_meta as FM  # noqa: E402
import meta_gateway as MG  # noqa: E402

CALLER_BEARER = "Bearer sk-caller-must-never-leak"
CALLER_XKEY = "sk-ant-caller-must-never-leak"
HARD = "Is this endpoint vulnerable to SQL injection?"
LIGHT = "Turn these bullet points into a short paragraph."
META_HOSTS = {"meta-api.test", "or.test", "upend.test"}

MODELS = {
    "meta-api": {"meta/muse-wonder-full": "wonder-pid", "meta/muse-ember-1.1": "ember-pid"},
    "openrouter": {"meta/llama-4-scout": "or/scout"},
    "upend": {"meta/llama-4-maverick": "upend/maverick"},
}
URLS = {"meta-api": "https://meta-api.test", "openrouter": "https://or.test",
        "upend": "https://upend.test"}


def make_gw(api=MG.API_OPENAI_CHAT, fallback=False, clock=time.time, providers=None):
    ups = {p: MG.MetaUpstream(p, URLS[p], api, f"KEY_{p.upper().replace('-', '_')}",
                              dict(m))
           for p, m in MODELS.items() if providers is None or p in providers}
    env = {f"KEY_{p.upper().replace('-', '_')}": f"secret-{p}" for p in MODELS}
    return MG.MetaGateway(ups, fallback=fallback, environ=env, clock=clock)


class Upstreams:
    """Records every upstream call; `plan[host]` is a list of responses, last one repeats."""

    def __init__(self):
        self.calls = []
        self.plan = {}

    def handler(self, request):
        host = request.url.host
        self.calls.append({"host": host, "path": request.url.path,
                           "headers": {k.lower(): v for k, v in request.headers.items()},
                           "body": json.loads(request.content or b"{}")})
        plan = self.plan.get(host)
        if plan is None:
            return httpx.Response(200, json=ok_body(host))
        r = plan[0] if len(plan) == 1 else plan.pop(0)
        if callable(r):
            r = r()                       # a factory: a streamed body can be read once
        if isinstance(r, Exception):
            raise r
        return r

    def hosts(self):
        return [c["host"] for c in self.calls]


def sse_response(data: bytes):
    """A FACTORY, not a Response: the body is an async generator, which can be consumed
    exactly once, so every call needs a fresh one (as test_forward_usage does)."""
    async def agen():
        yield data
    return lambda: httpx.Response(200, content=agen(),
                                  headers={"content-type": "text/event-stream"})


def ok_body(host):
    return {"id": f"id-{host}", "choices": [{"message": {"content": f"from {host}"}}],
            "content": [{"type": "text", "text": f"from {host}"}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 7,
                      "input_tokens": 11, "output_tokens": 7}}


@pytest.fixture()
def env(monkeypatch):
    import app as app_module
    from fastapi.testclient import TestClient
    up = Upstreams()
    monkeypatch.setattr(app_module, "_client",
                        httpx.AsyncClient(transport=httpx.MockTransport(up.handler)))
    recorded = []
    monkeypatch.setattr(app_module.METRICS, "record", lambda **kw: recorded.append(kw))
    monkeypatch.setattr(app_module, "META_GW", make_gw())
    # the account model-discovery call would hit a mock upstream we do not care about
    async def no_discovery(*a, **k):
        return a[1] if len(a) > 1 else {}
    monkeypatch.setattr(app_module, "_account_model_map", no_discovery)
    return app_module, TestClient(app_module.app), up, recorded


def chat(model, text, **kw):
    return {"model": model, "messages": [{"role": "user", "content": text}], **kw}


def msgs(model, text, **kw):
    return {"model": model, "max_tokens": 16,
            "messages": [{"role": "user", "content": text}], **kw}


CHAT_HEADERS = {"authorization": CALLER_BEARER}
MSG_HEADERS = {"x-api-key": CALLER_XKEY, "anthropic-version": "2023-06-01"}


def no_caller_credentials(call):
    blob = json.dumps(call["headers"])
    assert "must-never-leak" not in blob, call["headers"]


# --- off by default -----------------------------------------------------------------

def test_with_no_config_a_meta_named_request_is_not_sent_to_a_meta_host(env, monkeypatch):
    app_module, client, up, _ = env
    monkeypatch.setattr(app_module, "META_GW", MG.MetaGateway())
    client.post("/v1/chat/completions", json=chat("meta/llama-4-scout", LIGHT),
                headers=CHAT_HEADERS)
    assert up.hosts() and not (set(up.hosts()) & META_HOSTS)


def test_the_default_gateway_object_is_inert_in_this_build():
    import app as app_module
    # no ROUTER_META_UPSTREAMS in the test environment
    assert not app_module.META_GW.enabled and not app_module.META_GW.fallback


# --- a request that names a Meta model ----------------------------------------------

def test_chat_completions_for_a_meta_model_goes_to_the_chosen_provider(env):
    app_module, client, up, rec = env
    r = client.post("/v1/chat/completions",
                    json=chat("meta/llama-4-scout", LIGHT, reasoning_effort="high",
                              temperature=0.1),
                    headers=CHAT_HEADERS)
    assert r.status_code == 200 and r.json()["id"] == "id-or.test"
    (call,) = up.calls
    assert call["host"] == "or.test" and call["path"] == "/v1/chat/completions"
    assert call["headers"]["authorization"] == "Bearer secret-openrouter"
    no_caller_credentials(call)
    assert call["body"]["model"] == "or/scout" and call["body"]["temperature"] == 0.1
    assert "reasoning_effort" not in call["body"]
    assert r.headers["x-router-model"] == "meta/llama-4-scout"
    assert r.headers["x-router-original-model"] == "meta/llama-4-scout"
    assert "or.test" not in json.dumps(dict(r.headers)) and "openrouter" not in \
        json.dumps(dict(r.headers)).lower()                     # provider stays internal
    (row,) = rec
    assert row["model"] == "meta/llama-4-scout" and row["source"].endswith("(meta)")
    assert row["in_tokens"] == 11 and row["out_tokens"] == 7 and row["status"] == 200


def test_the_tier_ceiling_holds_on_the_wire(env):
    app_module, client, up, _ = env
    # a Scout caller with hard content is never upgraded to Wonder
    client.post("/v1/chat/completions", json=chat("meta/llama-4-scout", HARD),
                headers=CHAT_HEADERS)
    assert up.calls[0]["host"] == "or.test" and up.calls[0]["body"]["model"] == "or/scout"


def test_a_wonder_caller_with_hard_content_reaches_wonder(env):
    app_module, client, up, _ = env
    r = client.post("/v1/chat/completions", json=chat("meta/muse-wonder-full", HARD),
                    headers=CHAT_HEADERS)
    assert up.calls[0]["host"] == "meta-api.test" and up.calls[0]["body"]["model"] == "wonder-pid"
    assert r.headers["x-router-tier"] == "opus"


def test_a_tool_using_light_request_goes_to_maverick(env):
    app_module, client, up, _ = env
    body = chat("meta/muse-wonder-full", LIGHT, tools=[{"type": "function",
                                                      "function": {"name": "f"}}])
    client.post("/v1/chat/completions", json=body, headers=CHAT_HEADERS)
    assert up.calls[0]["host"] == "upend.test" and up.calls[0]["body"]["model"] == "upend/maverick"


def test_messages_route_uses_an_anthropic_speaking_provider(env, monkeypatch):
    app_module, client, up, _ = env
    monkeypatch.setattr(app_module, "META_GW", make_gw(api=MG.API_ANTHROPIC))
    r = client.post("/v1/messages", json=msgs("meta/muse-wonder-full", LIGHT),
                    headers=MSG_HEADERS)
    assert r.status_code == 200
    (call,) = up.calls
    assert call["host"] == "or.test" and call["path"] == "/v1/messages"
    assert call["headers"]["x-api-key"] == "secret-openrouter"
    assert call["headers"]["anthropic-version"] == "2023-06-01"
    no_caller_credentials(call)


def test_a_meta_request_with_no_usable_provider_passes_through_untouched(env, monkeypatch):
    app_module, client, up, _ = env
    # providers speak the Anthropic format only; this request arrives as chat-completions
    monkeypatch.setattr(app_module, "META_GW", make_gw(api=MG.API_ANTHROPIC))
    client.post("/v1/chat/completions", json=chat("meta/llama-4-scout", LIGHT),
                headers=CHAT_HEADERS)
    (call,) = up.calls
    assert call["host"] == "api.openai.com"
    assert call["body"]["model"] == "meta/llama-4-scout"     # never swapped by decide()


def test_a_meta_request_on_messages_never_falls_into_decide(env, monkeypatch):
    app_module, client, up, _ = env
    monkeypatch.setattr(app_module, "META_GW", make_gw(api=MG.API_OPENAI_CHAT))
    client.post("/v1/messages", json=msgs("meta/llama-4-scout", LIGHT), headers=MSG_HEADERS)
    (call,) = up.calls
    assert call["host"] == "api.anthropic.com" and call["body"]["model"] == "meta/llama-4-scout"


def test_an_unhealthy_provider_is_skipped_on_the_next_request(env, monkeypatch):
    app_module, client, up, _ = env
    gw = make_gw()
    gw._up["deepinfra"] = MG.MetaUpstream("deepinfra", "https://di.test", MG.API_OPENAI_CHAT,
                                          "KEY_DI", {"meta/llama-4-scout": "di/scout"})
    gw._env["KEY_DI"] = "secret-di"
    monkeypatch.setattr(app_module, "META_GW", gw)
    up.plan["or.test"] = [httpx.Response(503, json={"error": "down"})]
    client.post("/v1/chat/completions", json=chat("meta/llama-4-scout", LIGHT),
                headers=CHAT_HEADERS)
    client.post("/v1/chat/completions", json=chat("meta/llama-4-scout", LIGHT),
                headers=CHAT_HEADERS)
    assert up.hosts() == ["or.test", "di.test"]


def test_streaming_is_relayed_for_the_meta_route(env):
    app_module, client, up, rec = env
    sse = (b'data: {"choices":[{"delta":{"content":"hi"}}]}\n\n'
           b'data: {"choices":[],"usage":{"prompt_tokens":5,"completion_tokens":2}}\n\n'
           b"data: [DONE]\n\n")
    up.plan["or.test"] = [sse_response(sse)]
    r = client.post("/v1/chat/completions",
                    json=chat("meta/llama-4-scout", LIGHT, stream=True),
                    headers=CHAT_HEADERS)
    assert r.status_code == 200 and b"[DONE]" in r.content
    assert rec and rec[0]["model"] == "meta/llama-4-scout"


# --- quota fallback -----------------------------------------------------------------

def quota(status=429, headers=None):
    return httpx.Response(status, headers=headers or {}, json={"error": {"type": "limit"}})


def test_fallback_is_off_by_default_so_the_callers_429_is_relayed(env):
    app_module, client, up, rec = env
    up.plan["api.openai.com"] = [quota()]
    r = client.post("/v1/chat/completions", json=chat("gpt-5", HARD), headers=CHAT_HEADERS)
    assert r.status_code == 429 and set(up.hosts()) == {"api.openai.com"}


def test_a_quota_exhausted_openai_call_overflows_to_meta(env, monkeypatch):
    app_module, client, up, rec = env
    monkeypatch.setattr(app_module, "META_GW", make_gw(fallback=True))
    up.plan["api.openai.com"] = [quota()]
    r = client.post("/v1/chat/completions", json=chat("gpt-5", HARD), headers=CHAT_HEADERS)
    assert r.status_code == 200
    assert up.hosts()[0] == "api.openai.com" and up.hosts()[-1] in META_HOSTS
    meta_call = up.calls[-1]
    no_caller_credentials(meta_call)
    assert meta_call["headers"]["authorization"].startswith("Bearer secret-")
    assert r.headers["x-router-meta-fallback"] == "1"
    assert r.headers["x-router-model"] in FM.route_target_ids()
    (row,) = rec                       # the quota-failed call is not booked
    assert row["model"] in FM.route_target_ids() and row["status"] == 200
    assert row["original_model"] == "gpt-5"          # reconciliation: who it replaced


def test_a_quota_exhausted_anthropic_call_overflows_to_an_anthropic_speaking_provider(
        env, monkeypatch):
    app_module, client, up, rec = env
    monkeypatch.setattr(app_module, "META_GW",
                        make_gw(api=MG.API_ANTHROPIC, fallback=True))
    up.plan["api.anthropic.com"] = [quota(402)]
    r = client.post("/v1/messages", json=msgs("claude-opus-5", HARD), headers=MSG_HEADERS)
    assert r.status_code == 200 and r.headers["x-router-meta-fallback"] == "1"
    call = up.calls[-1]
    assert call["host"] in META_HOSTS and call["path"] == "/v1/messages"
    no_caller_credentials(call)


def test_a_short_retry_after_is_a_blip_not_exhaustion(env, monkeypatch):
    app_module, client, up, _ = env
    monkeypatch.setattr(app_module, "META_GW", make_gw(fallback=True))
    up.plan["api.openai.com"] = [quota(429, {"retry-after": "2"})]
    r = client.post("/v1/chat/completions", json=chat("gpt-5", HARD), headers=CHAT_HEADERS)
    assert r.status_code == 429 and not (set(up.hosts()) & META_HOSTS)


def test_other_errors_are_not_overflowed(env, monkeypatch):
    app_module, client, up, _ = env
    monkeypatch.setattr(app_module, "META_GW", make_gw(fallback=True))
    for status in (400, 401, 500, 529):
        up.calls.clear()
        up.plan["api.openai.com"] = [httpx.Response(status, json={"error": "x"})]
        r = client.post("/v1/chat/completions", json=chat("gpt-5", HARD),
                        headers=CHAT_HEADERS)
        assert r.status_code == status and not (set(up.hosts()) & META_HOSTS), status


def test_fallback_declines_when_no_provider_speaks_the_requests_format(env, monkeypatch):
    app_module, client, up, _ = env
    monkeypatch.setattr(app_module, "META_GW",
                        make_gw(api=MG.API_ANTHROPIC, fallback=True))
    up.plan["api.openai.com"] = [quota()]
    r = client.post("/v1/chat/completions", json=chat("gpt-5", HARD), headers=CHAT_HEADERS)
    assert r.status_code == 429 and not (set(up.hosts()) & META_HOSTS)


def test_a_failing_fallback_costs_the_caller_nothing(env, monkeypatch):
    app_module, client, up, rec = env
    gw = make_gw(fallback=True)
    monkeypatch.setattr(app_module, "META_GW", gw)
    up.plan["api.openai.com"] = [quota()]
    for h in META_HOSTS:
        up.plan[h] = [httpx.ConnectError("refused")]
    r = client.post("/v1/chat/completions", json=chat("gpt-5", HARD), headers=CHAT_HEADERS)
    assert r.status_code == 429                    # the original answer, not a 500
    assert any(h.healthy is False for h in gw.health_view().values())
    assert len(rec) == 1 and rec[0]["status"] == 429


def test_streamed_quota_failure_overflows_before_any_byte_is_relayed(env, monkeypatch):
    app_module, client, up, _ = env
    monkeypatch.setattr(app_module, "META_GW", make_gw(fallback=True))
    up.plan["api.openai.com"] = [quota()]
    sse = b'data: {"choices":[{"delta":{"content":"hi"}}]}\n\ndata: [DONE]\n\n'
    for h in META_HOSTS:
        up.plan[h] = [sse_response(sse)]
    r = client.post("/v1/chat/completions", json=chat("gpt-5", HARD, stream=True),
                    headers=CHAT_HEADERS)
    assert r.status_code == 200 and b"[DONE]" in r.content
    assert r.headers["x-router-meta-fallback"] == "1"


def test_fallback_never_exceeds_the_callers_own_tier(env, monkeypatch):
    app_module, client, up, _ = env
    monkeypatch.setattr(app_module, "META_GW", make_gw(fallback=True))
    up.plan["api.openai.com"] = [quota()]
    # gpt-5-nano ($0.45 on the basket) is a cheap caller: even HARD content must not buy
    # Wonder ($24) on its behalf. Scout ($0.40) is the only equal-or-cheaper route.
    r = client.post("/v1/chat/completions", json=chat("gpt-5-nano", HARD),
                    headers=CHAT_HEADERS)
    assert r.status_code == 200 and r.headers["x-router-meta-fallback"] == "1"
    assert r.headers["x-router-model"] == "meta/llama-4-scout"
    assert up.calls[-1]["host"] == "or.test"


# --- visibility ---------------------------------------------------------------------

def test_healthz_reports_meta_without_secrets(env):
    app_module, client, up, _ = env
    r = client.get("/healthz")
    assert r.json()["meta"] == {"enabled": True,
                                "providers": ["meta-api", "openrouter", "upend"],
                                "fallback": False}
    for leak in ("secret-", "KEY_", ".test"):
        assert leak not in json.dumps(r.json()["meta"])
