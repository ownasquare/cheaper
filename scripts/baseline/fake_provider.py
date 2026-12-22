#!/usr/bin/env python3
"""A local Anthropic-Messages-compatible FAKE upstream for the baseline harness (stdlib only).

It binds 127.0.0.1 and never opens an outbound socket. It exists so the whole baseline runner, the
sandbox gateway and the analysis can be self-tested with zero spend (docs/attribution/baseline-protocol.md).

What it serves
  POST /v1/messages          non-stream JSON and SSE; `request-id` response header; a `usage` block with the
                             cache split (input, output, cache_read_input_tokens, cache_creation 5m and 1h)
  GET  /v1/models            one model, so the gateway's account-model discovery finds the catalog id
A SIMULATED prompt cache: the request is cut into segments (tools, system blocks, message blocks); a
`cache_control` marker makes a breakpoint; a breakpoint prefix whose chained hash was written before, and
that is at least `min_cache_tokens` long, is READ; the tokens past the longest hit up to the last breakpoint
are WRITTEN (5m, or 1h when the marker asks for it). TTL is not simulated (documented, not hidden).
Tokens are `ceil(len(json) / 4)`: deterministic and labelled fake. Answers come from `responder(ctx)`;
`fixtures.FixtureResponder` makes them pass or fail on demand per task. `latency_ms` plants a fixed delay.
Its log is content-free JSONL: ids, sizes, token numbers and an 8-hex digest of the key header (so a test can prove one key per arm); never a header value, a key or a prompt.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

TASK_RE = re.compile(r"\[task:([A-Za-z0-9_.-]+)\]")
NONCE_RE = re.compile(r"\[run:[0-9a-f]{16}\]")


def tok(text: str) -> int:
    return max(1, -(-len(text) // 4))


def _canon(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"))


def segments(body: dict) -> list:
    """[(canonical json without cache_control, tokens, ttl or None, is_breakpoint)] in prefix order."""
    out = []

    def add(block):
        cc = block.get("cache_control") if isinstance(block, dict) else None
        plain = {k: v for k, v in block.items() if k != "cache_control"} if isinstance(block, dict) else block
        text = _canon(plain)
        out.append((text, tok(text), (cc or {}).get("ttl") if cc else None, bool(cc)))

    for t in body.get("tools") or []:
        add(t)
    sysv = body.get("system")
    for b in ([{"type": "text", "text": sysv}] if isinstance(sysv, str) else (sysv or [])):
        add(b)
    for m in body.get("messages") or []:
        c = m.get("content")
        for b in ([{"type": "text", "text": c}] if isinstance(c, str) else (c or [])):
            add({"role": m.get("role"), **(b if isinstance(b, dict) else {"v": b})})
    return out


class FakeProvider:
    def __init__(self, model="claude-haiku-5-5", responder=None, latency_ms=0.0, stream_chunk_ms=0.0,
                 min_cache_tokens=1024, log_path=None, host="127.0.0.1", omit_usage=False):
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise ValueError("the fake provider binds loopback only")
        self.model, self.latency_ms, self.stream_chunk_ms = model, latency_ms, stream_chunk_ms
        self.min_cache_tokens, self.log_path, self.omit_usage = min_cache_tokens, log_path, omit_usage
        self.responder = responder or (lambda ctx: {"content": [{"type": "text", "text": "OK"}], "stop_reason": "end_turn"})
        self.cache: set = set()
        self.calls: list = []
        self._n = 0
        self._lock = threading.Lock()
        outer = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                return

            def do_GET(self):
                if self.path.split("?")[0] == "/v1/models":
                    return outer._json(self, 200, {"data": [{"id": outer.model, "type": "model", "display_name": outer.model}],
                                                   "has_more": False, "first_id": outer.model, "last_id": outer.model}, "req_fake_models")
                outer._json(self, 404, {"type": "error", "error": {"type": "not_found_error", "message": "no route"}}, "req_fake_404")

            def do_POST(self):
                n = int(self.headers.get("content-length") or 0)
                raw = self.rfile.read(n) if n else b""
                if self.path.split("?")[0] != "/v1/messages":
                    return outer._json(self, 404, {"type": "error", "error": {"type": "not_found_error", "message": "no route"}}, "req_fake_404")
                try:
                    body = json.loads(raw)
                except Exception:
                    return outer._json(self, 400, {"type": "error", "error": {"type": "invalid_request_error", "message": "bad json"}}, "req_fake_400")
                outer._messages(self, body, len(raw))

        self.httpd = ThreadingHTTPServer((host, 0), H)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    __enter__ = start

    def __exit__(self, *a):
        self.stop()

    def _json(self, h, status, obj, rid):
        data = json.dumps(obj).encode()
        h.send_response(status)
        h.send_header("content-type", "application/json")
        h.send_header("content-length", str(len(data)))
        h.send_header("request-id", rid)
        h.end_headers()
        h.wfile.write(data)

    def cache_split(self, body: dict) -> dict:
        """The simulated prompt cache for one request; registers the written breakpoints."""
        segs = segments(body)
        total = sum(s[1] for s in segs)
        keys, run = [], 0
        h = hashlib.sha256()
        for text, t, ttl, bp in segs:
            h.update(text.encode())
            run += t
            keys.append((h.hexdigest(), run, ttl, bp))
        bps = [i for i, k in enumerate(keys) if k[3]]
        read = write5 = write1 = 0
        with self._lock:
            hit_at = -1
            for b in reversed(bps):
                for i in range(b, max(-1, b - 21), -1):         # the provider looks back up to 20 blocks
                    if keys[i][1] >= self.min_cache_tokens and keys[i][0] in self.cache:
                        hit_at = max(hit_at, i)
                        break
                if hit_at >= 0:
                    break
            if hit_at >= 0:
                read = keys[hit_at][1]
            if bps and keys[bps[-1]][1] >= self.min_cache_tokens:
                wrote = keys[bps[-1]][1] - read
                if wrote > 0:
                    if keys[bps[-1]][2] == "1h":
                        write1 = wrote
                    else:
                        write5 = wrote
            for b in bps:
                if keys[b][1] >= self.min_cache_tokens:
                    self.cache.add(keys[b][0])
        return {"total": total, "input": total - read - write5 - write1, "cache_read": read, "c5": write5, "c1": write1}

    def _usage(self, split: dict, out_tokens: int) -> dict:
        return {"input_tokens": split["input"], "output_tokens": out_tokens,
                "cache_creation_input_tokens": split["c5"] + split["c1"], "cache_read_input_tokens": split["cache_read"],
                "cache_creation": {"ephemeral_5m_input_tokens": split["c5"], "ephemeral_1h_input_tokens": split["c1"]}}

    def _messages(self, h, body: dict, nbytes: int) -> None:
        with self._lock:
            self._n += 1
            rid = f"req_fake_{self._n:06d}"
        first = next((m for m in body.get("messages") or [] if m.get("role") == "user"), {})
        c = first.get("content")
        text0 = c if isinstance(c, str) else " ".join(b.get("text", "") for b in c or [] if isinstance(b, dict))
        m = TASK_RE.search(text0 or "")
        turn = sum(1 for x in body.get("messages") or [] if x.get("role") == "assistant")
        ctx = SimpleNamespace(body=body, task_id=m.group(1) if m else "", turn=turn, model=body.get("model") or self.model)
        reply = self.responder(ctx)
        split = self.cache_split(body)
        out = max(1, sum(tok(_canon(b)) for b in reply["content"]) // 2)
        usage = self._usage(split, out)
        if self.latency_ms:
            time.sleep(self.latency_ms / 1000.0)
        msg = {"id": "msg_fake_" + rid[-6:], "type": "message", "role": "assistant", "model": ctx.model,
               "content": reply["content"], "stop_reason": reply["stop_reason"], "stop_sequence": None, "usage": usage}
        if self.omit_usage:                                  # a test seam: a provider answer with no usage block (the meter must fail closed)
            del msg["usage"]
        streamed = bool(body.get("stream"))
        row = {"ts": round(time.time(), 3), "request_id": rid, "model": ctx.model, "n_msgs": len(body.get("messages") or []),
               "req_bytes": nbytes, "stream": streamed, "turn": turn, "task": hashlib.sha256(ctx.task_id.encode()).hexdigest()[:8],
               "key_id": hashlib.sha256((h.headers.get("x-api-key") or "").encode()).hexdigest()[:8],
               "body_sha": hashlib.sha256(NONCE_RE.sub("[run:X]", _canon(body)).encode()).hexdigest()[:16],
               "in": split["input"], "out": out, "cache_read": split["cache_read"], "c5": split["c5"], "c1": split["c1"]}
        self.calls.append(row)
        if self.log_path:
            with self._lock, open(self.log_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, sort_keys=True) + "\n")
        if not streamed:
            return self._json(h, 200, msg, rid)
        h.send_response(200)
        h.send_header("content-type", "text/event-stream")
        h.send_header("request-id", rid)
        h.send_header("connection", "close")
        h.end_headers()
        h.close_connection = True
        ev = [("message_start", {"type": "message_start", "message": {**msg, "content": [], "stop_reason": None,
                                                                    "usage": {**usage, "output_tokens": 1}}})]
        for i, b in enumerate(reply["content"]):
            if b["type"] == "text":
                ev += [("content_block_start", {"type": "content_block_start", "index": i, "content_block": {"type": "text", "text": ""}}),
                       ("content_block_delta", {"type": "content_block_delta", "index": i, "delta": {"type": "text_delta", "text": b["text"]}})]
            else:
                ev += [("content_block_start", {"type": "content_block_start", "index": i, "content_block": {**b, "input": {}}}),
                       ("content_block_delta", {"type": "content_block_delta", "index": i,
                                                "delta": {"type": "input_json_delta", "partial_json": json.dumps(b.get("input") or {})}})]
            ev.append(("content_block_stop", {"type": "content_block_stop", "index": i}))
        ev += [("message_delta", {"type": "message_delta", "delta": {"stop_reason": reply["stop_reason"], "stop_sequence": None},
                                  "usage": {"output_tokens": out}}), ("message_stop", {"type": "message_stop"})]
        for name, data in ev:
            h.wfile.write(f"event: {name}\ndata: {json.dumps(data)}\n\n".encode())
            h.wfile.flush()
            if self.stream_chunk_ms:
                time.sleep(self.stream_chunk_ms / 1000.0)
