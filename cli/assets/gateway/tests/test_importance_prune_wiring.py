"""The importance_prune layer behind the seam: `layer_kit.LAYERS`, the Features row and `apply_more`.

The library has its own tests (`test_importance_prune.py`). What is pinned here is the wiring: the layer is
known to `layer_mode` and defaults off, its switch is a shadow-only switch that cannot turn `on`, the stage
observes the caller's original body and never changes it, a fault in it is counted and isolated, and it
writes counters but never a saving row.
"""

import os
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import features as F  # noqa: E402
import importance_prune as ip  # noqa: E402
import layer_kit as lk  # noqa: E402
import more_layers as ml  # noqa: E402
from test_importance_prune import story  # noqa: E402

REPO = Path(__file__).resolve().parents[4]
LOOSE_ENV = {"CHEAPER_PRUNE_MIN_HISTORY_TOKENS": "0", "CHEAPER_PRUNE_MIN_SAVING_TOKENS": "0",
             "CHEAPER_PRUNE_MIN_RUN_TOKENS": "0", "CHEAPER_PRUNE_MIN_QUERY_WORDS": "1",
             "CHEAPER_PRUNE_KEEP_RECENT": "2"}
SHADOW = {"CHEAPER_LAYER_PRUNE": "shadow", **LOOSE_ENV}
ON = {"CHEAPER_LAYER_PRUNE": "on", **LOOSE_ENV}
USAGE = {"status": 200, "usage_source": "body", "request_id": "req_1", "input_tokens": 100,
         "output_tokens": 10, "cache_read": 0, "cache_create_5m": 9000, "cache_create_1h": 0}
CLOCK = [1_000_000.0]


class Rows:
    def __init__(self):
        self.rows = []

    def __call__(self, layer, **kw):
        self.rows.append((layer, kw))


@pytest.fixture(autouse=True)
def fresh(monkeypatch, tmp_path):
    monkeypatch.setenv(F.STORE_ENV, str(tmp_path / "features.json"))
    monkeypatch.setattr(F, "CACHE_TTL_S", 0.0)
    F._CACHE.update(path=None, at=0.0, overrides={}, error=None)
    monkeypatch.setattr(ip, "_DEFAULT", None)
    CLOCK[0] = 1_000_000.0
    monkeypatch.setattr(ip, "time", types.SimpleNamespace(time=lambda: CLOCK[0]))
    ml.COUNTERS.reset()
    yield
    ml.COUNTERS.reset()


def body():
    return {"model": "claude-sonnet-5-5", "max_tokens": 64, "messages": story("Never call the legacy payments API")}


def call(b, env, headers=None, session="s1"):
    rows = Rows()
    out, h, done = ml.apply_more(b, {"x-api-key": "t"}, req_headers=headers or {}, session=session,
                                 model="m", record_event=rows, env=env)
    return out, done, rows


def cold(b, env):
    """The first request of a conversation, then one two hours later; returns the second's results."""
    call(b, env)
    CLOCK[0] += 7200
    return call(b, env)


# --- the registry and the switch -------------------------------------------------------------

def test_the_layer_is_known_and_defaults_off():
    assert "prune" in lk.LAYERS
    assert lk.layer_mode("prune", env={}) == "off"
    assert lk.layer_mode("prune", env=SHADOW) == "shadow"
    assert lk.layer_mode("prune", {"x-cheaper-layers-off": "prune"}, SHADOW) == "off"


def test_the_feature_row_is_a_live_wired_shadow_only_switch_with_a_real_doc():
    f = F.BY_ID["prune"]
    assert f.states == ("off", "shadow") and f.live and f.wired and f.env == "CHEAPER_LAYER_PRUNE"
    assert (REPO / f.docs).is_file() and "not measured" in f.proof
    assert F.set_state("prune", "on") == (False, "bad_state")
    assert F.set_state("prune", "shadow") == (True, None)
    base = {F.STORE_ENV: os.environ[F.STORE_ENV]}                 # never the real ~/.cheaper/features.json
    row = {r["id"]: r for r in F.describe(base)["features"]}["prune"]
    assert row["state"] == "shadow" and row["editable"] is True
    F.clear_state("prune")
    on = {r["id"]: r for r in F.describe({**base, "CHEAPER_LAYER_PRUNE": "on"})["features"]}["prune"]
    assert on["state"] == "shadow"                                # an environment `on` is shown as what it does


# --- behind apply_more -----------------------------------------------------------------------

def test_off_is_a_true_noop_with_no_state_and_no_counters():
    b = body()
    out, done, rows = call(b, {})
    assert out is b and done is ml._noop and ml.COUNTERS.snapshot() == {} and rows.rows == []
    assert len(ip.default().tracker) == 0


def test_shadow_decides_counts_and_never_changes_the_request_or_writes_a_row():
    b = body()
    out, done, rows = cold(b, SHADOW)
    assert out is b
    done(USAGE)
    snap = ml.COUNTERS.snapshot()
    assert snap["prune.requests"] == 2 and snap["prune.skip:first_sight"] == 1 and snap["prune.shadow"] == 1
    assert snap["prune.cold_decisions"] == 1 and snap["prune.decisions_that_prune"] == 1
    assert snap["prune.would_remove_tokens_est_sum"] > 0 and snap["prune.pruned_exchanges_sum"] == 4
    assert snap["prune.clock.checked"] == 1 and snap["prune.observe"] == 1
    assert rows.rows == [], "a shadow observer never writes a saving row"


def test_an_environment_on_is_read_as_shadow_through_the_seam():
    b = body()
    out, done, rows = cold(b, ON)
    done(USAGE)
    snap = ml.COUNTERS.snapshot()
    assert out is b and snap["prune.on_ignored"] == 2 and "prune.apply" not in snap and rows.rows == []
    CLOCK[0] += 60
    assert call(b, ON)[0] is b and ml.COUNTERS.snapshot()["prune.replays"] == 1


def test_a_thinking_request_is_measured_in_shadow_and_still_goes_out_untouched():
    b = {**body(), "thinking": {"type": "enabled", "budget_tokens": 1024}}
    out, done, rows = cold(b, SHADOW)
    snap = ml.COUNTERS.snapshot()
    assert out is b and snap["prune.blocked.thinking_requested.cold"] == 1
    assert snap["prune.blocked.thinking_requested.would_remove_tokens_est_sum"] > 0
    assert "prune.cold_decisions" not in snap


def test_the_clock_check_reads_the_providers_cache_on_the_unchanged_request():
    b = body()
    out, done, rows = cold(b, SHADOW)
    done({**USAGE, "cache_read": 10 ** 7})
    snap = ml.COUNTERS.snapshot()
    assert snap["prune.clock.checked"] == 1 and snap["prune.clock.history_alive"] == 1


def test_the_other_stages_see_the_callers_own_body_whatever_the_prune_stage_does():
    b = {"model": "claude-sonnet-4-5", "max_tokens": 4096,     # `budget` stands down on a thinking-checked model
         "messages": [{"role": "user", "content": "Please summarize this."}]}
    env = {**SHADOW, "CHEAPER_LAYER_BUDGET": "on"}
    out, done, rows = call(b, env)
    assert out["messages"][0]["content"].startswith("Please summarize this.\n\nKeep your answer concise")
    assert b["messages"][0]["content"] == "Please summarize this."


def test_a_fault_in_the_layer_is_counted_and_isolated(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(ip, "pre_forward", boom)
    b = body()
    out, done, rows = call(b, SHADOW)
    assert out is b and ml.COUNTERS.snapshot()["more.error"] == 1
    done(USAGE)                                                    # and the completion hook is still safe
    assert rows.rows == []


def test_the_kill_header_and_the_global_kill_switch_leave_it_off():
    for headers, env in (({"x-cheaper-layers-off": "prune"}, SHADOW), ({}, {**SHADOW, "CHEAPER_LAYERS_DISABLE": "1"})):
        ml.COUNTERS.reset()
        b = body()
        out, done, rows = call(b, env, headers=headers)
        assert out is b and done is ml._noop and ml.COUNTERS.snapshot() == {}
