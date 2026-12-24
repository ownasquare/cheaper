"""const_prop: a known literal replaces later uses of a name bound exactly once; the assignment stays.

The properties worth pinning are the negative ones: a name that can be rebound anywhere we cannot see is never
touched, a use that would change meaning (`-420 ** 2`) is never rewritten, and the verification gate fails closed.
"""

import glob
import os
import sys
import textwrap

import pytest

import const_prop as cp
import layer_kit as lk

PAD = "# filler line that lifts the block over the size floor\n" * 50


@pytest.fixture(autouse=True)
def _fresh_memo():
    cp.clear_memo()
    yield
    cp.clear_memo()


def blk(code):
    return PAD + textwrap.dedent(code).lstrip("\n")


def prop(code):
    text = blk(code)
    new, st = cp.propagate(text)
    return text, new, st


def ns(text):
    g = {}
    exec(compile(text, "<block>", "exec"), g)
    return {k: v for k, v in g.items() if not k.startswith("__") and not callable(v)}


def test_a_constant_use_is_replaced_and_the_assignment_is_kept():
    orig, new, st = prop('''
        WRITE_ATTEMPTS = 3
        def f():
            return WRITE_ATTEMPTS + WRITE_ATTEMPTS
        print(WRITE_ATTEMPTS)
    ''')
    assert st["reason"] == "ok" and st["replaced"] == 3 and st["names"] == 1
    assert new.endswith("WRITE_ATTEMPTS = 3\ndef f():\n    return 3 + 3\nprint(3)\n")
    assert new.startswith(PAD) and st["chars_saved"] == len(orig) - len(new) > 0


def test_a_reassigned_variable_is_left_unchanged():
    orig, new, st = prop('''
        RETRY_LIMIT = 3
        print(RETRY_LIMIT)
        RETRY_LIMIT = 4
        print(RETRY_LIMIT)
    ''')
    assert new is orig and st["reason"] == "nothing" and st["replaced"] == 0


def _h(first, tail):
    return first + "\n" + tail + "\nprint(LIMIT_VALUE, LIMIT_VALUE)\n"


HAZARDS = {
    "augmented": _h("LIMIT_VALUE = 3", "LIMIT_VALUE += 1"),
    "branch": _h("LIMIT_VALUE = 3", "if cond:\n    LIMIT_VALUE = 4"),
    "loop_target": _h("LIMIT_VALUE = 3", "for LIMIT_VALUE in range(2):\n    pass"),
    "del": _h("LIMIT_VALUE = 3", "del LIMIT_VALUE"),
    "walrus": _h("LIMIT_VALUE = 3", "print((LIMIT_VALUE := 5))"),
    "walrus_in_comprehension": _h("LIMIT_VALUE = 3", "xs = [(LIMIT_VALUE := i) for i in range(2)]"),
    "global_in_function": _h("LIMIT_VALUE = 3", "def bump():\n    global LIMIT_VALUE\n    LIMIT_VALUE = 9"),
    "nonlocal_in_closure": ("def f():\n    LIMIT_VALUE = 3\n    def g():\n        nonlocal LIMIT_VALUE\n"
                            "        LIMIT_VALUE = 4\n    g()\n    print(LIMIT_VALUE, LIMIT_VALUE)\n"),
    "globals_call": _h("LIMIT_VALUE = 3", "globals()['LIMIT_VALUE'] = 9"),
    "exec": _h("LIMIT_VALUE = 3", "exec('LIMIT_VALUE = 9')"),
    "star_import": _h("LIMIT_VALUE = 3", "from os.path import *"),
    "with_as": _h("LIMIT_VALUE = 3", "with open(p) as LIMIT_VALUE:\n    pass"),
    "except_as": _h("LIMIT_VALUE = 3", "try:\n    pass\nexcept E as LIMIT_VALUE:\n    pass"),
    "import_as": _h("LIMIT_VALUE = 3", "import os as LIMIT_VALUE"),
    "def_same_name": _h("LIMIT_VALUE = 3", "def LIMIT_VALUE():\n    pass"),
    "class_same_name": _h("LIMIT_VALUE = 3", "class LIMIT_VALUE:\n    pass"),
    "annotated_rebind": _h("LIMIT_VALUE = 3", "LIMIT_VALUE: int = 4"),
    "chained_targets": _h("LIMIT_VALUE = OTHER_VALUE = 3", "pass"),
    "tuple_target": _h("LIMIT_VALUE, OTHER_VALUE = 3, 4", "pass"),
    "not_a_literal": _h("LIMIT_VALUE = len('abc')", "pass"),
    "mutable_literal": _h("LIMIT_VALUE = [3]", "pass"),
    "bytes_literal": _h("LIMIT_VALUE = b'3'", "pass"),
    "fstring_value": _h("LIMIT_VALUE = f'{x}'", "pass"),
    "implicit_concat": _h("LIMIT_VALUE = 'ab' 'cd'", "pass"),
    "dunder_name": "__LIMIT__ = 3\nprint(__LIMIT__, __LIMIT__)\n",
}


@pytest.mark.parametrize("code", list(HAZARDS.values()), ids=list(HAZARDS))
def test_a_name_that_can_be_rebound_out_of_sight_is_never_touched(code):
    orig, new, st = prop(code)
    assert new is orig and st["replaced"] == 0


def test_a_use_in_a_scope_that_rebinds_the_name_is_not_ours():
    orig, new, st = prop('''
        WRITE_ATTEMPTS = 3
        def f(WRITE_ATTEMPTS):
            return WRITE_ATTEMPTS
        def g():
            return [WRITE_ATTEMPTS for WRITE_ATTEMPTS in range(2)]
        class C:
            WRITE_ATTEMPTS = 7
            y = WRITE_ATTEMPTS
        print(WRITE_ATTEMPTS)
    ''')
    assert st["replaced"] == 1 and new.endswith(
        "def f(WRITE_ATTEMPTS):\n    return WRITE_ATTEMPTS\ndef g():\n"
        "    return [WRITE_ATTEMPTS for WRITE_ATTEMPTS in range(2)]\nclass C:\n"
        "    WRITE_ATTEMPTS = 7\n    y = WRITE_ATTEMPTS\nprint(3)\n")


def test_a_use_before_the_assignment_is_not_touched():
    orig, new, st = prop('''
        def early():
            return WRITE_ATTEMPTS
        WRITE_ATTEMPTS = 3
        def late():
            return WRITE_ATTEMPTS
    ''')
    assert new.endswith("return WRITE_ATTEMPTS\nWRITE_ATTEMPTS = 3\ndef late():\n    return 3\n")


def test_a_function_local_constant_is_propagated_inside_its_function_only():
    orig, new, st = prop('''
        def f():
            RETRY_LIMIT = 3
            return RETRY_LIMIT + RETRY_LIMIT
        def g(RETRY_LIMIT):
            return RETRY_LIMIT
    ''')
    assert new.endswith("RETRY_LIMIT = 3\n    return 3 + 3\ndef g(RETRY_LIMIT):\n    return RETRY_LIMIT\n")


def test_a_literal_that_is_not_shorter_is_left_alone():
    orig, new, st = prop('''
        N3 = 30
        DEFAULT_GREETING = "a long greeting that is far longer than the name"
        print(N3, N3, DEFAULT_GREETING, DEFAULT_GREETING)
    ''')
    assert new is orig and st["unprofitable"] == 2


def test_a_signed_literal_is_not_put_where_precedence_would_change_it():
    orig, new, st = prop('''
        PINNED_SUMMER_OFFSET = -420
        a = 7 - PINNED_SUMMER_OFFSET
        b = PINNED_SUMMER_OFFSET ** 2
        c = PINNED_SUMMER_OFFSET.bit_length()
        d = [PINNED_SUMMER_OFFSET]
    ''')
    assert new.endswith("a = 7 - -420\nb = PINNED_SUMMER_OFFSET ** 2\n"
                        "c = PINNED_SUMMER_OFFSET.bit_length()\nd = [-420]\n")
    assert st["site_skipped"] == 2 and ns(orig) == ns(new)


def test_attribute_call_and_subscript_sites():
    orig, new, st = prop('''
        GREETING_PREFIX = "hello world"
        MAX_RETRY_COUNT = 5
        a = GREETING_PREFIX.upper()
        b = GREETING_PREFIX[0]
        c = MAX_RETRY_COUNT.bit_length()
        d = MAX_RETRY_COUNT + 1
        def never():
            return MAX_RETRY_COUNT()
    ''')
    assert new.endswith('a = "hello world".upper()\nb = "hello world"[0]\nc = MAX_RETRY_COUNT.bit_length()\n'
                        'd = 5 + 1\ndef never():\n    return MAX_RETRY_COUNT()\n')
    assert ns(orig) == ns(new)


def test_an_identity_comparison_keeps_the_name():
    orig, new, st = prop('''
        BASE64_ENCODING = 2
        NO_VALUE_SET = None
        a = (x is BASE64_ENCODING, BASE64_ENCODING is not x, x == BASE64_ENCODING)
        b = x is NO_VALUE_SET
    ''')
    assert new.endswith("a = (x is BASE64_ENCODING, BASE64_ENCODING is not x, x == 2)\nb = x is None\n")
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("error")                      # the literal form would warn: "is" with a literal
        compile(new, "<block>", "exec")


def test_fstring_annotation_and_match_pattern_uses_are_left_alone():
    code = '''
        WRITE_ATTEMPTS = 3
        def f(x: WRITE_ATTEMPTS = WRITE_ATTEMPTS) -> WRITE_ATTEMPTS:
            return f"tries {WRITE_ATTEMPTS}"
        z: WRITE_ATTEMPTS = WRITE_ATTEMPTS
    '''
    orig, new, st = prop(code)
    assert new.endswith('def f(x: WRITE_ATTEMPTS = 3) -> WRITE_ATTEMPTS:\n    return f"tries {WRITE_ATTEMPTS}"\n'
                        'z: WRITE_ATTEMPTS = 3\n')


@pytest.mark.skipif(sys.version_info < (3, 10), reason="match needs 3.10")
def test_a_match_subject_is_replaced_and_a_pattern_is_not():
    orig, new, st = prop('''
        WRITE_ATTEMPTS = 3
        match WRITE_ATTEMPTS:
            case WRITE_ATTEMPTS():
                pass
    ''')
    assert new.endswith("match 3:\n    case WRITE_ATTEMPTS():\n        pass\n")


def test_floor_marker_unparseable_size_and_type_gates():
    assert cp.propagate("WRITE_ATTEMPTS = 3\nprint(WRITE_ATTEMPTS)\n")[1]["reason"] == "short"
    assert cp.propagate(blk("# x-cheaper-literal\nWRITE_ATTEMPTS = 3\nprint(WRITE_ATTEMPTS)\n"))[1]["reason"] \
        == "literal_marker"
    bad = blk("WRITE_ATTEMPTS = 3\nprint(WRITE_ATTEMPTS\n")
    assert cp.propagate(bad) == (bad, cp.propagate(bad)[1]) and cp.propagate(bad)[1]["reason"] == "unparseable"
    big = blk("x = 1\n") + "# pad\n" * 20000
    assert cp.propagate(big)[1]["reason"] == "too_large"
    assert cp.propagate(None) == (None, cp.propagate(None)[1]) and cp.propagate(None)[1]["reason"] == "not_text"


def test_the_verification_gate_fails_closed(monkeypatch):
    monkeypatch.setattr(cp, "_site_ok", lambda n, p, c: True)      # a guard removed on purpose
    orig, new, st = prop("PINNED_SUMMER_OFFSET = -420\nb = PINNED_SUMMER_OFFSET ** 2\n")
    assert new is orig and st["reason"] == "verify_fail" and st["replaced"] == 0


def test_the_result_is_pure_and_the_memo_is_bounded(monkeypatch):
    calls = []
    real = cp._prop
    monkeypatch.setattr(cp, "_prop", lambda t: (calls.append(1), real(t))[1])
    text = blk("WRITE_ATTEMPTS = 3\nprint(WRITE_ATTEMPTS)\n")
    first, second = cp.propagate(text), cp.propagate(text)
    assert first == second and len(calls) == 1
    monkeypatch.setattr(cp, "MEMO_ENTRIES", 3)
    outs = [cp.propagate(blk("WRITE_ATTEMPTS = %d\nprint(WRITE_ATTEMPTS)\n" % i))[0] for i in range(10)]
    assert len(cp._MEMO) <= 3 and outs[9].endswith("print(9)\n")


def test_non_ascii_text_and_crlf_lines_are_edited_exactly():
    code = 'WRITE_ATTEMPTS = 3\nlabel = "héllo wörld ✓" + str(WRITE_ATTEMPTS)\n'
    orig, new, st = prop(code)
    assert new.endswith('label = "héllo wörld ✓" + str(3)\n')
    new2, st2 = cp.propagate(blk(code).replace("\n", "\r\n"))
    assert st2["reason"] == "ok" and new2.endswith('label = "héllo wörld ✓" + str(3)\r\n')


# ---------------------------------------------------------------------------- the request stage

CODE = blk("WRITE_ATTEMPTS = 3\ndef f():\n    return WRITE_ATTEMPTS\n")
EXPLAIN = "Please explain what this code does:\n"


def fence(code, tag="python"):
    return "```" + tag + "\n" + code + "```\n"


def mbody(*messages, **kw):
    return {"model": "claude-x", "max_tokens": 1024, "messages": list(messages), **kw}


def user(text):
    return {"role": "user", "content": text}


def stage(b, mode="on", env=None, **kw):
    sink = lk.MemorySink()
    out, ctx = cp.pre_forward(b, mode=mode, sink=sink, env={} if env is None else env, **kw)
    return out, ctx, sink


def test_off_by_default_returns_the_same_object_and_records_nothing():
    b = mbody(user(EXPLAIN + fence(CODE)))
    for kw in ({}, {"mode": "off"}):
        sink = lk.MemorySink()
        out, ctx = cp.pre_forward(b, sink=sink, env={}, **kw)
        assert out is b and ctx is None and sink.events == []


def test_shadow_changes_nothing_and_never_writes_a_savings_figure():
    b = mbody(user(EXPLAIN + fence(CODE)))
    out, ctx, sink = stage(b, "shadow")
    (ev,) = sink.events
    assert out is b and ctx.applied is False and ev.action == "shadow" and ev.applied is False
    assert ev.est_tokens_avoided is None and ev.est_basis is None and ev.detail["est_tokens_saved"] > 0


def test_on_rewrites_the_python_fence_and_copies_only_the_path_that_changed():
    other = {"role": "assistant", "content": "ok"}
    b = mbody(user(EXPLAIN + fence(CODE)), other, user("thanks"), system="s", tools=[{"name": "t"}])
    out, ctx, sink = stage(b)
    assert out is not b and out["messages"][1] is other and out["messages"][2] is b["messages"][2]
    assert out["system"] is b["system"] and out["tools"] is b["tools"] and out["max_tokens"] == 1024
    new = out["messages"][0]["content"]
    assert new.startswith(EXPLAIN + "```python\n") and new.endswith("    return 3\n```\n")
    (ev,) = sink.events
    assert ev.action == "apply" and ev.est_basis == "chars_over_4" and ev.est_tokens_avoided == ctx.est_tokens_saved > 0


def test_a_tool_result_an_assistant_turn_and_other_fences_are_never_touched():
    tr = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "x",
                                       "content": EXPLAIN + fence(CODE)}]}
    asst = {"role": "assistant", "content": EXPLAIN + fence(CODE)}
    js, bare = user(EXPLAIN + fence(CODE, "js")), user(EXPLAIN + fence(CODE, ""))
    b = mbody(tr, asst, js, bare, user(EXPLAIN + fence(CODE, "py")))
    out, ctx, sink = stage(b)
    assert [out["messages"][i] is b["messages"][i] for i in range(4)] == [True] * 4
    assert out["messages"][4]["content"].endswith("    return 3\n```\n")


def test_the_class_gate_reads_each_message_on_its_own_prose():
    fix = user("Fix the bug in this code:\n" + fence(CODE))
    b1 = mbody(user(EXPLAIN + fence(CODE)), fix)
    out, _, sink = stage(b1)
    assert out["messages"][1] is fix and "return 3" in out["messages"][0]["content"]
    assert sink.events[0].detail["fences_gated_out"] == 1
    out2, _, _ = stage(mbody(user(EXPLAIN + fence(CODE)), fix, user("now explain more")))
    assert out2["messages"][0] == out["messages"][0]            # a later turn never moves an earlier one


def test_a_fence_with_crlf_line_ends_is_recognised():
    out, ctx, sink = stage(mbody(user((EXPLAIN + fence(CODE)).replace("\n", "\r\n"))))
    assert ctx.applied and "    return 3\r\n```\r\n" in out["messages"][0]["content"]


KILLS = [({"CHEAPER_LAYERS_DISABLE": "1"}, None), ({}, {"x-cheaper-layers-off": "all"}),
         ({}, {"x-cheaper-layers-off": "prefetch, const_prop"})]


@pytest.mark.parametrize("env,headers", KILLS, ids=["env_disable", "header_all", "header_name"])
def test_every_kill_switch_beats_an_explicit_on(env, headers):
    b = mbody(user(EXPLAIN + fence(CODE)))
    out, ctx, sink = stage(b, "on", env=env, headers=headers)
    assert out is b and ctx is None and sink.events == []


def test_the_literal_header_and_the_provider_stand_the_layer_down():
    b = mbody(user(EXPLAIN + fence(CODE)))
    out, ctx, sink = stage(b, headers={"x-cheaper-literal": "1"})
    assert out is b and sink.events[0].action == "skip:literal_header"
    out, ctx, sink = stage(b, headers={"x-cheaper-literal": "off"})
    assert out is not b
    out, ctx, sink = stage(b, provider="openai")
    assert out is b and ctx is None


def test_the_environment_switch_is_layer_kits_and_a_typo_is_off():
    b = mbody(user(EXPLAIN + fence(CODE)))
    assert cp.LAYER in lk.LAYERS
    assert cp.pre_forward(b, env={"CHEAPER_LAYER_CONST_PROP": "on"})[0] is not b
    assert cp.pre_forward(b, env={"CHEAPER_LAYER_CONST_PROP": "shadow"})[0] is b
    assert cp.pre_forward(b, env={"CHEAPER_LAYER_CONST_PROP": "yes"}) == (b, None)
    assert cp.pre_forward(b, env={}) == (b, None)


def test_usage_is_recorded_only_for_a_rewritten_call_with_provider_usage():
    out, ctx, _ = stage(mbody(user(EXPLAIN + fence(CODE))))
    ok = {"status": 200, "usage_source": "body", "input_tokens": 900}
    sink = lk.MemorySink()
    cp.post_usage(ctx, ok, sink=sink)
    assert [(e.action, e.est_tokens_avoided, e.observed) for e in sink.events] == [
        ("observe", ctx.est_tokens_saved, {"input_tokens": 900})]
    for bad in ({"status": 500, "usage_source": "body"}, {"status": 200, "usage_source": "estimate"}, None):
        cp.post_usage(ctx, bad, sink=sink)
    _, sctx, _ = stage(mbody(user(EXPLAIN + fence(CODE))), "shadow")
    cp.post_usage(sctx, ok, sink=sink)
    cp.post_usage(None, ok, sink=sink)
    assert len(sink.events) == 1


def test_a_fault_inside_the_layer_never_reaches_the_request(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(cp, "rewrite_body", boom)
    b = mbody(user(EXPLAIN + fence(CODE)))
    out, ctx, sink = stage(b)
    assert out is b and sink.events[0].action == "skip:error:RuntimeError"


# ------------------------------------------------------------------ real code and the latency budget

def _sources():
    here = os.path.dirname(os.path.abspath(__file__))
    return sorted(glob.glob(os.path.join(here, "..", "app", "*.py")) + glob.glob(os.path.join(here, "*.py")))


def test_every_python_file_in_this_gateway_passes_the_gate_and_still_compiles():
    changed = total = 0
    for p in _sources():
        text = open(p, encoding="utf-8").read()
        new, st = cp.propagate(text)
        total += 1
        assert st["reason"] != "verify_fail" and not st["reason"].startswith("error:"), p
        if st["reason"] == "ok":
            changed += 1
            compile(new, p, "exec")
    assert total >= 60 and changed >= 3
    cp.clear_memo()


def test_p95_overhead_is_far_under_the_latency_budget():
    times = []
    for p in _sources():
        text = open(p, encoding="utf-8").read()
        if cp.MIN_BLOCK_CHARS <= len(text) <= cp.MAX_BLOCK_CHARS:
            cp.clear_memo()
            with lk.timed() as t:
                cp.propagate(text)
            times.append(t.ms)
    assert len(times) >= 40 and lk.p95(times) < lk.LATENCY_BUDGET_MS
