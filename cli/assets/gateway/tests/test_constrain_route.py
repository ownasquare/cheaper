"""The shadow grammar detector through the real `/v1/messages` route and the real stream sniffer.

`test_constrained_decode.py` proves the detector on text. This file proves the wiring: that the
sniffer feeds it only the text the model wrote, that a stream is relayed byte for byte whether the
layer is on or off, that the request sent upstream is never touched, that only a request that
DECLARES a grammar is watched, and that one row per watched stream reaches the ledger with
`tokens_avoided = 0`. The handlers are not patched: `rig` is the real-app fixture the seam tests use.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import constrained_decode as cd  # noqa: E402
import layers  # noqa: E402
from test_layer_seam import BODY, rig  # noqa: E402,F401  (rig is a fixture, imported by name)
from test_layer_shadow_route import ev, pieces, stream  # noqa: E402

DECLARE = {"x-cheaper-grammar": "json"}
ANSWER = 'Here is the result: {"name": "Ada", "n": [1, 2]} Hope that helps, let me know.'
# After the closing brace: " Hope that helps, let me know." has 4 + 4 + 6 + 3 + 2 + 5 = 24 non-blank characters.


@pytest.fixture(autouse=True)
def _clean_switches(tmp_path, monkeypatch):
    """No operator override file and no layer environment leaks in from the machine running the test."""
    monkeypatch.setenv("CHEAPER_FEATURES_FILE", str(tmp_path / "features.json"))
    for k in list(os.environ):
        if k.startswith("CHEAPER_LAYER"):
            monkeypatch.delenv(k, raising=False)


@pytest.fixture()
def watch(monkeypatch):
    monkeypatch.setenv(cd.ENV, "shadow")
    layers.COUNTERS.reset()
    yield
    layers.COUNTERS.reset()


def _rows(rig):
    return [(a, kw) for a, kw in rig.layer_rows if a and a[0] == "constrain"]


def _post(rig, events, headers=DECLARE, body=None):
    rig.stream = events
    return rig.post({**(body or BODY), "stream": True}, headers=headers)


def test_a_watched_stream_is_relayed_byte_for_byte_and_the_request_is_unchanged(rig, watch):
    rig.off()
    events = stream(pieces(ANSWER, 11))
    r = _post(rig, events)
    assert r.content == b"".join(events)
    up = rig.sent[0]
    assert up.content == json.dumps({**BODY, "stream": True, "model": r.headers["x-router-model"]}).encode()
    assert "x-cheaper-grammar" not in up.headers and "anthropic-beta" not in up.headers


def test_a_closed_value_followed_by_text_writes_one_would_fire_row_with_nothing_avoided(rig, watch):
    rig.off()
    _post(rig, stream(pieces(ANSWER, 11), out_tokens=60))
    (args, kw), = _rows(rig)
    d = kw["detail"]
    assert kw["tokens_avoided"] == 0 and kw["basis"] == "shadow_estimate"
    assert kw["request_id"] == "req_seam" and kw["session"] == "sess-1"
    assert (d["status"], d["grammar"], d["source"], d["via"]) == ("would_fire", "json", "header", "live")
    assert d["chars_total"] == len(ANSWER) and d["output_tokens"] == 60
    assert d["chars_after"] == 24 and d["tokens_after_est"] == 6          # 24 // 4
    assert "would_avoid_usd_est" in d
    assert layers.COUNTERS.snapshot()["constrain.would_fire"] == 1


def test_a_value_with_nothing_after_it_is_no_fire(rig, watch):
    rig.off()
    _post(rig, stream(pieces('{"a": 1}')))
    (_, kw), = _rows(rig)
    assert (kw["detail"]["status"], kw["detail"]["reason"]) == ("no_fire", "value_closed_then_end")


def test_a_json_schema_output_config_declares_the_grammar_with_no_header(rig, watch):
    rig.off()
    body = {**BODY, "output_config": {"format": {"type": "json_schema", "schema": {"type": "object"}}}}
    _post(rig, stream(pieces(ANSWER)), headers=None, body=body)
    (_, kw), = _rows(rig)
    assert kw["detail"]["source"] == "output_config" and kw["detail"]["status"] == "would_fire"


def test_a_tool_use_block_skips_the_stream_and_thinking_text_is_never_fed(rig, watch):
    rig.off()
    _post(rig, stream(pieces(ANSWER),
                      blocks=[{"type": "tool_use", "id": "toolu_1", "name": "Read", "input": {}}]))
    (_, kw), = _rows(rig)
    assert (kw["detail"]["status"], kw["detail"]["reason"]) == ("skipped", "tool_use")
    rig.layer_rows.clear()
    events = stream(pieces("no structure here"), blocks=[{"type": "thinking", "thinking": ""}])
    events.insert(2, ev("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {
        "type": "thinking_delta", "thinking": ANSWER}}))        # JSON in the THINKING, not the answer
    _post(rig, events)
    (_, kw), = _rows(rig)
    assert (kw["detail"]["status"], kw["detail"]["reason"]) == ("no_fire", "no_value")
    assert kw["detail"]["chars_total"] == len("no structure here")


def test_a_stream_that_never_reaches_message_stop_is_incomplete(rig, watch):
    rig.off()
    _post(rig, stream(pieces(ANSWER), stop=False))
    (_, kw), = _rows(rig)
    assert kw["detail"]["status"] == "incomplete" and kw["detail"]["tokens_after_est"] is None


# ---- when it does not run ---------------------------------------------------

def test_a_request_that_declares_no_grammar_is_counted_and_never_watched(rig, watch):
    rig.off()
    events = stream(pieces(ANSWER))
    r = _post(rig, events, headers=None)
    assert r.content == b"".join(events) and _rows(rig) == []
    assert layers.COUNTERS.snapshot()["constrain.no_grammar"] == 1


def test_a_request_that_does_not_stream_writes_no_row(rig, watch):
    rig.off()
    rig.post(BODY, headers=DECLARE)
    assert _rows(rig) == []
    assert layers.COUNTERS.snapshot()["constrain.not_streaming"] == 1


def test_with_the_layer_off_nothing_is_read_counted_or_written(rig):
    rig.off()
    layers.COUNTERS.reset()
    events = stream(pieces(ANSWER))
    r = _post(rig, events)
    assert r.content == b"".join(events) and _rows(rig) == []
    assert not any(k.startswith("constrain.") for k in layers.COUNTERS.snapshot())


def test_the_per_request_kill_header_turns_it_off(rig, watch):
    rig.off()
    _post(rig, stream(pieces(ANSWER)), headers={**DECLARE, "x-cheaper-layers-off": "constrain"})
    assert _rows(rig) == []


# ---- it coexists, and a fault in it cannot reach the caller -----------------

def test_with_the_sentinel_both_rows_are_written_and_the_routing_row_once(rig, watch, monkeypatch):
    monkeypatch.setattr(layers, "SHADOW_CFG", layers.ShadowConfig(enabled=True))
    rig.off()
    _post(rig, stream(pieces(ANSWER)))
    assert [a[0] for a, _ in rig.layer_rows] == ["terminate_shadow", "constrain"]
    assert len(rig.routing_rows) == 1


def test_a_failing_ledger_write_cannot_stop_the_routing_row_or_the_stream(rig, watch, monkeypatch):
    rig.off()

    def boom(*a, **kw):
        raise RuntimeError("layer ledger down")
    monkeypatch.setattr(rig.app.METRICS, "record_layer_event", boom)
    events = stream(pieces(ANSWER))
    r = _post(rig, events)
    assert r.content == b"".join(events) and len(rig.routing_rows) == 1
    assert layers.COUNTERS.snapshot()["constrain.record_error"] == 1


def _usage_row_ok(rig):
    row, = rig.routing_rows
    assert row["in_tokens"] == 5 and row["out_tokens"] == 60 and row["usage_source"] == "body"


def test_an_observer_that_raises_while_reading_the_stream_cannot_touch_the_relay_or_the_usage(rig, watch, monkeypatch):
    rig.off()

    def boom(self, *a, **kw):
        raise RuntimeError("observer fault")
    monkeypatch.setattr(cd.ConstrainShadow, "feed", boom)
    monkeypatch.setattr(cd.ConstrainShadow, "mark_complete", boom)
    events = stream(pieces(ANSWER, 11), out_tokens=60)
    r = _post(rig, events)
    assert r.status_code == 200 and r.content == b"".join(events)
    _usage_row_ok(rig)


def test_an_observer_whose_result_raises_still_gives_the_caller_its_stream_and_its_routing_row(rig, watch, monkeypatch):
    rig.off()

    def boom(self, *a, **kw):
        raise RuntimeError("observer fault")
    monkeypatch.setattr(cd.ConstrainShadow, "result", boom)
    events = stream(pieces(ANSWER, 11), out_tokens=60)
    r = _post(rig, events)
    assert r.content == b"".join(events)
    _usage_row_ok(rig)
    assert _rows(rig) == []            # no result, so the completion hook writes nothing


def test_a_plan_that_raises_leaves_the_request_unwatched_and_the_stream_whole(rig, watch, monkeypatch):
    rig.off()

    def boom(*a, **kw):
        raise RuntimeError("plan fault")
    monkeypatch.setattr(cd, "plan", boom)
    events = stream(pieces(ANSWER, 11), out_tokens=60)
    r = _post(rig, events)
    assert r.status_code == 200 and r.content == b"".join(events)
    _usage_row_ok(rig)
    assert _rows(rig) == []


def test_a_completion_hook_that_raises_cannot_stop_the_routing_row(rig, watch, monkeypatch):
    rig.off()

    def boom(*a, **kw):
        raise RuntimeError("hook fault")
    real = cd.plan
    monkeypatch.setattr(cd, "plan", lambda *a, **kw: (real(*a, **kw)[0], boom))
    r = _post(rig, stream(pieces(ANSWER, 11), out_tokens=60))
    assert r.status_code == 200
    _usage_row_ok(rig)


def test_with_the_layer_off_the_upstream_request_and_the_relayed_stream_equal_what_the_layer_free_gateway_sends(rig, monkeypatch):
    """Off is a true no-op: same upstream bytes and same response bytes as the same request with shadow on and
    no grammar declared (the observer is never built), and no `constrain` event or counter."""
    rig.off()
    layers.COUNTERS.reset()
    events = stream(pieces(ANSWER, 11))
    r_off = _post(rig, events)
    up_off = rig.sent[-1].content
    assert r_off.content == b"".join(events) and up_off == json.dumps(
        {**BODY, "stream": True, "model": r_off.headers["x-router-model"]}).encode()
    assert _rows(rig) == [] and not any(k.startswith("constrain.") for k in layers.COUNTERS.snapshot())
    monkeypatch.setenv(cd.ENV, "shadow")
    r_on = _post(rig, events, headers=None)         # shadow, but no grammar declared: not watched
    assert r_on.content == r_off.content and rig.sent[-1].content == up_off and _rows(rig) == []
