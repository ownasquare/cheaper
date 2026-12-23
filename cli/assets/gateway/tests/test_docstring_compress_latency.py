"""docstring_compress, latency: spec section 8 allows 200 ms at p95 on the critical path.

The honest worst case is a COLD memo over a WHOLE history: the first request after a gateway
restart in a long session. A warm single block says nothing about it, so this builds eight
distinct 20 KB files and times the cold request, then the warm one."""

import time

import pytest

import docstring_compress as dc
import layer_kit as lk
from ci_budget import latency_budget_ms
from docstring_fixtures import body, listing

ON = {"CHEAPER_LAYER_DOCSTRING_COMPRESS": "on"}


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    if dc.LAYER not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + (dc.LAYER,))
    dc._SEEN.clear()


def source(tag: str, n: int = 50) -> str:
    return "\n".join(f'''def fn_{tag}_{i}(a, b):
    """Compute the {tag} value number {i} for the pair.

    Walks both inputs once and combines them with a stable ordering so snapshots
    stay comparable between releases of the toolkit and between machines.
    The result is a plain tuple.
    """
    total = a + b + {i}
    return (total, a, b)
''' for i in range(n))


def history(files: int = 8) -> dict:
    msgs = [{"role": "user", "content": "Fix the layout bug."}]
    for k in range(files):
        msgs += [{"role": "assistant", "content": [{"type": "tool_use", "id": f"t{k}", "name": "Read",
                                                    "input": {"file_path": f"/r/app/mod{k}.py"}}]},
                 {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{k}",
                                               "content": listing(source(f"m{k}"))}]}]
    return body(msgs)


def ms(fn) -> float:
    t = time.perf_counter()
    fn()
    return (time.perf_counter() - t) * 1000


def test_a_cold_memo_over_a_whole_history_stays_inside_the_latency_budget():
    b = history()
    cold = []
    for _ in range(5):
        dc._SEEN.clear()
        cold.append(ms(lambda: dc.pre_forward(b, env=ON, memo=dc.Memo())))
    assert lk.p95(cold) < latency_budget_ms(), cold


def test_a_warm_request_costs_a_small_fraction_of_a_cold_one():
    b, memo = history(), dc.Memo()
    first = ms(lambda: dc.pre_forward(b, env=ON, memo=memo))
    warm = min(ms(lambda: dc.pre_forward(b, env=ON, memo=memo)) for _ in range(5))
    assert warm < first / 3 and warm < 25, (first, warm)


def test_the_off_path_is_one_env_read():
    b = history()
    assert min(ms(lambda: dc.pre_forward(b, env={})) for _ in range(5)) < 1.0


def test_a_block_over_the_size_cap_is_skipped_without_parsing():
    huge = "x = 1\n" * (dc.MAX_BLOCK_CHARS // 6 + 50)
    msgs = [{"role": "user", "content": "Fix it."},
            {"role": "assistant", "content": [{"type": "tool_use", "id": "t", "name": "Read",
                                               "input": {"file_path": "/r/a.py"}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": '"""' + huge}]}]
    assert ms(lambda: dc.pre_forward(body(msgs), env=ON, memo=dc.Memo())) < 20
