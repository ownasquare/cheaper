"""loop_unroll: a pure, sound unroller of small constant Python loops, and its shadow seam.

What is worth pinning is the negative space: unrolling usually GROWS the text, so the layer must leave a
loop alone unless the estimator says it shrinks, and it must leave alone every loop whose body it cannot
copy safely. Each refusal below is paired with a control that IS rewritten, so the test fails if the rule
is deleted and also fails if the fixture never could have been rewritten.
"""

import pytest

import layer_kit as lk
import loop_unroll as lu

REAL_LAYERS = lk.LAYERS        # captured at import, before the seam tests patch the list


def est(s: str) -> int:
    return lk.est_tokens(len(s))


# ----------------------------------------------------------------- the spec test, and the saving


def test_spec_a_four_iteration_loop_is_expanded_and_the_text_shrinks():
    src = "x = 0\nfor i in range(4):\n    x+=i\nprint(x)\n"
    r = lu.unroll(src)
    assert r.text == "x = 0\nx+=0\nx+=1\nx+=2\nx+=3\nprint(x)\n"
    assert r.applied == 1 and r.loops[0].skip is None and r.loops[0].n == 4
    assert est(r.text) < est(src)                         # the spec asserts expansion; this asserts a saving
    assert r.tokens_avoided == est(src) - est(r.text) >= 1


def test_spec_a_loop_over_the_threshold_is_left_intact_and_the_threshold_is_the_only_reason():
    src = "for i in range(9):\n    a\n"
    r = lu.unroll(src)
    assert r.text == src and r.applied == 0 and r.loops[0].skip == "too_many" and r.loops[0].n == 9
    wide = lu.unroll(src, max_iter=9)                     # same text, one knob: now it is rewritten
    assert wide.applied == 1 and wide.text == "a\n" * 9 and est(wide.text) < est(src)


def test_a_loop_that_would_grow_is_left_intact():
    src = "for i in range(4):\n    log_line = 'row %d of the report is ready' % i\n"
    r = lu.unroll(src)
    assert r.text == src and r.applied == 0 and r.tokens_avoided == 0
    lp = r.loops[0]
    assert lp.skip == "grows" and lp.after > lp.before and not lp.shrinks


def test_a_saving_below_one_estimated_token_is_not_taken():
    # one body line of 6 characters at N=4 shortens the text by 5 characters, which stays in the same
    # estimator bucket: the text is left alone rather than rewritten for nothing.
    src = "for i in range(4):\n    aaaaaa\n"
    r = lu.unroll(src)
    assert r.text == src and r.applied == 0
    assert est("aaaaaa\n" * 4) >= est(src)


def test_a_loop_whose_saving_vanishes_in_the_whole_text_estimate_is_left_alone():
    loop = "for i in range(2):\n    " + "b" * 19 + "\n"
    alone = lu.unroll(loop)
    assert alone.applied == 1 and est(alone.text) == est(loop) - 1   # the loop on its own shrinks one token
    padded = "a\n" + loop                                             # two more characters: same bucket
    r = lu.unroll(padded)
    assert r.text == padded and r.applied == 0 and r.loops[0].skip == "no_net_gain"
    assert est("a\n" + "b" * 19 + "\n" + "b" * 19 + "\n") == est(padded)


@pytest.mark.parametrize("n", range(1, 9))
@pytest.mark.parametrize("c", [1, 2, 3, 5, 8, 13, 21, 34])
def test_the_break_even_matches_text_built_by_hand(n, c):
    """The expectation is built here, from string arithmetic, not from the module under test."""
    src = "for i in range(%d):\n    %s\n" % (n, "a" * c)
    by_hand = ("a" * c + "\n") * n
    r = lu.unroll(src)
    if est(by_hand) < est(src):
        assert r.applied == 1 and r.text == by_hand
    else:
        assert r.applied == 0 and r.text == src


def test_range_with_start_stop_and_step_and_negative_steps():
    assert lu.unroll("for i in range(2, 5):\n    a(i)\n").loops[0].skip == "body_call"   # shape only
    r = lu.unroll("for i in range(5, 1, -2):\n    x=i\n")
    assert r.text == "x=5\nx=3\n" and r.loops[0].n == 2
    assert lu.unroll("for i in range(0, 4, 0):\n    x=i\n").loops[0].skip == "not_literal"


def test_tuple_and_list_items_use_their_own_source_text():
    r = lu.unroll("for s in (\"a\", \"b\"):\n    x=s\n")
    assert r.text == "x=\"a\"\nx=\"b\"\n"
    r = lu.unroll("for v in [1, 2.5]:\n    x=v\n")
    assert r.text == "x=1\nx=2.5\n"
    r = lu.unroll("for v in (None, True):\n    x=v\n")
    assert r.text == "x=None\nx=True\n"


# ------------------------------------------------------- refusals, each paired with a control


def _one(src):
    return lu.unroll(src)


def _refused(src, reason):
    r = _one(src)
    assert r.text == src and r.applied == 0, r
    assert r.loops and r.loops[0].skip == reason, r.loops
    return r


# (id, a body that must be refused, the same loop without the offending part, the reason code)
PAIRS = [
    ("break", "for i in range(2):\n    if a: break\n", "for i in range(2):\n    if a: x=i\n", "body_break"),
    ("continue", "for i in range(2):\n    if a: continue\n", "for i in range(2):\n    if a: x=i\n",
     "body_continue"),
    ("return", "def f():\n    for i in range(2):\n        if a: return i\n    return 0\n",
     "def f():\n    for i in range(2):\n        if a: x=i\n    return 0\n", "body_return"),
    ("yield", "def f():\n    for i in range(2):\n        yield i\n",
     "def f():\n    for i in range(2):\n        z=i\n", "body_yield"),
    ("await", "async def f():\n    for i in range(2):\n        await i\n",
     "async def f():\n    for i in range(2):\n        z=i\n", "body_await"),
    ("call", "for i in range(2):\n    f(i)\n", "for i in range(2):\n    z=i\n", "body_call"),
    ("lambda", "for i in range(2):\n    g=lambda:i\n", "for i in range(2):\n    g=i\n", "body_lambda"),
    ("comprehension", "for i in range(2):\n    y=[i for _ in a]\n", "for i in range(2):\n    y=[i]\n",
     "body_listcomp"),
    ("walrus", "for i in range(2):\n    (y:=i)\n", "for i in range(2):\n    y=i\n", "body_namedexpr"),
    ("nested loop", "for i in range(2):\n    for j in a: pass\n", "for i in range(2):\n    pass\n", "body_for"),
    ("rebinds", "for i in range(2):\n    i=1\n", "for i in range(2):\n    z=i\n", "rebinds_var"),
    ("del", "for i in range(2):\n    del i\n", "for i in range(2):\n    z=i\n", "rebinds_var"),
    ("read after the loop", "for i in range(2):\n    x=i\nprint(i)\n",
     "for i in range(2):\n    x=i\nprint(x)\n", "var_used_outside"),
    ("global", "def f():\n    global i\n    for i in range(2):\n        z=i\n",
     "def f():\n    for i in range(2):\n        z=i\n", "var_declared_outer"),
    ("range shadowed", "range=f\nfor i in range(2):\n    z=i\n", "for i in range(2):\n    z=i\n",
     "range_shadowed"),
    ("star import", "from m import *\nfor i in range(2):\n    z=i\n", "for i in range(2):\n    z=i\n",
     "range_shadowed"),
    ("else", "for i in range(2):\n    z=i\nelse:\n    y=1\n", "for i in range(2):\n    z=i\n", "has_else"),
]

PAIRS += [
    ("multi-line string", "for i in range(2):\n    z='''a\n    b'''\n", "for i in range(2):\n    z='a b'\n",
     "multiline_expr"),
    ("continuation", "for i in range(2):\n    z=1+\\\n    i\n", "for i in range(2):\n    z=1+i\n",
     "continuation"),
    ("inline body", "for i in range(2): z=i\n", "for i in range(2):\n    z=i\n", "inline_body"),
    ("ragged comment", "for i in range(2):\n    z=i\n  # c\n    y=i\n",
     "for i in range(2):\n    z=i\n    # c\n    y=i\n", "ragged_indent"),
    ("split header", "for i in (1,\n          2):\n    z=i\n", "for i in (1, 2):\n    z=i\n",
     "multiline_header"),
    ("tuple target", "for a, b in (1, 2):\n    z=a\n", "for a in (1, 2):\n    z=a\n", "target_not_name"),
    ("non-constant item", "for f in (a, b):\n    z=f\n", "for f in (1, 2):\n    z=f\n", "non_constant_items"),
    ("f-string item", "for f in (f\"a\", \"b\"):\n    z=f\n", "for f in (\"a\", \"b\"):\n    z=f\n",
     "non_constant_items"),
    ("long item", "for s in ('" + "a" * 41 + "', 'b'):\n    z=s\n", "for s in ('a', 'b'):\n    z=s\n",
     "item_too_long"),
    ("multi-line item", "for s in ('''a\nb''', 'c'):\n    z=s\n", "for s in ('a', 'c'):\n    z=s\n",
     "multiline_item"),
    ("variable bound", "for i in range(n):\n    z=i\n", "for i in range(2):\n    z=i\n", "not_literal"),
    ("iterating a name", "for i in xs:\n    z=i\n", "for i in (1, 2):\n    z=i\n", "not_literal"),
    ("iterating a string", "for c in 'ab':\n    z=c\n", "for c in ('a', 'b'):\n    z=c\n", "not_literal"),
    ("zero step", "for i in range(0, 4, 0):\n    z=i\n", "for i in range(0, 4, 2):\n    z=i\n", "not_literal"),
    ("empty range", "for i in range(0):\n    z=i\n", "for i in range(1):\n    z=i\n", "empty"),
    ("empty tuple", "for i in ():\n    z=i\n", "for i in (1,):\n    z=i\n", "empty"),
    ("too many items", "for i in (1, 2, 3, 4, 5, 6, 7, 8, 9):\n    a\n",
     "for i in (1, 2, 3, 4, 5, 6, 7, 8):\n    a\n", "too_many"),
    ("too many range", "for i in range(9):\n    a\n", "for i in range(8):\n    a\n", "too_many"),
    ("nested def", "for i in range(2):\n    def g(): pass\n", "for i in range(2):\n    g=i\n",
     "body_functiondef"),
    ("nested class", "for i in range(2):\n    class C: pass\n", "for i in range(2):\n    g=i\n",
     "body_classdef"),
    ("nested while", "for i in range(2):\n    while a: pass\n", "for i in range(2):\n    pass\n",
     "body_while"),
]


@pytest.mark.parametrize("name,bad,good,reason", PAIRS, ids=[p[0] for p in PAIRS])
def test_a_loop_the_layer_cannot_copy_safely_is_left_alone(name, bad, good, reason):
    _refused(bad, reason)
    ok = _one(good)
    assert ok.applied == 1 and ok.text != good and ok.loops[0].skip is None, (name, ok.loops)


def test_every_documented_refusal_reason_has_a_pair_above():
    seen = {p[3] for p in PAIRS}
    assert {"body_break", "body_continue", "body_return", "body_yield", "body_await", "body_call",
            "body_lambda", "body_listcomp", "body_namedexpr", "body_for", "rebinds_var", "var_used_outside",
            "var_declared_outer", "range_shadowed", "has_else", "multiline_expr", "continuation",
            "inline_body", "ragged_indent", "multiline_header", "target_not_name", "non_constant_items",
            "item_too_long", "multiline_item", "not_literal", "empty", "too_many", "body_functiondef",
            "body_classdef", "body_while"} <= seen


def test_a_range_loop_is_unaffected_by_a_shadowed_range_when_the_bound_is_a_tuple():
    r = _one("range=f\nfor i in (1, 2):\n    z=i\n")
    assert r.applied == 1 and r.text == "range=f\nz=1\nz=2\n"


def test_a_loop_variable_that_is_only_stored_elsewhere_does_not_block_the_rewrite():
    # loop 1 may go: the other `i` in the scope is a store. Loop 2 may not: loop 1's body reads `i`
    # (judged on the ORIGINAL text, so the answer never depends on the order the loops are taken in).
    r = _one("for i in range(2):\n    z=i\nfor i in range(2):\n    y=3\n")
    assert r.text == "z=0\nz=1\nfor i in range(2):\n    y=3\n" and r.applied == 1
    assert [lp.skip for lp in r.loops] == [None, "var_used_outside"]


# ------------------------------------------------ the verification gate and unsafe text


def test_a_negative_item_under_a_power_is_caught_by_the_ast_gate():
    bad = "for i in (-1, 2):\n    z=i**2\n"                 # `z=-1**2` would parse as -(1**2)
    r = _one(bad)
    assert r.text == bad and r.verify_fail and r.applied == 0 and r.loops[0].skip == "verify_fail"
    ok = _one("for i in (-1, 2):\n    z=i+2\n")
    assert ok.applied == 1 and ok.text == "z=-1+2\nz=2+2\n"


def test_an_int_attribute_on_the_loop_variable_is_caught_by_the_ast_gate():
    bad = "for i in (1, 2):\n    z=i.real\n"                 # `z=1.real` is a syntax error
    r = _one(bad)
    assert r.text == bad and r.verify_fail and r.loops[0].skip == "verify_fail"


def test_one_loop_that_fails_the_gate_does_not_stop_a_good_loop_beside_it():
    src = "for i in (-1, 2):\n    z=i**2\nfor j in range(2):\n    y=j\n"
    r = _one(src)
    assert r.text == "for i in (-1, 2):\n    z=i**2\ny=0\ny=1\n"
    assert r.applied == 1 and not r.verify_fail
    assert [lp.skip for lp in r.loops] == ["verify_fail", None]


@pytest.mark.parametrize("src,flag", [
    ("for i in range(2):\r\n    z=i\r\n", "unsafe_text"),
    ("for i in range(2):\x0c\n    z=i\n", "unsafe_text"),
    ("z = '\u2028'\nfor i in range(2):\n    y=i\n", "unsafe_text"),
    ("x=1\n" * 30000, "unsafe_text"),
    ("for i in range(2:\n", "parse_fail"),
])
def test_text_the_layer_cannot_trust_is_returned_unchanged(src, flag):
    r = _one(src)
    assert r.text == src and getattr(r, flag) and r.applied == 0 and r.loops == ()


def test_a_fault_returns_the_callers_own_text(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(lu, "_unroll", boom)
    r = lu.unroll("for i in range(2):\n    z=i\n")
    assert r.fault and r.text == "for i in range(2):\n    z=i\n" and r.applied == 0
    assert lu.unroll(None).fault and lu.unroll(None).text == ""


# --------------------------------------------------------------- layout and substitution


def test_the_attribute_and_the_string_that_look_like_the_loop_variable_are_not_touched():
    r = _one("for i in range(2):\n    x=o.i+i\n    y='i'+i\n")
    assert r.text == "x=o.i+0\ny='i'+0\nx=o.i+1\ny='i'+1\n"


def test_non_ascii_text_before_the_variable_does_not_shift_the_edit():
    r = _one("for i in range(2):\n    x='é'+i\n")
    assert r.text == "x='é'+0\nx='é'+1\n"


def test_a_loop_in_a_function_keeps_its_indent_and_the_lines_around_it():
    src = "def f():\n    a=1\n    for i in range(2):\n        x=i\n    return x\n"
    assert _one(src).text == "def f():\n    a=1\n    x=0\n    x=1\n    return x\n"


def test_tab_indentation_is_kept():
    r = _one("for i in range(2):\n\tx=i\n")
    assert r.text == "x=0\nx=1\n"
    r = _one("def f():\n\tfor i in range(2):\n\t\tx=i\n\treturn x\n")
    assert r.text == "def f():\n\tx=0\n\tx=1\n\treturn x\n"


def test_comments_outside_the_loop_survive_and_a_body_comment_is_copied():
    src = "# keep\nfor i in range(2):\n    x=i  # body\nprint(1)  # tail\n"
    assert _one(src).text == "# keep\nx=0  # body\nx=1  # body\nprint(1)  # tail\n"


def test_a_text_without_a_final_newline_stays_without_one():
    assert _one("for i in range(2):\n    x=i").text == "x=0\nx=1"


def test_the_result_is_stable_and_a_second_pass_changes_nothing():
    src = "x = 0\nfor i in range(4):\n    x+=i\nprint(x)\n"
    once = _one(src)
    assert _one(src).text == once.text
    again = _one(once.text)
    assert again.text == once.text and again.applied == 0 and again.loops == ()


# ------------------------------------------------------ the unrolled code behaves the same

ORACLE = [
    "x = 0\nfor i in range(3):\n    x+=i\n",
    "a = [0, 0, 0]\nfor i in range(3):\n    a[i]=i*2\n",
    "s = ''\nfor c in ('a', 'b', 'c'):\n    s+=c\n",
    "t = 1\nfor k in (2, 3, -1):\n    t*=k\n",
    "d = {}\nfor n in [1, 2]:\n    d[n]=n\n",
    "x = 5\nfor i in range(2):\n    if x>3: x-=i\n",
    "x = 0\nfor i in range(3, -3, -2):\n    x+=i\n",
    "s = ''\nfor c in ('é', 'ß'):\n    s+=c+'ü'\n",
    "x = 1.5\nfor v in (2.0, 0.5):\n    x=x*v+1\n",
]


@pytest.mark.parametrize("src", ORACLE)
def test_the_unrolled_code_leaves_the_same_variables_as_the_loop(src):
    r = _one(src)
    assert r.applied == 1, r.loops
    var = r.loops[0]
    a, b = {}, {}
    exec(compile(src, "a", "exec"), a)
    exec(compile(r.text, "b", "exec"), b)
    for ns in (a, b):
        for k in ("i", "c", "k", "n", "v", "__builtins__"):
            ns.pop(k, None)
    assert a == b and var.n >= 2


# ------------------------------------------------------------------------------- the memo


def test_the_memo_returns_the_same_answer_and_computes_it_once():
    lu.memo_clear()
    src = "x = 0\nfor i in range(4):\n    x+=i\n"
    a = lu.unroll_cached(src)
    assert lu.memo_size()[0] == 1 and a.text == lu.unroll(src).text
    assert lu.unroll_cached(src) is a and lu.memo_size()[0] == 1


def test_the_memo_is_bounded_by_entries_and_by_characters(monkeypatch):
    lu.memo_clear()
    monkeypatch.setattr(lu, "_MEMO_MAX_ENTRIES", 3)
    for k in range(10):
        lu.unroll_cached("for i in range(2):\n    z%d=i\n" % k)
    assert lu.memo_size()[0] == 3
    lu.memo_clear()
    monkeypatch.setattr(lu, "_MEMO_MAX_ENTRIES", 256)
    monkeypatch.setattr(lu, "_MEMO_MAX_CHARS", 10)
    lu.unroll_cached("for i in range(2):\n    zzzzzz=i\n")
    assert lu.memo_size() == (0, 0)
    lu.memo_clear()


def test_a_fault_is_not_memoized(monkeypatch):
    lu.memo_clear()
    monkeypatch.setattr(lu, "_unroll", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    assert lu.unroll_cached("for i in range(2):\n    z=i\n").fault
    assert lu.memo_size()[0] == 0


# --------------------------------------------------------------------------- the seam

CODE = "x = 0\nfor i in range(4):\n    x+=i\nprint(x)\n"
UNROLLED = "x = 0\nx+=0\nx+=1\nx+=2\nx+=3\nprint(x)\n"
ON = {"CHEAPER_LAYER_LOOP_UNROLL": "on"}
SHADOW = {"CHEAPER_LAYER_LOOP_UNROLL": "shadow"}


@pytest.fixture(autouse=True)
def _layer_is_known(monkeypatch):
    """Until the layer's name is in layer_kit.LAYERS an unknown name is 'off'. Make it known for these
    tests either way, so they hold before and after the registration commit."""
    monkeypatch.setattr(lk, "LAYERS", tuple(dict.fromkeys(lk.LAYERS + (lu.LAYER,))))
    lu.memo_clear()


def fenced(code=CODE, tag="python"):
    return "```%s\n%s```" % (tag, code)


def req(*messages, **kw):
    b = {"model": "claude-x", "max_tokens": 1024, "messages": list(messages)}
    b.update(kw)
    return b


def user(text):
    return {"role": "user", "content": text}


def go(b, env=ON, **kw):
    sink = lk.MemorySink()
    out, ctx = lu.pre_forward(b, env=env, sink=sink, **kw)
    return out, ctx, sink


def test_off_by_default_changes_nothing_records_nothing_and_reads_nothing():
    b = req(user("Please explain this code:\n" + fenced()))
    out, ctx, sink = go(b, env={})
    assert out is b and ctx is None and sink.events == []


def test_shadow_counts_what_on_would_do_and_returns_the_callers_own_body():
    b = req(user("Please explain this code:\n" + fenced()))
    out, ctx, sink = go(b, env=SHADOW)
    assert out is b and ctx.applied is False
    (ev,) = sink.events
    assert ev.action == "shadow" and not ev.applied and ev.est_tokens_avoided is None
    d = ev.detail
    assert d["py_fences"] == 1 and d["loops"] == 1 and d["unrolled"] == 1 and d["would_save_tokens"] >= 1
    assert "x+=i" not in repr(ev.to_dict()) and "range(4)" not in repr(ev.to_dict())   # counts only


def test_on_rewrites_only_the_python_fence_and_only_the_path_to_it():
    first = {"role": "assistant", "content": "Sure."}
    b = req(first, user("Please explain this code:\n" + fenced()), system="be brief", tools=[{"name": "t"}])
    before = repr(b)
    out, ctx, sink = go(b)
    assert out is not b and repr(b) == before                       # the caller's body is never mutated
    assert out["messages"][1]["content"] == "Please explain this code:\n" + fenced(UNROLLED)
    assert out["messages"][0] is first and out["system"] is b["system"] and out["tools"] is b["tools"]
    (ev,) = sink.events
    assert ev.action == "apply" and ev.applied and ev.est_tokens_avoided == ctx.tokens_avoided >= 1
    assert ev.est_basis == lu.BASIS


def test_a_message_that_asks_for_a_fix_is_not_touched_because_the_model_may_edit_the_code():
    b = req(user("Please fix this bug:\n" + fenced()))
    out, ctx, sink = go(b)
    assert out is b and sink.events[0].detail["class_gated"] == 1
    assert sink.events[0].action == "skip:no_candidate"


def test_the_class_is_read_from_the_message_that_holds_the_fence_not_from_the_last_turn():
    b = req(user("Please explain this code:\n" + fenced()), {"role": "assistant", "content": "ok"},
            user("Now fix the bug please."))
    out, _, _ = go(b)
    assert out["messages"][0]["content"].endswith(fenced(UNROLLED))
    assert out["messages"][2] is b["messages"][2]


def test_a_tool_result_is_counted_and_never_rewritten_in_any_mode():
    use = {"type": "tool_use", "id": "tu1", "name": "Read", "input": {"file_path": "a.py"}}
    res = {"type": "tool_result", "tool_use_id": "tu1", "content": fenced()}
    b = req({"role": "assistant", "content": [use]},
            {"role": "user", "content": [res, {"type": "text", "text": "Please explain this."}]})
    for env in (ON, SHADOW):
        out, _, sink = go(b, env=env)
        assert out is b
        d = sink.events[0].detail
        assert d["tool_result_py_blocks"] == 1 and d["tool_result_py_chars"] == len(fenced())
        assert "py_fences" not in d


@pytest.mark.parametrize("content", [
    {"role": "assistant", "content": "Let me explain this code:\n" + fenced()},   # explain-class on purpose
    user("Explain:\n" + fenced(tag="")),
    user("Explain:\n" + fenced(tag="javascript")),
    user("Explain:\n" + fenced(tag="text")),
])
def test_only_python_tagged_fences_in_user_text_are_ever_rewritten(content):
    b = req(content)
    out, _, _ = go(b)
    assert out is b


def test_a_text_block_inside_a_block_list_is_rewritten_and_its_neighbours_are_not():
    blocks = [{"type": "text", "text": "Please explain:\n" + fenced()}, {"type": "text", "text": "thanks"}]
    b = req({"role": "user", "content": blocks})
    out, _, _ = go(b)
    new = out["messages"][0]["content"]
    assert new[0]["text"] == "Please explain:\n" + fenced(UNROLLED) and new[1] is blocks[1]
    assert b["messages"][0]["content"][0]["text"].endswith(fenced())


def test_the_full_fidelity_marker_in_the_header_or_in_the_fence_stops_the_rewrite():
    b = req(user("Please explain this code:\n" + fenced()))
    out, ctx, sink = go(b, headers={"x-cheaper-literal": "1"})
    assert out is b and sink.events[0].detail["literal_header"] == 1
    out, _, _ = go(b, headers={"x-cheaper-literal": "0"})
    assert out is not b
    marked = req(user("Please explain this code:\n" + fenced("# x-cheaper-literal\n" + CODE)))
    out, _, sink = go(marked)
    assert out is marked and sink.events[0].detail["literal_block"] == 1


@pytest.mark.parametrize("env,headers", [
    ({**ON, "CHEAPER_LAYERS_DISABLE": "1"}, None),
    (ON, {"x-cheaper-layers-off": "loop_unroll"}),
    (ON, {"x-cheaper-layers-off": "all"}),
    ({"CHEAPER_LAYER_LOOP_UNROLL": "maybe"}, None),
])
def test_every_kill_switch_and_a_typo_turn_the_layer_off(env, headers):
    b = req(user("Please explain this code:\n" + fenced()))
    out, ctx, sink = go(b, env=env, headers=headers)
    assert out is b and ctx is None and sink.events == []


def test_another_layers_kill_header_does_not_turn_this_one_off():
    b = req(user("Please explain this code:\n" + fenced()))
    out, _, _ = go(b, headers={"x-cheaper-layers-off": "budget"})
    assert out is not b


@pytest.mark.parametrize("b", [None, [], {"messages": []}, {"model": "m"}, {"model": "m", "messages": "x"}])
def test_a_body_that_is_not_an_anthropic_messages_request_is_left_alone(b):
    out, ctx, sink = go(b)
    assert out is b and ctx is None and sink.events == []


def test_another_provider_family_is_left_alone():
    b = req(user("Please explain this code:\n" + fenced()))
    out, ctx, _ = go(b, provider="openai")
    assert out is b and ctx is None


def test_a_fault_in_the_seam_returns_the_callers_body_and_is_counted(monkeypatch):
    monkeypatch.setattr(lu, "_plan", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    b = req(user("Please explain this code:\n" + fenced()))
    out, ctx, sink = go(b)
    assert out is b and ctx.applied is False and sink.events[0].detail == {"fault": 1}


def test_the_same_history_gives_the_same_bytes_every_turn_so_the_cached_prefix_does_not_move():
    history = [user("Please explain this code:\n" + fenced()), {"role": "assistant", "content": "ok"}]
    first, _, _ = go(req(*history, user("and again?")))
    lu.memo_clear()
    second, _, _ = go(req(*history, user("and again?")))
    assert first["messages"] == second["messages"] and first["messages"][0]["content"].endswith(
        fenced(UNROLLED))


def test_two_fences_in_one_message_are_each_judged_on_their_own():
    tup = "s = ''\nfor c in ('a', 'b'):\n    s+=c\n"
    fat = "for i in range(4):\n    log_line = 'row %d of the report is ready' % i\n"
    b = req(user("Please explain:\n" + fenced(tup) + "\nand\n" + fenced(fat)))
    out, _, sink = go(b)
    assert out["messages"][0]["content"] == (
        "Please explain:\n" + fenced("s = ''\ns+='a'\ns+='b'\n") + "\nand\n" + fenced(fat))
    d = sink.events[0].detail
    assert d["py_fences"] == 2 and d["unrolled"] == 1 and d["skip:grows"] == 1


def test_the_cold_cost_of_a_fence_heavy_request_is_far_under_the_latency_budget():
    body = req(user("Please explain:\n" + "\n".join(fenced(CODE.replace("x", "v%d" % k)) for k in range(60))))
    lu.memo_clear()
    cold = [go(body, env=SHADOW)[2].events[0].overhead_ms]
    warm = [go(body, env=SHADOW)[2].events[0].overhead_ms for _ in range(100)]
    assert cold[0] < lk.LATENCY_BUDGET_MS and (lk.p95(warm) or 0) < lk.LATENCY_BUDGET_MS


# ------------------------------------------------------------------------ the ledger row

OK_USAGE = {"status": 200, "usage_source": "body", "input_tokens": 1000}


def _rec():
    calls = []

    def rec(layer, **kw):
        calls.append((layer, kw))
    return calls, rec


def test_one_row_in_on_with_tokens_and_a_basis_and_never_a_price():
    b = req(user("Please explain this code:\n" + fenced()))
    _, ctx, _ = go(b)
    calls, rec = _rec()
    sink = lk.MemorySink()
    lu.post_usage(ctx, OK_USAGE, sink=sink, record_event=rec, model="claude-x", request_id="r1")
    (layer, kw), = calls
    assert layer == "loop_unroll" and kw["tokens_avoided"] == ctx.tokens_avoided >= 1
    assert kw["tokens_spent"] == 0 and kw["token_class"] == "cache_read" and kw["basis"] == lu.BASIS
    assert kw["model"] == "claude-x" and kw["request_id"] == "r1"
    assert not [k for k in kw if "dollar" in k or "price" in k or "cost" in k]
    assert sink.events[0].action == "observe" and sink.events[0].observed == {"input_tokens": 1000}


def test_shadow_observes_the_denominator_and_writes_no_row():
    b = req(user("Please explain this code:\n" + fenced()))
    _, ctx, _ = go(b, env=SHADOW)
    calls, rec = _rec()
    sink = lk.MemorySink()
    lu.post_usage(ctx, OK_USAGE, sink=sink, record_event=rec, model="claude-x")
    assert calls == [] and sink.events[0].observed == {"input_tokens": 1000}


@pytest.mark.parametrize("usage", [
    None, {}, {"status": 500, "usage_source": "body", "input_tokens": 5},
    {"status": 200, "usage_source": "estimate", "input_tokens": 5}, "usage"])
def test_a_call_with_no_provider_reported_usage_writes_nothing(usage):
    b = req(user("Please explain this code:\n" + fenced()))
    _, ctx, _ = go(b)
    calls, rec = _rec()
    sink = lk.MemorySink()
    lu.post_usage(ctx, usage, sink=sink, record_event=rec, model="claude-x")
    assert calls == [] and sink.events == []


def test_a_nothing_applied_request_and_a_missing_ctx_write_no_row():
    calls, rec = _rec()
    lu.post_usage(None, OK_USAGE, record_event=rec)
    _, ctx, _ = go(req(user("Please fix this bug:\n" + fenced())))
    lu.post_usage(ctx, OK_USAGE, record_event=rec, model="claude-x")
    assert calls == []


def test_a_failing_writer_never_reaches_the_request():
    _, ctx, _ = go(req(user("Please explain this code:\n" + fenced())))

    def boom(*a, **k):
        raise RuntimeError("db down")
    lu.post_usage(ctx, OK_USAGE, record_event=boom, model="claude-x")


# ------------------------------------------------------------- registered, listed, unwired


def test_the_layer_is_registered_in_layer_kit_and_off_until_asked_for():
    assert REAL_LAYERS.count("loop_unroll") == 1 and lu.LAYER == "loop_unroll"
    assert lk.layer_mode("loop_unroll", env={}) == "off"
    assert lk.layer_mode("loop_unroll", env={"CHEAPER_LAYER_LOOP_UNROLL": "on"}) == "on"
    assert lk.layer_mode("loop_unroll", env={"CHEAPER_LAYER_LOOP_UNROLL": "shadow"}) == "shadow"
    both = {"CHEAPER_LAYER_LOOP_UNROLL": "on", "CHEAPER_LAYERS_DISABLE": "1"}
    assert lk.layer_mode("loop_unroll", env=both) == "off"


def test_the_feature_row_lists_the_layer_and_the_generic_stage_runs_it():
    import features as F
    (row,) = [f for f in F.FEATURES if f.id == "loop_unroll"]
    assert row.states == F.MODES and row.live and row.wired and row.tier is None
    assert row.env == lk.ENV_PREFIX + "LOOP_UNROLL" and row.proof
    import layer_catalog as lc
    assert "loop_unroll" in lc.ADOPTED        # wired by the adoption pass: a switch is accepted, so none is flipped here
