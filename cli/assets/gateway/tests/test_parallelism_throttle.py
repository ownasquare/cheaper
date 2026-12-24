"""parallelism_throttle, part 1: the pure width function and where its numbers come from.

Known answers, not properties of the code under test. Part 2 is test_parallelism_throttle_observer.py.
"""

import pytest

import layer_kit as lk
import parallelism_throttle as pt


@pytest.fixture(autouse=True)
def _layer_is_known(monkeypatch):
    """`layer_mode` answers `off` for a name that is not in `layer_kit.LAYERS`. The registration
    is its own last commit, so until it lands this keeps every test meaningful; after, a no-op."""
    if pt.LAYER not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + (pt.LAYER,))


@pytest.mark.parametrize("base", [1, 2, 3, 4, 8, 16])
@pytest.mark.parametrize("remaining,total", [(1000, 1000), (800, 1000), (500, 1000), (5000, 1000)])
def test_a_high_remaining_budget_leaves_the_base_unchanged(base, remaining, total):
    assert pt.throttle(remaining, total, base) == base


@pytest.mark.parametrize("remaining,total,base,expected", [
    (375, 1000, 4, 3),      # 4 * 0.375 / 0.5 = 3.0
    (250, 1000, 4, 2),      # 4 * 0.25  / 0.5 = 2.0
    (125, 1000, 4, 1),      # 4 * 0.125 / 0.5 = 1.0
    (1, 1000, 4, 1),
    (250, 1000, 8, 4),
    (62, 1000, 8, 1),       # 8 * 0.062 / 0.5 = 0.992 -> ceil 1
    (400, 1000, 4, 4),      # 3.2 rounds UP to 4: the step down starts at 0.375, not at 0.5
    (1, 3, 3, 2),           # frac 1/3: 3 * (1/3) / 0.5 is 2, not 2.0000000000000004 -> 3
    (1, 6, 3, 1),           # frac 1/6: exactly 1, not 2
])
def test_a_low_remaining_budget_lowers_concurrency(remaining, total, base, expected):
    assert pt.throttle(remaining, total, base) == expected


@pytest.mark.parametrize("remaining,total,base,high,expected", [
    (810, 1000, 10, 0.9, 9),    # 10 * 0.81 / 0.9 is 9.000000000000002 in floats; the step must stay 9
    (100, 1000, 3, 0.3, 1),     # 3 * 0.1 / 0.3 is 1.0000000000000002; the step must stay 1
])
def test_a_float_epsilon_does_not_add_a_step(remaining, total, base, high, expected):
    import math
    raw = base * (remaining / total) / high
    assert math.ceil(raw) == expected + 1, "the premise: without rounding, this input steps one too high"
    assert pt.throttle(remaining, total, base, high=high) == expected


def test_a_budget_below_the_high_water_mark_really_does_lower_it():
    assert pt.throttle(250, 1000, 4) < 4 and pt.throttle(125, 1000, 8) < 8


def test_the_floor_of_one_holds_for_every_kind_of_empty_budget():
    for remaining in (0, -1, -10**9, "0"):
        assert pt.throttle(remaining, 1000, 4) == 1
        assert pt.throttle(remaining, 1000, 1) == 1
    for floor in (0, -3, None, "x", True, float("nan")):
        assert pt.throttle(0, 1000, 4, floor) == 1


def test_a_floor_above_one_is_honoured_but_never_above_the_base():
    assert pt.throttle(0, 1000, 4, floor=2) == 2
    assert pt.throttle(0, 1000, 4, floor=9) == 4
    assert pt.throttle(0, 1000, 2, floor=3) == 2


@pytest.mark.parametrize("base", list(range(1, 17)))
@pytest.mark.parametrize("high", [0.25, 0.5, 0.9, 1.0])
def test_the_width_never_rises_as_the_remaining_fraction_falls(base, high):
    total, prev = 10_000, None
    for remaining in range(total, -1, -37):
        w = pt.throttle(remaining, total, base, high=high)
        assert 1 <= w <= base
        if prev is not None:
            assert w <= prev, (base, high, remaining)
        prev = w
    assert prev == 1 and pt.throttle(total, total, base, high=high) == base


def test_an_explicit_override_wins_over_the_budget_and_the_base():
    assert pt.throttle(0, 1000, 4, override=7) == 7
    assert pt.throttle(1000, 1000, 4, override=1) == 1
    assert pt.throttle(None, None, 4, override="3") == 3


@pytest.mark.parametrize("bad", [0, -2, None, True, "x", "", float("nan"), float("inf"), [3]])
def test_an_unusable_override_is_ignored_not_obeyed(bad):
    assert pt.throttle(250, 1000, 4, override=bad) == 2


@pytest.mark.parametrize("bad", [None, True, False, "abc", "", "-5", "1e3", float("nan"),
                                 float("inf"), [], {}, object()])
def test_an_unknown_budget_never_throttles(bad):
    assert pt.throttle(bad, 1000, 4) == 4
    assert pt.throttle(500, bad, 4) == 4
    assert pt.throttle(bad, bad, 4) == 4


@pytest.mark.parametrize("total", [0, -1000])
def test_a_non_positive_total_is_unknown_not_empty(total):
    assert pt.throttle(5, total, 4) == 4


def test_a_fault_inside_the_function_returns_the_base():
    class Bomb(str):
        def strip(self):
            raise RuntimeError("boom")
    assert pt.throttle(Bomb("5"), 1000, 4) == 4
    assert pt.throttle(5, 1000, 4, override=Bomb("2")) == 4


@pytest.mark.parametrize("base", [None, 0, -2, True, "x", "", float("nan")])
def test_an_unusable_base_has_nothing_to_return_so_it_returns_the_minimum(base):
    assert pt.throttle(1000, 1000, base) == 1
    assert pt.throttle(0, 1000, base) == 1


def test_a_bad_high_water_mark_falls_back_to_the_default():
    for bad in ("0.5", 0.0, -1.0, 2.0, None, float("nan")):
        assert pt.throttle(250, 1000, 4, high=bad) == 2


def test_the_default_base_is_the_decompose_semaphore_it_advises():
    import decompose
    assert pt.DEFAULT_BASE == decompose.CONCURRENCY == 4


# ---- where the numbers come from -----------------------------------------------------------

def test_the_user_total_comes_from_the_header_then_the_env_var():
    h = {pt.BUDGET_HEADER: "9000"}
    assert pt.user_total(h, {pt.BUDGET_ENV: "5000"}) == (9000, "header")
    assert pt.user_total({}, {pt.BUDGET_ENV: "5000"}) == (5000, "env")
    assert pt.user_total(None, {}) == (None, None)


@pytest.mark.parametrize("bad", ["0", "-5", "abc", "", "1e6", "12.5", " "])
def test_a_garbage_user_total_is_not_a_budget(bad):
    assert pt.user_total({pt.BUDGET_HEADER: bad}, {pt.BUDGET_ENV: bad}) == (None, None)
    assert pt.resolve_budget(headers={pt.BUDGET_HEADER: bad}, env={pt.BUDGET_ENV: bad}, spent=1) is None


def test_remaining_prefers_an_argument_then_a_header_then_total_minus_spent():
    h = {pt.BUDGET_HEADER: "1000", pt.REMAINING_HEADER: "300"}
    b = pt.resolve_budget(remaining=111, headers=h, env={}, spent=50)
    assert (b.remaining, b.total, b.remaining_from, b.total_from) == (111, 1000, "arg", "header")
    b = pt.resolve_budget(headers=h, env={}, spent=50)
    assert (b.remaining, b.remaining_from) == (300, "header")
    b = pt.resolve_budget(headers={pt.BUDGET_HEADER: "1000"}, env={}, spent=250)
    assert (b.remaining, b.total, b.remaining_from) == (750, 1000, "total_minus_spent")
    b = pt.resolve_budget(total=400, remaining=100, headers=h, env={})
    assert (b.total, b.total_from) == (400, "arg")


def test_without_a_spent_figure_a_total_alone_is_an_unknown_budget():
    assert pt.resolve_budget(headers={pt.BUDGET_HEADER: "1000"}, env={}) is None
    assert pt.resolve_budget(env={pt.BUDGET_ENV: "1000"}, spent=-1) is None
    assert pt.advise(headers={pt.BUDGET_HEADER: "1000"}, env={}).width == pt.DEFAULT_BASE


def test_overspent_is_zero_remaining_never_negative():
    b = pt.resolve_budget(headers={pt.BUDGET_HEADER: "1000"}, env={}, spent=5000)
    assert b.remaining == 0
    assert pt.advise(headers={pt.BUDGET_HEADER: "1000"}, env={}, spent=5000).width == 1


def test_advise_resolves_the_base_the_override_and_the_budget():
    assert pt.advise(env={}).width == 4
    assert pt.advise(env={pt.BASE_ENV: "6"}).base == 6
    assert pt.advise(base=3, env={pt.BASE_ENV: "6"}).base == 3
    low = pt.advise(base=8, remaining=50, total=1000, env={})          # 8 * 0.05 / 0.5 = 0.8 -> 1
    assert (low.width, low.lowered, low.frac, low.overridden) == (1, True, 0.05, False)
    assert pt.advise(base=8, remaining=100, total=1000, env={}).width == 2    # 8 * 0.1 / 0.5 = 1.6 -> 2
    ov = pt.advise(base=8, remaining=50, total=1000, headers={pt.WIDTH_HEADER: "5"}, env={})
    assert (ov.width, ov.overridden) == (5, True)
    ignored = pt.advise(base=8, remaining=50, total=1000, headers={pt.WIDTH_HEADER: "zero"}, env={})
    assert (ignored.width, ignored.overridden) == (1, False)
