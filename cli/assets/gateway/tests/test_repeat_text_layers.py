"""The sixteen repeat-text layers.

Python-level (read the python-fenced blocks): const_expr, const_table, fmt_spec (measure-only), pure_collapse, attr_collapse,
sub_collapse, method_collapse, type_cache, sig_cache, comment_promote, alias_control.
Prose-level (read the prose of system and USER text, never fenced code or inline code): template_specialize,
boilerplate_extract, entity_coref, url_short, synonym_compress.

"Session-level" = all text blocks of the request (system, then USER; never a tool_result or an assistant turn), in order. The
first copy always stays in full and a later copy depends only on earlier text, so earlier bytes never change between
turns. Per layer: the handled case is shortened, the guarded case is left intact, shadow/on/off through pre_forward,
first copies byte-identical, output a pure function of the ordered blocks. Written without a pytest run (the owner
ordered implementation first); a stub runner calls these functions directly."""
from __future__ import annotations

import ast
import importlib
import types

import pytest

import code_layer as cl
import layer_kit as lk

PY_SESSION = ("const_expr", "const_table", "type_cache", "sig_cache", "comment_promote")
LOCAL = ("pure_collapse", "attr_collapse", "sub_collapse", "method_collapse")
PROSE = ("template_specialize", "boilerplate_extract", "entity_coref", "url_short", "synonym_compress")
ALL = PY_SESSION + ("fmt_spec",) + LOCAL + ("alias_control",) + PROSE
REWRITING = tuple(i for i in ALL if i != "fmt_spec")
LONGC = "an important comment that says the delete endpoint must not be called without a backup first"


def mod(name):
    return importlib.import_module(name)


def fence(srcs):
    return "".join("```python\n" + s + "```\n\n" for s in srcs)


def unfence(text):
    return [m.group("code") for m in cl._FENCE.finditer(text) if m.group("lang") == "python"]


def _body(system, *user_texts):
    msgs = [{"role": "user", "content": [{"type": "text", "text": t}]} for t in user_texts]
    return {"model": "m", "max_tokens": 8, "system": [{"type": "text", "text": system}], "messages": msgs}


def texts_of(body):
    return [body["system"][0]["text"]] + [m["content"][0]["text"] for m in body["messages"]]


def run_texts(name, texts):
    """The layer's rewrite of an ordered text list: `(new_texts, aggregate)`."""
    body, agg = mod(name).process_body(_body(texts[0], *texts[1:]))
    return texts_of(body), agg


def split_session(srcs, thr, intro="notes\n"):
    """First `thr` copies in the system text, the rest in one user text: the count runs across both."""
    return [intro + fence(srcs[:thr]), "run\n" + fence(srcs[thr:])]


# ---- python-level, session-level: (same pattern, unique pattern) with @@ = copy number, threshold ----------------------
PYS = {
    "const_expr": ("SECONDS_@@ = 60 * 60 * 24 * 365 * 100 * 1000 * 1000 * 1000 * 1000\n",
                   "SECONDS_@@ = 60 * 60 * 24 * 365 * 100 * 1000 * 1000 * 1000 * @@\n", 3),
    "const_table": ('TABLE_@@ = {"alpha": 1, "beta": 2, "gamma": 3, "delta": 4, "epsilon": 5, "zeta": 6}\n',
                    'TABLE_@@ = {"alpha": 1, "beta": 2, "gamma": 3, "delta": 4, "epsilon": 5, "zeta": @@}\n', 3),
    "type_cache": ("class T@@:\n    registry: Mapping[str, Sequence[Tuple[int, str, Optional[float]]]]\n",
                   "class T@@:\n    registry: Mapping[str, Sequence[Tuple[int, str, Optional[@@]]]]\n", 1),
    "sig_cache": ("class S@@:\n    def run(self, items: List[Dict[str, int]], limit: int = 10) -> Optional[List[str]]:\n        return None\n",
                  "class S@@:\n    def run(self, items: List[Dict[str, int]], limit: int = @@) -> Optional[List[str]]:\n        return None\n", 1),
    "comment_promote": ("# IMPORTANT: %s\nx@@ = 1\n" % LONGC, "# IMPORTANT: %s @@\nx@@ = 1\n" % LONGC, 2),
}


def pyblocks(name, n, same=True):
    return [PYS[name][0 if same else 1].replace("@@", str(i)) for i in range(n)]


# ---- python-level, one block (function-local or per-block) ------------------------------------------------------------
LOCAL_SRC = {
    "pure_collapse": ("def f(self, x):\n    a = round(self.config.scale * self.config.offset, 2) + 1\n"
                      "    b = round(self.config.scale * self.config.offset, 2) * 2\n"
                      "    c = round(self.config.scale * self.config.offset, 2) - x\n    return a, b, c\n", "print(a)"),
    "attr_collapse": ("def f(self, x):\n    a = self.config.settings.timeout_seconds + 1\n"
                      "    b = self.config.settings.timeout_seconds * 2\n"
                      "    c = self.config.settings.timeout_seconds - x\n    return a, b, c\n",
                      "self.config.settings.timeout_seconds = 9"),
    "sub_collapse": ('def f(self, data):\n    a = data["customer_account_identifier"] + 1\n'
                     '    b = data["customer_account_identifier"] * 2\n'
                     '    c = data["customer_account_identifier"] - 3\n    return a, b, c\n',
                     'data["customer_account_identifier"] = 0'),
    "method_collapse": ('def f(self, label):\n    a = label.replace("alpha-beta-gamma", "delta") + "1"\n'
                        '    b = label.replace("alpha-beta-gamma", "delta") + "2"\n'
                        '    c = label.replace("alpha-beta-gamma", "delta") + "3"\n    return a, b, c\n',
                        'label = label + "x"'),
    "alias_control": ("import numpy as np\n# uses numpy.linalg and numpy.random here, see numpy.org\nx = np.zeros(3)\n",
                      "import numpy as np  # full name\n# uses numpy.linalg and numpy.random here\nx = np.zeros(3)\n"),
}


def local_guarded(name):
    src, bad = LOCAL_SRC[name]
    if name == "alias_control":
        return bad
    lines = src.splitlines(keepends=True)
    return "".join(lines[:2] + ["    " + bad + "\n"] + lines[2:])


def _equiv(src, new, args):
    a, b = {}, {}
    exec(src, a)
    exec(new, b)
    return a["f"](*args) == b["f"](*args)


def _arg(name):
    cfg = types.SimpleNamespace(scale=1.5, offset=2.25, settings=types.SimpleNamespace(timeout_seconds=7))
    me = types.SimpleNamespace(config=cfg)
    return {"pure_collapse": (me, 2), "attr_collapse": (me, 3), "sub_collapse": (me, {"customer_account_identifier": 5}),
            "method_collapse": (me, "xx alpha-beta-gamma yy")}[name]


EXPR = {"pure_collapse": "round(self.config.scale * self.config.offset, 2)",
        "attr_collapse": "self.config.settings.timeout_seconds", "sub_collapse": 'data["customer_account_identifier"]',
        "method_collapse": 'label.replace("alpha-beta-gamma", "delta")'}
PROSE_CASES: dict = {}          # filled further down: name -> (handled texts, guarded texts, number of leading texts held in full)


def handled_texts(name):
    if name in PYS:
        return split_session(pyblocks(name, PYS[name][2] + 2), PYS[name][2])
    if name in LOCAL_SRC:
        return ["sys\n", "run\n" + fence([LOCAL_SRC[name][0]])]
    return PROSE_CASES[name][0]


@pytest.mark.parametrize("name", PY_SESSION)
def test_py_session_later_copies_are_shortened_and_the_first_copies_are_byte_identical(name):
    thr = PYS[name][2]
    texts = split_session(pyblocks(name, thr + 2), thr)
    out, agg = run_texts(name, texts)
    assert agg.changed and out[0] == texts[0], "the first copies stay in full"
    new, old = unfence(out[1]), unfence(texts[1])
    assert len(new) == 2 == len(old) and agg.edits == 2
    for n, o in zip(new, old):
        assert len(n) < len(o) and "above" in n
        ast.parse(n)


@pytest.mark.parametrize("name", PY_SESSION)
def test_py_session_exactly_the_threshold_number_of_copies_and_unique_patterns_stay_intact(name):
    thr = PYS[name][2]
    texts = ["notes\n" + fence(pyblocks(name, thr)), "run\n"]
    out, agg = run_texts(name, texts)
    assert not agg.changed and out == texts
    uniq = split_session(pyblocks(name, thr + 3, same=False), thr)
    out, agg = run_texts(name, uniq)
    assert not agg.changed and out == uniq and agg.blocks == thr + 3


@pytest.mark.parametrize("name", PY_SESSION)
def test_py_session_is_a_pure_function_and_adding_later_text_never_changes_earlier_output(name):
    thr = PYS[name][2]
    srcs = pyblocks(name, thr + 3)
    full, short = split_session(srcs, thr), split_session(srcs[:thr + 1], thr)
    a, _ = run_texts(name, full)
    mod(name).clear_memo()
    b, _ = run_texts(name, full)
    assert a == b
    c, _ = run_texts(name, short)
    assert a[0] == c[0] and unfence(a[1])[:1] == unfence(c[1])


def test_two_different_patterns_with_one_label_are_never_rewritten():
    srcs = ["def f%d():\n    SECONDS = 60 * 60 * 24 * 365 * 100 * 1000 * 1000 * 1000 * %d\n    return SECONDS\n" % (i, i % 2 + 1)
            for i in range(6)]
    out, agg = run_texts("const_expr", ["a\n" + fence(srcs[:3]), "b\n" + fence(srcs[3:])])
    assert not agg.changed, "the label SECONDS names two different values, so no reference to it is sound"


def test_comment_promote_leaves_unmarked_comments_alone():
    srcs = ["# %s\nx%d = 1\n" % (LONGC.replace("important", "ordinary"), i) for i in range(5)]
    out, agg = run_texts("comment_promote", ["a\n" + fence(srcs[:2]), "b\n" + fence(srcs[2:])])
    assert not agg.changed


def test_fmt_spec_is_measure_only_and_counts_the_repeats():
    srcs = ['def f%d(value):\n    return f"{value:>10.2f}"\n' % i for i in range(5)]
    texts = ["x\n" + fence(srcs[:3]), "y\n" + fence(srcs[3:])]
    out, agg = run_texts("fmt_spec", texts)
    assert out == texts and not agg.changed and agg.edits == 0 and agg.chars_removed == 0
    assert agg.skipped.get("measured_repeat") == 2
    body, sink = _body(*texts), lk.MemorySink()
    out, ctx = mod("fmt_spec").pre_forward(body, sink=sink, env={"CHEAPER_LAYER_FMT_SPEC": "on"})
    assert out is body and not ctx.applied and sink.events[-1].detail["skipped"]["measured_repeat"] == 2
    few = ["x\n" + fence(srcs[:3]), "y\n"]
    assert run_texts("fmt_spec", few)[1].skipped.get("measured_repeat") is None


@pytest.mark.parametrize("name", LOCAL)
def test_local_handled_first_copy_in_full_later_copies_use_a_name_and_the_value_is_unchanged(name):
    src = LOCAL_SRC[name][0]
    r = mod(name).transform_source(src)
    assert r.changed and r.edits == 1 and len(r.text) < len(src)
    assert r.text.count(":=") == 1 and r.text.count(EXPR[name]) == 1, "the first copy stays in full"
    assert _equiv(src, r.text, _arg(name))
    assert mod(name).transform_source(src).text == r.text


@pytest.mark.parametrize("name", LOCAL)
def test_local_guarded_cases_are_left_intact_and_measured(name):
    src = LOCAL_SRC[name][0]
    bad = local_guarded(name)
    r = mod(name).transform_source(bad)
    assert not r.changed and r.skipped.get("measured_repeat", 0) >= 3
    two = "".join(src.splitlines(keepends=True)[:3] + src.splitlines(keepends=True)[4:])
    assert not mod(name).transform_source(two).changed, "two copies are under the threshold"
    assert not mod(name).transform_source(src + "    # mutable\n").changed or "# mutable" not in src
    marked = src.replace("    return a, b, c", "    # mutable\n    return a, b, c")
    assert not mod(name).transform_source(marked).changed
    first_cond = src.replace("a = ", "a = flag and ", 1).replace("def f(self,", "def f(self, flag,", 1)
    assert not mod(name).transform_source(first_cond).changed


def test_alias_control_edits_only_comments_and_never_the_imports():
    good, bad = LOCAL_SRC["alias_control"]
    r = mod("alias_control").transform_source(good)
    assert r.changed and "np.linalg" in r.text and "np.random" in r.text and "numpy.org" in r.text
    assert ast.dump(ast.parse(good)) == ast.dump(ast.parse(r.text)) and r.text.startswith("import numpy as np\n")
    assert not mod("alias_control").transform_source(bad).changed, "an import marked as needing the full name is skipped"
    twice = good.replace("import numpy as np\n", "import numpy as np\nimport numpy as np2\n")
    assert not mod("alias_control").transform_source(twice).changed, "a module imported twice has no unique alias"


@pytest.mark.parametrize("name", REWRITING)
def test_shadow_on_off_and_the_literal_header_through_pre_forward(name):
    texts = handled_texts(name)
    body, key, sink = _body(texts[0], *texts[1:]), "CHEAPER_LAYER_" + name.upper(), lk.MemorySink()
    mod(name).clear_memo()
    out, ctx = mod(name).pre_forward(body, sink=sink, env={key: "shadow"})
    assert out is body and ctx.result.changed and sink.events[-1].action == "shadow"
    assert sink.events[-1].est_tokens_avoided > 0
    out, ctx = mod(name).pre_forward(body, sink=sink, env={key: "on"})
    assert ctx.applied and out is not body and texts_of(out) != texts_of(body)
    assert all(len(a) <= len(b) for a, b in zip(texts_of(out), texts_of(body)))
    out, none_ctx = mod(name).pre_forward(body, sink=sink, env={})
    assert out is body and none_ctx is None
    out, _ = mod(name).pre_forward(body, headers={"x-cheaper-literal": "1"}, sink=sink, env={key: "on"})
    assert out is body and sink.events[-1].action.startswith("skip")
    out, _ = mod(name).pre_forward(body, headers={"x-cheaper-layers-off": name}, sink=sink, env={key: "on"})
    assert out is body


@pytest.mark.parametrize("name", REWRITING)
def test_a_tool_result_and_an_assistant_turn_are_never_read(name):
    texts = handled_texts(name)
    body = _body(texts[0], *texts[1:])
    body["messages"].append({"role": "assistant", "content": [{"type": "text", "text": "\n".join(texts)}]})
    body["messages"].append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": "\n".join(texts)}]})
    out, _ = mod(name).process_body(body)
    assert out["messages"][-1] == body["messages"][-1] and out["messages"][-2] == body["messages"][-2]


@pytest.mark.parametrize("name", REWRITING)
def test_the_output_is_a_pure_function_of_the_ordered_blocks(name):
    texts = handled_texts(name)
    a, _ = run_texts(name, texts)
    mod(name).clear_memo()
    b, _ = run_texts(name, texts)
    assert a == b
