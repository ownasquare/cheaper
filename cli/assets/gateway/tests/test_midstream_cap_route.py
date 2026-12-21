"""midstream_cap through the real `/v1/messages` route, the real stream sniffer and the real sentinel.

`test_midstream_cap_seam.py` drives `apply_more` with a hand-made `usage` dict. This file proves the
claim that makes the layer work without an `app.py` edit: the dict `_forward` hands its completion
callback carries the sentinel's result all the way to `_more_done`. Only the upstream and the two
ledger writes are replaced (the `rig` fixture).
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import layers  # noqa: E402
import more_layers  # noqa: E402
from test_layer_seam import BODY, rig  # noqa: E402,F401  (rig is a fixture, imported by name)
from test_layer_shadow_route import STABLE_ANSWER, pieces, shadow, stream  # noqa: E402,F401

SUMMARIZE = {"model": "claude-opus-4-6", "max_tokens": 8, "stream": True,
             "messages": [{"role": "user", "content": "Please summarize this report."}]}


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("CHEAPER_FEATURES_FILE", str(tmp_path / "features.json"))
    for k in list(os.environ):
        if k.startswith("CHEAPER_LAYER"):
            monkeypatch.delenv(k, raising=False)
    more_layers.COUNTERS.reset()
    yield
    more_layers.COUNTERS.reset()


def cap_rows(rig):
    return [kw for a, kw in rig.layer_rows if a and a[0] == "midstream_cap"]


def post(rig, body=SUMMARIZE, headers=None):
    rig.off()
    rig.stream = stream(pieces(STABLE_ANSWER), out_tokens=400)
    return rig.post(body, headers=headers)


@pytest.mark.parametrize("mode", ["shadow", "on"])
def test_a_tool_free_summarize_stream_writes_one_zero_saving_row_and_is_relayed_untouched(
        rig, shadow, monkeypatch, mode):
    monkeypatch.setenv("CHEAPER_LAYER_MIDSTREAM_CAP", mode)
    r = post(rig)
    assert r.content == b"".join(stream(pieces(STABLE_ANSWER), out_tokens=400))      # byte for byte
    assert rig.sent[0].content == json.dumps({**SUMMARIZE, "model": r.headers["x-router-model"]}).encode()
    (kw,) = cap_rows(rig)
    d = kw["detail"]
    assert kw["tokens_avoided"] == 0 and kw["basis"] == "shadow_estimate"
    assert kw["request_id"] == "req_seam" and kw["session"] == "sess-1"
    assert d["status"] == "would_fire" and d["task_class"] == "summarize" and d["mode"] == mode
    assert d["output_tokens"] == 400 and d["tokens_after_est"] == d["chars_after"] // 4 > 0
    both = [a[0] for a, _ in rig.layer_rows]
    assert sorted(both) == ["midstream_cap", "terminate_shadow"] and len(rig.routing_rows) == 1


def test_the_population_differs_from_the_sentinel_a_request_with_tools_is_not_recorded(rig, shadow, monkeypatch):
    monkeypatch.setenv("CHEAPER_LAYER_MIDSTREAM_CAP", "shadow")
    post(rig, {**BODY, "stream": True})                      # BODY carries tools: the sentinel still watches it
    assert [a[0] for a, _ in rig.layer_rows] == ["terminate_shadow"] and cap_rows(rig) == []
    assert more_layers.COUNTERS.snapshot() == {"midstream_cap.skip:has_tools": 1}


def test_without_the_sentinel_it_records_nothing_and_counts_why(rig, monkeypatch):
    monkeypatch.setattr(layers, "SHADOW_CFG", layers.ShadowConfig(enabled=False))
    monkeypatch.setenv("CHEAPER_LAYER_MIDSTREAM_CAP", "shadow")
    post(rig)
    assert rig.layer_rows == [] and len(rig.routing_rows) == 1
    assert more_layers.COUNTERS.snapshot() == {"midstream_cap.watch": 1, "midstream_cap.skip:no_sentinel": 1}


def test_off_by_default_and_the_per_request_kill_switch_write_no_row(rig, shadow, monkeypatch):
    post(rig)
    assert cap_rows(rig) == [] and more_layers.COUNTERS.snapshot() == {}
    monkeypatch.setenv("CHEAPER_LAYER_MIDSTREAM_CAP", "shadow")
    rig.layer_rows.clear()
    post(rig, headers={"x-cheaper-layers-off": "midstream_cap"})
    assert cap_rows(rig) == [] and more_layers.COUNTERS.snapshot() == {}


def test_a_failing_ledger_write_cannot_stop_the_stream_or_the_routing_row(rig, shadow, monkeypatch):
    monkeypatch.setenv("CHEAPER_LAYER_MIDSTREAM_CAP", "shadow")

    def boom(*a, **kw):
        raise RuntimeError("layer ledger down")
    monkeypatch.setattr(rig.app.METRICS, "record_layer_event", boom)
    r = post(rig)
    assert r.content == b"".join(stream(pieces(STABLE_ANSWER), out_tokens=400)) and len(rig.routing_rows) == 1
    assert more_layers.COUNTERS.snapshot().get("midstream_cap.record_error") == 1
