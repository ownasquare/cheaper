"""A layer's pre_forward parses with the garbage collector paused. Doc: docs/infra-savings/2026-12-24-layer-gc-pause.md."""
from __future__ import annotations

import gc

import pytest

import code_layer as cl
import context_advice as ca
import layer_kit as lk
import relevance_decay as rd

BODY = {"model": "claude-sonnet-5-5", "messages": [{"role": "user", "content": "```python\nx = 1\n```"}]}


def layer(seen, fail=False):
    def transform(src):
        seen.append(gc.isenabled())
        if fail:
            raise ValueError("boom")
        return src, 0, {}

    return cl.CodeLayer("lstrip_collapse",   # an unknown name is always off
                         transform, needles=("x",), min_block_chars=0)


@pytest.fixture(autouse=True)
def collector_on():
    was = gc.isenabled()
    gc.enable()
    yield
    (gc.enable if was else gc.disable)()


@pytest.mark.parametrize("fail", [False, True])
def test_the_transform_runs_with_the_collector_paused_and_it_comes_back(fail):
    seen = []
    layer(seen, fail).pre_forward(BODY, env={"CHEAPER_LAYER_LSTRIP_COLLAPSE": "on"})
    assert seen == [False] and gc.isenabled()


def test_a_caller_that_had_the_collector_off_keeps_it_off():
    gc.disable()
    with lk.gc_paused():
        pass
    assert not gc.isenabled()


def test_an_overlapping_request_keeps_the_pause_until_the_last_one_leaves():
    first, second = lk.gc_paused(), lk.gc_paused()
    first.__enter__()
    second.__enter__()
    first.__exit__(None, None, None)
    assert not gc.isenabled()
    second.__exit__(None, None, None)
    assert gc.isenabled()


@pytest.mark.parametrize("fail", [False, True])
def test_an_advisory_layer_scores_with_the_collector_paused_and_it_comes_back(fail):
    seen = []

    def score(blocks, cfg):
        seen.append(gc.isenabled())
        if fail:
            raise ValueError("boom")
        return ca.Advice()

    ca.AdviceLayer("freq_reorder", score).pre_forward(BODY, env={"CHEAPER_LAYER_FREQ_REORDER": "on"})
    assert seen == [False] and gc.isenabled()


def test_the_decay_plan_is_scored_with_the_collector_paused_and_it_comes_back(monkeypatch):
    seen = []
    monkeypatch.setattr(rd, "_plan", lambda *a: seen.append(gc.isenabled()) or rd.DecayPlan())
    rd.plan_decay(BODY)
    assert seen == [False] and gc.isenabled()
