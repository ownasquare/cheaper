"""dup_line: a run of identical consecutive lines becomes the first line plus a count.

The negative properties carry the weight: two lines stay, a short line is never skipped over,
a file read (line-numbered) is left alone, fenced code is left alone, and the same text always
gives the same bytes so the provider's cached prefix does not move.
"""

import copy
import importlib.util
import json
import random
from pathlib import Path

import pytest

import dup_line as d
import layer_kit as lk

REPO = Path(__file__).resolve().parents[4]
_spec = importlib.util.spec_from_file_location("dup_line_measure", REPO / "scripts" / "dup_line_measure.py")
M = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(M)

LONG = "the same repeated log line here"            # 31 characters
ON = {"CHEAPER_LAYER_DUP_LINE": "on"}
SHADOW = {"CHEAPER_LAYER_DUP_LINE": "shadow"}


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    d.clear_memo()
    if "dup_line" not in lk.LAYERS:       # the registry commit adds it; this file stands without it
        monkeypatch.setattr(lk, "LAYERS", tuple(lk.LAYERS) + ("dup_line",))
    yield
    d.clear_memo()


def join(*parts):
    return "\n".join(parts)


def numbered(lines, fmt="{:>6}→{}"):
    return "\n".join(fmt.format(i + 1, ln) for i, ln in enumerate(lines))


# ------------------------------------------------------------------ the spec's own test

def test_three_identical_lines_become_one_plus_a_count():
    text = join("start of output here", LONG, LONG, LONG, "end of output here")
    r = d.collapse_text(text)
    assert r.changed and r.runs == 1 and r.lines_removed == 2
    assert r.text == join("start of output here", LONG, "[previous line repeated 2 more times]",
                          "end of output here")
    assert r.chars_after < r.chars_before and r.est_tokens_avoided > 0


def test_two_identical_lines_are_left_unchanged():
    text = join("start of output here", LONG, LONG, "end of output here")
    r = d.collapse_text(text)
    assert not r.changed and r.reason == "no_runs" and r.text == text


def test_the_count_is_the_number_of_additional_copies():
    r = d.collapse_text(join(*([LONG] * 41)))
    assert r.text == join(LONG, "[previous line repeated 40 more times]")


def test_expand_is_the_exact_inverse_of_a_collapse():
    text = join("a first line of text", *([LONG] * 6), "middle line of the text", *([LONG] * 3), "last line")
    r = d.collapse_text(text)
    assert r.runs == 2 and d.expand(r.text) == text


# ------------------------------------------------------ short lines, exactness, the net gate

def test_a_short_line_ends_a_run_and_is_never_skipped_over():
    assert not d.collapse_text(join(LONG, "}", LONG, "}", LONG)).changed
    both = [LONG] * 3 + ["}"] + [LONG] * 3
    r = d.collapse_text(join(*both))
    assert r.runs == 2 and r.text.split("\n").count("}") == 1
    assert d.expand(r.text) == join(*both)


@pytest.mark.parametrize("line", ["}", "end;", "", "        ", "          }", "x" * 9])
def test_short_blank_and_whitespace_lines_are_never_collapsed(line):
    text = join(*([line] * 40))
    assert d.collapse_text(text).text == text


def test_ten_characters_is_the_floor_measured_on_the_trimmed_line():
    assert d.collapse_text(join(*(["x" * 10] * 30))).changed
    assert not d.collapse_text(join(*(["x" * 9] * 30))).changed
    assert not d.collapse_text(join(*(["          }"] * 30))).changed      # 11 raw, 1 trimmed


def test_lines_are_compared_exactly_indentation_and_trailing_space_are_content():
    assert not d.collapse_text(join(LONG, LONG + " ", LONG)).changed
    assert not d.collapse_text(join("  " + LONG, LONG, LONG)).changed
    assert not d.collapse_text(join(LONG, LONG.upper(), LONG)).changed


def test_crlf_text_collapses_and_keeps_its_line_endings():
    text = "\r\n".join(["head of the log here", *([LONG] * 5), "tail of the log here"])
    r = d.collapse_text(text)
    assert r.changed and r.text.split("\n")[2] == "[previous line repeated 4 more times]\r"
    assert d.expand(r.text) == text


def test_a_run_the_marker_would_not_shorten_is_left_alone():
    assert not d.collapse_text(join(*(["a" * 12] * 3))).changed         # marker costs more than it saves
    assert d.collapse_text(join(*(["a" * 12] * 8))).changed
    assert d.collapse_text(join(*([LONG] * 3))).changed                 # net 26 characters
    assert not d.collapse_text(join(*([LONG] * 3)), min_net_chars=27).changed
    assert not d.collapse_text(join(*(["a" * 12] * 8)), min_net_chars=60).changed


def test_savings_equal_the_marker_arithmetic_the_measurement_script_uses():
    for n, width in ((3, 31), (7, 20), (50, 12)):
        line = "q" * width
        text = join("head of the block", *([line] * n), "tail of the block")
        r = d.collapse_text(text, min_net_chars=-10_000)
        assert r.chars_before - r.chars_after == M.net_chars(n, line)
    assert M.marker(7) == d.marker(7)


# ------------------------------------------------------------- the run-finder (public)

def test_find_runs_reports_start_count_and_text():
    lines = ["first line of text", LONG, LONG, LONG, "x", LONG, LONG, LONG, LONG]
    assert d.find_runs(lines) == [d.Run(1, 3, LONG), d.Run(5, 4, LONG)]
    assert d.find_runs(lines, min_run=4) == [d.Run(5, 4, LONG)]
    assert d.find_runs([LONG] * 3, min_len=40) == []


def test_find_runs_agrees_with_an_independent_groupby_counter_on_random_input():
    rng = random.Random(7)
    pool = ["", "}", "end;", "x" * 10, "y" * 40, "  " + "z" * 11, "w" * 9, LONG]
    for _ in range(400):
        lines = [rng.choice(pool) for _ in range(rng.randint(0, 60))]
        lines = [ln for ln in lines for _ in range(rng.choice((1, 1, 2, 3, 5)))]
        for min_run in (2, 3, 5):
            for min_len in (1, 10):
                got = [(r.start, r.count, r.text) for r in d.find_runs(lines, min_run=min_run, min_len=min_len)]
                assert got == M.runs(lines, min_len=min_len, min_run=min_run)
        nl = numbered(lines).split("\n")
        assert [(r.start, r.count, r.text) for r in d.find_runs(nl, key=d.number_key)] == \
            M.runs(nl, key=M.strip_number)


def test_collapse_then_expand_is_lossless_on_random_text():
    rng = random.Random(11)
    pool = ["", "}", "x" * 10, "y" * 40, LONG, "plain text line number one"]
    for _ in range(300):
        lines = [rng.choice(pool) for _ in range(rng.randint(1, 40))]
        lines = [ln for ln in lines for _ in range(rng.choice((1, 2, 3, 8)))]
        text = join(*lines)
        r = d.collapse_text(text, memo=False)
        assert d.expand(r.text) == text
        assert not d.collapse_text(r.text, memo=False).changed          # a second pass does nothing


# ------------------------------------------------------- Read-tool line numbers

def test_the_prefix_makes_identical_lines_differ_until_it_is_stripped():
    lines = numbered([LONG] * 5).split("\n")
    assert d.find_runs(lines) == []
    assert d.find_runs(lines, key=d.number_key) == [d.Run(0, 5, LONG)]
    tab = numbered([LONG] * 5, fmt="{}\t{}").split("\n")
    assert d.find_runs(tab, key=d.number_key) == [d.Run(0, 5, LONG)]


def test_a_numbered_block_is_a_file_read_so_it_is_counted_and_not_changed():
    text = numbered(["head line of the file", *([LONG] * 6), "tail line of the file"])
    r = d.collapse_text(text)
    assert not r.changed and r.reason == "numbered" and r.text == text
    assert r.found_runs == 1 and r.found_est_tokens > 0


def test_collapsing_a_numbered_block_keeps_every_number_the_file_has():
    text = numbered(["head line of the file", *([LONG] * 6), "tail line of the file"])
    r = d.collapse_text(text, numbered="keep")
    assert r.text.split("\n") == ["     1→head line of the file", "     2→" + LONG,
                                  "[previous line repeated 5 more times]", "     8→tail line of the file"]


def test_is_numbered_wants_increasing_numbers_on_every_non_blank_line():
    assert d.is_numbered(numbered(["a b c", "", "d e f"]).split("\n"))
    assert d.is_numbered(["     1→one", "     2→", "     3→three"])
    assert not d.is_numbered(["plain text", "more plain text"])
    assert not d.is_numbered(["   1→one"])
    assert not d.is_numbered(["   2→one", "   1→two"])
    assert not d.is_numbered(["   1→one", "plain", "   3→three"])


# ---------------------------------------------------------------------------- fences

def test_fenced_code_is_skipped_unless_the_fence_is_labelled_as_output():
    run = join(*([LONG] * 5))
    for label in ("", "python", "js", "diff", "bash"):
        text = join("intro line of the text", f"```{label}", run, "```", "outro line of the text")
        assert d.collapse_text(text).text == text, label
    for label in ("text", "log", "console", "output", "stderr"):
        r = d.collapse_text(join("intro line of the text", f"```{label}", run, "```", "outro line"))
        assert r.changed and r.text.split("\n")[1] == f"```{label}" and r.text.split("\n")[-2] == "```"


def test_runs_outside_a_fence_still_collapse_and_runs_inside_it_do_not():
    run = join(*([LONG] * 5))
    r = d.collapse_text(join(run, "```python", run, "```", run))
    assert r.runs == 2
    assert r.text.split("\n").count(LONG) == 2 + 5            # one per outer run, five inside the fence


def test_an_unclosed_fence_keeps_its_rule_to_the_end_and_tildes_count():
    run = join(*([LONG] * 5))
    assert not d.collapse_text(join("```python", run)).changed
    assert d.collapse_text(join("```log", run)).changed
    assert not d.collapse_text(join("~~~python", run, "~~~")).changed


# ---------------------------------------------------------- the marker and idempotence

def test_a_block_that_holds_a_marker_is_left_alone_so_a_second_pass_is_a_no_op():
    once = d.collapse_text(join(*([LONG] * 5)))
    again = d.collapse_text(once.text)
    assert not again.changed and again.reason == "marker_collision" and again.text == once.text
    py = join("Traceback (most recent call last):", "  [Previous line repeated 996 more times]", *([LONG] * 5))
    assert d.collapse_text(py).reason == "marker_collision"


def test_a_line_that_only_resembles_the_marker_is_content():
    near = join("[previous line repeated many times]", *([LONG] * 5))
    assert d.collapse_text(near).changed


# --------------------------------------------------------- purity, memo, size caps

def test_output_is_a_pure_function_of_the_text_and_the_memo_changes_nothing():
    text = join("head of the block here", *([LONG] * 9), "tail of the block here")
    cold = d.collapse_text(text, memo=False)
    miss, hit = d.collapse_text(text), d.collapse_text(text)
    assert cold.text == miss.text == hit.text and hit.changed
    plain = join("nothing repeats here", "at all in this text")
    d.collapse_text(plain)
    again = d.collapse_text(plain)
    assert again.text == plain and again.reason == "no_runs"


def test_the_memo_is_bounded(monkeypatch):
    monkeypatch.setattr(d, "_MEMO_MAX_ENTRIES", 3)
    for i in range(12):
        d.collapse_text(join(f"block number {i} header", *([LONG] * 6)))
    assert len(d._MEMO) <= 3
    assert d._memo_chars == sum(len(v.text) for v in d._MEMO.values() if v.changed)
    d.clear_memo()
    assert len(d._MEMO) == 0 and d._memo_chars == 0


def test_a_block_over_the_cap_is_not_scanned_and_a_non_string_is_not_touched(monkeypatch):
    monkeypatch.setattr(d, "MAX_BLOCK_CHARS", 100)
    big = join(*([LONG] * 20))
    assert d.collapse_text(big).reason == "too_large"
    assert d.collapse_text(None).reason == "not_text"


# ------------------------------------------------------------------- the request body

def body(out, name="Bash", cmd="pytest -q", tid="t1", as_list=False, extra=None, first="run the tests"):
    res = {"type": "tool_result", "tool_use_id": tid,
           "content": [{"type": "text", "text": out}] if as_list else out}
    res.update(extra or {})
    return {"model": "claude-x", "max_tokens": 1024, "system": "be helpful",
            "messages": [{"role": "user", "content": first},
                         {"role": "assistant", "content": [
                             {"type": "tool_use", "id": tid, "name": name, "input": {"command": cmd}}]},
                         {"role": "user", "content": [res]}]}


def run(b, env=ON, headers=None, **kw):
    sink = lk.MemorySink()
    new, ev = d.pre_forward(b, headers=headers, session="s1", sink=sink, env=env, **kw)
    return new, ev, sink


OUT = join("collected 9 items", *([LONG] * 6), "9 passed")


def test_off_by_default_does_nothing_and_records_nothing():
    b = body(OUT)
    new, ev, sink = run(b, env={})
    assert new is b and ev is None and sink.events == []


def test_shadow_decides_everything_and_changes_nothing():
    b = body(OUT)
    snap = copy.deepcopy(b)
    new, ev, sink = run(b, env=SHADOW)
    assert new is b and b == snap
    assert ev.action == "shadow" and ev.applied is False and ev.mode == "shadow"
    assert ev.est_tokens_avoided > 0 and ev.est_basis == d.EST_BASIS
    assert ev.detail["runs"] == 1 and ev.detail["lines_removed"] == 5 and sink.events == [ev]


def test_on_collapses_a_command_result_and_leaves_the_callers_body_alone():
    b = body(OUT, extra={"cache_control": {"type": "ephemeral"}, "is_error": False})
    snap = copy.deepcopy(b)
    new, ev, _ = run(b)
    assert b == snap and new is not b and ev.action == "apply" and ev.applied
    res = new["messages"][2]["content"][0]
    assert res["content"] == d.collapse_text(OUT).text and "[previous line repeated 5 more times]" in res["content"]
    assert res["cache_control"] == {"type": "ephemeral"} and res["is_error"] is False and res["tool_use_id"] == "t1"
    assert new["messages"][0] is b["messages"][0] and new["messages"][1] is b["messages"][1]
    assert new["system"] is b["system"]


def test_a_tool_result_whose_content_is_a_list_of_text_blocks_is_collapsed_too():
    new, ev, _ = run(body(OUT, as_list=True))
    assert new["messages"][2]["content"][0]["content"][0]["text"] == d.collapse_text(OUT).text


def test_the_event_holds_counts_and_never_the_text():
    _, ev, _ = run(body(OUT))
    dumped = json.dumps(ev.to_dict())
    assert LONG not in dumped and "collected 9 items" not in dumped


@pytest.mark.parametrize("name,cmd,why", [
    ("Read", "", "file_tool"), ("str_replace_editor", "", "file_tool"), ("mcp__x__get_file_contents", "", "file_tool"),
    ("Bash", "cat src/app.log", "file_command"), ("Bash", "cd /repo && tail -n 80 build.log", "file_command"),
    ("bash", "/usr/bin/head -50 out.txt", "file_command"),
])
def test_a_file_read_is_never_collapsed(name, cmd, why):
    b = body(OUT, name=name, cmd=cmd)
    new, ev, _ = run(b)
    assert new is b and ev.detail["skipped"] == {why: 1}


def test_a_piped_command_is_command_output_not_a_file_read():
    new, _, _ = run(body(OUT, cmd="pytest -q 2>&1 | tail -n 40"))
    assert new["messages"][2]["content"][0]["content"] != OUT


def test_a_result_whose_tool_use_is_not_in_the_request_is_left_alone():
    b = body(OUT)
    b["messages"][2]["content"][0]["tool_use_id"] = "someone-else"
    new, ev, _ = run(b)
    assert new is b and ev.detail["skipped"] == {"unknown_tool": 1}


def test_user_text_is_counted_but_not_changed_unless_the_scope_is_widened():
    b = body("fine", first=join("here is the log:", *([LONG] * 6)))
    new, ev, _ = run(b)
    assert new is b and ev.action == "skip:found_unapplied" and ev.detail["found_runs"] == 1
    wide, ev2, _ = run(b, apply_scopes=("tool_result", "user_text"))
    assert wide["messages"][0]["content"] == d.collapse_text(b["messages"][0]["content"]).text and ev2.applied


def test_assistant_turns_and_tool_use_inputs_are_never_touched():
    b = body("fine")
    b["messages"][1]["content"] = [
        {"type": "thinking", "thinking": join(*([LONG] * 6)), "signature": "sig"},
        {"type": "text", "text": join(*([LONG] * 6))},
        {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": join("echo", *([LONG] * 6))}}]
    new, ev, _ = run(b)
    assert new is b and ev.action == "skip:no_runs"


def test_a_numbered_tool_result_is_skipped_even_from_a_command_tool():
    b = body(numbered(["head line of the file", *([LONG] * 6), "tail line of the file"]))
    new, ev, _ = run(b)
    assert new is b and ev.detail["skipped"] == {"numbered": 1} and ev.detail["found_runs"] == 1


def _more_turn(b, tid, out):
    b["messages"] += [{"role": "assistant", "content": [{"type": "tool_use", "id": tid, "name": "Bash",
                                                        "input": {"command": "make"}}]},
                      {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": out}]}]


def test_the_same_history_resent_next_turn_gives_the_same_bytes():
    b1 = body(OUT)
    n1, _, _ = run(b1)
    b2 = copy.deepcopy(b1)
    _more_turn(b2, "t2", OUT)
    d.clear_memo()
    n2, _, _ = run(b2)
    assert n2["messages"][:3] == n1["messages"][:3]
    assert json.dumps(n2["messages"][2]) == json.dumps(n1["messages"][2])


def test_the_request_cap_is_cumulative_in_message_order(monkeypatch):
    monkeypatch.setattr(d, "MAX_REQUEST_CHARS", len(OUT) + 50)
    b = body(OUT)
    _more_turn(b, "t2", OUT)
    for _ in range(2):
        new, ev, _ = run(b)
        assert new["messages"][2]["content"][0]["content"] != OUT          # first one is inside the cap
        assert new["messages"][4]["content"][0]["content"] == OUT          # second one is over it
        assert ev.detail["skipped"] == {"request_cap": 1}


# --------------------------------------------------------------------- kill switches

def test_the_environment_kill_switch_wins_over_on():
    b = body(OUT)
    new, ev, _ = run(b, env={**ON, "CHEAPER_LAYERS_DISABLE": "1"})
    assert new is b and ev is None


@pytest.mark.parametrize("hdr", ["dup_line", "all", "hoist, dup_line", "1"])
def test_the_per_request_header_turns_it_off(hdr):
    b = body(OUT)
    new, ev, _ = run(b, headers={"x-cheaper-layers-off": hdr})
    assert new is b and ev is None


def test_a_header_naming_another_layer_leaves_it_on():
    new, ev, _ = run(body(OUT), headers={"x-cheaper-layers-off": "hoist"})
    assert ev.applied


@pytest.mark.parametrize("val,skipped", [("1", True), ("true", True), ("all", True), ("Yes", True),
                                         ("0", False), ("", False), ("off", False), ("false", False)])
def test_the_literal_header_leaves_the_request_exactly_as_sent(val, skipped):
    b = body(OUT)
    new, ev, _ = run(b, headers={"X-Cheaper-Literal": val})
    assert (new is b and ev.action == "skip:literal") == skipped


def test_the_literal_header_can_name_the_tools_whose_results_stay_whole():
    b = body(OUT)
    new, ev, _ = run(b, headers={"x-cheaper-literal": "Read, bash"})
    assert new is b and ev.detail["skipped"] == {"literal_tool": 1}
    new2, ev2, _ = run(b, headers={"x-cheaper-literal": "Read, grep"})
    assert ev2.applied and new2 is not b
    assert d.literal_marks({"x-cheaper-literal": "Read, grep"}) == (False, frozenset({"read", "grep"}))
    assert d.literal_marks({"x-cheaper-literal": "all"}) == (True, frozenset())
    assert d.literal_marks(None) == (False, frozenset())


def test_a_typo_in_the_mode_is_off_not_on():
    b = body(OUT)
    assert run(b, env={"CHEAPER_LAYER_DUP_LINE": "ON!"})[0] is b


def test_only_the_anthropic_family_and_a_messages_body_are_touched():
    b = body(OUT)
    assert d.pre_forward(b, provider="openai", env=ON) == (b, None)
    assert d.pre_forward("not a body", env=ON) == ("not a body", None)
    assert d.pre_forward({"model": "m"}, env=ON) == ({"model": "m"}, None)


def test_a_fault_leaves_the_callers_body_and_is_recorded(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(d, "scan", boom)
    b = body(OUT)
    new, ev, sink = run(b)
    assert new is b and ev.action == "skip:error" and ev.reason == "RuntimeError" and sink.events == [ev]


# ----------------------------------------------------------------------------- latency

def test_p95_overhead_is_far_below_the_200_ms_budget():
    block = join(*[(LONG if i % 9 < 4 else f"build step {i} finished with status ok") for i in range(3000)])
    assert 90_000 < len(block) < 200_000
    ms = []
    for _ in range(30):
        d.clear_memo()                                                # every scan is a cold one
        b = body(block)
        for k in range(4):
            _more_turn(b, f"x{k}", block + str(k))
        _, ev, _ = run(b)
        assert ev.applied
        ms.append(ev.overhead_ms)
    assert lk.p95(ms) < lk.LATENCY_BUDGET_MS
    assert lk.p95(ms) < 100.0, "a 500 KB request should cost far less than the budget"


# ------------------------------------------------ the measurement script's own arithmetic

def test_it_is_registered_in_the_layer_registry_and_the_admin_switchboard_but_not_wired():
    import features as F
    assert "dup_line" in lk.LAYERS
    row = F.BY_ID["dup_line"]
    assert row.env == "CHEAPER_LAYER_DUP_LINE" == lk.ENV_PREFIX + "DUP_LINE"
    assert row.states == F.MODES and row.wired is False and row.default == "off" and row.tier is None
    assert (REPO / row.docs).is_file()


def test_the_measurement_script_counts_a_known_positive_and_a_known_negative():
    pos, neg = M.Bucket(), M.Bucket()
    pos.add(join("RangeError: Maximum call stack size exceeded", *(["    at f ([eval]:1:14)"] * 10)))
    neg.add(join(*[f"line {i} of ordinary source code" for i in range(50)]))
    assert pos.row("p")["runs"] == 1 and pos.row("p")["runs_net_positive"] == 1 and pos.row("p")["longest_run"] == 10
    assert neg.row("n")["runs"] == 0 and neg.row("n")["lines"] == 50


def test_the_measurement_script_reads_fences_and_prefixes_like_the_module():
    segs = M.fences(join("prose here", "```python", "x = 1", "```", "more prose"))
    assert segs == [("prose", "prose here"), ("python", "x = 1"), ("prose", "more prose")]
    for ln in ("     12→text here", "12\ttext here", "no prefix here"):
        assert M.strip_number(ln) == d.number_key(ln)
