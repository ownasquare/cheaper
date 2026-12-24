"""A test that times something does not pay for the suite's heap (conftest `_latency_tests_do_not_time_the_suites_heap`)."""
from __future__ import annotations

import gc


def test_a_timing_test_runs_with_the_earlier_objects_set_aside():
    """p95"""
    assert gc.get_freeze_count() > 0 and gc.isenabled()


def test_any_other_test_runs_with_the_heap_as_it_is():
    assert gc.get_freeze_count() == 0
