"""The quota feed in `_forward`: rate headers and a stream verdict reach `usage`, and nothing else changes.

What these pin: with the layer off, `usage` has no new key and the relayed bytes are the upstream's;
with it on, only the allow-listed headers are copied (never a key or a cookie), a looping stream that
signs off is reported `abort` in shadow while the client still gets every upstream byte, a tool_use
stream is `skipped`, and a buffered 429 feeds the tracker.
"""

import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import httpx  # noqa: E402
import pytest  # noqa: E402

import quota_scheduler as qs  # noqa: E402

UNIT = "Here is the final summary of the result and the steps we took to get there, restated once more. "
TEXT = "".join(" ".join(f"w{(i * 7919 + j * 104729) % 99991}" for j in range(40)) + ".\n" for i in range(10)) \
    + "Hope this helps! Let me know if you have any other questions.\n" \
    + "".join(" ".join(f"w{(i * 7919 + j * 104729) % 99991}" for j in range(40)) + ".\n" for i in range(100, 104)) \
    + UNIT * 30
HEADERS = {"anthropic-ratelimit-output-tokens-limit": "400000", "anthropic-ratelimit-output-tokens-remaining": "8000",
           "anthropic-ratelimit-output-tokens-reset": "2026-12-20T12:00:45Z", "retry-after": "9",
           "x-api-key": "sk-ant-SECRET", "set-cookie": "a=b", "content-type": "text/event-stream"}


class Req:
    def __init__(self, headers=None):
        self.headers = headers or {}


def sse_bytes(text, tool=False):
    ev = [{"type": "message_start", "message": {"id": "msg_1", "usage": {"input_tokens": 5}}},
          {"type": "content_block_start", "index": 0, "content_block": {"type": "tool_use" if tool else "text"}}]
    ev += [{"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text[i:i + 300]}}
           for i in range(0, len(text), 300)]
    ev += [{"type": "message_delta", "usage": {"output_tokens": len(text) // 4}}, {"type": "message_stop"}]
    return b"".join(b"data: " + json.dumps(e).encode() + b"\n\n" for e in ev)


def stream_resp(raw):
    """A response whose body is an async generator, so it is really streamed (a `content=bytes` response is
    read at construction and `aiter_raw` then raises StreamConsumed). Cut into 700-byte chunks, which also
    puts chunk boundaries inside SSE lines."""
    async def agen():
        for i in range(0, len(raw), 700):
            yield raw[i:i + 700]
    return httpx.Response(200, headers=HEADERS, content=agen())


async def drain(resp):
    return b"".join([c async for c in resp.body_iterator])


def forward(monkeypatch, handler, *, stream, request=None):
    import app as app_module
    monkeypatch.setattr(app_module, "_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))

    async def go():
        resp, usage = await app_module._forward("https://upstream.invalid/v1/messages", b"{}", {}, request or Req(),
                                                stream=stream, want_usage=True)
        body = await drain(resp) if stream else resp.body
        return body, usage
    return asyncio.run(go())


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv("CHEAPER_LAYER_QUOTA", raising=False)
    monkeypatch.delenv("CHEAPER_LAYERS_DISABLE", raising=False)


def test_off_adds_nothing_and_relays_the_upstream_bytes(monkeypatch):
    raw = sse_bytes(TEXT)
    body, usage = forward(monkeypatch, lambda r: stream_resp(raw), stream=True)
    assert body == raw
    assert "rate_headers" not in usage and "quota_waste" not in usage and "rate_header_names" not in usage


def test_shadow_copies_only_the_allow_list_reports_the_loop_and_still_relays_every_byte(monkeypatch):
    monkeypatch.setenv("CHEAPER_LAYER_QUOTA", "shadow")
    raw = sse_bytes(TEXT)
    body, usage = forward(monkeypatch, lambda r: stream_resp(raw), stream=True)
    assert body == raw                                                       # observation only
    assert usage["rate_headers"] == {k: v for k, v in HEADERS.items() if k.startswith("anthropic-ratelimit") or k == "retry-after"}
    assert "SECRET" not in repr(usage) and "set-cookie" not in repr(usage["rate_header_names"])
    assert usage["quota_waste"]["status"] == "abort" and usage["quota_waste"]["repeat"] and usage["quota_waste"]["continue"]
    assert usage["usage_source"] == "body" and usage["output_tokens"] == len(TEXT) // 4


def test_a_tool_use_stream_is_skipped_and_a_per_request_kill_header_turns_it_off(monkeypatch):
    monkeypatch.setenv("CHEAPER_LAYER_QUOTA", "shadow")
    raw = sse_bytes(TEXT, tool=True)
    _, usage = forward(monkeypatch, lambda r: stream_resp(raw), stream=True)
    assert usage["quota_waste"]["status"] == "skipped" and usage["quota_waste"]["reason"] == "tool_use"
    _, off = forward(monkeypatch, lambda r: stream_resp(raw), stream=True,
                     request=Req({"x-cheaper-layers-off": "quota"}))
    assert "rate_headers" not in off and "quota_waste" not in off


def test_a_buffered_429_feeds_the_tracker_even_though_the_completion_guard_is_200_only(monkeypatch):
    monkeypatch.setenv("CHEAPER_LAYER_QUOTA", "shadow")
    h = lambda r: httpx.Response(429, headers={"retry-after": "7", "content-type": "application/json"},
                                 json={"type": "error", "error": {"type": "rate_limit_error"}})
    _, usage = forward(monkeypatch, h, stream=False)
    assert usage["status"] == 429 and usage["rate_headers"] == {"retry-after": "7"}
    tr = qs.HeadroomTracker()
    got = qs.observe_response(usage, model="claude-sonnet-5-5", tracker=tr)
    assert got.known and got.exhausted and got.retry_after_s == 7.0
