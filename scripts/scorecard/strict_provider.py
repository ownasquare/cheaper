#!/usr/bin/env python3
"""A strict stand-in provider for the lab (stdlib only). It binds 127.0.0.1 and never opens an outbound socket.

Contract: specs/002-feature-evaluation/contracts/scorecard.md, "Strict stand-in provider". It is
`scripts/baseline/fake_provider.py` (imported, not edited) plus:

  1. thinking with a signature over the exact `system`, `tools` and earlier messages it received;
  2. a 400 ("The block is bound to a different conversation") when a later request carries another earlier part,
     recorded by part and message position only;
  3. a block the new model cannot read is dropped (table `READABLE_BY`);
  4. `ping` events, `request-id`, `anthropic-ratelimit-*`, `/v1/models`, `count_tokens`, `HEAD`, 401, 429/500/529 on demand;
  5. a counter by request content, so a doubled request is seen;
  6. the chat completions format;
  7. a record of anything that had to arrive as sent and did not (`expect`).

Records hold positions, digests and request ids, never message text or a header value.

    with StrictProvider() as p:
        p.expect(sent_body, sent_headers)            # optional, before the request goes through a gateway
        ...                                          # point the gateway or a client at p.url
        p.refusals, p.differences, p.doubled()
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "baseline"))
import fake_provider as FP  # noqa: E402

REFUSAL = "The block is bound to a different conversation"
BAD_SIGNATURE = "Invalid `signature` in `thinking` block"
THINKING_TYPES = ("thinking", "redacted_thinking")
SESSION_HEADER, AGENT_HEADER = "x-claude-code-session-id", "x-claude-code-agent-id"

# Point 3: which models can read a thinking block, by the model that made it. A model not listed here made a block
# that only it can read. The two rows are the lab's reading of research.md section 3.
READABLE_BY = {
    "claude-opus-5-6": {"claude-opus-5-6"},
    "claude-sonnet-5-6": {"claude-sonnet-5-6", "claude-opus-5-6"},
}

ERRORS = {401: ("authentication_error", "invalid x-api-key"), 429: ("rate_limit_error", "rate limited"),
          500: ("api_error", "internal server error"), 529: ("overloaded_error", "Overloaded")}


def can_read(producer: str, reader: str) -> bool:
    return reader in READABLE_BY.get(producer, {producer})


def _plain(obj):
    """`obj` without any `cache_control`, at every depth: the provider does not count it as a change."""
    if isinstance(obj, dict):
        return {k: _plain(v) for k, v in obj.items() if k != "cache_control"}
    if isinstance(obj, list):
        return [_plain(v) for v in obj]
    return obj


def _blocks(content):
    """A string and a one text block list are the same content (a client converts one to the other to add a marker)."""
    return [{"type": "text", "text": content}] if isinstance(content, str) else content


def digest(obj) -> str:
    return hashlib.sha256(FP._canon(_plain(obj)).encode()).hexdigest()[:16]


def part_digests(body: dict) -> dict:
    msgs = body.get("messages") or []
    return {"system": digest(_blocks(body.get("system"))), "tools": digest(body.get("tools")),
            "messages": [digest({**m, "content": _blocks(m.get("content"))}) for m in msgs]}


def _first_system(body: dict):
    sysv = _blocks(body.get("system"))
    return _plain(sysv[0]) if sysv else None


def _tool_ids(body: dict) -> list:
    out = []
    for m in body.get("messages") or []:
        for b in m.get("content") if isinstance(m.get("content"), list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                out.append(("use", b.get("id")))
            elif b.get("type") == "tool_result":
                out.append(("result", b.get("tool_use_id")))
    return out


def _betas(headers: dict) -> set:
    return {v.strip() for v in (headers.get("anthropic-beta") or "").split(",") if v.strip()}


def _lower(headers) -> dict:
    return {str(k).lower(): v for k, v in (headers or {}).items()}


class StrictProvider(FP.FakeProvider):
    def __init__(self, model="claude-haiku-5-5", responder=None, latency_ms=0.0, stream_chunk_ms=0.0, log_path=None, **kw):
        super().__init__(model=model, responder=responder, latency_ms=latency_ms, stream_chunk_ms=stream_chunk_ms,
                         log_path=log_path, **kw)
        self.issued: dict = {}
        self.refusals: list = []
        self.dropped_blocks: list = []
        self.differences: list = []
        self.seen: collections.Counter = collections.Counter()
        self.gate = threading.Event()          # clear it to hold every answer; set it to release them
        self.gate.set()
        self.in_flight = self.peak_in_flight = 0
        self._failures: list = []
        self._expected: dict = {}
        self.httpd.RequestHandlerClass = _handler(self, self.httpd.RequestHandlerClass)
        self.httpd.socket.listen(1024)         # the default backlog is small; 200 connections may arrive at once

    # ---- what the caller sets up -----------------------------------------------------------------
    def fail_next(self, status: int, times: int = 1) -> None:
        if status not in ERRORS:
            raise ValueError("fail_next takes one of %s" % sorted(ERRORS))
        with self._lock:
            self._failures.extend([status] * times)

    def expect(self, body: dict, headers=None, exact: bool = False) -> None:
        """Register what the client sent. The next request of the same session and agent is compared with it.
        `exact` is for a permission check: the whole body and the model must be the client's."""
        h = _lower(headers)
        with self._lock:
            self._expected[(h.get(SESSION_HEADER, ""), h.get(AGENT_HEADER, ""))] = (json.loads(json.dumps(body)), h, exact)

    def doubled(self) -> dict:
        """{content digest: times} for every request content received more than once."""
        with self._lock:
            return {k: n for k, n in self.seen.items() if n > 1}

    # ---- the checks ------------------------------------------------------------------------------
    def compare(self, body: dict, headers: dict, rid: str) -> None:
        h = _lower(headers)
        key = (h.get(SESSION_HEADER, ""), h.get(AGENT_HEADER, ""))
        with self._lock:
            if not self._expected:
                return
            want = self._expected.get(key)
        if want is None:
            return self._differ(rid, "unexpected_session")
        sent, sent_h, exact = want
        if _first_system(sent) != _first_system(body):
            self._differ(rid, "first_system_block")
        for field in ("safeguards", "metadata"):
            if sent.get(field) != body.get(field) or (field in sent) != (field in body):
                self._differ(rid, field)
        if _betas(sent_h) != _betas(h):
            self._differ(rid, "anthropic_beta")
        if _tool_ids(sent) != _tool_ids(body):
            self._differ(rid, "tool_use_ids")
        if exact:
            if sent.get("model") != body.get("model"):
                self._differ(rid, "model")
            if FP._canon(sent) != FP._canon(body):
                self._differ(rid, "body")

    def _differ(self, rid: str, what: str) -> None:
        with self._lock:
            self.differences.append({"request_id": rid, "what": what})

    def check_prefix(self, body: dict, rid: str):
        """None, or the refusal message. Every thinking block the target model can read must sit after the same
        `system`, `tools` and messages as when it was made."""
        msgs = body.get("messages") or []
        now = None
        for at, m in enumerate(msgs):
            content = m.get("content") if isinstance(m, dict) else None
            for n, block in enumerate(content if isinstance(content, list) else []):
                if not isinstance(block, dict) or block.get("type") not in THINKING_TYPES:
                    continue
                with self._lock:
                    made = self.issued.get(block.get("signature") or block.get("data"))
                if made is None:
                    return self._refuse(rid, BAD_SIGNATURE, "block", at, at)
                if not can_read(made["model"], body.get("model") or ""):
                    with self._lock:
                        self.dropped_blocks.append({"request_id": rid, "message": at, "block": n})
                    continue
                if block.get("thinking", "") != made["text"]:
                    return self._refuse(rid, BAD_SIGNATURE, "block", at, at)
                now = now or part_digests(body)
                for part in ("system", "tools"):
                    if now[part] != made["parts"][part]:
                        return self._refuse(rid, REFUSAL, part, None, at)
                before, earlier = made["parts"]["messages"], now["messages"][:at]
                if before != earlier:
                    first = next((i for i, (a, b) in enumerate(zip(before, earlier)) if a != b), min(len(before), len(earlier)))
                    return self._refuse(rid, REFUSAL, "messages", first, at)
        return None

    def _refuse(self, rid, message, part, position, block_message) -> str:
        with self._lock:
            self.refusals.append({"request_id": rid, "part": part, "message": position, "block_message": block_message})
        return message

    def _thinking_block(self, body: dict, rid: str, model: str) -> dict:
        parts = part_digests(body)
        text = "lab reasoning " + parts["messages"][-1] if parts["messages"] else "lab reasoning"
        sig = "sig_" + hashlib.sha256((rid + FP._canon(parts) + model).encode()).hexdigest()
        with self._lock:
            self.issued[sig] = {"parts": parts, "text": text, "model": model}
        return {"type": "thinking", "thinking": text, "signature": sig}

    # ---- the answers -----------------------------------------------------------------------------
    def _messages(self, h, body: dict, nbytes: int, rid: str) -> None:
        self.compare(body, dict(h.headers), rid)
        refusal = self.check_prefix(body, rid)
        if refusal:
            return self._error(h, 400, "invalid_request_error", refusal, rid)
        first = next((m for m in body.get("messages") or [] if m.get("role") == "user"), {})
        c = first.get("content")
        text0 = c if isinstance(c, str) else " ".join(b.get("text", "") for b in c or [] if isinstance(b, dict))
        task = FP.TASK_RE.search(text0 or "")
        turn = sum(1 for x in body.get("messages") or [] if x.get("role") == "assistant")
        model = body.get("model") or self.model
        reply = self.responder(FP.SimpleNamespace(body=body, task_id=task.group(1) if task else "", turn=turn, model=model))
        content = list(reply["content"])
        thinking = body.get("thinking")
        if thinking and (not isinstance(thinking, dict) or thinking.get("type") != "disabled"):
            content.insert(0, self._thinking_block(body, rid, model))
        split = self.cache_split(body)
        out = max(1, sum(FP.tok(FP._canon(b)) for b in content) // 2)
        usage = self._usage(split, out)
        msg = {"id": "msg_lab_" + rid[-6:], "type": "message", "role": "assistant", "model": model, "content": content,
               "stop_reason": reply["stop_reason"], "stop_sequence": None, "usage": usage}
        if self.omit_usage:
            del msg["usage"]
        row = {"ts": round(time.time(), 3), "request_id": rid, "model": model, "n_msgs": len(body.get("messages") or []),
               "req_bytes": nbytes, "stream": bool(body.get("stream")), "in": split["input"], "out": out,
               "cache_read": split["cache_read"], "c5": split["c5"], "c1": split["c1"]}
        self._record(row)
        self._wait()
        if not body.get("stream"):
            return self._send(h, 200, msg, rid)
        self._stream(h, rid, _events(msg, usage, out))

    def _chat(self, h, body: dict, rid: str) -> None:
        model = body.get("model") or self.model
        text = "OK"
        usage = {"prompt_tokens": FP.tok(FP._canon(body.get("messages") or [])), "completion_tokens": 1}
        usage["total_tokens"] = usage["prompt_tokens"] + 1
        base = {"id": "chatcmpl_" + rid[-6:], "model": model, "created": int(time.time())}
        self._record({"ts": round(time.time(), 3), "request_id": rid, "model": model, "stream": bool(body.get("stream"))})
        self._wait()
        if not body.get("stream"):
            return self._send(h, 200, {**base, "object": "chat.completion", "usage": usage, "choices": [
                {"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}]}, rid)
        chunk = {**base, "object": "chat.completion.chunk"}
        self._stream(h, rid, [
            (None, {**chunk, "choices": [{"index": 0, "delta": {"role": "assistant", "content": text}, "finish_reason": None}]}),
            (None, {**chunk, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": usage}),
            (None, "[DONE]")])

    def _record(self, row: dict) -> None:
        with self._lock:
            self.calls.append(row)
            if self.log_path:
                with open(self.log_path, "a", encoding="utf-8") as fh:
                    fh.write(json.dumps(row, sort_keys=True) + "\n")

    def _wait(self) -> None:
        with self._lock:
            self.in_flight += 1
            self.peak_in_flight = max(self.peak_in_flight, self.in_flight)
        try:
            self.gate.wait(timeout=120)
            if self.latency_ms:
                time.sleep(self.latency_ms / 1000.0)
        finally:
            with self._lock:
                self.in_flight -= 1

    def _headers(self, h, rid: str) -> None:
        h.send_header("request-id", rid)
        for name, value in (("requests-limit", "4000"), ("requests-remaining", "3999"), ("requests-reset", "2030-01-01T00:00:00Z"),
                            ("tokens-limit", "400000"), ("tokens-remaining", "399000"), ("tokens-reset", "2030-01-01T00:00:00Z")):
            h.send_header("anthropic-ratelimit-" + name, value)

    def _send(self, h, status: int, obj, rid: str) -> None:
        data = json.dumps(obj).encode()
        h.send_response(status)
        h.send_header("content-type", "application/json")
        h.send_header("content-length", str(len(data)))
        if status in (429, 529):
            h.send_header("retry-after", "1")
        self._headers(h, rid)
        h.end_headers()
        h.wfile.write(data)

    def _error(self, h, status: int, kind: str, message: str, rid: str) -> None:
        self._send(h, status, {"type": "error", "error": {"type": kind, "message": message}, "request_id": rid}, rid)

    def _stream(self, h, rid: str, events: list) -> None:
        h.send_response(200)
        h.send_header("content-type", "text/event-stream")
        h.send_header("connection", "close")
        self._headers(h, rid)
        h.end_headers()
        h.close_connection = True
        for name, data in events:
            payload = data if isinstance(data, str) else json.dumps(data)
            h.wfile.write(((f"event: {name}\n" if name else "") + f"data: {payload}\n\n").encode())
            h.wfile.flush()
            if self.stream_chunk_ms:
                time.sleep(self.stream_chunk_ms / 1000.0)


def _events(msg: dict, usage: dict, out: int) -> list:
    ping = ("ping", {"type": "ping"})
    ev = [("message_start", {"type": "message_start", "message": {**msg, "content": [], "stop_reason": None,
                                                                  "usage": {**usage, "output_tokens": 1}}}), ping]
    for i, b in enumerate(msg["content"]):
        if b["type"] == "thinking":
            start = {"type": "thinking", "thinking": "", "signature": ""}
            deltas = [{"type": "thinking_delta", "thinking": b["thinking"]}, {"type": "signature_delta", "signature": b["signature"]}]
        elif b["type"] == "text":
            start, deltas = {"type": "text", "text": ""}, [{"type": "text_delta", "text": b["text"]}]
        else:
            start = {**b, "input": {}}
            deltas = [{"type": "input_json_delta", "partial_json": json.dumps(b.get("input") or {})}]
        ev.append(("content_block_start", {"type": "content_block_start", "index": i, "content_block": start}))
        ev += [("content_block_delta", {"type": "content_block_delta", "index": i, "delta": d}) for d in deltas]
        ev.append(("content_block_stop", {"type": "content_block_stop", "index": i}))
    ev += [ping, ("message_delta", {"type": "message_delta", "delta": {"stop_reason": msg["stop_reason"], "stop_sequence": None},
                                    "usage": {"output_tokens": out}}), ("message_stop", {"type": "message_stop"})]
    return ev


def _handler(outer: StrictProvider, base):
    class Strict(base):
        def _rid(self) -> str:
            with outer._lock:
                outer._n += 1
                return f"req_lab_{outer._n:06d}"

        def _authorised(self) -> bool:
            return bool(self.headers.get("x-api-key") or (self.headers.get("authorization") or "").startswith("Bearer "))

        def do_HEAD(self):
            self.send_response(200)
            self.send_header("content-length", "0")
            outer._headers(self, self._rid())
            self.end_headers()

        def do_GET(self):
            rid = self._rid()
            if self.path.split("?")[0] != "/v1/models":
                return outer._error(self, 404, "not_found_error", "no route", rid)
            if not self._authorised():
                return outer._error(self, 401, *ERRORS[401], rid)
            outer._send(self, 200, {"data": [{"id": outer.model, "type": "model", "display_name": outer.model}],
                                    "has_more": False, "first_id": outer.model, "last_id": outer.model}, rid)

        def do_POST(self):
            raw = self.rfile.read(int(self.headers.get("content-length") or 0))
            rid, path = self._rid(), self.path.split("?")[0]
            if path not in ("/v1/messages", "/v1/messages/count_tokens", "/v1/chat/completions"):
                return outer._error(self, 404, "not_found_error", "no route", rid)
            if not self._authorised():
                return outer._error(self, 401, *ERRORS[401], rid)
            try:
                body = json.loads(raw)
                assert isinstance(body, dict)
            except Exception:
                return outer._error(self, 400, "invalid_request_error", "bad json", rid)
            with outer._lock:
                outer.seen[hashlib.sha256((path + FP._canon(body)).encode()).hexdigest()[:16]] += 1
                failure = outer._failures.pop(0) if outer._failures else None
            if failure:
                return outer._error(self, failure, *ERRORS[failure], rid)
            if path == "/v1/messages/count_tokens":
                return outer._send(self, 200, {"input_tokens": sum(s[1] for s in FP.segments(body))}, rid)
            if path == "/v1/chat/completions":
                return outer._chat(self, body, rid)
            outer._messages(self, body, len(raw), rid)

    return Strict
