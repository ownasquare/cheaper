"""Known-answer test for ``scripts/type_strip_ceiling.py``.

The ceiling decides whether type_strip is worth wiring at all, so the counts are worked out by hand
from a fixture in which every class of annotation appears once or twice and one near-miss sits beside
each.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import type_strip_ceiling as tc  # noqa: E402

SRC = '''LIMIT: int = 5
NAME: str = f"x"


class D:
    f: int = 0
    g: str = "a"
    h: float = 0


def g(a: int = 0, b: str = "x", c: float = 0, d: int = True) -> None:
    x: int = 1
    return None


def k() -> None:
    pass


def h(self):
    self.y: str = "q"
    z: float = 0
    w: list = []
    return 3
'''


def test_every_class_of_annotation_is_counted_by_hand():
    m = tc.measure_source(SRC)
    assert (m["files"], m["unparsed"], m["chars"]) == (1, 0, len(SRC))
    # strict: `x: int = 1` and `self.y: str = "q"` (`: int` and `: str` are 5 characters each)
    assert (m["strict_sites"], m["strict_chars"]) == (2, 10)
    # module: LIMIT (`int`) and NAME (`str`, an f-string literal); h: float = 0 is a class near-miss
    assert (m["module_sites"], m["module_chars"]) == (2, 10)
    # class fields: f (int) and g (str); h: float = 0 widens an int literal, so it is not equal
    assert (m["class_sites"], m["class_chars"]) == (2, 10)
    # parameters: a (int = 0) and b (str = "x"); c: float = 0 and d: int = True are near-misses
    assert (m["param_sites"], m["param_chars"]) == (2, 10)
    assert m["annotated_params"] == 4
    # `-> None`: k() has no value-returning return; g() has `return None`, which is a value node
    assert (m["none_return_sites"], m["none_return_chars"]) == (1, len(" -> None"))
    assert m["annotated_returns"] == 2
    assert tc.permissive_chars(m) == 10 + 10 + 10 + 10 + len(" -> None")


def test_a_file_that_does_not_parse_is_counted_not_measured():
    m = tc.measure_source("def f(:\n")
    assert m["unparsed"] == 1 and m["files"] == 0 and m["chars"] == 0


def test_a_skipped_directory_is_left_out_of_a_walk_and_of_the_cli(tmp_path, capsys):
    (tmp_path / "a.py").write_text(SRC, encoding="utf-8")
    (tmp_path / "site-packages").mkdir()
    (tmp_path / "site-packages" / "b.py").write_text(SRC, encoding="utf-8")
    assert tc.measure_tree(str(tmp_path))["files"] == 2
    assert tc.measure_tree(str(tmp_path), ("site-packages",))["files"] == 1
    assert tc.main(["--skip-dir", "site-packages", str(tmp_path)]) == 0
    assert capsys.readouterr().out.startswith("files=1 ")
    assert tc.main(["--skip-dir", "site-packages"]) == 2           # a skip with no root is not a run


def test_a_tree_is_summed_and_nothing_is_printed_but_counts(tmp_path, capsys):
    (tmp_path / "a.py").write_text(SRC, encoding="utf-8")
    (tmp_path / "b.py").write_text(SRC, encoding="utf-8")
    (tmp_path / "skip.txt").write_text("x: int = 1\n", encoding="utf-8")
    m = tc.measure_tree(str(tmp_path))
    assert m["files"] == 2 and m["strict_sites"] == 4 and m["chars"] == 2 * len(SRC)
    assert tc.main([str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "strict:     sites=4" in out and str(tmp_path) not in out and "LIMIT" not in out
    assert tc.main([]) == 2
