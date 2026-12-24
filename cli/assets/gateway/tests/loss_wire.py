"""A stand-in provider and the gateway, each on a real loopback socket (spec 007 T043).

A mocked transport cannot show what a client sees: header pairs, packed bytes and the timing of a
stream only exist on the wire.
"""
from __future__ import annotations

import gzip
import json
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import uvicorn

ANSWER = json.dumps({"id": "msg_1", "type": "message", "role": "assistant", "model": "m",
                     "content": [{"type": "text", "text": "hello " * 50}],
                     "usage": {"input_tokens": 3, "output_tokens": 4}}).encode()
FIRST, LAST = b"event: ping\ndata: {}\n\n", b"event: message_stop\ndata: {}\n\n"
STREAM_GAP_S = 1.0


class StandIn:
    def __init__(self):
        self.mode = "plain"                 # plain | packed | stream
        self.seen: list[dict] = []
        stand = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _serve(self):
                raw = self.rfile.read(int(self.headers.get("content-length") or 0))
                stand.seen.append({"method": self.command, "path": self.path, "body": raw,
                                   "headers": [(k.lower(), v) for k, v in self.headers.items()]})
                if self.path.startswith("/v1/models") and self.command == "GET":
                    return self._send(b'{"data": []}')
                if stand.mode == "stream":
                    self.send_response(200)
                    self.send_header("content-type", "text/event-stream")
                    self.send_header("connection", "close")
                    self.end_headers()
                    self.wfile.write(FIRST)
                    self.wfile.flush()
                    time.sleep(STREAM_GAP_S)
                    self.wfile.write(LAST)
                    return None
                if stand.mode == "packed":
                    return self._send(gzip.compress(ANSWER), {"content-encoding": "gzip"})
                return self._send(ANSWER)

            def _send(self, data, extra=None):
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(data)))
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(data)

            do_GET = do_POST = do_HEAD = _serve

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def posts(self) -> list[dict]:
        return [r for r in self.seen if r["method"] == "POST"]


@contextmanager
def wired(monkeypatch):
    """(gateway_url, stand_in): the real app, pointed at a stand-in for every upstream."""
    import app as app_module

    stand = StandIn()
    monkeypatch.setattr(app_module, "UPSTREAM", stand.url)
    monkeypatch.setattr(app_module, "ANTHROPIC_MSG_URL", f"{stand.url}/v1/messages")
    monkeypatch.setattr(app_module, "OPENAI_UPSTREAM", stand.url)
    monkeypatch.setattr(app_module, "OPENAI_CHAT_URL", f"{stand.url}/v1/chat/completions")
    monkeypatch.setitem(app_module.PROVIDER_UPSTREAMS, "openrouter", f"{stand.url}/or")
    monkeypatch.setattr(app_module, "_client", httpx.AsyncClient(timeout=10.0, trust_env=False))
    app_module._MODEL_AVAILABILITY.clear()

    server = uvicorn.Server(uvicorn.Config(app_module.app, host="127.0.0.1", port=0,
                                           lifespan="off", log_level="critical"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not server.started:
        assert time.time() < deadline and thread.is_alive(), "gateway did not start"
        time.sleep(0.02)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}", stand
    finally:
        server.should_exit = True
        thread.join(5)
        stand.server.shutdown()
        stand.server.server_close()
