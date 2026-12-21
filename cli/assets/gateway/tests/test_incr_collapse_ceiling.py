"""Known-answer tests for ``scripts/incr_collapse_ceiling.py``.

The script backs a boundary decision (no ``incr_collapse`` layer is built) and the decision rests on ZEROS,
so every rule below has a run it MUST find and a near-miss it MUST NOT. Token figures are computed by hand
with ``est_tokens(n) = int(n / 3.5) + 1``. Fixtures only: the repo, history, stdlib and site-packages
figures are machine-specific and are not asserted here.
"""

from __future__ import annotations

import itertools
import os
import random
import re
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import incr_collapse_ceiling as ic  # noqa: E402
import layer_kit  # noqa: E402  (path added by conftest)


def runs(src):
    out = ic.analyze_source(src)
    assert out is not None, "the fixture must parse"
    return out


def one(src):
    out = runs(src)
    assert len(out) == 1, out
    return out[0]


def test_the_size_gate_is_the_layers_own():
    assert ic.est_tokens is layer_kit.est_tokens


def test_three_increments_collapse_to_one_and_are_gated():
    r = one("def f(n):\n    n += 1\n    n += 1\n    n += 1\n    return n\n")
    assert (ic.category(r), r["len"], r["old"], r["new"]) == ("eligible", 3, "n += 1\n    n += 1\n    n += 1", "n += 3")
    assert ic.gated(r) == 7  # old is 28 chars -> est 9, new is 6 chars -> est 2


@pytest.mark.parametrize("k,tokens", [(3, 7), (4, 10), (5, 13), (6, 16)])
def test_the_saving_grows_by_three_tokens_per_extra_statement(k, tokens):
    r = one("def f(n):\n" + "    n += 1\n" * k)
    assert (r["len"], ic.gated(r)) == (k, tokens)


def test_semicolons_are_clean_gaps_and_signs_are_summed():
    r = one("x = 0\nx += 1; x += 1; x -= 5\n")
    assert (ic.category(r), r["old"], r["new"], ic.gated(r)) == ("eligible", "x += 1; x += 1; x -= 5", "x -= 3", 5)


def test_the_assignment_form_is_kept_and_a_literal_on_the_left_counts():
    r = one("c = 0\nc = c + 2\nc = c + 3\nc = 4 + c\n")
    assert (ic.category(r), r["new"], ic.gated(r)) == ("eligible", "c = c + 9", 6)


def test_a_negative_total_and_a_net_zero_total():
    assert one("def f(n):\n    n -= 1\n    n -= 1\n    n -= 1\n")["new"] == "n -= 3"
    z = one("def f(n):\n    n += 1\n    n -= 1\n    n += 0\n")
    assert (z["new"], z["net_zero"]) == ("n += 0", True)


def test_two_increments_are_below_the_guardrail():
    r = one("def f(n):\n    n += 1\n    n += 1\n")
    assert (ic.category(r), ic.gated(r)) == ("pair", 0)


def test_a_comment_outside_the_run_is_not_inside_it():
    r = one("def f(n):\n    # before\n    n += 1\n    n += 1\n    n += 1  # after\n    return n\n")
    assert (ic.category(r), r["old"]) == ("eligible", "n += 1\n    n += 1\n    n += 1")


@pytest.mark.parametrize("body", [
    "n += 1\n    n += 1\n    m += 1\n    n += 1",   # another counter breaks the run
    "n += 1\n    n += 1\n    print(n)\n    n += 1",  # a read between
    "n += 1\n    n += x\n    n += 1\n    n += 1",   # a non-literal increment
    "n += 1\n    n *= 2\n    n += 1\n    n += 1",   # another operator
    "n += True\n    n += True\n    n += True",      # a bool is not an int increment
    "n = 1 - n\n    n = 1 - n\n    n = 1 - n",      # negation is not an increment
])
def test_no_run_of_three_where_the_rule_does_not_hold(body):
    assert [r for r in runs("def f(n, x, m):\n    " + body + "\n") if r["len"] >= 3] == []


@pytest.mark.parametrize("body,want", [
    ("n += 0.5\n    n += 0.5\n    n += 0.5", "float"),
    ("n += 1\n    n += 0.5\n    n += 1", "float"),
    ("self.n += 1\n    self.n += 1\n    self.n += 1", "attr_sub"),
    ("d['a'] += 1\n    d['a'] += 1\n    d['a'] += 1", "attr_sub"),
    ("n += 1\n    n = n + 1\n    n += 1", "mixed_form"),
    ("n += 1\n    # why\n    n += 1\n    n += 1", "commented"),
])
def test_runs_that_are_counted_but_excluded_from_the_ceiling(body, want):
    r = one("def f(n, d):\n    " + body + "\n")
    assert (r["len"], ic.category(r), ic.gated(r)) == (3, want, 0)


def test_a_replacement_that_is_not_shorter_is_not_a_saving():
    r = {"kind": "name", "form": "aug", "num": "int", "len": 3, "comment": False, "old": "a", "new": "a += 300000"}
    assert ic.category(r) == "eligible" and ic.gated(r) == 0


def test_runs_are_found_in_every_kind_of_block():
    block = "        n += 1\n        n += 1\n        n += 1\n"
    src = ("def f(a):\n    if a:\n" + block + "    else:\n" + block + "    try:\n        pass\n    except E:\n" + block
           + "    finally:\n" + block + "    for i in a:\n" + block)
    assert [ic.category(r) for r in runs(src)] == ["eligible"] * 5


def test_a_multibyte_character_before_the_run_does_not_shift_the_span():
    r = one('s = "é€"; n += 1; n += 1; n += 1\n')  # é is 2 bytes and € is 3: the parser counts bytes
    assert r["old"] == "n += 1; n += 1; n += 1"


def test_source_that_does_not_parse_is_none_and_never_raises():
    assert ic.analyze_source("def (:\n") is None
    assert ic.analyze_source("") == []


def test_the_gapped_upper_bound_counts_lists_not_runs():
    gapped = []
    assert ic.analyze_source("def f(n):\n    n += 1\n    g()\n    n += 1\n    h()\n    n += 1\n", gapped) == []
    assert gapped == [(2, "n", 3)]
    gapped = []
    ic.analyze_source("def f(n):\n    n += 1\n    n += 1\n", gapped)
    assert gapped == []


def test_measure_adds_up_and_distinct_counts_a_run_once():
    a = b"def f(n):\n    n += 1\n    n += 1\n    n += 1\n"  # 43 chars -> est 13
    out = ic.measure([("a.py", a), ("b.py", a), ("c.py", b"x = 1\n"), ("d.py", b"def (:"), ("e.py", None)])
    assert (out["files"], out["unparsed"], out["chars"], out["tokens"]) == (3, 2, 92, 28)
    assert (out["cats"]["eligible"], out["files_with_eligible"], out["lens"]) == (2, 2, {3: 2})
    assert (out["tokens_saved"], out["chars_saved"], out["net_positive"]) == (14, 44, 2)
    d = ic.measure([("a.py", a), ("b.py", a)], distinct=True)
    assert (d["cats"]["eligible"], d["tokens_saved"]) == (1, 7)


@pytest.mark.parametrize("line,want", [
    ("i++;", ("i", 1)), ("  --i", ("i", -1)), ("count += 3;", ("count", 3)), ("x -= 2", ("x", -2)),
    ("a.b++", ("a.b", 1)), ("i++ // note", None), ("for (;; i++) {", None), ("x += y;", None), ("", None),
])
def test_js_step_reads_only_a_bare_integer_step(line, want):
    assert ic.js_step(line) == want


def test_js_runs_need_three_adjacent_lines_on_one_target():
    assert ic.js_runs("i++;\ni++;\ni++;") == [("i++;\ni++;\ni++;", "i += 3;")]
    assert ic.js_runs("i++;\ni++;") == []
    assert ic.js_runs("i++;\nj++;\ni++;\ni++;") == []
    assert ic.js_runs("  n += 2;\n  n--;\n  n += 5;") == [("  n += 2;\n  n--;\n  n += 5;", "n += 6;")]


def test_the_run_finder_agrees_with_an_independent_groupby_counter():
    rng, pat = random.Random(7), re.compile(r"^([ab]) \+= (\d)$")
    for _ in range(40):
        lines = [rng.choice(["a += 1", "a += 2", "b += 1", "print(a)"]) for _ in range(rng.randint(5, 30))]
        keyed = itertools.groupby(lines, key=lambda s: (pat.match(s) or [None, None])[1])
        want = sorted(n for n in (len(list(g)) for k, g in keyed if k) if n >= 2)
        assert sorted(r["len"] for r in runs("\n".join(lines) + "\n")) == want, lines


def test_history_sources_yield_python_blobs_from_this_checkout():
    try:
        subprocess.check_output(["git", "rev-parse", "--show-toplevel"], cwd=os.path.dirname(ic.__file__),
                                stderr=subprocess.DEVNULL)
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout (a staged copy has no .git)")
    got = list(ic.history_sources())
    assert len(got) >= 1 and all(p.endswith(".py") and isinstance(b, bytes) for p, b in got)
