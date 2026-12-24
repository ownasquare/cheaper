"""join_collapse against the owner's spec (join set, section 1) and sections 7 and 8.

Folds are checked against an ORACLE: the original and the rewritten source are both executed and `x` must match."""
from __future__ import annotations

import tracemalloc

import pytest

import join_collapse as jc
import layer_kit as lk

CHAIN = "x = '-'.join('+'.join(','.join(['q', 'z', 'k'])))\n"
SHORT = "x = '-'.join('+'.join(['q', 'z']))\n"
ON = {"CHEAPER_LAYER_JOIN_COLLAPSE": "on"}


@pytest.fixture(autouse=True)
def _isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("CHEAPER_FEATURES_FILE", str(tmp_path / "absent.json"))
    jc.clear_memo()


def value(src):
    ns: dict = {"n": 1}
    exec(compile(src, "<case>", "exec"), ns)
    return ns["x"]


def body_of(code):
    text = "run this\n```python\n" + code + "```\n"
    return {"model": "m", "max_tokens": 8,
            "messages": [{"role": "user", "content": [{"type": "text", "text": text}]}]}


def test_a_join_chain_is_collapsed_and_a_short_chain_is_left_intact():
    r = jc.transform_source(CHAIN)
    assert r.changed and r.edits == 1 and len(r.text) < len(CHAIN) and ".join" not in r.text
    assert value(r.text) == value(CHAIN)
    s = jc.transform_source(SHORT)
    assert not s.changed and s.text == SHORT and s.skipped == {"short_chain": 1}


def test_a_request_marked_as_needing_the_original_form_is_skipped():
    body, sink = body_of(CHAIN), lk.MemorySink()
    out, ctx = jc.pre_forward(body, headers={"x-cheaper-literal": "all"}, sink=sink, env=ON)
    assert out is body and not ctx.applied
    assert [e.action for e in sink.events] == ["skip:literal"]


def test_every_applied_collapse_is_logged_with_tokens_saved_and_no_prompt_text():
    body, sink = body_of(CHAIN), lk.MemorySink()
    out, ctx = jc.pre_forward(body, sink=sink, env=ON)
    removed = len(CHAIN) - len(jc.transform_source(CHAIN).text)
    [ev] = sink.events
    assert ctx.applied and out is not body and ev.action == "apply" and removed > 0
    assert ev.detail["chars_removed"] == removed and ev.detail["edits"] == 1
    assert ev.est_tokens_avoided == int(removed / 3.5) and ev.est_basis == "chars_over_3.5_no_tokenizer"
    logged = repr(ev)
    assert "q-+-" not in logged and ".join" not in logged


@pytest.mark.parametrize("headers, env", [
    (None, {}),                                                          # default: off
    (None, {"CHEAPER_LAYER_JOIN_COLLAPSE": "off"}),
    (None, {"CHEAPER_LAYER_JOIN_COLLAPSE": "yes please"}),               # a typo is off, never on
    (None, {**ON, "CHEAPER_LAYERS_DISABLE": "1"}),
    ({"x-cheaper-layers-off": "join_collapse"}, ON),
    ({"x-cheaper-layers-off": "all"}, ON),
])
def test_every_kill_switch_leaves_the_request_alone(headers, env):
    body, sink = body_of(CHAIN), lk.MemorySink()
    out, ctx = jc.pre_forward(body, headers=headers, sink=sink, env=env)
    assert out is body and ctx is None and sink.events == []


def test_a_chain_holding_a_comment_keeps_it():
    src = "x = '-'.join('+'.join(','.join([\n    'alpha',  # keep this order\n    'beta'])))\n"
    r = jc.transform_source(src)
    assert not r.changed and r.text == src and r.skipped["comment"] == 1


def test_a_comment_outside_the_chain_and_a_hash_separator_do_not_block_the_fold():
    src = "# header\n" + "x = '#'.join('+'.join(','.join(['q', 'z'])))  # why\n"
    r = jc.transform_source(src)
    assert r.changed and "# header\n" in r.text and r.text.endswith("  # why\n")
    assert value(r.text) == value(src)


@pytest.mark.parametrize("field", ["{%s}", "{%s=}"])
def test_a_chain_inside_an_f_string_is_left_alone(field):
    chain = "'-'.join('+'.join(','.join(['alpha','beta'])))"
    src = 'x = f"""' + field % chain + '"""\n'
    r = jc.transform_source(src)
    assert not r.changed and r.text == src and r.skipped == {"fstring": 1}


def test_an_ordinary_join_in_an_f_string_does_not_block_another_fold():
    src = CHAIN + "y = f\"{', '.join(['a', 'b'])} {n}\"\n"
    r = jc.transform_source(src)
    assert r.changed and value(r.text) == value(src)


def test_a_fold_longer_than_its_block_is_refused_before_it_is_built():
    sep = "'" + "-" * 600 + "'"
    src = "x = " + (sep + ".join(") * 3 + "['a','b']" + ")" * 3 + "\n"    # would be about 360 MB of text
    tracemalloc.start()
    try:
        r = jc.transform_source(src)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert not r.changed and r.text == src and r.skipped == {"too_large": 1}
    assert peak < 5_000_000


@pytest.mark.parametrize("src", [
    "x = ''.join(''.join(''.join([])))\n",
    "x = 'ab'.join(''.join(''.join(('', 'é\\n'))))\n",
])
def test_edge_values_still_fold_to_the_same_result(src):
    r = jc.transform_source(src)
    assert r.changed and value(r.text) == value(src)
