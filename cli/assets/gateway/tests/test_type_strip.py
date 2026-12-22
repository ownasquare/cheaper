"""type_strip: remove an annotation only when it equals the type of a literal right-hand side.

The properties worth pinning are the negative ones (what is kept), the pure-deletion guarantee
(no line added or removed, comments and layout untouched, a non-ASCII line safe), the fail-closed
re-parse check, the memoized determinism that keeps the cached prefix still, and the stateless
counters that count each site and each quote once.
"""

import copy
import json

import pytest

from ci_budget import latency_budget_ms
import layer_kit as lk
import type_strip as ts

ON = {"CHEAPER_LAYER_TYPE_STRIP": "on"}
SHADOW = {"CHEAPER_LAYER_TYPE_STRIP": "shadow"}
PAD = "# padding line so the block passes the size gate\n" * 25


@pytest.fixture(autouse=True)
def _library_only(monkeypatch):
    """These tests do not depend on the registration commit: name the layer here, and start every
    test from a cold memo so a hit from another test cannot hide a defect."""
    monkeypatch.setattr(lk, "LAYERS", tuple(dict.fromkeys(lk.LAYERS + ("type_strip",))))
    ts.clear_memo()
    yield
    ts.clear_memo()


def padded(code: str) -> str:
    return code.rstrip("\n") + "\n" + PAD


def inside_function(*stmts: str) -> str:
    return padded("def f(obj, a):\n" + "".join("    " + s + "\n" for s in stmts) + "    return 1\n")


# ------------------------------------------------------------------------------------- the rule


def test_a_fully_inferred_annotation_is_removed_and_nothing_else_changes():
    src = inside_function("count: int = 0", "name: str = 'a'", "ratio: float = -1.5",
                          "flag: bool = True", "raw: bytes = b'x'", "msg: str = f'{a}'")
    a = ts.analyze_code(src)
    assert a.reason == "ok" and a.sites == 6
    for old in ("count: int", "name: str", "ratio: float", "flag: bool", "raw: bytes", "msg: str"):
        assert old in src and old not in a.out
    assert "count = 0" in a.out and "ratio = -1.5" in a.out and "msg = f'{a}'" in a.out
    assert a.out.count("\n") == src.count("\n")                      # no line added or removed
    assert a.removed_chars == len(src) - len(a.out)


def test_self_attribute_annotation_is_removed():
    src = padded("class C:\n    def m(self):\n        self.n: int = 0\n        self.s: str = 'x'\n")
    a = ts.analyze_code(src)
    assert a.sites == 2 and "self.n = 0" in a.out and "self.s = 'x'" in a.out


KEEP = [
    "x: float = 0",                 # an int literal under a float annotation: the annotation widens
    "x: int = True",                # a bool literal is not an int literal
    "x: bool = 0",
    "x: int",                       # a bare declaration is never strippable
    "x: list = []",
    "x: 'int' = 0",
    "x: int = 1 + 2",               # not a literal
    "x: int = a",
    "x: Optional[int] = 0",
    "x: Final = 0",
    "(x): int = 0",                 # a parenthesised target
    "x: (int) = 0",                 # a parenthesised annotation
    "x: \\\n        int = 0",       # an annotation split over two lines
    "y = 1; x: int = 0",            # not first on its line
    "if a: x: int = 0",
    "obj.attr: int = 0",            # only `self.name` is a target
    "x: int = 0.5",
]


@pytest.mark.parametrize("stmt", KEEP)
def test_a_necessary_annotation_is_kept(stmt):
    src = inside_function(stmt)
    a = ts.analyze_code(src)
    assert a.out is None and a.sites == 0, stmt


def test_class_fields_module_constants_parameters_and_returns_are_kept():
    src = padded(
        "from dataclasses import dataclass\n"
        "LIMIT: int = 5\n"
        "@dataclass\n"
        "class D:\n    field: int = 0\n    other: str = 'x'\n"
        "def g(a: int = 0, b: str = 'x') -> None:\n    return None\n"
        "def h():\n    class Inner:\n        field: int = 0\n    return Inner\n")
    a = ts.analyze_code(src)
    assert a.out is None and a.reason in ("no_sites",)


def test_only_the_first_statement_on_a_line_can_be_stripped():
    src = inside_function("x: int = 1; x: int = 2")
    a = ts.analyze_code(src)
    assert a.reason == "ok" and a.sites == 1
    assert a.out == src.replace("x: int = 1; x: int = 2", "x = 1; x: int = 2")


def test_a_module_that_rebinds_a_builtin_type_name_is_left_alone():
    src = inside_function("count: int = 0") + "int = float\n"
    assert ts.analyze_code(src).reason == "shadowed"


def test_comments_and_spacing_survive_and_the_edit_is_a_pure_deletion():
    src = inside_function("ratio : float = 1.5   # keep this comment", "n:int=3")
    a = ts.analyze_code(src)
    assert a.out == src.replace("ratio : float = 1.5", "ratio = 1.5").replace("n:int=3", "n=3")


def test_non_ascii_text_before_and_on_the_line_does_not_skew_the_columns():
    src = inside_function("é: int = 5", "name: str = 'é😀'", "ü_x : str = 'ß'")
    src = "# 日本語のコメント 😀\n" + src
    a = ts.analyze_code(src)
    assert a.sites == 3
    assert a.out == (src.replace("é: int = 5", "é = 5").replace("name: str = 'é😀'", "name = 'é😀'")
                     .replace("ü_x : str = 'ß'", "ü_x = 'ß'"))


# ----------------------------------------------------------------------------------- the gates


def test_a_block_under_the_size_floor_is_skipped_even_with_a_site():
    src = "def f():\n    x: int = 0\n    return x\n" + "# pad\n" * 90          # about 600 characters
    assert 100 < len(src) < ts.MIN_BLOCK_CHARS
    assert ts.analyze_cached(src).reason == "small" and ts.analyze_code(src).reason == "small"
    assert ts.analyze_code(src, gates=False).sites == 1          # the ceiling script's view


def test_the_size_floor_is_exact_at_its_boundary():
    base = "def f():\n    x: int = 0\n"
    at = base + "#" * (ts.MIN_BLOCK_CHARS - len(base) - 1) + "\n"
    assert len(at) == ts.MIN_BLOCK_CHARS and ts.analyze_cached(at).sites == 1
    assert ts.analyze_cached(at[:-1]).reason == "small"


def test_the_floor_uses_characters_over_five_not_the_over_counting_estimate():
    # 200 tokens at 5 characters per token is 1,000 characters; est_tokens would say 286 here.
    assert ts.MIN_BLOCK_CHARS == 200 * 5
    assert lk.est_tokens(ts.MIN_BLOCK_CHARS - 1) > 200


def test_the_keep_marker_skips_the_block():
    src = inside_function("x: int = 0") + "# cheaper: keep-types\n"
    assert ts.analyze_code(src).reason == "keep"


def test_unparseable_carriage_return_and_oversized_blocks_are_skipped():
    assert ts.analyze_code(padded("def f(:\n    x: int = 0\n")).reason == "parse"
    assert ts.analyze_code(inside_function("x: int = 0").replace("\n", "\r\n")).reason == "cr"
    big = "def f():\n    x: int = 0\n" + "y = 1\n" * 70000
    assert len(big) > ts.MAX_BLOCK_CHARS and ts.analyze_code(big).reason == "too_big"


def test_a_block_with_more_candidate_lines_than_the_cap_is_skipped():
    src = "def f():\n" + "    x: int = 0\n" * (ts.MAX_HINTS + 1)
    assert ts.analyze_code(src).reason == "too_many"


def test_a_block_with_no_candidate_line_is_never_parsed(monkeypatch):
    def boom(_src):
        raise AssertionError("parsed a block that cannot hold a site")
    monkeypatch.setattr(ts, "_parse", boom)
    assert ts.analyze_code(padded("def f():\n    return 1\n")).reason == "no_sites"


def test_a_fault_inside_the_analysis_is_a_skip_never_a_raise(monkeypatch):
    monkeypatch.setattr(ts, "_candidates", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("x")))
    a = ts.analyze_code(inside_function("x: int = 0"))
    assert a.out is None and a.reason == "error:RuntimeError"


# ------------------------------------------------------------------ fail closed: the re-parse check


def test_the_output_must_equal_the_input_tree_with_only_the_chosen_nodes_changed(monkeypatch):
    src = inside_function("count: int = 0")
    real = ts._site_span

    def one_char_too_many(line, target, typ, col):
        span = real(line, target, typ, col)
        return None if span is None else (span[0] - 1, span[1])      # also eats the last letter of the target

    monkeypatch.setattr(ts, "_site_span", one_char_too_many)
    a = ts.analyze_code(src)
    assert a.out is None and a.reason == "verify"
    monkeypatch.setattr(ts, "_site_span", real)
    assert ts.analyze_code(src).reason == "ok"


def test_a_verifier_that_says_no_returns_the_input_unchanged(monkeypatch):
    monkeypatch.setattr(ts, "_verify", lambda *_a: False)
    assert ts.analyze_code(inside_function("x: int = 0")).reason == "verify"


# ---------------------------------------------------------------- the two containers of code


def listing(code: str, first: int = 1, sep: str = "\t") -> str:
    return "\n".join(f"{n:>6}{sep}{line}" for n, line in enumerate(code.split("\n"), first))


SRC = inside_function("count: int = 0", "name: str = 'a'")


@pytest.mark.parametrize("sep", ["\t", "\u2192"])
def test_a_read_listing_loses_only_the_annotations_and_keeps_every_line_number(sep):
    text = listing(SRC, sep=sep)
    u = ts.strip_listing(text)
    assert u.reason == "ok" and u.sites == 2
    want = text.replace("count: int = 0", "count = 0").replace("name: str = 'a'", "name = 'a'")
    assert u.text == want
    assert [ln[:7] for ln in u.text.split("\n")] == [ln[:7] for ln in text.split("\n")]


def test_a_partial_listing_and_a_trailer_after_it_are_handled():
    text = listing(SRC, first=40) + "\n\n<system-reminder>\nnot code\n</system-reminder>\n"
    u = ts.strip_listing(text)
    assert u.reason == "ok" and u.text.endswith("<system-reminder>\nnot code\n</system-reminder>\n")
    assert u.text.startswith("    40\t") and "count = 0" in u.text


def test_text_that_is_not_a_consecutive_numbered_listing_is_not_touched():
    broken = listing(SRC).replace("     3\t", "     9\t", 1)          # the numbers stop being consecutive
    assert ts.strip_listing(broken).text is None
    assert ts.strip_listing(SRC).reason == "not_listing"            # plain code in a tool_result
    assert ts.strip_listing("1\tx = 1\n2\ty = 2\n").reason == "small"


def test_fenced_python_in_user_text_is_rewritten_and_the_prose_is_not():
    prose = "Please fix `x: int = 0` in this:\n"
    text = prose + "```python\n" + SRC + "\n```\nand this one stays:\n```js\nlet a: number = 1;\n```\n"
    u = ts.strip_fences(text)
    assert u.reason == "ok" and u.sites == 2
    assert u.text.startswith(prose) and "let a: number = 1;" in u.text
    assert u.text.count("count = 0") == 1 and "count: int" not in u.text
    assert ts.strip_fences("no fence here").reason == "no_fence"
    assert ts.strip_fences("```js\n" + SRC + "\n```").text is None     # only python fences


# ------------------------------------------------------------------------- registration


def test_the_layer_is_registered_and_the_switchboard_lists_it_as_wired(monkeypatch):
    import features
    monkeypatch.undo()                              # drop the autouse patch: read the real tuple
    assert ts.LAYER in lk.LAYERS
    row = features.BY_ID[ts.LAYER]
    assert row.env == lk.ENV_PREFIX + ts.LAYER.upper() and row.states == features.MODES
    assert row.wired is True and row.default == "off" and row.docs.endswith("-type-strip.md")
    assert lk.layer_mode(ts.LAYER, env={}) == "off"


# ------------------------------------------------------------------------------ the seam


def use(tid, name, **inp):
    return {"role": "assistant", "content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}]}


def result(tid, text, **extra):
    return {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": text, **extra}]}


def convo(*msgs, **kw):
    b = {"model": "claude-x", "max_tokens": 64, "system": [{"type": "text", "text": "S"}],
         "tools": [{"name": "Read"}], "messages": [{"role": "user", "content": "go"}, *msgs]}
    b.update(kw)
    return b


def run(b, env=ON, **kw):
    sink = lk.MemorySink()
    out, ctx = ts.pre_forward(b, env=env, sink=sink, **kw)
    return out, ctx, sink


READ1 = [use("t1", "Read", file_path="/a.py"), result("t1", listing(SRC))]


def test_off_by_default_returns_the_same_object_and_records_nothing():
    b = convo(*READ1)
    out, ctx, sink = run(b, env={})
    assert out is b and ctx is None and sink.events == []


def test_shadow_counts_but_never_changes_the_request():
    b = convo(*READ1)
    before = copy.deepcopy(b)
    out, ctx, sink = run(b, env=SHADOW)
    assert out is b and b == before and ctx.applied is False
    ev = sink.events[0]
    assert ev.action == "shadow" and ev.applied is False and ev.detail["sites_new"] == 2
    # `: int` and `: str` are 10 characters, so the first-send estimate is 10 // 5 = 2 tokens
    assert ev.detail["chars_new"] == 10 and ev.est_tokens_avoided == 2 and ev.est_basis == ts.EST_BASIS


def test_on_rewrites_the_listing_and_leaves_every_other_object_alone():
    b = convo(*READ1, use("t2", "Read", file_path="/b.py"), result("t2", "short"))
    before = copy.deepcopy(b)
    out, ctx, sink = run(b)
    assert out is not b and b == before                                   # the input is untouched
    assert out["system"] is b["system"] and out["tools"] is b["tools"]
    assert out["messages"][0] is b["messages"][0] and out["messages"][1] is b["messages"][1]
    assert out["messages"][4] is b["messages"][4]                         # the unrelated tool_result
    new = out["messages"][2]["content"][0]
    assert new["tool_use_id"] == "t1" and "count = 0" in new["content"] and "count: int" not in new["content"]
    assert ctx.applied and sink.events[0].action == "apply"


def test_other_block_keys_survive_and_only_user_messages_are_rewritten():
    blk = {"type": "tool_result", "tool_use_id": "t1", "content": [{"type": "text", "text": listing(SRC)}],
           "cache_control": {"type": "ephemeral"}}
    asst_text = {"role": "assistant", "content": [{"type": "text", "text": "```python\n" + SRC + "\n```"}]}
    b = convo(use("t1", "Read", file_path="/a.py"), {"role": "user", "content": [blk]}, asst_text)
    out, _, _ = run(b)
    new = out["messages"][2]["content"][0]
    assert new["cache_control"] == {"type": "ephemeral"}
    assert "count = 0" in new["content"][0]["text"]
    assert out["messages"][3] is asst_text                                 # the model's own text


def test_an_error_result_and_a_str_user_message_with_a_fence_are_handled_correctly():
    err = convo(use("t1", "Read", file_path="/a.py"), result("t1", listing(SRC), is_error=True))
    assert run(err)[0] is err
    fenced = {"model": "claude-x", "messages": [{"role": "user", "content": "```python\n" + SRC + "\n```"}]}
    out, _, _ = run(fenced)
    assert "count = 0" in out["messages"][0]["content"]


def test_the_kill_header_the_provider_and_a_bad_body_stand_the_layer_down():
    b = convo(*READ1)
    assert run(b, headers={"x-cheaper-layers-off": "type_strip"})[1] is None
    assert run(b, headers={"x-cheaper-layers-off": "all"})[1] is None
    assert run(b, env={**ON, "CHEAPER_LAYERS_DISABLE": "1"})[1] is None
    out, _, sink = run(b, provider="openai")
    assert out is b and sink.events[0].reason == "provider"
    out, _, sink = run({"messages": "nope"})
    assert sink.events[0].reason == "shape"
    assert ts.pre_forward("not a dict", env=ON)[0] == "not a dict"


def test_a_fault_leaves_the_callers_body_and_is_recorded(monkeypatch):
    monkeypatch.setattr(ts, "plan_strip", lambda _b: (_ for _ in ()).throw(RuntimeError("x")))
    b = convo(*READ1)
    out, _, sink = run(b)
    assert out is b and sink.events[0].reason == "error:RuntimeError" and sink.events[0].applied is False


# ------------------------------------------------------- prefix stability and the memo


def history(k):
    msgs = []
    for i in range(k):
        src = padded(f"def fn{i}():\n    count: int = {i}\n    return count\n")
        msgs += [use(f"t{i}", "Read", file_path=f"/f{i}.py"), result(f"t{i}", listing(src))]
    return convo(*msgs)


def test_the_rewritten_history_is_the_same_prefix_on_every_later_turn():
    outs = [run(history(k))[0] for k in (3, 4, 5)]
    for a, b in zip(outs, outs[1:]):
        n = len(a["messages"])
        assert json.dumps(a["messages"], sort_keys=True) == json.dumps(b["messages"][:n], sort_keys=True)
    assert all("count: int" not in json.dumps(o) for o in outs)           # every block, not only the newest


def test_a_cold_memo_and_a_warm_memo_give_the_same_bytes():
    b = history(4)
    first = run(b)[0]
    ts.clear_memo()
    assert json.dumps(run(b)[0], sort_keys=True) == json.dumps(first, sort_keys=True)


def test_the_memo_returns_the_same_analysis_and_stays_bounded(monkeypatch):
    monkeypatch.setattr(ts, "_MEMO_MAX_ENTRIES", 2)
    srcs = [padded(f"def f():\n    x: int = {i}\n") for i in range(3)]
    for s in srcs:
        ts.analyze_cached(s)
    assert len(ts._MEMO) == 2
    hit = ts.analyze_cached(srcs[2])
    assert ts.analyze_cached(srcs[2]) is hit and hit.sites == 1


# ------------------------------------------------ counters: stateless, each event counted once


def test_a_site_is_counted_once_in_the_request_where_its_block_is_the_newest():
    r1 = convo(*READ1)
    r2 = convo(*READ1, use("t2", "Bash", command="ls"), result("t2", "a.py"))
    d1 = run(r1, env=SHADOW)[2].events[0].detail
    d2 = run(r2, env=SHADOW)[2].events[0].detail
    assert d1["sites_new"] == 2 and d1["sites"] == 2
    assert d2["sites_new"] == 0 and d2["sites"] == 2           # still in the history, not counted again


def test_a_quote_of_original_only_text_counts_once_in_the_request_after_it():
    edit = use("t2", "Edit", file_path="/a.py", old_string="    count: int = 0\n",
               new_string="    count: int = 1\n")
    r2 = convo(*READ1, edit, result("t2", "edited"))
    r3 = convo(*READ1, edit, result("t2", "edited"), use("t3", "Bash", command="ls"), result("t3", "a.py"))
    d2 = run(r2, env=SHADOW)[2].events[0].detail
    d3 = run(r3, env=SHADOW)[2].events[0].detail
    assert d2["quote_old"] == 1 and d2["quote_other"] == 0
    assert d3["quote_old"] == 0 and d3["quote_other"] == 0     # the edit is no longer the newest assistant turn


def test_a_write_is_not_counted_as_a_failed_edit_and_a_stripped_quote_is_no_quote():
    write = use("t2", "Write", file_path="/b.py", content="def f():\n    count: int = 0\n")
    d = run(convo(*READ1, write, result("t2", "ok")), env=SHADOW)[2].events[0].detail
    assert d["quote_old"] == 0 and d["quote_other"] == 1
    stripped = use("t2", "Edit", file_path="/a.py", old_string="    count = 0\n", new_string="x")
    d = run(convo(*READ1, stripped, result("t2", "ok")), env=SHADOW)[2].events[0].detail
    assert d["quote_old"] == 0 and d["quote_other"] == 0


def test_no_prompt_text_reaches_an_event():
    ev = run(convo(*READ1), env=SHADOW)[2].events[0]
    assert "count" not in json.dumps(ev.to_dict(), sort_keys=True)


# --------------------------------------------------------------------------------- latency


def big_history(files, dense_every):
    funcs = 25                                                   # about 4 KB a file
    msgs = []
    for i in range(files):
        ann = dense_every and i % dense_every == 0
        rows = []
        for f in range(funcs):
            rows += [f"def fn_{i}_{f}(a, b=1):",
                     f"    total: int = {f}" if ann else f"    total = {f}",
                     "    for k in range(a):", "        total += k * b", "    return total", ""]
        msgs += [use(f"t{i}", "Read", file_path=f"/f{i}.py"), result(f"t{i}", listing("\n".join(rows)))]
    return convo(*msgs)


def test_a_cold_memo_over_a_long_history_stays_inside_the_latency_budget():
    b = big_history(150, dense_every=10)                         # 300 messages, 15 files with sites
    ts.clear_memo()
    cold = run(b)[2].events[0]
    warm = run(b)[2].events[0]
    assert cold.detail["sites"] == 15 * 25
    assert cold.overhead_ms < latency_budget_ms(), cold.overhead_ms
    assert warm.overhead_ms < latency_budget_ms() / 4, warm.overhead_ms
