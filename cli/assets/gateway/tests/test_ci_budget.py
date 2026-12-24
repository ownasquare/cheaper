"""The runner allowance is exactly the CI one, and nowhere else."""

import layer_kit as lk
from ci_budget import CI_SLOW_FACTOR, latency_budget_ms


def test_off_ci_the_budget_is_the_product_budget():
    for env in ({}, {"CI": ""}, {"CI": "false"}, {"CI": "0"}):
        assert latency_budget_ms(env) == lk.LATENCY_BUDGET_MS


def test_on_ci_the_budget_is_scaled_and_stays_bounded():
    for env in ({"CI": "true"}, {"CI": "1"}):
        assert latency_budget_ms(env) == lk.LATENCY_BUDGET_MS * CI_SLOW_FACTOR
    assert lk.LATENCY_BUDGET_MS < latency_budget_ms({"CI": "true"}) <= 600
