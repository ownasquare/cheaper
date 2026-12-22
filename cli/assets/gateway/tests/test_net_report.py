"""Net-negative detection (readiness gap G02): known answers, derived by hand.

Fixture, per model `m` with injected rates (fresh $3/M = 3e-6 per token; a cache read costs 0.1x fresh,
a 5-minute write 1.25x, a 1-hour write 2x):

  baseline (no layer touched it)   40 calls, in=100, cache_read=9900   -> 10,000 input tokens each
        units = 100 + 0.1*9900                    = 1,090      rel_B = 0.109
  layer "rewrite" fired on         40 calls, in=100, cache_create_5m=9900  (the prefix was re-WRITTEN)
        units = 100 + 1.25*9900                   = 12,475     rel_A = 1.2475
        excess = (1.2475 - 0.109) * 400,000       = 455,400 fresh-token equivalents
        collateral = 455,400 * 3e-6               = $1.3662
        booked: 40 events * $0.0001               = $0.004
        net = 0.004 - 1.3662                      = -$1.3622          -> net_negative_suspect
  layer "trim" fired on            40 calls with the SAME cache profile as the baseline
        excess 0, booked $0.004                    -> ok
  layer "rare" fired on            10 calls                                -> insufficient_data

Every number a verdict rests on is asserted, not just the verdict.
"""

import os
import sqlite3
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import metrics  # noqa: E402
import net_report  # noqa: E402

RATES = {"fresh": 3e-6, "cr": 0.1, "c5": 1.25, "c1": 2.0}


def rates(model):
    return dict(RATES) if model == "m" else None


class Ledger:
    def __init__(self, tmp_path):
        self.path = str(tmp_path / "m.db")
        metrics.Metrics(self.path)           # the real schema, created by the real code
        self.n = 0

    def call(self, *, in_, cr=0, c5=0, c1=0, model="m", status=200, source="body", rid=True, ts=1_800_000_000.0):
        self.n += 1
        request_id = f"req-{self.n}" if rid else None
        with sqlite3.connect(self.path) as c:
            c.execute("INSERT INTO decisions (ts, model, in_tokens, out_tokens, status, cache_read, "
                      "cache_create_5m, cache_create_1h, request_id, usage_source, session) "
                      "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                      (ts, model, in_, 10, status, cr, c5, c1, request_id, source, "s"))
        return request_id

    def fired(self, layer, rid, *, avoided=500, dollars=0.0001, ts=1_800_000_000.0):
        with sqlite3.connect(self.path) as c:
            c.execute("INSERT INTO layer_events (ts, layer, request_id, session, model, tokens_avoided, "
                      "tokens_spent, dollars_avoided, calls_avoided, basis) VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (ts, layer, rid, "s", "m", avoided, 0, dollars, 0, "test"))


@pytest.fixture()
def ledger(tmp_path):
    L = Ledger(tmp_path)
    for _ in range(40):
        L.call(in_=100, cr=9900)                                   # baseline
    for _ in range(40):
        L.fired("rewrite", L.call(in_=100, c5=9900))               # a cache miss on every fired call
    for _ in range(40):
        L.fired("trim", L.call(in_=100, cr=9900))                  # same profile as the baseline
    for _ in range(10):
        L.fired("rare", L.call(in_=100, c5=9900))
    return L


def by_layer(rep):
    return {x["layer"]: x for x in rep["layers"]}


def test_known_answer_per_layer(ledger):
    rep = net_report.net_report(ledger.path, rates=rates)
    assert rep["available"] is True
    L = by_layer(rep)
    assert set(L) == {"rewrite", "trim", "rare"}

    r = L["rewrite"]
    assert r["calls"] == 40 and r["baseline_calls"] == 40
    assert r["collateral_dollars"] == pytest.approx(1.3662, rel=1e-9)
    assert r["booked_dollars"] == pytest.approx(0.004, rel=1e-9)
    assert r["net_dollars"] == pytest.approx(-1.3622, rel=1e-9)
    assert r["relative_input_cost_applied"] == pytest.approx(1.2475, rel=1e-9)
    assert r["relative_input_cost_baseline"] == pytest.approx(0.109, rel=1e-9)
    assert r["verdict"] == "net_negative_suspect"

    t = L["trim"]
    assert t["collateral_dollars"] == pytest.approx(0.0, abs=1e-12)
    assert t["net_dollars"] == pytest.approx(0.004, rel=1e-9)
    assert t["verdict"] == "ok"

    assert L["rare"]["calls"] == 10
    assert L["rare"]["verdict"] == "insufficient_data", "ten calls is not enough to accuse a layer"


def test_baseline_never_contains_a_call_a_layer_fired_on(ledger):
    # If the fired calls leaked into the baseline it would hold 130 calls and a far higher relative cost.
    rep = net_report.net_report(ledger.path, rates=rates)
    assert by_layer(rep)["trim"]["baseline_calls"] == 40
    assert by_layer(rep)["trim"]["relative_input_cost_baseline"] == pytest.approx(0.109, rel=1e-9)


def test_rows_it_cannot_trust_are_left_out_not_guessed(tmp_path):
    L = Ledger(tmp_path)
    for _ in range(40):
        L.call(in_=100, cr=9900)
    for _ in range(40):
        L.fired("x", L.call(in_=100, c5=9900))
    # none of these may change a single number
    for _ in range(20):
        L.fired("x", L.call(in_=100, c5=9900, status=500))               # failed upstream
        L.fired("x", L.call(in_=100, c5=9900, source="estimate"))        # usage was a guess
        L.fired("x", L.call(in_=100, c5=9900, model="unpriced"))         # no price for this model
        L.fired("x", L.call(in_=100, c5=9900, rid=False))                # no join key (never fired: no event row)
    rep = net_report.net_report(L.path, rates=rates)
    x = by_layer(rep)["x"]
    assert x["calls"] == 40
    assert x["collateral_dollars"] == pytest.approx(1.3662, rel=1e-9)


def test_a_layer_that_helps_reuse_is_never_credited_with_negative_collateral(tmp_path):
    L = Ledger(tmp_path)
    for _ in range(40):
        L.call(in_=1000, cr=9000)                                         # baseline: 90% reuse
    for _ in range(40):
        L.fired("good", L.call(in_=100, cr=9900))                         # better reuse than baseline
    rep = net_report.net_report(L.path, rates=rates)
    g = by_layer(rep)["good"]
    assert g["collateral_dollars"] == 0.0
    assert g["verdict"] == "ok"


def test_since_scopes_both_sides(tmp_path):
    L = Ledger(tmp_path)
    for _ in range(40):
        L.call(in_=100, cr=9900, ts=1_000.0)
    for _ in range(40):
        L.fired("old", L.call(in_=100, c5=9900, ts=1_000.0), ts=1_000.0)
    rep = net_report.net_report(L.path, rates=rates, since_ts=2_000.0)
    assert rep["layers"] == []


def test_an_unreadable_or_schema_less_database_is_a_reason_not_an_exception(tmp_path):
    missing = net_report.net_report(str(tmp_path / "nope.db"), rates=rates)
    assert missing["available"] is False and missing["layers"] == []
    empty = tmp_path / "empty.db"
    sqlite3.connect(empty).close()
    bare = net_report.net_report(str(empty), rates=rates)
    assert bare["available"] is False and "ledger not readable" in bare["reason"]


def test_it_never_writes_to_the_ledger(ledger):
    before = os.stat(ledger.path).st_mtime_ns
    with sqlite3.connect(ledger.path) as c:
        n0 = c.execute("SELECT COUNT(*) FROM decisions").fetchone()[0]
    net_report.net_report(ledger.path, rates=rates)
    with sqlite3.connect(ledger.path) as c:
        assert c.execute("SELECT COUNT(*) FROM decisions").fetchone()[0] == n0
    assert os.stat(ledger.path).st_mtime_ns == before


def test_the_route_is_token_gated_and_answers_the_report(monkeypatch, tmp_path, auth_headers):
    import app as app_module
    from fastapi.testclient import TestClient
    client = TestClient(app_module.app)
    assert client.get("/api/v1/layers/net").status_code in (401, 403), "the route must require the token"
    seen = {}

    def fake(db_path, **kw):
        seen["kw"] = kw
        return {"available": True, "layers": [], "basis": "x"}
    monkeypatch.setattr(net_report, "net_report", fake)
    r = client.get("/api/v1/layers/net?since=123", headers=auth_headers)
    assert r.status_code == 200 and r.json()["available"] is True
    assert seen["kw"]["since_ts"] == 123.0
    assert client.get("/api/v1/layers/net?since=abc", headers=auth_headers).status_code == 400
