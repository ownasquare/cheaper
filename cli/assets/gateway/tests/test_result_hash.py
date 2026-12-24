"""`result_hash` against the concat-set spec, section 5, and the lane's acceptance list: the 100-token floor's exact
edge, a one-character difference, the reference's target, the kill switches, attribution under its own name through
`apply_more`, the latency bound and local-only memory. The behaviour already covered lives in test_tool_layers.py.
No pytest fixtures: every expected number is derived from the fixture."""

import math
import re

import layer_kit as lk
import more_layers
import result_hash as rh

MODEL = "claude-sonnet-4-5"
DUP = "".join("duplicated tool output row %04d with padding\n" % i for i in range(20))      # 900 chars
ON = {"CHEAPER_LAYER_RESULT_HASH": "on"}


def conv(*texts):
    """One assistant tool_use and one user tool_result per text; ids u1, u2, ..."""
    msgs = [{"role": "user", "content": "please do the task"}]
    for n, text in enumerate(texts, 1):
        i = "u%d" % n
        msgs.append({"role": "assistant", "content": [{"type": "tool_use", "id": i, "name": "Bash", "input": {"c": i}}]})
        msgs.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": i, "content": text}]})
    return {"model": MODEL, "max_tokens": 64, "messages": msgs}


def run(body, env=ON, headers=None, state=None, **kw):
    return rh.pre_forward(body, sink=lk.MemorySink(), env=env, headers=headers, model=MODEL, session="s1",
                          state=state or rh.State(), **kw)


def content(body, n):                                    # the result text of the n-th tool call
    return body["messages"][2 * n]["content"][0]["content"]


def test_the_floor_is_100_estimated_tokens_99_is_left_and_100_is_replaced():
    under, at = "x" * 346, "x" * 347                     # ceil(346/3.5)=99, ceil(347/3.5)=100
    assert (math.ceil(len(under) / 3.5), math.ceil(len(at) / 3.5)) == (99, 100)
    b = conv(under, under)
    assert run(b)[0] is b
    out, ctx = run(conv(at, at))
    assert ctx.plan.n_new == 1 and content(out, 2) == rh.reference_text("u1", 347)


def test_one_substituted_character_of_the_same_length_is_never_replaced():
    other = DUP[:-2] + "#" + DUP[-1]
    assert len(other) == len(DUP) and sum(a != b for a, b in zip(other, DUP)) == 1
    b = conv(DUP, other)
    out, ctx = run(b)
    assert out is b and ctx.plan.n_new == 0


def test_every_reference_names_an_earlier_result_that_is_still_full_in_the_same_request():
    st = rh.State()
    run(conv(DUP, DUP), state=st)
    out, ctx = run(conv(DUP, DUP, DUP), state=st)        # the second is history, the third is decided now
    assert ctx.plan.n_new == 1 and ctx.plan.n_hist == 1
    for n in (2, 3):
        ref = re.match(r"\[Cheaper: identical to the result of tool call (\S+) above \((\d+) characters\)", content(out, n))
        assert ref.group(1) == "u1" and int(ref.group(2)) == len(DUP)       # the first, never the second
    assert content(out, 1) == DUP


def test_both_request_level_kill_switches_turn_the_layer_off():
    assert content(run(conv(DUP, DUP))[0], 2) != DUP                        # the control: it rewrites
    for env, headers in ((dict(ON, CHEAPER_LAYERS_DISABLE="1"), None),
                         (ON, {"x-cheaper-layers-off": "result_hash"}), (ON, {"x-cheaper-layers-off": "all"}),
                         ({}, None)):
        b = conv(DUP, DUP)
        out, ctx = run(b, env=env, headers=headers)
        assert out is b and ctx is None


def test_a_non_anthropic_provider_stands_down():
    b = conv(DUP, DUP)
    out, ctx = run(b, provider="openai")
    assert out is b and ctx.plan.reason == "provider"


def test_past_the_scan_cap_the_request_is_skipped_whole():
    big = "y" * (rh.MAX_SCAN_CHARS // 2 + 1)
    b = conv(big, big)
    out, ctx = run(b)
    assert out is b and ctx.plan.reason == "too_large"


def test_the_store_keeps_no_result_text():
    st = rh.State()
    run(conv(DUP, DUP), state=st)
    kept = repr((st._ledger, st._stats, st._missed))
    assert len(st._ledger) == 1 and "duplicated tool output" not in kept     # only the last message's block is decided


def booked(env, usage):
    calls = []
    rh.ON_STATE.__init__()
    rh.SHADOW_STATE.__init__()
    out, _h, done = more_layers.apply_more(
        conv(DUP, DUP), {}, req_headers={}, session="s1", model=MODEL, env=env,
        record_event=lambda layer, **kw: calls.append((layer, kw)))
    before = list(calls)
    done(usage)
    return out, before, calls


def test_apply_more_books_the_saving_under_result_hash_only_after_a_successful_call():
    out, before, calls = booked(ON, {"status": 200, "usage_source": "body", "request_id": "r1"})
    ref = rh.reference_text("u1", len(DUP))
    assert content(out, 2) == ref and before == []
    assert [layer for layer, _ in calls] == ["result_hash"]
    kw = calls[0][1]
    assert kw["tokens_avoided"] == math.ceil(len(DUP) / 3.5) - math.ceil(len(ref) / 3.5) > 0
    assert kw["basis"] == rh.BASIS and kw["token_class"] == "in_tok" and kw["request_id"] == "r1"


def test_apply_more_books_nothing_for_a_shadow_a_failed_call_or_an_off_layer():
    ok = {"status": 200, "usage_source": "body"}
    for env, usage in (({"CHEAPER_LAYER_RESULT_HASH": "shadow"}, ok),
                       (ON, {"status": 500, "usage_source": "body"}), ({}, ok)):
        assert booked(env, usage)[2] == []
