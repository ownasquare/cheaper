"""The scripted Messages driver: a stdlib http.client loop of fixed request bodies (never the real Claude Code binary).

`run_conversation` replays a fixture: the system prompt starts with the run nonce (cold cache) and the first user message with a task marker,
tool-use turns are driven from the fixture's deterministic tool simulator, and every call's provider-reported usage is
read from the response `usage` block (non-stream JSON or SSE), whatever the arm. `send` is injectable so the same loop
runs offline (the positive-control replay) and over HTTP. It reads no credential: the key is a header value the runner
passes in, and it is never stored.
"""
from __future__ import annotations

import json
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import baseline_fences as F  # noqa: E402
import baseline_fixtures as X  # noqa: E402

KEYS = ("in", "out", "cache_read", "cache_c5", "cache_c1")


def zero_tokens() -> dict:
    return {k: 0 for k in KEYS}


def tokens_from_usage(u: dict) -> dict:
    u = u or {}
    cc = u.get("cache_creation") or {}
    c5 = cc.get("ephemeral_5m_input_tokens")
    c1 = cc.get("ephemeral_1h_input_tokens")
    if c5 is None and c1 is None:
        c5, c1 = u.get("cache_creation_input_tokens") or 0, 0
    return {"in": int(u.get("input_tokens") or 0), "out": int(u.get("output_tokens") or 0),
            "cache_read": int(u.get("cache_read_input_tokens") or 0), "cache_c5": int(c5 or 0), "cache_c1": int(c1 or 0)}


@dataclass
class CallResult:
    status: int = 200
    request_id: str = ""
    content: list = field(default_factory=list)
    stop_reason: str = ""
    tokens: dict = field(default_factory=zero_tokens)
    served_model: str = ""
    t_first_ms: float = 0.0
    t_total_ms: float = 0.0
    router_model: str = ""
    router_original: str = ""
    ts: float = 0.0
    usage_present: bool = True


@dataclass
class RunResult:
    calls: list
    n_turns: int
    stop_reason: str
    state: dict
    grader_exit: int

    @property
    def success(self) -> bool:
        return self.grader_exit == 0


def build_body(fx, messages, model, max_tokens, stream, nonce="") -> dict:
    # The nonce opens the SYSTEM prompt, before any system text: the provider caches in the order tools, system, messages, so a nonce in
    # the first user message would leave the tools and the system head shared (warm) across runs and arms.
    system = ("[run:%s]\n" % nonce if nonce else "") + fx.system
    body = {"model": model, "max_tokens": max_tokens, "thinking": {"type": "disabled"}, "system": system, "messages": messages}
    if fx.tools:
        body["tools"] = fx.tools
    if stream:
        body["stream"] = True
    return body


def first_message(fx, nonce: str):
    """The task marker opens the first user message. The cold-cache nonce is NOT here: the provider caches in the order tools, system,
    messages, so only a nonce at the start of the SYSTEM prompt makes everything after it cold (see build_body).
    A fixture with `user_blocks` sends separate text blocks (a JSON table must stand alone in its block)."""
    head = "[task:%s]\n" % fx.task_id
    if fx.user_blocks:
        return [{"type": "text", "text": head + fx.user_blocks[0]}] + [{"type": "text", "text": b} for b in fx.user_blocks[1:]]
    return head + fx.first_user


def run_conversation(fx, send, *, nonce: str, model: str, max_tokens: int = 512, stream: bool = False, max_turns: int = 6,
                     on_call=None, calls=None) -> RunResult:
    messages = [{"role": "user", "content": first_message(fx, nonce)}]
    calls = [] if calls is None else calls            # the caller's list: an abort raised by `on_call` still leaves the calls made
    state, queue, stop = X.new_state(fx), list(fx.questions), "max_turns"
    turns = 0
    while turns < min(max_turns, fx.max_turns):
        res = send(build_body(fx, messages, model, max_tokens, stream, nonce))
        res.ts = res.ts or time.time()
        calls.append(res)
        turns += 1
        if on_call:
            on_call(res)
        if res.status != 200:
            stop = "error"
            break
        messages.append({"role": "assistant", "content": res.content})
        uses = [b for b in res.content if b.get("type") == "tool_use"]
        if res.stop_reason == "tool_use" and uses:
            out = []
            for tu in uses:
                text, err = X.simulate_tool(fx, state, tu.get("name"), tu.get("input"))
                state["tool_errors"] += 1 if err else 0
                out.append({"type": "tool_result", "tool_use_id": tu.get("id"), "content": text, **({"is_error": True} if err else {})})
            messages.append({"role": "user", "content": out})
            continue
        state["texts"].append("\n".join(b.get("text", "") for b in res.content if b.get("type") == "text"))
        if queue:
            messages.append({"role": "user", "content": queue.pop(0)})
            continue
        stop = res.stop_reason or "end_turn"
        break
    exit_code = X.grade(fx, state) if stop not in ("error", "max_turns") else 1
    return RunResult(calls, turns, stop, state, exit_code)


def parse_sse(raw: bytes):
    """(content blocks, stop_reason, usage dict, served model) from an SSE body."""
    blocks, partial, usage, stop, model = {}, {}, {}, "", ""
    for chunk in raw.decode("utf-8", "replace").split("\n\n"):
        data = next((ln[5:].strip() for ln in chunk.splitlines() if ln.startswith("data:")), None)
        if not data:
            continue
        ev = json.loads(data)
        t = ev.get("type")
        if t == "message_start":
            usage.update(ev["message"].get("usage") or {})
            model = ev["message"].get("model", "")
        elif t == "content_block_start":
            blocks[ev["index"]] = dict(ev["content_block"])
        elif t == "content_block_delta":
            d, i = ev["delta"], ev["index"]
            if d.get("type") == "text_delta":
                blocks[i]["text"] = blocks[i].get("text", "") + d.get("text", "")
            elif d.get("type") == "input_json_delta":
                partial[i] = partial.get(i, "") + d.get("partial_json", "")
        elif t == "message_delta":
            stop = (ev.get("delta") or {}).get("stop_reason") or stop
            usage.update(ev.get("usage") or {})
    for i, s in partial.items():
        blocks[i]["input"] = json.loads(s) if s else {}
    return [blocks[i] for i in sorted(blocks)], stop, usage, model


class HttpSender:
    def __init__(self, base_url: str, headers: dict, allow_remote: bool = False, timeout: float = 120.0):
        self.base_url, self.headers, self.allow_remote, self.timeout = base_url.rstrip("/"), dict(headers), allow_remote, timeout
        self.path = urlsplit(self.base_url).path.rstrip("/") + "/v1/messages"

    def __call__(self, body: dict) -> CallResult:
        data = json.dumps(body).encode()
        t0 = time.perf_counter()
        conn = F.connection_for(self.base_url, self.allow_remote, self.timeout)
        try:
            conn.request("POST", self.path, body=data, headers={**self.headers, "content-type": "application/json"})
            resp = conn.getresponse()
            first = resp.read(1)
            t_first = (time.perf_counter() - t0) * 1000.0
            raw = first + resp.read()
            t_total = (time.perf_counter() - t0) * 1000.0
            status, hdr = resp.status, resp.getheader
            rid = hdr("request-id") or hdr("anthropic-request-id") or hdr("x-request-id") or ""
            ctype, rm, ro = hdr("content-type") or "", hdr("x-router-model") or "", hdr("x-router-original-model") or ""
        finally:
            conn.close()
        out = CallResult(status=status, request_id=rid, t_first_ms=t_first, t_total_ms=t_total, router_model=rm, router_original=ro, ts=time.time())
        if status != 200:
            return out
        if "event-stream" in ctype:
            out.content, out.stop_reason, usage, out.served_model = parse_sse(raw)
        else:
            msg = json.loads(raw)
            out.content, out.stop_reason, usage, out.served_model = msg.get("content") or [], msg.get("stop_reason") or "", msg.get("usage") or {}, msg.get("model") or ""
        out.tokens = tokens_from_usage(usage)
        out.usage_present = bool(usage)
        return out
