"""external_memory: errors are pinned; re-reading a history adds nothing; the scan is bounded."""

import time

import pytest

import external_memory as em
import layer_kit as lk
from memory_fixtures import U, A, body, kinds, last_event, register, run, tool_result, tool_use


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    register(monkeypatch)
    yield
    em.reset_default_store()


def test_errors_are_kept_flagged_or_by_signature():
    huge = "noise\n" * 5000 + "RuntimeError: the tail error\n"
    msgs = [tool_use("a", "Bash", path="run.sh"), tool_result("a", "FileNotFoundError: nope.py", is_error=True),
            tool_use("b", "Bash"), tool_result("b", huge),
            tool_use("c", "Bash"), tool_result("c", "all good, nothing wrong here\nexit 0"),
            tool_use("d", "Bash"), tool_result("d", "Traceback (most recent call last):\n  File x\nKeyError: 'k'"),
            tool_use("e", "Bash"), tool_result("e", "the sandbox refused that command", is_error=True),
            U("go")]
    out, ctx, sink, st = run(body(msgs))
    texts = [r.text for r in kinds(st)["error"]]
    assert any("the sandbox refused that command" in t for t in texts)     # flagged, with no signature
    assert any("FileNotFoundError: nope.py" in t for t in texts)
    assert any("RuntimeError: the tail error" in t for t in texts)
    assert any("KeyError: 'k'" in t for t in texts)
    assert not any("all good" in t for t in texts)
    assert "Traceback (most recent call last):" not in texts       # the bare header is not a record
    flagged = [r for r in kinds(st)["error"] if "nope.py" in r.text][0]
    assert "run.sh" in flagged.refs                                 # the tool call's path rides along


def test_reading_the_same_history_twice_adds_nothing_and_counts_each_tool_call_once():
    b = body([tool_use("t1", "Read", file_path="a/b.py"), tool_result("t1", "x"), U("go")])
    st = em.RamStore()
    run(b, store=st)
    n = sum(len(v) for v in kinds(st).values())
    run(b, store=st)
    state = st.state(em.session_key("sess-1", b, allow_anchor=False)[0])
    state.wm = 0                                                   # force a full re-read of the same history
    em.ingest(b, state)
    assert sum(len(v) for v in kinds(st).values()) == n
    assert [r.text for r in kinds(st)["file_summary"]] == ["a/b.py: read 1x (last at message 0)"]


def test_a_session_past_the_pinned_cap_is_flagged_and_stands_down_instead_of_going_incomplete():
    sentences = " ".join(f"Never use gadget{i} anywhere." for i in range(em.MAX_PINNED + 100))
    b = body([U("start here"), A("ok"), U(sentences), A("ok"), U("go")])
    out, ctx, sink, st = run(b)
    state = st.state(em.session_key("sess-1", b, allow_anchor=False)[0])
    assert state.pinned_overflow > 0
    assert sum(1 for r in state.records.values() if r.kind in em.PINNED) == em.MAX_PINNED
    assert last_event(sink).reason == "pinned_overflow" and last_event(sink).detail["pinned_complete"] is False


def test_one_giant_message_cannot_blow_the_scan_budget():
    b = body([U("Never do this. " * 400_000), A("ok"), U("go")])             # about 6 MB of text
    t0 = time.perf_counter()
    state = em.SessionState()
    em.ingest(b, state)
    assert (time.perf_counter() - t0) * 1000 < lk.LATENCY_BUDGET_MS
    assert state.scanned_chars <= 60_000 + 40        # the cap itself, not whatever the module now says


def test_an_identical_sentence_repeated_thousands_of_times_is_one_record_and_one_extraction(monkeypatch):
    calls = []
    real = em._mk
    monkeypatch.setattr(em, "_mk", lambda *a, **k: (calls.append(1), real(*a, **k))[1])
    out, ctx, sink, st = run(body([U("start"), A("ok"), U("Never do this. " * 3000), A("ok"), U("go")]))
    assert len([r for r in kinds(st)["directive"] if r.text == "Never do this."]) == 1
    assert len(calls) < 10
