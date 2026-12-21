"""docstring_compress, request level: the off, shadow and on modes and what they hand back."""

import pytest

import docstring_compress as dc
import layer_kit as lk
from docstring_fixtures import PLAIN, PLAIN_BODY_LINE, PLAIN_FIRST, body, conv, dump, mod, result_text

ON = {"CHEAPER_LAYER_DOCSTRING_COMPRESS": "on"}
SHADOW = {"CHEAPER_LAYER_DOCSTRING_COMPRESS": "shadow"}
SRC = mod(PLAIN)
REGISTERED = dc.LAYER in lk.LAYERS          # read at import, before the fixture below can add it


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    """The registration commit adds the name to layer_kit.LAYERS; until then test as if it had."""
    if dc.LAYER not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + (dc.LAYER,))
    dc._SEEN.clear()


def run(b, env=ON, **kw):
    sink = lk.MemorySink()
    out, ctx = dc.pre_forward(b, env=env, sink=sink, memo=dc.Memo(), **kw)
    return out, ctx, sink


def test_off_by_default_returns_the_same_object_and_records_nothing():
    b = body(conv(SRC))
    out, ctx, sink = run(b, env={})
    assert out is b and ctx is None and sink.events == []


def test_shadow_plans_the_edit_records_it_and_returns_the_same_body_object():
    b = body(conv(SRC))
    before = dump(b)
    out, ctx, sink = run(b, env=SHADOW)
    assert out is b and dump(b) == before and ctx.applied is False
    ev = sink.by_layer(dc.LAYER)[0]
    assert ev.action == "shadow" and ev.applied is False and ev.detail["compressed"] == 1
    assert ev.est_tokens_avoided > 0 and ev.est_basis == dc.EST_BASIS


def test_on_replaces_only_the_tool_result_and_shares_everything_else():
    b = body(conv(SRC))
    before = dump(b)
    out, ctx, sink = run(b)
    assert out is not b and dump(b) == before                     # the caller's body is not mutated
    text = result_text(out)
    assert PLAIN_FIRST in text and PLAIN_BODY_LINE not in text and "[docstring trimmed" in text
    assert out["messages"][0] is b["messages"][0] and out["messages"][1] is b["messages"][1]
    assert out["model"] == b["model"] and out["max_tokens"] == b["max_tokens"]
    assert sink.by_layer(dc.LAYER)[0].action == "apply" and ctx.applied is True


def test_nothing_to_do_returns_the_same_object_in_on_mode_too():
    b = body(conv("x = 1\n" * 400))
    out, ctx, sink = run(b)
    assert out is b and sink.by_layer(dc.LAYER)[0].action.startswith("skip:")


def test_header_and_provider_switches():
    b = body(conv(SRC))
    assert run(b, headers={"x-cheaper-layers-off": dc.LAYER})[0] is b
    assert run(b, headers={"x-cheaper-layers-off": "all"})[0] is b
    assert run(b, provider="openai")[0] is b
    assert run({"model": "m", "messages": "no"})[0]["messages"] == "no"


def test_malformed_bodies_do_not_raise_and_come_back_unchanged():
    msgs = [None, 7, {"role": "user", "content": None},
            {"role": "user", "content": [None, 3, {"type": "tool_result"}]},
            {"role": "assistant", "content": [{"type": "tool_use", "id": 5, "input": None}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "x",
                                          "content": [{"type": "image"}]}]}]
    b = body(msgs)
    assert run(b)[0] is b


def test_registered_in_layer_kit_and_listed_in_features_as_not_wired():
    import features
    assert REGISTERED, "docstring_compress is not in layer_kit.LAYERS"
    f = features.BY_ID[dc.LAYER]
    assert f.env == "CHEAPER_LAYER_DOCSTRING_COMPRESS" and f.states == ("off", "shadow")
    assert f.wired is False and f.live is True and f.default == "off"
    assert lk.layer_mode(dc.LAYER, env={}) == "off"
