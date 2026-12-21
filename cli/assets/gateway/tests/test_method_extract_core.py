"""Known-answer tests for ``scripts/method_extract_core.py`` (the `method_extract` ceiling measurement).

Every expected number is worked out BY HAND from the formulas, not copied from the script's output:

    tokens(chars)  = ceil(chars / chars_per_token)
    a later member = pointer + tokens(binding_chars)   (binding_chars = sum(len(old)+len(new)+2) + 2, or 0)
    a member pays  only when tokens(its text) - call > 0
    group net      = sum(paying savings) - tag         window net = max(0, sum(paying groups' net > 0) - legend)

    optimistic       3.5 chars/token, pointer 2, tag 2, legend 20
    hoist_constants  4.5 chars/token, pointer 4, tag 5, legend 60

A 450-character text is 100 hoist tokens (450/4.5) and 129 optimistic tokens (ceil(128.57)).
"""

from __future__ import annotations

import os
import sys
import textwrap

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import method_extract_core as core  # noqa: E402

HOIST, OPT = core.HOIST, core.OPTIMISTIC


def one(body: str) -> "core.Method":
    return core.extract_methods("class K:\n" + textwrap.indent(body, "    "))[0][0]


def fake(text: str, slots: tuple = (), path: str = "p.py", cls: str = "C", name: str = "m", bases: tuple = ()):
    norm = {t: ("k", slots) for t in core.TIERS}
    return core.Method(path, cls, bases, name, text, norm, 1, 1)


SRC = ("class A:\n    @property\n    def x(self):\n        return self._x\n\n    async def y(self):\n"
       "        return 1\n\ndef top(self):\n    return 2\n\nclass B:\n    class C:\n        def z(self): pass\n")


def test_methods_spans_decorators_nested_classes_and_non_methods():
    ms, st = core.extract_methods(SRC, "f.py")
    assert [(m.cls, m.name, m.start, m.end) for m in ms] == [("A", "x", 2, 4), ("A", "y", 6, 7), ("C", "z", 14, 14)]
    assert ms[0].text == "@property\ndef x(self):\n    return self._x"
    assert (st["classes"], st["methods"], st["parsed"], st["parse_error"]) == (3, 3, 1, 0)
    assert st["class_names"] == ("A", "B", "C")            # `top` is a function, never a method


def test_a_file_that_does_not_parse_yields_nothing_and_never_raises():
    ms, st = core.extract_methods("def (", "bad.py")
    assert ms == [] and (st["parse_error"], st["parsed"], st["class_names"]) == (1, 0, ())


def test_exact_and_own_name_and_alpha_tiers_on_known_pairs():
    a, b = one("def f(self, x):\n    y = x + 1\n    return y\n"), one("def g(self, p):\n    q = p + 1\n    return q\n")
    assert a.norm["exact"][0] != b.norm["exact"][0]
    assert a.norm["own_name"][0] != b.norm["own_name"][0]            # locals differ too, so a name swap is not enough
    assert a.norm["alpha"][0] == b.norm["alpha"][0]
    assert a.norm["alpha"][1] == ("f", "self", "x", "y") and b.norm["alpha"][1] == ("g", "self", "p", "q")
    assert core.bindings(a, b, "alpha") == [("f", "g"), ("x", "p"), ("y", "q")]       # `self` is unchanged: no pair
    c1, c2 = one("def get_a(self):\n    return self.a\n"), one("def get_b(self):\n    return self.a\n")
    assert c1.norm["exact"][0] != c2.norm["exact"][0]
    assert c1.norm["own_name"][0] == c2.norm["own_name"][0]
    assert core.bindings(c1, c2, "own_name") == [("get_a", "get_b")]


def test_alpha_renaming_is_by_first_appearance_so_a_plus_b_is_not_a_plus_a():
    plus_b = one("def f(self, a, b):\n    return a + b\n")
    plus_a = one("def f(self, a, b):\n    return a + a\n")
    assert plus_b.norm["alpha"][0] != plus_a.norm["alpha"][0]
    assert plus_b.norm["names"][0] != plus_a.norm["names"][0]


def test_alpha_keeps_attribute_names_while_names_abstracts_them():
    ra, rb = one("def f(self):\n    return self.a\n"), one("def f(self):\n    return self.b\n")
    assert ra.norm["alpha"][0] != rb.norm["alpha"][0]               # an attribute is a free name: kept
    assert ra.norm["names"][0] == rb.norm["names"][0]
    assert core.bindings(ra, rb, "names") == [("a", "b")]
    # an attribute that shares a spelling with a parameter is still an attribute: only the parameter is renamed
    pa, pb = one("def f(self, a):\n    return self.a\n"), one("def f(self, b):\n    return self.b\n")
    assert pa.norm["alpha"][0] != pb.norm["alpha"][0]
    assert pa.norm["names"][0] == pb.norm["names"][0]


def test_constants_are_kept_until_the_struct_tier():
    one_, two = one("def f(self):\n    return 1\n"), one("def f(self):\n    return 2\n")
    assert one_.norm["names"][0] != two.norm["names"][0]
    assert one_.norm["struct"][0] == two.norm["struct"][0]
    assert core.bindings(one_, two, "struct") == [("1", "2")]
    t, f = one("def f(self):\n    return True\n"), one("def f(self):\n    return False\n")
    assert t.norm["struct"][0] != f.norm["struct"][0]               # a bool is structure, not a parameter


def test_group_honours_the_three_copy_guardrail_and_sensitivity_at_two():
    pair = [fake("x" * 40), fake("x" * 40)]
    assert core.group(pair, "exact", 3) == []
    assert len(core.group(pair, "exact", 2)) == 1
    assert len(core.group(pair + [fake("x" * 40)], "exact", 3)[0]) == 3


def test_binding_chars_are_old_new_and_two_each_plus_the_brackets():
    assert core.binding_chars([]) == 0
    assert core.binding_chars([("alpha", "beta")]) == 5 + 4 + 2 + 2        # "[alpha>beta,]" is 13 characters
    assert core.binding_chars([("a", "b"), ("cc", "dd")]) == (1 + 1 + 2) + (2 + 2 + 2) + 2
