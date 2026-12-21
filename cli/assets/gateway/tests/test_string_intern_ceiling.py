"""Known-answer tests for ``scripts/string_intern_ceiling.py``.

The script decides whether a ``string_intern`` layer is worth building, so every expected number below is
worked out BY HAND from the formula, not copied from the script's output:

    tokens(chars)    = ceil(chars / chars_per_token)
    group saving     = sum(tokens(span) - pointer for every copy after the first) - tag
    block net        = max(0, sum of the positive group savings - legend)

    optimistic       3.5 chars/token, pointer 2, tag 2, legend 20
    hoist_constants  4.5 chars/token, pointer 4, tag 5, legend 60

A literal of 40 characters has a 42 character span (two quotes). Copies of it: OPT tokens(42) = 12,
HOIST tokens(42) = ceil(9.33) = 10. Of 100 characters: span 102, OPT 30, HOIST 23.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import string_intern_ceiling as sic  # noqa: E402

OPT, HOIST = sic.OPTIMISTIC, sic.HOIST
L40, L100, L20, L16 = "x" * 40, "y" * 100, "z" * 20, "a" * 16


def test_python_literals_skip_fstrings_bytes_and_comments():
    src = ('A = "alpha-beta-gamma-delta"\n'
           "B = 'alpha-beta-gamma-delta'  # \"commented-out-literal-x\"\n"
           'C = f"alpha-{A}"\n'
           'D = b"bytes-literal-value"\n'
           'E = "short"\n')
    assert sic.py_literals(src) == [("alpha-beta-gamma-delta", 24), ("alpha-beta-gamma-delta", 24),
                                    ("short", 7)]


def test_javascript_literals_skip_comments_templates_and_unclosed_quotes():
    src = ('const a = "one-two-three-four"; // "commented-out-literal"\n'
           '/* "block-commented-literal" */\n'
           "const b = 'one-two-three-four';\n"
           "const c = `template-${x}-value`;\n"
           "const d = `plain-template-text`;\n"
           'const e = "unterminated\n')
    assert sic.js_literals(src) == [("one-two-three-four", 20), ("one-two-three-four", 20),
                                    ("plain-template-text", 21)]


def test_a_repeated_literal_is_interned_and_a_unique_one_is_left_full():
    lits = [(L40, 42), (L16, 18), ("u" * 40, 42), (L16, 18)]
    assert sic.repeats(lits) == {L16: [18, 18]}       # L40 occurs once and "u"*40 once: both stay full


def test_the_minimum_length_is_16_characters_and_not_15():
    lits = [("b" * 15, 17), ("b" * 15, 17), (L16, 18), (L16, 18)]
    assert list(sic.repeats(lits)) == [L16]
    assert set(sic.repeats(lits, min_len=15)) == {"b" * 15, L16}


def test_group_saving_known_answers():
    assert sic.tokens(42, OPT) == 12 and sic.tokens(42, HOIST) == 10
    assert sic.group_saving([42] * 4, OPT) == 3 * (12 - 2) - 2 == 28
    assert sic.group_saving([42] * 4, HOIST) == 3 * (10 - 4) - 5 == 13
    assert sic.group_saving([102] * 5, OPT) == 4 * (30 - 2) - 2 == 110
    assert sic.group_saving([102] * 5, HOIST) == 4 * (23 - 4) - 5 == 71


def test_the_first_copy_is_not_shrunk_so_a_pair_saves_one_copy_less_the_tag():
    assert sic.group_saving([42, 42], OPT) == (12 - 2) - 2 == 8
    assert sic.group_saving([42, 42], HOIST) == (10 - 4) - 5 == 1


def test_block_net_charges_the_legend_once_and_never_goes_below_zero():
    one = {L40: [42] * 4}
    assert sic.block_net(one, OPT) == 28 - 20 == 8
    assert sic.block_net(one, HOIST) == 0              # 13 saved, 60 legend: not worth switching on
    big = {L100: [102] * 5}
    assert sic.block_net(big, OPT) == 110 - 20 == 90
    assert sic.block_net(big, HOIST) == 71 - 60 == 11


def test_a_group_that_does_not_pay_is_left_out_of_the_block_total():
    pair16 = {L16: [18, 18]}                           # HOIST: tokens(18)=4 = pointer, saving 0*1-5 < 0
    assert sic.group_saving([18, 18], HOIST) == -5
    assert sic.block_net(pair16, HOIST) == 0
    assert sic.group_saving([18, 18], OPT) == (6 - 2) - 2 == 2
    assert sic.block_net(pair16, OPT) == 0             # 2 saved, 20 legend


def test_the_16_to_31_character_slice_adds_only_what_the_32_plus_slice_does_not():
    mixed = {L40: [42] * 4, L20: [22] * 6}             # OPT: 28 + (5*(7-2)-2 = 23) = 51
    assert sic.group_saving([22] * 6, OPT) == 23
    assert sic.block_net(mixed, OPT) == 51 - 20 == 31
    assert sic.block_net(mixed, OPT, sic.GE_LEN) == 28 - 20 == 8
    assert sic.group_saving([22] * 6, HOIST) == 5 * (5 - 4) - 5 == 0
    assert sic.block_net(mixed, HOIST) == 0


@pytest.mark.parametrize("length,cost,with_legend,expected", [
    (16, HOIST, False, None),       # span 18 = 4 tokens = the pointer: it never pays
    (32, HOIST, False, 3),          # span 34 = 8 tokens, gain 4, tag 5: n=2 loses 1, n=3 nets 3
    (32, HOIST, True, 18),          # the whole legend on one literal: 4*(n-1) > 65 -> n-1 = 17
    (100, HOIST, False, 2),
    (100, HOIST, True, 5),          # 19*(n-1) > 65 -> n-1 = 4
    (16, OPT, False, 2),            # span 18 = 6 tokens, gain 4, tag 2
    (16, OPT, True, 7),             # 4*(n-1) > 22 -> n-1 = 6
])
def test_break_even_known_answers(length, cost, with_legend, expected):
    assert sic.break_even(length, cost, with_legend) == expected


def test_new_side_drops_removed_lines_and_headers_so_a_change_is_not_counted_twice():
    patch = ("diff --git a/x.py b/x.py\nindex 111..222 100644\n--- a/x.py\n+++ b/x.py\n@@ -1,3 +1,3 @@\n"
             ' ctx = "context-literal-here"\n-old = "removed-literal-here"\n+new = "added-literal-here1"')
    assert sic.new_side(patch) == 'ctx = "context-literal-here"\nnew = "added-literal-here1"'


def _repeated_file(path, quote='"'):
    path.write_text("".join(f"v{i} = {quote}{L40}{quote}\n" for i in range(4)) + 'u = "unique-literal-here-1"\n')


def test_the_corpus_walk_counts_one_block_per_file_and_skips_node_modules(tmp_path, capsys):
    _repeated_file(tmp_path / "a.py")
    (tmp_path / "node_modules").mkdir()
    _repeated_file(tmp_path / "node_modules" / "ignored.py")
    out = tmp_path / "rows.json"
    assert sic.main(["--root", str(tmp_path), "--json", str(out)]) == 0
    rows = {r["label"]: r for r in json.loads(out.read_text())}
    assert set(rows) == {"py whole file", "py 80-line chunk"}   # no js file, so no js rows
    whole = rows["py whole file"]
    assert whole["blocks"] == 1 and whole["groups"] == 1 and whole["occurrences"] == 4
    assert whole["optimistic"]["net_tokens"] == 8 and whole["hoist_constants"]["net_tokens"] == 0
    assert whole["optimistic"]["added_by_16_to_31"] == 0        # the only repeated literal is 40 chars
    assert "py whole file: 1 blocks" in capsys.readouterr().out


def test_javascript_files_are_read_with_the_javascript_scanner(tmp_path):
    _repeated_file(tmp_path / "b.js", quote="'")
    rows = sic.summarize("js", sic.tree_blocks(str(tmp_path))["js whole file"])
    assert rows["groups"] == 1 and rows["optimistic"]["net_tokens"] == 8


def test_a_patch_is_read_as_the_file_looks_afterwards(tmp_path):
    git = ["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
           "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]
    subprocess.run(git + ["init", "-q"], check=True)
    _repeated_file(tmp_path / "a.py")
    subprocess.run(git + ["add", "a.py"], check=True)
    subprocess.run(git + ["commit", "-q", "-m", "one"], check=True)
    blocks = sic.patch_blocks(str(tmp_path), "HEAD")["commit patch, new side"]
    assert len(blocks) == 1 and blocks[0]["groups"] == 1 and blocks[0]["optimistic"]["net"] == 8


def test_the_script_needs_something_to_read():
    with pytest.raises(SystemExit):
        sic.main([])
