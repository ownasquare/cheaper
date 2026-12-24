"""Spec conformance for age_density_drop (docs/infra-savings/2026-12-21-lstrip-set-spec.md sections 5 and 8).

The base behaviour is tested in test_context_advice_layers.py, whose fixtures are reused here. Each test below
pins a promise that file did not, and each has a control so it can fail.
"""

import ast
import copy
import inspect
import json

import age_density_drop as m_add
import layer_kit as lk
import more_layers
from test_context_advice_layers import A, DENSE, H, PROSE, at, body, convo, marks, run, words

LONG = DENSE * 4
OFF_AGE = {"CHEAPER_AGE_DENSITY_DROP_MIN_AGE": "1"}
ON = {"CHEAPER_LAYER_AGE_DENSITY_DROP": "on"}


def later(first_reply, *rest):
    """Turn 1 holds `first_reply` (a message list), then three unrelated human turns."""
    msgs = [H("start the audit of the intake service")] + list(first_reply)
    for k in (2, 3, 4):
        msgs += [A(words("ans%d" % k, 20)), H("topic %d question %s" % (k, words("qq%d" % k, 3)))]
    return body(msgs + list(rest))


def tool_turn(content, result, extra=""):
    use = {"role": "assistant", "content": [{"type": "tool_use", "id": "u1", "name": "Write",
                                             "input": {"content": content}}]}
    res = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "u1", "content": result}]}
    msgs = later([use, res, A("done")])
    if extra:
        msgs["messages"].append(A("noted"))
        msgs["messages"].append(H(extra))
    return msgs


def flagged(b, env=None):
    _, ctx, _ = run(m_add, b, env=env or OFF_AGE)
    return marks(ctx)


def test_old_dense_is_marked_and_recent_low_density_is_not():
    b = convo(DENSE, recent=PROSE)
    got = flagged(b, {"CHEAPER_AGE_DENSITY_DROP_MIN_AGE": "4"})
    assert at(b, "queue stalled") in got and at(b, "pro000") not in got


def test_required_marker_in_the_middle_of_a_long_block_is_never_marked():
    for marker in ("[keep]", "[required]", "cheaper:required"):
        kept = later([A(LONG + " " + marker + " " + LONG)])
        assert flagged(kept) == {}, marker
    control = later([A(LONG + " " + LONG)])
    assert at(control, "queue stalled") in flagged(control)


def test_error_and_open_item_in_the_middle_of_a_long_block_are_never_marked():
    for middle in ("Traceback (most recent call last)", "TODO"):
        assert flagged(later([A(LONG + " " + middle + " " + LONG)])) == {}, middle


def test_directive_in_the_middle_of_a_long_user_block_is_never_marked():
    def user(t):
        return body([H("start"), A("ok"), H(t), A(words("x", 20)), H("two " + words("y", 3)),
                     A(words("z", 20)), H("three " + words("w", 3))])
    plain = user(LONG + " " + LONG)
    assert at(plain, "queue stalled") in flagged(plain)
    assert flagged(user(LONG + " you must always " + LONG)) == {}


def test_a_referenced_tool_result_is_not_pulled_in_by_its_pair():
    control = tool_turn(DENSE, "saved zebrafish quokkas")
    assert len(flagged(control)) == 2
    mentioned = tool_turn(DENSE, "saved zebrafish quokkas", extra="where are the zebrafish quokkas")
    assert flagged(mentioned) == {}


def test_a_required_tool_result_keeps_its_call_too():
    assert flagged(tool_turn(DENSE, LONG + " [keep] " + LONG)) == {}


def test_the_mark_cap_never_splits_a_tool_pair():
    b = tool_turn(DENSE, "saved ok")
    assert flagged(b, {**OFF_AGE, "CHEAPER_AGE_DENSITY_DROP_MAX_MARKS": "1"}) == {}
    assert len(flagged(b, {**OFF_AGE, "CHEAPER_AGE_DENSITY_DROP_MAX_MARKS": "2"})) == 2


def test_what_would_be_dropped_is_logged_as_counts():
    _, _, sink = run(m_add, convo(DENSE))
    sums = sink.events[0].detail["sums"]
    assert sums["flagged"] == 1 and sums["flagged_drop"] == 1 and sums["flagged_summarize"] == 0
    assert sums["flagged_tokens_est"] == sink.events[0].est_tokens_avoided > 0


def test_the_cap_does_not_hide_what_was_flagged():
    msgs = [H("start"), A(DENSE), H("two"), A("lane parked merge yield signal ramp " * 40), H("three"), A("ok"), H("four")]
    _, ctx, sink = run(m_add, body(msgs), env={**OFF_AGE, "CHEAPER_AGE_DENSITY_DROP_MAX_MARKS": "1"})
    assert len(marks(ctx)) == 1 and sink.events[0].detail["sums"]["flagged"] == 2


def stage(b, env=ON, req_headers=None):
    booked = []
    out, headers, done = more_layers.apply_more(
        b, {"a": "1"}, req_headers=req_headers or {}, session="s", model="claude-sonnet-5-5",
        record_event=lambda *a, **k: booked.append((a, k)), env=env)
    done({"input_tokens": 10, "output_tokens": 2})
    return out, headers, booked


def count():
    return more_layers.COUNTERS.snapshot().get("age_density_drop.sum.flagged", 0)


def test_through_the_gateway_stage_the_request_is_the_callers_own_and_nothing_is_booked():
    b = convo(DENSE)
    b["messages"][1]["content"] = [{"type": "thinking", "thinking": "t", "signature": "s"},
                                   {"type": "text", "text": DENSE, "cache_control": {"type": "ephemeral"}},
                                   {"type": "text", "text": DENSE}]
    snap = copy.deepcopy(b)
    before = count()
    out, headers, booked = stage(b)
    assert count() == before + 1                                         # control: the layer ran
    assert out is b and b == snap and headers == {"a": "1"}              # prefix and thinking bytes unchanged
    assert [x for x in booked if m_add.LAYER in str(x)] == []             # advice avoids nothing: no row, no dollars


def test_every_kill_switch_stops_the_stage():
    for env, hdr in ((ON, {"x-cheaper-layers-off": "age_density_drop"}), (ON, {"x-cheaper-layers-off": "all"}),
                     ({**ON, "CHEAPER_LAYERS_DISABLE": "1"}, {}), ({}, {})):
        before = count()
        stage(convo(DENSE), env=env, req_headers=hdr)
        assert count() == before, (env, hdr)


def test_the_event_holds_no_prompt_text():
    b = convo(DENSE + " zebrafish_marker_name")
    assert "zebrafish_marker_name" in json.dumps(b)                      # control
    _, _, sink = run(m_add, b)
    wire = json.dumps(sink.events[0].to_dict())
    for word in ("zebrafish", "stalled", "backoff", "intake", "topic"):
        assert word not in wire, word


def test_a_block_too_long_to_read_whole_is_kept():
    control = later([A(DENSE * 50)])
    assert at(control, "queue stalled") in flagged(control)
    huge = later([A(DENSE * 250)])
    assert len(DENSE * 250) > 300_000
    _, ctx, sink = run(m_add, huge, env=OFF_AGE)
    assert marks(ctx) == {} and sink.events[0].detail["protected"]["unchecked"] == 1


def test_latency_p95_stays_under_200_ms_up_to_400k_characters():
    msgs = [H("start the audit")]
    for k in range(60):
        msgs += [A((words("a%d" % k, 120) + " " + DENSE[:1200]) * 2), H("next %d" % k)]
    use = {"role": "assistant", "content": [{"type": "tool_use", "id": "big", "name": "Read", "input": {}}]}
    res = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "big", "content": DENSE * 80}]}
    b = body(msgs[:1] + [use, res] + msgs[1:])
    assert 300_000 < len(json.dumps(b)) < 500_000, len(json.dumps(b))
    times = []
    for _ in range(20):
        with lk.timed() as t:
            _, ctx = m_add.pre_forward(b, env=ON)
        times.append(t.ms)
    assert ctx.advice.skip == "" and ctx.advice.marked, ctx.advice.skip   # the work ran and marked
    print("age_density_drop p95 ms=%.1f chars=%d" % (lk.p95(times), len(json.dumps(b))))
    assert lk.p95(times) < 200.0, lk.p95(times)


def test_the_module_imports_no_routing_or_effort_code():
    tree = ast.parse(inspect.getsource(m_add))
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert names == {"__future__", "context_advice"}, names
