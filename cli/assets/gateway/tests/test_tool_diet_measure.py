"""scripts/tool_diet_measure.py: the grouping and the statistics, against a fake process table.

The live read (libproc, pgrep) is not exercised here: it needs a Claude app on a Mac. What is pinned is
the part that decides the answer: which session a helper process is charged to, and that an
unattributable or unreadable process is counted as such instead of being folded into a session."""

import importlib.util
import os

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "..", "..", "..", "..", "scripts", "tool_diet_measure.py")
spec = importlib.util.spec_from_file_location("tool_diet_measure", PATH)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

MB = m.MIB

# claude(1) -> node(2) -> npx(3) -> helper(4);  claude(10) -> helper(11);  stray(20) -> helper(21)
PPID = {2: 1, 3: 2, 4: 3, 11: 10, 21: 20, 1: 0, 10: 0, 20: 0}
COMM = {1: "claude", 2: "node", 3: "npx", 4: "node", 10: "claude", 11: "node", 20: "launchd", 21: "node"}
FP = {4: 100 * MB, 3: 20 * MB, 11: 50 * MB, 21: 70 * MB}


def lookup(table):
    return lambda pat: table.get(pat)


def test_a_helper_is_charged_to_the_claude_session_it_descends_from_through_its_parents():
    assert m.session_of(4, PPID, COMM) == 1
    assert m.session_of(11, PPID, COMM) == 10
    assert m.session_of(21, PPID, COMM) is None, "no claude ancestor: not attributable"
    assert m.session_of(99, PPID, COMM) is None


def test_a_parent_loop_cannot_hang_the_walk():
    assert m.session_of(5, {5: 6, 6: 5}, {5: "node", 6: "node"}) is None


def test_processes_of_one_session_add_up_and_two_sessions_stay_apart():
    r = m.measure([("h", "pat")], PPID, COMM, FP.get, lookup({"pat": [3, 4, 11]}))["h"]
    assert r["sessions"]["n"] == 2 and r["processes"] == 3 and r["unattributed"] == 0
    assert r["sessions"]["max_mb"] == 120.0 and r["sessions"]["min_mb"] == 50.0
    assert r["processes_per_session"]["max_mb"] == 2, "a count, in the same stats shape"
    assert r["total_mb"] == 170.0


def test_an_unattributable_process_is_counted_aside_not_added_to_any_session():
    r = m.measure([("h", "pat")], PPID, COMM, FP.get, lookup({"pat": [4, 21]}))["h"]
    assert r["unattributed"] == 1 and r["sessions"]["n"] == 1 and r["total_mb"] == 100.0


def test_a_process_whose_footprint_cannot_be_read_is_skipped_not_counted_as_zero():
    r = m.measure([("h", "pat")], PPID, COMM, {4: None, 11: 50 * MB}.get, lookup({"pat": [4, 11]}))["h"]
    assert r["sessions"]["n"] == 1 and r["sessions"]["median_mb"] == 50.0


def test_a_pgrep_that_failed_is_an_error_row_never_zero_sessions():
    r = m.measure([("h", "pat")], PPID, COMM, FP.get, lookup({"pat": None}))
    assert r["h"] == {"error": "pgrep unusable"}


def test_no_match_is_an_honest_empty_row():
    r = m.measure([("h", "pat")], PPID, COMM, FP.get, lookup({"pat": []}))["h"]
    assert r["processes"] == 0 and r["sessions"] is None


def test_the_share_of_a_session_uses_that_sessions_own_total():
    totals = {1: 400 * MB, 10: 100 * MB}
    r = m.measure([("h", "pat")], PPID, COMM, FP.get, lookup({"pat": [4, 11]}), totals.get)["h"]
    assert r["share_of_session_pct"]["min_mb"] == 25.0 and r["share_of_session_pct"]["max_mb"] == 50.0


def test_stats_of_nothing_is_none_and_the_median_is_a_median():
    assert m.stats([]) is None
    assert m.stats([1, 100, 3])["median_mb"] == 3


def test_the_script_only_reads_it_starts_and_signals_nothing():
    src = open(PATH, encoding="utf-8").read()
    for banned in ("os.kill", "signal.", "Popen", "terminate(", ".kill(", "ps ", '"ps"', "force_terminate"):
        assert banned not in src, banned
    assert src.count("subprocess.run") == 1 and '"pgrep"' in src
