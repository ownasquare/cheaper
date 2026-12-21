"""Known-answer tests for ``scripts/fmt_simplify_ceiling.py``.

The script backs a boundary decision (no ``fmt_simplify`` layer is built), and that decision rests on
ZEROS: no literal-only ``.format``, ``%`` or f-string site was found. A zero only means something if the
detector can see a positive, so every shape below has a site it MUST find and a site it MUST NOT.
Expected values are computed by hand from the fixture text, with ``est_tokens(n) = int(n / 3.5) + 1``.
Fixtures only: the stdlib and site-packages figures are machine-specific and are not asserted here.
"""

from __future__ import annotations

import ast
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import fmt_simplify_ceiling as fc  # noqa: E402
import layer_kit  # noqa: E402  (path added by conftest)


def one(src):
    sites = fc.analyze_source(src)
    assert sites is not None and len(sites) == 1, sites
    return sites[0]


def test_the_size_gate_is_the_layers_own():
    assert fc.est_tokens is layer_kit.est_tokens


# format_call ---------------------------------------------------------------------------------------

def test_a_literal_format_call_is_folded_and_gated():
    s = one('"{}-{}".format("a", 1)')
    assert (s["shape"], s["literal"], s["new"]) == ("format_call", True, "'a-1'")
    # old is 22 chars -> est 7, new is 5 chars -> est 2
    assert fc.gated(s) == 5


def test_a_negative_literal_is_still_literal():
    s = one('"{}".format(-1)')
    assert s["literal"] and s["new"] == "'-1'"


def test_a_format_call_with_a_variable_is_not_folded_but_its_literal_argument_is_counted():
    s = one('"{}-{}".format(a, 1)')
    assert (s["literal"], s["new"], fc.gated(s)) == (False, None, 0)
    # inline the second argument: its text "1" and ", " (3) plus the "{}" (2) minus the shown "1" (1)
    assert s["partial_chars"] == 4


def test_a_format_call_that_cannot_be_evaluated_is_never_folded():
    for src in ('"{0.real}".format(1)', '"{}".format(*a)', '"{} {}".format("a")', '"{}".format(**k)'):
        s = one(src)
        assert (s["literal"], s["new"], fc.gated(s)) == (False, None, 0), src


# percent -------------------------------------------------------------------------------------------

def test_a_literal_percent_site_is_folded_and_gated():
    s = one('"%s-%d" % ("a", 1)')
    assert (s["shape"], s["literal"], s["new"]) == ("percent", True, "'a-1'")
    # old 18 chars -> est 6, new 5 chars -> est 2
    assert fc.gated(s) == 4


def test_a_percent_site_with_a_variable_is_partial_only():
    s = one('"%s-%d" % (a, 1)')
    assert (s["literal"], fc.gated(s), s["partial_chars"]) == (False, 0, 3)
    d = one('"%(a)s" % {"a": 1, "b": x}')
    # the key text 'a' (3), the value text 1 (1) and ": " plus ", " (4)
    assert (d["literal"], d["partial_chars"]) == (False, 8)


def test_a_percent_site_that_raises_is_never_folded():
    s = one('"%d" % "x"')
    assert (s["literal"], s["new"]) == (False, None)


# fstring -------------------------------------------------------------------------------------------

def test_a_literal_fstring_is_folded_with_its_conversion_and_spec():
    s = one("""f"{1}{'x'}" """.strip())
    assert (s["shape"], s["literal"], s["new"]) == ("fstring", True, "'1x'")
    # old 11 chars -> est 4, new 4 chars -> est 2
    assert fc.gated(s) == 2
    r = one("""f"{'a'!r:>5}" """.strip())
    assert r["new"] == repr("  'a'")


def test_a_mixed_fstring_counts_its_literal_placeholder_and_a_variable_one_counts_nothing():
    m = one('f"{1}{x}"')
    assert (m["literal"], fc.gated(m), m["partial_chars"]) == (False, 0, 2)  # "{1}" (3) minus "1" (1)
    v = one('f"{x}"')
    assert (v["literal"], v["partial_chars"]) == (False, 0)


def test_an_fstring_without_a_placeholder_does_not_pass_the_gate():
    s = one('f"abc"')
    assert (s["shape"], s["literal"], s["new"]) == ("fstring_noph", True, "'abc'")
    assert fc.gated(s) == 0  # 6 chars and 5 chars both estimate to 2 tokens


# concat_add and concat_mul -------------------------------------------------------------------------

def test_a_plus_between_literals_is_folded_and_a_repeat_that_grows_is_not():
    a = one('"a" + "b"')
    assert (a["shape"], a["new"]) == ("concat_add", "'ab'")
    assert fc.gated(a) == 1  # old 9 chars -> est 3, new 4 chars -> est 2
    m = one('"ab" * 50')
    assert (m["shape"], m["literal"], len(m["new"])) == ("concat_mul", True, 102)
    assert fc.gated(m) == 0  # the fold grows the text, so it never counts as a saving


def test_a_repeat_too_large_to_evaluate_is_skipped_not_built():
    assert fc.analyze_source('x = "x" * 1000000000000') == []


def test_a_plus_with_a_variable_is_not_a_site():
    assert fc.analyze_source('x = "a" + b') == []


# implicit ------------------------------------------------------------------------------------------

def test_adjacent_literals_join_and_the_join_count_is_reported():
    s = one('x = ("abcdefgh"\n     "ijklmnop")'.split("= ", 1)[1])
    assert (s["shape"], s["joins"], s["new"]) == ("implicit", 1, '"abcdefghijklmnop"')
    # old is 10 + 1 + 5 + 10 = 26 chars -> est 8, new is 18 chars -> est 6
    assert fc.gated(s) == 2


def test_a_raw_pattern_stays_raw_when_joined():
    s = one(r'(r"\bfoo\b" r"\bbar\b")')
    assert s["new"] == r'r"\bfoo\b\bbar\b"'
    assert ast.literal_eval(s["new"]) == ast.literal_eval(r'r"\bfoo\b" r"\bbar\b"')


def test_an_octal_escape_that_would_swallow_the_next_digit_falls_back_to_repr():
    s = one('("\\0" "1")')
    value = "\x001"
    assert s["new"] == repr(value) and ast.literal_eval(s["new"]) == value


def test_a_single_literal_a_comment_and_bytes_are_not_implicit_sites():
    assert fc.analyze_source('x = "abc"') == []
    assert fc.analyze_source('x = ("a"  # why\n     "b")') == []
    assert fc.analyze_source('x = (b"a" b"b")') == []


# structure -----------------------------------------------------------------------------------------

def test_a_site_nested_in_another_is_counted_once():
    s = one('"{}".format("a" + "b")')
    assert s["shape"] == "format_call" and s["literal"] is False


def test_a_file_that_does_not_parse_is_reported_not_counted():
    assert fc.analyze_source("def (:") is None


def test_measure_adds_up_what_the_fixture_holds(tmp_path):
    good = tmp_path / "good.py"
    good.write_text('a = "{}-{}".format("a", 1)\nb = "a" + "b"\nc = "ab" * 50\n', encoding="utf-8")
    bad = tmp_path / "bad.py"
    bad.write_text("def (:\n", encoding="utf-8")
    m = fc.measure([str(good), str(bad)])
    assert (m["files"], m["unparsed"], m["files_with_saving"]) == (1, 1, 1)
    assert m["tokens"] == layer_kit.est_tokens(len(good.read_text(encoding="utf-8")))
    sh = m["shapes"]
    assert (sh["format_call"]["sites"], sh["format_call"]["tokens_saved"]) == (1, 5)
    assert (sh["concat_add"]["sites"], sh["concat_add"]["tokens_saved"]) == (1, 1)
    assert (sh["concat_mul"]["literal"], sh["concat_mul"]["net_positive"]) == (1, 0)
    assert "TOTAL tokens saved 6" in fc.render("fixture", m)


def test_exclude_drops_a_path_that_contains_the_text():
    assert fc.filter_paths(["/a/topics.py", "/a/b.py"], ["topics.py"]) == ["/a/b.py"]
    assert fc.filter_paths(["/a/b.py"], []) == ["/a/b.py"]
