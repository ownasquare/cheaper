"""external_memory: the kill switch. Every request the layer could damage must leave it a no-op."""

import pytest

import external_memory as em
import layer_kit as lk
from memory_fixtures import EARLY, ON, U, body, last_event, register, run


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    register(monkeypatch)
    yield
    em.reset_default_store()


def test_off_by_default_touches_nothing():
    b = body([*EARLY, U("go")])

    class Boom:
        def __getattr__(self, n):
            raise AssertionError("the store was touched while the layer is off")

    sink = lk.MemorySink()
    out, ctx = em.pre_forward(b, env={}, session="s", sink=sink, store=Boom())
    assert out is b and ctx is None and sink.events == []


@pytest.mark.parametrize("env", [
    {"CHEAPER_LAYER_EXTERNAL_MEMORY": "yes"}, {"CHEAPER_LAYER_EXTERNAL_MEMORY": "1"},
    {"CHEAPER_LAYER_EXTERNAL_MEMORY": ""}, {"CHEAPER_LAYER_EXTERNAL_MEMORY": "enabled"},
    {**ON, "CHEAPER_LAYERS_DISABLE": "1"}, {}])
def test_a_typo_or_the_global_kill_is_off(env):
    out, ctx, sink, st = run(body([*EARLY, U("go")]), env=env)
    assert ctx is None and sink.events == [] and st.sessions() == 0


def test_the_per_request_header_kills_only_this_layer():
    for hdr in ("all", "external_memory", "budget, external_memory"):
        out, ctx, sink, st = run(body([*EARLY, U("go")]), headers={"x-cheaper-layers-off": hdr})
        assert ctx is None and st.sessions() == 0
    out, ctx, sink, st = run(body([*EARLY, U("go")]), headers={"x-cheaper-layers-off": "budget"})
    assert ctx is not None


def test_unregistered_the_layer_is_permanently_off_even_when_the_env_says_on(monkeypatch):
    monkeypatch.setattr(lk, "LAYERS", tuple(n for n in lk.LAYERS if n != em.NAME))
    out, ctx, sink, st = run(body([*EARLY, U("go")]))
    assert ctx is None and st.sessions() == 0


def test_a_fault_never_reaches_the_request():
    b = body([*EARLY, U("go")])

    class Bad(em.RamStore):
        def state(self, key, now=None):
            raise RuntimeError("boom")

    out, ctx, sink, _ = run(b, store=Bad())
    assert out is b and last_event(sink).action == "skip:error:RuntimeError"


def test_non_anthropic_and_malformed_bodies_are_left_alone():
    for kw, b in ((dict(provider="openai"), body([U("x")])), ({}, {"messages": "no"}), ({}, body([]))):
        out, ctx, sink, st = run(b, **kw)
        assert out is b and st.sessions() == 0
