"""GET /analytics/v1 and the `analytics` capability flag on /healthz."""

import os
import sqlite3
import sys

import httpx
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
sys.path.insert(0, os.path.dirname(__file__))
import analytics_fixtures as fx  # noqa: E402
from metrics import Metrics  # noqa: E402

IDENTITY = {"ok", "mode", "auth_required", "token_private", "code_sha"}


@pytest.fixture()
def gw(monkeypatch, tmp_path):
    """The real app over a private, seeded ledger. Returns (client, metrics)."""
    import app as app_module
    from fastapi.testclient import TestClient

    m = Metrics(db_path=str(tmp_path / "m.db"))
    fx.seed(m)
    monkeypatch.setattr(app_module, "METRICS", m)
    monkeypatch.setattr(app_module, "_client", httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"proxied": True}))))
    return TestClient(app_module.app), m


def test_healthz_keeps_every_identity_field_and_adds_the_capability_flag(gw):
    j = gw[0].get("/healthz").json()           # unauthenticated, as today
    assert IDENTITY <= set(j), IDENTITY - set(j)
    assert j["analytics"] is True


def test_the_route_is_token_gated(gw, auth_headers, gw_token):
    c = gw[0]
    r = c.get("/analytics/v1")
    assert r.status_code == 401 and "dash.token" in r.text
    assert c.get("/analytics/v1", headers={"x-cheaper-token": "0" * 64}).status_code == 401
    assert c.get("/analytics/v1", headers=auth_headers).status_code == 200
    assert c.get("/analytics/v1", params={"token": gw_token}).status_code == 200


def test_the_route_answers_itself_and_is_not_swallowed_by_the_proxy_catch_all(gw, auth_headers):
    j = gw[0].get("/analytics/v1", headers=auth_headers).json()
    assert "waterfall" in j and "proxied" not in j


def test_a_seeded_store_yields_the_exact_numbers_over_http(gw, auth_headers):
    j = gw[0].get("/analytics/v1", headers=auth_headers).json()
    assert [(r["modelId"], r["savings"]) for r in j["waterfall"]] == [
        (w[0], w[4]) for w in fx.EXPECTED_WATERFALL]
    assert [(r["effortLevel"], r["callCount"]) for r in j["effortBreakdown"]] == [
        (e[1], e[4]) for e in fx.EXPECTED_EFFORT]


def test_tier_readiness_is_omitted_so_the_page_says_this_gateway_does_not_report_it(gw, auth_headers):
    j = gw[0].get("/analytics/v1", headers=auth_headers).json()
    assert "tierReadiness" not in j


def test_an_empty_store_gives_empty_lists_not_absent_keys(monkeypatch, tmp_path, auth_headers):
    import app as app_module
    from fastapi.testclient import TestClient
    monkeypatch.setattr(app_module, "METRICS", Metrics(db_path=str(tmp_path / "e.db")))
    j = TestClient(app_module.app).get("/analytics/v1", headers=auth_headers).json()
    assert j == {"waterfall": [], "effortBreakdown": []}


def test_the_waterfall_reconciles_with_the_money_card(gw, auth_headers):
    """The Money card is /metrics `dollars`; both walk the same priced rows."""
    c, m = gw
    j = c.get("/analytics/v1", headers=auth_headers).json()
    money = c.get("/metrics", headers=auth_headers).json()
    saved = sum(r["savings"] for r in j["waterfall"])
    spent = sum(r["actualCost"] for r in j["waterfall"])
    assert saved == pytest.approx(money["dollars"]["saved"], abs=1e-3)
    assert spent == pytest.approx(money["dollars"]["spent"], abs=1e-3)
    assert money["counts"]["unpriced"] == {**{k: 0 for k in money["counts"]["unpriced"]},
                                          **fx.EXPECTED_EXCLUDED}
    assert money["counts"]["priced"] == 6


def test_coverage_header_says_what_was_excluded_and_that_nothing_was_truncated(gw, auth_headers):
    h = gw[0].get("/analytics/v1", headers=auth_headers).headers["x-cheaper-analytics-coverage"]
    assert h == ("priced=6; excluded=cache_state_indeterminate:1,estimated_usage:1,"
                 "model_not_in_catalog:1,non_2xx:1; truncated=0")


def _dump(path):
    with sqlite3.connect(path) as c:
        return {t: c.execute("SELECT * FROM %s ORDER BY rowid" % t).fetchall()
                for t in ("decisions", "layer_events")}


def test_the_route_is_read_only(gw, auth_headers):
    c, m = gw
    before = _dump(m.db_path)
    for _ in range(2):
        assert c.get("/analytics/v1", headers=auth_headers).status_code == 200
    assert _dump(m.db_path) == before          # rows, not file bytes: WAL moves the bytes


def test_logs_rows_are_unchanged_unless_effort_is_asked_for(gw):
    _, m = gw
    assert "requested_effort" not in m.logs()["rows"][0]
    rows = m.logs(include_effort=True)["rows"]
    assert {r["requested_effort"] for r in rows} == {"high", "low", "medium", "none", None}
