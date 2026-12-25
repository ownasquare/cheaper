"""reach_probe (specs/002-feature-evaluation, T013): every request gets one outcome per feature, and a planted feature
that never acts gives a full count of its one reason. Sandbox gateway and strict stand-in on loopback only."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import reach_probe as R  # noqa: E402

TURNS = 5
KW = dict(turns=TURNS, tokens=8_000)


def test_a_planted_feature_that_never_acts_gives_a_full_count_of_its_one_reason():
    """The plant sits where `hoist` sits, inside the real gateway, so it is counted the way the features are."""
    got = R.run_shape("anthropic_plain", "session", plant="never", **KW)
    assert got["requests"] == TURNS
    assert dict(got["hoist"]) == {"planted_never": TURNS}
    assert "planted_never" not in got["delta"] and sum(got["delta"].values()) == TURNS


def test_the_session_id_reaches_the_features_only_in_the_session_arm():
    today = R.run_shape("anthropic_plain", "today", **KW)
    passed = R.run_shape("anthropic_plain", "session", **KW)
    for feature in R.FEATURES:
        assert dict(today[feature]) == {"no_session": TURNS}
        assert "no_session" not in passed[feature] and passed[feature]["first_call"] == 1


def test_a_route_that_never_calls_the_stage_is_told_apart():
    got = R.run_shape("openai_chat", "session", **KW)
    for feature in R.FEATURES:
        assert dict(got[feature]) == {R.ROUTE: TURNS}


def test_one_outcome_per_request_or_the_run_stops():
    row = {"path": "/v1/messages", "stage": True, "trim_active": False, "errors": 0, "own": {}}
    with pytest.raises(R.ProbeError):
        R.outcome(row, "hoist")                                  # the stage ran and left no trace
    with pytest.raises(R.ProbeError):
        R.outcome({**row, "errors": 1, "own": {"hoist": "acted"}}, "hoist")   # a gateway fault is not a reason
    with pytest.raises(R.ProbeError):
        R.outcome({**row, "own": {"hoist": None}}, "hoist")      # switched off would read as "never acts"
    assert R.outcome({**row, "trim_active": True}, "hoist") == R.TRIM
    assert R.outcome({**row, "stage": False}, "delta") == R.ROUTE


def test_the_arms_change_only_what_they_name():
    claude = {"path": "/v1/messages", "headers": {"x-claude-code-session-id": "s"},
              "body": {"messages": [], "context_management": {}}}
    plain = {"path": "/v1/messages", "headers": {}, "body": {"messages": []}}
    assert R.adapt(claude, "today", "x") == claude
    assert R.adapt(claude, "session", "x") == claude             # Claude Code already sends its id
    assert R.adapt(claude, "today_no_edits", "x")["body"] == {"messages": []}
    assert R.adapt(plain, "session", "x")["headers"] == {"x-session-id": "x"}
    assert "context_management" in claude["body"] and plain["headers"] == {}
