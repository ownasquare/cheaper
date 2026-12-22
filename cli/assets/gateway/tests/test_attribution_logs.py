"""The opt-in gateway fields the branding survey asked for: normalized harness, effort sent vs applied, provider from the
model id, and "model pick unknown". Default off, so every existing log row and export is unchanged."""
import os
import sqlite3
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import attribution_logs as al  # noqa: E402
from metrics import Metrics  # noqa: E402


@pytest.mark.parametrize("model,vendor", [
    ("claude-opus-4-6", "anthropic"), ("gpt-5", "openai"), ("mistral-large-latest", "mistral"),
    ("kimi-k2.6", "moonshot"), ("qwen3-coder", "qwen"), ("gemini-2.5-pro", "google"), ("grok-4", "xai"),
    ("deepseek-chat", "deepseek"), ("openrouter/qwen3-coder", "qwen"), ("codestral-latest", "mistral"),
    ("totally-unknown-model", None), ("", None), (None, None), (12, None)])
def test_provider_of_known_answers(model, vendor):
    assert al.provider_of(model) == vendor


@pytest.fixture()
def m(tmp_path):
    mm = Metrics(str(tmp_path / "logs.db"))
    for i, (rid, model) in enumerate((("req_a", "claude-sonnet-4-5"), ("req_b", "claude-haiku-4-5"), (None, "gpt-5"))):
        mm.record(tier="sonnet", model=model, original_model="claude-opus-4-6", requested_tier="opus", reason="x",
                  in_tokens=10, out_tokens=5, status=200, request_id=rid, usage_source="body", ts=1_800_000_000 + i)
    with sqlite3.connect(mm.db_path) as c:
        c.execute("INSERT INTO call_attr (gw_req, request_id, ts, api, harness, harness_src, effort_raw, effort_applied, "
                  "t_headers_ms, t_total_ms, v) VALUES ('g1','req_a',1.0,'anthropic','codex','ua_rule:codex','xhigh',"
                  "NULL,420,1800,1)")
    return mm


def test_the_fields_are_off_by_default(m):
    row = m.logs()["rows"][0]
    for k in ("harness", "harness_basis", "effort_raw", "effort_applied", "model_pick", "provider", "t_headers_ms"):
        assert k not in row, "an existing row must stay byte-for-byte what it was"


def test_a_row_with_a_per_call_record_carries_the_normalized_fields(m):
    rows = {r["request_id"]: r for r in m.logs(include_attr=True)["rows"]}
    a = rows["req_a"]
    assert (a["harness"], a["harness_basis"], a["effort_raw"], a["effort_applied"]) == ("codex", "ua_rule:codex", "xhigh", None)
    assert (a["model_pick"], a["provider"], a["requested_provider"]) == ("unknown", "anthropic", "anthropic")
    assert (a["t_headers_ms"], a["t_total_ms"]) == (420, 1800)
    assert not [k for k in a if "agent" in k], "no raw user-agent field exists on a row, only the rule id"


def test_a_row_without_one_says_unknown_never_a_guess(m):
    rows = m.logs(include_attr=True)["rows"]
    b = next(r for r in rows if r["request_id"] == "req_b")
    assert (b["harness"], b["harness_basis"], b["effort_raw"], b["t_total_ms"]) == ("", "unknown", None, None)
    gpt = next(r for r in rows if r["request_id"] == "")
    assert gpt["provider"] == "openai" and gpt["harness"] == ""


def test_the_requested_to_served_pair_is_always_present_for_the_unknown_pick(m):
    for r in m.logs(include_attr=True)["rows"]:
        assert r["model_pick"] == "unknown" and r["original_model"] == "claude-opus-4-6" and r["routed_model"]
