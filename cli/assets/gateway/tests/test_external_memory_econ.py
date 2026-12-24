"""external_memory: the cache arithmetic, and the latency budget (spec: no layer adds more than 200 ms p95)."""

import json
import time

import pytest

import external_memory as em
import layer_kit as lk
from memory_fixtures import ON, RATIO, U, body, register, tool_result, tool_use

OPUS55 = {"in": 4.0, "cacheRead": 0.2, "cacheWrite": 5.0, "cacheWrite1h": 8.0}


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    register(monkeypatch)
    yield
    em.reset_default_store()


def test_net_saving_matches_the_hand_calculation():
    r = em.net_saving(cleared_tokens=20_000, tail_tokens=40_000, block_tokens=500, calls=100, rates=OPUS55)
    assert r["per_call"] == pytest.approx((20_000 * 0.2 - 500 * 4.0) / 1e6)          # 0.002
    assert r["one_time"] == pytest.approx(40_000 * (5.0 - 0.2) / 1e6)                # 0.192
    assert r["net"] == pytest.approx(100 * 0.002 - 0.192)                            # 0.008
    assert r["break_even_calls"] == pytest.approx(96.0)
    assert r["memory_cost_per_call"] == pytest.approx(0.002)


def test_without_memory_the_break_even_is_24_t_over_c_on_5_5_prices():
    r = em.net_saving(cleared_tokens=20_000, tail_tokens=40_000, block_tokens=0, calls=48, rates=OPUS55)
    assert r["break_even_calls"] == pytest.approx(24 * 40_000 / 20_000)
    assert r["net"] == pytest.approx(0.0, abs=1e-12)


def test_a_block_that_outweighs_the_clear_never_breaks_even():
    r = em.net_saving(cleared_tokens=20_000, tail_tokens=40_000, block_tokens=1_000, calls=10_000, rates=OPUS55)
    assert r["per_call"] == pytest.approx(0.0) and r["break_even_calls"] is None and r["net"] < 0
    r2 = em.net_saving(cleared_tokens=20_000, tail_tokens=40_000, block_tokens=2_000, calls=10, rates=OPUS55)
    assert r2["per_call"] < 0 and r2["break_even_calls"] is None


def test_the_one_hour_write_is_priced_when_asked():
    a = em.net_saving(cleared_tokens=20_000, tail_tokens=40_000, block_tokens=0, calls=1, rates=OPUS55)
    b = em.net_saving(cleared_tokens=20_000, tail_tokens=40_000, block_tokens=0, calls=1, rates=OPUS55,
                      write="cacheWrite1h")
    assert b["one_time"] > a["one_time"]


def test_the_price_ratio_comes_from_the_catalog_and_falls_back_to_the_default():
    ratio, basis = em.read_over_in_for("claude-opus-5-5")
    assert basis == "catalog" and 0.0 < ratio <= 1.0
    assert em.read_over_in_for("no-such-model-xyz") == (em.DEFAULT_READ_OVER_IN, "default")


def _big_body(n_msgs=300, chunk=8_000):
    msgs = []
    for i in range(n_msgs // 3):
        msgs += [U(f"turn {i} " + "context words and details " * (chunk // 26) + f" Never edit mod{i}.py."),
                 tool_use(f"t{i}", "Read", file_path=f"src/mod{i}.py"),
                 tool_result(f"t{i}", "line of output\n" * (chunk // 15) + ("ValueError: x\n" if i % 7 == 0 else ""))]
    return body([*msgs, U("update mod3.py")])


def test_p95_overhead_on_a_1_5mb_conversation_is_inside_the_200ms_budget():
    b = _big_body()
    size = len(json.dumps(b))
    assert size > 1_300_000
    cold, warm = [], []
    for i in range(24):
        st = em.RamStore()
        t0 = time.perf_counter()
        em.pre_forward(b, env=ON, session=f"c{i}", store=st, read_over_in=RATIO)      # first sight
        cold.append((time.perf_counter() - t0) * 1000)
    st = em.RamStore()
    for _ in range(8):                                  # catch up on the history before timing steady state
        em.pre_forward(b, env=ON, session="w", store=st, read_over_in=RATIO)
    assert not st.state(em.session_key("w", b, allow_anchor=False)[0]).partial
    for _ in range(24):
        t0 = time.perf_counter()
        em.pre_forward(b, env=ON, session="w", store=st, read_over_in=RATIO)
        warm.append((time.perf_counter() - t0) * 1000)
    assert len(cold) == 24 and len(warm) == 24
    print(f"external_memory latency, {size} byte body: cold p95 {lk.p95(cold):.1f} ms, warm p95 {lk.p95(warm):.2f} ms")
    assert lk.p95(cold) < lk.LATENCY_BUDGET_MS
    assert lk.p95(warm) < lk.LATENCY_BUDGET_MS / 10


def test_p95_with_the_disk_mirror_on_is_inside_the_budget_too(tmp_path):
    b = _big_body(n_msgs=150)
    times = []
    for i in range(12):
        st = em.RamStore(mirror=em.DiskMirror(str(tmp_path / f"m{i}.db")))
        t0 = time.perf_counter()
        em.pre_forward(b, env=ON, session=f"d{i}", store=st, read_over_in=RATIO)
        times.append((time.perf_counter() - t0) * 1000)
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS
