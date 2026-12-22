"""Per-layer overhead and a latency budget that is enforced (readiness gaps G15 and G22).

Known answers, worked by hand:

  samples 1..20 ms for one layer      calls 20, mean 210 / 20 = 10.5, max 20,
                                      p95 = sorted[int(round(0.95 * 19))] = sorted[18] = 19
  budget 200 ms, three strikes in a minute switch a layer off for 300 s:
      strikes at t=0, 10, 20            -> tripped at t=20, off until t=320, allow() False at t=319
      at t=320                          -> allow() True, the strikes are forgotten
      strikes at t=0, 10, 71            -> the first has left the 60 s window: two strikes, no trip
"""

import os
import sys
import types

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import layer_catalog  # noqa: E402
import layer_kit  # noqa: E402
import layer_timing  # noqa: E402
import more_layers  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def fresh():
    clock = Clock()
    return layer_timing.LayerTiming(clock=clock), clock


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("CHEAPER_LAYER_BUDGET_MS", raising=False)
    monkeypatch.delenv("CHEAPER_LAYER_BREAKER", raising=False)


def test_the_default_budget_is_the_one_layer_kit_already_names():
    # layer_timing cannot import layer_kit (layer_kit imports layer_catalog, which imports layer_timing),
    # so the number is repeated there and pinned here.
    assert layer_timing.DEFAULT_BUDGET_MS == layer_kit.LATENCY_BUDGET_MS == 200.0


def test_the_snapshot_reports_count_mean_p95_and_max():
    t, _ = fresh()
    for ms in range(1, 21):
        t.record("x", float(ms))
    s = t.snapshot()["layers"]["x"]
    assert s["calls"] == 20
    assert s["mean_ms"] == 10.5
    assert s["p95_ms"] == 19.0
    assert s["max_ms"] == 20.0
    assert s["over_budget"] == 0 and s["trips"] == 0 and s["switched_off_for_s"] == 0.0
    snap = t.snapshot()
    assert snap["budget_ms"] == 200.0 and snap["breaker"] is True and "since start" in snap["scope"]


def test_only_the_last_256_samples_feed_the_p95_but_every_call_is_counted():
    t, _ = fresh()
    for _ in range(300):
        t.record("x", 1.0)
    for _ in range(256):
        t.record("x", 5.0)
    s = t.snapshot()["layers"]["x"]
    assert s["calls"] == 556
    assert s["p95_ms"] == 5.0, "the p95 still remembers samples that left the ring"


def test_three_strikes_inside_a_minute_switch_a_layer_off_for_five_minutes():
    t, clock = fresh()
    for i in range(3):
        assert t.allow("slow")
        t.record("slow", 250.0)
        clock.t += 10.0
    clock.t -= 10.0                                   # t = 1020, the moment of the third strike
    assert t.allow("slow") is False
    s = t.snapshot()["layers"]["slow"]
    assert s["over_budget"] == 3 and s["trips"] == 1
    assert 299.0 <= s["switched_off_for_s"] <= 300.0
    clock.t = 1020.0 + 299.0
    assert t.allow("slow") is False, "it came back a second early"
    clock.t = 1020.0 + 300.0
    assert t.allow("slow") is True
    t.record("slow", 250.0)                           # the strikes were forgotten: one strike is not a trip
    assert t.allow("slow") is True


def test_strikes_that_are_more_than_a_minute_apart_do_not_add_up():
    t, clock = fresh()
    t.record("slow", 250.0)
    clock.t += 10.0
    t.record("slow", 250.0)
    clock.t += 61.0                                   # the first strike has left the window
    t.record("slow", 250.0)
    assert t.allow("slow") is True
    assert t.snapshot()["layers"]["slow"]["trips"] == 0


def test_a_layer_is_never_switched_off_for_being_fast_enough():
    t, _ = fresh()
    for _ in range(50):
        t.record("fine", 199.9)
    assert t.allow("fine") is True
    assert t.snapshot()["layers"]["fine"]["over_budget"] == 0


def test_the_breaker_can_be_switched_off_and_the_overruns_are_still_counted(monkeypatch):
    monkeypatch.setenv("CHEAPER_LAYER_BREAKER", "off")
    t, _ = fresh()
    for _ in range(6):
        t.record("slow", 900.0)
    assert t.allow("slow") is True
    s = t.snapshot()["layers"]["slow"]
    assert s["over_budget"] == 6 and s["trips"] == 0
    assert t.snapshot()["breaker"] is False


def test_the_whole_stage_is_measured_but_never_switched_off():
    t, _ = fresh()
    for _ in range(10):
        t.record(layer_timing.TOTAL_NAME, 900.0)
    assert t.allow(layer_timing.TOTAL_NAME) is True
    assert t.snapshot()["layers"][layer_timing.TOTAL_NAME]["over_budget"] == 10


def test_the_budget_is_overridable_and_a_bad_value_falls_back(monkeypatch):
    monkeypatch.setenv("CHEAPER_LAYER_BUDGET_MS", "5")
    t, _ = fresh()
    t.record("x", 6.0)
    assert t.snapshot()["layers"]["x"]["over_budget"] == 1 and t.snapshot()["budget_ms"] == 5.0
    for bad in ("", "abc", "0", "-3"):
        monkeypatch.setenv("CHEAPER_LAYER_BUDGET_MS", bad)
        assert layer_timing.budget_ms() == 200.0, bad


# ---- call_layer: the one choke point every catalog layer goes through ---------------------------------

class FakeTime:
    """perf_counter is driven by the fake layer, so 'slow' needs no sleep."""

    def __init__(self):
        self.now = 0.0

    def perf_counter(self):
        return self.now


def make_layer(fake_time, cost_s, calls, *, fail=False):
    mod = types.ModuleType("pkg.slowlayer")          # a real module: `__name__` is what call_layer keys on

    def pre_forward(body, **kw):
        calls.append(1)
        fake_time.now += cost_s
        if fail:
            raise RuntimeError("boom")
        return body, "ctx"
    mod.pre_forward = pre_forward
    return mod


@pytest.fixture()
def rig(monkeypatch):
    ft = FakeTime()
    t, clock = fresh()
    monkeypatch.setattr(layer_catalog, "time", ft)
    monkeypatch.setattr(layer_timing, "TIMING", t)
    bumps = []
    return ft, t, clock, bumps


def test_call_layer_times_every_call_under_the_layer_name(rig):
    ft, t, _, bumps = rig
    calls = []
    mod = make_layer(ft, 0.012, calls)
    body = {"messages": []}
    out, ctx = layer_catalog.call_layer(mod, body, count=bumps.append)
    assert (out, ctx) == (body, "ctx")
    s = t.snapshot()["layers"]["slowlayer"]
    assert s["calls"] == 1 and s["mean_ms"] == pytest.approx(12.0) and s["over_budget"] == 0


def test_a_layer_that_keeps_breaking_the_budget_is_skipped_and_the_request_goes_on_untouched(rig):
    ft, t, clock, bumps = rig
    calls = []
    mod = make_layer(ft, 0.5, calls)               # 500 ms a call
    body = {"messages": [{"role": "user", "content": "hi"}]}
    for _ in range(3):
        layer_catalog.call_layer(mod, body, count=bumps.append)
    assert len(calls) == 3
    out, ctx = layer_catalog.call_layer(mod, body, count=bumps.append)
    assert len(calls) == 3, "the layer ran again while it was switched off"
    assert out is body and ctx is None
    assert bumps.count("more.layer_budget_skip") == 1
    clock.t += 301.0
    layer_catalog.call_layer(mod, body, count=bumps.append)
    assert len(calls) == 4, "it never came back"


def test_a_layer_that_raises_is_still_timed_and_still_fails_open(rig):
    ft, t, _, bumps = rig
    calls = []
    mod = make_layer(ft, 0.01, calls, fail=True)
    body = {"messages": []}
    out, ctx = layer_catalog.call_layer(mod, body, count=bumps.append)
    assert out is body and ctx is None and bumps == ["more.error"]
    assert t.snapshot()["layers"]["slowlayer"]["calls"] == 1


def test_a_fault_in_the_timing_never_reaches_the_request(rig, monkeypatch):
    ft, t, _, bumps = rig

    class Broken:
        def allow(self, name):
            raise RuntimeError("tally broke")

        def record(self, name, ms):
            raise RuntimeError("tally broke")
    monkeypatch.setattr(layer_timing, "TIMING", Broken())
    calls = []
    mod = make_layer(ft, 0.001, calls)
    out, ctx = layer_catalog.call_layer(mod, {"messages": []}, count=bumps.append)
    assert ctx == "ctx" and len(calls) == 1 and bumps == []


# ---- the whole stage, and the read-only route ---------------------------------------------------------

def test_apply_more_records_the_whole_stage_even_with_every_layer_off(monkeypatch):
    t, _ = fresh()
    monkeypatch.setattr(layer_timing, "TIMING", t)
    body = {"model": "claude-haiku-5-5", "messages": []}
    out = more_layers.apply_more(body, {}, req_headers={}, session="s", model="m",
                                 record_event=lambda *a, **k: None, env={})
    assert out[0] is body
    s = t.snapshot()["layers"][layer_timing.TOTAL_NAME]
    assert s["calls"] == 1 and s["mean_ms"] is not None
    assert more_layers.apply_more.__name__ == "apply_more", "the decorator lost the function's identity"


def test_the_timing_route_is_token_gated_and_answers_the_snapshot(monkeypatch, auth_headers):
    import app as app_module
    from fastapi.testclient import TestClient
    t, _ = fresh()
    t.record("slowlayer", 12.0)
    monkeypatch.setattr(layer_timing, "TIMING", t)
    client = TestClient(app_module.app)
    assert client.get("/api/v1/layers/timing").status_code in (401, 403), "the route must require the token"
    r = client.get("/api/v1/layers/timing", headers=auth_headers)
    assert r.status_code == 200
    j = r.json()
    assert j["layers"]["slowlayer"]["calls"] == 1 and j["budget_ms"] == 200.0
