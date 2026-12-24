"""Spec conformance for density_sum (docs/infra-savings/2026-12-21-join-set-spec.md section 5).

The base behaviour is tested in test_context_advice_layers.py, whose fixtures are reused here. Each test below
pins a promise of the owner's spec, and each has a control so it can fail.
"""

import copy
import dataclasses
import json

import density_sum as m_ds
import layer_kit as lk
from test_context_advice_layers import A, DENSE, H, MID, PROSE, at, body, convo, marks, run, words

LONG = DENSE * 4
ON = {"CHEAPER_LAYER_DENSITY_SUM": "on"}


def flagged(b, env=None):
    _, ctx, _ = run(m_ds, b, env=env)
    return marks(ctx)


def later(first_reply):
    """Turn 1 holds `first_reply` (a message list), then three unrelated human turns."""
    msgs = [H("start the audit of the intake service")] + list(first_reply)
    for k in (2, 3, 4):
        msgs += [A(words("ans%d" % k, 20)), H("topic %d question %s" % (k, words("qq%d" % k, 3)))]
    return body(msgs)


def test_high_density_unreferenced_block_is_marked_and_low_density_block_is_not():
    b = convo(DENSE, recent=PROSE)
    got = flagged(b)
    assert at(b, "queue stalled") in got and at(b, "pro000") not in got


def test_required_marker_on_a_block_keeps_it_unmarked():
    marked = convo(DENSE)
    assert at(marked, "queue stalled") in flagged(marked)
    for marker in ("[keep]", "[required]", "cheaper:required"):
        assert flagged(convo(DENSE + " " + marker)) == {}, marker


def test_required_marker_in_the_middle_of_a_long_block_is_never_marked():
    plain = later([A(LONG + " " + LONG)])
    assert at(plain, "queue stalled") in flagged(plain)          # control: the same block without a marker
    for marker in ("[keep]", "[required]", "cheaper:required"):
        text = LONG + " " + marker + " " + LONG
        assert len(text) > 5000 and 4000 < text.index(marker) < len(text) - 1000
        assert flagged(later([A(text)])) == {}, marker


def test_error_and_open_item_in_the_middle_of_a_long_block_are_never_marked():
    for middle in ("Traceback (most recent call last)", "TODO"):
        assert flagged(later([A(LONG + " " + middle + " " + LONG)])) == {}, middle


def test_a_long_block_over_the_read_budget_is_kept_not_marked():
    b = later([A(LONG + " " + LONG)])
    i = at(b, "queue stalled")
    assert i in flagged(b)                                        # control: inside the default budget
    _, ctx, sink = run(m_ds, b, env={"CHEAPER_DENSITY_SUM_SWEEP_CHARS": "1000"})
    assert i not in marks(ctx) and sink.events[0].detail["protected"]["unread"] == 1


def test_a_required_tool_result_takes_its_tool_use_with_it():
    def turn(result):
        use = {"role": "assistant", "content": [{"type": "tool_use", "id": "u1", "name": "Write",
                                                 "input": {"content": "alpha bravo delta " * 100}}]}
        res = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "u1", "content": result}]}
        return later([use, res, A("done")])

    control = turn(LONG + " " + LONG)
    assert at(control, "queue stalled") in flagged(control)
    assert flagged(turn(LONG + " [required] " + LONG)) == {}


def test_reference_rate_is_recent_not_lifetime():
    msgs = [H("start the audit"), A(MID + " parse_tokens_fn")]
    for k in (2, 3):                                              # four references, all early
        msgs += [H("topic %d see parse_tokens_fn" % k), A("parse_tokens_fn " + words("a%d" % k, 5))]
    for k in (4, 5, 6, 7):
        msgs += [H("topic %d about %s" % (k, words("qq%d" % k, 3))), A(words("b%d" % k, 5))]
    b = body(msgs[:-1])
    i = at(b, "mod000")
    assert i in flagged(b)                                        # nothing refers to it lately
    assert i not in flagged(b, {"CHEAPER_DENSITY_SUM_RECENT_TURNS": "100"})     # the lifetime rate spares it


def test_kill_switches_leave_the_layer_silent():
    b = convo(DENSE)
    for env, headers in (({"CHEAPER_LAYER_DENSITY_SUM": "off"}, None),
                         (ON, {lk.KILL_HEADER: "density_sum"}),
                         (ON, {lk.KILL_HEADER: "all"}),
                         (dict(ON, **{lk.ENV_DISABLE_ALL: "1"}), None)):
        sink = lk.MemorySink()
        out, ctx = m_ds.pre_forward(b, headers=headers, session="s", sink=sink, env=env)
        assert out is b and ctx is None and sink.events == [], (env, headers)


def test_advice_never_edits_the_request():
    for mode in ("shadow", "on"):
        b = convo(DENSE)
        before = copy.deepcopy(b)
        out, ctx, _ = run(m_ds, b, mode=mode)
        assert ctx.advice.marked and out is b and b == before and not ctx.applied


def test_the_log_counts_marks_and_holds_no_block_text():
    _, ctx, sink = run(m_ds, convo(DENSE))
    ev = sink.events[0]
    assert ev.detail["sums"]["flagged"] == len(ctx.advice.marked) == 1
    assert ev.detail["sums"]["flagged_tokens_est"] > 0
    assert "queue" not in json.dumps(dataclasses.asdict(ev), default=str)
