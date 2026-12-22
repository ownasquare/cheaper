"""schema_delta: a JSON array of similar objects states its keys once.

Known-answer cases have their expected text built by hand from the layer's contract (header = the first row's key
sources, a conforming row = its value slices in brackets, a differing row = verbatim), never by calling the layer.
A property test proves, over several hundred seeded random documents, that the rewrite expands back to exactly the
original value. Two negative controls show the round-trip proof and the 30 percent rule are what stop a bad rewrite.
"""
from __future__ import annotations

import copy
import json
import random
import time

import pytest

import layer_catalog as C
import layer_kit as lk
from ci_budget import latency_budget_ms
import more_layers as ml
import schema_delta as sd

ON = {"CHEAPER_LAYER_SCHEMA_DELTA": "on"}
SHADOW = {"CHEAPER_LAYER_SCHEMA_DELTA": "shadow"}

# Six keys of 40 characters each. A key source is 42 characters with its quotes; with the colon, 43 per row.
KEYS = ["k%d_" % i + "x" * 37 for i in range(6)]


def pad(r: int, c: int) -> str:
    return "%d%d" % (r, c) + "p" * 58          # a 60-character value, so the block clears MIN_BLOCK_CHARS


def row_obj(r: int, keys=KEYS) -> str:
    return "{" + ",".join('"%s":"%s"' % (k, pad(r, c)) for c, k in enumerate(keys)) + "}"


def row_arr(r: int) -> str:
    return "[" + ",".join('"%s"' % pad(r, c) for c in range(len(KEYS))) + "]"


HEADER = "[" + ",".join('"%s"' % k for k in KEYS) + "]"


def table_text(n: int) -> str:
    return '{"columns":' + HEADER + ',"rows":[' + ",".join(row_arr(r) for r in range(n)) + "]}"


def expand_all(v):
    """Independent expansion of every {"columns","rows"} object under a parsed value."""
    if isinstance(v, dict):
        if set(v) == {"columns", "rows"}:
            out = []
            for row in v["rows"]:
                out.append(dict(zip(v["columns"], row)) if isinstance(row, list) else row)
            return [expand_all(o) for o in out]
        return {k: expand_all(x) for k, x in v.items()}
    if isinstance(v, list):
        return [expand_all(x) for x in v]
    return v


def canon(v) -> str:
    return json.dumps(v, ensure_ascii=True, separators=(",", ":"))


def roundtrips(old: str, new: str) -> bool:
    return canon(json.loads(old)) == canon(expand_all(json.loads(new)))


@pytest.fixture(autouse=True)
def _fresh():
    sd.clear_memo()
    yield
    sd.clear_memo()


def body_with(text, tool=False):
    if tool:
        content = [{"type": "tool_result", "tool_use_id": "t1", "content": text}]
    else:
        content = [{"type": "text", "text": text}]
    return {"model": "claude-x", "max_tokens": 10, "messages": [{"role": "user", "content": content}]}


# ------------------------------------------------------------------ known answers


def test_three_row_table_known_answer():
    # 3 rows x 6 keys. Removed = 3*6*43 - header(6*42 + 5 commas/brackets... = 257) - wrapper(24) = 493.
    old = "[" + ",".join(row_obj(r) for r in range(3)) + "]"
    assert len(old) >= sd.MIN_BLOCK_CHARS
    r = sd.rewrite_text(old)
    assert r.changed and r.text == table_text(3)
    assert len(r.tables) == 1 and r.tables[0].rows == 3
    assert r.key_chars == 3 * 6 * 43 - (6 * 42 + 5) - 24 == 493
    assert r.chars_removed == len(old) - len(table_text(3)) > 0


def test_ten_row_pretty_printed_table_known_answer():
    # Indented input: whitespace between keys, colons and rows is dropped, every value slice is untouched.
    old = json.dumps([json.loads(row_obj(r)) for r in range(10)], indent=2)
    r = sd.rewrite_text(old)
    assert r.changed and r.text == table_text(10)


def test_mixed_key_order_row_stays_a_full_object():
    swapped = row_obj(4, keys=list(reversed(KEYS)))
    objs = [row_obj(r) for r in range(10)]
    objs[4] = swapped
    r = sd.rewrite_text("[" + ",".join(objs) + "]")
    rows = [row_arr(i) for i in range(10)]
    rows[4] = swapped                                  # verbatim: same keys, other order
    assert r.changed
    assert r.text == '{"columns":' + HEADER + ',"rows":[' + ",".join(rows) + "]}"


def test_rows_with_other_keys_stay_full_objects_and_a_changed_value_set_is_kept():
    odd1 = '{"only_one_key_here_padding_padding_padding":"%s"}' % ("z" * 40)
    odd2 = row_obj(7, keys=KEYS[:5] + ["extra_key_not_in_header_xxxxxxxxxxxxxxxxxxx"])
    objs = [row_obj(r) for r in range(10)]
    objs[2], objs[7] = odd1, odd2                      # 2 of 10 differ: within the 30 percent rule
    old = "[" + ",".join(objs) + "]"
    r = sd.rewrite_text(old)
    assert r.changed and odd1 in r.text and odd2 in r.text
    assert roundtrips(old, r.text)


def test_more_than_30_percent_differing_rows_leaves_the_array_alone():
    # 4 of 10 differ -> 6 conforming < 70 percent -> untouched; 3 of 10 differ -> rewritten. The pair pins the rule
    # exactly: remove or loosen it and the first assertion goes red (checked by hand, see the doc).
    def make(n_differ):
        objs = [row_obj(r) for r in range(10)]
        for i in range(n_differ):                      # the LAST rows differ: the first row names the columns
            objs[9 - i] = '{"other_shape_%d_padding_padding_padding_padding":"%s"}' % (i, "q" * 50)
        return "[" + ",".join(objs) + "]"
    four, three = make(4), make(3)
    r4 = sd.rewrite_text(four)
    assert not r4.changed and r4.text == four and r4.skipped.get("no_table") == 1
    r3 = sd.rewrite_text(three)
    assert r3.changed and roundtrips(three, r3.text)


def test_table_nested_in_an_object_only_that_array_changes():
    arr = "[" + ",".join(row_obj(r) for r in range(5)) + "]"
    old = '{"meta":{"a":1,"b":[1,2,3]},"data":{"items":%s,"count":5},"tail":"end"}' % arr
    r = sd.rewrite_text(old)
    new_table = table_text(5)
    assert r.changed
    assert r.text == '{"meta":{"a":1,"b":[1,2,3]},"data":{"items":%s,"count":5},"tail":"end"}' % new_table


def test_a_table_inside_the_cells_of_a_table_is_kept_verbatim_inside_the_outer_one():
    inner = "[" + ",".join(row_obj(r) for r in range(3)) + "]"
    outer_rows = ['{"id_column_one_padding_padding_xxx":%d,"inner_list_column_padding_xxxxxxx":%s}' % (i, inner)
                  for i in range(9)]
    old = "[" + ",".join(outer_rows) + "]"
    r = sd.rewrite_text(old)
    assert r.changed and len(r.tables) == 1          # the outer table; the inner arrays are cell slices
    assert r.text.count(inner) == 9
    assert roundtrips(old, r.text)


def test_strings_with_structure_characters_escapes_and_unicode_survive_byte_for_byte():
    tricky = ['a}{][\\"b\\"c\\\\d', "\\u00e9\\u4e2d\\ud83d\\ude00", "caf\u00e9 \u4e2d\u6587 \U0001f600", "]},{[", "line\\nbreak\\ttab"]
    keys = ["u\u00e9_" + "k" * 38, "key_two_" + "k" * 34, "key_three_" + "k" * 32, "key_four_" + "k" * 33]
    objs = []
    for r in range(6):
        cells = ['"%s":"%s%d%s"' % (k, tricky[(r + c) % len(tricky)], r, "w" * 40) for c, k in enumerate(keys)]
        objs.append("{" + ",".join(cells) + "}")
    old = "[" + ",".join(objs) + "]"
    r = sd.rewrite_text(old)
    assert r.changed and roundtrips(old, r.text)
    for piece in tricky:
        assert piece in r.text


def test_numbers_are_kept_byte_for_byte():
    nums = ["1e5", "-0.0", "12345678901234567890123", "1.0", "1E+5", "0.10", "-1", "0", "true", "null"]
    keys = ["numeric_column_%d_" % i + "n" * 30 for i in range(4)]
    objs = []
    for r in range(8):
        cells = ['"%s":%s' % (k, nums[(r + c) % len(nums)]) for c, k in enumerate(keys)]
        objs.append("{" + ",".join(cells) + '," pad_to_size_padding_padding_padding":"' + "s" * 150 + '"}')
    old = "[" + ",".join(objs) + "]"
    r = sd.rewrite_text(old)
    assert r.changed and roundtrips(old, r.text)
    for n in nums:
        assert n in r.text
    assert "-0.0" in r.text and "12345678901234567890123" in r.text


# ------------------------------------------------------------------ left alone


def wrap(inner: str) -> str:
    """Pad a fragment out to a block that clears MIN_BLOCK_CHARS."""
    return '{"padding_field_for_block_size":"%s","data":%s}' % ("p" * 1300, inner)


@pytest.mark.parametrize("name,text,reason", [
    ("duplicate key in a row", "[" + ",".join(row_obj(r) for r in range(5)).replace(
        '"%s":"%s"}' % (KEYS[5], pad(2, 5)), '"%s":"%s","%s":"again"}' % (KEYS[5], pad(2, 5), KEYS[5]), 1) + "]", "dup_key"),
    ("NaN value", "[" + ",".join(row_obj(r) for r in range(5)).replace('"%s"' % pad(1, 1), "NaN", 1) + "]", "constant"),
    ("Infinity value", "[" + ",".join(row_obj(r) for r in range(5)).replace('"%s"' % pad(1, 1), "-Infinity", 1) + "]", "constant"),
    ("truncated json", "[" + ",".join(row_obj(r) for r in range(5)), "invalid_json"),
    ("empty array", wrap("[]"), "no_table"),
    ("one element", wrap("[" + row_obj(0) + "]"), "no_table"),
    ("two rows", wrap("[" + row_obj(0) + "," + row_obj(1) + "]"), "no_table"),
    ("array of arrays", wrap("[" + ",".join(row_arr(r) for r in range(6)) + "]"), "no_table"),
    ("one column objects", wrap("[" + ",".join('{"only":%d}' % r for r in range(40)) + "]"), "no_table"),
], ids=lambda v: v if isinstance(v, str) and len(v) < 40 and " " in v else None)
def test_blocks_that_must_stay_unchanged(name, text, reason):
    assert len(text) >= sd.MIN_BLOCK_CHARS, name
    r = sd.rewrite_text(text)
    assert not r.changed and r.text == text, name
    assert r.skipped.get(reason) == 1, (name, r.skipped)


def test_block_under_min_chars_is_left_alone():
    old = "[" + ",".join('{"alpha":%d,"beta":%d}' % (i, i) for i in range(20)) + "]"
    assert len(old) < sd.MIN_BLOCK_CHARS
    r = sd.rewrite_text(old)
    assert not r.changed and r.text == old and r.skipped == {"short_block": 1}


def test_block_that_already_holds_columns_and_rows_is_left_alone():
    arr = "[" + ",".join(row_obj(r) for r in range(5)) + "]"
    text = '{"info":{"columns":3,"rows":9},"data":%s}' % arr
    r = sd.rewrite_text(text)
    assert not r.changed and r.skipped.get("has_columns_rows") == 1
    # and the layer's own output is never rewritten again
    once = sd.rewrite_text(arr)
    assert once.changed
    again = sd.rewrite_text(once.text.ljust(sd.MIN_BLOCK_CHARS + 1))
    assert not again.changed


def test_oversized_and_non_json_blocks_are_left_alone():
    big = "[" + ",".join(row_obj(r) for r in range(900)) + "]"
    assert len(big) > sd.MAX_BLOCK_CHARS
    r = sd.rewrite_text(big)
    assert not r.changed and r.skipped.get("size") == 1
    prose = "hello world " * 200
    assert not sd.rewrite_text(prose).changed
    assert sd.rewrite_text(prose).skipped == {"no_json": 1}


def test_json_fence_in_prose_is_rewritten_and_the_prose_is_not():
    arr = "[" + ",".join(row_obj(r) for r in range(4)) + "]"
    text = "Here is the data:\n```json\n%s\n```\nAnd code:\n```python\nx = %s\n```\nbye" % (arr, arr)
    r = sd.rewrite_text(text)
    assert r.changed
    assert r.text.startswith("Here is the data:\n```json\n" + table_text(4) + "\n```\nAnd code:\n```python\nx = ")
    assert r.text.endswith("x = %s\n```\nbye" % arr)


# ------------------------------------------------------------------ property: lossless over random tables


def _rand_scalar(rng):
    pick = rng.randrange(9)
    if pick == 0:
        return rng.randrange(-10**6, 10**6)
    if pick == 1:
        return rng.choice([0.5, -0.0, 1e5, 1.25e-7, 3.0])
    if pick == 2:
        return rng.choice([True, False, None])
    if pick == 3:
        return 10 ** rng.randrange(19, 40) + rng.randrange(1000)
    alphabet = ['a', 'b', ' ', '"', '\\', '{', '}', '[', ']', ',', ':', '\n', '\t', '\u00e9', '\u4e2d', '\U0001f600', '/', "'"]
    return "".join(rng.choice(alphabet) for _ in range(rng.randrange(0, 30)))


def _rand_value(rng, depth=0):
    if depth < 2 and rng.random() < 0.2:
        if rng.random() < 0.5:
            return [_rand_value(rng, depth + 1) for _ in range(rng.randrange(0, 4))]
        return {"n%d" % i: _rand_value(rng, depth + 1) for i in range(rng.randrange(0, 4))}
    return _rand_scalar(rng)


def _rand_doc(rng):
    keys = ["field_%d_%s" % (i, "k" * rng.randrange(8, 30)) for i in range(rng.randrange(2, 8))]
    rows = []
    for _ in range(rng.randrange(3, 40)):
        ks = list(keys)
        roll = rng.random()
        if roll < 0.1:
            rng.shuffle(ks)
        elif roll < 0.2:
            ks = ks[:-1]
        elif roll < 0.25:
            ks = ks + ["x_extra"]
        rows.append({k: _rand_value(rng) for k in ks})
    doc = {"head": _rand_value(rng), "table": rows, "tail": [_rand_value(rng) for _ in range(3)]}
    if rng.random() < 0.3:
        doc = {"outer": doc, "pad": "p" * rng.randrange(0, 600)}
    if rng.random() < 0.3:
        doc = [doc]
    kw = rng.choice([{}, {"indent": 2}, {"indent": 1}, {"separators": (",", ":")}, {"ensure_ascii": False}])
    return json.dumps(doc, **kw)


def test_random_tables_round_trip_exactly():
    rng = random.Random(20261221)
    rewritten = unchanged = 0
    for n in range(500):
        text = _rand_doc(rng)
        r = sd.rewrite_text(text)
        if r.changed:
            rewritten += 1
            assert len(r.text) < len(text), n
            assert roundtrips(text, r.text), (n, text[:200])
            assert r.chars_removed == len(text) - len(r.text)
        else:
            unchanged += 1
            assert r.text == text
    # The generator must exercise both outcomes, or the equalities above prove nothing.
    assert rewritten >= 150 and unchanged >= 20, (rewritten, unchanged)


# ------------------------------------------------------------------ modes, scope, switches


def ev(sink):
    return sink.by_layer("schema_delta")


def text_of(body, i=0):
    return body["messages"][i]["content"][0]["text"]


def tool_of(body, i=0):
    return body["messages"][i]["content"][0]["content"]


TABLE_IN = "[" + ",".join(row_obj(r) for r in range(6)) + "]"


def test_off_is_byte_identical_and_records_nothing():
    b = body_with(TABLE_IN)
    sink = lk.MemorySink()
    for env in ({}, {"CHEAPER_LAYER_SCHEMA_DELTA": "off"}, {"CHEAPER_LAYER_SCHEMA_DELTA": "garbage"}):
        out, ctx = sd.pre_forward(b, sink=sink, env=env)
        assert out is b and ctx is None
    assert ev(sink) == []


def test_shadow_changes_nothing_but_reports_both_scopes():
    b = body_with(TABLE_IN)
    before = copy.deepcopy(b)
    sink = lk.MemorySink()
    out, ctx = sd.pre_forward(b, sink=sink, env=SHADOW)
    assert out is b and b == before and ctx.applied is False
    (e,) = ev(sink)
    assert e.action == "shadow" and e.applied is False and e.est_tokens_avoided and e.est_basis == sd.EST_BASIS
    assert e.detail["text"]["tables"] == 1 and "tool_result" in e.detail and e.detail["tool_result"]["tables"] == 0
    assert e.detail["scope"] == "text"


def test_on_rewrites_the_text_scope_by_default_and_leaves_the_input_untouched():
    b = body_with(TABLE_IN)
    before = copy.deepcopy(b)
    sink = lk.MemorySink()
    out, ctx = sd.pre_forward(b, sink=sink, env=ON)
    assert b == before and out is not b and ctx.applied
    assert text_of(out) == table_text(6) and roundtrips(TABLE_IN, text_of(out))
    (e,) = ev(sink)
    assert e.action == "apply" and e.applied and e.est_tokens_avoided == int(ctx.est_tokens) > 0


def test_scope_selection_text_tool_result_both():
    content = [{"type": "text", "text": TABLE_IN},
               {"type": "tool_result", "tool_use_id": "t", "content": TABLE_IN},
               {"type": "tool_result", "tool_use_id": "u",
                "content": [{"type": "text", "text": TABLE_IN}, {"type": "image", "source": {}}]}]
    b = {"model": "m", "max_tokens": 5, "messages": [{"role": "user", "content": content}]}
    new = table_text(6)

    def run(scope):
        env = dict(ON)
        if scope:
            env["CHEAPER_SCHEMA_DELTA_SCOPE"] = scope
        out, _ = sd.pre_forward(b, env=env)
        c = out["messages"][0]["content"]
        return c[0]["text"], c[1]["content"], c[2]["content"][0]["text"], c[2]["content"][1]

    assert run(None) == (new, TABLE_IN, TABLE_IN, {"type": "image", "source": {}})
    assert run("text") == (new, TABLE_IN, TABLE_IN, {"type": "image", "source": {}})
    assert run("tool_result") == (TABLE_IN, new, new, {"type": "image", "source": {}})
    assert run("both") == (new, new, new, {"type": "image", "source": {}})
    assert run("nonsense") == (new, TABLE_IN, TABLE_IN, {"type": "image", "source": {}})   # a typo falls back to text


def test_shadow_reports_the_tool_result_scope_apart_even_when_scope_is_text():
    b = body_with(TABLE_IN, tool=True)
    sink = lk.MemorySink()
    out, _ = sd.pre_forward(b, sink=sink, env=SHADOW)
    assert out is b
    (e,) = ev(sink)
    assert e.detail["tool_result"]["tables"] == 1 and e.detail["text"]["tables"] == 0
    assert e.action == "skip:none" and e.est_tokens_avoided is None      # the chosen scope (text) has nothing
    sink2 = lk.MemorySink()
    sd.pre_forward(b, sink=sink2, env={**SHADOW, "CHEAPER_SCHEMA_DELTA_SCOPE": "tool_result"})
    assert ev(sink2)[0].action == "shadow" and ev(sink2)[0].est_tokens_avoided


def test_system_text_and_assistant_text_scope():
    b = {"model": "m", "max_tokens": 5, "system": TABLE_IN,
         "messages": [{"role": "assistant", "content": [{"type": "text", "text": TABLE_IN}]},
                      {"role": "user", "content": "hi"}]}
    out, _ = sd.pre_forward(b, env=ON)
    assert out["system"] == table_text(6)
    assert out["messages"] == b["messages"]                       # assistant text is never touched


def test_kill_switches_and_literal_header_stand_the_layer_down():
    b = body_with(TABLE_IN)
    out, ctx = sd.pre_forward(b, env={**ON, "CHEAPER_LAYERS_DISABLE": "1"})
    assert out is b and ctx is None
    for h in ({"x-cheaper-layers-off": "all"}, {"x-cheaper-layers-off": "schema_delta"},
              {"X-Cheaper-Layers-Off": "other, schema_delta"}):
        out, ctx = sd.pre_forward(b, headers=h, env=ON)
        assert out is b and ctx is None, h
    sink = lk.MemorySink()
    out, ctx = sd.pre_forward(b, headers={"x-cheaper-literal": "1"}, sink=sink, env=ON)
    assert out is b and ev(sink)[0].action == "skip:literal" and not ev(sink)[0].applied
    out, ctx = sd.pre_forward(b, headers={"x-cheaper-layers-off": "something_else"}, env=ON)
    assert out is not b                                            # an unrelated name does not switch it off


def test_provider_and_shape_guards_never_raise():
    b = body_with(TABLE_IN)
    assert sd.pre_forward(b, provider="openai", env=ON)[0] is b
    for bad in (None, 5, "x", [], {}, {"model": "m", "messages": "no"}, {"model": "m", "messages": [None, 3, "x"]},
                {"model": "m", "messages": [{"role": "user", "content": None}]},
                {"model": "m", "messages": [{"role": "user", "content": [None, 7, {"type": "text"}, {"type": "tool_result"}]}]}):
        out, _ = sd.pre_forward(bad, env=ON)
        assert out is bad


def test_memo_gives_the_same_output_and_the_next_turn_reproduces_the_last():
    first = sd.rewrite_text(TABLE_IN)
    second = sd.rewrite_text(TABLE_IN)                           # a memo hit
    sd.clear_memo()
    third = sd.rewrite_text(TABLE_IN)                            # recomputed
    assert first.text == second.text == third.text and first.key_chars == second.key_chars == third.key_chars
    t1 = body_with(TABLE_IN)
    t2 = copy.deepcopy(t1)
    t2["messages"] += [{"role": "assistant", "content": "ok"}, {"role": "user", "content": "more " + TABLE_IN}]
    o1, _ = sd.pre_forward(t1, env=ON)
    o2, _ = sd.pre_forward(t2, env=ON)
    assert o2["messages"][0] == o1["messages"][0]                # prefix stability: turn N+1 repeats turn N's bytes
    sd.clear_memo()
    o2b, _ = sd.pre_forward(t2, env=ON)
    assert o2b == o2


def test_untouched_messages_are_shared_not_copied():
    b = {"model": "m", "max_tokens": 5, "messages": [
        {"role": "user", "content": "plain"}, {"role": "assistant", "content": "a"},
        {"role": "user", "content": [{"type": "text", "text": TABLE_IN}]}]}
    out, _ = sd.pre_forward(b, env=ON)
    assert out["messages"][0] is b["messages"][0] and out["messages"][1] is b["messages"][1]
    assert out["messages"][2] is not b["messages"][2]


def small_table(offset: int) -> str:
    return "[" + ",".join('{"k_alpha":"v%02d","k_beta":"w%02d","k_gamma":"x%02d","k_delta":"y%02d",'
                          '"k_epsilon":"z%02d"}' % ((offset + i,) * 5) for i in range(40)) + "]"


def test_cross_block_repeat_and_quote_back_are_counted_never_rewritten_in_shadow():
    # Two blocks with the same five keys; the assistant quotes one key:value pair back. Counted only.
    b = {"model": "m", "max_tokens": 5, "messages": [
        {"role": "user", "content": [{"type": "text", "text": small_table(0)}]},
        {"role": "assistant", "content": [{"type": "text", "text": 'the value is "k_alpha": "v01" here'}]},
        {"role": "user", "content": [{"type": "text", "text": small_table(50)}]}]}
    sink = lk.MemorySink()
    out, _ = sd.pre_forward(b, sink=sink, env=SHADOW)
    assert out is b
    d = ev(sink)[0].detail
    header = ",".join('"%s"' % k for k in ("k_alpha", "k_beta", "k_gamma", "k_delta", "k_epsilon"))
    assert d["text"]["tables"] == 2 and d["cross_block_repeats"] == 1 and d["cross_block_key_chars"] == len(header)
    assert d["quote_probes"] >= 1 and d["quote_hits"] == 1
    sink2 = lk.MemorySink()
    sd.pre_forward(b, sink=sink2, env=ON)
    assert "cross_block_repeats" not in ev(sink2)[0].detail          # `on` never evaluates the probe


def test_rewrite_text_never_raises_on_garbage():
    nasty = [None, 5, 1.5, b"[]", {}, [], "", "{", "[", "[" * 5000, "{" * 5000, "\x00" * 3000, "]" * 3000,
             '[{"a":1,' * 400, "[" * 400 + "]" * 400, "\ud800" * 2000, "[" + "1," * 2000 + "1]", '{"a":' * 900]
    for g in nasty:
        r = sd.rewrite_text(g)
        assert r.changed is False
    deep = "[" * 2000 + "{" + ",".join('"k%d":1' % i for i in range(200)) + "}" + "]" * 2000
    assert sd.rewrite_text(deep.ljust(1300, " ")).changed is False


def test_large_inputs_stay_inside_the_latency_budget():
    rows = [{"id": i, "name": "item %d" % i, "description": "some words here", "price": i * 1.5,
             "tags": ["a", "b"], "nested": {"x": i}} for i in range(1500)]
    big = json.dumps(rows)
    assert 100_000 < len(big) <= sd.MAX_BLOCK_CHARS
    t0 = time.perf_counter()
    r = sd.rewrite_text(big)
    dt_ms = (time.perf_counter() - t0) * 1000.0
    assert r.changed and roundtrips(big, r.text)
    assert dt_ms < latency_budget_ms(), dt_ms
    sd.clear_memo()
    wide = json.dumps({"k%d" % i: [{"a_%d" % j: j, "b_key_name": "v" * 20, "c_key_name": [1, 2]} for j in range(4)]
                       for i in range(1500)})[:sd.MAX_BLOCK_CHARS]
    t0 = time.perf_counter()
    sd.rewrite_text(wide)
    assert (time.perf_counter() - t0) * 1000.0 < latency_budget_ms()


# ------------------------------------------------------------------ negative controls


def _drop_last_row(real):
    """A deliberately broken table builder: it loses the last row."""
    def broken(s, elems):
        t = real(s, elems)
        if t is None:
            return None
        return sd._Table(t.text[:t.text.rindex(",[")] + "]}", t.rows, t.key_chars_removed, t.frags, t.shape, t.header_chars)
    return broken


def test_control_a_corrupting_builder_is_stopped_only_by_the_round_trip_proof(monkeypatch):
    old = TABLE_IN
    monkeypatch.setattr(sd, "_try_table", _drop_last_row(sd._try_table))
    sd.clear_memo()
    guarded = sd.rewrite_text(old)
    assert not guarded.changed and guarded.text == old and guarded.skipped.get("proof_failed") == 1
    # Remove the proof (always true): the very same corrupt builder now ships a rewrite that loses a row,
    # and this module's own independent check sees it. That is what the proof is for.
    monkeypatch.setattr(sd, "_prove", lambda a, b: True)
    sd.clear_memo()
    unguarded = sd.rewrite_text(old)
    assert unguarded.changed and not roundtrips(old, unguarded.text)


def test_control_the_proof_rejects_each_kind_of_corruption_and_accepts_the_right_text():
    old = TABLE_IN
    good = table_text(6)
    assert sd._prove(old, good)
    cells = row_arr(5)
    assert not sd._prove(old, good.replace(row_arr(5), row_arr(4)))                  # a repeated row
    assert not sd._prove(old, good.replace(pad(2, 3), pad(2, 4)))                   # one changed cell
    assert not sd._prove(old, good.replace('"%s"' % pad(0, 0), "0"))                 # a changed type
    assert not sd._prove(old, good.replace(cells, cells[:-2] + "]"))                 # a short row
    assert not sd._prove(old, "not json")
    assert not sd._prove(old, good.replace(HEADER, HEADER.replace(KEYS[0], KEYS[1], 1)))  # a wrong column name


def test_control_the_70_percent_rule_is_what_keeps_a_ragged_array_whole(monkeypatch):
    objs = [row_obj(r) for r in range(10)]
    for i in range(4):
        objs[9 - i] = '{"other_shape_%d_padding_padding_padding_padding":"%s"}' % (i, "q" * 50)
    ragged = "[" + ",".join(objs) + "]"
    assert not sd.rewrite_text(ragged).changed
    assert sd._conforms(7, 10) and not sd._conforms(6, 10) and sd._conforms(10, 10) and not sd._conforms(0, 3)
    # With the rule removed the very same input IS rewritten (and the proof still passes: full-form rows are
    # lossless). So the assertion above fails if anyone loosens the rule.
    monkeypatch.setattr(sd, "_conforms", lambda c, n: True)
    sd.clear_memo()
    loose = sd.rewrite_text(ragged)
    assert loose.changed and roundtrips(ragged, loose.text)


# ------------------------------------------------------------------ the generic stage and the catalog


def test_catalog_row_replaces_the_held_row_and_the_ids_stay_unique():
    assert "schema_delta" in C.NAMES and "schema_delta" in C.CODE_NAMES and "schema_delta" in C.RUN_NAMES
    assert "schema_delta" not in {r["id"] for r in C.HELD_ROWS}
    assert "schema_delta" in lk.LAYERS
    row = C.BY_ID["schema_delta"]
    assert row["kind"] == "code" and row["doc"].endswith("dead-branch-set-schema-delta.md")
    assert C.load("schema_delta") is sd and callable(sd.pre_forward)


def test_generic_stage_runs_it_and_books_the_estimate_only_after_a_successful_call():
    rows = []

    def record(layer, **kw):
        rows.append((layer, kw))

    ml.COUNTERS.reset()
    b = body_with(TABLE_IN)
    out, _h, done = ml.apply_more(b, {"x-api-key": "t"}, req_headers={}, session="s", model="m",
                                  record_event=record, env=ON)
    assert text_of(out) == table_text(6)
    assert rows == []                                         # nothing booked before the call returns
    done({"status": 200, "usage_source": "body", "request_id": "r1", "input_tokens": 5, "output_tokens": 1,
          "cache_read": 0, "cache_create_5m": 0, "cache_create_1h": 0})
    assert [r[0] for r in rows] == ["schema_delta"]
    assert rows[0][1]["tokens_avoided"] > 0 and rows[0][1]["basis"] == sd.EST_BASIS
    rows.clear()
    out2, _h, done2 = ml.apply_more(b, {"x-api-key": "t"}, req_headers={}, session="s", model="m",
                                    record_event=record, env=SHADOW)
    assert out2 is b
    done2({"status": 200, "usage_source": "body", "request_id": "r2", "input_tokens": 5, "output_tokens": 1,
           "cache_read": 0, "cache_create_5m": 0, "cache_create_1h": 0})
    assert rows == []                                         # a shadow would-save is never booked
    ml.COUNTERS.reset()
