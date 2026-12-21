"""Known-answer tests for ``scripts/comment_repeat_ceiling.py``: the measurement behind the
``comment_promote`` boundary doc (docs/infra-savings/2026-12-21-array-trunc-set-comment-promote.md)."""
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import comment_repeat_ceiling as cc  # noqa: E402

LONG = "this lock must be held before the write begins"   # 46 chars; 14 tokens with its "# "


def test_marker_is_a_whole_upper_case_word_at_the_start():
    assert cc.is_marked("IMPORTANT: hold the lock")
    assert cc.is_marked("DO NOT edit by hand")
    assert not cc.is_marked("important: hold the lock")       # case matters
    assert not cc.is_marked("NOTE: hold the lock")            # a label, not a marker
    assert not cc.is_marked("MUSTARD is a condiment")         # whole word only
    assert not cc.is_marked("see IMPORTANT below")            # start of the comment only


def test_file_counts_reads_comments_not_strings_and_skips_shebang_and_coding():
    src = ('#!/usr/bin/env python3\n# -*- coding: utf-8 -*-\n# one  two\nx = "# not a comment"\n'
           'y = 1  # one two\n')
    counts, chars = cc.file_counts(src)
    assert counts == Counter({"one two": 2})                  # normalised; trailing comment counted
    assert chars == len(src)


def test_file_counts_returns_none_when_the_source_will_not_lex():
    assert cc.file_counts("x = (1,\n") is None

def test_savings_known_answers_for_the_pointer_form_and_the_note_form():
    # 14 tokens a copy, a 4-token pointer left behind, an 8-token note frame.
    assert cc.saved_pointer(Counter({LONG: 3}), False) == 10        # copy 3 only: 14 - 4
    assert cc.saved_note(Counter({LONG: 3}), False) == 8            # 2 * 14 - 8 - 3 * 4
    assert cc.saved_pointer(Counter({LONG: 5}), False) == 30        # copies 3 to 5
    assert cc.saved_note(Counter({LONG: 5}), False) == 28           # 4 * 14 - 8 - 5 * 4
    assert cc.saved_pointer(Counter({LONG: 2}), False) == 0         # "more than twice" means 3
    assert cc.saved_note(Counter({LONG: 2}), False) == 0
    assert cc.saved_pointer(Counter({"ok": 9}), False) == 0         # shorter than its pointer
    assert cc.saved_note(Counter({"ok": 9}), False) == 0
    long47 = LONG + "."                    # 47 chars: 15 tokens with its "# ", 14 without
    assert cc.saved_pointer(Counter({long47: 3}), False) == 11      # pins the +2 for the "# "


def test_the_marker_gate_only_counts_marked_comments():
    marked = "IMPORTANT: " + LONG                                   # 17 tokens
    assert cc.saved_pointer(Counter({marked: 3}), True) == 13
    assert cc.saved_note(Counter({marked: 3}), True) == 14          # 2 * 17 - 8 - 12
    assert cc.saved_pointer(Counter({LONG: 3}), True) == 0
    assert cc.saved_pointer(Counter({LONG: 3}), False) == 10
    assert cc.saved_note(Counter({marked: 2}), True) == 0           # two copies is not "more than twice"


def test_a_comment_counts_across_the_files_of_one_window_only():
    a, b = (Counter({LONG: 2}), 400), (Counter({LONG: 1}), 400)
    together = cc.survey([[a, b]])["any"]
    apart = cc.survey([[a], [b]])["any"]
    assert (together["windows_with_a_saving"], together["pointer_saved_tokens"]) == (1, 10)
    assert (apart["windows_with_a_saving"], apart["pointer_saved_tokens"]) == (0, 0)
    assert together["window_tokens"] == cc.tokens(800)


def test_main_counts_a_small_tree_and_refuses_an_empty_one(tmp_path, capsys):
    for i in range(3):
        (tmp_path / f"m{i}.py").write_text("# IMPORTANT: " + LONG + "\nx = 1\n")
        (tmp_path / f"u{i}.py").write_text("# " + LONG + "\nx = 1\n")      # the same text, unmarked
    (tmp_path / "bad.py").write_text("x = (1,\n")
    assert cc.main([str(tmp_path), "--trials", "3"]) == 0
    rep = json.loads(capsys.readouterr().out)[str(tmp_path)]
    assert (rep["files"], rep["unlexable"], rep["comments"], rep["marked_comments"]) == (6, 1, 6, 3)
    assert rep["windows"]["file"]["any"]["windows_with_a_saving"] == 0        # one copy per file
    corpus = rep["windows"]["corpus"]
    assert corpus["marked"]["pointer_saved_tokens"] == 13                     # three marked copies
    assert corpus["any"]["pointer_saved_tokens"] == 23                        # plus 10 for the plain ones
    assert rep["marked_tokens"] == 51                                         # 3 copies x 17 tokens
    assert 0 < rep["marked_share"] < 1 and rep["corpus_tokens"] > 51
    empty = tmp_path / "empty"
    empty.mkdir()
    assert cc.main([str(empty)]) == 2
