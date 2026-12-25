"""Spec 002 T033, FR-011 and FR-071: what goes through the gateway arrives unchanged. docs/routing/pass-through.md.

Real loopback sockets on both sides. Every login and key here is made up. Two stand-in providers, so that a
credential that reaches the wrong one is seen.
"""
from __future__ import annotations

import json
import logging
import socket
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

from loss_wire import wired

LOGIN = "Bearer sk-ant-oat01-MADEUP-login-for-tests-only"
KEY = "sk-ant-api03-MADEUP-key-for-tests-only"
OR_KEY = "Bearer sk-or-v1-MADEUP-key-for-tests-only"
SECRETS = [s.split()[-1] for s in (LOGIN, KEY, OR_KEY)]
AGENT = "transparency-marker-agent"
BASE = {"anthropic-version": "2023-06-01", "content-type": "application/json", "user-agent": AGENT}

# Odd spacing and fields Cheaper has never heard of.
REQUEST = (b'{ "model":"claude-opus-4-6",  "max_tokens":16, "brand_new_field":{"deep":[1,null,"\xc3\xa9"]},'
           b' "safeguards":{"mode":"auto","unknown_part":true},'
           b' "messages":[{"role":"user","content":"hi"},'
           b'{"role":"assistant","content":[{"type":"tool_use","id":"toolu_01AbC-_x","name":"t","input":{}}]},'
           b'{"role":"user","content":[{"type":"tool_result","tool_use_id":"toolu_01AbC-_x","content":"ok"}]}] }')
STREAMED = REQUEST[:-1] + b',"stream":true}'

ANSWER = (b'{"id":"msg_1", "type":"message","role":"assistant","model":"m","new_answer_field":1,'
          b'"content":[{"type":"tool_use","id":"toolu_09ZzY-_q","name":"t","input":{}}],'
          b'"safeguard_results":[{"flagged":false,"extra":"x"}],"usage":{"input_tokens":3,"output_tokens":4}}')

PING = b"event: ping\ndata: {\"type\": \"ping\"}\n\n: keep-alive\n\n"
REST = (b'event: content_block_start\ndata: {"type":"content_block_start","index":0,"content_block":'
        b'{"type":"tool_use","id":"toolu_09ZzY-_q","name":"t","input":{}}}\n\n'
        b'event: message_delta\ndata: {"type":"message_delta","safeguard_results":[{"flagged":false}]}\n\n'
        b'event: message_stop\ndata: {}\n\n')

LIMIT_HEADERS = {
    "retry-after": "7", "x-should-retry": "false", "request-id": "req_madeup",
    "anthropic-request-id": "req_madeup2", "anthropic-organization-id": "org_madeup",
    "anthropic-ratelimit-requests-remaining": "0", "anthropic-ratelimit-tokens-reset": "2027-01-01T00:00:00Z",
    "anthropic-ratelimit-unified-status": "rejected", "anthropic-new-header-tomorrow": "yes",
}


class Provider:
    def __init__(self):
        self.mode = "answer"        # answer | error | stream | silent | cut_stream | cut_body
        self.status, self.error = 200, b""
        self.go_on = threading.Event()
        self.went_on_alone = False
        self.seen: list[dict] = []
        me = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def _head(self, status, headers):
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("connection", "close")
                self.end_headers()

            def _piece(self, data):
                self.wfile.write(b"%x\r\n%s\r\n" % (len(data), data))
                self.wfile.flush()

            def _serve(self):
                self.close_connection = True
                raw = self.rfile.read(int(self.headers.get("content-length") or 0))
                me.seen.append({"method": self.command, "path": self.path, "body": raw,
                                "headers": [(k.lower(), v) for k, v in self.headers.items()]})
                if me.mode == "silent":
                    self.connection.shutdown(socket.SHUT_RDWR)
                    return
                if me.mode == "cut_body":
                    self._head(200, {"content-type": "application/json", "content-length": str(len(ANSWER))})
                    self.wfile.write(ANSWER[:20])
                    return
                if me.mode in ("stream", "cut_stream"):
                    self._head(200, {"content-type": "text/event-stream", "transfer-encoding": "chunked",
                                     **LIMIT_HEADERS})
                    self._piece(PING)
                    if me.mode == "cut_stream":
                        return          # no last chunk: the provider hung up
                    me.went_on_alone = not me.go_on.wait(5)
                    self._piece(REST)
                    self._piece(b"")
                    return
                data = me.error if me.mode == "error" else ANSWER
                self._head(me.status, {"content-type": "application/json", "content-length": str(len(data)),
                                       **LIMIT_HEADERS})
                if self.command != "HEAD":
                    self.wfile.write(data)

            do_GET = do_POST = do_HEAD = do_PUT = do_PATCH = do_DELETE = _serve

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@contextmanager
def rig(monkeypatch):
    """(gateway_url, anthropic_and_openai, openrouter)."""
    import app as app_module

    with wired(monkeypatch) as (gw, _unused):
        first, other = Provider(), Provider()
        monkeypatch.setattr(app_module, "UPSTREAM", first.url)
        monkeypatch.setattr(app_module, "ANTHROPIC_MSG_URL", f"{first.url}/v1/messages")
        monkeypatch.setattr(app_module, "OPENAI_UPSTREAM", first.url)
        monkeypatch.setattr(app_module, "OPENAI_CHAT_URL", f"{first.url}/v1/chat/completions")
        monkeypatch.setitem(app_module.PROVIDER_UPSTREAMS, "openrouter", other.url)
        try:
            yield gw, first, other
        finally:
            for p in (first, other):
                p.go_on.set()
                p.server.shutdown()
                p.server.server_close()


def send(url, content=REQUEST, headers=None, method="POST", **kw):
    return httpx.request(method, url, content=content, headers={**BASE, "x-api-key": KEY, **(headers or {})},
                         trust_env=False, timeout=10, **kw)


BYPASS = {"x-router-bypass": "1"}
# (path, extra request headers). The first four relay the client's bytes; the last two are routed and rebuild them.
RELAYED = [("/v1/messages", BYPASS), ("/v1/messages/count_tokens", {}), ("/v1/anything_new", {}),
           ("/openrouter/v1/embeddings", {})]
ROUTED = [("/v1/messages", {}), ("/v1/chat/completions", {})]
EVERY = RELAYED + ROUTED + [("/openrouter/v1/chat/completions", {})]


@pytest.mark.parametrize("status", [400, 401, 403, 404, 413, 429, 500, 529])
@pytest.mark.parametrize("path,extra", EVERY)
def test_provider_errors_keep_status_body_and_retry_and_limit_headers(monkeypatch, path, extra, status):
    error = b'{"type":"error", "error":{"type":"some_new_error","message":"prompt is too long: 1 > 0"}}'
    with rig(monkeypatch) as (gw, first, other):
        for p in (first, other):
            p.mode, p.status, p.error = "error", status, error
        r = send(gw + path, headers=extra)
    assert r.status_code == status
    assert r.content == error
    assert {k: r.headers.get(k) for k in LIMIT_HEADERS} == LIMIT_HEADERS
    assert len([s for s in first.seen + other.seen if s["method"] == "POST"]) == 1


@pytest.mark.parametrize("path,extra", EVERY)
def test_anthropic_headers_and_the_query_go_on(monkeypatch, path, extra):
    headers = {**extra, "anthropic-beta": "a-2027-01-01,b", "anthropic-dangerous-direct-browser-access": "true",
               "anthropic-something-not-invented-yet": "v; q=1"}
    with rig(monkeypatch) as (gw, first, other):
        send(gw + path + "?beta=true&token=madeup-dash&x=%20y&x=2", headers=headers)
        (sent,) = [s for s in first.seen + other.seen if s["method"] == "POST"]
    assert sent["path"].split("?")[1] == "beta=true&x=%20y&x=2"
    got = {k: v for k, v in sent["headers"] if k.startswith("anthropic-")}
    assert got == {k: v for k, v in {**BASE, **headers}.items() if k.startswith("anthropic-")}


@pytest.mark.parametrize("path,extra", RELAYED)
def test_relayed_bytes_are_exact_both_ways(monkeypatch, path, extra):
    with rig(monkeypatch) as (gw, first, other):
        r = send(gw + path, headers=extra)
        (sent,) = first.seen + other.seen
    assert sent["body"] == REQUEST
    assert r.content == ANSWER


@pytest.mark.parametrize("path,extra", ROUTED + [("/openrouter/v1/chat/completions", {})])
def test_a_routed_request_keeps_unknown_fields_safeguards_and_tool_ids(monkeypatch, path, extra):
    with rig(monkeypatch) as (gw, first, other):
        r = send(gw + path, headers=extra)
        (sent,) = [s for s in first.seen + other.seen if s["method"] == "POST"]
    got, asked = json.loads(sent["body"]), json.loads(REQUEST)
    assert got.pop("model") == r.headers["x-router-model"]
    asked.pop("model")
    if path == "/v1/chat/completions":
        got.pop("reasoning_effort", None)      # the router's effort, when the caller wrote none
    assert got == asked
    assert r.content == ANSWER          # tool-use ids and safeguard_results come back byte for byte


@pytest.mark.parametrize("path,extra", EVERY)
def test_a_stream_keeps_its_pings_and_hands_them_on_at_once(monkeypatch, path, extra):
    with rig(monkeypatch) as (gw, first, other):
        first.mode = other.mode = "stream"
        got = b""
        with httpx.stream("POST", gw + path, content=STREAMED, headers={**BASE, "x-api-key": KEY, **extra},
                          trust_env=False, timeout=10) as r:
            for chunk in r.iter_raw():
                got += chunk
                if got.startswith(PING):       # only now may the provider send the rest
                    first.go_on.set()
                    other.go_on.set()
        assert {k: r.headers.get(k) for k in LIMIT_HEADERS} == LIMIT_HEADERS
        assert not (first.went_on_alone or other.went_on_alone), "the ping was held back"
    assert got == PING + REST


@pytest.mark.parametrize("path", ["/api/hello", "/v1/models", "/openrouter/v1/models",
                                  "/openrouter/v1/chat/completions"])
def test_head_is_answered_by_that_paths_provider_as_it_stands(monkeypatch, path):
    """The mounts once had no HEAD of their own, so it fell to the catch-all: another company got the key."""
    mount = path.startswith("/openrouter/")
    auth = {"authorization": OR_KEY if mount else LOGIN}
    with rig(monkeypatch) as (gw, first, other):
        r = httpx.head(gw + path + "?a=1", headers={**BASE, **auth}, trust_env=False, timeout=10)
        right, wrong = (other, first) if mount else (first, other)
        assert wrong.seen == []
        (sent,) = right.seen
    assert (sent["method"], sent["path"].endswith("?a=1")) == ("HEAD", True)
    assert dict(sent["headers"])["authorization"] == auth["authorization"]
    assert r.status_code == 200
    assert r.headers["content-length"] == str(len(ANSWER))
    assert {k: r.headers.get(k) for k in LIMIT_HEADERS} == LIMIT_HEADERS


@pytest.mark.parametrize("path,extra", EVERY)
@pytest.mark.parametrize("mode", ["silent", "cut_body"])
def test_a_provider_that_hangs_up_is_a_502_and_nothing_is_sent_twice(monkeypatch, path, extra, mode):
    with rig(monkeypatch) as (gw, first, other):
        first.mode = other.mode = mode
        r = send(gw + path, headers=extra)
        posts = [s for s in first.seen + other.seen if s["method"] == "POST"]
    assert r.status_code == 502
    assert r.headers["x-cheaper-upstream-error"] == "connect"
    assert r.json()["type"] == "error"
    assert len(posts) == 1


@pytest.mark.parametrize("path,extra", EVERY + [("/v1/chat/completions", BYPASS)])
def test_a_stream_cut_off_stays_cut_off(monkeypatch, path, extra):
    """The client must not take half an answer for a whole one."""
    import app as app_module

    rows = []
    monkeypatch.setattr(app_module.METRICS, "record", lambda **kw: rows.append(kw))
    with rig(monkeypatch) as (gw, first, other):
        first.mode = other.mode = "cut_stream"
        got = b""
        try:
            with pytest.raises(httpx.RemoteProtocolError):
                with httpx.stream("POST", gw + path, content=STREAMED, headers={**BASE, "x-api-key": KEY, **extra},
                                  trust_env=False, timeout=10) as r:
                    for chunk in r.iter_raw():
                        got += chunk
        finally:        # also while the case still hangs: the provider was asked once
            assert len([s for s in first.seen + other.seen if s["method"] == "POST"]) == 1
    assert got == PING
    if (path, extra) in ROUTED:
        deadline = time.time() + 5
        while not rows and time.time() < deadline:
            time.sleep(0.02)
        assert len(rows) == 1


# Every other path. Only Anthropic's own requests may go to Anthropic with a credential (FR-071).
OPENAI_KEY = "sk-proj-MADEUP-key-for-tests-only"
NO_SIGN = [
    ("GET", "/v1/models", {"authorization": f"Bearer {OPENAI_KEY}", "openai-organization": "org-madeup"}),
    ("HEAD", "/v1/models", {"authorization": f"Bearer {OPENAI_KEY}"}),
    ("POST", "/v1/responses", {"authorization": f"Bearer {OPENAI_KEY}"}),
    ("POST", "/v1/embeddings", {"api-key": OPENAI_KEY}),
    ("GET", "/v1/models", {"x-api-key": OPENAI_KEY}),
    ("POST", f"/v1beta/models/m:generateContent?key={OPENAI_KEY}", {}),
    ("GET", f"/anything?api%5Fkey={OPENAI_KEY}", {}),
    ("GET", "/api/v1/models", {"authorization": OR_KEY}),
    # An Anthropic key does not vouch for the other key beside it.
    ("GET", "/v1/models", {"x-api-key": KEY, "authorization": f"Bearer {OPENAI_KEY}"}),
]


@pytest.mark.parametrize("extra", [{}, BYPASS])
@pytest.mark.parametrize("method,path,auth", NO_SIGN)
def test_a_key_that_is_not_known_to_be_anthropics_goes_nowhere(monkeypatch, method, path, auth, extra):
    import app as app_module

    with rig(monkeypatch) as (gw, first, other):
        openai = Provider()
        monkeypatch.setattr(app_module, "OPENAI_UPSTREAM", openai.url)
        try:
            r = httpx.request(method, gw + path, headers={**auth, **extra, "user-agent": "OpenAI/Python 2.0"},
                              content=b"{}" if method == "POST" else None, trust_env=False, timeout=10)
        finally:
            openai.server.shutdown()
            openai.server.server_close()
        assert first.seen + other.seen + openai.seen == []
        # Control: the stand-in for Anthropic does see this path when Claude Code asks.
        httpx.get(gw + "/v1/models", headers={**BASE, "x-api-key": KEY}, trust_env=False, timeout=10)
        assert len(first.seen) == 1
    assert r.status_code == 503
    assert r.headers["x-should-retry"] == "false"
    if method != "HEAD":
        assert r.json()["type"] == "error" and r.json()["error"]["type"] == "provider_unknown"
    assert OPENAI_KEY not in str(dict(r.headers)) + r.text


VERSION = {"anthropic-version": "2023-06-01"}
CLI = {"user-agent": "claude-cli/2.1.346 (external, cli)"}
ODD = {"authorization": "Bearer MADEUP-company-gateway-token"}      # ANTHROPIC_AUTH_TOKEN can be anything


@pytest.mark.parametrize("method,path,headers", [
    # Seen from Claude Code 2.1.346 against a stand-in (docs/routing/pass-through.md).
    ("GET", "/v1/models?limit=1000", {**VERSION, "user-agent": "claude-code/2.1.346", "x-api-key": KEY}),
    ("GET", "/v1/models?limit=1000", {**VERSION, "user-agent": "claude-code/2.1.346", **ODD}),
    # Not seen in that run, so each sign is kept wide enough to let it through.
    ("POST", "/v1/messages/count_tokens?beta=true", ODD),
    ("HEAD", "/api/hello", {}),
    ("GET", "/api/hello", ODD),
    ("HEAD", "/", {}),
    ("GET", "/api/some/path?after=1", {"authorization": LOGIN}),
    ("GET", "/api/some/path", {**CLI, **ODD}),
    ("POST", "/v1/files", {"anthropic-beta": "files-api-2025-04-14", **ODD}),
])
def test_what_claude_code_sends_on_other_paths_still_goes_to_anthropic(monkeypatch, method, path, headers):
    with rig(monkeypatch) as (gw, first, other):
        r = httpx.request(method, gw + path, headers=headers, content=REQUEST if method == "POST" else None,
                          trust_env=False, timeout=10)
        (sent,) = first.seen
        assert other.seen == []
    assert r.status_code == 200
    assert (sent["method"], sent["path"]) == (method, path)
    assert sent["body"] == (REQUEST if method == "POST" else b"")
    got = dict(sent["headers"])
    assert {k: got.get(k) for k in headers} == headers


class _Keep(logging.Handler):
    def __init__(self):
        super().__init__(level=1)
        self.lines: list[str] = []

    def emit(self, record):
        text = record.getMessage()
        if record.exc_info:
            text += logging.Formatter().formatException(record.exc_info)
        self.lines.append(text)


def test_a_login_and_a_key_reach_only_their_provider_and_are_written_nowhere(monkeypatch, tmp_path):
    """FR-071. A login and a key, as they came, over every path and failure; then every file, log line and
    error text of the sandbox is searched for them."""
    import app as app_module
    import conversation_plan
    import learning_store
    from metrics import Metrics

    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv(learning_store.ENV_MODE, "record")
    monkeypatch.setenv("CHEAPER_LEARNING_DB", str(tmp_path / "learning.db"))
    monkeypatch.setattr(app_module, "METRICS", Metrics(str(tmp_path / "metrics.db")))
    monkeypatch.setattr(conversation_plan, "PATH", str(tmp_path / "plans.db"))
    monkeypatch.setattr(app_module, "MODE", "heuristic")
    conversation_plan.reset()

    keep = _Keep()
    loggers = [logging.getLogger(n) for n in ("", "uvicorn", "uvicorn.error", "uvicorn.access",
                                              "cheaper", "cheaper.upstream", "httpx", "httpcore")]
    before = [(lg, lg.level) for lg in loggers]
    answers: list[str] = []

    def keep_answer(r):
        answers.append(str(dict(r.headers)) + r.text)

    try:
        with rig(monkeypatch) as (gw, first, other):
            for lg in loggers:          # after the server start, which sets uvicorn's own levels
                lg.addHandler(keep)
                lg.setLevel(1)

            # A subscription login: each request leaves exactly once, and nothing of Cheaper's own goes with it.
            for path, extra in ROUTED + RELAYED[:3]:
                n = len(first.seen)
                keep_answer(send(gw + path, headers={**extra, "authorization": LOGIN, "x-api-key": ""}))
                assert len(first.seen) == n + 1, path
                assert dict(first.seen[-1]["headers"])["authorization"] == LOGIN
            assert not other.seen

            for path, extra in ROUTED + RELAYED[:3]:
                keep_answer(send(gw + path, headers=extra))
                assert dict(first.seen[-1]["headers"])["x-api-key"] == KEY
            for path, extra in [("/openrouter/v1/chat/completions", {}), ("/openrouter/v1/embeddings", {})]:
                keep_answer(httpx.post(gw + path, content=REQUEST, trust_env=False,
                                       headers={**BASE, **extra, "authorization": OR_KEY}))
                assert dict(other.seen[-1]["headers"])["authorization"] == OR_KEY

            anthropic_text = str([s["headers"] for s in first.seen])
            other_text = str([s["headers"] for s in other.seen])
            assert OR_KEY.split()[-1] not in anthropic_text
            assert LOGIN.split()[-1] not in other_text and KEY not in other_text
            assert all(s["path"].split("?")[0].startswith("/v1/") for s in first.seen)

            # Every error text Cheaper itself writes.
            for mode in ("silent", "cut_body", "cut_stream"):
                first.mode = other.mode = mode
                for path, extra in ROUTED + [("/v1/anything_new", {})]:
                    try:
                        keep_answer(send(gw + path, content=STREAMED if mode == "cut_stream" else REQUEST,
                                         headers={**extra, "authorization": LOGIN}))
                    except httpx.HTTPError as exc:
                        answers.append(repr(exc))
            first.mode = "answer"

            def boom(*_a, **_k):
                raise RuntimeError("planted")

            monkeypatch.setattr(app_module, "decide", boom)         # own fault, then the original is sent
            keep_answer(send(gw + "/v1/messages", headers={"authorization": LOGIN}))
            monkeypatch.setattr(app_module, "_request_id", boom)    # a fault after the send: a 500
            keep_answer(send(gw + "/v1/chat/completions", headers={"authorization": LOGIN}))
            time.sleep(0.2)
    finally:
        for lg, level in before:
            lg.removeHandler(keep)
            lg.setLevel(level)

    files = [p for root in (tmp_path, Path(app_module.auth.token_path()).parent) for p in root.rglob("*")
             if p.is_file()]
    written = b"".join(p.read_bytes() for p in files)
    logs = "\n".join(keep.lines)
    # Controls: the search can see what was written.
    assert AGENT.encode() in written
    assert "planted" in logs and "upstream connect failure" in logs
    assert len(answers) >= 20
    for secret in SECRETS:
        assert secret.encode() not in written, [p.name for p in files if secret.encode() in p.read_bytes()]
        assert secret not in logs
        assert not [a for a in answers if secret in a]
