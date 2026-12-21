"""Known-answer tests for ``scripts/num_compress_ceiling.py`` (intern set, layer 3, step zero).

Expected values are worked out by hand. Every named form is also EVALUATED here and compared
with the literal it replaces, in value and in type, so a wrong form fails even if the
script's own arithmetic agrees with itself.
"""

import json
import os
import subprocess
import sys

import pytest

_ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(_ROOT, "scripts"))

import num_compress_ceiling as nc  # noqa: E402

FORMS = [
    ("1000000", True, "pow10", "10**6"),
    ("1_000_000", True, "pow10", "10**6"),
    ("1048576", True, "pow2", "2**20"),
    ("0xFFFFFFFFFFFFFFFF", True, "pow2m1", "2**64-1"),
    ("50000000", True, "prod10", "5*10**7"),
    ("10_000", True, "separator", "10000"),
    ("128_000", True, "separator", "128000"),
    ("1_000", True, "separator", "1000"),
    ("1000000.0", False, "float_sci", "1e6"),
    ("0.000001", False, "float_sci", "1e-6"),
    ("1500000.0", False, "float_sci", "15e5"),
    ("1_800_000_000.0", False, "float_sci", "18e8"),
]
# no strictly shorter form: equal length, below the size threshold, or already scientific
NONE = [("5000000", True), ("65535", True), ("10000", True), ("100", True), ("1e6", False), ("0.5", False)]


@pytest.mark.parametrize("text,is_int,kind,form", FORMS)
def test_known_forms_keep_value_and_type(text, is_int, kind, form):
    assert nc.shorter_form(text, is_int) == (kind, form)
    old, new = eval(text), eval(form)  # constants from the table above
    assert new == old and type(new) is type(old)
    assert len(form) < len(text)


@pytest.mark.parametrize("text,is_int", NONE)
def test_no_shorter_form(text, is_int):
    assert nc.shorter_form(text, is_int) is None


def test_named_forms_are_shorter_than_the_literal_and_const_fold_would_refuse_them():
    # const_fold folds an expression only when its value's text is SHORTER than the expression.
    nums = [10 ** k for k in range(4, 30)] + [d * 10 ** k for d in range(2, 10) for k in range(4, 20)]
    nums += [2 ** k for k in range(14, 80)] + [2 ** k - 1 for k in range(14, 80)]
    seen = 0
    for n in nums:
        hit = nc.shorter_form(str(n), True)
        if hit is None or hit[0] == "separator":
            continue
        seen += 1
        assert len(hit[1]) < len(str(n))
        assert eval(hit[1]) == n and type(eval(hit[1])) is int
        assert len(str(eval(hit[1]))) > len(hit[1])
    assert seen >= 100, "the property ran over an empty sample"


@pytest.mark.parametrize("src,literals,candidates,unsafe", [
    ("x = 1000000\n", 1, 1, 0),
    ("x = 1000000 * w\n", 1, 1, 0),             # `10**6 * w` parses the same
    ("x = -1000000\n", 1, 1, 0),                # `-10**6` is -(10**6)
    ("x = 2 ** 1000000\n", 2, 1, 0),            # right operand of ** is safe
    ("x = a[18446744073709551615]\n", 1, 1, 0),
    ("x = 1000000 ** 2\n", 2, 0, 1),            # `10**6 ** 2` would be 10**36
    ("x = (1000000).bit_length()\n", 1, 0, 1),
    ("x = 50000000 * w\n", 1, 0, 1),            # `5*10**7 * w` is not shown to parse the same
    ("x = -50000000\n", 1, 0, 1),
])
def test_context_decides_whether_a_swap_is_safe(src, literals, candidates, unsafe):
    c = nc.scan_source(src)
    assert (c["literals"], c["candidates"], c["unsafe_context"]) == (literals, candidates, unsafe)


def test_strings_comments_fstrings_and_bools_are_never_candidates():
    c = nc.scan_source('s = "1000000"\n# 1000000\nt = f"{1000000}"\nb = True\n')
    assert (c["literals"], c["candidates"], c["skipped_fstring_or_multiline"]) == (0, 0, 1)


def test_separator_and_named_characters_are_split():
    c = nc.scan_source("x = 1_000_000\ny = 1048576\n")
    assert (c["separator_chars"], c["named_chars"], c["candidates"]) == (2, 2 + 2, 2)


def test_under_the_digit_model_separators_carry_the_whole_saving():
    assert (nc.digit3("1_000_000"), nc.digit3("1000000"), nc.digit3("10**6")) == (5, 3, 3)
    c = nc.scan_source("x = 1_000_000\n")
    assert c["digit3_net"] == c["digit3_from_separators"] == 2   # `10**6` adds nothing over `1000000`


def test_threshold_unparsable_and_huge_literals_never_raise():
    assert nc.scan_source("x = 10.0\n")["candidates"] == 1
    c = nc.scan_source("x = 10.0\n", min_save=3)
    assert (c["candidates"], c["below_threshold"]) == (0, 1)
    assert nc.scan_source("def (:\n")["unparsable_files"] == 1
    c = nc.scan_source("x = 1" + "0" * 4000 + "\n")
    assert (c["literals"], c["candidates"]) == (1, 0)


def test_added_lines_count_and_an_untokenizable_line_is_counted_not_raised():
    c = nc.scan_added(["x = 1_000_000", "y = 5", "z = ("])
    assert (c["added_lines"], c["literals"], c["candidates"], c["untokenizable_lines"]) == (3, 2, 1, 1)


def test_scan_history_reads_only_added_python_lines(tmp_path, monkeypatch):
    def git(*a):
        subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t",
                        "-c", "commit.gpgsign=false", *a], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q")
    (tmp_path / "a.py").write_text("x = 1_000_000\ny = 7\n")
    (tmp_path / "b.txt").write_text("z = 1_000_000\n")
    git("add", ".")
    git("commit", "-q", "-m", "first")
    monkeypatch.chdir(tmp_path)
    c = nc.scan_history("HEAD")
    assert (c["added_lines"], c["literals"], c["candidates"], c["kind:pow10"]) == (2, 2, 1, 1)


def test_main_prints_json_that_names_its_basis(tmp_path, capsys):
    f = tmp_path / "m.py"
    f.write_text("x = 1_000_000\ny = 1048576\nz = 'a'\n")
    assert nc.main([str(f)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert (out["basis"], out["candidates"], out["chars_saved"]) == ("chars_estimate", 2, 4 + 2)
    assert out["est_tokens_saved"] == round(6 / 3.5, 1)


def test_main_needs_input_and_skips_excluded_directories(tmp_path, capsys):
    (tmp_path / "keep").mkdir()
    (tmp_path / "test").mkdir()
    (tmp_path / "keep" / "a.py").write_text("x = 1000000\n")
    (tmp_path / "test" / "b.py").write_text("x = 1000000\n")
    with pytest.raises(SystemExit):
        nc.main([])
    nc.main([str(tmp_path), "--exclude-dir", "test"])
    assert json.loads(capsys.readouterr().out)["candidates"] == 1
