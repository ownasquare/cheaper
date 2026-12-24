"""age_compress: never a block the user needs, never a recent half of a tool pair.

Docs: docs/infra-savings/2026-12-21-age-compress.md. The layer's first tests are in
test_context_advice_layers.py. Each case here has a control that differs only in the thing under test, so a
"not marked" result cannot come from some other keep reason.
"""

from __future__ import annotations

import pytest

import age_compress as m
import context_advice as ca
import layer_kit as lk


def H(t):
    return {"role": "user", "content": t}


def A(t):
    return {"role": "assistant", "content": t}


def words(prefix, n):
    return " ".join("%s%03d" % (prefix, i) for i in range(n))


def later(first, last, mention=None):
    """Unrelated turns first..last; `mention` joins the reply of the next-to-last turn but one."""
    msgs = []
    for k in range(first, last + 1):
        msgs.append(H("topic %d question about %s" % (k, words("qq%d" % k, 3))))
        if k < last:
            reply = words("ans%d" % k, 30)
            if mention and k == last - 2:
                reply += " " + mention
            msgs.append(A(reply))
    return msgs


def run(msgs, **env):
    body = {"model": "claude-sonnet-5-5", "max_tokens": 64, "messages": msgs}
    e = {"CHEAPER_LAYER_AGE_COMPRESS": "shadow", **env}
    out, ctx = m.pre_forward(body, headers=None, session="s", sink=lk.MemorySink(), env=e)
    assert out is body
    blocks, why = ca.split_blocks(body)
    assert blocks, why
    return blocks, {i for i, _, _ in ctx.advice.marked}


def index_of(blocks, needle, kind="text"):
    hit = [b.index for b in blocks if needle in b.text and b.kind == kind]
    assert hit, needle
    return hit[0]


def long_text(marker=""):
    """About 7,000 characters with `marker` near offset 4,500: past the engine's first 4,000, before its last 1,000."""
    return words("pra", 640) + " " + marker + " " + words("prb", 400)


def old_block(text, role="assistant"):
    if role == "user":
        return [H("start the audit"), A("ok"), H(text), A("noted")] + later(3, 9)
    return [H("start the audit"), A(text)] + later(2, 8)


@pytest.mark.parametrize("role, marker", [
    ("assistant", "[keep]"),
    ("assistant", "[required]"),
    ("assistant", "Traceback (most recent call last)"),
    ("assistant", "TODO later"),
    ("user", "always do this"),
])
def test_a_marker_in_the_middle_of_a_long_block_keeps_it(role, marker):
    blocks, marked = run(old_block(long_text(), role))
    assert index_of(blocks, "pra000") in marked                       # control: the same block, no marker
    blocks, marked = run(old_block(long_text(marker), role))
    i = index_of(blocks, "pra000")
    assert blocks[i].protected == ""                                  # the engine alone misses it
    assert i not in marked


def tool_msgs(result, mention=None):
    use = {"type": "tool_use", "id": "u1", "name": "Read", "input": {"q": words("arg", 60)}}
    res = {"type": "tool_result", "tool_use_id": "u1", "content": result}
    return [H("start the audit"), {"role": "assistant", "content": [use]}, {"role": "user", "content": [res]},
            A("done")] + later(2, 8, mention)


def pair_of(blocks):
    return index_of(blocks, "arg000", "tool_use"), [b.index for b in blocks if b.kind == "tool_result"][0]


def test_a_required_marker_inside_a_long_tool_result_spares_both_halves():
    blocks, marked = run(tool_msgs(long_text()))
    assert set(pair_of(blocks)) <= marked
    blocks, marked = run(tool_msgs(long_text("[required]")))
    assert not set(pair_of(blocks)) & marked


def test_a_recently_referenced_half_spares_both_halves():
    blocks, marked = run(tool_msgs(words("res", 60)))
    assert set(pair_of(blocks)) <= marked
    blocks, marked = run(tool_msgs(words("res", 60), mention="res000 res001"))
    use, res = pair_of(blocks)
    assert blocks[use].age >= 6 > blocks[res].age                     # only the result is young
    assert not {use, res} & marked


def test_the_mark_cap_never_splits_a_tool_pair():
    blocks, marked = run(tool_msgs(words("res", 60)), CHEAPER_AGE_COMPRESS_MAX_MARKS="1")
    assert not set(pair_of(blocks)) & marked


def test_a_long_block_over_the_read_budget_is_kept():
    second = words("prc", 640) + " " + words("prd", 400)
    msgs = [H("start the audit"), A(long_text()), H("go on"), A(second)] + later(3, 9)
    blocks, marked = run(msgs)
    assert {index_of(blocks, "pra000"), index_of(blocks, "prc000")} <= marked     # control: default budget
    blocks, marked = run(msgs, CHEAPER_AGE_COMPRESS_READ_CHARS="8000")
    assert index_of(blocks, "pra000") in marked and index_of(blocks, "prc000") not in marked


def test_the_event_carries_the_counter_sums():
    sink = lk.MemorySink()
    body = {"model": "claude-sonnet-5-5", "max_tokens": 64, "messages": old_block(long_text())}
    _, ctx = m.pre_forward(body, headers=None, session="s", sink=sink, env={"CHEAPER_LAYER_AGE_COMPRESS": "shadow"})
    sums = sink.events[-1].detail["sums"]
    assert sums == {"marked": len(ctx.advice.marked), "marked_tokens_est": ctx.advice.saved_estimate}
    assert sums["marked"] >= 1 and sums["marked_tokens_est"] > 0


def test_the_age_threshold_includes_the_sixth_turn():
    blocks, marked = run([H("start the audit"), A(words("pro", 45))] + later(2, 7))
    i = index_of(blocks, "pro000")
    assert blocks[i].age == 6 and i in marked
