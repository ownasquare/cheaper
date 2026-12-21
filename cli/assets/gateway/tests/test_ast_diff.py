"""`ast_diff`: a re-read Python file, sent as the changed definitions plus markers.

Layout: (1) the pure reduction (what is omitted, what is sent, that it is lossless); (2) the request
seam (switches, no mutation, purity, the budget backstop, the base rules); (3) the ledger row and the
prefix-move accounting; (4) a round trip over real files and this repo's own history.

The core test is `reconstruct(base, reduced) == block`: a view that cannot rebuild the real block byte
for byte is a view the model could be misled by, so every other test leans on it.
"""

import copy
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import ast_diff as A  # noqa: E402
import layer_kit as lk  # noqa: E402

APP = Path(__file__).resolve().parents[1] / "app"
ARROW, TAB = "\u2192", "\t"
BASE_ID = "toolu_BASE"
ON = {"CHEAPER_LAYER_AST_DIFF": "on"}
SHADOW = {"CHEAPER_LAYER_AST_DIFF": "shadow"}


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    """Every test starts with no cache, no pin and no session record, and the layer name known to
    layer_kit (until the name is added to `LAYERS` this is what makes `layer_mode` read the env)."""
    if "ast_diff" not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", tuple(lk.LAYERS) + ("ast_diff",))
    A.reset_state()
    yield
    A.reset_state()


# ---------------------------------------------------------------------------- builders


def numbered(lines, sep=ARROW, start=1):
    return "\n".join(f"{i + start:>6}{sep}{ln}" for i, ln in enumerate(lines))


def make_module(n=8, body=6, tag=""):
    out = ['"""A module for tests."""', "import os", "", ""]
    for i in range(n):
        out += [f"def func_{i}(x):", f'    """Function {i}."""']
        out += [f"    x = x + {i * 100 + j}  # step {j}{tag}" for j in range(body)]
        out += ["    return x", "", ""]
    return out


def make_class_module(n=6):
    out = ["import os", "", "", "class Widget:", '    """A widget."""', "    size = 3", ""]
    for i in range(n):
        out += [f"    def m{i}(self, x):", f'        """Method {i}."""']
        out += [f"        x = x + {i * 10 + j}" for j in range(6)]
        out += ["        return x", ""]
    return out


def edit(lines, marker, offset, new):
    i = lines.index(marker)
    out = list(lines)
    out[i + offset] = new
    return out


def reduce(base, new, sep=ARROW):
    return A.reduce_text(numbered(base, sep), numbered(new, sep), path="/w/mod.py", anchor=BASE_ID)


# ------------------------------------------------------------- (1) the pure reduction


def test_an_unchanged_function_is_omitted_and_a_changed_function_is_sent():
    base = make_module()
    new = edit(base, "def func_3(x):", 3, "    x = x * 999  # CHANGED")
    r = reduce(base, new)
    assert isinstance(r, A.Reduction)
    assert "x = x * 999  # CHANGED" in r.text                    # the changed function is sent
    assert "def func_3(x):" in r.text
    assert "x = x + 500  # step 0" not in r.text                 # an unchanged one is not
    assert "x = x + 100  # step 0" not in r.text
    assert r.chars_after < r.chars_before / 2
    assert r.omitted_runs >= 1 and r.omitted_lines > 0


@pytest.mark.parametrize("sep", [ARROW, TAB])
def test_the_view_rebuilds_the_real_block_byte_for_byte(sep):
    base = make_module()
    new = edit(base, "def func_3(x):", 3, "    x = x * 999  # CHANGED")
    r = reduce(base, new, sep)
    assert A.reconstruct(numbered(base, sep), r.text) == numbered(new, sep)


def test_a_comment_only_edit_is_a_change_because_unchanged_means_identical_bytes():
    base = make_module()
    new = edit(base, "def func_2(x):", 4, "    x = x + 202  # step 2 (edited comment)")
    r = reduce(base, new)
    assert "(edited comment)" in r.text                          # an AST-equal edit is still sent
    assert A.reconstruct(numbered(base), r.text) == numbered(new)


def test_a_trailing_space_is_a_change():
    base = make_module()
    new = edit(base, "def func_4(x):", 2, "    x = x + 400  # step 0 ")
    r = reduce(base, new)
    assert "x = x + 400  # step 0 " in r.text
    assert A.reconstruct(numbered(base), r.text) == numbered(new)


def test_a_comment_above_a_function_travels_with_that_function():
    base = make_module()
    i = base.index("def func_5(x):")
    new = base[:i] + ["# a new note about func_5"] + base[i:]
    r = reduce(base, new)
    assert "# a new note about func_5" in r.text
    assert A.reconstruct(numbered(base), r.text) == numbered(new)


def test_lines_inserted_near_the_top_renumber_the_unchanged_runs_exactly():
    base = make_module()
    new = base[:4] + ["import sys", "import re"] + base[4:]
    r = reduce(base, new)
    assert isinstance(r, A.Reduction)
    assert "lines " in r.text and "of the earlier read" in r.text
    assert A.reconstruct(numbered(base), r.text) == numbered(new)


def test_a_changed_method_is_sent_and_the_other_methods_and_the_class_header_are_omitted():
    base = make_class_module()
    new = edit(base, "    def m3(self, x):", 4, "        x = x * 31337")
    r = reduce(base, new)
    assert isinstance(r, A.Reduction)
    assert "x = x * 31337" in r.text
    assert "x = x + 10" not in r.text and "x = x + 50" not in r.text
    assert A.reconstruct(numbered(base), r.text) == numbered(new)


def test_an_identical_reread_becomes_one_marker_and_keeps_the_tail():
    base = make_module()
    reminder = ["", "<system-reminder>", "keep this exact text", "</system-reminder>"]
    text = numbered(base) + "\n" + "\n".join(reminder)
    r = A.reduce_text(text, text, path="/w/mod.py", anchor=BASE_ID)
    assert isinstance(r, A.Reduction)
    assert r.text.count("[ast_diff: lines ") == 1
    assert r.text.endswith("\n".join(reminder))
    assert A.reconstruct(text, r.text) == text
    assert r.chars_after < r.chars_before / 5


def test_a_nonconsecutive_numbered_tail_is_kept_verbatim():
    base = make_module()
    new = edit(base, "def func_1(x):", 3, "    x = x * 7")
    tail = "\n\n\n<system-reminder>read-only note</system-reminder>"
    b, n = numbered(base) + tail, numbered(new) + tail
    r = A.reduce_text(b, n, path="/w/mod.py", anchor=BASE_ID)
    assert isinstance(r, A.Reduction) and r.text.endswith(tail)
    assert A.reconstruct(b, r.text) == n


@pytest.mark.parametrize("bad", [
    "def broken(:\n" + "\n".join(f"    x{i} = {i}" for i in range(200)),     # not numbered at all
    numbered(["def broken(:"] + [f"    x{i} = {i}" for i in range(200)]),    # numbered but a syntax error
    numbered(["    return 1"] + [f"    x{i} = {i}" for i in range(200)]),    # a slice that starts mid-function
])
def test_an_unparseable_view_is_left_alone(bad):
    good = numbered(make_module())
    assert A.reduce_text(good, bad, path="/w/m.py", anchor=BASE_ID) == "unparseable_view"
    assert A.reduce_text(bad, good, path="/w/m.py", anchor=BASE_ID) == "unparseable_view"


def test_a_file_where_everything_changed_has_no_unchanged_run():
    assert reduce(make_module(), make_module(tag=" #2")) == "no_unchanged_run"


def small_gain_pair():
    """One unchanged run of about 500 chars: it clears the per-run threshold, but after the 250-char
    header it saves under 100 tokens, so the gain gate is the ONLY thing that can refuse it."""
    keep = ["def keep(x):"] + [f"    x = x + {i}" for i in range(25)] + ["    return x", "", ""]
    base = ["import os", "", ""] + keep + ["def other(x):", "    return x", ""]
    new = base[:-2] + ["    return x + 1", ""]
    return base, new


def test_a_small_gain_is_not_taken():
    base, new = small_gain_pair()
    assert reduce(base, new) == "below_gain"


def test_the_floor_under_300_tokens_is_what_refuses_a_block_that_the_gain_gate_would_take(monkeypatch):
    """A 1,100-char block with a 1,000-char unchanged run: the gain gate passes it, so only the 300-token
    floor in the request seam keeps it in full. Without the floor this is a rewrite."""
    keep = ["def keep(x):"] + [f"    y{i} = {i} + x" for i in range(42)] + ["    return x", "", ""]
    base = keep + ["def other(x):", "    return x", ""]
    new = base[:-2] + ["    return x + 1", ""]
    assert len(numbered(new)) < A.MIN_BLOCK_CHARS
    assert isinstance(reduce(base, new), A.Reduction)                    # the control: the gate alone allows it
    body = build([("t1", "/w/a.py", numbered(base)), ("t2", "/w/a.py", numbered(new))])
    assert A.pre_forward(body, env=ON, session="s1")[0] is body


def test_a_lossy_view_is_refused_by_the_guard(monkeypatch):
    base = make_module()
    new = edit(base, "def func_3(x):", 3, "    x = x * 999")
    real = A._marker
    monkeypatch.setattr(A, "_marker", lambda a, b, c, d, names: real(a, b, c + 1, d + 1, names))
    assert reduce(base, new) == "verify_failed"                  # a wrong source range is never sent


def test_duplicate_names_keep_distinct_keys():
    lines = ["import typing", ""]
    for k in range(3):
        lines += ["@property" if k == 0 else "@prop.setter" if k == 1 else "@prop.deleter", "def prop(self):"]
        lines += [f"    x = {k * 10 + j}" for j in range(60)] + ["    return x", ""]
    new = edit(lines, "def prop(self):", 3, "    x = 31415")
    r = reduce(lines, new)
    assert isinstance(r, A.Reduction) and "x = 31415" in r.text
    assert A.reconstruct(numbered(lines), r.text) == numbered(new)


def test_an_edit_written_against_the_view_still_matches_the_real_file():
    """The model edits with an old_string it can see: in the changed part of the view, or in the
    earlier read for an omitted run. Both must occur exactly once in the real, current file."""
    base = make_module()
    new = edit(base, "def func_3(x):", 3, "    x = x * 999  # CHANGED")
    r = reduce(base, new)
    real = "\n".join(new)
    visible = [ln.split(ARROW, 1)[1] for ln in r.text.split("\n") if ln[:6].strip().isdigit()]
    for old in ("x = x * 999  # CHANGED", "def func_3(x):"):
        assert any(old in v for v in visible) and real.count(old) == 1
    omitted_old = "x = x + 500  # step 0"                         # in an omitted run: read it in the earlier read
    assert omitted_old not in "\n".join(visible)
    assert numbered(base).count(omitted_old) == 1 and real.count(omitted_old) == 1
    edited = real.replace(omitted_old, "x = x + 500  # step 0 (edited)")
    assert edited != real and compile(edited, "mod.py", "exec")


# ------------------------------------------------------------------ (2) the request seam


def use(tid, path, name="Read", **inp):
    return {"type": "tool_use", "id": tid, "name": name, "input": {"file_path": path, **inp}}


def result(tid, content, **kw):
    return {"type": "tool_result", "tool_use_id": tid, "content": content, **kw}


def build(reads, tool="Read", **extra):
    msgs = [{"role": "user", "content": [{"type": "text", "text": "please look at the file"}]}]
    for tid, path, text in reads:
        msgs.append({"role": "assistant", "content": [{"type": "text", "text": "ok"}, use(tid, path, tool)]})
        msgs.append({"role": "user", "content": [result(tid, text)]})
    return {"model": "claude-opus-4-8", "max_tokens": 1024, "messages": msgs, **extra}


def two_reads(path="/w/a.py"):
    base = make_module()
    new = edit(base, "def func_3(x):", 3, "    x = x * 999  # CHANGED")
    return build([("t1", path, numbered(base)), ("t2", path, numbered(new))]), base, new


def reduced_text(body, i=4):
    c = body["messages"][i]["content"][0]["content"]
    return c if isinstance(c, str) else c[0]["text"]


def test_off_by_default_returns_the_callers_own_object():
    body, _, _ = two_reads()
    out, ctx = A.pre_forward(body, env={}, session="s1")
    assert out is body and ctx is None


def test_shadow_never_changes_the_request_and_says_what_it_would_save():
    body, _, _ = two_reads()
    snap = copy.deepcopy(body)
    out, ctx = A.pre_forward(body, env=SHADOW, session="s1")
    assert out is body and body == snap
    assert ctx.mode == "shadow" and ctx.applied is False and ctx.blocks == 1 and ctx.saved_tokens > 100


def test_on_rewrites_the_reread_and_never_touches_the_callers_body():
    body, base, new = two_reads()
    snap = copy.deepcopy(body)
    out, ctx = A.pre_forward(body, env=ON, session="s1")
    assert body == snap, "the caller's own body was mutated"
    assert out is not body and ctx.applied and ctx.blocks == 1
    assert reduced_text(out).startswith(A.HEADER_PREFIX)
    assert reduced_text(out) != reduced_text(body)
    assert A.reconstruct(numbered(base), reduced_text(out)) == numbered(new)
    assert out["messages"][0] is body["messages"][0]             # unchanged turns are shared, not copied
    assert out["messages"][1] is body["messages"][1]
    assert out["messages"][2] is body["messages"][2]             # the first read stays in full


def test_a_cache_control_key_and_a_list_content_form_survive_the_rewrite():
    body, _, _ = two_reads()
    blk = body["messages"][4]["content"][0]
    blk["cache_control"] = {"type": "ephemeral"}
    blk["content"] = [{"type": "text", "text": blk["content"]}]
    out, ctx = A.pre_forward(body, env=ON, session="s1")
    got = out["messages"][4]["content"][0]
    assert ctx.applied and got["cache_control"] == {"type": "ephemeral"}
    assert got["content"][0]["text"].startswith(A.HEADER_PREFIX)
    assert body["messages"][4]["content"][0]["content"][0]["text"].startswith("     1")


@pytest.mark.parametrize("env,headers", [
    ({**ON, "CHEAPER_LAYERS_DISABLE": "1"}, None),
    (ON, {"x-cheaper-layers-off": "ast_diff"}),
    (ON, {"x-cheaper-layers-off": "all"}),
    (ON, {"x-cheaper-layers-off": "dead_code, ast_diff"}),
    (ON, {"x-cheaper-literal": "1"}),
    (ON, {"x-cheaper-literal": "true"}),
    (ON, {"x-cheaper-literal": "ast_diff"}),
    (ON, {"x-cheaper-literal": "all"}),
    (ON, {"x-cheaper-literal": "dead_code"}),     # any value but 0/false/no/off, the reading dead_code uses
    (ON, {"x-cheaper-literal": ""}),
])
def test_every_kill_switch_and_the_literal_marker_leave_the_request_alone(env, headers):
    body, _, _ = two_reads()
    out, ctx = A.pre_forward(body, env=env, headers=headers, session="s1")
    assert out is body and ctx is None


@pytest.mark.parametrize("headers", [
    {"x-cheaper-literal": "0"}, {"x-cheaper-literal": "off"}, {"x-cheaper-literal": " False "},
    {"x-cheaper-literal": "no"},
    {"x-cheaper-layers-off": "dead_code"}, {"x-cheaper-layers-off": "hoist"}])
def test_a_marker_that_does_not_apply_to_this_layer_does_not_stop_it(headers):
    body, _, _ = two_reads()
    out, ctx = A.pre_forward(body, env=ON, headers=headers, session="s1")
    assert ctx is not None and ctx.applied


def test_a_typo_in_the_mode_is_off_not_on():
    body, _, _ = two_reads()
    out, ctx = A.pre_forward(body, env={"CHEAPER_LAYER_AST_DIFF": "onn"}, session="s1")
    assert out is body and ctx is None


def test_context_management_on_the_body_stands_the_layer_down():
    body, _, _ = two_reads()
    body["context_management"] = {"edits": [{"type": "clear_tool_uses_20250919"}]}
    out, ctx = A.pre_forward(body, env=ON, session="s1")
    assert out is body and ctx is None
    assert A.COUNTERS.snapshot().get("ast_diff.context_management") == 1


def test_only_a_file_read_of_a_py_file_with_a_matching_tool_use_is_touched():
    base = make_module()
    new = edit(base, "def func_3(x):", 3, "    x = x * 999")
    pairs = [("t1", "/w/a.py", numbered(base)), ("t2", "/w/a.py", numbered(new))]
    for label, body in {
        "edit tool": build(pairs, tool="Edit"),
        "not py": build([("t1", "/w/a.txt", pairs[0][2]), ("t2", "/w/a.txt", pairs[1][2])]),
        "not numbered": build([("t1", "/w/a.py", "\n".join(base)), ("t2", "/w/a.py", "\n".join(new))]),
    }.items():
        out, ctx = A.pre_forward(body, env=ON, session="s1")
        assert out is body and ctx is None, label
    body = build(pairs)
    body["messages"][4]["content"][0]["is_error"] = True
    assert A.pre_forward(body, env=ON, session="s1")[0] is body            # an error result is not code
    body = build(pairs)
    body["messages"][4]["content"][0]["tool_use_id"] = "t_unknown"
    assert A.pre_forward(body, env=ON, session="s1")[0] is body            # no matching tool_use
    body = build(pairs)
    body["messages"][4]["content"][0]["content"] = [{"type": "text", "text": "a"}, {"type": "text", "text": "b"}]
    assert A.pre_forward(body, env=ON, session="s1")[0] is body            # more than one text part


def test_a_block_under_300_tokens_is_left_alone():
    base = make_module(n=2, body=1)
    new = edit(base, "def func_1(x):", 2, "    x = 1")
    assert len(numbered(new)) < A.MIN_BLOCK_CHARS
    body = build([("t1", "/w/a.py", numbered(base)), ("t2", "/w/a.py", numbered(new))])
    assert A.pre_forward(body, env=ON, session="s1")[0] is body


def test_the_base_is_the_latest_block_shown_in_full_and_a_reduced_block_is_never_a_base():
    v1 = make_module()
    v2 = edit(v1, "def func_1(x):", 3, "    x = x * 11")
    v3 = edit(v2, "def func_6(x):", 3, "    x = x * 66")
    body = build([("t1", "/w/a.py", numbered(v1)), ("t2", "/w/a.py", numbered(v2)),
                  ("t3", "/w/a.py", numbered(v3))])
    out, ctx = A.pre_forward(body, env=ON, session="s1")
    assert ctx.blocks == 2
    h2, h3 = reduced_text(out, 4), reduced_text(out, 6)
    assert "earlier read t1." in h2 and "earlier read t1." in h3            # no chain: v3 points at v1
    assert A.reconstruct(numbered(v1), h3) == numbered(v3)                # and v1 holds every omitted line
    assert "x = x * 11" in h3 and "x = x * 66" in h3                      # so v3 carries both edits


def test_a_block_left_in_full_becomes_the_base_for_the_next_one():
    v1 = make_module()
    v2 = make_module(tag=" #2")                                          # nothing in common: stays full
    v3 = edit(v2, "def func_6(x):", 3, "    x = x * 66")
    body = build([("t1", "/w/a.py", numbered(v1)), ("t2", "/w/a.py", numbered(v2)),
                  ("t3", "/w/a.py", numbered(v3))])
    out, ctx = A.pre_forward(body, env=ON, session="s1")
    assert ctx.blocks == 1 and reduced_text(out, 4) == numbered(v2)
    assert "earlier read t2." in reduced_text(out, 6)


def test_two_files_do_not_serve_as_each_others_base():
    a, b = make_module(), make_module(tag=" other")
    body = build([("t1", "/w/a.py", numbered(a)), ("t2", "/w/b.py", numbered(b))])
    assert A.pre_forward(body, env=ON, session="s1")[0] is body


def three_reads():
    v1 = make_module()
    v2 = edit(v1, "def func_1(x):", 3, "    x = x * 11")
    v3 = edit(v2, "def func_6(x):", 3, "    x = x * 66")
    return build([("t1", "/w/a.py", numbered(v1)), ("t2", "/w/a.py", numbered(v2)),
                  ("t3", "/w/a.py", numbered(v3))])


def test_the_same_request_gives_the_same_bytes_every_time_and_after_a_restart():
    body = three_reads()
    first = A.pre_forward(body, env=ON, session="s1")[0]
    again = A.pre_forward(body, env=ON, session="s1")[0]
    assert first == again
    A.reset_state()                                   # a process restart: no cache, no record
    assert A.pre_forward(body, env=ON, session="")[0] == first


def test_a_later_turn_leaves_every_earlier_block_byte_identical():
    """The prefix-stability property: the output for block k depends only on the request up to k."""
    full = three_reads()
    short = copy.deepcopy(full)
    short["messages"] = short["messages"][:5]                            # the request one turn earlier
    out_short = A.pre_forward(short, env=ON, session="s1")[0]
    out_full = A.pre_forward(full, env=ON, session="s1")[0]
    assert out_full["messages"][:5] == out_short["messages"][:5]
    A.reset_state()
    assert A.pre_forward(full, env=ON, session="s1")[0]["messages"][:5] == out_short["messages"][:5]


def test_the_time_backstop_is_a_no_op_and_is_remembered_so_the_block_cannot_flip_later():
    body, _, _ = two_reads()
    out, ctx = A.pre_forward(body, env=ON, session="s1", budget_ms=-1.0)
    assert out is body and ctx is None                                   # aborted: nothing changed
    out, ctx = A.pre_forward(body, env=ON, session="s1", budget_ms=1e9)
    assert out is body and ctx is None                                   # the same pair stays in full
    assert A.COUNTERS.snapshot().get("ast_diff.timeout", 0) >= 2
    A.reset_state()                                                      # only a restart clears the pin
    assert A.pre_forward(body, env=ON, session="s1")[1].applied


def test_the_deterministic_size_caps_leave_a_block_in_full(monkeypatch):
    body, _, _ = two_reads()
    monkeypatch.setattr(A, "MAX_BLOCK_CHARS", 100)
    assert A.pre_forward(body, env=ON, session="s1")[0] is body
    monkeypatch.setattr(A, "MAX_BLOCK_CHARS", 400_000)
    monkeypatch.setattr(A, "MAX_CANDIDATES", 1)
    assert A.pre_forward(body, env=ON, session="s1")[0] is body          # the second read is never considered
    assert A.COUNTERS.snapshot().get("ast_diff.too_many", 0) >= 1


@pytest.mark.parametrize("body", [
    None, "x", {}, {"model": "m"}, {"model": "m", "messages": None}, {"model": "m", "messages": [None, 3, "x"]},
    {"model": "m", "messages": [{"role": "user", "content": [None, 5, {"type": "tool_result"}]}]},
    {"model": "m", "messages": [{"role": "user", "content": [{"type": "tool_result", "tool_use_id": 7,
                                                              "content": 9}]}]},
])
def test_garbage_never_raises_and_comes_back_unchanged(body):
    out, ctx = A.pre_forward(body, env=ON, session="s1")
    assert out is body and ctx is None


def test_another_provider_family_is_never_touched():
    body, _, _ = two_reads()
    assert A.pre_forward(body, provider="openai", env=ON, session="s1")[0] is body


# ------------------------------------------------- (3) the ledger row and the accounting

MODEL = "claude-opus-4-8"                   # catalog row: cacheRead 0.5 dollars per million tokens
OK_USAGE = {"status": 200, "usage_source": "body", "request_id": "req-1"}


def ledger(m):
    import sqlite3
    c = sqlite3.connect(m.db_path)
    try:
        return c.execute("SELECT layer, request_id, tokens_avoided, tokens_spent, dollars_avoided, basis, "
                         "detail FROM layer_events ORDER BY rowid").fetchall()
    finally:
        c.close()


@pytest.fixture()
def metrics(tmp_path):
    from metrics import Metrics
    return Metrics(str(tmp_path / "metrics.db"))


def test_on_writes_one_row_valued_at_the_cache_read_rate_and_it_holds_no_text(metrics):
    body, _, _ = two_reads()
    out, ctx = A.pre_forward(body, env=ON, session="s1", record_event=metrics.record_layer_event, model=MODEL)
    A.post_usage(ctx, OK_USAGE)
    A.post_usage(ctx, OK_USAGE)                                          # a replayed callback is not a second row
    (layer, rid, avoided, spent, dollars, basis, detail), = ledger(metrics)
    assert (layer, rid, spent, basis) == ("ast_diff", "req-1", 0, A.BASIS)
    assert avoided == ctx.saved_tokens > 100
    assert dollars == pytest.approx(avoided * 0.5 / 1_000_000), "valued at cache-read, not at fresh input"
    for leak in ("/w/a.py", "func_", "x = x"):
        assert leak not in detail, "the row stores counts and sizes, never a path or code"
    assert '"tail_tokens"' in detail and '"history_tokens"' in detail and '"prefix_move"' in detail


def test_shadow_writes_a_zero_avoided_row_with_the_would_be_number_in_detail(metrics):
    import json
    body, _, _ = two_reads()
    _, ctx = A.pre_forward(body, env=SHADOW, session="s1", record_event=metrics.record_layer_event, model=MODEL)
    A.post_usage(ctx, OK_USAGE)
    (_, _, avoided, spent, dollars, basis, detail), = ledger(metrics)
    assert (avoided, spent, dollars, basis) == (0, 0, None, A.SHADOW_BASIS)
    assert json.loads(detail)["would_avoid_tokens"] == ctx.saved_tokens > 100


def test_an_unreported_or_failed_response_writes_nothing_and_a_missing_sink_is_fine(metrics):
    body, _, _ = two_reads()
    _, ctx = A.pre_forward(body, env=ON, session="s1", record_event=metrics.record_layer_event, model=MODEL)
    A.post_usage(ctx, {"status": 500, "usage_source": "body", "request_id": "r"})
    A.post_usage(ctx, {"status": 200, "usage_source": "estimate", "request_id": "r"})
    assert ledger(metrics) == []
    A.post_usage(None, OK_USAGE)
    _, bare = A.pre_forward(body, env=ON, session="s1")
    A.post_usage(bare, OK_USAGE)                                         # no record_event: no row, no error


def test_a_failing_ledger_write_is_counted_and_never_raised():
    body, _, _ = two_reads()

    def boom(*a, **k):
        raise RuntimeError("db down")
    _, ctx = A.pre_forward(body, env=ON, session="s1", record_event=boom, model=MODEL)
    A.post_usage(ctx, OK_USAGE)
    assert A.COUNTERS.snapshot().get("ast_diff.record_error") == 1


def test_a_warm_prefix_that_moves_is_charged_as_tokens_spent_and_a_cold_one_is_not():
    import json
    msgs = [{"role": "user", "content": "x" * 400} for _ in range(6)]
    A._prefix_move("s", msgs, {"h": (False, 2)}, "on", 1000.0)           # last request sent block h in full
    later = msgs + [{"role": "user", "content": "y" * 400}]
    spent, state = A._prefix_move("s", later, {"h": (True, 2)}, "on", 1100.0)    # now it is sent reduced
    assert state == "moved"
    assert spent == len(json.dumps(msgs[2:6], separators=(",", ":"))) // A.CHARS_PER_TOKEN > 0
    A._prefix_move("c", msgs, {"h": (False, 2)}, "on", 1000.0)
    assert A._prefix_move("c", later, {"h": (True, 2)}, "on", 1000.0 + A.CACHE_TTL_S + 1) == (0, "cold")


def test_an_unseen_session_or_no_session_says_unknown_instead_of_guessing():
    msgs = [{"role": "user", "content": "x"}]
    assert A._prefix_move("fresh", msgs, {"h": (True, 0)}, "on", 1.0) == (0, "unknown")
    assert A._prefix_move("", msgs, {"h": (True, 0)}, "on", 1.0) == (0, "unknown")
    assert A._prefix_move("fresh2", msgs, {"h": (False, 0)}, "on", 1.0) == (0, "none")
    assert A._prefix_move("fresh2", msgs, {"h": (False, 0)}, "on", 2.0) == (0, "none")


# ----------------------------------------- (4) round trip over real files and this repo's history

SAFE_REASONS = ("no_unchanged_run", "below_gain", "unparseable_view", "fmt_mismatch")


def test_a_one_line_insertion_into_every_real_gateway_module_rebuilds_byte_for_byte():
    import ast
    checked = reduced = 0
    for p in sorted(APP.glob("*.py")):
        src = p.read_text(encoding="utf-8").split("\n")
        if len("\n".join(src)) < 1500:
            continue
        variant = src[:len(src) // 2] + ["# mutated"] + src[len(src) // 2:]
        try:
            ast.parse("\n".join(variant))
        except SyntaxError:
            continue                                          # a backslash continuation: not a valid variant
        for sep in (ARROW, TAB):
            base, new = numbered(src, sep), numbered(variant, sep)
            r = A.reduce_text(base, new, path=str(p), anchor="t1")
            checked += 1
            if isinstance(r, A.Reduction):
                reduced += 1
                assert A.reconstruct(base, r.text) == new, p.name
            else:
                assert r in SAFE_REASONS, (p.name, r)       # never `verify_failed`: the view is always lossless
    assert checked >= 20 and reduced >= 20, (checked, reduced)    # the loop really ran and really reduced


def test_consecutive_versions_of_this_repos_own_files_rebuild_byte_for_byte():
    root = APP.parents[3]

    def git(*a):
        return subprocess.run(["git", "-C", str(root), *a], capture_output=True, text=True, timeout=60)
    if git("rev-parse", "--git-dir").returncode != 0:
        pytest.skip("not a git checkout")
    pairs = reduced = 0
    saved = before = 0
    for p in sorted(APP.glob("*.py")):
        rel = p.relative_to(root).as_posix()
        versions = []
        for sha in git("log", "--format=%H", "-n", "4", "--", rel).stdout.split():
            shown = git("show", f"{sha}:{rel}")
            if shown.returncode == 0 and shown.stdout:
                versions.append(shown.stdout.split("\n"))
        for newer, older in zip(versions[:-1], versions[1:]):          # `git log` is newest first
            if pairs >= 60:
                break
            base, new = numbered(older), numbered(newer)
            r = A.reduce_text(base, new, path=rel, anchor="t1")
            pairs += 1
            if isinstance(r, A.Reduction):
                reduced += 1
                saved += r.saved_chars
                before += r.chars_before
                assert A.reconstruct(base, r.text) == new, (rel, "history pair")
            else:
                assert r in SAFE_REASONS, (rel, r)
    if pairs < 5:
        pytest.skip(f"history too shallow to test ({pairs} pairs)")
    assert reduced >= 1 and saved > 0 and before > saved
