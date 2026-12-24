"""The mutation script for `incremental_inject` must not go stale: every anchor still occurs exactly once.

`scripts/incremental_inject_mutations.py` breaks one guard at a time and needs each anchor to match exactly once. If
someone edits the module and an anchor moves, the check would report an anchor error only when somebody ran it.
This test fails at once, with no subprocess and no pytest-in-pytest, so the check stays runnable."""

import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
_spec = importlib.util.spec_from_file_location("incremental_inject_mutations",
                                               REPO / "scripts" / "incremental_inject_mutations.py")
mut = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(mut)


def test_every_mutant_anchor_occurs_exactly_once_in_the_module():
    text = Path(mut.MODULE).read_text(encoding="utf-8")
    assert len(mut.MUTANTS) >= 30
    wrong = [(name, text.count(old)) for name, old, _new, _test in mut.MUTANTS if text.count(old) != 1]
    assert wrong == [], wrong


def test_each_mutant_changes_the_text_and_names_a_real_test_once():
    names = [m[0] for m in mut.MUTANTS]
    assert len(names) == len(set(names))
    assert all(old != new for _n, old, new, _t in mut.MUTANTS)
    source = (REPO / "cli" / "assets" / "gateway" / "tests" / "test_incremental_inject.py").read_text(encoding="utf-8")
    missing = sorted({t for _n, _o, _w, t in mut.MUTANTS if "def %s(" % t not in source})
    assert missing == [], "named tests that do not exist: %s" % missing


def test_the_base_name_reader_strips_parametrized_ids_and_ignores_other_lines():
    out = ("FAILED tests/test_incremental_inject.py::test_a[x-1] - AssertionError\n"
           "FAILED tests/test_incremental_inject.py::test_b - boom\n"
           "PASSED tests/test_incremental_inject.py::test_c\n")
    assert mut.base_names(out) == {"test_a", "test_b"}
