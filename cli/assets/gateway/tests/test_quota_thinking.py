"""The quota soft-stop hint must never break a thinking conversation.

The hint is added to one request only: the client never saw it, so the next request resends that turn without it,
and a thinking block signed over the hinted turn is then refused (the failure `budget` had; output_budget.py).
These runs go through the real gateway into the strict stand-in provider, which refuses exactly that. The
stand-in sends no rate-limit headers, so the low headroom is put in place of what the tracker would have read.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "app"))

import conftest  # noqa: E402,F401
import pytest  # noqa: E402

import layer_kit as lk  # noqa: E402
import quota_scheduler as qs  # noqa: E402
import test_every_feature_conformance as C  # noqa: E402

SHORT = next(v for v in C.VARIANT_LIST if v["name"] == "short_questions")     # no tools, so quota may act
STEM = qs.SOFT_STOP_STEM.encode()


def _tracker() -> qs.HeadroomTracker:
    tracker = qs.HeadroomTracker()
    tracker.snapshot = lambda key="", now=None: qs.Headroom(True, 0.075, "output-tokens", None, None, 200,
                                                             time.time(), time.time() + 3600)
    return tracker


@pytest.fixture()
def lab(monkeypatch, tmp_path):
    low = qs.Headroom(True, 0.075, "output-tokens", None, None, 200, time.time(), time.time() + 3600)
    monkeypatch.setattr(qs.TRACKER, "snapshot", lambda key="", now=None: low)
    bench = C.Lab(monkeypatch, tmp_path)
    yield bench
    bench.close()


def _hinted(run: dict) -> int:
    return sum(1 for _path, content, _headers in run["sent"] if STEM in content)


def test_a_thinking_conversation_stays_accepted_when_headroom_is_low(lab):
    run = lab.run("thinking", "quota", "on", SHORT)
    assert run["landed"]
    assert (run["statuses"], run["refusals"]) == ([200, 200, 200], [])
    assert _hinted(run) == 0
    assert run["delta"].get("quota.skip:thinking") == 3


def test_the_control_without_thinking_is_still_hinted(lab):
    """Proves the stand-in run reaches the hint, so the run above is not passing because the layer never acted."""
    run = lab.run("plain", "quota", "on", SHORT)
    assert run["statuses"] == [200, 200, 200] and not run["refusals"]
    assert _hinted(run) == 3 and run["delta"].get("quota.apply") == 3


SIGNED = {"type": "thinking", "thinking": "t", "signature": "sig"}
ASK = {"role": "user", "content": "Explain closures."}
HISTORY = [{"role": "user", "content": "Explain recursion."},
           {"role": "assistant", "content": [SIGNED, {"type": "text", "text": "Yes."}]}, ASK]


@pytest.mark.parametrize("extra,why", [
    ({"model": "claude-haiku-4-5", "thinking": {"type": "enabled", "budget_tokens": 1024}}, "thinking"),
    ({"model": "claude-haiku-4-5", "thinking": {"type": "adaptive"}}, "thinking"),
    ({"model": "claude-haiku-4-5", "thinking": {"type": "disabled"}, "messages": HISTORY}, "thinking"),
    ({"model": "claude-haiku-5-5"}, "thinking_checked_model"),       # thinks without being asked
])
def test_the_soft_stop_stands_down_and_counts_why(extra, why):
    body = {"max_tokens": 1024, "messages": [ASK], **extra}
    sink = lk.MemorySink()
    out, ctx = qs.pre_forward(body, session="s", sink=sink, env={"CHEAPER_LAYER_QUOTA": "on"},
                              tracker=_tracker(), model=body["model"])
    [event] = sink.events
    assert out is body and not ctx.applied
    assert (event.action, event.detail["soft_stop_skip"]) == ("skip:" + why, why)
