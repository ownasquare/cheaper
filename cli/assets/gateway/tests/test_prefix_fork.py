"""prefix_fork: a shadow-only observer of heads shared across sessions and agents.

Every expected value is worked out by hand from the fixture, not copied from the module's output.
The fixture head is `system_blocks(3000)` plus one tool: about 900 estimated tokens, above the
512-token minimum of the default model, so it is eligible. `T0` is an arbitrary clock.
"""

import copy
import json

import pytest

import cache_prefix as cp
import layer_kit as lk
import prefix_fork as pf
from layer_fixtures import blk, system_blocks, tool, turns

MODEL = "claude-sonnet-5-5"
CC = {"type": "ephemeral"}
T0 = 1000.0


def marked(system=None):
    """A system list whose last block carries the breakpoint, as a caching client sends it."""
    s = list(system or system_blocks(3000))
    s[-1] = {**s[-1], "cache_control": dict(CC)}
    return s


def body(system=None, tools=None, **kw):
    return turns(1, system=system if system is not None else system_blocks(3000),
                 tools=tools if tools is not None else [tool()], **kw)


def see(reg, b, session, now, **kw):
    sink = lk.MemorySink()
    out, ctx = pf.pre_forward(b, session=session, mode="shadow", registry=reg, sink=sink,
                              now=now, **kw)
    return out, ctx, sink


def cls_of(reg, b, session, now, **kw):
    return see(reg, b, session, now, **kw)[1].cls


def test_off_and_unknown_modes_do_nothing():
    reg, b = pf.PrefixRegistry(), body()
    for mode in ("off", "bogus", None):
        sink = lk.MemorySink()
        out, ctx = pf.pre_forward(b, session="s", mode=mode, registry=reg, sink=sink, env={},
                                  now=T0)
        assert out is b and ctx is None and sink.events == [] and len(reg) == 0
    assert reg.report()["first_sightings"] == 0


def test_byte_identical_head_across_two_sessions_is_shared():
    reg = pf.PrefixRegistry()
    assert cls_of(reg, body(system=marked()), "s1", T0) == pf.FIRST
    assert cls_of(reg, body(system=marked()), "s2", T0 + 10) == pf.CAPTURED
    r = reg.report()
    assert r["first_sightings"] == 2 and r["heads_tracked"] == 1
    assert r["by_class"][pf.CAPTURED]["n"] == 1 and r["shared_share"] == 0.5
    assert r["shared_token_share"] == 0.5          # both heads are the same size


def test_a_one_byte_difference_is_not_shared():
    reg = pf.PrefixRegistry()
    a = system_blocks(3000)
    b = [blk(a[0]["text"] + "!")]                  # one byte longer
    assert cls_of(reg, body(system=marked(a)), "s1", T0) == pf.FIRST
    assert cls_of(reg, body(system=marked(b)), "s2", T0 + 10) == pf.FIRST
    r = reg.report()
    assert r["heads_tracked"] == 2 and r["shared_share"] == 0.0


def test_a_changed_tool_is_not_shared():
    reg = pf.PrefixRegistry()
    assert cls_of(reg, body(tools=[tool("a")]), "s1", T0) == pf.FIRST
    assert cls_of(reg, body(tools=[tool("b")]), "s2", T0 + 10) == pf.FIRST


def test_cache_control_placement_does_not_change_identity():
    plain, on_sys = body(), body(system=marked())
    on_tool = body(tools=[{**tool(), "cache_control": dict(CC)}])
    fps = [pf.fingerprint(b) for b in (plain, on_sys, on_tool)]
    assert len({f.head for f in fps}) == 1 and len({f.tools for f in fps}) == 1
    assert [f.marks for f in fps] == [(), (1,), (0,)]   # tool is segment 0, the system block 1
    # ... while the content itself does move it.
    other = pf.fingerprint(body(tools=[tool("other")]))
    assert other.head != fps[0].head and other.tools != fps[0].tools


def test_the_tools_prefix_is_kept_apart_from_the_system():
    a = pf.fingerprint(body(system=system_blocks(3000)))
    b = pf.fingerprint(body(system=system_blocks(3500)))
    assert a.tools == b.tools and a.head != b.head and a.n_tools == 1


def test_shadow_and_on_leave_the_body_untouched():
    for mode in ("shadow", "on"):
        reg, b = pf.PrefixRegistry(), body(system=marked())
        before = copy.deepcopy(b)
        pf.pre_forward(b, session="s1", mode=mode, registry=reg, now=T0)
        out, ctx = pf.pre_forward(b, session="s2", mode=mode, registry=reg, now=T0 + 10)
        assert out is b and b == before and ctx.cls == pf.CAPTURED
        assert reg.counts.get("on_unsupported", 0) == (2 if mode == "on" else 0)


def test_a_fault_is_swallowed_and_counted(monkeypatch):
    reg, b = pf.PrefixRegistry(), body()

    def boom(*a, **k):
        raise RuntimeError("synthetic")

    monkeypatch.setattr(cp, "analyze", boom)
    sink = lk.MemorySink()
    out, ctx = pf.pre_forward(b, session="s1", mode="shadow", registry=reg, sink=sink, now=T0)
    assert out is b and ctx is None
    assert sink.events[0].reason == "error:RuntimeError" and reg.counts["error"] == 1


def test_a_failing_sink_cannot_break_the_request():
    class Bad:
        def record(self, ev):
            raise OSError("disk full")

    b = body()
    out, ctx = pf.pre_forward(b, session="s", mode="shadow", registry=pf.PrefixRegistry(),
                              sink=Bad(), now=T0)
    assert out is b and ctx.cls == pf.FIRST


# ------------------------------------------------------------------ live peers and time


def test_a_peer_exactly_at_the_ttl_is_live_and_one_past_it_is_gone():
    a, b = pf.PrefixRegistry(), pf.PrefixRegistry()
    for reg, late, want in ((a, T0 + 300.0, pf.CAPTURED), (b, T0 + 300.5, pf.FIRST)):
        cls_of(reg, body(system=marked()), "s1", T0)
        assert cls_of(reg, body(system=marked()), "s2", late) == want


def test_a_peer_younger_than_the_availability_guard_is_parallel_not_shared():
    a, b = pf.PrefixRegistry(), pf.PrefixRegistry()
    for reg, gap, want in ((a, 4.9, pf.PARALLEL), (b, 5.0, pf.CAPTURED)):
        cls_of(reg, body(system=marked()), "s1", T0)
        assert cls_of(reg, body(system=marked()), "s2", T0 + gap) == want


def test_an_own_repeat_is_hoists_case_and_refreshes_the_ttl():
    reg = pf.PrefixRegistry()
    assert cls_of(reg, body(system=marked()), "s1", T0) == pf.FIRST
    assert cls_of(reg, body(system=marked()), "s1", T0 + 250) == pf.OWN_REPEAT
    # s1's last sighting was at T0+250, so at T0+500 it is 250 s old: live.
    assert cls_of(reg, body(system=marked()), "s2", T0 + 500) == pf.CAPTURED
    r = reg.report()
    assert r["first_sightings"] == 2 and r["by_class"][pf.OWN_REPEAT]["n"] == 1


# ------------------------------------------------------------ what the peer and we marked


def test_an_unmarked_client_beside_a_marked_peer_would_align():
    reg = pf.PrefixRegistry()
    cls_of(reg, body(system=marked()), "s1", T0)
    out, ctx, sink = see(reg, body(), "s2", T0 + 10)
    h = pf.fingerprint(body()).head_tokens
    ev = sink.events[0]
    assert ctx.cls == pf.WOULD_ALIGN and ev.action == "shadow" and ev.applied is False
    assert ev.est_tokens_avoided is None                  # shadow never claims a saving
    assert ev.detail["hypothetical_tokens"] == int(round(0.9 * h))
    assert ev.detail["hypothetical_floor_tokens"] == -int(round(0.25 * h))


def test_a_client_with_its_own_breakpoints_stands_down():
    reg = pf.PrefixRegistry()
    cls_of(reg, body(system=marked()), "s1", T0)
    b = body()
    last = b["messages"][-1]["content"][-1]
    b["messages"][-1]["content"][-1] = {**last, "cache_control": dict(CC)}
    assert cls_of(reg, b, "s2", T0 + 10) == pf.CLIENT_BP


def test_marks_at_different_head_positions_are_a_layout_mismatch():
    reg = pf.PrefixRegistry()
    cls_of(reg, body(system=marked()), "s1", T0)                       # marks segment 1
    t = [{**tool(), "cache_control": dict(CC)}]
    assert cls_of(reg, body(tools=t), "s2", T0 + 10) == pf.MISMATCH   # marks segment 0


def test_two_unmarked_heads_share_no_entry():
    reg = pf.PrefixRegistry()
    cls_of(reg, body(), "s1", T0)
    assert cls_of(reg, body(), "s2", T0 + 10) == pf.UNMARKED


def test_another_model_or_other_cache_knobs_are_not_shared():
    reg = pf.PrefixRegistry()
    cls_of(reg, body(system=marked()), "s1", T0)
    assert cls_of(reg, body(system=marked(), model="claude-haiku-5-5"), "s2", T0 + 10) == pf.OTHER_MODEL
    b = body(system=marked())
    b["thinking"] = {"type": "enabled", "budget_tokens": 1024}
    assert cls_of(reg, b, "s3", T0 + 20) == pf.OTHER_KNOBS
    c = body(system=marked())
    c["output_config"] = {"effort": "high"}
    assert cls_of(reg, c, "s4", T0 + 30) == pf.OTHER_KNOBS


# --------------------------------------------------------------- scope and eligibility


def test_an_empty_scope_is_never_a_session():
    reg = pf.PrefixRegistry()
    out, ctx = pf.pre_forward(body(), mode="shadow", registry=reg, headers={}, now=T0)
    assert ctx is None and reg.skipped["no_session"] == 1 and len(reg) == 0


def test_the_scope_comes_from_the_claude_code_headers_and_agents_are_distinct_parties():
    assert pf.scope_from_headers({"x-session-id": "g", "x-claude-code-session-id": "c"}) == ("g", "")
    assert pf.scope_from_headers({"X-Claude-Code-Session-Id": "c",
                                  "X-Claude-Code-Agent-Id": "a1"}) == ("c", "a1")
    assert pf.scope_from_headers(None) == ("", "")
    reg = pf.PrefixRegistry()
    h = lambda agent: {"x-claude-code-session-id": "c", "x-claude-code-agent-id": agent}
    kw = dict(mode="shadow", registry=reg)
    assert pf.pre_forward(body(system=marked()), headers=h("a1"), now=T0, **kw)[1].cls == pf.FIRST
    assert pf.pre_forward(body(system=marked()), headers=h("a2"), now=T0 + 10, **kw)[1].cls == pf.CAPTURED
    assert pf.pre_forward(body(system=marked()), headers=h("a2"), now=T0 + 20, **kw)[1].cls == pf.OWN_REPEAT


def test_requests_that_cannot_be_observed_are_skipped_with_a_reason():
    reg = pf.PrefixRegistry()
    kw = dict(session="s", mode="shadow", registry=reg, now=T0)
    assert pf.pre_forward(body(), provider="openai", **kw)[1] is None
    notbody = "not a dict"
    assert pf.pre_forward(notbody, **kw)[0] is notbody
    assert pf.pre_forward(turns(1), **kw)[1] is None                       # no tools, no system
    small = body(system=system_blocks(100), model="claude-opus-4-6")        # 4,096 minimum
    assert pf.pre_forward(small, **kw)[1] is None
    assert reg.skipped == {"provider": 1, "shape": 1, "no_head": 1, "below_min_cacheable": 1}
    assert len(reg) == 0


def test_a_string_system_prompt_has_a_stable_identity_and_no_marks():
    a = pf.fingerprint(body(system="You are careful. " * 300))
    b = pf.fingerprint(body(system="You are careful. " * 300))
    assert a.head == b.head and a.marks == () and a.head_segments == 2


# ------------------------------------------------------------------- the net estimate


def test_the_net_estimate_is_a_ceiling_a_floor_and_a_break_even_never_a_guess():
    reg = pf.PrefixRegistry()
    reg.tally(pf.WOULD_ALIGN, 1000)
    reg.tally(pf.WOULD_ALIGN, 1000)                  # 2,000 head tokens that a marker could read
    r = reg.report()
    assert r["ceiling_tokens"] == 1800 and r["floor_tokens"] == -500       # 0.9 x and -0.25 x
    assert r["break_even_hit_rate"] == 0.2174 and r["net_estimate_tokens"] is None
    assert reg.net_estimate(1.0) == 1800 and reg.net_estimate(0.0) == -500
    assert reg.net_estimate(0.5) == 650                                     # 900 - 250
    assert abs(reg.net_estimate(pf.BREAK_EVEN)) <= 1                        # pays from 21.7%
    for bad in (None, -0.1, 1.1, True):
        assert reg.net_estimate(bad) is None
    assert "break-even" in r["est_basis"] and "floor" in r["est_basis"]


def test_no_event_ever_claims_a_saving_in_shadow():
    reg = pf.PrefixRegistry()
    sink = lk.MemorySink()
    for i, b in enumerate((body(system=marked()), body(), body(system=marked()))):
        pf.pre_forward(b, session="s%d" % i, mode="shadow", registry=reg, sink=sink, now=T0 + 10 * i)
    assert len(sink.events) == 3
    assert all(e.est_tokens_avoided is None and e.applied is False for e in sink.events)


# ----------------------------------------------------------- what the provider reported


def test_the_provider_outcome_is_counted_against_the_head_size():
    reg = pf.PrefixRegistry()
    ctx = pf.Ctx("shadow", "s", pf.CAPTURED, 1000)
    sink = lk.MemorySink()
    for rd in (800, 799, None, 1000):             # >= 0.8 x 1000 reads; 799 does not
        pf.post_usage(ctx, {"cache_read": rd, "cache_create_5m": 0, "input_tokens": 5},
                      sink=sink, registry=reg)
    pf.post_usage(ctx, "not usage", registry=reg)       # ignored
    pf.post_usage(None, {"cache_read": 1}, registry=reg)
    assert reg.report()["outcomes"][pf.CAPTURED] == {"read": 2, "not_read": 1, "unknown": 1}
    assert reg.report()["provider_already_read_share_when_captured"] == round(2 / 3, 4)
    ev = sink.events[0]
    assert ev.action == "observe" and ev.est_tokens_avoided is None
    assert ev.observed == {"cache_read": 800, "cache_create_5m": 0, "cache_create_1h": None,
                           "input_tokens": 5}
    assert ev.detail["outcome"] == "read" and sink.events[1].detail["outcome"] == "not_read"


# ------------------------------------------------------------------ bounds and privacy


def test_the_registry_is_bounded_in_heads_and_in_parties():
    reg = pf.PrefixRegistry(max_heads=3, max_parties=2)
    for i in range(10):
        cls_of(reg, body(tools=[tool("t%d" % i)]), "s%d" % i, T0 + i)
    assert len(reg) == 3
    for i in range(5):
        cls_of(reg, body(tools=[tool("same")]), "p%d" % i, T0 + 100 + i)
    assert len(reg) == 3 and all(len(v) <= 2 for v in reg._heads.values())
    assert reg.report()["heads_tracked"] == 3


def test_no_prompt_text_is_kept_anywhere():
    marker = "ZXQ-PRIVATE-PROMPT-TEXT"
    reg, sink = pf.PrefixRegistry(), lk.MemorySink()
    sysb = [blk(marker + " " + "rule " * 600)]
    for i in range(3):
        b = body(system=marked(sysb))
        b["messages"][-1]["content"][0] = blk(marker + " the user turn")
        out, ctx = pf.pre_forward(b, session="s%d" % i, mode="shadow", registry=reg, sink=sink,
                                  now=T0 + 10 * i)
        pf.post_usage(ctx, {"cache_read": 5}, sink=sink, registry=reg)
    assert marker in json.dumps(b)                                     # the control: it is there
    kept = [json.dumps(reg.report()), repr(reg._heads), repr(vars(reg)),
            json.dumps([e.to_dict() for e in sink.events], default=str)]
    assert len(sink.events) == 6 and not any(marker in k for k in kept)


def test_a_large_request_stays_far_inside_the_latency_budget():
    reg = pf.PrefixRegistry()
    big = body(system=marked(), chunk=700_000)          # about 2 MB of messages after the head
    assert sum(len(json.dumps(m)) for m in big["messages"]) > 1_900_000
    for i in range(30):
        pf.pre_forward(big, session="s%d" % i, mode="shadow", registry=reg, now=T0 + i)
    p95 = reg.report()["overhead_p95_ms"]
    assert p95 is not None and p95 < lk.LATENCY_BUDGET_MS / 4     # only the head is digested


# ------------------------------------------------------------------ the kill switches


def test_the_layer_name_is_registered_and_the_kill_switches_reach_it():
    assert "prefix_fork" in lk.LAYERS
    on = {"CHEAPER_LAYER_PREFIX_FORK": "shadow"}
    assert lk.layer_mode(pf.LAYER, env=on) == "shadow"
    assert lk.layer_mode(pf.LAYER, headers={"x-cheaper-layers-off": "prefix_fork"}, env=on) == "off"
    assert lk.layer_mode(pf.LAYER, env={**on, "CHEAPER_LAYERS_DISABLE": "1"}) == "off"
    reg = pf.PrefixRegistry()
    out, ctx = pf.pre_forward(body(), session="s", registry=reg, env=on, now=T0)
    assert out is not None and ctx.mode == "shadow" and len(reg) == 1
    off = pf.pre_forward(body(), session="s2", registry=reg, env={}, now=T0)
    assert off[1] is None and len(reg) == 1                    # off by default: nothing recorded


def test_only_the_head_is_digested_never_the_messages(monkeypatch):
    seen = []
    real = cp.analyze

    def spy(b):
        seen.append(sorted(b))
        return real(b)

    monkeypatch.setattr(cp, "analyze", spy)
    pf.fingerprint(body(system=marked()))
    assert seen == [["system", "tools"]]            # the 1,000s of message blocks are never read
