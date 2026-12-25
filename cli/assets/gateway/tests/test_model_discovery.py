import asyncio
import inspect
import os

import httpx
import pytest

import app as app_module
import pricing
import request_scope
from fastapi.testclient import TestClient
from model_discovery import extract_available_ids, select_model_map

# Patch A3 (spec 002 T018): a failed discovery is remembered and nothing waits for one off a first ask. As for A1,
# either mark runs the tests, and CHEAPER_REQUIRE_SEAMS=1 turns the skips off.
_SOURCE = inspect.getsource(app_module)
a3 = pytest.mark.skipif(
    not ("_MODEL_DISCOVERY_WAIT_S" in _SOURCE or "_discover_models" in _SOURCE
         or os.environ.get("CHEAPER_REQUIRE_SEAMS") == "1"),
    reason="patch A3 (docs/routing/app-seams-a3.patch) is not applied")

URL = "https://api.example.test/v1/models"
INSTALLED = {"haiku": "claude-haiku-4-5", "sonnet": "claude-sonnet-4-6", "opus": "claude-opus-4-6"}
# Made up, in the forms request_scope tells apart.
API_KEY = "sk-ant-" + "api03-" + "made-up"
OAUTH = "sk-ant-" + "oat01-" + "made-up"
ANSWER = {"id": "msg_d", "type": "message", "role": "assistant", "model": "claude-haiku-4-5",
          "content": [{"type": "text", "text": "ok"}], "usage": {"input_tokens": 1, "output_tokens": 1}}


def test_provider_model_envelopes_are_enumerated_without_guessing():
    assert extract_available_ids({"data": [{"id": "gpt-6-astra"}, {"id": "gpt-5.6-sol"}]}) == {
        "gpt-6-astra", "gpt-5-6-sol",
    }
    assert extract_available_ids({"models": [{"name": "models/gemini-3.8-flash"}]}) == {
        "gemini-3-8-flash",
    }
    assert extract_available_ids({"unexpected": []}) == set()


def test_selection_intersects_reviewed_candidates_with_account_access():
    defaults = {"haiku": "cheap-v2", "sonnet": "mid-v2", "opus": "top-v2"}
    candidates = {
        "haiku": ["cheap-v2", "cheap-v1"],
        "sonnet": ["mid-v2", "mid-v1"],
        "opus": ["top-v2", "top-v1"],
    }
    selected = select_model_map(defaults, candidates, {
        pricing.canonical("cheap-v1"), pricing.canonical("mid-v2"), pricing.canonical("top-v1"),
    })
    assert selected == {"haiku": "cheap-v1", "sonnet": "mid-v2", "opus": "top-v1"}


def test_explicit_pins_win_and_empty_discovery_keeps_last_good_defaults():
    defaults = {"haiku": "cheap-pin", "sonnet": "mid-v2", "opus": "top-v2"}
    candidates = {"haiku": ["cheap-v2"], "sonnet": ["mid-v2"], "opus": ["top-v2"]}
    assert select_model_map(defaults, candidates, {pricing.canonical("cheap-v2")}, {"haiku"})["haiku"] == "cheap-pin"
    assert select_model_map(defaults, candidates, set()) == defaults


def test_discovery_uses_the_price_lists_normaliser_for_every_id_and_alias():
    """Spec 006 FR-015 / A6: one normaliser. Discovery used its own copy, which missed
    ``global.anthropic.``, so an account that reports only that form lost its model."""
    names = [name for entry in pricing.CATALOG for name in [entry["id"], *entry.get("aliases", [])]]
    assert len(names) >= 80  # an empty catalog must not pass
    for name in names:
        for form in (name, "global.anthropic." + name, "us.anthropic." + name + "-20260101", "models/" + name):
            assert extract_available_ids({"data": [{"id": form}]}) == {pricing.canonical(form)}, form
    available = extract_available_ids({"data": [{"id": "global.anthropic.claude-opus-5-5"}]})
    selected = select_model_map(
        {"opus": "claude-fable-5"}, {"opus": ["claude-opus-5-5"]}, available,
    )
    assert selected["opus"] == "claude-opus-5-5"


# ---- A3: the request path ----

class Provider:
    """Answers the model list as told: a status, a list, or nothing until `release` is set."""

    def __init__(self):
        self.status, self.models, self.gets, self.scopes = 401, [], [], []
        self.release = None

    async def handler(self, request):
        if request.method != "GET":
            return httpx.Response(200, json=ANSWER)
        self.gets.append(str(request.url))
        self.scopes.append(request_scope._current())
        if self.release is not None:
            await self.release.wait()
        if self.status != 200:
            return httpx.Response(self.status, json={"error": "no"})
        return httpx.Response(200, json={"data": [{"id": m} for m in self.models]})


@pytest.fixture()
def provider(monkeypatch):
    p = Provider()
    monkeypatch.setattr(app_module, "_client", httpx.AsyncClient(
        transport=httpx.MockTransport(p.handler), event_hooks=app_module._client.event_hooks))
    app_module._MODEL_AVAILABILITY.clear()
    getattr(app_module, "_MODEL_DISCOVERIES", {}).clear()
    yield p
    app_module._MODEL_AVAILABILITY.clear()
    getattr(app_module, "_MODEL_DISCOVERIES", {}).clear()


@pytest.fixture()
def keyed(monkeypatch):
    """For calls of `_account_model_map` outside a request: as inside one with an API key."""
    monkeypatch.setattr(request_scope, "login_kind", lambda: "key")


def ask(key="k1"):
    return app_module._account_model_map("anthropic", INSTALLED, set(), {"x-api-key": key}, URL)


def at_once(coro):
    """The result of a coroutine that must not wait for anything: one step ends it."""
    try:
        coro.send(None)
    except StopIteration as done:
        return done.value
    coro.close()
    raise AssertionError("it waited")


async def settle():
    await asyncio.gather(*app_module._MODEL_DISCOVERIES.values())


@a3
def test_a_provider_that_never_answers_costs_the_first_request_under_50_ms_and_the_next_nothing(
        provider, keyed, monkeypatch):
    waits, real = [], asyncio.wait

    async def wait(tasks, timeout=None, **kw):
        waits.append(timeout)
        return await real(tasks, timeout=timeout, **kw)

    monkeypatch.setattr(asyncio, "wait", wait)

    async def go():
        provider.release = asyncio.Event()
        first = await asyncio.wait_for(ask(), 1.0)          # discovery's own limit is 2 s
        second = at_once(ask())
        assert first == second and len(provider.gets) == 1
        provider.release.set()
        await settle()

    asyncio.run(go())
    assert len(waits) == 1 and waits[0] <= 0.05


@a3
def test_a_failed_discovery_is_remembered_and_asked_again_off_the_path(provider, keyed):
    async def go():
        for _ in range(5):
            await ask()
        assert len(provider.gets) == 1
        (key, (until, ids)), = app_module._MODEL_AVAILABILITY.items()
        assert ids is None and until > asyncio.get_running_loop().time()
        app_module._MODEL_AVAILABILITY[key] = (0.0, None)
        at_once(ask())
        await settle()
        assert len(provider.gets) == 2

    asyncio.run(go())


@a3
def test_a_quick_answer_serves_the_first_request_and_an_old_list_outlives_a_failed_refresh(provider, keyed):
    provider.status, provider.models = 200, ["claude-haiku-4-5", "claude-sonnet-4-6", "claude-opus-4-6"]
    seen = []

    async def go():
        real = app_module.select_model_map
        app_module.select_model_map = lambda d, c, available, p: seen.append(available) or real(d, c, available, p)
        try:
            await ask()
            key, = app_module._MODEL_AVAILABILITY
            provider.status = 500
            app_module._MODEL_AVAILABILITY[key] = (0.0, app_module._MODEL_AVAILABILITY[key][1])
            at_once(ask())
            await settle()
            at_once(ask())
        finally:
            app_module.select_model_map = real

    asyncio.run(go())
    assert seen[0] and seen == [seen[0]] * 3 and len(provider.gets) == 2


@a3
def test_the_remembered_table_stays_bounded(provider, keyed, monkeypatch):
    monkeypatch.setattr(app_module, "_MODEL_AVAILABILITY_MAX", 3)

    async def go():
        for i in range(8):
            await ask(f"k{i}")

    asyncio.run(go())
    assert len(provider.gets) == 8 and len(app_module._MODEL_AVAILABILITY) == 3


@a3
@pytest.mark.parametrize("path, login, asked", [
    ("/v1/messages", {"x-api-key": API_KEY}, 1),
    ("/v1/messages", {"authorization": "Bearer " + OAUTH}, 0),
    ("/v1/messages", {"x-api-key": "not-a-known-form"}, 0),
    ("/v1/chat/completions", {"authorization": "Bearer " + "sk-" + "made-up"}, 1),
    ("/v1/chat/completions", {"authorization": "Bearer " + "made-up"}, 0),
])
def test_discovery_is_made_only_with_a_key_and_outside_the_requests_scope(provider, path, login, asked):
    body = {"model": "claude-opus-4-6" if path == "/v1/messages" else "gpt-5.4", "max_tokens": 8,
            "messages": [{"role": "user", "content": "hello"}]}
    with TestClient(app_module.app) as client:              # one event loop for both requests
        for _ in range(2):
            assert client.post(path, headers=login, json=body).status_code == 200
    assert len(provider.gets) == asked
    assert provider.scopes == [None] * asked
