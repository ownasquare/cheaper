"""The strict stand-in provider (specs/002-feature-evaluation, T008): its three self-tests, each thing that must
arrive as sent, and 200 slow answers held open at once. Loopback only; no real provider."""
from __future__ import annotations

import copy
import http.client
import json
import resource
import sys
import threading
import time
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import strict_provider as SP  # noqa: E402

OPUS, SONNET, HAIKU = "claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"
AUTH = {"x-api-key": "made-up-key", "content-type": "application/json"}


def call(url, body=None, path="/v1/messages", headers=AUTH, method="POST"):
    host, port = url.split("//")[1].split(":")
    c = http.client.HTTPConnection(host, int(port), timeout=60)
    c.request(method, path, body=None if body is None else json.dumps(body), headers=headers)
    r = c.getresponse()
    out = (r.status, dict(r.getheaders()), r.read())
    c.close()
    return out


def assemble(raw: bytes) -> list:
    """The content blocks a streaming client would keep, rebuilt from the events."""
    blocks = []
    for line in raw.decode().splitlines():
        if not line.startswith("data: "):
            continue
        ev = json.loads(line[6:])
        if ev["type"] == "content_block_start":
            blocks.append(dict(ev["content_block"]))
        elif ev["type"] == "content_block_delta":
            d = ev["delta"]
            if d["type"] == "thinking_delta":
                blocks[-1]["thinking"] += d["thinking"]
            elif d["type"] == "signature_delta":
                blocks[-1]["signature"] += d["signature"]
            elif d["type"] == "text_delta":
                blocks[-1]["text"] += d["text"]
            else:
                blocks[-1]["input"] = json.loads(d["partial_json"])
    return blocks


def responder(ctx):
    if ctx.turn % 2 == 0:
        return {"content": [{"type": "tool_use", "id": "toolu_%03d" % ctx.turn, "name": "Read", "input": {"n": ctx.turn}}],
                "stop_reason": "tool_use"}
    return {"content": [{"type": "text", "text": "done %d" % ctx.turn}], "stop_reason": "end_turn"}


@pytest.fixture()
def provider():
    p = SP.StrictProvider(model=OPUS, responder=responder).start()
    yield p
    p.gate.set()
    p.stop()


def first_body(model=OPUS):
    return {"model": model, "max_tokens": 100, "thinking": {"type": "adaptive"}, "metadata": {"user_id": "u-made-up"},
            "system": [{"type": "text", "text": "You are the lab."}, {"type": "text", "text": "Rules of the lab.",
                                                                     "cache_control": {"type": "ephemeral"}}],
            "tools": [{"name": "Read", "description": "read", "input_schema": {"type": "object"}}],
            "messages": [{"role": "user", "content": "start"}]}


def next_turn(body, content):
    body = copy.deepcopy(body)
    body["messages"].append({"role": "assistant", "content": content})
    used = [b["id"] for b in content if b["type"] == "tool_use"]
    body["messages"].append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": used[0], "content": "ok"}]}
                            if used else {"role": "user", "content": "go on"}["content"])
    return body


def converse(p, turns, stream=False, model=OPUS):
    body = first_body(model)
    for _ in range(turns):
        sent = dict(body, stream=stream)
        status, _, raw = call(p.url, sent)
        assert status == 200, raw
        content = assemble(raw) if stream else json.loads(raw)["content"]
        assert content[0]["type"] == "thinking" and content[0]["signature"].startswith("sig_")
        body = next_turn(body, content)
    return body


# ---- the three self-tests of the contract --------------------------------------------------------

@pytest.mark.parametrize("stream", [False, True])
def test_an_unchanged_conversation_passes_forty_turns(provider, stream):
    body = converse(provider, 40, stream=stream)
    assert len(body["messages"]) == 81
    assert len(provider.calls) == 40 and len(provider.issued) == 40
    assert provider.refusals == [] and provider.differences == [] and provider.doubled() == {}


@pytest.mark.parametrize("part, position, change", [
    ("system", None, lambda b: b["system"][1].update(text="Rules of the lab!")),
    ("tools", None, lambda b: b["tools"][0].update(description="reed")),
    ("messages", 0, lambda b: b["messages"][0].update(content="stars")),
    ("messages", 2, lambda b: b["messages"][2]["content"][0].update(content="OK")),
])
def test_one_changed_character_in_an_earlier_part_is_refused_with_the_real_wording(provider, part, position, change):
    body = converse(provider, 4)
    change(body)
    status, headers, raw = call(provider.url, body)
    err = json.loads(raw)["error"]
    assert status == 400 and err["type"] == "invalid_request_error"
    assert err["message"] == "The block is bound to a different conversation"
    assert headers["request-id"].startswith("req_lab_")
    got = provider.refusals[-1]
    assert (got["part"], got["message"]) == (part, position)
    assert set(got) == {"request_id", "part", "message", "block_message"}, "a record holds positions only"


def test_changing_only_the_ignored_fields_passes(provider):
    body = converse(provider, 3)
    body["max_tokens"] = 7
    body["metadata"] = {"user_id": "another"}
    body["system"][1].pop("cache_control")
    body["tools"][0]["cache_control"] = {"type": "ephemeral"}
    body["messages"][2]["content"][0]["cache_control"] = {"type": "ephemeral", "ttl": "1h"}
    body["messages"][0]["content"] = [{"type": "text", "text": "start", "cache_control": {"type": "ephemeral"}}]
    reordered = {k: body[k] for k in reversed(list(body))}
    status, _, raw = call(provider.url, reordered)
    assert status == 200, raw
    assert provider.refusals == []


def test_a_model_that_cannot_read_a_block_drops_it_and_one_that_can_checks_it(provider):
    body = converse(provider, 3, model=SONNET)
    body["system"][1]["text"] += " changed"
    status, _, _ = call(provider.url, dict(body, model=HAIKU))
    assert status == 200 and len(provider.dropped_blocks) == 3 and provider.refusals == []
    status, _, _ = call(provider.url, dict(body, model=OPUS))       # Opus reads Sonnet's blocks, so it checks them
    assert status == 400 and provider.refusals[-1]["part"] == "system"
    assert SP.can_read(OPUS, OPUS) and not SP.can_read(OPUS, SONNET) and not SP.can_read(HAIKU, OPUS)


def test_an_unknown_or_altered_block_is_refused(provider):
    body = converse(provider, 2)
    body["messages"][1]["content"][0]["thinking"] += "!"
    status, _, raw = call(provider.url, body)
    assert status == 400 and json.loads(raw)["error"]["message"] == SP.BAD_SIGNATURE
    body["messages"][1]["content"][0]["signature"] = "sig_nobody"
    assert call(provider.url, body)[0] == 400


# ---- what must arrive as sent --------------------------------------------------------------------

SENT_HEADERS = dict(AUTH, **{"anthropic-beta": "a-2026,b-2026", "x-claude-code-session-id": "s1"})


def sent_request():
    body = first_body()
    body["safeguards"] = {"mode": "auto"}
    body["messages"] = [{"role": "user", "content": "start"},
                        {"role": "assistant", "content": [{"type": "tool_use", "id": "toolu_a", "name": "Read", "input": {}}]},
                        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_a", "content": "x"}]}]
    return body


def arrive(provider, change=lambda b, h: None, exact=False):
    body = sent_request()
    provider.expect(body, SENT_HEADERS, exact=exact)
    got, headers = copy.deepcopy(body), dict(SENT_HEADERS)
    change(got, headers)
    status, _, raw = call(provider.url, got, headers=headers)
    assert status == 200, raw                     # a difference is recorded, never refused
    return [d["what"] for d in provider.differences]


def test_an_unchanged_request_records_no_difference(provider):
    assert arrive(provider, exact=True) == []
    assert len(provider.calls) == 1


def test_a_cache_marker_on_the_first_system_block_and_a_reordered_beta_list_are_not_differences(provider):
    def change(b, h):
        b["system"][0]["cache_control"] = {"type": "ephemeral"}
        h["anthropic-beta"] = "b-2026, a-2026"
    assert arrive(provider, change) == []


@pytest.mark.parametrize("what, change", [
    ("first_system_block", lambda b, h: b["system"][0].update(text="You are the lab!")),
    ("first_system_block", lambda b, h: b["system"].insert(0, {"type": "text", "text": "added first"})),
    ("safeguards", lambda b, h: b.pop("safeguards")),
    ("safeguards", lambda b, h: b["safeguards"].update(mode="off")),
    ("metadata", lambda b, h: b.update(metadata={"user_id": "u-made-up", "x": 1})),
    ("anthropic_beta", lambda b, h: h.update({"anthropic-beta": "a-2026"})),
    ("tool_use_ids", lambda b, h: (b["messages"][1]["content"][0].update(id="toolu_b"),
                                   b["messages"][2]["content"][0].update(tool_use_id="toolu_b"))),
])
def test_each_thing_that_must_arrive_as_sent_is_seen_when_it_differs(provider, what, change):
    assert arrive(provider, change) == [what]


def test_a_permission_check_must_leave_as_it_came_in_body_and_model(provider):
    assert arrive(provider, lambda b, h: b.update(model=SONNET), exact=True) == ["model", "body"]
    provider.differences.clear()
    assert arrive(provider, lambda b, h: b.update(max_tokens=1), exact=True) == ["body"]
    assert arrive(provider, lambda b, h: b.update(max_tokens=2)) == ["body"]      # not exact: nothing new recorded


def test_two_agents_are_compared_each_with_its_own_request(provider):
    one, two = sent_request(), sent_request()
    two["metadata"] = {"user_id": "agent-two"}
    provider.expect(one, dict(SENT_HEADERS, **{"x-claude-code-agent-id": "a1"}))
    provider.expect(two, dict(SENT_HEADERS, **{"x-claude-code-agent-id": "a2"}))
    for body, agent in ((two, "a2"), (one, "a1")):
        assert call(provider.url, body, headers=dict(SENT_HEADERS, **{"x-claude-code-agent-id": agent}))[0] == 200
    assert provider.differences == []
    call(provider.url, one, headers=dict(SENT_HEADERS, **{"x-claude-code-session-id": "other"}))
    assert [d["what"] for d in provider.differences] == ["unexpected_session"]


# ---- the rest of the wire ------------------------------------------------------------------------

def test_models_count_tokens_head_and_no_key(provider):
    status, headers, raw = call(provider.url, None, "/v1/models", method="GET")
    assert status == 200 and json.loads(raw)["data"][0]["id"] == OPUS and "anthropic-ratelimit-requests-remaining" in headers
    assert json.loads(call(provider.url, first_body(), "/v1/messages/count_tokens")[2])["input_tokens"] > 0
    assert call(provider.url, None, "/api/hello", method="HEAD")[0] == 200
    for path, method, body in (("/v1/messages", "POST", first_body()), ("/v1/models", "GET", None),
                               ("/v1/chat/completions", "POST", {"messages": []})):
        status, _, raw = call(provider.url, body, path, headers={}, method=method)
        assert status == 401 and json.loads(raw)["error"]["type"] == "authentication_error"


@pytest.mark.parametrize("status, kind", [(429, "rate_limit_error"), (500, "api_error"), (529, "overloaded_error")])
def test_errors_on_demand_then_normal_again_and_a_repeat_is_counted(provider, status, kind):
    provider.fail_next(status)
    got, headers, raw = call(provider.url, first_body())
    assert got == status and json.loads(raw)["error"]["type"] == kind and headers["request-id"]
    assert call(provider.url, first_body())[0] == 200
    assert list(provider.doubled().values()) == [2]


def test_the_stream_has_pings_and_the_chat_format_answers(provider):
    raw = call(provider.url, dict(first_body(), stream=True))[2].decode()
    assert "event: ping" in raw and "signature_delta" in raw and raw.rstrip().endswith('{"type": "message_stop"}')
    bearer = {"authorization": "Bearer made-up"}
    chat = {"model": "lab-chat", "messages": [{"role": "user", "content": "hi"}]}
    status, _, raw = call(provider.url, chat, "/v1/chat/completions", headers=bearer)
    assert status == 200 and json.loads(raw)["choices"][0]["message"]["role"] == "assistant"
    raw = call(provider.url, dict(chat, stream=True), "/v1/chat/completions", headers=bearer)[2].decode()
    assert "chat.completion.chunk" in raw and raw.rstrip().endswith("data: [DONE]")


def test_two_hundred_slow_answers_stay_open_at_once(provider):
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (max(soft, 2048) if hard == resource.RLIM_INFINITY else min(max(soft, 2048), hard), hard))
    try:
        provider.gate.clear()
        results = []

        def one(n):
            body = dict(first_body(), stream=bool(n % 2), metadata={"n": n})
            results.append(call(provider.url, body)[0])

        threads = [threading.Thread(target=one, args=(n,), daemon=True) for n in range(200)]
        for t in threads:
            t.start()
        deadline = time.time() + 60
        while provider.in_flight < 200 and time.time() < deadline:
            time.sleep(0.02)
        assert provider.in_flight == 200, "200 answers are held open together"
        assert results == []
        provider.gate.set()
        for t in threads:
            t.join(60)
        assert results == [200] * 200 and provider.peak_in_flight == 200
    finally:
        provider.gate.set()
        resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))
