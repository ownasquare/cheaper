"""The resize stage inside `more_layers.apply_more`: it runs first, it never touches headers, a call it
changed writes ONE ledger row carrying its own net dollars (a loss is a `tokens_spent` row), and
shadow writes nothing. The library's own behaviour is pinned in test_marginal_resize.py.

The model is the real `claude-haiku-5-5` (the one Claude model with a long-context tier, 100,000),
so the catalog entry is read the way the gateway reads it.
"""

import time

import cache_prefix as cp
import delta_context
import hoist
import layer_kit as lk
import marginal_resize as mr
import more_layers as ml
import prefetch
import pytest
from layer_fixtures import blk, system_blocks, tool

MODEL = "claude-haiku-5-5"
ON = {"CHEAPER_LAYER_RESIZE": "on"}
SHADOW = {"CHEAPER_LAYER_RESIZE": "shadow"}
HDRS = {"x-api-key": "t"}


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(lk, "LAYERS", tuple(dict.fromkeys(lk.LAYERS + ("resize",))))
    for mod in (hoist, delta_context, prefetch):
        monkeypatch.setattr(mod, "_DEFAULT", None)
    monkeypatch.setattr(mr, "_TRACKER", mr.ResizeTracker())
    ml.COUNTERS.reset()
    yield
    ml.COUNTERS.reset()


def agent_body(pairs=20, chars=25000):
    msgs = [{"role": "user", "content": [blk("Fix the bug. FIRSTMSG")]}]
    for i in range(pairs):
        msgs.append({"role": "assistant", "content": [
            {"type": "tool_use", "id": f"t{i}", "name": "Read", "input": {"path": f"f{i}"}}]})
        msgs.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": f"t{i}", "content": f"R{i}-SECRETTEXT " + "x" * chars}]})
    msgs.append({"role": "assistant", "content": [blk("Done reading.")]})
    msgs.append({"role": "user", "content": [blk("Now summarise.")]})
    return {"model": MODEL, "max_tokens": 1024, "system": system_blocks(3000), "tools": [tool()],
            "messages": msgs}


def anchor(body, session="s", ratio=0.25):
    s = mr._TRACKER.ensure(session)
    s.anchor_chars = mr.body_chars(body)
    s.anchor_tokens = int(s.anchor_chars * ratio)
    s.anchor_ts, s.cf_tokens = time.time() - 10, s.anchor_tokens


class Rec:
    def __init__(self):
        self.calls = []

    def __call__(self, layer, **kw):
        self.calls.append((layer, kw))
        return True


def run(body, env=ON, session="s", headers=None):
    rec = Rec()
    out, h, done = ml.apply_more(body, HDRS, req_headers=headers or {}, session=session, model=MODEL,
                                 record_event=rec, env=env)
    return out, h, done, rec


def pointers(out):
    return [mi for mi, m in enumerate(out["messages"]) if isinstance(m["content"], list)
            for b in m["content"] if isinstance(b, dict) and b.get("type") == "tool_result"
            and isinstance(b.get("content"), str) and b["content"].startswith(mr.POINTER_PREFIX)]


def usage(sent_body, loss=False, rid="r1"):
    total = int(mr.body_chars(sent_body) * 0.25)
    base = {"status": 200, "usage_source": "body", "request_id": rid, "input_tokens": 500,
            "output_tokens": 800, "cache_create_1h": 0}
    if loss:        # the drop landed under the cliff but the provider rewrote the whole prefix
        return {**base, "cache_read": 0, "cache_create_5m": total - 500}
    return {**base, "cache_read": total - 2500, "cache_create_5m": 2000}


def test_off_by_default_changes_nothing_and_costs_nothing():
    body = agent_body()
    out, h, done, rec = run(body, env={})
    assert out is body and h is HDRS and rec.calls == []
    assert ml.COUNTERS.snapshot() == {}
    done({"status": 200, "usage_source": "body", "input_tokens": 1})        # the no-op callback


def test_on_shrinks_the_request_and_never_touches_the_headers():
    body = agent_body()
    anchor(body)
    out, h, done, rec = run(body)
    assert out is not body and pointers(out) and h is HDRS
    assert ml.COUNTERS.snapshot()["resize.apply"] == 1


def test_a_call_that_lands_under_the_cliff_writes_one_row_with_its_own_net_dollars():
    body = agent_body()
    anchor(body)
    out, h, done, rec = run(body)
    done(usage(out))
    assert len(rec.calls) == 1
    layer, kw = rec.calls[0]
    assert layer == "resize" and kw["basis"] == "cliff_counterfactual"
    assert kw["tokens_avoided"] > 0 and kw["dollars_avoided"] > 0 and "tokens_spent" not in kw
    assert kw["detail"]["net_usd"] == pytest.approx(kw["dollars_avoided"])
    assert kw["detail"]["crossed_back"] is True
    assert (kw["model"], kw["session"], kw["request_id"]) == (MODEL, "s", "r1")
    assert ml.COUNTERS.snapshot()["resize.recorded"] == 1


def test_a_net_loss_is_a_tokens_spent_row_with_no_avoided_dollars():
    body = agent_body()
    anchor(body)
    out, h, done, rec = run(body)
    done(usage(out, loss=True))
    (layer, kw), = rec.calls
    assert kw["tokens_spent"] > 0 and kw["dollars_avoided"] == 0.0 and "tokens_avoided" not in kw
    assert kw["detail"]["net_usd"] < 0
    assert ml.COUNTERS.snapshot()["resize.recorded_loss"] == 1
    assert "resize.recorded" not in ml.COUNTERS.snapshot()


def test_shadow_decides_but_writes_no_row_and_returns_the_callers_body():
    body = agent_body()
    anchor(body)
    out, h, done, rec = run(body, SHADOW)
    assert out is body
    done(usage(body))
    assert rec.calls == []
    snap = ml.COUNTERS.snapshot()
    assert snap["resize.shadow"] == 1 and "resize.recorded" not in snap


def test_resize_runs_before_the_cache_layers_so_they_analyse_the_bytes_that_are_sent(monkeypatch):
    seen = []
    orig = cp.run_cache_layers

    def spy(body, layers_, **kw):
        seen.append(body)
        return orig(body, layers_, **kw)
    monkeypatch.setattr(cp, "run_cache_layers", spy)
    body = agent_body()
    anchor(body)
    out, h, done, rec = run(body, {**ON, "CHEAPER_LAYER_HOIST": "on", "CHEAPER_LAYER_DELTA": "on"})
    assert seen and pointers(seen[0])                 # the cache layers already saw the pointers
    assert pointers(out)


def test_a_fault_in_the_stage_is_counted_and_never_reaches_the_request(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(mr, "pre_forward", boom)
    body = agent_body()
    out, h, done, rec = run(body)
    assert out is body and ml.COUNTERS.snapshot()["more.error"] == 1
    done(usage(body))                                  # the callback holds no resize ctx and is safe
    assert rec.calls == []


def test_a_fault_in_the_cache_stage_keeps_resizes_drops_instead_of_un_dropping_them(monkeypatch):
    # un-dropping a memoized block would send the original history back: a cache miss, and the
    # provider's prefix check on a conversation that has produced thinking since
    def boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(cp, "run_cache_layers", boom)
    body = agent_body()
    anchor(body)
    out, h, done, rec = run(body, {**ON, "CHEAPER_LAYER_HOIST": "on"})
    assert out is not body and pointers(out)
    assert ml.COUNTERS.snapshot()["more.error"] == 1


def test_a_context_management_edit_on_the_body_adds_no_drop():
    body = agent_body()
    body["context_management"] = {"edits": [{"type": "clear_tool_uses_20250919"}]}
    anchor(body)
    out, h, done, rec = run(body)
    assert out is body and ml.COUNTERS.snapshot()["resize.skip:trim_active"] == 1


def test_unreported_usage_writes_nothing_and_unknown_stays_unknown():
    body = agent_body()
    anchor(body)
    out, h, done, rec = run(body)
    done({"status": 200, "usage_source": "estimate", "input_tokens": 1})
    assert rec.calls == [] and ml.COUNTERS.snapshot()["more.usage_unreported"] == 1


def test_the_loss_is_converted_to_fresh_input_tokens_at_the_base_sheet(monkeypatch):
    import pricing
    monkeypatch.setattr(pricing, "resolve_model",
                        lambda m, at=None: {"in": 2.0, "out": 10.0, "cacheRead": 0.2, "cacheWrite": 2.5}
                        if m == "priced" else None)
    assert ml._input_token_equivalent("priced", 0.004) == 2000          # 0.004 / $2 per million
    assert ml._input_token_equivalent("priced", 0.0000011) == 1         # rounds up, never down to 0
    assert ml._input_token_equivalent("not-priced", 0.004) == 0
    assert ml._input_token_equivalent(None, 0.004) == 0


def test_a_record_failure_is_counted_not_raised():
    body = agent_body()
    anchor(body)
    rec = Rec()

    def failing(layer, **kw):
        raise OSError("disk full")
    out, h, done = ml.apply_more(body, HDRS, req_headers={}, session="s", model=MODEL,
                                 record_event=failing, env=ON)
    done(usage(out))
    assert ml.COUNTERS.snapshot()["more.record_error"] == 1
