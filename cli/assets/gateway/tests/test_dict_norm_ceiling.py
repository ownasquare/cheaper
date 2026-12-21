"""Known-answer tests for ``scripts/dict_norm_ceiling.py``.

The script decides whether a ``dict_norm`` layer is worth building (see
``docs/infra-savings/2026-12-21-dict-norm-set-dict-norm.md``), so a wrong count here steers a
build decision. Every expected value below is worked out BY HAND from the fixture text, never
copied from the script's own output. Each fixture dict has a rule it would break:

    A  six keys, ``"alpha"`` twice with values of DIFFERENT length: keep-last drops the first
       (``"alpha": 2``, 10 chars + 2 for ``, `` = 12); keeping the first would drop 14.
    B  exactly six keys, already sorted: the spec's floor is "under 6 is skipped", so 6 counts.
    C  four keys with a duplicate: below the floor, counted apart and never in the saving.
    D  ``1``, ``True`` and ``1.0``: one key to Python, three spellings; never a duplicate.
    E  a duplicate whose dropped value is a call: counted in ``dup_chars``, not ``_safe``.
    F  a ``**`` entry and a duplicate: not safe to dedupe.
    G  a comment between entries: the gaps are not plain, so no rebuild and not safe.
    H  a six-key dict nested in a six-key dict: its characters count once.
    I  five keys, no duplicate.
    J  six unique, unsorted keys of different lengths: the sort rebuild must keep the length.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import dict_norm_ceiling as dnc  # noqa: E402
import layer_kit  # noqa: E402  (path added by conftest)

LIT_A = ('{\n    "delta": 1,\n    "alpha": 2,\n    "gamma": 3,\n    "alpha": 400,\n'
         '    "beta": 5,\n    "epsilon": 6,\n}')
LIT_B = '{"k1": 1, "k2": 2, "k3": 3, "k4": 4, "k5": 5, "k6": 6}'
LIT_C = '{"a": 1, "a": 2, "b": 3, "c": 4}'
LIT_D = '{1: "x", True: "y", 1.0: "z", "k4": 1, "k5": 2, "k6": 3}'
LIT_E = '{"a": f(), "b": 1, "c": 2, "d": 3, "a": 4, "e": 5}'
LIT_F = '{**A, "a": 1, "b": 2, "c": 3, "d": 4, "e": 5, "a": 6}'
LIT_G = '{\n    "a": 1,  # note\n    "b": 2,\n    "c": 3,\n    "d": 4,\n    "e": 5,\n    "f": 6,\n}'
LIT_H_INNER = '{"a": 1, "b": 2, "c": 3, "d": 4, "e": 5, "f": 6}'
LIT_H = '{"n1": ' + LIT_H_INNER + ', "n2": 2, "n3": 3, "n4": 4, "n5": 5, "n6": 6}'
LIT_I = '{"p": 1, "q": 2, "r": 3, "s": 4, "t": 5}'
LIT_J = '{"zeta": 1, "alpha": 22, "mid": 333, "beta": 4, "omega": 55555, "chi": 6}'

LITERALS = {"A": LIT_A, "B": LIT_B, "C": LIT_C, "D": LIT_D, "E": LIT_E, "F": LIT_F,
            "G": LIT_G, "H": LIT_H, "I": LIT_I, "J": LIT_J}
SOURCE = "".join(f"{name} = {lit}\n" for name, lit in LITERALS.items())


@pytest.fixture(scope="module")
def py():
    return dnc.scan_python(SOURCE)


def test_every_dict_is_found_and_the_floor_is_six_keys(py):
    # dicts: A B C D E F G H(outer) H(inner) I J = 11. Under 6 pairs: C (4) and I (5) = 2.
    # At 6 or more: A B D E F(six pairs besides the **) G H(outer) H(inner) J = 9. B has EXACTLY 6.
    assert py["dicts"] == 11
    assert py["dicts_lt6"] == 2
    assert py["dicts_ge6"] == 9


def test_keep_last_drops_the_earlier_duplicate(py):
    # dup groups at the floor: A (alpha), E (a), F (a) = 3. D has none: 1, True, 1.0 are three spellings.
    assert py["dup_groups_ge6"] == 3
    assert py["dup_entries_dropped"] == 3
    # Dropped entries: A `"alpha": 2` = 10 + 2 = 12; E `"a": f()` = 8 + 2 = 10; F `"a": 1` = 6 + 2 = 8.
    assert py["dup_chars"] == 12 + 10 + 8
    # The EARLIER copy goes. Alone, A drops `"alpha": 2` (12); had the last been dropped it would be
    # `"alpha": 400` (10 + 2 + 2 = 14). The three-literal total can coincide, so A is checked alone.
    assert dnc.scan_python("A = " + LIT_A + "\n")["dup_chars"] == 12


def test_a_duplicate_under_the_floor_is_counted_apart(py):
    assert py["dup_groups_lt6"] == 1          # C only; its characters are in no saving figure


def test_only_dedupes_that_cannot_change_behavior_are_safe(py):
    # A is pure and plain: safe. E drops a call (a side effect would be skipped). F has a ** entry.
    assert py["dup_chars_safe"] == 12
    assert py["ge6_unpack"] == 1


def test_cross_type_equal_keys_are_counted_and_never_merged(py):
    assert py["cross_type_equal_keys"] == 1   # D: 1 == True == 1.0 in Python
    assert py["dup_groups_ge6"] == 3          # and D is not among the duplicates


def test_plain_gaps_and_commented_gaps_are_told_apart(py):
    # Plain: A B D E F H(outer) H(inner) J = 8. G has a comment between two entries.
    assert py["ge6_clean_gaps"] == 8
    assert py["ge6_other_gaps"] == 1


def test_sort_counts_only_literals_whose_keys_are_all_strings(py):
    # All-string keys, no **: A B E G H(outer) H(inner) J = 7 (D has int keys, F has a **).
    assert py["ge6_str_keys"] == 7
    # Already sorted: B, G, H(outer: n1..n6), H(inner: a..f) = 4. Reordered by a sort: A, E, J = 3.
    assert py["ge6_sorted"] == 4
    assert py["ge6_reordered"] == 3


def test_sorting_gains_no_characters_when_the_literal_is_rebuilt(py):
    # Rebuilt = clean gaps and unique keys: B, H(outer), H(inner), J = 4. A and E repeat a key; G has a comment.
    assert py["sort_rebuilt"] == 4
    assert py["sort_chars_delta"] == 0


def test_characters_in_big_dicts_count_a_nested_dict_once(py):
    expected = sum(len(LITERALS[n]) for n in "ABDEFGHJ")      # H's inner literal is inside H
    assert py["chars_in_ge6"] == expected
    assert py["chars_total"] == len(SOURCE)
    assert py["files"] == 1


def test_a_file_that_will_not_parse_is_counted_and_nothing_else():
    assert dict(dnc.scan_python("def (")) == {"parse_errors": 1}
    assert dict(dnc.scan_json("{")) == {"parse_errors": 1}


def test_non_ascii_text_keeps_the_column_arithmetic_honest():
    # ast columns are UTF-8 BYTE offsets; "é" is 2 bytes. A wrong offset would misplace the entry.
    lit = '{"é1": "ü", "é2": 2, "é3": 3, "é4": 4, "é5": 5, "é1": 6}'
    r = dnc.scan_python("X = " + lit + "\n")
    assert r["dup_groups_ge6"] == 1
    assert r["dup_chars"] == len('"é1": "ü"') + 2            # 9 + 2


def test_json_duplicates_are_seen_through_the_pairs_hook():
    text = '{"a": 1, "b": 2, "c": 3, "d": 4, "e": 5, "f": 6, "a": 90, "z": {"x": 1, "x": 2}}'
    r = dnc.scan_json(text)
    assert r["dicts"] == 2 and r["dicts_ge6"] == 1 and r["dicts_lt6"] == 1
    assert r["dup_groups_ge6"] == 1 and r["dup_entries_dropped"] == 1
    assert r["dup_chars"] == len('"a"') + len("1") + 4        # key + value + `": "` and `", "`
    assert r["dup_groups_lt6"] == 1                           # the nested {"x": 1, "x": 2}
    assert r["ge6_str_keys"] == 0                             # a repeated key: no sort figure


def test_json_sort_counts():
    srt = dnc.scan_json('[{"a": 1, "b": 2, "c": 3, "d": 4, "e": 5, "f": 6},'
                        ' {"b": 1, "a": 2, "c": 3, "d": 4, "e": 5, "f": 6}]')
    assert srt["dicts_ge6"] == 2 and srt["ge6_sorted"] == 1 and srt["ge6_reordered"] == 1
    assert srt.get("dup_groups_ge6", 0) == 0


def test_the_token_estimate_is_the_gateways_own():
    for chars in (1, 7, 12, 20, 350):
        assert dnc.est_tokens(chars) == layer_kit.est_tokens(chars)
    assert dnc.est_tokens(0) == 0                             # no characters is no tokens, not 1


# ---------------------------------------------------------------- through a real git repo

V1 = 'A = {"delta": 1, "alpha": 2, "gamma": 3, "alpha": 400, "beta": 5, "epsilon": 6}\n'
V2 = 'B = {"k1": 1, "k2": 2, "k3": 3, "k4": 4, "k5": 5, "k6": 6}\n'
TEST_PY = 'C = {"a": 1, "a": 2, "b": 3, "c": 4}\n'
DATA_JSON = '{"a": 1, "b": 2, "c": 3, "d": 4, "e": 5, "f": 6, "a": 90}\n'


@pytest.fixture(scope="module")
def repo(tmp_path_factory):
    if shutil.which("git") is None:
        pytest.skip("git is not installed")
    root = str(tmp_path_factory.mktemp("repo"))

    def git(*a):
        subprocess.run(["git", "-C", root, "-c", "user.email=t@example.com", "-c", "user.name=t",
                        "-c", "commit.gpgsign=false", *a], check=True, capture_output=True)

    def write(rel, text):
        p = os.path.join(root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(text)

    git("init", "-q", ".")
    write("cli/assets/gateway/app/m.py", V1)
    write("data/d.json", DATA_JSON)
    git("add", "cli/assets/gateway/app/m.py", "data/d.json")
    git("commit", "-q", "-m", "first")
    write("cli/assets/gateway/app/m.py", V2)                  # the duplicate is fixed in the next commit
    write("cli/assets/gateway/tests/t.py", TEST_PY)
    git("add", "cli/assets/gateway/app/m.py", "cli/assets/gateway/tests/t.py")
    git("commit", "-q", "-m", "second")
    return root


def test_the_tree_at_a_ref_sees_only_the_current_files(repo):
    r = dnc.measure(repo, "HEAD", history=False)
    assert r["sources"] == 3                                  # m.py (v2), t.py, d.json
    assert r["groups"]["gateway_app"]["dicts_ge6"] == 1
    assert r["groups"]["gateway_app"].get("dup_groups_ge6", 0) == 0     # v2 has no duplicate
    d = dnc.derived(r)
    assert d["dup_groups_ge6"] == 1                           # only the JSON file
    assert d["dup_groups_lt6"] == 1                           # t.py's C
    assert d["dup_chars"] == len('"a"') + len("1") + 4


def test_history_sees_every_distinct_version(repo):
    r = dnc.measure(repo, "HEAD", history=True)
    assert r["sources"] == 4                                  # m.py v1, m.py v2, t.py, d.json
    d = dnc.derived(r)
    assert d["dup_groups_ge6"] == 2                           # v1's alpha and the JSON file's a
    assert d["dup_chars"] == 12 + 8                           # `"alpha": 2` + 2, and `"a": 1` + 4 (JSON form)
    # Every dropped value is pure: the estimate covers all 20 characters: int(20 / 3.5) + 1 = 6.
    assert d["dup_est_tokens"] == 6
    assert d["parse_errors"] == 0


def test_the_command_line_prints_one_json_object(repo, capsys):
    assert dnc.main(["--repo", repo, "--ref", "HEAD", "--history", "--json"]) == 0
    raw = capsys.readouterr().out
    out = json.loads(raw)
    assert out["sources"] == 4 and out["history"] is True
    assert out["derived"]["dicts_ge6"] == 3                   # v1's A, v2's B and the JSON file's object
    # Counts only: v1 holds the quoted keys "alpha" and "delta" and the value 400. A counter is named
    # `sort_chars_delta`, so the bare word is not a test of leakage; the quoted key is.
    assert '"alpha"' not in raw and '"delta"' not in raw and "400" not in raw and "epsilon" not in raw
