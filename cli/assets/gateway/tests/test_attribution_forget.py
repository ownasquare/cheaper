"""`cheaper forget --session` is honoured by the per-feature evidence at query time (critic major: the CLI promises
"exclude one chat from every total"; the tombstone lives in the event store, not in metrics.db)."""
import json
import os
import sqlite3
import sys
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import attribution  # noqa: E402
import attribution_chats as ch  # noqa: E402
import attribution_codec as codec  # noqa: E402
import attribution_forget as forget  # noqa: E402
import attribution_report as rep  # noqa: E402
from metrics import Metrics  # noqa: E402

T0 = 1_800_000_000.0
MODEL = "claude-sonnet-4-5"


def tomb(session, **kw):
    return {"kind": "tombstone", "session": session, "events_removed": 1, "usd_removed": 0, "tokens_removed": 0,
            "from": 1, "to": 2, "at": 3, **kw}


@pytest.fixture()
def world(tmp_path, monkeypatch):
    events = tmp_path / "events"
    events.mkdir()
    monkeypatch.setenv("CHEAPER_EVENTS_DIR", str(events))
    monkeypatch.setenv("CHEAPER_ATTR_SALT_FILE", str(tmp_path / "attr.salt"))
    m = Metrics(str(tmp_path / "f.db"))
    attribution.bind(m)
    gone, keep = attribution.chat_hash("sess-forgotten"), attribution.chat_hash("sess-kept")
    text, _ = codec.encode([("hoist", "o", "A", None, 100, None, "$")])
    with sqlite3.connect(m.db_path) as c:
        for i in range(30):
            chat = gone if i < 10 else keep
            gw = uuid.uuid4().hex[:16]
            c.execute("INSERT INTO call_attr (gw_req, request_id, ts, tzo, api, status, harness, chat, model_req, "
                      "model_srv, usage_source, in_tok, out_tok, cache_read, cache_c5, cache_c1, effort, effort_raw, "
                      "layers, nlayers, v) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (gw, "req_%d" % i, T0 - i, 0, "anthropic", 200, "codex", chat, MODEL, MODEL, "body", 1000, 100,
                       0, 0, 0, "low", "low", text, 1, 1))
            c.execute("INSERT INTO layer_events (ts, layer, request_id, model, tokens_avoided, tokens_spent, basis, "
                      "mode, token_class, gw_req) VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (T0 - i, "hoist", "req_%d" % i, MODEL, 100, 0, "net_cache_estimate", "on", "in_tok", gw))

    def write_state(*tombs):
        (events / "state.json").write_text(json.dumps({"v": 1, "coverage": [], "tombstones": list(tombs),
                                                       "ingested_files": []}))
    return m, write_state, gone


def hoist(p):
    return next(r for r in p["features"] + p["unregistered"] if r["id"] == "hoist")


def test_without_a_tombstone_nothing_is_excluded(world):
    m, write_state, _ = world
    write_state()
    p = rep.features_payload(m, now=T0)
    assert hoist(p)["exposure"]["seen_on"] == 30 and p["coverage"]["forget"]["tombstones"] == 0
    assert p["coverage"]["forget"]["note"] is None


def test_a_forgotten_chat_leaves_exposure_and_the_ledger_and_the_drop_is_stated(world):
    m, write_state, gone = world
    write_state(tomb("sess-forgotten"))
    p = rep.features_payload(m, now=T0)
    f = p["coverage"]["forget"]
    assert (f["tombstones"], f["chats_excluded"], f["calls_excluded"], f["unmatched_tombstones"]) == (1, 1, 10, 0)
    assert "1 forgotten chat" in f["note"] and "raw id" in f["raw_session_ids_untouched"]
    h = hoist(p)
    assert h["exposure"]["seen_on"] == 20 and h["action"]["applied"] == 20
    assert h["effect"]["booked_rows"] == 20, "the ledger rows of the forgotten chat are out of the evidence too"
    r1 = [c for c in p["reconcile"]["identity_checks"] if c["id"] == "R1"][0]
    assert r1["ok"] is True and r1["forgotten_events"] == 10, "the difference from /api/v1/layers is named, not hidden"
    assert m.layer_summary()["layers"]["hoist"]["events"] == 30, "the gateway's own layer totals are not touched here"


def test_the_chats_list_does_not_show_a_forgotten_chat(world):
    m, write_state, gone = world
    write_state(tomb("sess-forgotten"))
    out = ch.chats_payload(m, now=T0)
    assert gone not in [c["chat_ref"] for c in out["chats"]] and len(out["chats"]) == 1
    assert out["coverage"]["forget"]["calls_excluded"] == 10


def test_a_tombstone_that_matches_no_recorded_chat_is_stated_not_guessed(world):
    m, write_state, _ = world
    write_state(tomb("sess-forgotten"), tomb("sess-never-seen"))
    f = rep.features_payload(m, now=T0)["coverage"]["forget"]
    assert (f["tombstones"], f["chats_excluded"], f["unmatched_tombstones"]) == (2, 1, 1)
    assert "matched no recorded chat" in f["note"]


def test_an_unreadable_event_store_is_no_tombstones_not_a_crash(world, tmp_path, monkeypatch):
    m, write_state, _ = world
    (tmp_path / "events" / "state.json").write_text("{ not json")
    assert forget.tombstones() == []
    assert hoist(rep.features_payload(m, now=T0))["exposure"]["seen_on"] == 30
