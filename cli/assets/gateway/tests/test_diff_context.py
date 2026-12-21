"""diff_context: a later `Read` result as a unified diff against an earlier one in the same request.

The properties worth pinning are the ones that make a rewrite of an earlier block safe:
  * the output is a pure function of block content (prefix property, memo-independence);
  * an edit the model writes from the diff still matches the real file (exact-match hazard);
  * a numbered read with ONE inserted line stays a small diff (the cat -n renumbering trap);
  * every stand-down leaves the caller's own body, untouched.
"""

import copy
import difflib
import json
import time

import pytest

import diff_context as dc
import layer_kit as lk

ON = {"CHEAPER_LAYER_DIFF_CONTEXT": "on"}
SHADOW = {"CHEAPER_LAYER_DIFF_CONTEXT": "shadow"}


@pytest.fixture(autouse=True)
def _fresh_memo():
    dc.clear_memo()
    yield
    dc.clear_memo()


# ---------------------------------------------------------------------------- builders

def make_src(n=150, tag="v"):
    """About 2n unique lines of Python-looking text, ending in a newline."""
    return "".join(f"def func_{i}(x):  # {tag}\n    return x + {i} * {i} - len('item_{i}')\n"
                   for i in range(n))


def read_fmt(text, start=1, width=6, delim="\u2192", trailer=""):
    """How Claude Code prints a file read: each line numbered, no numbered line for the final
    newline, optionally a trailer."""
    lines = text.split("\n")
    if lines[-1] == "":
        lines = lines[:-1]
    return "\n".join(f"{n:>{width}}{delim}{ln}" for n, ln in enumerate(lines, start)) + trailer


def convo(*reads, name="Read", inp=None, shape="str", extra_first=None):
    """[prompt, (assistant tool_use, user tool_result) * len(reads)]. A read is (id, text)."""
    m = [{"role": "user", "content": extra_first or "please look at the file"}]
    for tid, text in reads:
        m.append({"role": "assistant", "content": [
            {"type": "text", "text": "reading"},
            {"type": "tool_use", "id": tid, "name": name,
             "input": dict(inp or {"file_path": "/w/app.py"})}]})
        content = text if shape == "str" else [{"type": "text", "text": text}]
        m.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": tid, "content": content}]})
    return m


def body(messages, **kw):
    b = {"model": "claude-x", "max_tokens": 1024, "messages": messages}
    b.update(kw)
    return b


def result_text(b, tid):
    for m in b["messages"]:
        if isinstance(m.get("content"), list):
            for blk in m["content"]:
                if blk.get("type") == "tool_result" and blk["tool_use_id"] == tid:
                    c = blk["content"]
                    return c if isinstance(c, str) else c[0]["text"]
    raise KeyError(tid)


def run(b, env=ON, **kw):
    sink = lk.MemorySink()
    out, ctx = dc.pre_forward(b, env=env, sink=sink, **kw)
    return out, ctx, sink


SRC_A = make_src()
SRC_B = SRC_A.replace("    return x + 40 * 40", "    log(x)\n    return x + 40 * 41", 1)   # one inserted line
TA, TB = read_fmt(SRC_A), read_fmt(SRC_B)


# --------------------------------------------------------------- the spec's guardrail tests

def test_a_small_edit_to_a_numbered_read_gives_a_short_diff():
    v = dc.decide("toolu_A", TA, TB)
    assert v.reason == "ok" and v.rendered is not None
    assert len(v.rendered) < 0.15 * len(TB)
    assert "+    log(x)" in v.rendered.split("\n")
    assert v.rendered.startswith(dc.MARKER)


def test_a_large_rewrite_falls_back_to_the_full_block():
    rewritten = make_src(tag="rewritten").replace("return x", "return y")
    v = dc.decide("toolu_A", TA, read_fmt(rewritten))
    assert v.rendered is None and v.reason == "fallback_change" and v.changed > dc.CHANGE_LIMIT
    b = body(convo(("toolu_A", TA), ("toolu_B", read_fmt(rewritten))))
    out, ctx, sink = run(b)
    assert out is b                                   # nothing rewritten: the caller's own object
    assert sink.events[0].action == "skip:fallback_change" and not sink.events[0].applied


def _lines(k, total=100):
    a = "\n".join(f"unique line number {i} " + "y" * 30 for i in range(total))
    b = "\n".join((f"changed line number {i} " + "q" * 30) if i < k else f"unique line number {i} " + "y" * 30
                  for i in range(total))
    return a, b


def test_the_forty_percent_boundary_is_strict_greater_than():
    a, b = _lines(41)
    assert dc.decide("t1", a, b).reason == "fallback_change"
    a, b = _lines(40)
    assert dc.decide("t1", a, b).reason != "fallback_change"       # 40 of 100 is not OVER 40 %


def test_without_stripping_the_numbers_the_same_edit_would_have_fallen_back():
    """The control for the numbering rule: a raw line diff of the two reads exceeds the 40 % limit,
    the content diff does not. A fixture without numbers would never have shown this."""
    ra, rb = TA.split("\n"), TB.split("\n")
    ops = difflib.SequenceMatcher(None, ra, rb, autojunk=False).get_opcodes()
    raw_changed = sum(max(i2 - i1, j2 - j1) for t, i1, i2, j1, j2 in ops if t != "equal")
    assert raw_changed / max(len(ra), len(rb)) > dc.CHANGE_LIMIT
    pa, pb = dc.parse_block(TA), dc.parse_block(TB)
    assert pa.numbered == len(ra) and pb.numbered == len(rb) and pa.first_no == 1
    assert dc.decide("toolu_A", TA, TB).reason == "ok"


# ------------------------------------------------------------------ exact-match hazard

def _pad():
    return "".join(f"pad line {i} " + "z" * 60 + "\n" for i in range(60))


EXACT_CASES = {
    "tabs_and_trailing_spaces": ("\tindented with a tab   \n", "\tindented with a tab   \n\tand another  \n"),
    "diff_syntax_lines": ("@@ -1,2 +1,2 @@\n+plus\n-minus\n  two spaces\n", "@@ -1,2 +1,2 @@\n+plus\n-minus\n"),
    "unicode": ("naive \u2192 ok \u2713\n", "na\u00efve \u2192 ok \u2713 \u00e9\n"),
    "empty_lines": ("\n\n\nx\n", "\n\n\ny\n\n"),
    "marker_lookalike": ("[cheaper note]\n", "[cheaper note] changed\n"),
    "no_newline_note": ("\\ No newline at end of file\n", "\\ No newline at end of file\nmore\n"),
}


def _both(case):
    old_mid, new_mid = EXACT_CASES[case]
    return _pad() + old_mid + _pad(), _pad() + new_mid + _pad()


@pytest.mark.parametrize("case", sorted(EXACT_CASES))
def test_the_applied_diff_is_the_real_text_byte_for_byte_raw(case):
    a, b = _both(case)
    v = dc.decide("toolu_A", a, b)
    assert v.reason == "ok", v.reason
    pa, pb = dc.parse_block(a), dc.parse_block(b)
    assert pa.numbered == 0                                       # raw mode: nothing is stripped
    rebuilt = "\n".join(dc.apply_diff(pa, pb.first_no, v.rendered))
    assert rebuilt == b                                           # the whole block, exactly


@pytest.mark.parametrize("variant", ["crlf", "no_final_newline_new", "no_final_newline_old"])
def test_crlf_and_final_newline_survive(variant):
    a, b = _both("tabs_and_trailing_spaces")
    if variant == "crlf":
        a, b = a.replace("\n", "\r\n"), b.replace("\n", "\r\n")
    elif variant == "no_final_newline_new":
        b = b[:-1]
    else:
        a = a[:-1]
    v = dc.decide("toolu_A", a, b)
    assert v.reason == "ok", v.reason
    pa, pb = dc.parse_block(a), dc.parse_block(b)
    assert "\n".join(dc.apply_diff(pa, pb.first_no, v.rendered)) == b


def test_an_old_string_taken_from_the_reconstruction_occurs_in_the_real_file():
    v = dc.decide("toolu_A", TA, TB)
    pa, pb = dc.parse_block(TA), dc.parse_block(TB)
    recon = dc.apply_diff(pa, pb.first_no, v.rendered)
    i = recon.index("    log(x)")
    old_string = "\n".join(recon[i - 1:i + 2])                  # a changed line and its neighbours
    assert old_string in SRC_B
    j = recon.index("def func_100(x):  # v")                     # a line the diff never listed
    assert "\n".join(recon[j:j + 2]) in SRC_B and "def func_100(x):" not in v.rendered


def test_a_double_prefix_tsv_read_round_trips():
    """A file whose lines start with their own sequential numbers and a tab: only the OUTER (Read)
    prefix is stripped, so the file's own ids stay in the content."""
    tsv_a = "".join(f"{i}\tname_{i}\t{'v' * 50}\n" for i in range(1, 80))
    tsv_b = tsv_a.replace("name_40\t", "name_forty\t")
    ta, tb = read_fmt(tsv_a), read_fmt(tsv_b)
    v = dc.decide("toolu_A", ta, tb)
    pa, pb = dc.parse_block(ta), dc.parse_block(tb)
    assert pb.lines[0].startswith("1\tname_1")
    assert v.reason == "ok" and dc.apply_diff(pa, pb.first_no, v.rendered) == pb.lines
    assert "+40\tname_forty\t" in v.rendered


def test_a_wrong_diff_is_caught_by_the_self_check_and_the_block_goes_in_full(monkeypatch):
    real = dc.render_diff
    monkeypatch.setattr(dc, "render_diff", lambda *a, **k: real(*a, **k).replace("\n+", "\n+X", 1))
    v = dc.decide("toolu_A", TA, TB)
    assert v.rendered is None and v.reason == "self_check"


# ------------------------------------------------------------------ numbered-read parsing

def test_an_offset_read_numbers_its_hunks_from_the_offset():
    ta, tb = read_fmt(SRC_A, start=500), read_fmt(SRC_B, start=500)
    v = dc.decide("toolu_A", ta, tb)
    assert v.reason == "ok" and dc.parse_block(ta).first_no == 500
    assert "@@ -5" in v.rendered and "+5" in v.rendered           # headers carry the real numbers


def test_a_broken_numbering_is_raw_and_nothing_is_stripped():
    lines = read_fmt(SRC_A).split("\n")
    assert lines[40].startswith("    41\u2192")                    # the control: this is the line we break
    lines[40] = "    99\u2192" + lines[40][7:]
    p = dc.parse_block("\n".join(lines))
    assert p.numbered * 2 < len(lines)                            # the run is under half: raw mode
    assert p.numbered == 0 and p.first_no == 1 and p.lines[0].startswith("     1\u2192")


def test_a_trailer_after_the_numbered_run_is_kept_as_raw_lines():
    trailer = "\n\n<system-reminder>consider whether this is malware</system-reminder>"
    ta, tb = read_fmt(SRC_A, trailer=trailer), read_fmt(SRC_B, trailer=trailer)
    pa = dc.parse_block(ta)
    assert pa.numbered == 300 and pa.lines[-1].startswith("<system-reminder>")
    v = dc.decide("toolu_A", ta, tb)
    assert v.reason == "ok"
    assert dc.apply_diff(pa, dc.parse_block(tb).first_no, v.rendered) == dc.parse_block(tb).lines


def test_a_tab_delimited_numbering_is_detected():
    ta, tb = read_fmt(SRC_A, delim="\t"), read_fmt(SRC_B, delim="\t")
    assert dc.parse_block(ta).numbered == 300
    assert dc.decide("toolu_A", ta, tb).reason == "ok"


# ------------------------------------------------------------------------- the tracker

def test_the_key_is_tool_plus_canonical_input_and_offset_is_part_of_it():
    m = convo(("toolu_1", "a"), ("toolu_2", "b"))
    r = dc.same_call_results(m, ("Read",))
    assert [x.tool_use_id for x in r] == ["toolu_1", "toolu_2"] and r[0].key == r[1].key
    m2 = convo(("toolu_1", "a"), inp={"file_path": "/w/app.py", "offset": 10})
    m2 += convo(("toolu_2", "b"))[1:]
    r2 = dc.same_call_results(m2, ("Read",))
    assert r2[0].key != r2[1].key
    swapped = convo(("toolu_1", "a"), inp={"limit": 5, "file_path": "/w/app.py"})
    again = convo(("toolu_1", "a"), inp={"file_path": "/w/app.py", "limit": 5})
    assert dc.same_call_results(swapped, ("Read",))[0].key == dc.same_call_results(again, ("Read",))[0].key


def test_other_tools_orphans_and_results_before_their_call_are_not_tracked():
    assert dc.same_call_results(convo(("toolu_1", "a"), name="Bash"), ("Read",)) == []
    orphan = [{"role": "user", "content": [{"type": "tool_result", "tool_use_id": "nope", "content": "x"}]}]
    assert dc.same_call_results(orphan, ("Read",)) == []
    reversed_ = convo(("toolu_1", "a"))
    reversed_[1], reversed_[2] = reversed_[2], reversed_[1]       # the result now precedes its call
    assert dc.same_call_results(reversed_, ("Read",)) == []
    assert dc.same_call_results(None, ("Read",)) == [] and dc.same_call_results([], ()) == []


def test_the_tool_allow_list_is_configurable_and_defaults_to_read():
    assert dc.tool_names({}) == ("Read",)
    assert dc.tool_names({dc.ENV_TOOLS: "Read, ReadFile ,"}) == ("Read", "ReadFile")
    m = convo(("toolu_1", TA), ("toolu_2", TB), name="ReadFile")
    b = body(m)
    assert run(b)[0] is b                                         # not allowed by default
    out, _, _ = run(b, env={**ON, dc.ENV_TOOLS: "ReadFile"})
    assert out is not b and result_text(out, "toolu_2").startswith(dc.MARKER)


# ---------------------------------------------------------- bases, anchors and the prefix

def test_the_second_read_is_diffed_and_the_first_is_untouched():
    b = body(convo(("toolu_1", TA), ("toolu_2", TB)))
    out, ctx, sink = run(b)
    assert result_text(out, "toolu_1") == TA
    assert result_text(out, "toolu_2").startswith(dc.MARKER) and "toolu_1" in result_text(out, "toolu_2")
    assert ctx.applied and ctx.diffs == 1
    assert b == body(convo(("toolu_1", TA), ("toolu_2", TB)))     # the caller's body is not mutated


def test_a_diffed_block_is_never_a_base():
    tc = read_fmt(SRC_B.replace("    return x + 70 * 70", "    return x + 70 * 71", 1))
    b = body(convo(("toolu_1", TA), ("toolu_2", TB), ("toolu_3", tc)))
    out, _, _ = run(b)
    assert "toolu_1" in result_text(out, "toolu_3")               # against the full first read
    assert "toolu_2" not in result_text(out, "toolu_3")
    assert not result_text(out, "toolu_3").count("tool result toolu_2")


def test_a_block_that_fell_back_becomes_the_new_anchor():
    rewritten = read_fmt(make_src(tag="r2").replace("return x", "return y"))
    small = rewritten.replace("return y + 40 * 40", "return y + 40 * 41", 1)
    b = body(convo(("toolu_1", TA), ("toolu_2", rewritten), ("toolu_3", small)))
    out, _, sink = run(b)
    assert result_text(out, "toolu_2") == rewritten               # over 40 %: full
    assert "tool result toolu_2 " in result_text(out, "toolu_3")  # and now the base
    assert sink.events[0].detail["skips"]["fallback_change"] == 1


def test_an_identical_reread_is_left_to_tool_result_reuse():
    b = body(convo(("toolu_1", TA), ("toolu_2", TA)))
    out, ctx, sink = run(b)
    assert out is b and sink.events[0].reason == "identical"
    assert sink.events[0].detail["skips"]["identical"] == 1 and sink.events[0].detail["candidates"] == 1


def test_a_different_offset_is_a_different_call_and_is_not_diffed():
    m = convo(("toolu_1", TA), inp={"file_path": "/w/app.py"})
    m += convo(("toolu_2", TB), inp={"file_path": "/w/app.py", "offset": 1, "limit": 300})[1:]
    b = body(m)
    assert run(b)[0] is b


def test_the_output_for_k_does_not_depend_on_anything_after_k():
    """Prefix property: transform(messages[:n]) is a prefix of transform(messages[:n+m])."""
    t3 = read_fmt(SRC_B.replace("    return x + 70 * 70", "    return x + 70 * 71", 1))
    t4 = read_fmt(make_src(tag="zz"))
    msgs = convo(("toolu_1", TA), ("toolu_2", TB), ("toolu_3", t3), ("toolu_4", t4))
    full = dc.apply_plan(body(msgs), dc.plan_request(msgs, ("Read",)))["messages"]
    assert full != msgs                                           # the full run did rewrite something
    for n in range(1, len(msgs) + 1):
        part = dc.apply_plan(body(msgs[:n]), dc.plan_request(msgs[:n], ("Read",)))["messages"]
        assert part == full[:n], n


def test_the_memo_only_saves_time():
    msgs = convo(("toolu_1", TA), ("toolu_2", TB))
    first = json.dumps(dc.apply_plan(body(msgs), dc.plan_request(msgs, ("Read",))), sort_keys=True)
    dc.clear_memo()
    second = json.dumps(dc.apply_plan(body(msgs), dc.plan_request(msgs, ("Read",))), sort_keys=True)
    assert first == second


def test_untouched_messages_are_the_same_objects_and_cache_control_is_kept():
    msgs = convo(("toolu_1", TA), ("toolu_2", TB), shape="block")
    msgs[-1]["content"][0]["cache_control"] = {"type": "ephemeral"}
    msgs[-1]["content"][0]["content"][0]["cache_control"] = {"type": "ephemeral"}
    b = body(msgs, system="sys", tools=[{"name": "Read"}])
    out, _, _ = run(b)
    assert out["system"] is b["system"] and out["tools"] is b["tools"]
    for i in range(len(msgs) - 1):
        assert out["messages"][i] is msgs[i]
    blk = out["messages"][-1]["content"][0]
    assert blk["cache_control"] == {"type": "ephemeral"}
    assert blk["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert blk["content"][0]["text"].startswith(dc.MARKER) and blk["tool_use_id"] == "toolu_2"


# ----------------------------------------------------------------------------- stand-downs

def _two_reads():
    return body(convo(("toolu_1", TA), ("toolu_2", TB)))


@pytest.mark.parametrize("name,mutate", [
    ("context_management", lambda b: b.update(context_management={"edits": [{"type": "clear_tool_uses"}]})),
    ("thinking", lambda b: b.update(thinking={"type": "enabled", "budget_tokens": 2000})),
])
def test_request_level_stand_downs(name, mutate):
    b = _two_reads()
    mutate(b)
    out, ctx, sink = run(b)
    assert out is b and sink.events[0].action == "skip:" + name and not ctx.applied


def test_a_thinking_block_in_history_stands_the_layer_down():
    b = _two_reads()
    b["messages"][1]["content"].insert(0, {"type": "thinking", "thinking": "hm", "signature": "s"})
    out, _, sink = run(b)
    assert out is b and sink.events[0].reason == "thinking"


def test_thinking_disabled_is_not_thinking():
    b = _two_reads()
    b["thinking"] = {"type": "disabled"}
    assert run(b)[0] is not b


def test_another_provider_and_a_malformed_body_are_left_alone():
    b = _two_reads()
    assert dc.pre_forward(b, provider="openai", env=ON)[0] is b
    for junk in (None, [], "x", {}, {"messages": None}, {"model": "m", "messages": "x"},
                 {"model": "m", "messages": [None, 3, {"role": "user"}, {"role": "user", "content": [None]}]}):
        assert run(junk)[0] is junk


def test_errors_non_text_and_other_shapes_are_skipped():
    m = convo(("toolu_1", TA), ("toolu_2", TB))
    m[-1]["content"][0]["is_error"] = True
    b = body(m)
    out, _, sink = run(b)
    assert out is b and sink.events[0].detail["skips"]["is_error"] == 1
    m = convo(("toolu_1", TA), ("toolu_2", TB))
    m[-1]["content"][0]["content"] = [{"type": "text", "text": TB}, {"type": "text", "text": "more"}]
    b = body(m)
    out, _, sink = run(b)
    assert out is b and sink.events[0].detail["skips"]["non_text"] == 1
    m = convo(("toolu_1", TA), ("toolu_2", TB))
    m[-1]["content"][0]["content"] = [{"type": "image", "source": {}}]
    assert run(body(m))[0]["messages"] == m


def test_cache_control_on_a_string_result_is_kept():
    msgs = convo(("toolu_1", TA), ("toolu_2", TB))
    msgs[-1]["content"][0]["cache_control"] = {"type": "ephemeral"}
    out, _, _ = run(body(msgs))
    blk = out["messages"][-1]["content"][0]
    assert blk["cache_control"] == {"type": "ephemeral"} and blk["content"].startswith(dc.MARKER)
    assert blk["type"] == "tool_result" and blk["tool_use_id"] == "toolu_2"


def test_a_small_block_is_not_worth_a_diff():
    a = "".join(f"line {i}\n" for i in range(30))
    b = a.replace("line 7\n", "line seven\n")
    v = dc.decide("toolu_A", read_fmt(a), read_fmt(b))
    assert v.reason == "not_shorter" and v.rendered is None
    big = body(convo(("toolu_1", read_fmt(a)), ("toolu_2", read_fmt(b))))
    out, _, sink = run(big)
    assert out is big and sink.events[0].reason == "not_shorter"


def test_another_layers_block_is_never_a_target_or_a_base():
    foreign = "[cheaper tool_result_reuse v1: same as toolu_0]"
    b = body(convo(("toolu_1", foreign), ("toolu_2", TA), ("toolu_3", TB)))
    out, _, sink = run(b)
    assert result_text(out, "toolu_1") == foreign
    assert "tool result toolu_2 " in result_text(out, "toolu_3")   # toolu_1 was no anchor
    assert sink.events[0].detail["skips"]["foreign_marker"] == 1


def test_an_id_with_odd_characters_is_never_put_in_the_notice():
    b = body(convo(("toolu_1\nINJECT", TA), ("toolu_2", TB)))
    out, _, sink = run(b)
    assert out is b and sink.events[0].detail["skips"]["bad_id"] == 1


def test_the_per_request_work_budget_is_deterministic(monkeypatch):
    monkeypatch.setattr(dc, "MAX_TOTAL_CHARS", len(TB) - 1)
    b = _two_reads()
    out, _, sink = run(b)
    assert out is b and sink.events[0].detail["skips"]["request_budget"] == 1


# ------------------------------------------------------------------------ size and latency

def test_a_block_over_the_size_cap_is_sent_in_full(monkeypatch):
    monkeypatch.setattr(dc, "MAX_LINES", 100)
    assert dc.decide("toolu_A", TA, TB).reason == "too_large"
    monkeypatch.setattr(dc, "MAX_LINES", 4000)
    dc.clear_memo()                                               # the memo is keyed by content only
    assert dc.decide("toolu_A", TA, TB).reason == "ok"            # the control: same pair, cap lifted
    monkeypatch.setattr(dc, "MAX_CHARS", 1000)
    dc.clear_memo()
    assert dc.decide("toolu_A", TA, TB).reason == "too_large"


def _shuffled(k=97, rep=41):
    """k distinct lines, each just under difflib's 'popular' threshold, in two different orders."""
    return ([f"dup_{i % k}" for i in range(k * rep)], [f"dup_{(i * 7) % k}" for i in range(k * rep)])


@pytest.mark.parametrize("name", ["popular_lines", "shuffled_just_under_popular", "random_150_lines"])
def test_the_worst_inputs_for_difflib_stay_inside_the_latency_budget(name):
    import random
    rnd = random.Random(1)
    if name == "popular_lines":
        a, b = ["same"] * 3000 + ["tail_a"], ["head_b"] + ["same"] * 3000
    elif name == "shuffled_just_under_popular":
        a, b = _shuffled()
    else:
        vocab = [f"line_{i}" for i in range(150)]
        a, b = [rnd.choice(vocab) for _ in range(3990)], [rnd.choice(vocab) for _ in range(3990)]
    t0 = time.perf_counter()
    v = dc.decide("toolu_A", "\n".join(a), "\n".join(b))
    ms = (time.perf_counter() - t0) * 1000
    assert v.rendered is None and ms < lk.LATENCY_BUDGET_MS, (v.reason, ms)


def test_p95_for_a_large_scattered_edit_is_inside_the_latency_budget():
    big = "".join(f"def f_{i}(x):\n    y = x * {i}\n    return y + len('{i}')\n\n" for i in range(900))
    edited = big
    for k in (100, 400, 800):
        edited = edited.replace(f"    y = x * {k}\n", f"    y = x * {k}\n    log(y)\n", 1)
    ta, tb = read_fmt(big), read_fmt(edited)
    assert len(ta.split("\n")) > 3000
    times = []
    for _ in range(15):
        dc.clear_memo()
        with lk.timed() as t:
            v = dc.decide("toolu_A", ta, tb)
        times.append(t.ms)
    assert v.reason == "ok"
    p = lk.p95(times)
    assert p < lk.LATENCY_BUDGET_MS, f"p95 {p:.1f} ms"


# ---------------------------------------------------------------------- switches and events

MATRIX = [
    ({}, {}),
    ({"CHEAPER_LAYER_DIFF_CONTEXT": "on"}, {}),
    ({"CHEAPER_LAYER_DIFF_CONTEXT": " ShadoW "}, {}),
    ({"CHEAPER_LAYER_DIFF_CONTEXT": "bogus"}, {}),
    ({"CHEAPER_LAYER_DIFF_CONTEXT": "on", "CHEAPER_LAYERS_DISABLE": "1"}, {}),
    ({"CHEAPER_LAYER_DIFF_CONTEXT": "on"}, {"x-cheaper-layers-off": "all"}),
    ({"CHEAPER_LAYER_DIFF_CONTEXT": "on"}, {"X-Cheaper-Layers-Off": "diff_context"}),
    ({"CHEAPER_LAYER_DIFF_CONTEXT": "on"}, {"x-cheaper-layers-off": "budget, hoist"}),
    ({"CHEAPER_LAYER_DIFF_CONTEXT": "shadow"}, {"x-cheaper-layers-off": "1"}),
]


@pytest.mark.parametrize("env,headers", MATRIX)
def test_the_mode_protocol_matches_layer_kit_once_the_name_is_registered(env, headers, monkeypatch):
    mine = dc.resolve_mode(headers, env)
    monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + (dc.LAYER,))
    assert lk.layer_mode(dc.LAYER, headers, env) == mine == dc.resolve_mode(headers, env)


def test_off_is_the_default_and_costs_nothing():
    b = _two_reads()
    out, ctx, sink = run(b, env={})
    assert out is b and ctx is None and sink.events == []


def test_the_kill_switches_beat_on():
    b = _two_reads()
    assert run(b, env={**ON, "CHEAPER_LAYERS_DISABLE": "true"})[0] is b
    assert run(b, env=ON)[0] is not b                              # the control: on, no kill switch
    out, ctx, _ = run(b, env=ON, headers={"x-cheaper-layers-off": "diff_context"})
    assert out is b and ctx is None


def test_shadow_records_the_decision_and_never_changes_the_request():
    b = _two_reads()
    snap = copy.deepcopy(b)
    out, ctx, sink = run(b, env=SHADOW)
    assert out is b and b == snap and not ctx.applied and ctx.diffs == 1
    ev = sink.events[0]
    assert ev.action == "shadow" and not ev.applied and ev.detail["diffs"] == 1
    assert ev.detail["chars_after"] < ev.detail["chars_before"]


def test_events_carry_counts_and_a_named_basis_and_no_file_text():
    b = _two_reads()
    out, ctx, sink = run(b, session="s1")
    ev = sink.events[0]
    d = ev.to_dict()
    saved = ev.detail["chars_before"] - ev.detail["chars_after"]
    assert ev.action == "apply" and ev.applied and ev.session == "s1"
    assert ev.est_tokens_avoided == saved // dc.CHARS_PER_TOKEN and ev.est_basis == dc.EST_BASIS
    assert d["est_tokens_avoided"] == ev.est_tokens_avoided                # a basis is stated, so it stays
    assert ev.detail["first_rewritten_msg"] == 4 and ev.overhead_ms is not None
    assert "func_77" not in json.dumps(d) and "log(x)" not in json.dumps(d)
    dc.post_usage(ctx, {"input_tokens": 7, "cache_read": 9, "cache_create_5m": None, "status": 200}, sink=sink)
    obs = sink.events[1]
    assert obs.action == "observe" and obs.observed["cache_read"] == 9 and obs.observed["cache_create_5m"] is None


def test_a_request_with_no_rereads_records_the_denominator_only():
    out, ctx, sink = run(body(convo(("toolu_1", TA))))
    assert sink.events[0].action == "skip:no_rereads" and ctx.diffs == 0
    dc.post_usage(ctx, {"input_tokens": 1}, sink=sink)
    assert len(sink.events) == 1                                   # no usage row when nothing was rewritten


def test_a_fault_in_the_layer_never_reaches_the_request(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(dc, "plan_request", boom)
    b = _two_reads()
    out, ctx, sink = run(b)
    assert out is b and sink.events[0].action == "skip:error:RuntimeError"


# ------------------------------------------------------------- the replay script (ceiling)

def _load_replay():
    import importlib.util
    import os
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "..",
                        "scripts", "diff_context_replay.py")
    spec = importlib.util.spec_from_file_location("diff_context_replay", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_replay_measures_a_small_edit_and_a_rewrite_apart():
    rp = _load_replay()
    rewritten = make_src(tag="rw").replace("return x", "return y")
    out = rp.measure([(SRC_A, SRC_B), (SRC_A, rewritten)])
    assert out["pairs"] == 2 and out["reasons"] == {"ok": 1, "fallback_change": 1}
    assert out["diffable"] == 1 and out["chars_saved"] > 0
    assert 0 < out["saved_share_of_all_rereads"] < 0.5
    assert rp.measure([])["pairs"] == 0 and rp.measure([])["saved_share_of_all_rereads"] is None


def test_the_replay_walks_consecutive_versions_in_a_git_history(tmp_path, capsys):
    import subprocess
    rp = _load_replay()

    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "commit.gpgsign=false", *a],
                       check=True, capture_output=True)

    git("init", "-q")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    (tmp_path / "a.py").write_text(SRC_A)
    git("add", "a.py")
    git("commit", "-q", "-m", "one")
    (tmp_path / "a.py").write_text(SRC_B)
    git("commit", "-q", "-am", "two")
    pairs = list(rp.git_pairs(str(tmp_path), "HEAD", ["*.py"], 10, 10))
    assert [(p, a == SRC_A, b == SRC_B) for p, a, b in pairs] == [("a.py", True, True)]
    assert rp.main(["--repo", str(tmp_path), "--ref", "HEAD", "--glob", "*.py"]) == 0
    assert json.loads(capsys.readouterr().out)["diffable"] == 1
