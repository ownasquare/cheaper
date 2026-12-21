"""Batch 4, family dunders: the 27 per-name extraction layers (repeat_detect.methods_named / methods_other_magic / accessors).

Per layer: the copy after the threshold is shortened and the method's claim "identical to K0.<m> above" is TRUE (oracle: execute the
ORIGINAL program and compare the behaviour of the shortened copy's original with the first copy; execute the rewritten program too),
the first copies are byte-identical, a unique method or only two or three copies is untouched, a class-specific method is left intact
(`skipped.class_specific`), shadow/on/off through pre_forward, and generic-versus-named interaction. Written without a pytest run (the
owner ordered implementation first); a stub runner can call these functions directly."""
from __future__ import annotations

import importlib
import re

import pytest

import code_layer as cl
import layer_catalog as lc
import layer_kit as lk
import repeat_detect as rd

THR = 3
DUNDERS = rd.NAMED_DUNDERS
ACCESSORS = rd.NAMED_ACCESSORS
IDS = tuple(DUNDERS) + ("dunder_extract",) + tuple(ACCESSORS)

# dunder -> (params, body, probe(C) -> value); bodies are long enough that `...  # identical to K0.<m> above` is a gain.
D = {
    "__init__": ("self, x, y", "self.x = x\n        self.y = y\n        self.total = x * 10 + y\n", lambda C: (lambda o: (o.x, o.y, o.total))(C(1, 2))),
    "__del__": ("self", "self.closed = self.x + self.y\n        self.cleared = list(self.items)\n", lambda C: (lambda o: (o.__del__(), o.closed, o.cleared)[1:])(C())),
    "__repr__": ("self", 'return "obj(x=%r, y=%r)" % (self.x, self.y) + str(self.items) + "!"\n', lambda C: repr(C())),
    "__eq__": ("self, other", "return self.x == other.x and self.y == other.y and self.items == other.items\n", lambda C: C() == C()),
    "__hash__": ("self", "return hash((self.x, self.y, self.items)) + len(self.items) * 0 + 1\n", lambda C: hash(C())),
    "__len__": ("self", "return len(self.items) + self.x * 0 + self.y * 0 + len(str(self.x)) * 0\n", lambda C: len(C())),
    "__getitem__": ("self, i", "return self.items[i] + self.x * 0 + self.y * 0 + len(self.items) * 0\n", lambda C: C()[1]),
    "__setitem__": ("self, i, v", "items = list(self.items)\n        items[i] = v\n        self.items = tuple(items)\n", lambda C: (lambda o: (o.__setitem__(0, 9), o.items)[1])(C())),
    "__enter__": ("self", "self.entered = self.x + self.y + len(self.items)\n        return self\n", lambda C: C().__enter__().entered),
    "__call__": ("self, k", "return (self.x + self.y) * k + len(self.items) + sum(self.items) * 0\n", lambda C: C()(2)),
    "__bool__": ("self", "return bool(self.items) and self.x > 0 and self.y > 0 and len(self.items) > 1\n", lambda C: bool(C())),
    "__iter__": ("self", "return iter(sorted(self.items, reverse=True)) if self.x > 0 else iter(())\n", lambda C: list(C())),
    "__setattr__": ("self, k, v", "v = v * 2 if isinstance(v, int) else v\n        object.__setattr__(self, k, v)\n", lambda C: (lambda o: (setattr(o, "q", 4), o.q)[1])(C())),
    "__delattr__": ("self, k", "object.__delattr__(self, k)\n        object.__setattr__(self, 'deleted', k + str(self.x))\n", lambda C: (lambda o: (setattr(o, "z", 1), delattr(o, "z"), o.deleted)[2])(C())),
    "__getattribute__": ("self, k", 'value = object.__getattribute__(self, k)\n        return value if k != "hidden_marker_attr" else None\n', lambda C: C().x),
    "__format__": ("self, spec", 'if spec == "x":\n            return str(self.x)\n        return format(self.y, spec) + "|" + str(self.x)\n', lambda C: format(C(), "d")),
    "__ne__": ("self, other", "return self.x != other.x or self.y != other.y or self.items != other.items\n", lambda C: C() != C()),
    "__lt__": ("self, other", "return (self.x, self.y, self.items) < (other.x, other.y, other.items) or self.x < 0\n", lambda C: C() < C()),
    "__le__": ("self, other", "return (self.x, self.y, self.items) <= (other.x, other.y, other.items) or self.x < 0\n", lambda C: C() <= C()),
    "__ge__": ("self, other", "return (self.x, self.y, self.items) >= (other.x, other.y, other.items) or self.x < 0\n", lambda C: C() >= C()),
    "__gt__": ("self, other", "return (self.x, self.y, self.items) > (other.x, other.y, other.items) or self.x < 0\n", lambda C: C() > C()),
    "__add__": ("self, other", "return self.x + other.x + self.y * 0 + sum(self.items) + sum(other.items)\n", lambda C: C() + C()),
    "__sub__": ("self, other", "return self.x - other.x + self.y * 0 + sum(self.items) - sum(other.items)\n", lambda C: C() - C()),
    "__contains__": ("self, v", "return v in self.items or v == self.x or v == self.y or v is None\n", lambda C: 3 in C()),
    "__mul__": ("self, k", "return self.x * k + self.y * k + sum(self.items) * k + len(self.items)\n", lambda C: C() * 3),
}
ACC = {
    "setter": ("    @property\n    def val(self):\n        return self._val\n    @val.setter\n    def val(self, v):\n"
               "        lo = v * 2 + len(self.items)\n        self._val = lo if lo > 0 else -lo\n",
               lambda C: (lambda o: (setattr(o, "val", 3), o._val)[1])(C())),
    "deleter": ("    @property\n    def val(self):\n        return self._val\n    @val.deleter\n    def val(self):\n"
                "        self.log = list(self.items)\n        self._val = self.x + self.y\n",
                lambda C: (lambda o: (delattr(o, "val"), o.log, o._val)[1:])(C())),
    "getter": ("    _val = 5\n    val = property(lambda self: self._val)\n    @val.getter\n    def val(self):\n"
               "        total = self._val + len(self.items)\n        return total * 2\n", lambda C: C().val),
}
HEAD = "class K%d:\n    x = 3\n    y = 4\n    items = (1, 2, 3)\n"


def spec_of(name):
    """(source of the method(s) with `@@` markers, probe, owned method name) for layer `name`."""
    if name in DUNDERS or name == "dunder_extract":
        d = DUNDERS[name] if name in DUNDERS else "__contains__"
        params, body, probe = D[d]
        return "    def %s(%s):\n        %s" % (d, params, body), probe, d
    src, probe = ACC[ACCESSORS[name]]
    return src, probe, "val"


def cls_src(i, name, kind="same", n=None, d=None):
    src, _, _ = spec_of(name) if d is None else ("    def %s(%s):\n        %s" % (d, D[d][0], D[d][1]), None, d)
    if kind == "unique":
        src += "        _u = %d\n" % i
    elif kind == "specific":
        src += "        _c = K%d\n" % i
    return HEAD % i + src


def blocks(name, n, kind="same", d=None):
    return [cls_src(i, name, kind, d=d) for i in range(n)]


def fence(srcs):
    return "".join("```python\n" + s + "```\n\n" for s in srcs)


def unfence(text):
    return [m.group("code") for m in cl._FENCE.finditer(text) if m.group("lang") == "python"]


def mod(name):
    return importlib.import_module(name)


def run(name, srcs):
    r = mod(name).process_text(fence(srcs))
    return r, (unfence(r.text) if r.changed else list(srcs))


def load(srcs):
    ns = {}
    for s in srcs:
        exec(s, ns)
    return ns


@pytest.mark.parametrize("name", IDS)
def test_the_copy_after_the_threshold_is_shortened_and_its_identity_claim_is_true(name):
    srcs = blocks(name, THR + 2)
    r, out = run(name, srcs)
    assert r.changed and len(out) == len(srcs) and r.edits == 2
    assert out[:THR] == srcs[:THR], "the first copies must stay in full"
    orig, new = load(srcs), load(out)
    _, probe, meth = spec_of(name)
    for i in range(THR, len(srcs)):
        assert out[i] != srcs[i] and len(out[i]) < len(srcs[i])
        m = re.search(r"identical to (K\d+)\.(\S+) above", out[i])
        assert m and m.group(1) == "K0" and m.group(2) == meth
        assert probe(orig["K%d" % i]) == probe(orig["K0"]), "the claim 'identical to K0' must be true by execution"
        assert "K%d" % i in new
    for i in range(THR):
        assert probe(new["K%d" % i]) == probe(orig["K%d" % i])
    assert r.chars_removed == sum(len(s) - len(o) for s, o in zip(srcs, out))


@pytest.mark.parametrize("name", IDS)
@pytest.mark.parametrize("n", (2, THR))
def test_two_or_exactly_three_copies_are_never_shortened(name, n):
    srcs = blocks(name, n)
    r, out = run(name, srcs)
    assert r.changed is False and out == srcs and r.skipped.get("size") is None


@pytest.mark.parametrize("name", IDS)
def test_a_unique_method_is_sent_in_full(name):
    srcs = blocks(name, THR + 3, "unique")
    r, out = run(name, srcs)
    assert r.changed is False and out == srcs and r.blocks == len(srcs)


@pytest.mark.parametrize("name", IDS)
def test_a_method_that_names_its_own_class_is_left_intact_and_counted(name):
    srcs = blocks(name, THR + 3, "specific")
    r, out = run(name, srcs)
    assert r.changed is False and out == srcs
    assert r.skipped.get("class_specific") == THR + 3


@pytest.mark.parametrize("body", (
    'return super().__repr__() + str(self.items) + str(self.x) + str(self.y) + "padding"\n',
    'return str(self.__secret) + str(self.items) + str(self.x) + str(self.y) + "padding"\n',
    'return str(__class__.__name__) + str(self.items) + str(self.x) + str(self.y) + "padding"\n'))
def test_super_class_cell_and_mangled_names_are_class_specific(body):
    srcs = [HEAD % i + "    def __repr__(self):\n        " + body for i in range(THR + 2)]
    r, out = run("repr_extract", srcs)
    assert r.changed is False and out == srcs and r.skipped.get("class_specific") == THR + 2


def test_the_generic_layer_has_no_class_specific_check_and_still_shortens():
    srcs = blocks("repr_extract", THR + 2, "specific")
    r, out = run("magic_extract", srcs)
    assert r.changed and r.skipped.get("class_specific") is None


@pytest.mark.parametrize("name", tuple(DUNDERS))
def test_a_named_dunder_layer_ignores_every_other_method(name):
    srcs = blocks(name, THR + 3, d="__contains__")
    r, out = run(name, srcs)
    assert r.changed is False and out == srcs


def test_dunder_extract_leaves_the_dunders_a_named_layer_owns():
    for d in ("__repr__", "__eq__", "__init__"):
        srcs = blocks("dunder_extract", THR + 3, d=d)
        assert run("dunder_extract", srcs)[0].changed is False
    assert run("setter_extract", blocks("deleter_extract", THR + 3))[0].changed is False
    assert run("deleter_extract", blocks("setter_extract", THR + 3))[0].changed is False


def _mixed(n):
    out = []
    for i in range(n):
        out.append(HEAD % i + "    def __repr__(self):\n        " + D["__repr__"][1] + "    def __contains__(self, v):\n        " + D["__contains__"][1])
    return out


def test_named_layers_and_the_generic_layer_never_extract_the_same_method_twice():
    text = fence(_mixed(THR + 2))
    only_repr = mod("repr_extract").process_text(text)
    assert only_repr.changed and only_repr.edits == 2
    assert "__contains__(self, v):\n        return v in" in only_repr.text and "identical to K0.__repr__ above" in only_repr.text
    both = mod("dunder_extract").process_text(only_repr.text)
    generic = mod("magic_extract").process_text(text)
    assert both.changed and both.text == generic.text, "named layers one after the other equal the generic layer"
    assert mod("magic_extract").process_text(both.text).changed is False, "the generic layer sees the already shortened blocks"
    assert mod("repr_extract").process_text(generic.text).changed is False, "and the named layer sees them after the generic one"


def test_a_setter_is_claimed_once_whichever_of_classprop_and_setter_runs_first():
    text = fence(blocks("setter_extract", THR + 2))
    s = mod("setter_extract").process_text(text)
    assert s.changed and mod("classprop_extract").process_text(s.text).changed is False
    c = mod("classprop_extract").process_text(text)
    assert c.changed and mod("setter_extract").process_text(c.text).changed is False


def _body(system, *user_texts):
    msgs = [{"role": "user", "content": [{"type": "text", "text": t}]} for t in user_texts]
    return {"model": "m", "max_tokens": 8, "system": [{"type": "text", "text": system}], "messages": msgs}


@pytest.mark.parametrize("name", IDS)
def test_shadow_on_off_and_the_literal_header_through_pre_forward(name):
    srcs = blocks(name, THR + 2)
    body, key = _body("system note", "run these\n" + fence(srcs)), "CHEAPER_LAYER_" + name.upper()
    sink = lk.MemorySink()
    out, ctx = mod(name).pre_forward(body, sink=sink, env={key: "shadow"})
    assert out is body and ctx.result.changed and sink.events[-1].action == "shadow"
    assert sink.events[-1].est_tokens_avoided > 0
    out, ctx = mod(name).pre_forward(body, sink=sink, env={key: "on"})
    assert ctx.applied and out is not body and out["system"] is body["system"]
    assert out["messages"][0]["content"][0]["text"] != body["messages"][0]["content"][0]["text"]
    out, none_ctx = mod(name).pre_forward(body, sink=sink, env={})
    assert out is body and none_ctx is None
    out, _ = mod(name).pre_forward(body, headers={"x-cheaper-literal": "1"}, sink=sink, env={key: "on"})
    assert out is body and sink.events[-1].action.startswith("skip")
    out, _ = mod(name).pre_forward(body, headers={"x-cheaper-layers-off": name}, sink=sink, env={key: "on"})
    assert out is body
    plain = _body("s", "```text\n" + srcs[0] + "```\n")
    out, ctx = mod(name).pre_forward(plain, sink=sink, env={key: "on"})
    assert out is plain and not ctx.applied


@pytest.mark.parametrize("name", IDS)
def test_session_level_counting_across_system_and_user_messages(name):
    srcs = blocks(name, THR + 1)
    texts = ["system\n" + fence(srcs[:1]), "a\n" + fence(srcs[1:2]), "b\n" + fence(srcs[2:THR]), "c\n" + fence(srcs[THR:])]
    out, agg = mod(name).process_body(_body(texts[0], *texts[1:]))
    assert agg.changed and agg.edits == 1
    new = [out["system"][0]["text"]] + [m["content"][0]["text"] for m in out["messages"]]
    assert new[:3] == texts[:3] and new[3] != texts[3] and "above" in new[3]


def test_the_twenty_seven_rows_are_registered_with_a_doc_and_the_kill_switch_default_off():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[4]
    assert len(IDS) == 27 and len(set(IDS)) == 27
    for name in IDS:
        row = lc.BY_ID[name]
        assert row["kind"] == "code" and row["group"] == "Code text" and (root / row["doc"]).is_file()
        assert (root / "cli/assets/gateway/app" / (name + ".py")).is_file()
        assert mod(name).pre_forward({"model": "m", "messages": []}, env={}) == ({"model": "m", "messages": []}, None)
