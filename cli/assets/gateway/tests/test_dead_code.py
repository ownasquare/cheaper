"""dead_code: unused imports and unreachable statements, stripped from whole-file Python reads."""

import ast
import inspect
import json

import pytest

import dead_code as dc
from ci_budget import latency_budget_ms
import layer_kit as lk


PAD = "".join(f"v{i} = {i}\n" for i in range(8))      # enough plain code that a file is not a re-export hub


def strip(src, pad=True):
    """(text left after the plan is applied, the plan). The text is what a reader would see."""
    src = src + PAD if pad else src
    r = dc.strip_source(src)
    gone = {k for a, b in r.ranges for k in range(a, b + 1)}
    return "\n".join(ln for k, ln in enumerate(src.split("\n"), 1) if k not in gone), r


# ---- an unused import is removed, a used one is preserved -------------------------------------

def test_an_unused_import_is_removed_and_a_used_one_is_preserved():
    out, r = strip("import os\nimport sys\n\nprint(sys.argv)\n")
    assert "import os" not in out and "import sys" in out
    assert r.imports == 1 and r.reason == "ok"


@pytest.mark.parametrize("use", [
    "x = json.dumps(1)",                                  # attribute call
    "@json.dumps\ndef f(): pass",                         # decorator
    "def f(a=json.dumps): pass",                          # default argument
    "def f(a: json.JSONDecoder): pass",                   # annotation
    "class C(json.JSONDecoder): pass",                    # base class
    "x = [json for _ in ()]",                             # bare name
])
def test_every_way_of_using_a_name_keeps_its_import(use):
    out, r = strip("import json\n\n" + use + "\n")
    assert "import json" in out and r.imports == 0


def test_import_a_dot_b_binds_a():
    out, _ = strip("import os.path\nprint(os.getcwd())\n")
    assert "import os.path" in out                        # `os` is used, so the statement is used
    out, r = strip("import os.path\nx = 1\n")
    assert "import os.path" not in out and r.imports == 1


# ---- every exemption keeps its import ---------------------------------------------------------

KEEP = {
    "all_exports": "import os\n__all__ = ['os']\nx = 1\n",
    "all_anything": "import os\n__all__ = []\nx = 1\n",
    "star_import": "from os import *\nx = 1\n",
    "future": "from __future__ import annotations\nx = 1\n",
    "type_checking": "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import numpy\nx = 1\n",
    "getattr": "import os\nx = getattr(object, 'a')\n",
    "importlib": "import os\nimport importlib\nx = 1\n",
    "eval": "import os\nx = eval('1')\n",
    "exec": "import os\nexec('x = 1')\n",
    "globals": "import os\nx = globals()\n",
    "dunder_import": "import os\nx = __import__('json')\n",
    "string_annotation": "from foo import Bar\ndef f(x: 'Bar'): pass\n",
    "type_comment": "from typing import List\nx = []  # type: List[int]\n",
    "fixture_argument": "from fixtures import db\ndef test_it(db): pass\n",
    "noqa": "import os  # noqa: F401\nx = 1\n",
    "semicolon": "import os; x = 1\n",
    "redefined": "import foo\ndef foo(): pass\n",
    "nested_binding": "import os\ndef f():\n    import os\n    return 1\n",
    "string_mention": "import os\nx = 'os'\n",
    "partly_used": "from typing import Any, List\nx: Any = 1\n",
}
REEXPORT = "from .a import x\nfrom .b import y\nfrom .c import z\n"


@pytest.mark.parametrize("name", sorted(KEEP))
def test_exemptions_are_preserved(name):
    src = KEEP[name]
    out, r = strip(src)
    assert out == src + PAD and r.imports == 0 and not r.ranges, name


def test_a_partly_used_import_is_counted_not_rewritten():
    assert strip(KEEP["partly_used"])[1].partial == 1
    assert dc.strip_source(REEXPORT).hub is True
    assert strip(REEXPORT, pad=False)[0] == REEXPORT


def test_a_docstring_mention_does_not_keep_an_import():
    out, _ = strip('"""Uses os somewhere."""\nimport os\nx = 1\n')
    assert "import os" not in out


# ---- unreachable statements -------------------------------------------------------------------

@pytest.mark.parametrize("stop,where", [
    ("return 1", "def f():\n    {s}\n    dead()\n    more = 2\n"),
    ("raise ValueError()", "def f():\n    {s}\n    dead()\n"),
    ("continue", "for i in range(3):\n    {s}\n    dead()\n"),
    ("break", "while True:\n    {s}\n    dead()\n"),
    ("return 1", "class C:\n    def m(self):\n        try:\n            {s}\n            dead()\n"
                 "        finally:\n            pass\n"),
])
def test_statements_after_a_terminator_are_removed_and_the_terminator_stays(stop, where):
    src = where.format(s=stop)
    out, r = strip(src)
    assert "dead()" not in out and stop in out and r.unreachable >= 1
    ast.parse(out)


def test_if_false_and_if_zero_are_removed_when_they_have_no_else():
    out, r = strip("x = 1\nif False:\n    boom()\nif 0:\n    boom2()\ny = 2\n")
    assert "boom" not in out and "x = 1" in out and "y = 2" in out and r.unreachable == 2


@pytest.mark.parametrize("src", [
    "x = 1\nif False:\n    a()\nelse:\n    b()\n",            # the else branch is live
    "x = 1\nif True:\n    a()\n",                              # not dead
    "x = 1\nif 0.0:\n    a()\n",                               # only the literals False and 0
    "x = 1\nif None:\n    a()\n",
    "def f():\n    if False:\n        a()\n",                 # removing it would empty the body
    "def f():\n    return 1; dead()\n",                        # a semicolon hides a second statement
    "def f():\n    pass\n",
])
def test_things_that_are_not_provably_dead_are_preserved(src):
    out, r = strip(src)
    assert out == src + PAD and not r.ranges


def test_a_decorated_function_after_return_is_removed_with_its_decorator():
    out, _ = strip("def f():\n    return 1\n    @deco\n    def g():\n        pass\n")
    assert "@deco" not in out and "def g" not in out


def test_the_output_always_parses():
    for src in [*KEEP.values(), "def f():\n    return 1\n    x = 2\n", "if False:\n    a()\nx = 1\n"]:
        ast.parse(strip(src)[0])


# ---- a generator or coroutine stays one (yield, await, global, nonlocal are never removed) -----

def _kinds(code, prefix=""):
    """{qualified name: generator / coroutine / async-generator flag bits} for every function in `code`."""
    mask = inspect.CO_GENERATOR | inspect.CO_COROUTINE | inspect.CO_ASYNC_GENERATOR
    found = {}
    for const in code.co_consts:
        if inspect.iscode(const):
            name = f"{prefix}{const.co_name}"
            found[name] = const.co_flags & mask
            found.update(_kinds(const, name + "."))
    return found


@pytest.mark.parametrize("src", [
    "def f():\n    return\n    yield\n",
    "def f():\n    raise ValueError()\n    yield\n",
    "def f():\n    if False:\n        yield\n",
    "def f():\n    if 0:\n        yield 1\n    return 2\n",
    "def f():\n    return\n    yield from ()\n",
    "def f():\n    return\n    x = yield\n",
    "def f():\n    return\n    print((yield))\n",
    "def f():\n    for i in ():\n        continue\n        yield i\n",
    "def f():\n    while True:\n        break\n        yield\n",
    "def f():\n    try:\n        return\n        yield\n    finally:\n        pass\n",
    "def f():\n    try:\n        pass\n    except OSError:\n        return\n        yield\n",
    "def f(a):\n    match a:\n        case 1:\n            return\n            yield\n",
    "class C:\n    def f(self):\n        return\n        yield\n",
    "def outer():\n    def inner():\n        return\n        yield\n    return inner\n",
    "def outer():\n    x = 1\n    return x\n    def inner():\n        yield\n",
    "async def f():\n    return\n    yield\n",
    "async def f():\n    if False:\n        yield\n",
    "def f():\n    if False:\n        yield\n    x = 1\n",
    "async def f():\n    if False:\n        yield\n    x = 1\n",
    "def f():\n    return\n    g = lambda: (yield)\n",
])
def test_removing_dead_code_keeps_the_function_the_same_kind(src):
    out, _ = strip(src)
    assert _kinds(compile(out, "<out>", "exec")) == _kinds(compile(src + PAD, "<src>", "exec"))
    ns_before, ns_after = {}, {}
    exec(src, ns_before)
    exec(out, ns_after)
    for name, obj in ns_before.items():
        if inspect.isfunction(obj):
            assert inspect.isgeneratorfunction(ns_after[name]) == inspect.isgeneratorfunction(obj)
            assert inspect.isasyncgenfunction(ns_after[name]) == inspect.isasyncgenfunction(obj)


@pytest.mark.parametrize("src", [
    "async def f(g):\n    return 1\n    await g()\n",
    "def f():\n    return 1\n    global x\n",
    "def outer():\n    x = 1\n    def f():\n        return 1\n        nonlocal x\n    return f\n",
])
def test_a_tail_with_await_global_or_nonlocal_keeps_the_function_untouched(src):
    out, r = strip(src)
    assert out == src + PAD and r.unreachable == 0


def test_a_plain_dead_statement_is_still_removed():
    out, r = strip("def f():\n    return 1\n    x = 2\n")
    assert "x = 2" not in out and r.unreachable == 1


# ---- fail closed ------------------------------------------------------------------------------

@pytest.mark.parametrize("src,why", [
    ("def f(:\n    pass\n", "syntax"),
    ("x = 1\n\x00", "unsupported_text"),
    ("x = 1\rimport os\r", "unsupported_text"),
    ("# " + "x" * (dc.MAX_BLOCK_CHARS + 1), "too_large"),
])
def test_a_block_that_does_not_parse_is_untouched(src, why):
    r = dc.strip_source(src)
    assert r.reason == why and not r.ranges


def test_the_result_is_a_pure_function_of_the_block():
    src = "import os\nimport sys\n" + PAD + "def f():\n    return 1\n    dead()\n"
    first = dc.strip_source(src)
    dc._MEMO.clear()
    again = dc.strip_source(src)
    assert first == again and dc.strip_source(src) is again


# ---- one request ------------------------------------------------------------------------------

ON = {"CHEAPER_LAYER_DEAD_CODE": "on"}
SHADOW = {"CHEAPER_LAYER_DEAD_CODE": "shadow"}
PATH = "/repo/pkg/mod.py"


def big_source(unused=12):
    imports = "".join(f"import module_{i:02d}_long_name\n" for i in range(unused))
    body = "import json\n\n\ndef load(p):\n    return json.loads(p)\n\n\ndef dump(x):\n    return json.dumps(x)\n"
    pad = "".join(f"CONST_{i:03d} = {i}  # a constant that keeps the block above the size gate\n"
                  for i in range(12))
    return imports + body + pad


def listing(src, sep="\t"):
    lines = src.split("\n")
    if lines[-1] == "":
        lines = lines[:-1]
    return "\n".join(f"{i:6d}{sep}{ln}" for i, ln in enumerate(lines, 1))


def read_turn(i, path, text, name="Read", **inp):
    tid = f"toolu_{i}"
    return [{"role": "assistant", "content": [
                {"type": "tool_use", "id": tid, "name": name, "input": {"file_path": path, **inp}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": text}]}]


def req(*turns):
    msgs = [{"role": "user", "content": "look at the code"}]
    for t in turns:
        msgs += t
    return {"model": "claude-sonnet-5-5", "max_tokens": 1024, "messages": msgs}


def run(body, env=ON, headers=None):
    sink = lk.MemorySink()
    out, ctx = dc.pre_forward(body, headers=headers, session="s", sink=sink, env=env)
    return out, ctx, sink


def result_text(body, i=2):
    return body["messages"][i]["content"][0]["content"]


def test_on_strips_the_first_whole_read_and_moves_nothing_else():
    body = req(read_turn(1, PATH, listing(big_source())))
    before = json.dumps(body, sort_keys=True)
    out, ctx, sink = run(body)
    text = result_text(out)
    assert json.dumps(body, sort_keys=True) == before                       # the caller's body is not edited
    assert "module_00_long_name" not in text and "import json" in text
    assert text.endswith(dc.MARKER.format(n=12))
    first = text.split("\n")[0]
    assert first.lstrip().startswith("13\t")                                 # survivors keep their own numbers
    orig = [ln for ln in listing(big_source()).split("\n") if "module_" not in ln]
    assert text.split("\n")[:len(orig)] == orig
    assert out["messages"][0] is body["messages"][0] and out["messages"][1] is body["messages"][1]
    assert ctx is not None and sink.events[0].action == "apply" and sink.events[0].applied


def test_the_arrow_listing_form_is_handled_too():
    out, ctx, _ = run(req(read_turn(1, PATH, listing(big_source(), sep="\u2192"))))
    assert ctx is not None and "module_00_long_name" not in result_text(out)


def test_shadow_records_and_returns_the_same_object():
    body = req(read_turn(1, PATH, listing(big_source())))
    out, ctx, sink = run(body, env=SHADOW)
    ev = sink.events[0]
    assert out is body and ctx is None
    assert ev.action == "shadow" and not ev.applied and ev.detail["imports"] == 12
    assert ev.est_tokens_avoided is None                                    # a hypothetical is not a saving


@pytest.mark.parametrize("env", [{}, {"CHEAPER_LAYER_DEAD_CODE": "off"}, {"CHEAPER_LAYER_DEAD_CODE": "bogus"}])
def test_off_by_default_and_on_a_typo(env):
    body = req(read_turn(1, PATH, listing(big_source())))
    out, ctx, sink = run(body, env=env)
    assert out is body and ctx is None and sink.events == []


@pytest.mark.parametrize("env,headers,stripped", [
    ({**ON, "CHEAPER_LAYERS_DISABLE": "1"}, None, False),
    (ON, {"x-cheaper-layers-off": "all"}, False),
    (ON, {"x-cheaper-layers-off": "dead_code"}, False),
    (ON, {"x-cheaper-layers-off": "hoist"}, True),
    (ON, {"x-cheaper-literal": "1"}, False),
    (ON, {"x-cheaper-literal": ""}, False),
    (ON, {"x-cheaper-literal": "0"}, True),
])
def test_kill_switches(env, headers, stripped):
    body = req(read_turn(1, PATH, listing(big_source())))
    out, ctx, _ = run(body, env=env, headers=headers)
    assert (out is not body) == stripped and (ctx is not None) == stripped


def _tiny():
    """Under the size gate (800 chars) yet with enough unused imports to clear the net gate, so only the
    size gate can be what stops it."""
    return listing("".join(f"import module_{i:02d}_long_name\n" for i in range(10)) + "import json\nx = json.dumps(1)\n")


def _one_unused():
    return listing("import os\n" + big_source(0))


NOT_ELIGIBLE = {
    "partial_offset": lambda: req(read_turn(1, PATH, listing(big_source()), offset=10)),
    "partial_limit": lambda: req(read_turn(1, PATH, listing(big_source()), limit=100)),
    "other_tool": lambda: req(read_turn(1, PATH, listing(big_source()), name="Bash")),
    "init_file": lambda: req(read_turn(1, "/repo/pkg/__init__.py", listing(big_source()))),
    "conftest": lambda: req(read_turn(1, "/repo/conftest.py", listing(big_source()))),
    "javascript": lambda: req(read_turn(1, "/repo/a.js", listing(big_source()))),
    "stub_file": lambda: req(read_turn(1, "/repo/a.pyi", listing(big_source()))),
    "too_small": lambda: req(read_turn(1, PATH, _tiny())),
    "below_net_gate": lambda: req(read_turn(1, PATH, _one_unused())),
    "unnumbered": lambda: req(read_turn(1, PATH, big_source())),
    "numbered_from_five": lambda: req(read_turn(1, PATH, "\n".join(
        f"{i + 4:6d}\t{ln}" for i, ln in enumerate(big_source().split("\n")[:-1], 1)))),
    "unparsable": lambda: req(read_turn(1, PATH, listing(big_source() + "def broken(:\n"))),
    "listing_cap": lambda: req(read_turn(1, PATH, listing(big_source() + "x = 1\n" * 2000))),
    "edit_before_read": lambda: req(
        [{"role": "assistant", "content": [{"type": "tool_use", "id": "e1", "name": "Write",
                                            "input": {"file_path": PATH, "content": "x"}}]},
         {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "e1", "content": "ok"}]}],
        read_turn(2, PATH, listing(big_source()))),
}


@pytest.mark.parametrize("name", sorted(NOT_ELIGIBLE))
def test_blocks_that_are_not_whole_python_reads_are_never_changed(name):
    body = NOT_ELIGIBLE[name]()
    out, ctx, sink = run(body)
    assert out is body and ctx is None, name
    assert sink.events and sink.events[0].action.startswith("skip:") and not sink.events[0].applied


def test_an_errored_read_and_an_orphan_result_are_untouched():
    body = req(read_turn(1, PATH, listing(big_source())))
    body["messages"][2]["content"][0]["is_error"] = True
    assert run(body)[0] is body
    orphan = req(read_turn(1, PATH, listing(big_source())))
    orphan["messages"][2]["content"][0]["tool_use_id"] = "toolu_unknown"
    assert run(orphan)[0] is orphan


def test_a_second_read_of_the_same_path_is_the_model_asking_again_and_is_never_stripped():
    full = listing(big_source())
    out, ctx, _ = run(req(read_turn(1, PATH, full), read_turn(2, PATH, full)))
    assert "module_00_long_name" not in result_text(out, 2)           # the first read is stripped
    assert result_text(out, 4) == full                                  # the second is the original
    assert ctx.stats.skips["reread"] == 1
    other, _, _ = run(req(read_turn(1, PATH, full), read_turn(2, "/repo/pkg/other.py", full)))
    assert "module_00_long_name" not in result_text(other, 4)          # a different path is its own first read


def test_block_shapes_other_blocks_and_cache_control_are_kept():
    body = req(read_turn(1, PATH, listing(big_source())))
    blk = body["messages"][2]["content"][0]
    blk["content"] = [{"type": "text", "text": listing(big_source())}, {"type": "text", "text": "<reminder>"}]
    blk["cache_control"] = {"type": "ephemeral"}
    out, ctx, _ = run(body)
    nb = out["messages"][2]["content"][0]
    assert ctx is not None and nb["cache_control"] == {"type": "ephemeral"}
    assert nb["content"][1] == {"type": "text", "text": "<reminder>"}
    assert "module_00_long_name" not in nb["content"][0]["text"]
    assert body["messages"][2]["content"][0]["content"][0]["text"] == listing(big_source())


# ---- prefix stability, privacy, events, faults, latency ----------------------------------------

def test_a_later_turn_leaves_every_earlier_message_byte_identical():
    full = listing(big_source())
    turn1 = req(read_turn(1, PATH, full))
    turn2 = {**turn1, "messages": turn1["messages"] + [
        {"role": "assistant", "content": [{"type": "text", "text": "I read it."}]},
        {"role": "user", "content": "now read it once more and the neighbour"}]
        + read_turn(2, PATH, full)[:1] + read_turn(2, PATH, full)[1:]
        + read_turn(3, "/repo/pkg/other.py", full)}
    a = json.dumps(run(turn1)[0]["messages"], sort_keys=True)
    b = json.dumps(run(turn2)[0]["messages"][:len(turn1["messages"])], sort_keys=True)
    assert a == b                                                       # the cached prefix does not move
    again = json.dumps(run(turn2)[0], sort_keys=True)
    dc._MEMO.clear()
    assert json.dumps(run(turn2)[0], sort_keys=True) == again           # and a cold process agrees


def test_events_hold_counts_only_never_a_path_or_a_line_of_code():
    body = req(read_turn(1, PATH, listing(big_source())))
    out, ctx, sink = run(body)
    dc.post_usage(ctx, {"input_tokens": 5, "cache_read": 100, "status": 200}, sink=sink)
    blob = json.dumps([e.to_dict() for e in sink.events])
    assert "module_00" not in blob and "/repo/" not in blob and "json.loads" not in blob
    assert {e.action for e in sink.events} == {"apply", "observe"}


def test_the_saving_is_an_estimate_with_its_basis_and_is_a_lower_bound_net_of_the_marker():
    body = req(read_turn(1, PATH, listing(big_source())))
    out, ctx, sink = run(body)
    dc.post_usage(ctx, {"input_tokens": 5, "cache_read": 100, "cache_create_5m": 0}, sink=sink)
    obs = sink.events[-1]
    assert obs.action == "observe" and obs.est_basis == dc.EST_BASIS and obs.est_tokens_avoided > 0
    assert obs.to_dict()["est_tokens_avoided"] == obs.est_tokens_avoided
    assert obs.observed == {"input_tokens": 5, "cache_read": 100, "cache_create_5m": 0}
    removed = len(listing(big_source())) - len(result_text(out)) + len(dc.MARKER.format(n=12)) + 1
    assert 0 < obs.est_tokens_avoided <= removed / 4.0


def test_post_usage_without_a_change_records_nothing():
    sink = lk.MemorySink()
    dc.post_usage(None, {"input_tokens": 1}, sink=sink)
    assert sink.events == []


@pytest.mark.parametrize("body", [
    None, [], {}, {"model": "m"}, {"model": "m", "messages": None},
    {"model": "m", "messages": [None, 3, "x", {"role": "user", "content": None}]},
    {"model": "m", "messages": [{"role": "assistant", "content": [None, {"type": "tool_use"},
        {"type": "tool_use", "id": ["x"], "name": "Read", "input": "s"}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": ["x"], "content": 5}]}]},
])
def test_garbage_in_is_returned_unchanged_and_never_raises(body):
    out, ctx = dc.pre_forward(body, session="s", sink=lk.MemorySink(), env=ON)
    assert out is body and ctx is None


def test_a_fault_leaves_the_callers_body_and_is_counted(monkeypatch):
    def boom(_body):
        raise RuntimeError("fault")
    monkeypatch.setattr(dc, "transform", boom)
    before = dc.FAULTS["pre_forward"]
    body = req(read_turn(1, PATH, listing(big_source())))
    sink = lk.MemorySink()
    out, ctx = dc.pre_forward(body, session="s", sink=sink, env=ON)
    assert out is body and ctx is None and dc.FAULTS["pre_forward"] == before + 1
    assert sink.events[0].action == "skip:error"


def test_a_cold_pass_over_a_large_file_stays_inside_the_latency_budget():
    words = "lorem ipsum dolor sit amet " * 10
    src = "".join(f"import mod_{i:03d}\n" for i in range(100)) + "".join(
        f"def fn_{i:04d}(a, b):\n    x = a + b + len('{words}')\n    return x * {i}\n    dead_{i}()\n\n"
        for i in range(330))
    body = req(read_turn(1, PATH, listing(src)))
    times = []
    for _ in range(12):
        dc._MEMO.clear()
        with lk.timed() as t:
            out, ctx, _ = run(body)
        times.append(t.ms)
    assert ctx is not None and len(src) > 100_000
    assert lk.p95(times) < latency_budget_ms()


def test_the_layer_name_is_registered_so_its_switches_exist():
    assert "dead_code" in lk.LAYERS
    assert lk.layer_mode("dead_code", env=ON) == "on"
