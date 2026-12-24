"""Known-answer tests for ``scripts/depth_analysis.py``, the step-zero depth measurement.

Every expected value is computed by hand from the fixture below, not from the script's output.
The script reuses ``traffic_analysis``' reader and population rules, so those are covered by
``test_traffic_analysis.py``; here only run building, the new-input proxy and the beyond-depth
shares are checked.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import depth_analysis as da  # noqa: E402
import traffic_analysis as ta  # noqa: E402


def call(sess, ts_s, tin, out, sub=False, cost=(1.0, 0.0, 0.0, 0.0)):
    c = ta.Call()
    # Epoch milliseconds, as the store holds them; a ts of 0 would read as "no timestamp".
    c.sess, c.ts, c.id, c.sub = sess, (1_000_000 + ts_s) * 1000, f"{sess}-{ts_s}-{int(sub)}", sub
    c.tin, c.out, c.cost = tin, out, cost
    return c


def test_runs_split_on_the_gap_and_the_sub_agent_thread_is_its_own_run():
    calls = [call("A", 0, 1000, 10), call("A", 10, 1100, 10), call("A", 20, 1200, 10),
             call("A", 220, 1300, 10), call("A", 5, 900, 10, sub=True), call("", 30, 5, 5)]
    assert sorted(len(r) for r in da.build_runs(calls, 30)) == [1, 1, 3]   # 20 -> 220 is 200 s
    assert sorted(len(r) for r in da.build_runs(calls, 200)) == [1, 4]     # 200 s is not over 200
    assert sum(len(r) for r in da.build_runs(calls, 30)) == 5              # the call with no session


def test_new_input_is_growth_beyond_the_previous_answer_or_unknown():
    prev = call("A", 0, 1000, 50)
    assert da.new_input(prev, call("A", 5, 1400, 0)) == 350
    assert da.new_input(prev, call("A", 5, 1050, 0)) == 0
    assert da.new_input(prev, call("A", 5, 1000, 0)) is None              # a compaction or reorder


def _run_of_12():
    calls, tin = [], 1000
    for i in range(12):
        if i:
            tin += 100 + (50 if i % 2 else 500)          # odd rounds add 50 tokens, even add 500
        calls.append(call("S", i * 10, tin, 100))
    return calls


def test_beyond_depth_shares_and_the_small_result_proxy_match_the_hand_count():
    s = da.run_stats(_run_of_12(), 30)
    assert (s["runs"], s["calls_placed"]) == (1, 12)
    assert s["run_length"]["p50"] == 12 and s["run_length"]["single_call_runs_share"] == 0.0
    b3, b5, b10, b20 = (s["beyond_depth"][k] for k in ("3", "5", "10", "20"))
    assert (b3["calls"], b3["call_share"], b3["spend_share"]) == (9, 0.75, 0.75)       # indexes 3..11
    assert (b3["new_input_known"], b3["new_input_median_tokens"]) == (9, 50)
    assert (b3["small_result_calls"], b3["small_result_call_share"], b3["small_result_spend_share"]) == (
        5, 0.4167, 0.4167)                                                            # odd: 3,5,7,9,11
    assert (b5["calls"], b5["small_result_calls"], b5["small_result_call_share"]) == (7, 4, 0.3333)
    assert (b10["calls"], b10["small_result_calls"], b10["small_result_call_share"]) == (2, 1, 0.0833)
    assert (b20["calls"], b20["call_share"], b20["new_input_median_tokens"]) == (0, 0.0, None)


def test_an_empty_store_reports_zero_calls_and_does_not_raise(tmp_path):
    r = da.analyze(str(tmp_path), None, (30,))
    assert r["population"]["calls"] == 0 and r["by_gap"]["main"][0]["runs"] == 0
    assert "PROXIES" in da.render_summary(r)
