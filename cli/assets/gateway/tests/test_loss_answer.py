"""Spec 007 T043 (A17): what comes back through the gateway, over real sockets."""
from __future__ import annotations

import json
import shutil
import subprocess
import time

import httpx
import pytest

from loss_wire import ANSWER, FIRST, LAST, STREAM_GAP_S, wired

HEADERS = {"x-api-key": "test", "anthropic-version": "2023-06-01", "content-type": "application/json"}
BODY = b'{"model":"claude-opus-4-6","max_tokens":16,"messages":[{"role":"user","content":"hi"}]}'
STREAM_BODY = BODY[:-1] + b',"stream":true}'
BYPASS = {"x-router-bypass": "1"}
PATHS = [("/v1/messages", {}), ("/v1/messages", BYPASS), ("/v1/chat/completions", {}),
         ("/v1/chat/completions", BYPASS), ("/v1/messages/count_tokens", {}),
         ("/openrouter/v1/chat/completions", {}), ("/openrouter/v1/embeddings", {})]


@pytest.mark.parametrize("path,extra", PATHS)
def test_a_packed_answer_is_readable_and_unchanged(monkeypatch, path, extra):
    with wired(monkeypatch) as (gw, stand):
        stand.mode = "packed"
        r = httpx.post(gw + path, content=BODY, headers={**HEADERS, **extra}, trust_env=False)
        assert r.status_code == 200
        assert r.content == ANSWER


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_a_packed_answer_is_readable_by_nodes_fetch(monkeypatch):
    script = ("const [u,...p]=process.argv.slice(1);(async()=>{for(const [path,h] of JSON.parse(p[0])){"
              "const r=await fetch(u+path,{method:'POST',headers:h,body:p[1]});"
              "process.stdout.write((await r.text())+'\\n')}})().catch(e=>{console.error(e);process.exit(1)})")
    cases = [[path, {**HEADERS, **extra}] for path, extra in PATHS]
    with wired(monkeypatch) as (gw, stand):
        stand.mode = "packed"
        done = subprocess.run(["node", "-e", script, "--", gw, json.dumps(cases), BODY.decode()],
                              capture_output=True, timeout=30)
    assert done.returncode == 0, done.stderr.decode()[:600]
    assert done.stdout.splitlines() == [ANSWER] * len(cases)


@pytest.mark.parametrize("path,extra", PATHS[:5] + [("/v1/responses", {})])
def test_a_stream_arrives_piece_by_piece(monkeypatch, path, extra):
    with wired(monkeypatch) as (gw, stand):
        stand.mode = "stream"
        started = time.monotonic()
        got, first_at = b"", None
        with httpx.stream("POST", gw + path, content=STREAM_BODY, headers={**HEADERS, **extra},
                          trust_env=False, timeout=10) as r:
            for chunk in r.iter_raw():
                first_at = first_at or time.monotonic() - started
                got += chunk
        assert got == FIRST + LAST
        assert first_at < STREAM_GAP_S * 0.8, f"first piece held back {first_at:.2f}s"


@pytest.mark.parametrize("path,extra", PATHS[:5])
def test_query_goes_on_without_our_token_and_a_header_sent_twice_arrives_twice(monkeypatch, path, extra):
    pairs = list({**HEADERS, **extra}.items()) + [("anthropic-beta", "one"), ("anthropic-beta", "two")]
    with wired(monkeypatch) as (gw, stand):
        httpx.post(gw + path + "?beta=true&a=1&token=secret&a=2", content=BODY, headers=pairs,
                   trust_env=False)
        sent = stand.posts()
    assert len(sent) == 1
    assert sent[0]["path"].split("?")[1] == "beta=true&a=1&a=2"
    assert [v for k, v in sent[0]["headers"] if k == "anthropic-beta"] == ["one", "two"]


def test_head_passes_and_a_dead_upstream_on_another_path_is_a_502(monkeypatch):
    import app as app_module

    with wired(monkeypatch) as (gw, stand):
        assert httpx.head(gw + "/api/hello", trust_env=False).status_code == 200
        assert [r["method"] for r in stand.seen] == ["HEAD"]
        monkeypatch.setattr(app_module, "UPSTREAM", "http://127.0.0.1:1")
        r = httpx.post(gw + "/v1/anything", content=BODY, headers=HEADERS, trust_env=False)
    assert r.status_code == 502
    assert r.headers["x-cheaper-upstream-error"] == "connect"
