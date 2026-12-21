"""error_template: known-answer tests. Each one names the line it pins; scripts/error_template_mutations.py breaks
those lines on a copy and requires the named test to go red."""

import json
import random

import pytest

import error_template as et
import layer_kit as lk

ON = {"CHEAPER_LAYER_ERROR_TEMPLATE": "on"}
SHADOW = {"CHEAPER_LAYER_ERROR_TEMPLATE": "shadow"}


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    et.reset_state()
    if et.LAYER not in lk.LAYERS:                                         # registration is the last commit
        monkeypatch.setattr(lk, "LAYERS", tuple(lk.LAYERS) + (et.LAYER,))
    yield
    et.reset_state()


def trace(host="a.example.com", rid="req-1001", ts="2026-12-21T10:00:01Z", frames=14):
    frame = '  File "/usr/lib/python3/site-packages/lib/mod_%d.py", line %d, in handler_%d\n    return call(arg)\n'
    return ("Traceback (most recent call last):\n" + "".join(frame % (i, 40 + i, i) for i in range(frames))
            + 'lib.errors.UpstreamError: request %s to host "%s" failed at %s: connection reset\n' % (rid, host, ts))


def res(tid, text, is_error=False, **kw):
    b = {"type": "tool_result", "tool_use_id": tid, "content": text, **kw}
    if is_error:
        b["is_error"] = True
    return b


def user(*blocks):
    return {"role": "user", "content": list(blocks)}


def asst(tid, name="Bash"):
    return {"role": "assistant", "content": [{"type": "tool_use", "id": tid, "name": name, "input": {"command": "run"}}]}


def body(*messages, **kw):
    return {"model": "claude-sonnet-5-5", "max_tokens": 1024, "messages": list(messages), **kw}


def family(n=4, **kw):
    """n results with ONE skeleton, three varying fields each (host, request id, timestamp)."""
    return [res("t%d" % i, trace("h%d.example.com" % i, "req-%d" % (2000 + i), "2026-12-21T10:00:%02dZ" % i), **kw)
            for i in range(n)]


def texts(b, mi=-1):
    return [blk["content"] for blk in b["messages"][mi]["content"]]


def test_a_repeated_error_is_shortened_and_a_unique_error_is_sent_in_full():
    uniq = res("u", "Traceback (most recent call last):\n" + "  File \"x.py\", line 1\n" * 40 + "KeyError: 'k'\n")
    b = body(user("go"), user(*family(4)[:3], uniq, family(5)[4]))
    new, ev = et.apply(b, env=ON, session="s", mode="on")
    got = texts(new)
    assert ev.applied and ev.action == "apply"
    assert got[0] == texts(b)[0] and got[1] == texts(b)[1]              # first and second: full
    assert got[2].startswith("[Same tool output as tool_result t0 above") and len(got[2]) < len(texts(b)[2]) / 3
    assert got[3] == uniq["content"] and got[4] == texts(b)[4]          # unique and newest: full


def test_the_reference_rebuilds_the_original_exactly():
    rnd = random.Random(7)
    for _ in range(40):
        a = trace("h%d.io" % rnd.randrange(999), "req-%d" % rnd.randrange(10 ** 5), "2026-12-21T1%d:00:00Z" % rnd.randrange(10))
        c = trace("h%d.io" % rnd.randrange(999), "req-%d" % rnd.randrange(10 ** 5), "2026-12-21T1%d:00:00Z" % rnd.randrange(10))
        ref, pairs = et.build_reference("t0", a, c)
        if ref is None:
            assert pairs in ("identical",)
        else:
            assert et.apply_pairs(a, pairs) == c and "t0" in ref


def test_two_occurrences_are_not_enough():
    f = family(2)
    b = body(user("go"), user(*f))
    new, ev = et.apply(b, env={**ON, et.ENV_KEEP_NEWEST: "0"}, session="s", mode="on")
    assert new is b and not ev.applied and ev.detail["skip:below_threshold"] == 2 and ev.detail["eligible"] == 2


def test_an_identical_result_is_left_to_tool_result_reuse():
    same = [res("t%d" % i, trace()) for i in range(4)]
    new, ev = et.apply(body(user("go"), user(*same)), env=ON, session="s", mode="on")
    assert not ev.applied and ev.detail.get("skip:identical", 0) >= 1


def history(n):
    """n earlier turns (assistant call, user result), each result one member of the family."""
    out = []
    for i in range(n):
        out += [asst("c%d" % i), user(res("t%d" % i, trace("h%d.example.com" % i, "req-%d" % (2000 + i), "2026-12-21T10:00:%02dZ" % i)))]
    return out


def sequential(n_prior=2, newest_is_error=False):
    newest = res("tN", trace("hN.example.com", "req-9999", "2026-12-21T11:00:00Z"), is_error=newest_is_error)
    return body(user("go"), *history(n_prior), asst("cN"), user(newest))


def test_the_newest_error_is_kept_in_full_by_default():
    b = sequential()
    new, ev = et.apply(b, env=ON, session="s", mode="on")
    assert new is b and not ev.applied and ev.detail["skip:keep_newest"] == 1


def test_policy_b_may_template_the_newest_error():
    env = {**ON, et.ENV_KEEP_NEWEST: "0"}
    new, ev = et.apply(sequential(), env=env, session="s", mode="on")
    assert ev.applied and texts(new)[0].startswith("[Same tool output as tool_result t0 above")


def test_an_is_error_result_on_the_latest_turn_is_skipped():
    env = {**ON, et.ENV_KEEP_NEWEST: "0"}
    new, ev = et.apply(sequential(newest_is_error=True), env=env, session="s", mode="on")
    assert not ev.applied and ev.detail["skip:is_error_latest"] == 1 and ev.detail["candidates"] == 1
    new2, ev2 = et.apply(sequential(newest_is_error=True), env={**env, et.ENV_SKIP_IS_ERROR: "0"}, session="s", mode="on")
    assert ev2.applied


def test_shadow_returns_the_same_object_and_counts_both_policies():
    b = body(user("go"), user(*family(5)))
    new, ev = et.apply(b, env=SHADOW, session="s", mode="shadow")
    assert new is b and ev.action == "shadow" and not ev.applied and ev.est_tokens_avoided is None
    assert ev.detail["would_template"] == 2 and ev.detail["candidates"] == 3 and ev.detail["candidate_est_tokens"] > 0
    assert len(et._MEMO._d) == 0                                         # shadow writes no memo


def test_a_resent_history_rewrites_to_the_same_bytes():
    r1 = body(user("go"), user(*family(5)))
    n1, _ = et.apply(r1, env=ON, session="s", mode="on")
    r2 = body(*r1["messages"], asst("c9"), user(res("tZ", trace("hZ.example.com", "req-777", "2026-12-21T12:00:00Z"))))
    n2, ev2 = et.apply(r2, env=ON, session="s", mode="on")
    assert json.dumps(n1["messages"]) == json.dumps(n2["messages"][:len(n1["messages"])])
    assert ev2.detail["memo_hits"] == 2                                  # t2, t3 rebuilt from the memo


def test_a_restart_leaves_history_in_full_and_never_rewrites_it():
    r1 = body(user("go"), user(*family(5)))
    et.apply(r1, env=ON, session="s", mode="on")
    et.reset_state()                                                      # a gateway restart forgets the memo
    r2 = body(*r1["messages"], asst("c9"), user(res("tZ", trace("hZ.example.com", "req-777", "2026-12-21T12:00:00Z"))))
    n2, ev2 = et.apply(r2, env=ON, session="s", mode="on")
    assert n2["messages"][:len(r1["messages"])] == r1["messages"] and ev2.detail["memo_hits"] == 0


def test_growing_histories_never_move_an_earlier_rewrite():
    rnd, templated = random.Random(3), {"1": 0, "0": 0}
    for policy in ("1", "0"):
        et.reset_state()
        env = {**ON, et.ENV_KEEP_NEWEST: policy}
        msgs, prev = [user("go")], None
        for k in range(10):
            blocks = [res("r%d_%d" % (k, j), trace("h%d.io" % rnd.randrange(50), "req-%d" % rnd.randrange(9999),
                                                   "2026-12-21T10:00:%02dZ" % rnd.randrange(60))) for j in range(rnd.randrange(1, 4))]
            msgs += [asst("c%d" % k), user(*blocks)]
            new, _ev = et.apply(body(*msgs), env=env, session="s", mode="on")
            cur = json.dumps(new["messages"])
            templated[policy] = cur.count("[Same tool output as")
            if prev is not None:
                assert cur.startswith(prev[:-1]), "an earlier rewrite moved (policy %s, turn %d)" % (policy, k)
            prev = cur
    assert templated["0"] >= 3                                            # the run exercised the rewrite at all


def test_the_kill_switches_turn_the_layer_off():
    b = body(user("go"), user(*family(5)))
    assert et.apply(b, env=ON)[1].mode == "on"                            # mode read from the environment
    for env, headers in (({**ON, "CHEAPER_LAYERS_DISABLE": "1"}, None), (ON, {"x-cheaper-layers-off": "error_template"}),
                         (ON, {"x-cheaper-layers-off": "all"}), ({}, None), ({"CHEAPER_LAYER_ERROR_TEMPLATE": "bogus"}, None)):
        new, ev = et.apply(b, env=env, headers=headers)
        assert new is b and ev is None
    assert et.apply(b, env=ON, headers={"x-cheaper-layers-off": "hoist"})[1].mode == "on"
    assert et.apply(b, env={"CHEAPER_LAYERS_DISABLE": "1"}, mode="on")[1] is None     # an explicit mode obeys them too
    assert et.apply(b, env={}, headers={"x-cheaper-layers-off": "error_template"}, mode="on")[1] is None


@pytest.mark.parametrize("bad", [None, {}, [], "x", {"model": "m"}, {"model": "m", "messages": "no"},
                                 {"model": "m", "messages": [None, 3, {"role": "user", "content": None},
                                                             {"role": "user", "content": [None, {"type": "tool_result"},
                                                                                           {"type": "tool_result", "tool_use_id": 5, "content": "x" * 900}]}]}])
def test_it_never_raises_on_a_malformed_body(bad):
    new, ev = et.apply(bad, env=ON, mode="on")
    assert new is bad


def test_an_internal_error_is_counted_and_never_raised(monkeypatch):
    monkeypatch.setattr(et, "_collect", lambda *a, **k: 1 / 0)
    b = body(user("go"), user(*family(5)))
    new, ev = et.apply(b, env=ON, mode="on")
    assert new is b and ev.action == "skip:error" and ev.detail == {"error": "ZeroDivisionError"}


def test_a_tool_use_and_every_other_turn_are_never_touched():
    b = body(user("go"), asst("a"), user(*family(5)), asst("z"), system=[{"type": "text", "text": "s"}], tools=[{"name": "Bash"}])
    before = json.dumps(b)
    new, ev = et.apply(b, env=ON, mode="on")
    assert ev.applied and json.dumps(b) == before                         # the caller's body is not mutated
    for i in (0, 1, 3):
        assert new["messages"][i] is b["messages"][i]
    assert new["system"] is b["system"] and new["tools"] is b["tools"]
    assert new["messages"][2] is not b["messages"][2]


def test_content_shapes_keep_their_cache_control_and_odd_shapes_are_left_alone():
    f = family(5)
    wrapped = [{**x, "content": [{"type": "text", "text": x["content"], "cache_control": {"type": "ephemeral"}}]} for x in f]
    new, ev = et.apply(body(user("go"), user(*wrapped)), env=ON, mode="on")
    inner = new["messages"][1]["content"][2]["content"][0]
    assert inner["cache_control"] == {"type": "ephemeral"} and inner["text"].startswith("[Same tool output")
    odd = [{**f[2], "content": [{"type": "text", "text": "a" * 700 + " Error"}, {"type": "image", "source": {}}]},
           {**f[3], "content": [{"type": "text", "text": f[3]["content"], "citations": []}]}]
    b = body(user("go"), user(f[0], f[1], *odd, f[4]))
    new, ev = et.apply(b, env=ON, mode="on")
    assert new is b and ev.detail["skip:shape"] == 2


def test_a_credential_shaped_block_is_never_rewritten():
    line = "Authorization: Bearer abcdefghijklmnop1234567890\n"
    sec = [res("s%d" % i, x["content"] + line) for i, x in enumerate(family(5))]
    new, ev = et.apply(body(user("go"), user(*sec)), env=ON, mode="on")
    assert not ev.applied and ev.detail["skip:credential_shaped"] == 5
    plain = [res("p%d" % i, x["content"] + "done\n") for i, x in enumerate(family(5))]
    assert et.apply(body(user("go"), user(*plain)), env=ON, mode="on")[1].applied     # the control: same shape, no secret


def test_the_event_carries_a_basis_and_no_text():
    sink = lk.MemorySink()
    new, ev = et.apply(body(user("go"), user(*family(5))), env=ON, mode="on", sink=sink)
    assert ev.est_tokens_avoided > 0 and ev.est_basis == et.BASIS and sink.events == [ev]
    dumped = json.dumps(ev.to_dict())
    for s in ("h2.example.com", "req-2002", "UpstreamError", "site-packages", "Traceback"):
        assert s not in dumped


def test_the_net_gate_keeps_a_rewrite_that_does_not_pay_for_itself_out(monkeypatch):
    b = body(user("go"), user(*family(5)))
    assert et.apply(b, env=ON, mode="on")[1].applied                      # the control
    monkeypatch.setattr(et, "MIN_NET_TOKENS", 10 ** 6)
    new, ev = et.apply(b, env=ON, mode="on")
    assert new is b and ev.detail["skip:below_net"] >= 1


def test_a_value_inside_another_field_is_not_reconstructable():
    a = "ValueError: step 1 of 10 failed in /a/b.py"
    c = "ValueError: step 2 of 10 failed in /a/b.py"
    assert et.build_reference("t", a, c) == (None, "not_reconstructable")
    assert et.build_reference("t", "Error: a 5 and 5", "Error: a 6 and 7") == (None, "ambiguous_fields")
    many = lambda k: "Error: " + " ".join(str(100 + i + k) for i in range(et.MAX_PAIRS + 1))
    assert et.build_reference("t", many(0), many(50)) == (None, "too_many_changes")


def test_blocks_past_the_char_budget_stay_literal(monkeypatch):
    monkeypatch.setattr(et, "CHAR_BUDGET", 3200)
    b = body(user("go"), user(*family(6)))
    new, ev = et.apply(b, env={**ON, et.ENV_KEEP_NEWEST: "0"}, mode="on")
    assert new is b and ev.detail["skip:char_budget"] >= 3


def test_a_body_with_context_management_stands_down():
    b = body(user("go"), user(*family(5)), context_management={"edits": [{"type": "clear_tool_uses_20250919"}]})
    new, ev = et.apply(b, env=ON, mode="on")
    assert new is b and ev.action == "skip:context_management"


def test_added_latency_stays_inside_the_budget_on_a_large_request():
    big = body(user("go"), *[user(*[res("b%d_%d" % (i, j), trace("h%d.io" % (i * 7 + j), "req-%d" % (i * 10 + j), "2026-12-21T10:00:%02dZ" % j, frames=40))
                                    for j in range(5)]) for i in range(10)])
    assert len(json.dumps(big)) > 150_000
    ms = []
    for _ in range(20):
        et.reset_state()                                                  # cold: nothing memoized
        ms.append(et.apply(big, env=ON, mode="shadow")[1].overhead_ms)
    assert lk.p95(ms) < lk.LATENCY_BUDGET_MS, ms
    for text in ("Error " + "a" * 59_000, "Error " + "a/" * 29_000, "Error " + "1 " * 29_000):
        t0 = lk.p95([et.apply(body(user("go"), user(res("x", text))), env=ON, mode="shadow")[1].overhead_ms])
        assert t0 < lk.LATENCY_BUDGET_MS


def test_a_block_over_the_length_cap_is_skipped():
    huge = res("big", "Error " + "x" * (et.MAX_BLOCK_CHARS + 10))
    new, ev = et.apply(body(user("go"), user(huge)), env=ON, mode="on")
    assert ev.detail["skip:too_long"] == 1 and ev.detail["eligible"] == 0


def test_thinking_in_play_stands_the_layer_down_and_is_counted():
    f = family(5)
    b1 = body(user("go"), user(*f), thinking={"type": "enabled", "budget_tokens": 2000})
    new, ev = et.apply(b1, env=ON, mode="on")
    assert new is b1 and ev.action == "skip:thinking_in_play" and ev.detail["would_template"] == 2
    assert ev.detail["thinking_in_play"] == 1 and len(et._MEMO._d) == 0
    hist = body(user("go"), {"role": "assistant", "content": [{"type": "thinking", "thinking": "t", "signature": "s"},
                                                               {"type": "text", "text": "x"}]}, user(*f))
    assert et.apply(hist, env=ON, mode="on")[0] is hist
    assert et.apply(b1, env={**ON, et.ENV_ALLOW_THINKING: "1"}, mode="on")[1].applied
    s = et.apply(b1, env=SHADOW, mode="shadow")[1]
    assert s.detail["thinking_in_play"] == 1 and s.detail["would_template"] == 2
    assert et.apply(body(user("go"), user(*f)), env=ON, mode="on")[1].detail["thinking_in_play"] == 0
