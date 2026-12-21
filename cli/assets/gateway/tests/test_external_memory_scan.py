"""external_memory: the watermark, the compaction case, and catching up on a long history."""

import pytest

import external_memory as em
from memory_fixtures import A, CHATTER, EARLY, U, body, compacted, register, run


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    register(monkeypatch)
    yield
    em.reset_default_store()


def test_the_watermark_reads_only_new_messages_and_a_compaction_keeps_the_old_records():
    st = em.RamStore()
    b = body([*EARLY, *CHATTER, U("go")])
    run(b, store=st)
    state = st.state(em.session_key("sess-1", b, allow_anchor=False)[0])
    assert state.wm == len(b["messages"])
    grown = body([*b["messages"], A("fine"), U("more")])
    changed = em.ingest(grown, state)
    assert state.wm == len(grown["messages"]) and state.scanned_chars < 40 and changed == []
    before = {r.id for r in state.records.values()}
    run(compacted("update evict_lru in cache_prefix.py"), store=st)
    assert before <= {r.id for r in state.records.values()}      # nothing from the dropped turns is lost


def test_a_long_history_is_caught_up_within_the_per_request_budget():
    msgs = []
    for i in range(30):
        msgs += [U(f"turn {i} " + "filler " * 5000 + f" Never use widget{i}."), A("ok")]
    b = body([*msgs, U("go")])
    state = em.SessionState()
    em.ingest(b, state, budget=100_000)
    assert state.partial and state.scanned_chars <= 100_000 + 40_000 and state.wm < len(b["messages"])
    for _ in range(40):
        if not state.partial:
            break
        em.ingest(b, state, budget=100_000)
    assert not state.partial
    have = " ".join(r.text for r in state.records.values() if r.kind == em.DIRECTIVE)
    assert all(f"widget{i}" in have for i in range(30))


def test_a_rewritten_history_is_rescanned_even_when_it_is_not_shorter():
    import memory_fixtures as mf
    st = em.RamStore()
    first = body([U("one"), A("two"), U("three"), A("four"), U("go")])
    run(first, store=st)
    assert st.state(em.session_key("sess-1", first, allow_anchor=False)[0]).wm == 5
    rewritten = body([U("Never touch the vault folder."), A("noted"), U("x"), A("y"), U("z"), A("w"), U("go")])
    run(rewritten, store=st)
    assert any("vault folder" in r.text for r in mf.kinds(st)["directive"])
