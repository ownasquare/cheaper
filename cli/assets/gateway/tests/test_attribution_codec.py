"""The per-call packed layer record (codec v1). Known answers are derived by hand from the grammar in
attribution_codec.py, never produced by running the encoder and pasting its output."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import attribution_codec as codec  # noqa: E402


def test_encode_known_answer_is_sorted_and_canonical():
    entries = [("hoist", "o", "A", None, 812, None, "$"),
               ("delta", "s", "S", "no_session", None, None, None),
               ("comment_strip", "o", "A", None, 455, 0.4, "$"),
               ("quota", "s", "O", None, None, None, "=")]
    text, truncated = codec.encode(entries)
    assert text == "comment_strip=oA+455~0.4$;delta=sS.no_session;hoist=oA+812$;quota=sO="
    assert truncated is False


def test_decode_round_trips_and_reports_truncation():
    text = "comment_strip=oA+455~0.4$;delta=sS.no_session;hoist=oA+812$;quota=sO="
    entries, short = codec.decode(text, 4)
    assert short is False and len(entries) == 4
    assert entries[0] == ("comment_strip", "o", "A", None, 455, 0.4, "$")
    assert entries[1] == ("delta", "s", "S", "no_session", None, None, None)
    assert codec.decode(text, 5)[1] is True, "fewer entries than the true count means the row is truncated"
    assert codec.decode("", 0) == ([], False)


def test_collapse_precedence_applied_beats_error_beats_observed_beats_nothing_beats_stood_down():
    ev = lambda a, applied=False, est=None, ov=None: {"action": a, "applied": applied, "est": est, "ov": ov}  # noqa: E731
    assert codec.collapse([ev("skip:none"), ev("apply", True, 455, 0.4)]) == ("A", None, 455, 0.4)
    assert codec.collapse([ev("skip:has_tools"), ev("skip:error")])[0] == "E"
    assert codec.collapse([ev("skip:error"), ev("shadow", False, 90)])[0] == "E"
    assert codec.collapse([ev("shadow", False, 90), ev("skip:none")]) == ("O", None, 90, None)
    assert codec.collapse([ev("skip:none"), ev("skip:has_tools")])[0] == "N"
    assert codec.collapse([ev("skip:has_tools")]) == ("S", "has_tools", 0, None)
    assert codec.collapse([]) == ("M", None, 0, None), "a layer that is on but emitted nothing is SILENT, not quiet"


def test_estimates_and_overhead_sum_and_negatives_are_ignored():
    evs = [{"action": "apply", "applied": True, "est": 100, "ov": 0.25}, {"action": "observe", "est": 50, "ov": 0.5},
           {"action": "observe", "est": -9999}]
    out = codec.collapse(evs)
    assert out[0] == "A" and out[2] == 150 and out[3] == 0.8   # 0.25 + 0.5 = 0.75, one decimal


def test_an_unknown_action_is_counted_never_dropped():
    seen = []
    assert codec.collapse([{"action": "weird_new_thing", "est": 7}], seen.append)[0] == "O"
    assert codec.collapse([{"action": "weird_new_thing"}], seen.append)[0] == "N"
    assert seen == ["weird_new_thing", "weird_new_thing"]


def test_hostile_text_can_only_become_a_closed_token():
    out = codec.collapse([{"action": "skip:" + "Has Tools!;=$" + "x" * 5000}])
    assert out[0] == "S" and len(out[1]) <= 24 and set(out[1]) <= set("abcdefghijklmnopqrstuvwxyz0123456789_")
    assert codec.clean_reason("a.b;c") == "a_b_c"
    assert codec.clean_reason(None) is None and codec.clean_reason("!!!") is None


def test_an_over_cap_string_is_empty_and_truncated_never_a_prefix():
    ents = [("layer_%03d_" % i + "x" * 28, "o", "N", None, None, None, None) for i in range(300)]
    text, truncated = codec.encode(ents)
    assert truncated is True and text == ""
    small, tr = codec.encode(ents[:10])
    assert tr is False and small.count(";") == 9


def test_invalid_ids_and_entries_are_refused_loudly():
    with pytest.raises(ValueError):
        codec.encode([("Bad-Id", "o", "A", None, None, None, None)])
    with pytest.raises(ValueError):
        codec.encode([("ok", "x", "A", None, None, None, None)])
    with pytest.raises(ValueError):
        codec.decode("hoist=oZ", 1)
    with pytest.raises(ValueError):
        codec.decode("not an entry", 1)
    assert codec.valid_id("learn_repeat_prefix_ab12cd34") and not codec.valid_id("x" * 41) and not codec.valid_id("a-b")


def test_the_config_hash_is_order_independent_and_none_when_all_off():
    assert codec.cfg_hash([]) is None
    assert codec.cfg_hash([("b", "s"), ("a", "o")]) == codec.cfg_hash([("a", "o"), ("b", "s")]) == "ac3dbf58"
    assert codec.cfg_hash([("hoist", "o")]) == "3bb18f05"
    assert codec.cfg_hash([("hoist", "s")]) != codec.cfg_hash([("hoist", "o")])
