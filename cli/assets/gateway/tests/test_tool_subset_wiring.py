"""The tool_subset layer behind the seam: `layer_kit.LAYERS`, the Features row and `apply_more`.

The library has its own tests (`test_tool_subset.py`). What is pinned here is the wiring: the layer is
known to `layer_mode` and defaults off, its switch is a shadow-only switch that cannot turn `on`, the
stage observes the caller's original body and never changes it, a fault in it is counted and isolated,
and it writes counters but never a saving row.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import cache_prefix as cp  # noqa: E402
import features as F  # noqa: E402
import layer_kit as lk  # noqa: E402
import more_layers as ml  # noqa: E402
import tool_subset as ts  # noqa: E402

ENV = {"CHEAPER_LAYER_TOOL_SUBSET": "shadow", "CHEAPER_TOOL_SUBSET_MIN_DROP": "0"}
USAGE = {"status": 200, "usage_source": "body", "request_id": "req_1", "input_tokens": 100,
         "output_tokens": 10, "cache_read": 10000, "cache_create_5m": 0, "cache_create_1h": 0}
PAD = "lorem ipsum dolor sit amet " * 56


def tool(name, purpose):
    return {"name": name, "description": (purpose + " " * 240)[:240] + PAD,
            "input_schema": {"type": "object"}}


def body():
    tools = [tool("Bash", "Run."), tool("Read", "Read."), tool("NotebookEdit", "Edit notebook cells."),
             tool("WebFetch", "Fetch a URL."), tool("Agent", "Launch a subagent.")]
    return {"model": "claude-sonnet-5-5", "max_tokens": 64, "tools": tools,
            "messages": [{"role": "user", "content": "please fix the failing notebook cell"}]}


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
    monkeypatch.setattr(ts, "REGISTRY", ts.Registry())
    ml.COUNTERS.reset()
    yield
    ml.COUNTERS.reset()


def call(b, env, headers=None, session="s1"):
    rows = Rows()
    out, h, done = ml.apply_more(b, {"x-api-key": "t"}, req_headers=headers or {}, session=session,
                                 model="m", record_event=rows, env=env)
    return out, done, rows


# --- the registry and the switch -------------------------------------------------------------

def test_the_layer_is_known_and_defaults_off():
    assert "tool_subset" in lk.LAYERS
    assert lk.layer_mode("tool_subset", env={}) == "off"
    assert lk.layer_mode("tool_subset", env=ENV) == "shadow"


def test_the_feature_row_is_a_live_wired_shadow_only_switch_with_a_real_doc():
    f = F.BY_ID["tool_subset"]
    assert f.states == ("off", "shadow") and f.live and f.wired and f.default == "off"
    assert f.env == "CHEAPER_LAYER_TOOL_SUBSET"
    assert (F.__file__ and os.path.isfile(os.path.join(
        os.path.dirname(F.__file__), "..", "..", "..", "..", f.docs)))
    assert "removal stays off" in f.proof


def test_it_cannot_be_switched_on_only_to_shadow():
    assert F.set_state("tool_subset", "on") == (False, "bad_state")
    assert F.set_state("tool_subset", "shadow") == (True, None)
    assert lk.layer_mode("tool_subset") == "shadow"
    assert F.set_state("tool_subset", "off") == (True, None)
    assert lk.layer_mode("tool_subset") == "off"


def test_an_environment_on_is_listed_as_shadow_and_the_kill_switch_locks_it(monkeypatch):
    monkeypatch.setenv("CHEAPER_LAYER_TOOL_SUBSET", "on")
    row = {r["id"]: r for r in F.describe()["features"]}["tool_subset"]
    assert row["state"] == "shadow" and row["states"] == ["off", "shadow"]
    monkeypatch.setenv("CHEAPER_LAYERS_DISABLE", "1")
    row = {r["id"]: r for r in F.describe()["features"]}["tool_subset"]
    assert row["state"] == "off" and row["locked_by"] == "CHEAPER_LAYERS_DISABLE"


# --- the stage ------------------------------------------------------------------------------

def test_off_never_calls_the_layer(monkeypatch):
    monkeypatch.setattr(ts, "pre_forward", lambda *a, **k: pytest.fail("called while off"))
    b = body()
    out, done, rows = call(b, {})
    assert out is b and rows.rows == []


def test_the_kill_header_and_the_kill_env_stop_it(monkeypatch):
    monkeypatch.setattr(ts, "pre_forward", lambda *a, **k: pytest.fail("called while killed"))
    b = body()
    assert call(b, ENV, headers={"x-cheaper-layers-off": "tool_subset"})[0] is b
    assert call(b, {**ENV, "CHEAPER_LAYERS_DISABLE": "1"})[0] is b


def test_shadow_observes_and_returns_the_callers_own_body():
    b = body()
    before = repr(b)
    out, done, rows = call(b, ENV)
    assert out is b and repr(b) == before
    c = ml.COUNTERS.snapshot()
    assert c["tool_subset.shadow"] == 1 and c["tool_subset.requests"] == 1
    assert c["tool_subset.would_drop_sum"] == 2          # WebFetch and Agent
    assert c["tool_subset.would_drop_tokens_est_sum"] > 0


def test_it_is_handed_the_callers_own_body_object_even_with_other_layers_on(monkeypatch):
    seen = []
    real = ts.pre_forward

    def spy(b, **kw):
        seen.append(b)
        return real(b, **kw)
    monkeypatch.setattr(ts, "pre_forward", spy)
    b = body()
    call(b, {**ENV, "CHEAPER_LAYER_BUDGET": "on"})
    assert seen == [b] and seen[0] is b


def test_it_runs_before_the_cache_layers(monkeypatch):
    order = []
    real_ts, real_cp = ts.pre_forward, cp.run_cache_layers
    monkeypatch.setattr(ts, "pre_forward", lambda b, **k: (order.append("tool_subset"), real_ts(b, **k))[1])
    monkeypatch.setattr(cp, "run_cache_layers", lambda b, l, **k: (order.append("cache"), real_cp(b, l, **k))[1])
    call(body(), {**ENV, "CHEAPER_LAYER_HOIST": "shadow"})
    assert order == ["tool_subset", "cache"]


def test_usage_is_folded_in_on_completion_and_no_saving_row_is_written():
    out, done, rows = call(body(), ENV)
    done(USAGE)
    c = ml.COUNTERS.snapshot()
    assert c["tool_subset.observe"] == 1 and c["tool_subset.usage_requests"] == 1
    assert c["tool_subset.input_tokens_with_usage_sum"] == 10100
    assert c["tool_subset.shadow_gross_est_sum"] > 0
    assert rows.rows == []                               # a shadow estimate is never a saving


def test_unreported_usage_is_counted_as_unknown_and_records_nothing():
    out, done, rows = call(body(), ENV)
    done({"status": 200, "usage_source": "estimate"})
    assert ml.COUNTERS.snapshot().get("more.usage_unreported") == 1
    assert "tool_subset.observe" not in ml.COUNTERS.snapshot()


def test_a_fault_in_the_layer_is_counted_and_the_request_is_untouched(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(ts, "pre_forward", boom)
    b = body()
    out, done, rows = call(b, ENV)
    assert out is b and ml.COUNTERS.snapshot()["more.error"] == 1
    done(USAGE)                                          # and completion still does not raise


def test_a_non_anthropic_family_never_reaches_it(monkeypatch):
    monkeypatch.setattr(ts, "pre_forward", lambda *a, **k: pytest.fail("called for another family"))
    b = body()
    out, h, done = ml.apply_more(b, {}, req_headers={}, session="s", model="m",
                                 record_event=Rows(), family="openai", env=ENV)
    assert out is b
