"""docstring_compress, text level: what is cut, what is kept, and that the code never changes.

The properties worth pinning are the negative ones. Every protect rule, the window rule and the
AST guard has a test that fails when the rule is removed (scripts and the mutation list in
docs/infra-savings/2026-12-21-docstring-compress.md).
"""

import ast

import pytest

import docstring_compress as dc
from docstring_fixtures import (ARGS, DIRECTIVE, ERRORS, FILLER, PLAIN, PLAIN_BODY_LINE, PLAIN_FIRST,
                                listing, mod)

NOTHING = frozenset()


def run(src, words=NOTHING, stem="widgets_none", fmt=listing, rules=None):
    return dc.compress_text(fmt(src), words, stem, rules)


def test_non_critical_docstring_is_cut_to_its_first_sentence():
    r = run(mod(PLAIN))
    assert len(r.edits) == 1 and r.skip == ""
    assert PLAIN_FIRST in r.text
    assert PLAIN_BODY_LINE not in r.text
    assert "[docstring trimmed: 5 lines]" in r.text
    assert r.chars_removed > dc.MIN_SAVE_CHARS


@pytest.mark.parametrize("src", [ARGS, DIRECTIVE, ERRORS])
def test_essential_docstrings_are_kept_whole(src):
    text = listing(mod(src))
    r = dc.compress_text(text, NOTHING, "widgets_none")
    assert r.edits == () and r.text == text and r.skip == "no_edit"
    assert r.outcomes[0][0].startswith("protected:")
    # the positive control: with the protect list emptied the same docstring IS cut, so the
    # protect list is what kept it and not a size gate
    assert len(dc.compress_text(text, NOTHING, "widgets_none", rules=()).edits) == 1


def test_each_protect_rule_fires_on_its_own_text():
    probes = {"section": "Args:\n    x: thing", "numpy_section": "Returns\n-------\nint",
              "field": ":param x: the x", "directive": "This must be called once.",
              "contract": "Part of the public contract.", "error": "It raises ValueError.",
              "doctest": ">>> f(1)", "url": "See https://example.com/a", "keep": "[keep] please"}
    assert set(probes) == set(dc.RULE_NAMES)
    for name, text in probes.items():
        assert name in dc.protect_reasons(text), name
    assert dc.protect_reasons("Render the widget tree to a flat list.") == []


def test_keep_marker_on_the_def_line_or_the_line_above_protects():
    on_def = PLAIN.replace("def render_widget(node):", "def render_widget(node):  # cheaper: keep")
    above = PLAIN.replace("def render_widget(node):", "# cheaper: keep\ndef render_widget(node):")
    for src in (on_def, above):
        r = run(mod(src))
        assert r.edits == () and r.outcomes[0][0] == "protected:keep"


def test_the_protect_list_reads_what_would_be_dropped_not_the_kept_sentence():
    src = PLAIN.replace("Render the widget tree to a flat list.", "Never raises. Render the widget tree.")
    r = run(mod(src))
    assert len(r.edits) == 1 and "Never raises." in r.text and PLAIN_BODY_LINE not in r.text


def test_a_referenced_name_is_kept_and_an_unreferenced_one_is_not():
    assert run(mod(PLAIN), frozenset({"render_widget"})).edits == ()
    assert run(mod(PLAIN), frozenset({"render", "widget"})).edits == ()       # every word of the name
    assert run(mod(PLAIN), frozenset({"render"})).edits != ()                 # one word is not enough
    assert run(mod(PLAIN), frozenset({"unrelated"})).edits != ()


def test_a_name_too_short_to_judge_is_kept():
    r = run(mod(PLAIN.replace("render_widget", "rw")))
    assert r.edits == () and r.outcomes[0][0] == "unjudgeable"


def test_the_module_docstring_follows_the_file_stem():
    mod_doc = '"""' + "Widget helpers for the layout code.\n\n" + "A long second paragraph of prose. " * 12 + '\n"""\n\n'
    src = mod_doc + FILLER
    assert dc.compress_text(listing(src), NOTHING, "widgets_none").edits != ()
    assert dc.compress_text(listing(src), frozenset({"widgets_none"}), "widgets_none").edits == ()
    assert dc.compress_text(listing(src), NOTHING, None).edits == ()          # no stem: unjudgeable


def test_numbered_listing_keeps_original_numbers_and_the_tail():
    src = mod(PLAIN)
    tail = "\n<system-reminder>Consider the file.</system-reminder>\n"
    r = dc.compress_text(listing(src) + tail, NOTHING, "widgets_none")
    lines = r.text.split("\n")
    assert r.text.endswith(tail)
    nums = [int(ln.split("\t")[0]) for ln in lines if "\t" in ln and ln.split("\t")[0].strip().isdigit()]
    assert nums == sorted(nums) and len(nums) == len(set(nums))
    gap = [b - a for a, b in zip(nums, nums[1:]) if b - a > 1]
    assert gap == [5]                                                          # four lines vanish, the marker holds one
    assert any(ln.endswith("[docstring trimmed: 5 lines]") for ln in lines)


@pytest.mark.parametrize("sep", ["\t", "\u2192"])
def test_both_listing_separators_work(sep):
    r = dc.compress_text(listing(mod(PLAIN), sep=sep), NOTHING, "widgets_none")
    assert len(r.edits) == 1 and PLAIN_BODY_LINE not in r.text


def test_plain_unnumbered_source_works_too():
    r = dc.compress_text(mod(PLAIN), NOTHING, "widgets_none")
    assert len(r.edits) == 1 and r.text.startswith("def render_widget")


def test_non_consecutive_numbering_is_left_whole():
    text = listing(mod(PLAIN)).replace("     2\t", "     9\t", 1)
    r = dc.compress_text(text, NOTHING, "widgets_none")
    assert r.edits == () and r.skip == "bad_numbering" and r.text == text
