"""query_rewrite.net_estimate / post_usage: the saving, net of the cache effect.

Removed text is valued at the rate of the cache region its position falls in (read 0.1x, 5-minute
write 1.25x, 1-hour write 2x, fresh 1x), a suspected prefix break on an applied call is charged
1.15x the tokens that should have been read, and shadow never claims an avoided token. Every
expected number is derived below from the fixture's own character counts.
"""

import json

import layer_kit as lk
import pytest
import query_rewrite as qr
import rewrite_fixtures as rf
from rewrite_fixtures import SHADOW, body, chatty, run, user


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    rf.reset(monkeypatch)


def _usage(inp=0, read=0, w5=0, w1=0):
    return {"input_tokens": inp, "cache_read": read, "cache_create_5m": w5, "cache_create_1h": w1}


def _applied(session="sx"):
    out, ctx = run(body(user(chatty(1))), session=session)
    dump = lambda o: len(json.dumps(o, separators=(",", ":"), ensure_ascii=False))
    tot = dump({"model": "claude-sonnet-5-5", "max_tokens": 64}) + dump(out["messages"][0])
    return ctx, tot, ctx.blocks[0].chars_before - ctx.blocks[0].chars_after


@pytest.mark.parametrize("usage,rate", [
    (_usage(read=1000), 0.1),            # inside the cached prefix: the read rate
    (_usage(w5=1000), 1.25),             # inside the part being written
    (_usage(w1=1000), 2.0),              # written at the 1-hour rate
    (_usage(inp=1000), 1.0),             # fresh input
])
def test_the_net_estimate_uses_the_rate_of_the_region_the_text_sits_in(usage, rate):
    ctx, tot, removed = _applied()
    est = qr.net_estimate(ctx, usage, now=100.0)
    assert est["gain"] == round(removed * (1000 / tot) * rate)
    assert est["penalty"] == 0 and est["net"] == est["gain"] and est["break_suspected"] is False


def test_an_observe_event_carries_the_net_estimate_and_its_basis():
    sink = lk.MemorySink()
    out, ctx = run(body(user(chatty(1))), sink=sink, session="sy")
    qr.post_usage(ctx, _usage(read=1000), sink=sink, now=1.0)
    ev = sink.events[-1]
    assert ev.action == "observe" and ev.applied and ev.est_tokens_avoided > 0
    assert ev.est_basis and "net of cache effect" in ev.est_basis
    assert ev.observed["cache_read"] == 1000 and ev.detail["regions"] == {"read": 1}
    assert ev.to_dict()["est_tokens_avoided"] == ev.est_tokens_avoided


def test_a_suspected_prefix_break_on_an_applied_call_is_charged():
    ctx, _tot, _removed = _applied("sb")
    first = qr.net_estimate(ctx, _usage(read=2000), now=1000.0)
    second = qr.net_estimate(ctx, _usage(inp=900, read=100), now=1010.0)
    assert first["break_suspected"] is False
    assert second["break_suspected"] is True and second["missing_read_tokens"] == 1900
    assert second["penalty"] == round(1.15 * 1900) == 2185
    assert second["net"] == second["gain"] - 2185 and second["net"] < 0


def test_a_net_loss_is_a_negative_estimate_the_sink_can_book_as_spent():
    sink = lk.MemorySink()
    out, ctx = run(body(user(chatty(1))), sink=sink, session="sl")
    qr.post_usage(ctx, _usage(read=2000), sink=sink, now=1000.0)
    qr.post_usage(ctx, _usage(inp=900, read=100), sink=sink, now=1010.0)
    assert sink.events[-1].est_tokens_avoided < 0 and sink.events[-1].detail["break_suspected"] is True


def test_a_cold_cache_after_the_ttl_is_not_a_break():
    ctx, _tot, _removed = _applied("sc")
    qr.net_estimate(ctx, _usage(read=2000), now=1000.0)
    late = qr.net_estimate(ctx, _usage(inp=2000), now=1000.0 + qr.CACHE_TTL_S + 1)
    assert late["break_suspected"] is False and late["penalty"] == 0


def test_shadow_never_claims_an_avoided_token_and_never_pays_a_penalty():
    sink = lk.MemorySink()
    out, ctx = run(body(user(chatty(1))), env=SHADOW, sink=sink, session="sd")
    qr.net_estimate(ctx, _usage(read=2000), now=1000.0)
    qr.post_usage(ctx, _usage(inp=900, read=100), sink=sink, now=1010.0)
    ev = sink.events[-1]
    assert ev.action == "observe" and not ev.applied and ev.est_tokens_avoided is None
    assert ev.detail["break_suspected"] is True and ev.detail["penalty"] == 0
    assert "would_net_est" in ev.detail


def test_missing_or_partial_usage_records_nothing():
    sink = lk.MemorySink()
    out, ctx = run(body(user(chatty(1))), sink=sink)
    n = len(sink.events)
    for u in (None, {}, "x", {"input_tokens": 5}, {"input_tokens": None, "cache_read": 1},
              {"input_tokens": True, "cache_read": 1}, {"input_tokens": 0, "cache_read": 0}):
        qr.post_usage(ctx, u, sink=sink)
    qr.post_usage(None, _usage(read=5), sink=sink)
    assert len(sink.events) == n


def test_a_call_that_changed_nothing_has_nothing_to_account():
    sink = lk.MemorySink()
    out, ctx = run(body(user("hi")), sink=sink)
    qr.post_usage(ctx, _usage(read=1000), sink=sink)
    assert [e.action for e in sink.events] == ["skip:too_short"]


def test_the_estimate_counts_replayed_blocks_too():
    u0, u1 = chatty(1), chatty(2)
    run(body(user(u0)), session="sr")
    out, ctx = run(body(user(u0), {"role": "assistant", "content": "ok"}, user(u1)), session="sr")
    assert [b.replay for b in ctx.blocks] == [True, False]
    est = qr.net_estimate(ctx, _usage(read=3000), now=5.0)
    assert est["regions"] == {"read": 2} and est["gain"] > 0
