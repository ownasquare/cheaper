"""class_hoist's own guards. The shared behaviour (threshold, purity, prefix stability, headers, session counting) is
in test_repeat_hoist_layers.py. A later copy is replaced by "same value as <label> above", so these tests pin the cases
where that sentence would be false, would delete a comment, or would name the wrong class."""
from __future__ import annotations

import ast

import pytest

import class_hoist as ch
import layer_kit as lk

TABLE = '{"alpha": 1, "beta": 2, "gamma": 3, "delta": 4, "epsilon": 5, "zeta": 6}'


def src(body: str, n: int = 6) -> str:
    return "".join(("class H@@:\n" + body).replace("@@", str(i)) for i in range(n))


def test_the_fifth_copy_is_the_first_one_replaced_and_a_unique_attribute_stays():
    four = src("    TABLE = %s\n" % TABLE, 4)
    assert ch.transform_source(four).text == four
    six = src("    TABLE = %s\n    ONLY = {\"row\": @@, \"note\": \"a value that is different in every class\"}\n" % TABLE)
    r = ch.transform_source(six)
    assert r.edits == 2 and r.text.count("...  # same value as H0.TABLE above") == 2
    assert r.text.count("a value that is different in every class") == 6
    ast.parse(r.text)


@pytest.mark.parametrize("body", [
    "    base = @@\n    total = [base, base + 1, base + 2, base + 3, base + 4, base + 5]\n",
    "    def base(self):\n        return @@\n    total = property(base, None, None, \"the total for this class\")\n",
    "    make = lambda self: H@@(\"the default name\", retries=3, timeout=30)\n",
    "    key = lambda self: self.__secret_value_for_this_class + self.offset\n",
    "    cls_of = lambda self: __class__.__qualname__.lower() + \"_table_name_suffix\"\n",
])
def test_a_value_that_means_something_else_in_another_class_is_left_in_full(body):
    s = src(body)
    r = ch.transform_source(s)
    assert r.changed is False and r.text == s
    assert r.skipped.get("class_local", 0) >= 6, "seen and refused, not merely missed"


def test_a_value_holding_a_comment_is_left_in_full():
    s = src('    TABLE = {\n        "alpha": 1,  # retries for copy @@\n        "beta": 2, "gamma": 3,\n    }\n')
    r = ch.transform_source(s)
    assert r.changed is False and r.text == s and r.skipped.get("comment") == 6


def test_a_hash_inside_a_string_is_not_a_comment():
    s = src('    COLOURS = {"accent": "#e5008e", "text": "#ffffff", "muted": "#888888"}\n')
    assert ch.transform_source(s).edits == 2


def test_a_nested_class_is_named_by_its_full_path():
    s = "".join('class M%d:\n    class Meta:\n        ordering = ["-created_at", "name", "identifier", "-updated_at", "priority"]\n' % i
                for i in range(6))
    r = ch.transform_source(s)
    assert r.edits == 2 and r.text.count("# same value as M0.Meta.ordering above") == 2


def test_the_disable_all_switch_wins_and_the_event_counts_tokens_with_a_basis():
    body = {"model": "m", "max_tokens": 8, "messages": [{"role": "user", "content": [
        {"type": "text", "text": "```python\n" + src("    TABLE = %s\n" % TABLE) + "```\n"}]}]}
    sink, on = lk.MemorySink(), {"CHEAPER_LAYER_CLASS_HOIST": "on"}
    out, ctx = ch.pre_forward(body, sink=sink, env={**on, "CHEAPER_LAYERS_DISABLE": "1"})
    assert out is body and ctx is None and not sink.events
    out, ctx = ch.pre_forward(body, sink=sink, env=on)
    ev = sink.events[-1]
    assert ctx.applied and out is not body and ev.layer == "class_hoist"
    assert ev.est_tokens_avoided > 0 and ev.est_basis
