"""Known-answer tests for ``scripts/finally_simplify_core.py`` and ``scripts/finally_simplify_ceiling.py``.

The scripts back a boundary decision (no ``finally_simplify`` layer is built), and that decision rests on
near-ZEROS: no constant ``finally`` was found in this repository or its history. A zero only means something
if the detector can see a positive, so every tier and every skip reason below has a site it MUST find and a
site it MUST NOT. Expected values are computed by hand from the fixture text, with
``est_tokens(n) = int(n / 3.5) + 1``. The stdlib and site-packages figures are machine-specific and are not
asserted here. Fixtures only, plus a throwaway git repository for the history reader.
"""

from __future__ import annotations

import ast
import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import finally_simplify_ceiling as fc  # noqa: E402
import finally_simplify_core as core  # noqa: E402
import layer_kit  # noqa: E402  (path added by conftest)


def src(*lines):
    return "\n".join(lines) + "\n"


def only(text):
    got = core.find_sites(text)
    assert got is not None, text
    tries, sites = got
    assert tries >= 1 and len(sites) == 1, sites
    return sites[0]


A = src("def f():", "    try:", "        work()", "    except OSError:", "        log()", "    finally:", "        pass")
B = src("def f():", "    try:", "        a()", "        b()", "    finally:", "        pass")
BIG = src("def f():", "    try:", *[f"        call_a{i}()" for i in range(1, 10)], "    finally:", "        pass")
OTHER = src("def f():", "    try:", "        a()", "    finally:", "        close()")
FLOW = src("def f():", "    try:", "        a()", "    finally:", "        return 0")
CONST = src("class C:", "    def close(self):", "        try:", "            self._fp.close()", "        finally:",
            "            self._fp = None")
INLINE = "try: a()\nfinally: pass\n"
IRREGULAR = src("def f():", "    try:", "        call(", "  1)", "    finally:", "        pass")
MULTILINE = src("def f():", "    try:", '        x = """a', '        b"""', "    finally:", "        pass")


def test_the_size_gate_and_guards_are_the_layers_own():
    assert core.est_tokens is layer_kit.est_tokens
    assert core.FLOOR_TOKENS == 50  # spec section 6.3
    assert core.ee.__name__ == "except_extract" and core.ee.MAX_SOURCE_CHARS > 0
    assert (layer_kit.est_tokens(171), layer_kit.est_tokens(172)) == (49, 50)  # the 50-token floor starts at 172 chars


@pytest.mark.parametrize("body,want", [
    ("pass", "noop"), ("...", "noop"), ('"cleanup done"', "noop"), ("0", "noop"), ("pass\n...", "noop"),
    ("x = None", "const_assign"), ("self._fp = None", "const_assign"), ("pass\nx = 1", "const_assign"),
    ("return", "flow"), ("return 0", "flow"), ("raise", "flow"), ("if x:\n    return 1", "flow"),
    ("cleanup()", "other"), ("pass\ncleanup()", "other"), ("with a:\n    pass", "other"),
    ("def g():\n    return 1", "other"),  # a return inside a nested def does not leave the finally
])
def test_each_finally_body_lands_in_its_tier(body, want):
    indented = "".join("    " + line + "\n" for line in body.split("\n"))
    node = ast.parse("try:\n    pass\nfinally:\n" + indented).body[0]
    assert core.classify_final(node.finalbody) == want


def test_a_try_with_a_handler_loses_only_its_finally_clause():
    s = only(A)
    assert (s.line, s.last, s.tier, s.handlers, s.form, s.skip) == (2, 7, "noop", True, "drop_clause", None)
    assert s.new == "    try:\n        work()\n    except OSError:\n        log()"
    # old: 8+14+19+13+12+12 chars + 5 newlines = 83 -> 24 tokens; new: 54 + 3 = 57 -> 17; the clause: 25 -> 8
    assert (s.stmt_tokens, s.clause_tokens, s.saved) == (24, 8, 7)


def test_a_try_without_a_handler_is_replaced_by_its_dedented_body():
    s = only(B)
    assert (s.line, s.last, s.handlers, s.form, s.skip) == (2, 6, False, "unwrap", None)
    assert s.new == "    a()\n    b()"
    # old: 8+11+11+12+12 + 4 newlines = 58 -> 17 tokens; new: 7+7+1 = 15 -> 5; the clause: 25 -> 8
    assert (s.stmt_tokens, s.clause_tokens, s.saved) == (17, 8, 12)


def test_a_block_over_the_floor_reaches_it_only_as_a_whole_try():
    s = only(BIG)
    # old: 8 + 9*17 + 12 + 12 + 11 newlines = 196 -> 57 tokens; new: 9*13 + 8 = 125 -> 36; the clause stays 25 -> 8
    assert (s.stmt_tokens, s.clause_tokens, s.saved) == (57, 8, 21)
    assert s.stmt_tokens >= core.FLOOR_TOKENS > s.clause_tokens


def test_constant_assignments_are_not_eligible_and_neither_is_a_returning_finally():
    c, f = only(CONST), only(FLOW)
    assert (c.tier, c.form, c.skip, c.saved) == ("const_assign", None, None, 0)
    assert (f.tier, f.form, f.skip, f.saved) == ("flow", None, None, 0)
    o = only(OTHER)
    assert (o.tier, o.form, o.saved) == ("other", None, 0)


def test_every_skip_reason_has_a_site_that_triggers_it_and_none_is_rewritten():
    inline, irr, ml = only(INLINE), only(IRREGULAR), only(MULTILINE)
    assert (inline.tier, inline.form, inline.skip, inline.saved) == ("noop", None, "inline_body", 0)
    assert (irr.tier, irr.form, irr.skip, irr.saved) == ("noop", None, "irregular_indent", 0)
    assert (ml.tier, ml.form, ml.skip, ml.saved) == ("noop", None, "multiline_string", 0)
    assert (inline.stmt_tokens, irr.stmt_tokens) == (7, 16)  # 22 chars -> 7; 53 chars -> 16
    assert core.chosen([inline, irr, ml]) == []


def test_a_handler_form_is_not_blocked_by_a_multiline_string_because_nothing_is_dedented():
    text = src("def f():", "    try:", '        x = """a', 'b"""', "    except E:", "        pass", "    finally:", "        pass")
    s = only(text)
    assert (s.form, s.skip) == ("drop_clause", None)
    assert s.new == '    try:\n        x = """a\nb"""\n    except E:\n        pass'
