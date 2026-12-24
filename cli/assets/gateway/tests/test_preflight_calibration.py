"""preflight_budget calibration: the estimate paired with the provider's prompt tokens (spec 003 R3, AC5).

Sums are computed by hand: PROMPT is 700 'a' characters, so the estimate is int(700 / 3.5) = 200 tokens.
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

import layer_kit as lk
import more_layers as ml
import preflight_budget as pb

SCRIPT = Path(__file__).resolve().parents[4] / "scripts" / "preflight_calibration.py"
MODEL = "claude-sonnet-5-5"
PROMPT = "a" * 700
ENV = "CHEAPER_LAYER_PREFLIGHT_BUDGET"


def body(model=MODEL, content=PROMPT, **extra):
    return dict({"model": model, "max_tokens": 64, "messages": [{"role": "user", "content": content}]}, **extra)


def usage(**kw):
    return dict({"status": 200, "usage_source": "body", "input_tokens": 50, "cache_read": 100,
                 "cache_create_5m": 30, "cache_create_1h": 20}, **kw)


def run(b, u, mode="shadow", **kw):
    sink = lk.MemorySink()
    out, ctx = pb.pre_forward(b, sink=sink, env={ENV: mode}, **kw)
    del sink.events[:]
    pb.post_usage(ctx, u, sink=sink)
    return out, sink.events


def test_sums_are_hand_computed_and_the_body_is_the_callers_own():
    b = body()
    snap = copy.deepcopy(b)
    out, events = run(b, usage())            # actual = 50 + 100 + 30 + 20 = 200, ratio 100%
    assert out is b and b == snap
    (ev,) = events
    assert (ev.action, ev.applied, ev.est_tokens_avoided) == ("observe", False, None)
    assert ev.detail == {"sums": {"sonnet.n": 1, "sonnet.est": 200, "sonnet.actual": 200, "sonnet.ratio_95_105": 1}}
    assert all(type(v) is int for v in ev.detail["sums"].values())
    assert "aaaa" not in json.dumps(ev.to_dict())


@pytest.mark.parametrize("actual,bucket", [(500, "lt50"), (400, "50_80"), (250, "80_95"), (210, "95_105"),
                                           (190, "105_125"), (160, "ge125")])
def test_ratio_bucket_edges(actual, bucket):
    _, (ev,) = run(body(), {"input_tokens": actual})
    assert ev.detail["sums"]["sonnet.ratio_" + bucket] == 1


@pytest.mark.parametrize("model,family", [("claude-opus-5-6", "opus"), ("claude-haiku-5-5-20260101", "haiku"),
                                          ("claude-fable-5-2", "fable"), ("mystery-model-9", "other")])
def test_family_is_a_closed_set_and_an_unknown_model_keeps_its_estimate(model, family):
    b = body(model=model)
    sink = lk.MemorySink()
    _, ctx = pb.pre_forward(b, sink=sink, env={ENV: "shadow"})
    assert ctx.advice.detail["estimated_tokens"] == 200
    if family == "other":
        assert ctx.advice.skip == "unknown_model" and sink.events[0].detail["estimated_tokens"] == 200
    pb.post_usage(ctx, usage(), sink=sink)
    assert sink.events[-1].detail["sums"][family + ".n"] == 1


@pytest.mark.parametrize("u", [None, {}, {"input_tokens": None}, {"input_tokens": "9"}, {"input_tokens": True},
                               {"input_tokens": -1}, {"input_tokens": 0}, usage(cache_read="9"),
                               usage(status=500), usage(usage_source="estimate")])
def test_missing_or_bad_usage_records_nothing(u):
    assert run(body(), u)[1] == []


def test_absent_cache_keys_count_as_zero():
    _, (ev,) = run(body(), {"input_tokens": 200, "cache_read": None})
    assert ev.detail["sums"]["sonnet.actual"] == 200


IMAGE = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "x"}}


@pytest.mark.parametrize("content", [
    [{"type": "text", "text": PROMPT}, IMAGE],
    [{"type": "text", "text": PROMPT}, {"type": "document", "source": {}}],
    [{"type": "text", "text": PROMPT}, {"type": "tool_result", "tool_use_id": "t", "content": [IMAGE]}],
])
def test_a_request_with_an_image_or_document_is_not_calibrated(content):
    assert run(body(content=content), usage())[1] == []


def test_off_and_unreadable_requests_record_nothing():
    out, events = run(body(), usage(), mode="off")
    assert events == []
    assert run(body(), usage(), headers={"x-cheaper-literal": "1"})[1] == []
    assert run(body(), usage(), provider="openai")[1] == []


def test_script_reads_the_events_the_gateway_really_counts(tmp_path, monkeypatch):
    monkeypatch.setattr(ml, "COUNTERS", type(ml.COUNTERS)())
    rows = []
    sink = ml._Sink(lambda *a, **k: rows.append(a), MODEL, "")
    for actual in (200, 400):
        _, ctx = pb.pre_forward(body(), sink=sink, env={ENV: "shadow"})
        pb.post_usage(ctx, {"input_tokens": actual}, sink=sink)
    assert rows == []                          # calibration is counts only, never a ledger row
    saved = tmp_path / "layers.json"
    saved.write_text(json.dumps({"counters": {"trim": {}, "more": ml.COUNTERS.snapshot()}}))
    done = subprocess.run([sys.executable, str(SCRIPT), str(saved)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    line = [ln for ln in done.stdout.splitlines() if ln.startswith("sonnet")]
    assert line and line[0].split() == ["sonnet", "2", "0.667", "0", "1", "0", "1", "0", "0"]


def test_script_says_when_there_is_nothing(tmp_path):
    saved = tmp_path / "layers.json"
    saved.write_text(json.dumps({"counters": {"more": {}}}))
    done = subprocess.run([sys.executable, str(SCRIPT), str(saved)], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0 and "no calibration samples" in done.stdout


@pytest.mark.xfail(strict=True, reason="more_layers keeps a post_usage ctx only for layer_catalog.ADOPTED layers; "
                                       "preflight_budget is not adopted, and spec 003 T4 does not include that file")
def test_the_gateway_stage_calls_the_calibration(monkeypatch):
    monkeypatch.setattr(ml, "COUNTERS", type(ml.COUNTERS)())
    _, _, done = ml.apply_more(body(), {}, req_headers={}, session="", model=MODEL,
                               record_event=lambda *a, **k: None, env={ENV: "shadow"})
    done(usage())
    assert ml.COUNTERS.snapshot().get("preflight_budget.sum.sonnet.n") == 1
