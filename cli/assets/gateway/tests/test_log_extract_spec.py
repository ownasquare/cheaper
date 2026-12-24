"""Generator set, spec section 2 (`log_extract`) checked against what is built.

The spec says: a logging statement repeated across blocks is shortened after it has appeared at least three times, a unique
one is sent in full, extractions are logged with tokens saved, and a kill switch exists. See
docs/infra-savings/2026-12-21-log-extract.md, "Spec conformance".
"""
from __future__ import annotations

import pytest

import code_layer as cl
import layer_kit as lk
import log_extract
import more_layers as ml

ENV = "CHEAPER_LAYER_LOG_EXTRACT"
MSG = "starting the nightly reconciliation job for the tenant %s with a bounded number of retries"
CALL = 'logger.info("%s", job)' % MSG
SHORT = "logger.info(...)  # identical call to logger.info in work0 above"


def fn(i, call=CALL):
    return "def work%d(job):\n    %s\n    return job\n" % (i, call)


def fns(n, call=CALL):
    return [fn(i, call) for i in range(n)]


def fence(src):
    return "```python\n%s```\n" % src


def body(sources, system=None):
    out = {"model": "claude-sonnet-4-6", "max_tokens": 8, "messages": [
        {"role": "user", "content": [{"type": "text", "text": fence(s)}]} for s in sources]}
    if system is not None:
        out["system"] = fence(system)
    return out


def sent(out):
    return [cl._FENCE.search(m["content"][0]["text"]).group("code") for m in out["messages"]]


def test_a_repeated_logging_statement_is_shortened_and_a_unique_one_is_sent_in_full():
    srcs = fns(4)
    out, agg = log_extract.process_body(body(srcs))
    assert agg.edits == 1 and sent(out)[:3] == srcs[:3] and sent(out)[3] == fn(3, SHORT)
    unique = [fn(i, 'logger.info("%s %d", job)' % (MSG, i)) for i in range(6)]
    original = body(unique)
    out, agg = log_extract.process_body(original)
    assert out is original and agg.edits == 0 and agg.blocks == 6 and not agg.skipped


def test_exactly_three_copies_stay_byte_for_byte_and_only_the_fourth_is_shortened():
    original = body(fns(3))
    out, agg = log_extract.process_body(original)
    assert out is original and agg.edits == 0 and agg.blocks == 3 and not agg.skipped
    out, agg = log_extract.process_body(body(fns(4)))
    assert agg.edits == 1 and sent(out)[:3] == fns(3) and sent(out)[3] != fn(3)


def test_copies_are_counted_across_the_system_text_and_the_user_messages_and_earlier_text_never_changes():
    first = body([fn(1), fn(2), fn(3)], system=fn(0))
    out, agg = log_extract.process_body(first)
    assert agg.edits == 1 and out["system"] is first["system"] and sent(out) == [fn(1), fn(2), fn(3, SHORT)]
    later, agg = log_extract.process_body(body([fn(1), fn(2), fn(3), fn(4)], system=fn(0)))
    assert agg.edits == 2 and later["system"] == out["system"] and later["messages"][:3] == out["messages"]


def test_calls_that_differ_in_one_argument_are_sent_whole():
    srcs = fns(3) + [fn(3, 'logger.info("%s", other)' % MSG)]
    original = body(srcs)
    out, agg = log_extract.process_body(original)
    assert out is original and agg.edits == 0 and agg.blocks == 4 and not agg.skipped
    out, agg = log_extract.process_body(body(fns(4)))
    assert agg.edits == 1, "positive control: four identical calls do change"


def test_known_gap_any_receiver_whose_text_contains_log_is_treated_as_a_logger():
    # repeat_detect.logs matches `"log" in receiver`; `dialog` is not a logger. Reported, not fixed here (shared engine).
    out, agg = log_extract.process_body(body(fns(4, 'dialog.info("%s", job)' % MSG)))
    assert agg.edits == 1 and "identical call to dialog.info in work0 above" in sent(out)[3]
    original = body(fns(4, 'screen.info("%s for the log", job)' % MSG))     # "log" in the text: the block is read
    out, agg = log_extract.process_body(original)
    assert out is original and agg.edits == 0 and agg.blocks == 4


def two_calls(name):
    return 'def %s(job):\n    logger.info("first %s", job)\n    logger.info("second %s", job)\n    return job\n' % (
        name, MSG, MSG)


def test_a_copy_is_sent_in_full_when_the_label_fits_two_different_calls():
    srcs = [two_calls("load")] + fns(3, 'logger.info("second %s", job)' % MSG)
    original = body(srcs)
    out, agg = log_extract.process_body(original)
    assert out is original and agg.edits == 0 and agg.skipped["ambiguous_ref"] >= 1
    srcs = [fn(9, 'logger.info("second %s", job)' % MSG)] + fns(3, 'logger.info("second %s", job)' % MSG)
    out, agg = log_extract.process_body(body(srcs))
    assert agg.edits == 1 and "in work9 above" in sent(out)[3], "positive control: one call under the label"


def test_a_label_that_becomes_ambiguous_later_leaves_what_was_already_sent_alone():
    other = 'def work0(job):\n    logger.info("another %s", job)\n    return job\n' % MSG
    early, agg = log_extract.process_body(body(fns(4)))
    assert agg.edits == 1
    out, agg = log_extract.process_body(body(fns(4) + [other, fn(5)]))
    assert agg.edits == 1 and out["messages"][:4] == early["messages"]
    assert sent(out)[4:] == [other, fn(5)] and agg.skipped["ambiguous_ref"] == 2


def test_the_ambiguity_state_does_not_leak_from_one_request_to_the_next():
    log_extract.clear_memo()
    log_extract.process_body(body([two_calls("work0")]))
    out, agg = log_extract.process_body(body(fns(4)))
    assert agg.edits == 1 and not agg.skipped
    src = two_calls("work0") + "".join(fns(4))
    log_extract.transform_source(src)
    r = log_extract.transform_source("".join(fns(4)))
    assert r.edits == 1 and not r.skipped


def test_a_copy_with_a_comment_among_its_arguments_keeps_it():
    noted = 'def work3(job):\n    logger.info("%s",  # the retry budget changed here\n                job)\n    return job\n' % MSG
    original = body(fns(3) + [noted])
    out, agg = log_extract.process_body(original)
    assert out is original and agg.edits == 0 and agg.skipped == {"comment": 1}
    plain = noted.replace("  # the retry budget changed here", "")
    out, agg = log_extract.process_body(body(fns(3) + [plain]))
    assert agg.edits == 1, "positive control: the same call without the comment is shortened"


def test_a_hash_inside_the_message_is_not_a_comment():
    out, agg = log_extract.process_body(body(fns(4, 'logger.info("order #%%s %s", job)' % MSG)))
    assert agg.edits == 1 and not agg.skipped


@pytest.mark.parametrize("env,headers", [
    ({}, None),
    ({ENV: "off"}, None),
    ({ENV: "on", "CHEAPER_LAYERS_DISABLE": "1"}, None),
    ({ENV: "on"}, {"x-cheaper-layers-off": "log_extract"}),
])
def test_every_kill_switch_leaves_the_callers_body(env, headers):
    original, sink = body(fns(5)), lk.MemorySink()
    out, ctx = log_extract.pre_forward(original, headers=headers, sink=sink, env=env)
    assert out is original and ctx is None and not sink.events
    out, ctx = log_extract.pre_forward(original, sink=sink, env={ENV: "shadow"})
    assert out is original and sink.events[-1].action == "shadow" and sink.events[-1].est_tokens_avoided > 0
    out, ctx = log_extract.pre_forward(original, sink=sink, env={ENV: "on"})
    assert ctx.applied and out != original, "positive control: the same body does change when on"


@pytest.mark.parametrize("mode,changes,booked", [("on", True, 1), ("shadow", False, 0), ("off", False, 0)])
def test_the_gateway_stage_books_tokens_saved_only_when_it_applied_and_records_no_text(mode, changes, booked):
    original, rows = body(fns(5, 'logger.info("ZZMARKER %s", job)' % MSG)), []
    out, _, done = ml.apply_more(original, {}, req_headers={}, session="", model=original["model"],
                                 record_event=lambda layer, **kw: rows.append((layer, kw)), env={ENV: mode})
    assert (out is not original) is changes and not rows, "nothing is booked before the call succeeds"
    done({"input_tokens": 10, "output_tokens": 1, "status": 200, "usage_source": "body"})
    assert len(rows) == booked
    for layer, kw in rows:
        assert layer == "log_extract" and kw["tokens_avoided"] > 0 and kw["basis"] == cl.BASIS
        assert "ZZMARKER" not in repr(kw), "counts and sizes only, never prompt text"


def test_no_event_carries_request_text():
    sink = lk.MemorySink()
    log_extract.pre_forward(body(fns(5, 'logger.info("ZZMARKER %s", job)' % MSG)), sink=sink, env={ENV: "on"})
    assert sink.events and "ZZMARKER" not in repr(sink.events)


def test_bad_input_comes_back_unchanged_with_a_counted_reason():
    for text, reason in ((fence("def broken(:\n    logger.info(1)\n"), "parse"),
                         (fence("logger.info(1)\n" + "x = 1\n" * 11_000), "size")):
        r = log_extract.process_text(text)
        assert r.changed is False and r.text == text and r.skipped.get(reason) == 1
    sink = lk.MemorySink()
    for odd in (None, [], {"messages": "nope"}):
        out, _ = log_extract.pre_forward(odd, sink=sink, env={ENV: "on"})
        assert out is odd and sink.events[-1].action.startswith("skip")
