"""G6: the brand registry over HTTP, the shared page rendering, and the opt-in `brand` row view.

The real app over a private ledger. The default responses must be exactly what they were
(`include=brand` is opt-in), the new route must be token-gated and honest when the registry is
missing, and no page may ship a literal placeholder.
"""

import json
import os
import re
import sqlite3
import sys
import time

import httpx
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
from metrics import Metrics  # noqa: E402

import brand  # noqa: E402

NOW = time.time() - 60

# (source, served, requested, effort, status, request_id)
LEDGER = [
    ("cursor (openai)", "claude-haiku-5-5", "claude-opus-5-5", "high", 200, "r1"),
    ("testclient", "claude-haiku-5-5", "claude-opus-5-5", "", 200, "r2"),
    ("codex", "claude-sonnet-5-5", "claude-opus-5-5", "low", 429, "r3"),
    ("curl/8.4.0", "ollama/mistral:7b", "ollama/mistral:7b", "medium", 200, "r4"),
    ("claude-code subagent", "claude-haiku-5-5", "claude-opus-5-5", "none", 200, "r5"),
]


@pytest.fixture()
def gw(monkeypatch, tmp_path):
    import app as app_module
    from fastapi.testclient import TestClient

    m = Metrics(db_path=str(tmp_path / "m.db"))
    for i, (src, served, req, eff, status, rid) in enumerate(LEDGER):
        m.record(tier="haiku", model=served, original_model=req, requested_tier="opus", reason="t",
                 source=src, in_tokens=1000, out_tokens=500, status=status, requested_effort=eff,
                 request_id=rid, usage_source="body", ts=NOW + i)
    # record() stores an absent effort as "none"; a row that PREDATES the column is NULL, which the
    # UI must show as "not recorded", never as "none". Make one of each.
    with sqlite3.connect(str(tmp_path / "m.db")) as conn:
        conn.execute("UPDATE decisions SET requested_effort = NULL WHERE request_id = 'r2'")
    monkeypatch.setattr(app_module, "METRICS", m)
    monkeypatch.setattr(app_module, "_client", httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"proxied": True}))))
    yield TestClient(app_module.app), m
    brand.load()


@pytest.fixture(autouse=True)
def _registry():
    assert brand.load()
    yield
    brand.load()


def test_the_brand_route_is_token_gated_and_returns_the_wire_registry(gw, auth_headers):
    c = gw[0]
    r = c.get("/api/v1/brand")
    assert r.status_code == 401 and "dash.token" in r.text
    r = c.get("/api/v1/brand", headers=auth_headers)
    assert r.status_code == 200
    j = r.json()
    assert j["schema"] == 1 and j["registry"]["schema"] == 1 and len(j["registry"]["harnesses"]) >= 55
    assert j["registrySha256"] == brand.registry_sha256()
    assert r.headers["etag"] == '"%s"' % j["etag"]
    assert "proxied" not in j, "the catch-all proxy must not swallow it"


def test_a_matching_etag_gets_a_304(gw, auth_headers):
    c = gw[0]
    etag = c.get("/api/v1/brand", headers=auth_headers).headers["etag"]
    r = c.get("/api/v1/brand", headers={**auth_headers, "If-None-Match": etag})
    assert r.status_code == 304
    assert c.get("/api/v1/brand", headers={**auth_headers, "If-None-Match": '"nope"'}).status_code == 200


def test_a_missing_registry_is_answered_not_crashed(gw, auth_headers, tmp_path):
    assert brand.load(str(tmp_path / "gone.json")) is False
    r = gw[0].get("/api/v1/brand", headers=auth_headers)
    assert r.status_code == 200 and r.json() == {"schema": 0, "available": False}
    h = gw[0].get("/healthz").json()
    assert h["brand"] == {"error": "brand registry unavailable"}
    d = gw[0].get("/dashboard", headers=auth_headers)
    assert d.status_code == 200 and "__BRAND_DATA__" not in d.text and "__BRAND_LIB__" not in d.text


def test_healthz_reports_which_registry_runs_without_any_brand_data(gw):
    h = gw[0].get("/healthz").json()
    b = h["brand"]
    assert b["schema"] == 1 and len(b["sha256"]) == 16 and len(b["core"]) == 16
    assert set(b) == {"schema", "sha256", "core", "etag"}
    assert {"ok", "mode", "code_sha", "analytics"} <= set(h)


@pytest.mark.parametrize("path", ["/dashboard", "/report", "/api/v1/report.html"])
def test_no_page_ships_a_literal_placeholder_and_every_page_carries_the_csp(gw, auth_headers, path):
    r = gw[0].get(path, headers=auth_headers)
    assert r.status_code == 200
    for token in ("__CHART_LIB__", "__BRAND_LIB__", "__BRAND_DATA__", "__REPORT_DATA__"):
        assert token not in r.text, f"{path} still contains {token}"
    assert r.headers["content-security-policy"] == "img-src 'self' data:; frame-ancestors 'none'"
    assert "window.CheaperBrand" in r.text or "CheaperBrand" in r.text, "the runtime is inlined"
    assert 'id="brand-data"' in r.text


def test_the_auth_wall_also_carries_the_csp(gw):
    r = gw[0].get("/dashboard")
    assert r.status_code == 401
    assert r.headers["content-security-policy"] == "img-src 'self' data:; frame-ancestors 'none'"


def test_the_registry_text_cannot_close_its_script_tag():
    reg = brand.registry()
    reg["harnesses"][0]["label"] = "</script><script>alert(1)</script>\u2028&"
    text = brand.data_json()
    assert "</script" not in text and "<script" not in text and "\u2028" not in text
    assert json.loads(text)["harnesses"][0]["label"].startswith("</script>")


@pytest.mark.parametrize("path", ["/dashboard", "/report"])
def test_no_page_ships_a_64_hex_literal_that_looks_like_a_leaked_token(gw, auth_headers, path):
    """tests/e2e/security.spec.js refuses one in /dashboard; the inlined registry carried `coreSha256`."""
    text = gw[0].get(path, headers=auth_headers).text
    assert 'id="brand-data"' in text and '"harnesses":[' in text, "the registry is inlined at all"
    assert re.search(r"[0-9a-f]{64}", text) is None


def test_the_exported_report_does_not_carry_the_brand_build_hash_either(gw, auth_headers):
    """Not the 64-hex rule: that page prints its row digest and its price-catalog digest on purpose."""
    text = gw[0].get("/api/v1/report.html", headers=auth_headers).text
    assert 'id="brand-data"' in text and '"harnesses":[' in text, "the registry is inlined at all"
    assert brand.registry()["coreSha256"] not in text


def test_the_inlined_registry_differs_from_the_file_by_the_build_hash_only():
    reg = brand.registry()
    assert re.fullmatch(r"[0-9a-f]{64}", reg["coreSha256"]), "the registry itself keeps it for /healthz and /api/v1/brand"
    assert json.loads(brand.data_json()) == {k: v for k, v in reg.items() if k != "coreSha256"}


def test_the_report_payload_is_substituted_last_and_never_expanded():
    """G6: a source or model string that spells a placeholder must reach the page verbatim."""
    import app as app_module

    html = "<i>__CHART_LIB__</i><b>__BRAND_LIB__</b><u>__BRAND_DATA__</u><s>__REPORT_DATA__</s>"
    payload = "x __CHART_LIB__ y __BRAND_LIB__ z __BRAND_DATA__ w __REPORT_DATA__"
    out = app_module._render_page(html, payload)
    assert out.count(payload) == 1
    assert out.endswith("<s>" + payload + "</s>")
    assert out.count("__BRAND_LIB__") == 1 and out.count("__BRAND_DATA__") == 1  # only inside the payload


def test_default_log_rows_are_unchanged_and_include_brand_adds_exactly_one_key(gw, auth_headers):
    c, m = gw
    base_keys = set(m.logs()["rows"][0])
    plain = c.get("/logs", headers=auth_headers).json()["rows"]
    assert plain and set(plain[0]) == base_keys and "brand" not in plain[0] and "requested_effort" not in plain[0]
    rich = c.get("/logs", params={"include": "brand"}, headers=auth_headers).json()["rows"]
    assert len(rich) == len(plain)
    assert set(rich[0]) == base_keys | {"brand"}, "exactly one new key; the standalone effort key is folded in"
    ignored = c.get("/logs", params={"include": "nonsense"}, headers=auth_headers).json()["rows"]
    assert set(ignored[0]) == base_keys, "an unknown include token changes nothing"
    both = c.get("/logs", params={"include": "nonsense, Brand"}, headers=auth_headers).json()["rows"]
    assert "brand" in both[0]


def _by_source(rows):
    return {r["source"]: r for r in rows}


def test_the_brand_object_is_honest_per_row(gw, auth_headers):
    rows = _by_source(gw[0].get("/logs", params={"include": "brand"}, headers=auth_headers).json()["rows"])
    b = rows["cursor (openai)"]["brand"]
    assert b["harness"] == {"key": "cursor", "basis": "reported", "sub": False}
    assert b["effort"] == {"scale": "4-level", "requested": "high", "served": None, "basis": "requested-only"}
    assert b["model"]["servedBasis"] == "gateway-sent" and b["model"]["status"] == 200
    assert b["model"]["requestedFamily"] == "anthropic" and b["model"]["servedFamily"] == "anthropic"
    assert b["layers"] is None
    t = rows["testclient"]["brand"]
    assert t["harness"]["key"] is None and t["harness"]["basis"] is None, "an unrecognised client is never branded"
    assert t["effort"]["requested"] is None and t["effort"]["basis"] == "unknown", "not recorded is not none"
    assert rows["codex"]["brand"]["model"]["servedBasis"] == "not-served", "a 429 is not a served model"
    assert rows["codex"]["brand"]["effort"]["requested"] == "low"
    c = rows["curl/8.4.0"]["brand"]
    assert c["model"]["requestedFamily"] is None and c["model"]["servedFamily"] is None, \
        "the catalogue cannot place ollama/mistral:7b, so no provider chip (the regex would say meta)"
    s = rows["claude-code subagent"]["brand"]
    assert s["harness"]["key"] is None and s["harness"]["sub"] is True, "claude-cli style tokens are inert until verified"
    assert s["effort"]["requested"] == "none"


def test_api_v1_logs_brand_view_is_opt_in_and_adds_exactly_one_key(gw, auth_headers):
    c = gw[0]
    plain = c.get("/api/v1/logs", headers=auth_headers).json()["rows"]
    rich = c.get("/api/v1/logs", params={"include": "brand"}, headers=auth_headers).json()["rows"]
    assert plain and len(plain) == len(rich)
    assert "brand" not in plain[0]
    assert set(rich[0]) == set(plain[0]) | {"brand"}
    by = {r["source"]: r for r in rich}
    cur = by["cursor (openai)"]["brand"]
    assert cur["harness"]["key"] == "cursor"
    assert cur["effort"]["requested"] == "high", "the effort rides in from the gateway row, not from the fold"
    assert by["codex"]["brand"]["model"]["servedBasis"] == "not-served"


def test_sources_audit_counts_strings_and_never_prompts(gw, auth_headers):
    c = gw[0]
    assert c.get("/api/v1/brand/sources").status_code == 401
    j = c.get("/api/v1/brand/sources", headers=auth_headers).json()
    assert j["totalCalls"] == len(LEDGER)
    srcs = {s["source"]: s for s in j["sources"]}
    assert srcs["cursor (openai)"]["resolved"] == "cursor" and srcs["cursor (openai)"]["calls"] == 1
    assert srcs["testclient"]["resolved"] is None
    assert j["unresolvedSourceCalls"] == 3  # testclient, curl, claude-code subagent
    mods = {m["model"]: m for m in j["models"]}
    assert mods["claude-haiku-5-5"]["family"] == "anthropic"
    assert mods["ollama/mistral:7b"]["family"] is None
    assert set(j) == {"sources", "models", "unresolvedSourceCalls", "unresolvedModelCalls", "totalCalls"}
