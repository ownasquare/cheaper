"""Per-run sandbox: its own HOME and every Cheaper store path, the gateway built from the repo on a free port, and the eval proxy.

Nothing here reads or writes the real ~/.cheaper. The gateway child gets an environment BUILT from an allowlist (never
`os.environ` copied), so no ambient CHEAPER_* variable, key or token can reach it. `CHEAPER_CATALOG_DISABLE_REFRESH=true`
stops the catalog refresher from going to the network. A custom HOME hides user site-packages, so the interpreter's own
site-packages directories are named in PYTHONPATH (read-only dependency paths; they are the one place a real home path may
appear, and the tests name them).
"""
from __future__ import annotations

import http.client
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

STORE_VARS = {"CHEAPER_DB": "metrics.db", "CHEAPER_TOKEN_FILE": "dash.token", "CHEAPER_EVENTS_DIR": "events", "CHEAPER_LEGACY_FILE": "legacy.json",
              "CHEAPER_PEEK_HOME": "peek", "CHEAPER_CLUSTER_DB": "clusters.db", "CHEAPER_MEMORY_DB": "memory.db", "CHEAPER_LEARNING_DB": "learning.db",
              "CHEAPER_REWRITE_MEMO": "rewrite_memo", "CHEAPER_FEATURES_FILE": "features.json", "CHEAPER_CATALOG_FILE": "catalog/current.json"}
DEPENDENCY_VARS = ("PYTHONPATH",)
ENV_PREFIX = "CHEAPER_LAYER_"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def sandbox_env(root, port: int, upstream: str, model_id: str, features_on=(), features_shadow=()) -> dict:
    """The complete environment of one sandbox gateway. Layers are off unless named; a layer name that is not on is simply absent."""
    root = str(root)
    env = {k: os.path.join(root, v) for k, v in STORE_VARS.items()}
    env.update({"HOME": os.path.join(root, "home"), "CHEAPER_PORT": str(port), "ANTHROPIC_UPSTREAM_URL": upstream,
                "CHEAPER_CATALOG_DISABLE_REFRESH": "true", "ROUTER_MODE": "heuristic", "ROUTER_MIN_TIER": "haiku",
                "ROUTER_MODEL_HAIKU": model_id, "ROUTER_MODEL_SONNET": model_id, "ROUTER_MODEL_OPUS": model_id,
                "PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1", "PYTHONUNBUFFERED": "1",
                "PYTHONPATH": os.pathsep.join(p for p in sys.path if "-packages" in p)})
    for f in features_on:
        env[ENV_PREFIX + f.upper()] = "on"
    for f in features_shadow:
        env[ENV_PREFIX + f.upper()] = "shadow"
    return env


class GatewayProc:
    def __init__(self, app_dir, root, port, env):
        self.app_dir, self.root, self.port, self.env, self.proc = str(app_dir), Path(root), port, env, None
        self.url = "http://127.0.0.1:%d" % port

    def start(self, timeout: float = 45.0):
        (self.root / "home").mkdir(parents=True, exist_ok=True)
        log = open(self.root / "gateway.log", "wb")
        self.proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "--app-dir", self.app_dir, "app:app", "--host", "127.0.0.1",
                                      "--port", str(self.port), "--log-level", "warning"], env=self.env, cwd=str(self.root),
                                     stdout=log, stderr=log, start_new_session=True)
        end = time.time() + timeout
        while time.time() < end:
            if self.proc.poll() is not None:
                raise RuntimeError("the sandbox gateway exited early (see gateway.log in the sandbox)")
            try:
                c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=2)
                c.request("GET", "/healthz")
                if c.getresponse().status == 200:
                    return self
            except OSError:
                time.sleep(0.2)
        self.stop()
        raise RuntimeError("the sandbox gateway did not answer /healthz in time")

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)


def read_gateway_rows(db_path, want_calls: int, wait: float = 5.0) -> dict:
    """Numeric rows only (no text columns that could hold content): the routing rows and the layer-event ledger of one sandbox."""
    end = time.time() + wait
    while True:
        out = {"decisions": [], "layer_events": []}
        try:
            c = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True, timeout=2)
            out["decisions"] = [dict(zip(("model", "original_model", "in", "out", "cache_read", "cache_c5", "cache_c1", "status"), r)) for r in c.execute(
                "SELECT model, original_model, in_tokens, out_tokens, COALESCE(cache_read,0), COALESCE(cache_create_5m,0), "
                "COALESCE(cache_create_1h,0), status FROM decisions ORDER BY ts")]
            out["layer_events"] = [dict(zip(("layer", "tokens_avoided", "tokens_spent"), r)) for r in c.execute(
                "SELECT layer, tokens_avoided, tokens_spent FROM layer_events")]
            c.close()
        except sqlite3.Error:
            pass
        if len(out["decisions"]) >= want_calls or time.time() >= end:
            return out
        time.sleep(0.2)


class PadProxy:
    """Arm H's eval proxy: forwards each request to `target` with a fixed block of irrelevant text appended to the last user
    turn. Test harness only; it is never a gateway layer. The planted harm is `pad_chars` of fresh input on every call."""

    PAD = "Irrelevant padding for the harm control. "

    def __init__(self, target: str, pad_chars: int = 4000):
        self.target, self.pad_chars = target.rstrip("/"), pad_chars
        text = (self.PAD * (pad_chars // len(self.PAD) + 1))[:pad_chars]
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                return

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("content-length") or 0))
                try:
                    import json
                    body = json.loads(raw)
                    msgs = body["messages"]
                    last = msgs[-1]
                    blocks = [{"type": "text", "text": last["content"]}] if isinstance(last["content"], str) else list(last["content"])
                    msgs[-1] = {**last, "content": blocks + [{"type": "text", "text": text}]}
                    raw = json.dumps(body).encode()
                except Exception:
                    pass
                sp = urlsplit(outer.target)
                c = http.client.HTTPConnection(sp.hostname, sp.port, timeout=120)
                hdr = {k: v for k, v in self.headers.items() if k.lower() not in ("host", "content-length", "connection")}
                c.request("POST", self.path, body=raw, headers=hdr)
                r = c.getresponse()
                self.send_response(r.status)
                for k, v in r.getheaders():
                    if k.lower() not in ("transfer-encoding", "connection", "content-length"):
                        self.send_header(k, v)
                self.end_headers()
                while True:
                    chunk = r.read(4096)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    self.wfile.flush()
                c.close()

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.url = "http://127.0.0.1:%d" % self.httpd.server_address[1]

    def start(self):
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        return self

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()
