"""The attribution tables, the three new `layer_events` columns, the writer and the privacy line (design 5, 6.3, 14)."""
import os
import sqlite3
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import attribution  # noqa: E402
import attribution_codec as codec  # noqa: E402
import attribution_schema as schema  # noqa: E402
import attribution_writer as aw  # noqa: E402
from metrics import Metrics  # noqa: E402

OLD_LAYER_DDL = """CREATE TABLE layer_events (
    ts REAL NOT NULL, layer TEXT NOT NULL, request_id TEXT, session TEXT, model TEXT,
    tokens_avoided INTEGER NOT NULL DEFAULT 0, tokens_spent INTEGER NOT NULL DEFAULT 0,
    dollars_avoided REAL, calls_avoided INTEGER NOT NULL DEFAULT 0, basis TEXT, detail TEXT, tzo INTEGER)"""


def _ctx(modes=None, events=None, rid=None, ts=None, end=0.0, **kw):
    c = attribution.CallCtx("anthropic")
    c.modes, c.events, c.request_id = dict(modes or {}), dict(events or {}), rid
    c.ts, c.end_ts = ts or time.time(), end
    c.tzo = 0
    for k, v in kw.items():
        setattr(c, k, v)
    return c


@pytest.fixture()
def mdb(tmp_path):
    m = Metrics(str(tmp_path / "m.db"))
    attribution.bind(m)
    return m


def q(m, sql, *a):
    with sqlite3.connect(m.db_path) as c:
        return c.execute(sql, a).fetchall()


# ---- schema --------------------------------------------------------------------------------------------------
def test_old_layer_rows_survive_the_migration_byte_for_byte(tmp_path):
    p = str(tmp_path / "old.db")
    with sqlite3.connect(p) as c:
        c.execute(OLD_LAYER_DDL)
        c.execute("INSERT INTO layer_events VALUES (1700000000.5,'hoist','req_old','s','claude-sonnet-4-5',"
                  "812,0,0.0021,0,'net_cache_estimate','{\"a\":1}',-300)")
    class P:                                   # q() only needs a db_path
        db_path = p
    before = q(P, "SELECT * FROM layer_events")
    assert len(before) == 1
    Metrics(p)
    after = q(P, "SELECT ts,layer,request_id,session,model,tokens_avoided,tokens_spent,"
                 "dollars_avoided,calls_avoided,basis,detail,tzo FROM layer_events")
    assert after == before
    assert q(P, "SELECT mode,token_class,gw_req FROM layer_events") == [(None, None, None)]


def test_ensure_is_idempotent_and_reports_the_columns(tmp_path):
    m = Metrics(str(tmp_path / "i.db"))
    with sqlite3.connect(m.db_path) as c:
        assert schema.ensure(c) == {"layer_columns": True, "error": None}
        assert schema.ensure(c) == {"layer_columns": True, "error": None}
        have = {r[1] for r in c.execute("PRAGMA table_info(call_attr)")}
    assert have == set(schema.CALL_ATTR_COLUMNS)


def test_no_attribution_table_holds_a_content_column(mdb):
    forbidden = ("user_agent", "ua", "session", "prompt", "text", "content", "path", "tool", "reason", "header")
    for t in ("call_attr", "feature_state_log", "cfg_dict", "coverage_daily"):
        cols = [r[1] for r in q(mdb, "PRAGMA table_info(%s)" % t)]
        assert cols and not [c for c in cols if c in forbidden], (t, cols)


# ---- the three layer_events columns ------------------------------------------------------------------------------
def test_a_booked_event_fills_mode_class_and_join_key_from_the_call_context(mdb):
    ctx = _ctx(modes={"delta": "o"}, rid="req_cols")
    attribution._register_rid(ctx, "req_cols")
    assert mdb.record_layer_event("delta", tokens_avoided=100, model="claude-sonnet-4-5", request_id="req_cols",
                                  token_class="in_tok", basis="net_cache_estimate")
    assert q(mdb, "SELECT mode,token_class,gw_req FROM layer_events") == [("on", "in_tok", ctx.gw_req)]
    assert ctx.booked == {"delta": "$"}


def test_without_a_call_context_the_columns_stay_null_and_the_row_is_unchanged(mdb):
    assert mdb.record_layer_event("delta", tokens_avoided=5, model="claude-sonnet-4-5", request_id="req_none",
                                  token_class="in_tok")
    assert q(mdb, "SELECT mode,gw_req,tokens_avoided FROM layer_events") == [(None, None, 5)]


def test_the_original_insert_is_the_fallback_when_the_columns_are_missing(mdb):
    mdb._attr_layer_cols = False
    assert mdb.record_layer_event("hoist", tokens_avoided=7, model="claude-sonnet-4-5", request_id="req_fb")
    assert q(mdb, "SELECT layer,tokens_avoided,mode FROM layer_events") == [("hoist", 7, None)]


def test_the_booked_flag_distinguishes_saving_loss_and_observation(mdb):
    ctx = _ctx(modes={"a": "o", "b": "o", "c": "s"}, rid="req_flags")
    attribution._register_rid(ctx, "req_flags")
    mdb.record_layer_event("a", tokens_avoided=10, request_id="req_flags")
    mdb.record_layer_event("b", tokens_spent=10, request_id="req_flags")
    mdb.record_layer_event("c", request_id="req_flags")
    assert ctx.booked == {"a": "$", "b": "-", "c": "="}


# ---- the writer ---------------------------------------------------------------------------------------------------
def test_a_row_is_held_until_late_bookings_can_land(mdb):
    w = aw.AttrWriter(mdb._conn, hold_s=2.0)
    w.submit(_ctx(modes={"x": "o"}, end=time.time()))
    assert w.flush() == 0, "inside the hold"
    assert w.flush(force=True) == 1
    assert q(mdb, "SELECT COUNT(*) FROM call_attr") == [(1,)]


def test_overflow_drops_the_oldest_and_counts_it(mdb):
    w = aw.AttrWriter(mdb._conn, hold_s=0, cap=3)
    before = aw.STATS["dropped"]
    ctxs = [_ctx(end=time.time()) for _ in range(5)]
    for c in ctxs:
        w.submit(c)
    assert aw.STATS["dropped"] == before + 2
    w.flush(force=True)
    kept = {r[0] for r in q(mdb, "SELECT gw_req FROM call_attr")}
    assert kept == {c.gw_req for c in ctxs[2:]}


def test_a_failed_write_keeps_the_rows_for_the_next_flush(mdb):
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise sqlite3.OperationalError("database is locked")
        return mdb._conn()
    w = aw.AttrWriter(flaky, hold_s=0)
    w.submit(_ctx(end=time.time()))
    assert w.flush(force=True) == 0 and q(mdb, "SELECT COUNT(*) FROM call_attr") == [(0,)]
    assert w.flush(force=True) == 1 and q(mdb, "SELECT COUNT(*) FROM call_attr") == [(1,)]


def test_a_feature_entering_or_leaving_the_list_is_an_observed_transition(mdb):
    w = aw.AttrWriter(mdb._conn, hold_s=0)
    t0 = time.time()
    for i, modes in enumerate(({"x": "o"}, {"x": "o", "y": "s"}, {})):
        w.submit(_ctx(modes=modes, ts=t0 + i, end=t0 + i))
    w.flush(force=True)
    log = q(mdb, "SELECT feature,state,prev,source FROM feature_state_log ORDER BY ts, feature")
    assert log == [("x", "on", None, "observed"), ("y", "shadow", None, "observed"),
                   ("x", "off", "on", "observed"), ("y", "off", "shadow", "observed")]
    assert len(q(mdb, "SELECT cfg FROM cfg_dict")) == 2


def test_an_over_cap_call_is_empty_truncated_and_counted(mdb):
    w = aw.AttrWriter(mdb._conn, hold_s=0)
    modes = {"layer_%03d_" % i + "x" * 28: "o" for i in range(300)}
    w.submit(_ctx(modes=modes, end=time.time()))
    w.flush(force=True)
    r = q(mdb, "SELECT layers, nlayers, cfg FROM call_attr")
    assert r[0][0] == "" and r[0][1] == 300
    assert codec.decode(r[0][0], r[0][1])[1] is True
    assert q(mdb, "SELECT truncated FROM coverage_daily")[0][0] >= 1
    assert q(mdb, "SELECT COUNT(*) FROM cfg_dict") == [(0,)], "a truncated call is not interned as a configuration"


def test_the_stored_layers_decode_back_to_what_the_layers_did(mdb):
    ev = {"action": "apply", "applied": True, "est": 455, "ov": 0.4}
    ctx = _ctx(modes={"comment_strip": "o", "delta": "s", "hoist": "o"},
               events={"comment_strip": [ev], "delta": [{"action": "skip:no_session", "applied": False}]})
    ctx.booked["comment_strip"] = "$"
    w = aw.AttrWriter(mdb._conn, hold_s=0)
    w.submit(ctx)
    w.flush(force=True)
    text, n = q(mdb, "SELECT layers,nlayers FROM call_attr")[0]
    assert text == "comment_strip=oA+455~0.4$;delta=sS.no_session;hoist=oM" and n == 3


# ---- privacy ------------------------------------------------------------------------------------------------------
SENTINEL = "ZQ9SENTINEL7XK"
NEW_TABLES = ("call_attr", "feature_state_log", "cfg_dict", "coverage_daily")


def new_data_dump(m) -> str:
    """Every byte the attribution feature wrote, as text: its four tables and the three new layer_events columns."""
    out = []
    for t in NEW_TABLES:
        out.append(repr(q(m, "SELECT * FROM %s" % t)))
    out.append(repr(q(m, "SELECT mode, token_class, gw_req FROM layer_events")))
    return "\n".join(out)


def test_the_sentinel_detector_can_fail(mdb):
    """Red-green-red: plant the sentinel where a leak would put it and the scan must see it."""
    with sqlite3.connect(mdb.db_path) as c:
        c.execute("INSERT INTO call_attr (gw_req, ts, api, arm) VALUES ('g1', 1.0, 'anthropic', ?)", (SENTINEL,))
    assert SENTINEL in new_data_dump(mdb)


def test_a_sentinel_in_every_client_controlled_field_reaches_no_attribution_table(mdb, monkeypatch):
    import app as app_module
    import httpx
    from fastapi.testclient import TestClient
    attribution.bind(app_module.METRICS)
    monkeypatch.setattr(app_module, "_client", httpx.AsyncClient(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, headers={"anthropic-request-id": "req_priv"}, json={
            "id": "msg_p", "type": "message", "role": "assistant", "content": [], "model": "claude-haiku-4-5",
            "usage": {"input_tokens": 3, "output_tokens": 4}}))))
    monkeypatch.setenv("CHEAPER_LAYER_BUDGET", "shadow")
    r = TestClient(app_module.app).post(
        "/v1/messages", json={
            "model": "claude-opus-4-6", "max_tokens": 8,
            "tools": [{"name": "tool_" + SENTINEL, "input_schema": {"type": "object"}}],
            "messages": [{"role": "user", "content": "prompt " + SENTINEL}], "metadata": {"user_id": SENTINEL}},
        headers={"x-api-key": "t", "anthropic-version": "2023-06-01", "user-agent": "ua/" + SENTINEL,
                 "x-session-id": "sess-" + SENTINEL, "x-cheaper-source": "src-" + SENTINEL,
                 "x-claude-code-session-id": "cc-" + SENTINEL})
    assert r.status_code == 200
    attribution.get_writer().flush(force=True)
    dump = new_data_dump(app_module.METRICS)
    assert "req_priv" in dump, "the call was recorded, so the scan covered something"
    # `decisions.session` and `decisions.source` are the PRE-EXISTING ledger columns that hold client text
    # (a documented exception of the design); the new tables must hold none of it.
    assert SENTINEL not in dump and SENTINEL.lower() not in dump, dump[:400]


def test_a_layer_that_faulted_is_written_as_outcome_E_and_another_layer_is_not_blamed():
    import attribution
    import attribution_codec as codec
    import attribution_writer as w
    ctx = attribution.CallCtx("anthropic")
    ctx.modes = {"hoist": "o", "delta": "o"}
    ctx.errors = {"hoist"}
    row, _cfg, _modes, _trunc = w.encode_row(ctx, "abc12345")
    got = {e[0]: e[2] for e in codec.decode(row[w.COLS.index("layers")], row[w.COLS.index("nlayers")])[0]}
    assert got["hoist"] == "E", "a stage fault is an error for that layer"
    assert got["delta"] != "E", "and only for that layer"
