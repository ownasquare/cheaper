"""external_memory: where the block goes, what it never touches, and its size cap."""

import copy

import pytest

import external_memory as em
import layer_kit as lk
from memory_fixtures import (A, EARLY, ON, SHADOW, U, body, compacted, last_event, memory_block, register, run,
                             tool_use)


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    register(monkeypatch)
    yield
    em.reset_default_store()


def seeded():
    st = em.RamStore()
    run(body([*EARLY, U("go on")]), store=st)
    return st


def test_the_block_is_appended_to_the_last_user_turn_and_nothing_earlier_changes():
    st = seeded()
    b = compacted("update evict_lru in cache_prefix.py")
    b["system"], b["tools"] = [{"type": "text", "text": "sys"}], [{"name": "Read", "input_schema": {}}]
    snap = copy.deepcopy(b)
    out, ctx, sink, _ = run(b, store=st)
    assert b == snap                                                   # the caller's body is untouched
    assert out is not b and out["system"] is b["system"] and out["tools"] is b["tools"]
    for i in range(len(b["messages"]) - 1):
        assert out["messages"][i] is b["messages"][i]
    assert out["messages"][-1]["content"].startswith("update evict_lru in cache_prefix.py\n\n<cheaper-memory")
    assert out["messages"][-1]["content"].count("<cheaper-memory") == 1


def test_a_tool_result_turn_gets_a_text_block_after_the_tool_results():
    st = seeded()
    last = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "z", "content": "ok"}]}
    b = body([U("[summary]"), A("noted"), tool_use("z", "Read", file_path="cache_prefix.py"), last])
    out, ctx, sink, _ = run(b, store=st)
    blocks = out["messages"][-1]["content"]
    assert blocks[0]["type"] == "tool_result" and blocks[-1]["type"] == "text" and ctx.applied


def test_shadow_decides_and_records_but_never_changes_the_request():
    st = em.RamStore()
    run(body([*EARLY, U("go on")]), env=SHADOW, store=st)
    b = compacted("update evict_lru in cache_prefix.py")
    out, ctx, sink, _ = run(b, env=SHADOW, store=st)
    ev = last_event(sink)
    assert out is b and ev.action == "shadow" and ev.applied is False
    assert ev.detail["would_spend_est"] > 0 and ev.detail["tokens_spent_est"] == 0


def test_an_unusable_last_turn_is_left_alone():
    st = seeded()
    b = body([U("[summary]"), A("noted"), {"role": "user", "content": {"type": "text", "text": "evict_lru"}}])
    out, ctx, sink, _ = run(b, store=st)
    assert out is b


def test_the_block_never_exceeds_its_cap_and_directives_are_all_or_nothing():
    st = em.RamStore()
    many = " ".join(f"Never use thing{i} in module{i}.py today." for i in range(60))
    run(body([U(many), A("noted"), U("go on")]), store=st)
    b = compacted("update module3.py")
    out, ctx, sink, _ = run(b, store=st, env={**ON, "CHEAPER_MEMORY_BLOCK_TOKENS": "120"})
    ev = last_event(sink)
    assert out is b and ev.reason == "pinned_over_budget" and ev.detail["pinned_complete"] is False
    out, ctx, sink, _ = run(b, store=st, env={**ON, "CHEAPER_MEMORY_BLOCK_TOKENS": "5000"})
    block = memory_block(out)
    assert all(f"thing{i} in module{i}.py" in block for i in range(60))
    assert lk.est_tokens(len(block)) <= 5000


def test_apply_to_appends_to_the_other_body_but_reads_the_callers_own():
    st = seeded()
    b = compacted("update evict_lru in cache_prefix.py")
    other = body([*b["messages"][:-1], U("update evict_lru in cache_prefix.py")], max_tokens=7)
    out, ctx, sink, _ = run(b, store=st, apply_to=other)
    assert out is not other and out["max_tokens"] == 7 and "I decided to use an LRU" in memory_block(out)
    assert b["messages"][-1]["content"] == "update evict_lru in cache_prefix.py"      # the caller's body is intact
    off, ctx_off, _s, _st = run(b, store=st, env={}, apply_to=other)
    assert off is other and ctx_off is None                                          # off hands `apply_to` back


def test_the_block_budget_setting_falls_back_to_the_default_when_invalid():
    for v in ("", "abc", "5", "99999999"):
        assert em._block_cap({"CHEAPER_MEMORY_BLOCK_TOKENS": v}) == em.DEFAULT_BLOCK_TOKENS
    assert em._block_cap({"CHEAPER_MEMORY_BLOCK_TOKENS": "800"}) == 800
