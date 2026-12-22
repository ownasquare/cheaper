"""Chat spans, the on/off timeline and the basis catalog, over hand-built `call_attr` rows (design 5.8, 9.2)."""
import os
import sqlite3
import sys
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import attribution_chats as ch  # noqa: E402
from metrics import Metrics  # noqa: E402

T0 = 1_700_000_000.0


@pytest.fixture()
def m(tmp_path):
    return Metrics(str(tmp_path / "chats.db"))


def ins(m, **kw):
    d = {"gw_req": uuid.uuid4().hex[:16], "ts": T0, "tzo": 0, "api": "anthropic", "status": 200, "stream": 0,
         "t_headers_ms": 500, "t_first_ms": 600, "t_total_ms": 1000, "fallback": 0, "harness": "claude-code",
         "harness_src": "x_cheaper_source", "chat": None, "chat_src": "none", "model_srv": "claude-sonnet-4-5",
         "effort": "high", "effort_raw": "high", "layers": "", "nlayers": 0, "v": 1}
    d.update(kw)
    with sqlite3.connect(m.db_path) as c:
        c.execute("INSERT INTO call_attr (%s) VALUES (%s)" % (",".join(d), ",".join("?" * len(d))), list(d.values()))


def test_a_header_chat_has_kickoff_first_response_and_end(m):
    ins(m, ts=T0, chat="aaaaaaaaaaaa", chat_src="x_session_id", t_headers_ms=800, t_total_ms=3000,
        layers="hoist=oA+100$;quota=sN", nlayers=2)
    ins(m, ts=T0 + 60, chat="aaaaaaaaaaaa", chat_src="x_session_id", t_total_ms=2000, layers="hoist=oN", nlayers=1)
    out = ch.chats_payload(m, now=T0 + 500)
    assert len(out["chats"]) == 1
    c = out["chats"][0]
    assert (c["chat_ref"], c["key_kind"], c["calls"]) == ("aaaaaaaaaaaa", "header", 2)
    assert (c["start_ts"], c["first_headers_ms"], c["first_total_ms"]) == (T0, 800, 3000)
    assert c["end_ts"] == T0 + 62.0 and c["duration_s"] == 62.0
    assert (c["features_on"], c["features_applied"], c["est_layer_tokens"]) == (2, 1, 100)
    assert c["served_classes"] == ["sonnet"] and c["efforts"] == ["high"]
    assert out["no_total"] is True


def test_calls_with_no_session_header_become_inferred_bursts(m):
    for dt in (0, 100, 5000):                      # a 1800 s gap splits the third call off
        ins(m, ts=T0 + dt, harness="codex", harness_src="unknown")
    out = ch.chats_payload(m)
    assert sorted(c["calls"] for c in out["chats"]) == [1, 2]
    assert all(c["key_kind"] == "inferred" and c["chat_ref"].startswith("~") for c in out["chats"])
    assert all(c["harness_basis"] in ("inferred", "unknown") for c in out["chats"])


def test_paging_is_keyset_and_stable(m):
    for i in range(5):
        ins(m, ts=T0 + i * 10_000, chat="c%011d" % i, chat_src="x_session_id")
    first = ch.chats_payload(m, limit=2)
    assert [c["chat_ref"] for c in first["chats"]] == ["c%011d" % 4, "c%011d" % 3] and first["next_cursor"]
    second = ch.chats_payload(m, limit=2, cursor=first["next_cursor"])
    assert [c["chat_ref"] for c in second["chats"]] == ["c%011d" % 2, "c%011d" % 1]
    last = ch.chats_payload(m, limit=2, cursor=second["next_cursor"])
    assert [c["chat_ref"] for c in last["chats"]] == ["c%011d" % 0] and last["next_cursor"] is None


def test_a_bad_cursor_is_the_start_and_a_fallback_call_adds_no_features(m):
    ins(m, chat="x" * 12, chat_src="x_session_id", layers="hoist=oA+9$", nlayers=1, fallback=1)
    out = ch.chats_payload(m, cursor="!!!not-a-cursor")
    assert len(out["chats"]) == 1 and out["chats"][0]["features_on"] == 0


def test_the_payload_never_carries_text_fields(m):
    ins(m, chat="y" * 12, chat_src="x_session_id")
    keys = set(ch.chats_payload(m)["chats"][0])
    assert keys == {"chat_ref", "key_kind", "start_ts", "end_ts", "duration_s", "calls", "first_headers_ms",
                    "first_total_ms", "harness", "harness_basis", "served_classes", "efforts", "features_on",
                    "features_applied", "est_layer_tokens", "est_basis"}


def test_timeline_intervals_come_from_the_state_log(m):
    with sqlite3.connect(m.db_path) as c:
        for ts, st in ((T0, "on"), (T0 + 100, "off"), (T0 + 200, "shadow")):
            c.execute("INSERT INTO feature_state_log (ts, tzo, feature, state, prev, source) VALUES (?,?,?,?,?,?)",
                      (ts, 0, "hoist", st, None, "api"))
    out = ch.timeline_payload(m, now=T0 + 300)
    assert out["features"] == [{"id": "hoist", "intervals": [
        {"mode": "on", "from": T0, "to": T0 + 100, "source": "api"},
        {"mode": "shadow", "from": T0 + 200, "to": T0 + 300, "source": "api"}]}]
    clipped = ch.timeline_payload(m, frm=str(T0 + 50), to=str(T0 + 250), now=T0 + 300)
    iv = clipped["features"][0]["intervals"]
    assert iv[0]["from"] == T0 + 50 and iv[-1]["to"] == T0 + 250
    assert ch.timeline_payload(m, frm=str(T0 + 110), to=str(T0 + 190), now=T0 + 300)["features"] == []


def test_bases_catalog_is_a_superset_that_labels_unknown_bases_as_estimates(m):
    m.record_layer_event("zz", tokens_avoided=1, model="claude-sonnet-4-5", basis="brand_new_basis")
    b = ch.bases_payload(m)["bases"]
    assert b["gross_cache_read"]["kind"] == "gross" and b["net_cache_estimate"]["kind"] == "net"
    assert b["brand_new_basis"]["kind"] == "estimate"
    for k in ("gross_cache_read", "net_cache_estimate", "est_chars_div4_cache_read", "est_chars_div4_fresh"):
        assert k in b, "the dashboard's four-entry LS_BASES must all be present"
