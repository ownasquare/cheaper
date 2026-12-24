"""repeat_detect: a later copy may only say "identical to" / "same value as" when that is true from its own class."""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import repeat_detect as rd  # noqa: E402
import repeat_hoist as rh  # noqa: E402


def _rewrite(src, detect, threshold=3):
    out, edits, _ = rh.rewrite_blocks([src], detect, threshold=threshold)
    return out[0], edits


def _classes(n, body):
    return "".join("class C%d:\n%s" % (i, body.format(i=i)) for i in range(n))


@pytest.mark.parametrize("want,head", [
    ("instance", "    def make(self):\n"),
    ("classmethod", "    @classmethod\n    def make(cls):\n"),
    ("staticmethod", "    @staticmethod\n    def make():\n"),
    ("property", "    @property\n    def make(self):\n"),
])
def test_a_method_naming_its_own_class_is_never_called_identical_to_another(want, head):
    src = _classes(6, head + "        return C{i}(alpha_value_one, beta_value_two)\n")
    assert _rewrite(src, rd.methods(want)) == (None, 0)


def test_a_method_naming_one_same_class_everywhere_still_collapses():
    src = _classes(6, "    def make(self):\n        return Shared(alpha_value_one, beta_value_two)\n")
    new, edits = _rewrite(src, rd.methods("instance"))
    assert edits == 3 and "identical to C0.make above" in new


@pytest.mark.parametrize("static,attr", [(False, "default"), (True, "__slots__")])
def test_a_value_naming_its_own_class_is_never_called_the_same_value(static, attr):
    src = _classes(6, "    %s = C{i}.build_default_value('alpha_value', 'beta')\n" % attr)
    assert _rewrite(src, rd.class_attrs(static)) == (None, 0)


@pytest.mark.parametrize("static,attr", [(False, "default"), (True, "__slots__")])
def test_a_value_reading_a_name_of_its_own_class_body_is_left_in_full(static, attr):
    src = _classes(6, "    base = {i}\n    %s = build_default_value(base, 'alpha_value', 'beta')\n" % attr)
    new, edits = _rewrite(src, rd.class_attrs(static))
    assert edits == 0 and new is None


@pytest.mark.parametrize("static,attr", [(False, "default"), (True, "__slots__")])
def test_a_value_reading_only_outside_names_still_collapses(static, attr):
    src = _classes(6, "    %s = build_default_value(MODULE_BASE, 'alpha_value', 'beta')\n" % attr)
    new, edits = _rewrite(src, rd.class_attrs(static))
    assert edits == 3 and "same value as C0.%s above" % attr in new


def test_inst_extract_has_its_own_detector_and_obeys_the_same_rule():
    import inst_extract
    src = _classes(6, "    def make(self):\n        return C{i}(alpha_value_one, beta_value_two)\n")
    inst_extract.clear_memo()
    assert inst_extract.transform_source(src).changed is False
