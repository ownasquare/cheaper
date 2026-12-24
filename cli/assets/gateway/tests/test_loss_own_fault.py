"""Spec 007 T043 (A18): a fault in Cheaper's own processing sends the original request, once."""
from __future__ import annotations

import httpx
import pytest

from loss_wire import ANSWER, wired

HEADERS = {"x-api-key": "test", "anthropic-version": "2023-06-01", "content-type": "application/json"}
# Odd spacing on purpose: a re-serialised body would not match byte for byte.
BODY = b'{ "model":"claude-opus-4-6",  "max_tokens":16, "messages":[{"role":"user","content":"hi"}] }'


def _boom(*_a, **_k):
    raise RuntimeError("planted")


@pytest.mark.parametrize("path,broken,body", [
    ("/v1/messages", "decide", BODY),
    ("/v1/messages", "_account_model_map", BODY),
    ("/v1/messages", "_extract_effort", BODY),
    ("/v1/messages", None, b'[ 1,2 ]'),
    ("/v1/messages", None, b'"just a string"'),
    ("/v1/chat/completions", "decide", BODY),
    ("/v1/chat/completions", "_account_model_map", BODY),
    ("/v1/chat/completions", None, b'[ 1,2 ]'),
    ("/openrouter/v1/chat/completions", "_provider_decision", BODY),
    ("/openrouter/v1/chat/completions", "requested_tier", BODY),
])
def test_own_fault_sends_the_original_request_once(monkeypatch, path, broken, body):
    import app as app_module
    import layers

    before = layers.COUNTERS.snapshot().get("own_fault", 0)
    with wired(monkeypatch) as (gw, stand):
        if broken:
            monkeypatch.setattr(app_module, broken, _boom)
        r = httpx.post(gw + path, content=body, headers=HEADERS, trust_env=False)
        sent = stand.posts()
    assert r.status_code == 200 and r.content == ANSWER
    assert [s["body"] for s in sent] == [body]
    assert layers.COUNTERS.snapshot().get("own_fault", 0) == before + 1


@pytest.mark.parametrize("path", ["/v1/messages", "/v1/chat/completions",
                                  "/openrouter/v1/chat/completions"])
def test_a_fault_after_the_send_never_sends_again(monkeypatch, path):
    import app as app_module

    with wired(monkeypatch) as (gw, stand):
        monkeypatch.setattr(app_module, "_request_id", _boom)
        r = httpx.post(gw + path, content=BODY, headers=HEADERS, trust_env=False)
        sent = stand.posts()
    assert r.status_code == 500
    assert len(sent) == 1


def test_a_fault_after_an_untouched_relay_never_sends_again(monkeypatch):
    import app as app_module

    with wired(monkeypatch) as (gw, stand):
        monkeypatch.setattr(app_module, "_answer_headers", _boom)
        r = httpx.post(gw + "/v1/messages", content=b"not json", headers=HEADERS, trust_env=False)
        sent = stand.posts()
    assert r.status_code == 500
    assert len(sent) == 1
