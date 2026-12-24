"""nonllm_compress through the seam (more_layers.apply_more): rows, counters, order, latency."""

import json

import delta_context
import hoist
import layer_kit as lk
from ci_budget import latency_budget_ms
import more_layers as ml
import prefetch
import nonllm_compress as nc
import nonllm_text as nt
import pytest
from nonllm_fixtures import UNCHECKED_MODEL, big, conv, fresh_states, step

HDRS = {"x-api-key": "t"}
ON = {"CHEAPER_LAYER_NONLLM_COMPRESS": "on"}
SHADOW = {"CHEAPER_LAYER_NONLLM_COMPRESS": "shadow"}
USAGE = {"status": 200, "usage_source": "body", "request_id": "req_1", "input_tokens": 50,
         "output_tokens": 10, "cache_read": 3000, "cache_create_5m": 0, "cache_create_1h": 0}


class Rows:
    def __init__(self):
        self.rows = []

    def __call__(self, layer, **kw):
        self.rows.append((layer, kw))


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    fresh_states(monkeypatch)
    for mod in (hoist, delta_context, prefetch):           # the cache layers keep process-wide trackers
        monkeypatch.setattr(mod, "_DEFAULT", None)
    ml.COUNTERS.reset()
    yield
    ml.COUNTERS.reset()


def call(body, env, **kw):
    rows = Rows()
    out, h, done = ml.apply_more(body, HDRS, req_headers={}, session="s", model=UNCHECKED_MODEL,
                                 record_event=rows, env=env, **kw)
    return out, done, rows


def text_of(out, mi):
    return out["messages"][mi]["content"][0]["content"]


def test_on_shortens_and_writes_one_labelled_estimate_row_after_the_usage_arrives():
    out, done, rows = call(conv(step("t1")), ON)
    assert "cheaper nonllm_compress" in text_of(out, 2) and rows.rows == []
    done(USAGE)
    (layer, kw), = rows.rows
    saved = len(big(tag="t1")) - len(text_of(out, 2))
    assert layer == "nonllm_compress" and kw["basis"] == nc.BASIS == "gross_est_chars_div_4"
    assert kw["detail"]["gross"] is True and kw["detail"]["misses"] == 0
    assert kw["tokens_avoided"] == saved // 4 and kw["tokens_spent"] == 0 and kw["token_class"] == "in_tok"
    assert kw["request_id"] == "req_1" and kw["detail"]["by_tool"] == {"Bash": 1}
    assert kw["detail"]["version"] == nt.VERSION
    assert ml.COUNTERS.snapshot()["nonllm_compress.apply"] == 1


def test_a_block_decided_earlier_is_valued_at_the_cache_read_rate_only_when_the_provider_read_the_cache():
    call(conv(step("t1")), ON)
    out, done, rows = call(conv(step("t1"), step("t2")), ON)
    done(USAGE)
    old = len(big(tag="t1")) - len(text_of(out, 2))
    new = len(big(tag="t2")) - len(text_of(out, 4))
    kw = rows.rows[0][1]
    assert kw["tokens_avoided"] == new // 4 + int((old // 4) * 0.1) and kw["detail"]["weight"] == 0.1
    out2, done2, rows2 = call(conv(step("t1"), step("t2")), ON)
    done2({**USAGE, "cache_read": 0, "request_id": "req_2"})
    assert rows2.rows[0][1]["detail"]["weight"] == 1.0
    assert rows2.rows[0][1]["tokens_avoided"] == (old + new) // 4, "both decided earlier, no cache read: full weight"


def test_shadow_writes_no_saving_row_and_keeps_the_would_have_numbers_in_the_counters():
    b = conv(step("t1"))
    out, done, rows = call(b, SHADOW)
    assert out is b
    done(USAGE)
    snap = ml.COUNTERS.snapshot()
    assert rows.rows == [] and snap["nonllm_compress.sum.est_tokens_would_avoid"] > 0
    assert snap["nonllm_compress.shadow"] == 1 and snap["nonllm_compress.observe"] == 1


def test_unreported_usage_writes_no_row_unknown_stays_unknown():
    out, done, rows = call(conv(step("t1")), ON)
    done({**USAGE, "usage_source": "estimate"})
    done({**USAGE, "status": 500})
    assert rows.rows == [] and ml.COUNTERS.snapshot()["more.usage_unreported"] == 2


def test_a_request_with_nothing_to_shorten_writes_nothing():
    out, done, rows = call(conv(step("t1", text="short")), ON)
    done(USAGE)
    snap = ml.COUNTERS.snapshot()
    assert rows.rows == [] and snap.get("nonllm_compress.observe") is None
    assert snap["nonllm_compress.skip:nothing_eligible"] == 1 and snap.get("nonllm_compress.apply") is None


def test_with_the_cache_layers_also_on_their_markers_survive_and_the_result_is_still_shortened():
    env = {**ON, "CHEAPER_LAYER_HOIST": "on", "CHEAPER_LAYER_DELTA": "on"}
    sysb = [{"type": "text", "text": "S" * 6000}]
    call(conv(step("t1"), step("t2"), system=sysb), env)
    out, _, _ = call(conv(step("t1"), step("t2"), step("t3"), system=sysb), env)
    assert "cheaper nonllm_compress" in text_of(out, 6)
    assert "cache_control" in json.dumps(out), "the cache layers still placed their breakpoint"


def test_a_context_management_edit_stands_the_layer_down_inside_the_seam_too():
    b = conv(step("t1"), context_management={"edits": [{"type": "clear_tool_uses_20250919"}]})
    out, done, rows = call(b, ON)
    assert "cheaper nonllm_compress" not in json.dumps(out)
    assert ml.COUNTERS.snapshot().get("nonllm_compress.skip:context_management") == 1


def test_a_fault_in_the_layer_is_counted_and_the_request_is_untouched(monkeypatch):
    monkeypatch.setattr(nc, "pre_forward", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    b = conv(step("t1"))
    out, done, rows = call(b, ON)
    assert out is b and ml.COUNTERS.snapshot()["more.error"] == 1


def test_the_added_time_on_a_long_conversation_stays_inside_half_the_two_hundred_millisecond_budget():
    steps = [step(f"t{i}") for i in range(1, 41)]
    times, last = [], None
    for k in range(10, 41):
        sink = type("S", (), {"events": [], "record": lambda self, ev: self.events.append(ev)})()
        _, last = nc.pre_forward(conv(*steps[:k]), sink=sink, env=ON, model=UNCHECKED_MODEL)
        times.append(sink.events[0].overhead_ms)
    assert last.plan.n_hist >= 20, "the layer really re-shortened 20 or more history blocks per request"
    assert lk.p95(times) < latency_budget_ms() / 2, lk.p95(times)
