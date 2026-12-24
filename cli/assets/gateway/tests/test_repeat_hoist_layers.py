"""The fourteen repeated-definition layers (repeat_hoist engine + repeat_detect detectors).

Each layer: a pattern repeated three times (class_hoist: four) is sent in full; the next copy is shortened to `...` plus a
comment naming the first occurrence; a unique pattern is sent in full; the first copies are byte-identical; the output is a
pure function of the ORDERED python blocks of the request (system text and user text) and so earlier bytes never change
between turns. assert_extract is MEASURE-ONLY. Written without a pytest run (the owner ordered implementation first); a
stub runner calls these functions directly."""
from __future__ import annotations

import ast
import importlib

import pytest

import code_layer as cl
import layer_kit as lk

IDS = ("inst_extract", "magic_extract", "static_extract", "staticmethod_extract", "classmethod_extract",
       "method_extract", "classprop_extract", "classstatic_extract", "decorator_extract", "class_hoist",
       "valid_extract", "assert_extract", "log_extract", "lambda_to_def")
REWRITING = tuple(i for i in IDS if i not in ("assert_extract", "lambda_to_def"))
THRESHOLD = {i: (4 if i == "class_hoist" else 3) for i in IDS}
LONG = "the computed value must match the expected value for the tenant and the run"

# id -> (same pattern, unique pattern); `@@` is the copy number. In SAME only the class name varies.
T = {
    "inst_extract": ("class A@@:\n    def area(self):\n        side = self.side * self.scale\n        return side * side * 2 + Base.offset\n",
                     "class A@@:\n    def area(self):\n        side = self.side * self.scale + @@\n        return side * side * 2 + Base.offset\n"),
    "magic_extract": ("class P@@:\n    def __repr__(self):\n        return type(self).__name__ + repr(self.x) + repr(self.y) + Base.suffix\n",
                      "class P@@:\n    def __repr__(self):\n        return type(self).__name__ + repr(self.x) + repr(self.y) + repr(@@)\n"),
    "static_extract": ('def slugify(text, sep="-"):\n    words = [w for w in text.lower().split() if w.isalnum()]\n    return sep.join(words)\n',
                       'def slugify(text, sep="-"):\n    words = [w for w in text.lower().split() if w.isalnum()]\n    return sep.join(words) + "@@"\n'),
    "staticmethod_extract": ('class S@@:\n    @staticmethod\n    def parse(raw):\n        parts = raw.strip().split(",")\n        return [p.strip() for p in parts if p.strip()]\n',
                             'class S@@:\n    @staticmethod\n    def parse(raw):\n        parts = raw.strip().split(",@@")\n        return [p.strip() for p in parts if p.strip()]\n'),
    "classmethod_extract": ("class K@@:\n    @classmethod\n    def create(cls, **kw):\n        obj = cls()\n        obj.__dict__.update(kw)\n        return obj\n",
                            "class K@@:\n    @classmethod\n    def create(cls, **kw):\n        obj = cls()\n        obj.__dict__.update(kw)\n        return obj, @@\n"),
    "method_extract": ("class M@@(type):\n    def build(cls, *args):\n        inst = cls.__new__(cls)\n        inst.args = tuple(args)\n        return inst\n",
                       "class M@@(type):\n    def build(cls, *args):\n        inst = cls.__new__(cls)\n        inst.args = tuple(args) + (@@,)\n        return inst\n"),
    "classprop_extract": ('class R@@:\n    @property\n    def label(self):\n        text = str(self._label).strip()\n        return text.title() if text else "unnamed"\n',
                          'class R@@:\n    @property\n    def label(self):\n        text = str(self._label).strip()\n        return text.title() if text else "unnamed@@"\n'),
    "classstatic_extract": ('from typing import ClassVar\n\n\nclass V@@:\n    CODES: ClassVar[dict] = {"alpha": 1, "beta": 2, "gamma": 3, "delta": 4, "epsilon": 5}\n',
                            'from typing import ClassVar\n\n\nclass V@@:\n    CODES: ClassVar[dict] = {"alpha": 1, "beta": 2, "gamma": 3, "delta": 4, "epsilon": @@}\n'),
    "decorator_extract": ('@retry(times=3, delay=2.5, backoff="exponential", jitter=0.25, exceptions=(IOError, TimeoutError))\ndef fetch@@():\n    return 1\n',
                          '@retry(times=3, delay=2.5, backoff="exponential", jitter=0.25, exceptions=(IOError, TimeoutError, @@))\ndef fetch@@():\n    return 1\n'),
    "class_hoist": ('class H@@:\n    TABLE = {"alpha": 1, "beta": 2, "gamma": 3, "delta": 4, "epsilon": 5, "zeta": 6}\n',
                    'class H@@:\n    TABLE = {"alpha": 1, "beta": 2, "gamma": 3, "delta": 4, "epsilon": 5, "zeta": @@}\n'),
    "valid_extract": ('def check@@(x):\n    if not isinstance(x, int):\n        raise TypeError("%s")\n    return x\n' % LONG,
                      'def check@@(x):\n    if not isinstance(x, int):\n        raise TypeError("%s @@")\n    return x\n' % LONG),
    "assert_extract": ('def t@@():\n    assert compute() == expected, "%s"\n' % LONG,
                       'def t@@():\n    assert compute() == expected, "%s @@"\n' % LONG),
    "log_extract": ('def work@@(job):\n    logger.info("starting the nightly reconciliation job for the tenant %s with retries", job)\n    return job\n',
                    'def work@@(job):\n    logger.info("starting the nightly reconciliation job for the tenant %s with retries @@", job)\n    return job\n'),
}
LAM = "    h@@ = lambda value, scale=2: (value * scale + 1) / (scale + 2.5)\n"
LAM_U = "    h@@ = lambda value, scale=2: (value * scale + @@) / (scale + 2.5)\n"


def mod(name):
    return importlib.import_module(name)


def blocks(name, n, same=True):
    if name == "lambda_to_def":
        t = LAM if same else LAM_U
        return ["def f(v):\n" + "".join(t.replace("@@", str(i)) for i in range(n)) + "    return v\n"]
    return [T[name][0 if same else 1].replace("@@", str(i)) for i in range(n)]


def fence(srcs):
    return "".join("```python\n" + s + "```\n\n" for s in srcs)


def unfence(text):
    return [m.group("code") for m in cl._FENCE.finditer(text) if m.group("lang") == "python"]


def run(name, srcs):
    r = mod(name).process_text(fence(srcs))
    return r, (unfence(r.text) if r.changed else list(srcs))


@pytest.mark.parametrize("name", REWRITING)
def test_the_copy_after_the_threshold_is_shortened_and_the_first_copies_are_byte_identical(name):
    thr = THRESHOLD[name]
    srcs = blocks(name, thr + 2)
    r, out = run(name, srcs)
    assert r.changed and len(out) == len(srcs)
    assert out[:thr] == srcs[:thr], "the first copies must stay in full"
    for o, s in zip(out[thr:], srcs[thr:]):
        assert o != s and len(o) < len(s) and "above" in o
        ast.parse(o)
    assert r.edits == 2 and r.chars_removed == sum(len(s) - len(o) for s, o in zip(srcs, out))


@pytest.mark.parametrize("name", REWRITING + ("lambda_to_def",))
def test_exactly_the_threshold_number_of_copies_is_never_shortened(name):
    srcs = blocks(name, THRESHOLD[name])
    r, out = run(name, srcs)
    assert r.changed is False and out == srcs and r.skipped.get("size") is None


@pytest.mark.parametrize("name", IDS)
def test_a_unique_pattern_is_sent_in_full(name):
    srcs = blocks(name, THRESHOLD[name] + 3, same=False)
    r, out = run(name, srcs)
    assert r.changed is False and out == srcs and r.blocks == len(srcs)


@pytest.mark.parametrize("name", IDS)
def test_output_is_a_pure_function_and_earlier_blocks_never_change_between_turns(name):
    thr = THRESHOLD[name]
    many = blocks(name, thr + 3)
    a = mod(name).process_text(fence(many))
    mod(name).clear_memo()
    b = mod(name).process_text(fence(many))
    assert a.text == b.text and a.edits == b.edits
    if name == "lambda_to_def":
        return
    short = blocks(name, thr + 1)
    _, out_short = run(name, short)
    _, out_many = run(name, many)
    assert out_many[:thr + 1] == out_short, "adding later blocks must not change earlier output"


def test_assert_extract_is_measure_only_and_reports_the_repeats():
    srcs = blocks("assert_extract", 5)
    r, out = run("assert_extract", srcs)
    assert r.changed is False and out == srcs and r.edits == 0
    assert r.skipped.get("measured_repeat") == 2
    assert r.chars_removed == 0 and r.est_tokens == 0


def test_lambda_to_def_reuses_the_first_name_from_the_fourth_copy_on():
    src = blocks("lambda_to_def", 6)[0]
    r = mod("lambda_to_def").transform_source(src)
    assert r.changed and r.edits == 3
    lines = r.text.splitlines()
    assert lines[1:4] == src.splitlines()[1:4]
    assert lines[4] == "    h3 = h0  # same lambda as h0 above" and lines[6] == "    h5 = h0  # same lambda as h0 above"
    ns_a, ns_b = {}, {}
    exec(src, ns_a)
    exec(r.text, ns_b)
    for v in (0, 1, 7.5):
        assert ns_a["f"](v) == ns_b["f"](v)


def test_lambda_to_def_is_conservative():
    base = "def f(v):\n" + "".join("    h%d = lambda value, scale=2: (value * scale + 1) / (scale + 2.5)\n" % i for i in range(5))
    rebind = base + "    h0 = 3\n    return v\n"                     # the anchor name is bound twice
    assert mod("lambda_to_def").transform_source(rebind).changed is False
    dflt = "def f(v, k):\n" + "".join("    h%d = lambda value, scale=k: (value * scale + 1) / (scale + 2.5)\n" % i for i in range(5))
    assert mod("lambda_to_def").transform_source(dflt + "    return v\n").changed is False   # a non-constant default
    lam = "lambda value, scale=2: (value * scale + 1) / (scale + 2.5)"
    split = "def f(v):\n    h0 = %s\n    h0 = %s\n" % (lam, lam) + "".join("    h%d = %s\n" % (i, lam) for i in range(1, 6)) + "    return v\n"
    assert mod("lambda_to_def").transform_source(split).changed is False  # the anchor name h0 is bound twice


def _body(system, *user_texts):
    msgs = [{"role": "user", "content": [{"type": "text", "text": t}]} for t in user_texts]
    return {"model": "m", "max_tokens": 8, "system": [{"type": "text", "text": system}], "messages": msgs}


def _texts_of(body):
    return [body["system"][0]["text"]] + [m["content"][0]["text"] for m in body["messages"]]


@pytest.mark.parametrize("name", REWRITING + ("lambda_to_def",))
def test_shadow_on_off_and_the_literal_header_through_pre_forward(name):
    srcs = blocks(name, THRESHOLD[name] + 2)
    body, key = _body("system note", "run these\n" + fence(srcs)), "CHEAPER_LAYER_" + name.upper()
    sink = lk.MemorySink()
    out, ctx = mod(name).pre_forward(body, sink=sink, env={key: "shadow"})
    assert out is body and ctx.result.changed and sink.events[-1].action == "shadow"
    assert sink.events[-1].est_tokens_avoided > 0
    out, ctx = mod(name).pre_forward(body, sink=sink, env={key: "on"})
    assert ctx.applied and out is not body and out["messages"][0]["content"][0]["text"] != body["messages"][0]["content"][0]["text"]
    assert out["system"] is body["system"], "an untouched field is shared, not copied"
    out, none_ctx = mod(name).pre_forward(body, sink=sink, env={})
    assert out is body and none_ctx is None
    out, _ = mod(name).pre_forward(body, headers={"x-cheaper-literal": "1"}, sink=sink, env={key: "on"})
    assert out is body and sink.events[-1].action.startswith("skip")
    out, _ = mod(name).pre_forward(body, headers={"x-cheaper-layers-off": name}, sink=sink, env={key: "on"})
    assert out is body
    plain = _body("s", "```text\n" + srcs[0] + "```\n")
    out, ctx = mod(name).pre_forward(plain, sink=sink, env={key: "on"})
    assert out is plain and not ctx.applied


def test_assert_extract_through_pre_forward_records_a_skip_and_changes_nothing():
    body = _body("s", fence(blocks("assert_extract", 6)))
    sink = lk.MemorySink()
    out, ctx = mod("assert_extract").pre_forward(body, sink=sink, env={"CHEAPER_LAYER_ASSERT_EXTRACT": "on"})
    assert out is body and not ctx.applied and sink.events[-1].action.startswith("skip")
    assert sink.events[-1].detail["skipped"]["measured_repeat"] == 3


@pytest.mark.parametrize("name", REWRITING)
def test_counting_is_session_level_across_the_system_text_and_user_messages(name):
    thr = THRESHOLD[name]
    srcs = blocks(name, thr + 1)
    texts = ["system\n" + fence(srcs[:1]), "a\n" + fence(srcs[1:2]), "b\n" + fence(srcs[2:thr]), "c\n" + fence(srcs[thr:])]
    body = _body(texts[0], *texts[1:])
    out, agg = mod(name).process_body(body)
    assert agg.changed and agg.edits == 1
    new = _texts_of(out)
    assert new[:3] == texts[:3], "everything before the threshold copy is byte-identical"
    assert new[3] != texts[3] and "above" in new[3]


def test_a_tool_result_and_an_assistant_turn_are_never_read_or_counted():
    srcs = blocks("inst_extract", 5)
    ghost = fence(srcs[:3])
    body = {"model": "m", "max_tokens": 8, "messages": [
        {"role": "assistant", "content": [{"type": "text", "text": ghost}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": ghost}]},
        {"role": "user", "content": [{"type": "text", "text": fence(srcs[3:])}]}]}
    out, agg = mod("inst_extract").process_body(body)
    assert out is body and not agg.changed, "copies in an assistant turn or a tool_result do not count"


def test_a_pattern_only_in_the_cache_prefix_is_never_changed_by_a_later_turn():
    name, thr = "static_extract", 3
    srcs = blocks(name, thr + 2)
    turn1 = _body("s", fence(srcs[:thr + 1]))
    turn2 = _body("s", fence(srcs[:thr + 1]), "next question\n" + fence(srcs[thr + 1:]))
    o1, _ = mod(name).process_body(turn1)
    o2, _ = mod(name).process_body(turn2)
    assert _texts_of(o2)[:2] == _texts_of(o1)[:2]


ROUTE = ("class Q@@:\n    def inst_m(self):\n        a = self.alpha + self.beta + self.gamma\n        return a * a * a + Base.k\n"
         "    def __repr__(self):\n        return type(self).__name__ + repr(self.alpha) + repr(self.beta) + Base.suffix\n"
         "    @staticmethod\n    def st_m(raw):\n        return [p.strip() for p in raw.strip().split(',') if p.strip()]\n"
         "    @classmethod\n    def cm(cls, **kw):\n        obj = cls()\n        obj.__dict__.update(kw)\n        return obj\n"
         "    @property\n    def pr(self):\n        text = str(self._label).strip()\n        return text.title() if text else 'unnamed'\n"
         "    def nw(cls, *args):\n        inst = cls.__new__(cls)\n        inst.args = tuple(args)\n        return inst\n")
EXPECT = {"inst_extract": {"inst_m"}, "magic_extract": {"__repr__"}, "staticmethod_extract": {"st_m"},
          "classmethod_extract": {"cm"}, "classprop_extract": {"pr"}, "method_extract": {"nw"}}


@pytest.mark.parametrize("name", list(EXPECT))
def test_each_method_layer_claims_only_its_own_kind(name):
    src = "".join(ROUTE.replace("@@", str(i)) for i in range(6))
    r = mod(name).transform_source(src)
    assert r.changed and "above" in r.text
    touched = {ln.split("# identical to")[1].split()[0].split(".")[1] for ln in r.text.splitlines() if "# identical to" in ln}
    assert touched == EXPECT[name], (name, touched)


def test_a_statement_sharing_its_line_with_code_is_never_given_a_trailing_comment():
    long_msg = "starting the nightly reconciliation job for the tenant with retries and a long message"
    src = "".join('def work%d(job):\n    logger.info("%s", job); done = 1\n    return job\n' % (i, long_msg) for i in range(6))
    r = mod("log_extract").transform_source(src)
    assert r.changed is False and r.skipped.get("eol") == 3


def test_a_short_pattern_that_would_not_get_shorter_is_left_alone():
    src = "".join("class A%d:\n    def f(self):\n        return 1 + 2\n" % i for i in range(6))
    r = mod("inst_extract").transform_source(src)
    assert r.changed is False and r.skipped.get("no_gain") == 3


def test_a_stub_body_and_an_unparseable_block_are_never_counted_or_rewritten():
    src = "".join("class A%d:\n    def f(self):\n        pass\n" % i for i in range(6))
    assert mod("inst_extract").transform_source(src).changed is False
    r = mod("inst_extract").process_text("```python\ndef broken(:\n```\n")
    assert r.changed is False and r.skipped.get("parse") == 1


def test_every_layer_is_registered_once_in_the_catalog_and_the_registries():
    import features
    import layer_catalog as lc
    ids = [r["id"] for r in lc.ROWS]
    for n in IDS:
        assert ids.count(n) == 1, n
        assert lc.BY_ID[n]["kind"] == "code" and lc.BY_ID[n]["group"] == "Code text"
        assert tuple(lk.LAYERS).count(n) == 1 and sum(1 for f in features.FEATURES if f.id == n) == 1
        assert lc.BY_ID[n]["doc"] == "docs/infra-savings/2026-12-21-%s.md" % n.replace("_", "-")
    assert "MEASURE ONLY" in lc.BY_ID["assert_extract"]["summary"] and len(IDS) == 14
