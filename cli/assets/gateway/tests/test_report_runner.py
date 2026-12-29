"""Report memory bounds (docs/infra-savings/2026-12-29-report-memory.md).

On 2026-12-29 the engine passed 17 GB and was killed: the dashboard's three report requests and a
logs query each loaded the whole event store at the same time.
"""

from __future__ import annotations

import asyncio
import gzip
import json
import threading
import time
import tracemalloc

import httpx
import pytest

import report_runner
import reporting
import store


def _write_events(path, n):
    with open(path, "w") as fh:
        for i in range(n):
            fh.write(json.dumps({
                "v": 1, "id": "mid:msg_%08d" % i, "w": "cli", "prov": "transcript", "harness": "claude",
                "sess": "session-%03d" % (i % 50), "ts": 1790000000000 + i * 1000, "tzo": 0,
                "base": "claude-opus-5", "served": "claude-sonnet-5", "in": 12, "out": 340, "cr": 9000,
                "status": 200, "reason": "example reason " * 3, "sfile": "example/file/path.jsonl"}) + "\n")


def test_overlapping_report_requests_load_the_store_one_at_a_time_and_share_it(monkeypatch):
    import app as app_module
    from auth import require_token

    real = reporting.unified_rows
    guard = threading.Lock()
    seen = {"active": 0, "most": 0, "loads": 0}

    def slow(*a, **k):
        with guard:
            seen["active"] += 1
            seen["loads"] += 1
            seen["most"] = max(seen["most"], seen["active"])
        try:
            time.sleep(0.3)
            return real(*a, **k)
        finally:
            with guard:
                seen["active"] -= 1

    monkeypatch.setattr(reporting, "unified_rows", slow)
    monkeypatch.setitem(app_module.app.dependency_overrides, require_token, lambda: None)
    paths = ["/api/v1/reports/periods", "/api/v1/reports/breakdown", "/api/v1/reports/trend",
             "/api/v1/logs", "/api/v1/export?format=json", "/api/v1/report.html"]

    async def go():
        transport = httpx.ASGITransport(app=app_module.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as c:
            return await asyncio.gather(*(c.get(p) for p in paths))

    answers = asyncio.run(go())
    assert [a.status_code for a in answers] == [200] * len(paths)
    assert seen["most"] == 1
    assert seen["loads"] == 1


def test_a_load_is_dropped_once_the_queue_is_empty():
    runner = report_runner.ReportRunner()
    loads = []

    def work():
        return runner.rows(lambda: loads.append(1) or len(loads))

    async def go():
        return [await runner.run(work), await runner.run(work)]

    assert asyncio.run(go()) == [1, 2]
    assert runner._loaded is None


def test_a_held_load_expires():
    now = [0.0]
    runner = report_runner.ReportRunner(max_age_s=60, clock=lambda: now[0])
    values = iter([1, 2])

    def work():
        first = runner.rows(lambda: next(values))
        now[0] += 61
        return first, runner.rows(lambda: next(values))

    assert asyncio.run(runner.run(work)) == (1, 2)


def test_a_full_queue_is_refused_and_a_cancelled_request_gives_its_place_back():
    runner = report_runner.ReportRunner(max_pending=2)
    release = threading.Event()

    async def go():
        running = asyncio.ensure_future(runner.run(release.wait))
        queued = asyncio.ensure_future(runner.run(lambda: "never"))
        await asyncio.sleep(0.05)
        with pytest.raises(report_runner.ReportsBusy):
            await runner.run(lambda: "refused")
        queued.cancel()
        await asyncio.sleep(0.05)
        after = asyncio.ensure_future(runner.run(lambda: "taken"))
        release.set()
        await running
        return await after

    assert asyncio.run(go()) == "taken"
    assert runner._pending == 0


def test_a_full_queue_answers_503(monkeypatch):
    import app as app_module
    from auth import require_token
    from fastapi.testclient import TestClient

    monkeypatch.setattr(app_module, "REPORTS", report_runner.ReportRunner(max_pending=0))
    monkeypatch.setitem(app_module.app.dependency_overrides, require_token, lambda: None)
    answer = TestClient(app_module.app).get("/api/v1/reports/periods")
    assert answer.status_code == 503
    assert answer.headers["retry-after"] == "30"


@pytest.mark.parametrize("name", ["2026-10.a.cli.jsonl", "2026-10.a.cli.jsonl.gz"])
def test_reading_a_segment_does_not_hold_the_file_in_memory(tmp_path, name):
    plain = tmp_path / "plain.jsonl"
    _write_events(plain, 20000)
    path = tmp_path / name
    data = plain.read_bytes()
    path.write_bytes(gzip.compress(data) if name.endswith(".gz") else data)
    tracemalloc.start()
    try:
        stats = store.read_segment(str(path), lambda row: None)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert stats["rows"] == 20000 and stats["bytes"] == len(data)
    assert peak < len(data) / 4


def test_rows_share_their_keys_and_repeated_strings(tmp_path):
    _write_events(tmp_path / "2026-10.a.cli.jsonl", 100)
    rows = store.read_all(str(tmp_path))["rows"]
    first, last = rows[0], rows[50]
    assert first["sfile"] is last["sfile"]
    assert all(x is y for x, y in zip(first, last))


def test_the_unified_read_costs_a_bounded_amount_per_row(tmp_path):
    _write_events(tmp_path / "2026-10.a.cli.jsonl", 20000)
    tracemalloc.start()
    try:
        rows = reporting.unified_rows(None, str(tmp_path))["rows"]
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert len(rows) == 20000
    print("bytes per row at peak:", peak // len(rows))
    # 839 bytes a row with shared strings and the raw rows let go (2026-12-29).
    assert peak / len(rows) < 1500


def test_reports_that_share_a_load_answer_as_if_each_had_loaded_alone(monkeypatch, tmp_path):
    import app as app_module
    from auth import require_token

    _write_events(tmp_path / "2026-10.a.cli.jsonl", 300)
    monkeypatch.setenv("CHEAPER_EVENTS_DIR", str(tmp_path))
    monkeypatch.setitem(app_module.app.dependency_overrides, require_token, lambda: None)
    paths = ["/api/v1/reports/periods?tz=UTC", "/api/v1/reports/breakdown?dim=served",
             "/api/v1/reports/trend?bucket=day", "/api/v1/logs?limit=20"]

    async def go():
        transport = httpx.ASGITransport(app=app_module.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as c:
            alone = [(await c.get(p)).json() for p in paths]
            together = [a.json() for a in await asyncio.gather(*(c.get(p) for p in paths))]
            return alone, together

    alone, together = asyncio.run(go())
    assert alone[3]["rows"], "the fixture reached the reports"
    assert together == alone
