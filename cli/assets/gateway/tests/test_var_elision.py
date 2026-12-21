"""var_elision: an unchanged state block is replaced by a pointer to its earlier full copy, and nothing else moves.

The behavioural cases live in var_elision_cases.py so the mutation check can run the same cases against broken copies.
The properties worth pinning are the negative ones: the first copy and every earlier turn stay byte for byte, a changed
block is sent in full, and a replay on the next call is identical to what the provider cached on the last.
"""

import time

import pytest

import layer_kit as lk
import var_elision as ve
import var_elision_cases as vc

REAL_LAYERS = lk.LAYERS


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    """The name is added to layer_kit.LAYERS in the last commit; until then the tests register it themselves."""
    if ve.LAYER not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + (ve.LAYER,))


@pytest.mark.parametrize("case", vc.CASES, ids=lambda f: f.__name__)
def test_case(case):
    case(ve)


def test_the_case_list_is_not_empty():
    assert len(vc.CASES) >= 25          # an empty parametrisation would pass over nothing


def test_the_whole_history_is_scanned_inside_the_latency_budget():
    """A 1.8 MB conversation with a repeated state dump every fifth step: the layer's own overhead per call."""
    ve.reset()
    big = vc.state("big", n=330)                                  # about 15 KB
    steps = [big if i % 5 == 4 else vc.state(str(i), n=330) for i in range(120)]
    total = sum(len(s) for s in steps)
    assert total > 1_700_000
    times, out = [], None
    for k in range(100, 121):
        b = vc.convo(steps[:k])
        t = time.perf_counter()
        out, ctx = ve.pre_forward(b, session="lat", env=vc.ON)
        times.append((time.perf_counter() - t) * 1000.0)
    assert ctx.applied and ctx.plan.scan.elisions                  # it did real work
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS, (lk.p95(times), max(times))


def test_the_name_is_registered_off_by_default_and_not_wired():
    import features
    assert ve.LAYER in REAL_LAYERS          # read at import, before the autouse fixture can add the name
    assert lk.layer_mode(ve.LAYER, None, {}) == "off"
    rows = [f for f in features.FEATURES if f.id == ve.LAYER]
    assert len(rows) == 1 and rows[0].wired is False and rows[0].env == "CHEAPER_LAYER_VAR_ELISION"
    assert rows[0].default == "off" and "shadow" in rows[0].states


def test_off_costs_one_env_read_and_no_state():
    ve.reset()
    b = vc.convo([vc.state(), vc.state()])
    out, ctx = ve.pre_forward(b, session="s", env={})
    assert out is b and ctx is None and not ve._SESS and ve.snapshot().get("requests") is None
