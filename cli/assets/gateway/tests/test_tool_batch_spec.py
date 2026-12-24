"""Owner spec §5, §7, §8 for `tool_batch` (specs/004-gen-set-conformance, group TB). Every expected number is
derived by hand from the fixture. No pytest fixtures: a plain stub runner can call every test_ function."""

import copy

import layer_kit as lk
import tool_batch as m
import tool_layer_core as core

MODEL = "claude-sonnet-4-5"


def call(i, name, inp, text="done", **kw):
    return (i, name, inp, text, kw)


def conv(*turns, human="please do the task"):
    """Each argument is one assistant turn: the list of calls issued at once; their results come back together."""
    msgs = [{"role": "user", "content": human}]
    for t in turns:
        msgs.append({"role": "assistant", "content": [
            {"type": "tool_use", "id": i, "name": n, "input": inp} for i, n, inp, _t, _k in t]})
        msgs.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": i, "content": text, **kw} for i, _n, _inp, text, kw in t]})
    return {"model": MODEL, "max_tokens": 64, "messages": msgs}


def run(body, mode="shadow", headers=None, env=None, **kw):
    sink = lk.MemorySink()
    e = {"CHEAPER_LAYER_TOOL_BATCH": mode} if env is None else env
    out, ctx = m.pre_forward(body, sink=sink, env=e, headers=headers, model=MODEL, session="s1", **kw)
    return out, ctx, sink.by_layer("tool_batch")


def detail(body):
    return run(body)[1].result.detail


def pair(a, b):
    return core.digest("\x00".join(sorted((a, b))))


def chain(*calls):
    return conv(*[[c] for c in calls])


def together(n):
    return conv(*[[call("r%d" % k, "Read", {"p": "file%d.py" % k}, "body"),
                   call("g%d" % k, "Grep", {"q": "needle%d" % k}, "hits")] for k in range(n)])


# ------------------------------------------------------------------ the owner's test (§5.3)

def test_a_historically_co_issued_pair_is_recommended():
    body = together(2)
    snap = copy.deepcopy(body)
    out, ctx, evs = run(body, mode="on")
    d = ctx.result.detail
    assert out is body and body == snap
    assert d["recommended"] == [pair("Read", "Grep")] and d["co_issued_pairs"] == 2
    assert ctx.result.would == 0                    # already one turn each: nothing left to save
    assert len(evs) == 1 and evs[0].applied is False


def test_one_co_issued_sighting_is_not_enough():
    d = detail(together(1))
    assert d["co_issued_pairs"] == 1 and d["recommended"] == []


def test_a_co_issued_and_a_consecutive_sighting_add_up():
    body = conv([call("r", "Read", {"p": "one.py"}, "body"), call("g", "Grep", {"q": "needle"}, "hits")],
                [call("r2", "Read", {"p": "two.py"}, "body")])
    assert detail(body)["recommended"] == [pair("Read", "Grep")]


def test_a_pair_seen_dependent_once_is_not_recommended_however_often_it_was_co_issued():
    base = [[call("r%d" % k, "Read", {"p": "file%d.py" % k}, "body"),
             call("g%d" % k, "Grep", {"q": "needle%d" % k}, "see found_it.py")] for k in range(2)]
    body = conv(*base, [call("r9", "Read", {"p": "found_it.py"}, "body")])
    d = detail(body)
    assert d["co_issued_pairs"] == 2 and d["dependent_pairs"] > 0 and d["recommended"] == []


def test_a_consecutive_pair_seen_twice_is_recommended_and_counted():
    body = chain(call("a0", "search", {"q": "alpha0"}, "nothing"), call("b0", "fetch", {"id": "zz099"}, "page"),
                 call("a1", "search", {"q": "alpha1"}, "nothing"), call("b1", "fetch", {"id": "zz199"}, "page"))
    _o, ctx, evs = run(body)
    assert ctx.result.would == 2 and evs[0].action == "shadow"
    assert ctx.result.detail["recommended"] == [pair("search", "fetch")]


def test_a_dependent_pair_is_not_recommended_even_with_an_independent_sighting_beside_it():
    body = chain(call("a0", "search", {"q": "alpha"}, "the id is zz999 here"),
                 call("b0", "fetch", {"id": "zz999"}, "page"),
                 call("a1", "search", {"q": "beta7"}, "nothing"), call("b1", "fetch", {"id": "other77"}, "page"))
    _o, ctx, evs = run(body)
    assert ctx.result.would == 0 and ctx.result.detail["recommended"] == []
    assert ctx.result.detail["dependent_pairs"] == 1 and evs[0].action.startswith("skip")


def test_a_dependence_in_the_other_order_blocks_the_pair_too():
    def body(q):
        return chain(call("a0", "search", {"q": "alpha"}, "none"),
                     call("b0", "fetch", {"id": "zz111"}, "use query gamma77"),
                     call("a1", "search", {"q": q}, "none"), call("b1", "fetch", {"id": "zz222"}, "page"))
    assert run(body("gamma77"))[1].result.would == 0 and detail(body("gamma77"))["recommended"] == []
    assert run(body("delta88"))[1].result.would == 2


# ------------------------------------------------------------------ short values

def test_a_short_id_taken_from_the_result_is_a_dependence():
    for value in (7, "7"):
        for text in ("ticket id: 7 opened", "id is 7.", "item-7", "ticket_7", '"a\\n7"'):
            assert m.dependent({}, text, {"id": value}), (value, text)
        for text in ("total 1700 rows", "version 3.7", "7th of May", "x7y"):
            assert not m.dependent({}, text, {"id": value}), (value, text)


def test_booleans_null_and_blank_values_are_ignored():
    assert not m.dependent({}, "true false None null 1 0 - .", {"a": True, "b": None, "c": " ", "d": "-"})


def test_the_short_id_rule_holds_through_the_layer():
    def body(text):
        return chain(call("a", "list", {"d": "src"}, text), call("b", "open", {"id": 7}, "page"))
    assert detail(body("new ticket 7"))["dependent_pairs"] == 1
    assert detail(body("1700 tickets"))["dependent_pairs"] == 0


# ------------------------------------------------------------------ parallel calls

def _after_two(b_path, second_kw=None):
    return conv([call("a1", "List", {"d": "src"}, "main_module.py"),
                 call("a2", "Stat", {"f": "zeta"}, "ok", **(second_kw or {}))],
                [call("b", "Open", {"p": b_path}, "page")])


def test_using_one_parallel_result_makes_every_pair_with_that_turn_dependent():
    d = detail(_after_two("main_module.py"))
    assert d["pairs_seen"] == 2 and d["dependent_pairs"] == 2
    d = detail(_after_two("unrelated.py"))
    assert d["pairs_seen"] == 2 and d["dependent_pairs"] == 0


def test_an_unreadable_parallel_result_counts_as_dependent():
    d = detail(_after_two("unrelated.py", {"is_error": True}))
    assert d["pairs_seen"] == 1 and d["dependent_pairs"] == 1


def test_a_turn_is_never_skipped_to_make_neighbours():
    def body(mark):
        b = chain(call("a", "search", {"q": "alpha"}, "none"), call("x", "note", {"t": "midway"}, "ok"),
                  call("b", "fetch", {"id": "zz123"}, "page"))
        if mark:
            b["messages"][3]["content"][0]["cache_control"] = {"type": "ephemeral"}
        return b
    assert detail(body(False))["pairs_seen"] == 2
    assert detail(body(True))["pairs_seen"] == 0


# ------------------------------------------------------------------ new request

def _two_calls():
    return chain(call("a", "search", {"q": "alpha"}, "none"), call("b", "fetch", {"id": "zz123"}, "page"))


def test_calls_with_new_user_text_between_them_are_not_a_pair():
    assert detail(_two_calls())["pairs_seen"] == 1
    body = _two_calls()
    body["messages"].insert(3, {"role": "user", "content": "now something else"})
    assert detail(body)["pairs_seen"] == 0
    body = _two_calls()
    body["messages"][2]["content"].append({"type": "text", "text": "also do this"})
    assert detail(body)["pairs_seen"] == 0
    body = _two_calls()
    body["messages"][2]["content"].append({"type": "text", "text": "  "})
    assert detail(body)["pairs_seen"] == 1


# ------------------------------------------------------------------ switches, booking, faults, privacy

def test_every_off_switch_returns_the_callers_body_and_records_nothing():
    body = together(2)
    on = {"CHEAPER_LAYER_TOOL_BATCH": "shadow"}
    for kw in ({"env": {}}, {"env": {"CHEAPER_LAYER_TOOL_BATCH": "off"}},
               {"env": {**on, "CHEAPER_LAYERS_DISABLE": "1"}},
               {"env": on, "headers": {"x-cheaper-layers-off": "tool_batch"}}):
        out, ctx, evs = run(body, **kw)
        assert out is body and ctx is None and evs == [], kw
    out, ctx, evs = run(body)
    assert out is body and len(evs) == 1


def test_the_layer_books_no_tokens():
    _o, _c, evs = run(chain(call("a0", "search", {"q": "alpha0"}), call("b0", "fetch", {"id": "zz099"}),
                            call("a1", "search", {"q": "alpha1"}), call("b1", "fetch", {"id": "zz199"})))
    assert evs[0].est_tokens_avoided is None and evs[0].detail["sums"]["would"] > 0


def test_wrong_shapes_and_oversized_histories_are_counted_skips():
    for body in ({"no": "messages"}, {"model": MODEL, "messages": "x"}, None):
        out, ctx, evs = run(body)
        assert out is body and ctx.result.reason == "shape" and len(evs) == 1
    big = chain(*[call("c%d" % i, "t", {"n": "v%05d" % i}) for i in range(1001)])      # 2,002 tool blocks
    out, ctx, evs = run(big)
    assert out is big and ctx.result.reason == "too_many_blocks" and evs[0].action == "skip:too_many_blocks"
    odd = {"model": MODEL, "messages": [None, {"role": "assistant", "content": [None, {"type": "tool_use"}]}]}
    out, ctx, _e = run(odd)
    assert out is odd and ctx.result.would == 0


def test_no_tool_name_input_result_or_user_text_reaches_the_event():
    mark = "ZZSECRETMARK"
    turns = [[call("r%d" % k, mark + "A", {"p": mark + str(k)}, mark),
              call("g%d" % k, mark + "B", {"q": mark + "q%d" % k}, mark)] for k in range(2)]
    _o, ctx, evs = run(conv(*turns, human=mark))
    assert ctx.result.detail["recommended_kinds"] > 0
    assert mark not in repr(evs[0].to_dict())
