"""external_memory: session identity. One conversation's records must never reach another."""

import pytest

import external_memory as em
import layer_kit as lk
from memory_fixtures import A, CHATTER, EARLY, SHADOW, U, body, compacted, last_event, register, run


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    register(monkeypatch)
    yield
    em.reset_default_store()


def test_on_needs_a_client_sent_session_and_stores_nothing_without_one():
    b = compacted("update evict_lru in cache_prefix.py")
    out, ctx, sink, st = run(b, session="")
    assert out is b and last_event(sink).action == "skip:no_session" and st.sessions() == 0


def test_shadow_may_key_on_the_conversation_anchor_and_never_changes_the_request():
    st = em.RamStore()
    b1 = body([*EARLY, U("go on")])
    out, ctx, sink, _ = run(b1, env=SHADOW, session="", store=st)
    assert st.sessions() == 1 and out is b1 and ctx.key.startswith("a:")
    later = body([*EARLY, *CHATTER, U("update evict_lru in cache_prefix.py")])
    out, ctx, sink, _ = run(later, env=SHADOW, session="", store=st)
    assert out is later and st.sessions() == 1 and ctx.applied is False


def test_the_anchor_separates_conversations_with_the_same_opener():
    a = body([U("continue"), A("first reply one"), U("x")])
    c = body([U("continue"), A("a different first reply"), U("x")])
    ka = em.session_key("", a, allow_anchor=True)[0]
    kc = em.session_key("", c, allow_anchor=True)[0]
    assert ka and kc and ka != kc
    assert em.session_key("", body([U("continue")]), allow_anchor=True)[0] is None
    assert em.session_key("", a, allow_anchor=False) == (None, "no_session")


def test_the_raw_session_id_is_never_a_store_key():
    out, ctx, sink, st = run(body([*EARLY, U("go")]), session="my-secret-session-id")
    assert st.sessions() == 1
    assert all("my-secret-session-id" not in k for k in st._s)


def test_sessions_are_bounded_and_expire():
    st = em.RamStore()
    for i in range(em.MAX_SESSIONS + 8):
        run(body([*EARLY, U("go")]), session=f"s{i}", store=st)
    assert st.sessions() <= em.MAX_SESSIONS
    s = st.state("k", now=1000.0)
    assert st.state("k", now=1000.0 + em.SESSION_TTL_S + 1) is not s


def test_one_session_never_sees_anothers_records():
    st = em.RamStore()
    run(body([*EARLY, U("go")]), session="a", store=st)
    b = compacted("update evict_lru in cache_prefix.py")
    out, ctx, sink, _ = run(b, session="b", store=st)
    assert out is b and last_event(sink).action.startswith("skip:")


def test_the_layer_stands_down_when_thinking_is_requested_or_present_in_history():
    st = em.RamStore()
    b1 = body([*EARLY, U("go")], thinking={"type": "enabled", "budget_tokens": 2000})
    out, ctx, sink, _ = run(b1, store=st)
    assert out is b1 and last_event(sink).reason == "thinking" and st.sessions() == 0
    hist = A("x")
    hist["content"] = [{"type": "thinking", "thinking": "hmm", "signature": "s"}, {"type": "text", "text": "ok"}]
    b2 = body([U("a"), hist, U("go")])
    out, ctx, sink, _ = run(b2, store=st)
    assert out is b2 and last_event(sink).reason == "thinking" and st.sessions() == 0
