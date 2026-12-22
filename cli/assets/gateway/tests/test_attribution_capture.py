"""Per-feature evidence capture: the middleware, the context hooks and the `call_attr` row (design section 6).

T1-CTX is the first thing this file proves: the context the middleware binds is visible to `Metrics.record` and to
the layer sink for a buffered call, a streamed call and a late callback from a finalised stream. If that ever
failed, the capture would need a handler edit, which board rule 1 forbids. Every test runs the REAL app and the
REAL ledger on the suite's scratch database; only the upstream is faked.
"""
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import httpx  # noqa: E402
import pytest  # noqa: E402

import attribution  # noqa: E402
import attribution_codec as codec  # noqa: E402

STREAM = [
    b'event: message_start\ndata: {"type":"message_start","message":{"id":"msg_s1","usage":{"input_tokens":7,'
    b'"cache_read_input_tokens":100}}}\n\n',
    b'event: message_delta\ndata: {"type":"message_delta","delta":{},"usage":{"output_tokens":21}}\n\n',
    b'event: message_stop\ndata: {"type":"message_stop"}\n\n',
]
HDR = {"x-api-key": "t", "anthropic-version": "2023-06-01"}
BODY = {"model": "claude-opus-4-6", "max_tokens": 8, "messages": [{"role": "user", "content": "What's 2+2?"}]}


def _sse(chunks):
    async def agen():
        for c in chunks:
            yield c
    return agen()


@pytest.fixture()
def gw(monkeypatch):
    """The real app on its scratch ledger, the writer rebound to it, and a fake upstream the test chooses."""
    import app as app_module
    from fastapi.testclient import TestClient
    attribution.bind(app_module.METRICS)
    with sqlite3.connect(app_module.METRICS.db_path) as c:
        c.execute("DELETE FROM call_attr")

    def make(handler):
        monkeypatch.setattr(app_module, "_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        return TestClient(app_module.app)

    class G:
        pass
    g = G()
    g.make, g.app, g.db = make, app_module, app_module.METRICS.db_path
    return g


def rows(gw, sql="SELECT * FROM call_attr ORDER BY ts"):
    attribution.get_writer().flush(force=True)
    with sqlite3.connect(gw.db) as c:
        c.row_factory = sqlite3.Row
        return [dict(r) for r in c.execute(sql).fetchall()]


def _ok(rid="req_cap_1"):
    """One fixed provider request id per client. A test that needs two DISTINCT call rows builds a second client with
    another id: a real provider id is unique per response and the call record is idempotent on it, so a reused id
    would (rightly) make the second call's row a no-op."""
    def handler(request):
        return httpx.Response(200, headers={"anthropic-request-id": rid}, json={
            "id": "msg_1", "type": "message", "role": "assistant", "content": [], "model": "claude-haiku-4-5",
            "usage": {"input_tokens": 12, "output_tokens": 313, "cache_read_input_tokens": 45702}})
    return handler


# ---- T1-CTX ---------------------------------------------------------------------------------------------------
def test_buffered_call_writes_one_row_with_the_decision_and_timing(gw):
    c = gw.make(_ok("req_buf_1"))
    assert c.post("/v1/messages", headers=HDR, json=BODY).status_code == 200
    r = rows(gw)
    assert len(r) == 1, "one proxied call must be exactly one call_attr row"
    r = r[0]
    assert r["api"] == "anthropic" and r["status"] == 200 and r["stream"] == 0
    assert r["request_id"] == "req_buf_1"
    assert (r["in_tok"], r["out_tok"], r["cache_read"]) == (12, 313, 45702)
    assert r["usage_source"] == "body"
    assert r["model_req"] == "claude-opus-4-6" and r["model_srv"]
    assert r["t_headers_ms"] is not None and r["t_total_ms"] is not None and r["t_total_ms"] >= r["t_headers_ms"]
    assert len(r["gw_req"]) == 16 and r["v"] == codec.CODEC_V


def test_streamed_call_sees_the_context_in_the_stream_callback(gw):
    def handler(request):
        return httpx.Response(200, headers={"anthropic-request-id": "req_str_1", "content-type": "text/event-stream"},
                              content=_sse(STREAM))
    c = gw.make(handler)
    r = c.post("/v1/messages", headers=HDR, json={**BODY, "stream": True})
    assert r.content == b"".join(STREAM), "the proxied bytes must not change"
    row = rows(gw)[0]
    assert row["stream"] == 1 and row["request_id"] == "req_str_1"
    assert (row["in_tok"], row["out_tok"], row["cache_read"]) == (7, 21, 100), \
        "Metrics.record ran inside the stream and must have reached this call's context"
    assert row["t_first_ms"] is not None and row["t_total_ms"] >= row["t_first_ms"]


def test_a_late_callback_in_a_foreign_context_never_lands_on_another_call():
    """A finalised stream can run its callback in whatever context triggered the finaliser."""
    import contextvars
    a, b = attribution.CallCtx("anthropic"), attribution.CallCtx("anthropic")
    a.request_id, a.decided = "req_A", True
    b.request_id = "req_B"
    attribution._register_rid(a, "req_A")
    attribution._register_rid(b, "req_B")

    def late():
        attribution.note_decision(model="m", original_model="m", in_tokens=1, out_tokens=2, cache_read=0,
                                  cache_create_5m=0, cache_create_1h=0, status=200, usage_source="body",
                                  request_id="req_B")
    contextvars.copy_context().run(lambda: (attribution._CTX.set(a), late()))
    assert (b.in_tok, b.out_tok) == (1, 2), "the request id finds the right call"
    assert a.in_tok is None, "and the call whose context happened to be current is untouched"
    c = attribution.CallCtx("anthropic")
    c.request_id = "req_C"
    n = attribution.STATS["ctx_refused"]
    contextvars.copy_context().run(lambda: (attribution._CTX.set(c), attribution.note_decision(
        model="m", original_model="m", in_tokens=9, out_tokens=9, cache_read=0, cache_create_5m=0,
        cache_create_1h=0, status=200, usage_source="body", request_id="req_OTHER")))
    assert c.in_tok is None and attribution.STATS["ctx_refused"] == n + 1, "a foreign request id is refused"


def test_context_survives_a_thread_hop(gw):
    import asyncio

    async def go():
        ctx = attribution.CallCtx("anthropic")
        tok = attribution._CTX.set(ctx)
        try:
            return ctx, await asyncio.to_thread(attribution.current)
        finally:
            attribution._CTX.reset(tok)
    ctx, seen = asyncio.run(go())
    assert seen is ctx


# ---- what is and is not a call -----------------------------------------------------------------------------------
def test_only_the_two_model_paths_are_funnelled(gw):
    c = gw.make(_ok())
    assert c.get("/healthz").status_code == 200
    assert rows(gw) == []


def test_a_bypass_call_is_counted_and_writes_no_row(gw):
    c = gw.make(_ok("req_byp"))
    c.post("/v1/messages", headers={**HDR, "x-router-bypass": "1"}, json=BODY)
    assert rows(gw) == []
    with sqlite3.connect(gw.db) as db:
        n = db.execute("SELECT COALESCE(SUM(bypass),0) FROM coverage_daily").fetchone()[0]
    assert n >= 1


def test_the_chat_is_a_salted_hash_and_the_raw_id_is_never_stored(gw):
    c = gw.make(_ok("req_chat"))
    raw = "sess-RAW-ID-1234567890"
    c.post("/v1/messages", headers={**HDR, "x-session-id": raw}, json=BODY)
    r = rows(gw)[0]
    assert r["chat_src"] == "x_session_id" and len(r["chat"]) == 12 and raw not in json.dumps(r)
    assert r["chat"] == attribution.chat_hash(raw), "stable per machine"
    c = gw.make(_ok("req_chat_2"))
    c.post("/v1/messages", headers=HDR, json=BODY)
    assert [x["chat"] for x in rows(gw)].count(None) == 1


def test_effort_is_read_from_the_body_with_a_closed_source_label(gw):
    c = gw.make(_ok("req_eff"))
    c.post("/v1/messages", headers=HDR, json={**BODY, "output_config": {"effort": "high"}})
    r = rows(gw)[0]
    assert (r["effort_raw"], r["effort_src"]) == ("high", "output_config.effort")
    assert r["effort"] == "none", "the router ignores output_config.effort, so the folded value Reports shows is none"
    assert attribution._effort_of({"thinking": {"type": "adaptive"}}) == ("adaptive", "thinking.adaptive")
    assert attribution._effort_of({"reasoning_effort": "SECRET WORDS"}) == ("other", "reasoning_effort")
    assert attribution._effort_of({}) == (None, "none")


def test_the_arm_label_is_sanitised(gw):
    c = gw.make(_ok("req_arm"))
    c.post("/v1/messages", headers={**HDR, "x-cheaper-arm": "A1 Gateway/neutral!!"}, json=BODY)
    assert rows(gw)[0]["arm"] == "a1gatewayneutral"


# ---- the layers column --------------------------------------------------------------------------------------------
def test_a_shadow_layer_appears_in_the_packed_string_with_its_mode(gw, monkeypatch):
    monkeypatch.setenv("CHEAPER_LAYER_BUDGET", "shadow")
    c = gw.make(_ok("req_lay"))
    c.post("/v1/messages", headers=HDR, json=BODY)
    r = rows(gw)[0]
    entries, truncated = codec.decode(r["layers"], r["nlayers"])
    assert not truncated and r["nlayers"] >= 1 and r["cfg"]
    mine = {e[0]: e for e in entries}
    assert "budget" in mine and mine["budget"][1] == "s", entries
    assert mine["budget"][2] in "AONSEM"
    with sqlite3.connect(gw.db) as db:
        log = db.execute("SELECT state FROM feature_state_log WHERE feature='budget' AND source='observed'").fetchall()
    assert log, "the first call with a feature non-off is an observed transition"


def test_all_layers_off_writes_an_empty_record_not_a_missing_one(gw, monkeypatch):
    for k in list(os.environ):
        if k.startswith("CHEAPER_LAYER_"):
            monkeypatch.delenv(k)
    c = gw.make(_ok("req_off"))
    c.post("/v1/messages", headers=HDR, json=BODY)
    r = rows(gw)[0]
    assert r["nlayers"] == 0 and not r["layers"] and r["cfg"] is None


# ---- fail-open --------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("target", ["_on_send", "_begin", "_finish"])
def test_a_capture_fault_never_reaches_the_proxied_response(gw, monkeypatch, target):
    c = gw.make(_ok("req_fault_" + target))
    control = c.post("/v1/messages", headers=HDR, json=BODY)
    monkeypatch.setattr(attribution, target, lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    before = attribution.STATS["capture_errors"]
    r = c.post("/v1/messages", headers=HDR, json=BODY)
    assert r.status_code == 200 and r.content == control.content
    assert attribution.STATS["capture_errors"] > before, "the fault is COUNTED, not hidden"


def test_the_switch_turns_every_hook_into_a_noop(gw, monkeypatch):
    monkeypatch.setenv("CHEAPER_ATTRIBUTION", "off")
    c = gw.make(_ok("req_sw"))
    assert c.post("/v1/messages", headers=HDR, json=BODY).status_code == 200
    assert rows(gw) == []
    assert c.get("/healthz").json()["attribution"] is False


def test_a_trim_edit_already_on_the_body_is_a_recorded_stand_down_for_the_cache_layers(gw, monkeypatch):
    """The stage skips hoist and delta when a context edit is on the body. That is a precondition, not a quiet
    feature: without the note it would read as silent (M) and, worse, as nothing to do."""
    monkeypatch.setenv("CHEAPER_LAYER_HOIST", "shadow")
    monkeypatch.setenv("CHEAPER_LAYER_DELTA", "on")
    c = gw.make(_ok("req_trim"))
    c.post("/v1/messages", headers=HDR, json={**BODY, "context_management": {"edits": []}})
    r = rows(gw)[0]
    entries = {e[0]: e for e in codec.decode(r["layers"], r["nlayers"])[0]}
    assert entries["hoist"][1:4] == ("s", "S", "trim_active")
    assert entries["delta"][1:4] == ("o", "S", "trim_active")
    c = gw.make(_ok("req_trim_2"))
    c.post("/v1/messages", headers=HDR, json=BODY)
    plain = {e[0]: e for e in codec.decode(rows(gw)[-1]["layers"], rows(gw)[-1]["nlayers"])[0]}
    assert plain["hoist"][3] != "trim_active", "without the edit the reason must not appear"


def test_the_requested_model_is_the_callers_not_the_rewritten_one(gw, monkeypatch):
    """messages() rewrites body["model"] to the router's pick BEFORE the layer stage, so a capture that read the body
    there would call the served model the requested one. Force a downshift (without touching decide) and check both."""
    import dataclasses
    real = gw.app.decide

    def downshift(body, cfg, **kw):
        return dataclasses.replace(real(body, cfg, **kw), model="claude-haiku-4-5", tier="haiku")
    monkeypatch.setattr(gw.app, "decide", downshift)
    c = gw.make(_ok("req_shift"))
    assert c.post("/v1/messages", headers=HDR, json={**BODY, "output_config": {"effort": "xhigh"}}).status_code == 200
    r = rows(gw)[0]
    assert (r["model_req"], r["model_srv"]) == ("claude-opus-4-6", "claude-haiku-4-5")
    with sqlite3.connect(gw.db) as db:
        dec = db.execute("SELECT original_model, model, requested_effort FROM decisions WHERE request_id='req_shift'").fetchone()
    assert dec[:2] == ("claude-opus-4-6", "claude-haiku-4-5"), "the same pair the ledger holds"
    assert (r["effort_raw"], r["effort"]) == ("xhigh", dec[2]), "raw is what was sent, folded is what Reports shows"


# ---- which features were on, and when: every switch change, from whoever made it -----------------------------------
def _log(gw):
    with sqlite3.connect(gw.db) as db:
        return db.execute("SELECT feature, state, prev, source, client FROM feature_state_log "
                          "WHERE source != 'observed' ORDER BY ts, rowid").fetchall()


def test_a_switch_change_through_the_put_route_is_logged_with_its_client(gw, auth_headers):
    with sqlite3.connect(gw.db) as db:
        db.execute("DELETE FROM feature_state_log")
    c = gw.make(_ok())
    h = {**auth_headers, "x-cheaper-admin": "1", "x-cheaper-client": "desktop"}
    assert c.put("/api/v1/features/hoist", headers=h, json={"state": "shadow"}).status_code == 200
    assert c.put("/api/v1/features/hoist", headers={**h, "x-cheaper-client": "<script>"}, json={"state": None}).status_code == 200
    log = _log(gw)
    assert log[0][:2] == ("hoist", "shadow") and log[0][3:] == ("api", "desktop")
    assert log[1][:2] == ("hoist", "env") and log[1][2] == "shadow" and log[1][4] is None, \
        "clearing returns to the environment; an unknown client label is dropped, never stored"


def test_a_profile_switch_through_the_store_is_logged_as_a_profile_not_as_observed(gw, tmp_path, monkeypatch):
    import features
    monkeypatch.setenv("CHEAPER_FEATURES_FILE", str(tmp_path / "f.json"))
    with sqlite3.connect(gw.db) as db:
        db.execute("DELETE FROM feature_state_log")
    ok, _ = features.set_state("delta", "on", source="profile")
    assert ok and _log(gw) == [("delta", "on", None, "profile", None)]


def test_a_faulty_listener_never_breaks_a_switch_change(tmp_path, monkeypatch):
    import features
    monkeypatch.setenv("CHEAPER_FEATURES_FILE", str(tmp_path / "g.json"))
    boom = lambda *a: 1 / 0   # noqa: E731
    features.add_listener(boom)
    try:
        assert features.set_state("hoist", "shadow") == (True, None)
        assert features.clear_state("hoist") == (True, None)
    finally:
        features._LISTENERS.remove(boom)


# ---- a catalog layer's own fault or breaker stand-down is that, not silence -------------------------------------
def _layer_run(monkeypatch, module, *, breaker=False):
    import types
    import layer_catalog
    import layer_timing
    mod = types.ModuleType(module["name"])
    mod.pre_forward = module["fn"]
    monkeypatch.setattr(layer_timing.TIMING, "allow", lambda n: not breaker)
    ctx = attribution.CallCtx("anthropic")
    ctx.modes = {"loop_unroll": "o", "cluster": "o"}
    tok = attribution._CTX.set(ctx)
    body = {"messages": []}
    try:
        out = layer_catalog.call_layer(mod, body)
    finally:
        attribution._CTX.reset(tok)
    assert out == (body, None), "the request goes on untouched, the same as the layer being off"
    return ctx


def test_a_catalog_layer_that_faulted_is_an_error_for_that_layer_only(monkeypatch):
    def boom(body, **kw):
        raise RuntimeError("layer bug")
    ctx = _layer_run(monkeypatch, {"name": "loop_unroll", "fn": boom})
    assert ctx.errors == {"loop_unroll"} and not ctx.events
    ctx = _layer_run(monkeypatch, {"name": "loop_unroll", "fn": lambda body, **kw: "not a tuple"})
    assert ctx.errors == {"loop_unroll"}, "a return the runner cannot use is a fault too"
    ctx = _layer_run(monkeypatch, {"name": "cluster_reuse", "fn": boom})
    assert ctx.errors == {"cluster"}, "the module name is mapped back to the layer id the record uses"


def test_a_layer_the_latency_breaker_switched_off_is_a_recorded_stand_down_not_silence(monkeypatch):
    import attribution_classes as ac
    ctx = _layer_run(monkeypatch, {"name": "loop_unroll", "fn": lambda body, **kw: (body, None)}, breaker=True)
    assert [e["action"] for e in ctx.events["loop_unroll"]] == ["skip:layer_breaker"] and not ctx.errors
    assert "cluster" not in ctx.events, "only the layer the breaker stopped"
    assert ac.skip_class("layer_breaker") == "error", "a breaker trip is the layer's own cost, never 'nothing to do'"
    ran = _layer_run(monkeypatch, {"name": "loop_unroll", "fn": lambda body, **kw: (body, None)})
    assert not ran.events and not ran.errors, "a healthy call leaves no trace (positive control)"
