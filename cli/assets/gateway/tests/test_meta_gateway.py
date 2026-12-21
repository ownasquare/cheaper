"""Pure tests for meta_gateway.py: config parsing, credential isolation, health, quota signal.

No FastAPI, no network. The wire behaviour (what actually reaches an upstream) is in
test_app_meta_wiring.py.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import fingerprints_meta as FM  # noqa: E402
import meta_gateway as MG  # noqa: E402

SCOUT = "meta/llama-4-scout"
WONDER = "meta/muse-wonder-full"
CALLER_KEY = "sk-caller-must-never-leak"


def cfg(**over):
    base = {"openrouter": {"url": "https://or.example.test/api", "key_env": "OR_KEY",
                           "models": {SCOUT: "meta-llama/llama-4-scout"}}}
    base.update(over)
    return json.dumps(base)


def gw(raw=None, env=None, fallback=False, clock=None, **kw):
    ups, warns = MG.parse_upstreams(raw if raw is not None else cfg())
    assert warns == [], warns
    return MG.MetaGateway(ups, fallback=fallback,
                          environ={"OR_KEY": "or-secret"} if env is None else env,
                          clock=clock or (lambda: 1000.0), **kw)


# --- parsing ----------------------------------------------------------------------

def test_unset_config_means_disabled_and_silent():
    assert MG.parse_upstreams(None) == ({}, [])
    assert MG.parse_upstreams("  ") == ({}, [])
    assert not MG.MetaGateway().enabled


@pytest.mark.parametrize("raw", ["not json", "[1,2]", '"x"'])
def test_bad_json_disables_with_a_reason_and_never_raises(raw):
    ups, warns = MG.parse_upstreams(raw)
    assert ups == {} and len(warns) == 1 and "disabled" in warns[0]


@pytest.mark.parametrize("provider,why", [
    ({"together": {"url": "https://t.test", "key_env": "K", "models": {SCOUT: "x"}}},
     "no quote in the fingerprint table"),
    ({"openrouter": {"url": "http://or.test", "key_env": "K", "models": {SCOUT: "x"}}},
     "must be https"),
    ({"openrouter": {"url": "https://or.test", "models": {SCOUT: "x"}}}, "key_env is required"),
    ({"openrouter": {"url": "https://or.test", "key_env": "K", "api": "grpc",
                     "models": {SCOUT: "x"}}}, "api must be one of"),
    ({"openrouter": {"url": "https://or.test", "key_env": "K", "models": {}}},
     "no usable model mapping"),
    ({"openrouter": {"url": "https://or.test", "key_env": "K",
                     "models": {"meta/llama-3.3-70b": "x"}}}, "not a Meta route"),
    ({"openrouter": "oops"}, "must be an object"),
])
def test_a_bad_provider_is_ignored_with_its_reason(provider, why):
    ups, warns = MG.parse_upstreams(json.dumps(provider))
    assert ups == {}, ups
    assert any(why in w for w in warns), warns


def test_http_is_allowed_only_for_loopback_where_no_key_is_needed():
    raw = json.dumps({"openrouter": {"url": "http://127.0.0.1:9000",
                                     "models": {SCOUT: "x"}}})
    ups, warns = MG.parse_upstreams(raw)
    assert warns == [] and ups["openrouter"].key_env is None


def test_model_aliases_resolve_to_canonical_ids():
    raw = cfg(openrouter={"url": "https://or.test", "key_env": "K",
                          "models": {"llama-4-scout": "p/scout"}})
    ups, _ = MG.parse_upstreams(raw)
    assert ups["openrouter"].models == {SCOUT: "p/scout"}


def test_every_provider_the_table_prices_is_a_known_id():
    assert {"meta-api", "aws-bedrock", "openrouter", "deepinfra", "baseten", "upend",
            "architect-inference"} <= MG.known_provider_ids()


# --- usable / credentials ---------------------------------------------------------

def test_usable_needs_the_model_mapping_the_api_and_the_key():
    g = gw()
    ok = g.usable(MG.API_OPENAI_CHAT)
    assert ok(SCOUT, "openrouter")
    assert not ok(WONDER, "openrouter")                    # no mapping for that model
    assert not ok(SCOUT, "deepinfra")                      # not configured
    assert not g.usable(MG.API_ANTHROPIC)(SCOUT, "openrouter")   # speaks the other API
    assert not gw(env={}).usable(MG.API_OPENAI_CHAT)(SCOUT, "openrouter")  # key unset
    assert g.any_usable(MG.API_OPENAI_CHAT) and not g.any_usable(MG.API_ANTHROPIC)


def test_the_providers_key_is_used_and_the_callers_is_never_in_the_picture():
    g = gw()
    h = g.headers("openrouter", accept="text/event-stream")
    assert h["authorization"] == "Bearer or-secret" and h["accept"] == "text/event-stream"
    assert set(h) == {"content-type", "accept", "authorization"}
    # headers() takes no request: there is no code path from the caller's headers to here.
    import inspect
    assert list(inspect.signature(MG.MetaGateway.headers).parameters) == [
        "self", "provider", "accept"]
    assert CALLER_KEY not in json.dumps(h)


def test_an_anthropic_speaking_provider_gets_x_api_key_and_a_version():
    raw = cfg(openrouter={"url": "https://or.test", "key_env": "OR_KEY",
                          "api": "anthropic-messages", "models": {SCOUT: "s"}})
    g = gw(raw)
    h = g.headers("openrouter")
    assert h["x-api-key"] == "or-secret" and h["anthropic-version"] == "2023-06-01"
    assert "authorization" not in h
    assert g.url("openrouter") == "https://or.test/v1/messages"


def test_url_and_body_use_the_providers_own_model_id_and_drop_effort_fields():
    g = gw()
    assert g.url("openrouter") == "https://or.example.test/api/v1/chat/completions"
    body = {"model": SCOUT, "messages": [], "reasoning_effort": "high",
            "reasoning": {"effort": "high"}, "thinking": {"budget_tokens": 9000},
            "temperature": 0.2}
    out = json.loads(g.prepare_body(body, "openrouter", SCOUT))
    assert out == {"model": "meta-llama/llama-4-scout", "messages": [], "temperature": 0.2}
    assert body["model"] == SCOUT and "reasoning_effort" in body   # input not mutated


def test_describe_discloses_no_urls_keys_or_mappings():
    d = gw().describe()
    assert d == {"enabled": True, "providers": ["openrouter"], "fallback": False}
    text = json.dumps(d)
    for leak in ("or-secret", "OR_KEY", "example.test", "llama-4-scout"):
        assert leak not in text


# --- health -----------------------------------------------------------------------

def test_passive_health_from_statuses():
    t = {"now": 1000.0}
    g = gw(clock=lambda: t["now"])
    g.mark("openrouter", 200)
    assert g.health_view()["openrouter"].healthy is True
    g.mark("openrouter", 429)                                # says nothing about health
    assert g.health_view()["openrouter"].healthy is True
    for bad in (500, 503, 401, 403):
        g.mark("openrouter", bad)
        assert g.health_view()["openrouter"].healthy is False, bad
    g.mark("openrouter", 404)                                # a missing model is not an outage
    assert g.health_view()["openrouter"].healthy is True
    g.mark("openrouter", None)
    assert g.health_view()["openrouter"].healthy is True


def test_an_unhealthy_reading_expires_after_its_ttl():
    t = {"now": 1000.0}
    g = gw(clock=lambda: t["now"], unhealthy_ttl_s=300)
    g.mark_failed("openrouter")
    assert g.health_view()["openrouter"].healthy is False
    t["now"] += 301
    assert "openrouter" not in g.health_view()


def test_health_feeds_provider_selection():
    raw = cfg(deepinfra={"url": "https://di.test", "key_env": "OR_KEY",
                         "models": {SCOUT: "d/scout"}})
    g = gw(raw)
    g.mark_failed("openrouter")
    c = FM.select_provider(SCOUT, g.health_view(), 1000.0, usable=g.usable("openai-chat"))
    assert c.provider == "deepinfra"


# --- the quota signal -------------------------------------------------------------

@pytest.mark.parametrize("status,headers,expected", [
    (402, {}, True),
    (429, {}, True),
    (429, {"Retry-After": "5"}, False),          # a short retry-after is a blip
    (429, {"retry-after": "29.9"}, False),
    (429, {"retry-after": "30"}, True),
    (429, {"retry-after": "3600"}, True),
    (429, {"retry-after": "Wed, 21 Oct 2026 07:28:00 GMT"}, True),   # unparsable -> conservative
    (200, {}, False), (400, {}, False), (401, {}, False), (500, {}, False),
    (529, {}, False),                            # overloaded is not exhaustion
])
def test_is_quota_signal(status, headers, expected):
    assert gw().is_quota_signal(status, headers) is expected


# --- env --------------------------------------------------------------------------

def test_from_env_reads_flags_and_warns_when_fallback_has_nothing_to_use():
    g, warns = MG.from_env({"ROUTER_META_FALLBACK": "true"})
    assert not g.enabled and g.fallback and any("inert" in w for w in warns)
    g, warns = MG.from_env({"ROUTER_META_UPSTREAMS": cfg(), "OR_KEY": "k",
                            "ROUTER_META_UNHEALTHY_TTL_S": "9",
                            "ROUTER_META_FALLBACK_MIN_RETRY_AFTER_S": "junk"})
    assert g.enabled and not g.fallback and warns == []
    assert g.unhealthy_ttl_s == 9.0 and g.min_retry_after_s == MG.DEFAULT_MIN_RETRY_AFTER_S


def test_from_env_with_nothing_set_is_inert():
    g, warns = MG.from_env({})
    assert not g.enabled and not g.fallback and warns == []
