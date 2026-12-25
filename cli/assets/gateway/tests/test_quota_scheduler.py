"""quota_scheduler: the headroom tracker, `decide`, the two-signal waste detector and the recording.

What these pin, in the order the file runs:
  * unknown headroom (absent, unparseable, stale) is never read as low and never as full;
  * `decide` never returns `delay` for an urgent or interactive request, over the WHOLE input grid;
  * the waste detector reports `abort` only when BOTH signals hold (each alone is `watch`), a long
    valid answer is not cut, the result does not depend on chunking, and a tool_use stream is skipped;
  * the soft-stop hint uses the budget layer's slot and never stacks with it;
  * `shadow` never changes a request, `on` changes it only for a soft-stop, and a ledger row is
    written with `tokens_avoided = 0` and read back from a real database;
  * the module imports nothing from the router, the fingerprints, the store or the metrics.
"""

import ast
import itertools
import json
import os
import sqlite3
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import layer_kit as lk  # noqa: E402
import output_budget as ob  # noqa: E402
import quota_scheduler as qs  # noqa: E402
from layer_fixtures import tool, turns  # noqa: E402
from metrics import Metrics  # noqa: E402

NOW = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc).timestamp()
# does not run the provider's thinking prefix check, so the soft-stop hint may act on it
MODEL = "claude-haiku-4-5"


def iso(offset_s):
    return datetime.fromtimestamp(NOW + offset_s, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def rl(dim, limit, remaining, reset_in):
    p = f"anthropic-ratelimit-{dim}-"
    return {p + "limit": str(limit), p + "remaining": str(remaining), p + "reset": iso(reset_in)}


class Headers:
    """Starlette-style: case-insensitive get and items, no dict semantics."""

    def __init__(self, d):
        self._d = {k.lower(): v for k, v in d.items()}

    def get(self, k, default=None):
        return self._d.get(k.lower(), default)

    def items(self):
        return self._d.items()


def tracker_with(headers, *, status=200, key=MODEL):
    tr = qs.HeadroomTracker()
    tr.observe(headers, status=status, key=key, now=NOW)
    return tr


LOW = rl("output-tokens", 400000, 30000, 45)          # 7.5% left: low, not critical, resets in 45 s
LOW_SHORT = rl("output-tokens", 400000, 30000, 20)    # same, but resets in 20 s
CRIT = rl("output-tokens", 400000, 8000, 45)          # 2% left: critical

BODY = {"model": MODEL, "max_tokens": 1024,
        "messages": [{"role": "user", "content": "Explain how the cache works"}]}

# ----------------------------------------------------------------------------------- headers


def test_extract_keeps_only_the_allow_list_and_clips_long_values():
    raw = {"Retry-After": "12", "Anthropic-RateLimit-Tokens-Remaining": "1000",
           "x-api-key": "sk-ant-SECRET", "authorization": "Bearer SECRET", "set-cookie": "a=b",
           "anthropic-ratelimit-requests-limit": "9" * 200}
    got = qs.extract_rate_headers(raw)
    assert set(got) == {"retry-after", "anthropic-ratelimit-tokens-remaining",
                        "anthropic-ratelimit-requests-limit"}
    assert "SECRET" not in json.dumps(got)
    assert len(got["anthropic-ratelimit-requests-limit"]) == 64
    assert qs.extract_rate_headers(Headers(raw)) == got            # a Starlette-style object too
    assert qs.extract_rate_headers(None) == {} and qs.extract_rate_headers(42) == {}


def test_header_names_are_recorded_without_any_value():
    raw = {"Anthropic-RateLimit-Tokens-Remaining": "1000", "retry-after": "2",
           "x-api-key": "sk-ant-SECRET", "content-type": "application/json"}
    names = qs.rate_header_names(raw)
    assert sorted(names) == ["anthropic-ratelimit-tokens-remaining", "retry-after"]
    tr = qs.HeadroomTracker()
    tr.observe({}, names=names)
    assert dict(tr.names_seen) == {n: 1 for n in names}
    assert "SECRET" not in repr(dict(tr.names_seen))
    assert qs.rate_header_names(None) == []


def test_the_most_restrictive_dimension_wins_and_carries_its_reset():
    h = {**rl("requests", 1000, 900, 10), **rl("output-tokens", 400000, 8000, 45)}
    got = qs.parse_headroom(h, 200, NOW)
    assert got.known and got.limiting == "output-tokens"
    assert got.fraction == pytest.approx(0.02) and got.reset_s == pytest.approx(45.0)
    assert got.valid_until == pytest.approx(NOW + 45.0)            # min(max_age 60, reset 45)


def test_remaining_above_limit_is_clamped_to_full_not_to_garbage():
    got = qs.parse_headroom(rl("tokens", 1000, 5000, 5), 200, NOW)
    assert got.known and got.fraction == 1.0


@pytest.mark.parametrize("headers,status", [
    ({}, 200),
    (None, 200),
    ({"anthropic-ratelimit-tokens-limit": "abc", "anthropic-ratelimit-tokens-remaining": "5"}, 200),
    ({"anthropic-ratelimit-tokens-limit": "0", "anthropic-ratelimit-tokens-remaining": "0"}, 200),
    ({"anthropic-ratelimit-tokens-limit": "100", "anthropic-ratelimit-tokens-remaining": "-5"}, 200),
    ({"anthropic-ratelimit-tokens-limit": "100"}, 200),
    ({"anthropic-ratelimit-tokens-remaining": "5"}, 200),
    ({"retry-after": "soon"}, 200),
    ({"retry-after": "-3"}, 200),
    ({"retry-after": "inf"}, 200),
    ({"retry-after": "1e9"}, 200),
    ({"unrelated": "1"}, 500),
])
def test_unknown_headroom_is_never_low_and_never_full(headers, status):
    got = qs.parse_headroom(headers, status, NOW)
    assert got is qs.UNKNOWN and got.known is False and got.fraction is None
    for cls in (qs.CLASS_INTERACTIVE, qs.CLASS_BACKGROUND):
        for urgent in (True, False):
            d = qs.decide(got, cls, urgent)
            assert d.action == "none" and d.reason == "headroom_unknown"


def test_a_429_with_no_headers_is_exhausted_not_unknown():
    got = qs.parse_headroom({}, 429, NOW)
    assert got.known and got.exhausted and got.fraction == 0.0 and got.limiting == "status_429"
    assert qs.decide(got, "interactive", False).action == "downgrade"
    d = qs.decide(got, "background", False)
    assert d.action == "delay" and d.delay_s == qs.DEFAULT_POLICY.default_delay_s


def test_retry_after_as_seconds_and_as_an_http_date():
    assert qs.parse_headroom({"retry-after": "12"}, 429, NOW).retry_after_s == 12.0
    assert qs.parse_headroom({"retry-after": "Sun, 20 Dec 2026 12:00:20 GMT"}, 429, NOW).retry_after_s \
        == pytest.approx(20.0)
    only = qs.parse_headroom({"retry-after": "12"}, 200, NOW)         # no 429, no fractions
    assert only.known and only.exhausted and only.fraction is None
    d = qs.decide(only, "background", False)
    assert d.action == "delay" and d.delay_s == 12.0                  # waits what the upstream said


def test_a_reading_expires_at_its_reset_and_at_the_max_age():
    tr = tracker_with(LOW)                                            # resets in 45 s
    assert tr.snapshot(MODEL, NOW + 44).known
    assert tr.snapshot(MODEL, NOW + 46) is qs.UNKNOWN
    no_reset = {k: v for k, v in LOW.items() if not k.endswith("-reset")}
    tr2 = tracker_with(no_reset)
    assert tr2.snapshot(MODEL, NOW + 59).known
    assert tr2.snapshot(MODEL, NOW + 61) is qs.UNKNOWN                # DEFAULT_MAX_AGE_S = 60


def test_an_unknown_response_does_not_erase_a_known_reading_and_pools_are_separate():
    tr = tracker_with(LOW)
    tr.observe({}, status=200, key=MODEL, now=NOW + 1)
    assert tr.snapshot(MODEL, NOW + 2).known
    assert tr.snapshot("claude-opus-5-5", NOW + 2) is qs.UNKNOWN
    assert tr.counts["known"] == 1 and tr.counts["unknown"] == 1


def test_the_tracker_is_bounded():
    tr = qs.HeadroomTracker(max_keys=3)
    for i in range(10):
        tr.observe(LOW, status=200, key=f"m{i}", now=NOW + i)
    assert len(tr._by_key) == 3 and "m9" in tr._by_key and "m0" not in tr._by_key


# ------------------------------------------------------------------------------------ decide


def H(fraction, reset=None, ra=None, status=200, limiting="tokens"):
    return qs.Headroom(known=True, fraction=fraction, limiting=limiting if fraction is not None else None,
                       reset_s=reset, retry_after_s=ra, status=status, observed_at=NOW, valid_until=NOW + 1e9)


def test_healthy_headroom_decides_none():
    d = qs.decide(H(0.5), "interactive", False)
    assert (d.action, d.reason, d.level) == ("none", "headroom_ok", "ok")
    assert qs.decide(H(0.1001), "background", False).action == "none"


def test_levels_at_their_boundaries_are_inclusive():
    assert qs.decide(H(0.10), "interactive", False).action == "soft_stop"
    assert qs.decide(H(0.03), "interactive", False).action == "downgrade"
    assert qs.decide(H(0.0301), "interactive", False).action == "soft_stop"
    assert qs.decide(H(0.5, ra=3.0), "interactive", False).action == "downgrade"   # exhausted


def test_urgent_is_never_delayed_and_neither_is_an_interactive_request_over_the_whole_grid():
    fracs = [None, 1.0, 0.5, 0.11, 0.10, 0.05, 0.03, 0.0]
    resets = [None, 5.0, 29.0, 31.0, 500.0]
    ras = [None, 0.0, 3.0, 45.0]
    statuses = [None, 200, 429]
    classes = [qs.CLASS_INTERACTIVE, qs.CLASS_BACKGROUND, "junk", None, ""]
    seen = delays = background_non_urgent = 0
    for f, rs, ra, st, cls, urgent in itertools.product(fracs, resets, ras, statuses, classes,
                                                        (True, False, 1, 0)):
        d = qs.decide(H(f, rs, ra, st), cls, urgent)
        seen += 1
        assert d.action in qs.ACTIONS and d.reason, (f, rs, ra, st, cls, urgent)
        if urgent:
            assert d.action != "delay", (f, rs, ra, st, cls)
        if cls != qs.CLASS_BACKGROUND:
            assert d.action != "delay", (f, rs, ra, st, cls)
        if d.action == "delay":
            delays += 1
            assert d.delay_s is not None and 0.0 < d.delay_s <= qs.DEFAULT_POLICY.max_delay_s
        else:
            assert d.delay_s is None
        if cls == qs.CLASS_BACKGROUND and not urgent:
            background_non_urgent += 1
    assert seen == len(fracs) * len(resets) * len(ras) * len(statuses) * len(classes) * 4
    assert seen > 1000 and delays > 0 and background_non_urgent > 0   # the grid reaches the case it guards


def test_delay_is_bounded_by_the_cap_and_otherwise_falls_through():
    d = qs.decide(H(0.05, reset=29.0), "background", False)
    assert (d.action, d.delay_s) == ("delay", 29.0)
    assert qs.decide(H(0.05, reset=31.0), "background", False).action == "soft_stop"
    assert qs.decide(H(0.01, reset=31.0), "background", False).action == "downgrade"
    assert qs.decide(H(0.05, reset=31.0), "background", False, qs.Policy(max_delay_s=60.0)).action == "delay"


def test_urgent_background_takes_the_interactive_path():
    assert qs.decide(H(0.05, reset=5.0), "background", True).action == "soft_stop"
    assert qs.decide(H(0.01, reset=5.0), "background", True).action == "downgrade"


def test_every_non_none_decision_names_its_reason_and_where():
    for f in (0.05, 0.01):
        for cls in (qs.CLASS_INTERACTIVE, qs.CLASS_BACKGROUND):
            d = qs.decide(H(f, reset=5.0, limiting="output-tokens"), cls, False)
            assert d.action != "none" and d.reason.endswith(":output-tokens") and d.level in ("low", "critical")
            assert d.detail["fraction"] == f and d.detail["request_class"] == cls


def test_decide_never_raises_on_nonsense():
    for bad in (None, "x", 3, {}, [], object()):
        assert qs.decide(bad, "interactive", False).action == "none"
    assert qs.decide(H(0.05), object(), object()).action in qs.ACTIONS


def test_request_class_and_urgent_are_read_from_headers_and_default_to_interactive():
    assert qs.request_class({}) == qs.CLASS_INTERACTIVE and qs.request_class(None) == qs.CLASS_INTERACTIVE
    assert qs.request_class({"X-Cheaper-Background": "1"}) == qs.CLASS_BACKGROUND
    assert qs.request_class(Headers({"x-cheaper-background": "true"})) == qs.CLASS_BACKGROUND
    assert qs.request_class({"x-cheaper-background": "0"}) == qs.CLASS_INTERACTIVE
    assert qs.request_class({"x-cheaper-background": "1", "x-cheaper-latency-sensitive": "1"}) \
        == qs.CLASS_INTERACTIVE
    assert qs.is_urgent({"x-cheaper-urgent": "yes"}) and not qs.is_urgent({}) \
        and not qs.is_urgent({"x-cheaper-urgent": "no"})


def test_policy_from_env_falls_back_on_nonsense():
    p = qs.policy_from_env({"CHEAPER_QUOTA_LOW": "0.2", "CHEAPER_QUOTA_CRITICAL": "0.05",
                            "CHEAPER_QUOTA_MAX_DELAY_S": "10"})
    assert (p.low, p.critical, p.max_delay_s) == (0.2, 0.05, 10.0)
    for bad in ({"CHEAPER_QUOTA_LOW": "abc"}, {"CHEAPER_QUOTA_LOW": "0.02", "CHEAPER_QUOTA_CRITICAL": "0.2"},
                {"CHEAPER_QUOTA_MAX_DELAY_S": "-1"}, {"CHEAPER_QUOTA_LOW": "nan"}):
        q = qs.policy_from_env(bad)
        assert 0 < q.critical < q.low <= 0.5 and 0.5 <= q.max_delay_s <= 300.0


# ------------------------------------------------------------------------- the waste detector


def para(i):
    """~270 characters of text that never repeats a block and contains no sign-off phrase."""
    return " ".join(f"w{(i * 7919 + j * 104729) % 99991}" for j in range(40)) + ".\n"


UNIT = "Here is the final summary of the result and the steps we took to get there, restated once more. "
SIGN = "Hope this helps! Let me know if you have any other questions.\n"
INTRO = "".join(para(i) for i in range(10))
MID = "".join(para(100 + i) for i in range(4))
LOOP = UNIT * 30

assert len(UNIT) >= 80                                   # a unit long enough to count as a block


def feed_in_chunks(text, size, **kw):
    d = qs.WasteDetector(**kw)
    for i in range(0, len(text), size):
        d.feed(text[i:i + size])
    d.mark_complete()
    return d


def test_periodic_tail_primitive_with_a_positive_and_a_negative_control():
    assert qs._periodic_tail("xyz" + "abcd" * 4, 3, 3, 9) == (4, 16)
    assert qs._periodic_tail("abcdefghijklmnop", 3, 3, 9) is None
    assert qs._periodic_tail("ab" * 100, 80, 3, 100) is None            # a unit under min_unit never counts


def test_a_loop_that_also_keeps_going_after_a_sign_off_is_aborted():
    text = INTRO + SIGN + MID + LOOP
    r = qs.detect_waste(text)
    assert r.status == "abort" and r.repeat and r.cont and r.reason == "repeat_and_continue_after_signoff"
    assert r.abort_char % 1000 == 0 and 0 < r.abort_char < len(text) and r.tokens_after_est > 0
    d = qs.WasteDetector()
    d.feed(text[:r.abort_char - 1])
    assert d.verdict == "continue"                                       # not before the checkpoint
    d.feed(text[r.abort_char - 1:])
    assert d.verdict == "abort"


def test_repetition_alone_does_not_abort():
    r = qs.detect_waste(INTRO + LOOP)                                   # no sign-off anywhere
    assert r.repeat is True and r.cont is False
    assert r.status == "watch" and r.reason == "one_signal_only:repeat" and r.abort_char is None


def test_continuing_after_a_sign_off_alone_does_not_abort():
    r = qs.detect_waste(INTRO + SIGN + "".join(para(200 + i) for i in range(40)))
    assert r.cont is True and r.repeat is False
    assert r.status == "watch" and r.reason == "one_signal_only:continue" and r.abort_char is None


def test_a_long_valid_answer_with_legitimate_repetition_is_not_cut():
    table = "| item | count | state |\n|---|---|---|\n" + "".join(
        f"| item-{i} | {i * 37} | ok |\n" for i in range(300))
    log = "".join(f"2026-12-20T12:{i // 60:02d}:{i % 60:02d}Z INFO worker-{i % 7} handled id={i:06d} in {i % 90}ms\n"
                  for i in range(300))
    answer = ("# Report\n" + INTRO + table + "Let me know if you want the long version.\n" + MID + log
              + "".join(para(300 + i) for i in range(30)) + table + log)
    assert len(answer) > 20000
    r = qs.detect_waste(answer)
    assert r.status != "abort" and r.abort_char is None
    assert r.cont is True                      # a signal DID fire, so this test is not vacuous


def test_a_block_repeated_only_at_the_very_end_is_not_cut_but_a_continuing_loop_is():
    unit = (UNIT * 2)[:150]
    kw = dict(check_every=100, window=2000)
    base = INTRO + SIGN + MID
    pad = (50 - len(base)) % 100                     # so that base + three units ends on a checkpoint
    filler = (base + para(900))[:len(base) + pad]
    ends = filler + unit * 3
    assert len(ends) % 100 == 0
    r = qs.detect_waste(ends, **kw)
    assert r.repeat is True and r.cont is True                          # both seen at the last checkpoint
    assert r.status != "abort" and r.abort_char is None                 # but only ONE checkpoint saw the loop
    assert qs.detect_waste(filler + unit * 8, **kw).status == "abort"   # it persisted, so it is cut


@pytest.mark.parametrize("text", [INTRO + SIGN + MID + LOOP, INTRO + LOOP, INTRO + SIGN + MID * 20])
def test_the_result_does_not_depend_on_how_the_stream_was_chunked(text):
    want = feed_in_chunks(text, len(text)).result().to_dict()
    for size in (1, 7, 333, 5000):
        assert feed_in_chunks(text, size).result().to_dict() == want, size


def test_a_sign_off_split_across_chunks_is_still_seen():
    text = "a" * 500 + "Hope this helps" + "b" * 2000
    for size in (1, 3, 16):
        d = feed_in_chunks(text, size)
        assert d._m_end == 500 + len("Hope this helps"), size


def test_a_tool_use_stream_is_skipped_and_never_aborted():
    d = qs.WasteDetector()
    d.note_unsafe_block()
    d.feed(INTRO + SIGN + MID + LOOP)
    d.mark_complete()
    assert d.verdict == "skip"
    r = d.result()
    assert r.status == "skipped" and r.reason == "tool_use" and r.abort_char is None


def test_an_unfinished_stream_reports_incomplete_unless_it_already_aborted():
    d = qs.WasteDetector()
    d.feed(INTRO + LOOP[:600])
    assert d.result().status == "incomplete"
    d2 = qs.WasteDetector()
    d2.feed(INTRO + SIGN + MID + LOOP)
    assert d2.result().status == "abort" and d2.verdict == "abort"      # abort stands without message_stop


def test_the_detector_never_raises_and_a_fault_means_skip():
    d = qs.WasteDetector()
    d.feed(None)
    d.feed(123)
    assert d.result().status == "skipped" and d.verdict == "skip"
    d.feed("later text is ignored once skipped")
    assert qs.WasteDetector().result().status == "incomplete"          # nothing fed, stream not finished


def test_memory_is_bounded_and_the_cap_stops_the_checks():
    d = qs.WasteDetector()
    for i in range(0, 1200):
        d.feed(para(i))
    assert d._total > 250000 and len(d._buf) < d.window + d.check_every + 600
    small = qs.WasteDetector(max_chars=5000)
    small.feed("".join(para(i) for i in range(100)))
    small.mark_complete()
    assert small.result().capped is True and small.verdict == "continue"


def test_the_result_holds_no_text():
    r = qs.detect_waste(INTRO + SIGN + MID + LOOP).to_dict()
    assert set(r) == {"status", "reason", "repeat", "continue", "abort_char", "chars_total",
                      "tokens_after_est", "tokens_basis", "capped"}
    assert all(isinstance(v, (str, int, bool, type(None))) for v in r.values())
    assert "Hope this helps" not in json.dumps(r)


def test_a_checkpoint_stays_far_inside_the_latency_budget():
    d = qs.WasteDetector()
    worst = 0.0
    text = INTRO + SIGN + MID + LOOP
    for i in range(0, len(text), 1000):
        t0 = time.perf_counter()
        d.feed(text[i:i + 1000])
        worst = max(worst, (time.perf_counter() - t0) * 1000.0)
    assert worst < lk.LATENCY_BUDGET_MS, worst


# ----------------------------------------------------------------------------- soft-stop hint


def test_soft_stop_appends_to_the_last_user_turn_and_leaves_the_prefix_objects_alone():
    body = turns(3, chunk=300, system=[{"type": "text", "text": "sys"}], model=MODEL)
    plan = qs.plan_soft_stop(body)
    assert plan.apply and plan.reason == "ok"
    out = qs.apply_soft_stop(body, plan)
    assert out is not body and out["messages"][-1]["content"][-1] == {"type": "text", "text": qs.SOFT_STOP_HINT}
    assert out["system"] is body["system"] and out["messages"][0] is body["messages"][0]
    assert body["messages"][-1]["content"][-1]["text"].startswith("u3 ")      # the original is untouched
    s = qs.apply_soft_stop(BODY, qs.plan_soft_stop(BODY))
    assert s["messages"][0]["content"].endswith(qs.SOFT_STOP_HINT)
    assert BODY["messages"][0]["content"].endswith("works")
    assert qs.apply_soft_stop(body, qs.SoftStopPlan(False, "x")) is body
    assert not qs.plan_soft_stop(turns(1, tools=[tool()])).apply


@pytest.mark.parametrize("body,provider,why", [
    ({"model": MODEL, "messages": [{"role": "user", "content": "hi"}], "tools": [{"name": "t"}]},
     "anthropic", "has_tools"),
    ({"model": MODEL, "messages": [{"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "x", "content": "ok"}]}]}, "anthropic", "tool_result_turn"),
    (BODY, "openai", "provider"),
    ("not a body", "anthropic", "shape"),
    ({"model": MODEL, "messages": [{"role": "assistant", "content": "hi"}]}, "anthropic", "no_user_turn"),
])
def test_soft_stop_skips_exactly_where_the_budget_layer_skips(body, provider, why):
    p = qs.plan_soft_stop(body, provider=provider)
    assert p.apply is False and p.reason == why


def test_the_soft_stop_never_stacks_with_the_budget_hint_or_with_itself():
    hinted = ob.apply_budget(BODY, ob.BudgetPlan(True, "ok", "explain", 500))
    assert ob.hint_text(500) in hinted["messages"][0]["content"]
    p = qs.plan_soft_stop(hinted)
    assert p.apply is False and p.reason == "already_hinted"
    once = qs.apply_soft_stop(BODY, qs.plan_soft_stop(BODY))
    assert qs.plan_soft_stop(once).reason == "already_hinted"
    # and through the entry point, in `on`, with low headroom: the body comes back untouched
    sink = lk.MemorySink()
    out, ctx = qs.pre_forward(hinted, headers={}, session="s", sink=sink, model=MODEL,
                              env={"CHEAPER_LAYER_QUOTA": "on"}, tracker=tracker_with(LOW), now=NOW + 1)
    assert out is hinted and ctx.applied is False
    ev = sink.by_layer("quota")[0]
    assert ev.action == "shadow" and ev.detail["soft_stop_skip"] == "already_hinted"


# ------------------------------------------------------------------- the entry point and rows


def run(body=BODY, *, mode, headers=None, tracker=None, env_extra=None):
    sink = lk.MemorySink()
    env = {"CHEAPER_LAYER_QUOTA": mode, **(env_extra or {})}
    out, ctx = qs.pre_forward(body, headers=headers if headers is not None else {}, session="s1", sink=sink,
                              model=MODEL, env=env, tracker=tracker or tracker_with(LOW), now=NOW + 1)
    return out, ctx, sink


def test_off_by_default_reads_nothing_and_records_nothing():
    sink = lk.MemorySink()
    out, ctx = qs.pre_forward(BODY, headers={}, session="s", sink=sink, model=MODEL, env={},
                              tracker=tracker_with(LOW), now=NOW)
    assert out is BODY and ctx is None and sink.events == []


def test_shadow_records_the_decision_and_never_changes_the_request():
    out, ctx, sink = run(mode="shadow")
    assert out is BODY and ctx.applied is False
    [ev] = sink.by_layer("quota")
    assert (ev.mode, ev.action, ev.applied) == ("shadow", "shadow", False)
    assert ev.reason == "low_headroom:output-tokens" and ev.est_tokens_avoided is None
    assert ev.detail["decision"] == "soft_stop" and ev.detail["fraction"] == 0.075 and ev.detail["urgent"] is False
    assert 0.0 <= ev.overhead_ms < lk.LATENCY_BUDGET_MS


def test_on_changes_the_request_only_for_a_soft_stop():
    out, ctx, sink = run(mode="on")
    assert out is not BODY and out["messages"][0]["content"].endswith(qs.SOFT_STOP_HINT) and ctx.applied
    [ev] = sink.by_layer("quota")
    assert (ev.action, ev.applied) == ("apply", True)


def test_on_never_acts_on_delay_or_downgrade_it_needs_the_handler_for_those():
    out, ctx, sink = run(mode="on", headers={"x-cheaper-background": "1"}, tracker=tracker_with(LOW_SHORT))
    assert ctx.decision.action == "delay" and ctx.decision.delay_s == 20.0
    assert out is BODY and sink.by_layer("quota")[0].detail["needs_handler"] is True
    out2, ctx2, sink2 = run(mode="on", tracker=tracker_with(CRIT))
    assert ctx2.decision.action == "downgrade" and out2 is BODY
    assert sink2.by_layer("quota")[0].detail["needs_handler"] is True


def test_an_urgent_request_is_never_delayed_through_the_entry_point_either():
    for lvl in (LOW_SHORT, CRIT):
        _, ctx, _ = run(mode="shadow", headers={"x-cheaper-background": "1", "x-cheaper-urgent": "1"},
                        tracker=tracker_with(lvl))
        assert ctx.decision.action in ("soft_stop", "downgrade")


def test_unknown_headroom_is_a_recorded_skip_not_an_action():
    out, ctx, sink = run(mode="shadow", tracker=qs.HeadroomTracker())
    [ev] = sink.by_layer("quota")
    assert out is BODY and ev.action == "skip:headroom_unknown" and ev.reason == "headroom_unknown"


def test_the_kill_header_and_the_global_kill_switch_turn_it_off():
    for kw in ({"headers": {"x-cheaper-layers-off": "quota"}}, {"headers": {"x-cheaper-layers-off": "all"}},
               {"env_extra": {"CHEAPER_LAYERS_DISABLE": "1"}}):
        out, ctx, sink = run(mode="on", **kw)
        assert out is BODY and ctx is None and sink.events == []


def test_a_faulty_body_never_raises_out_of_the_entry_point():
    out, ctx, _ = run(None, mode="on")
    assert out is None and ctx is not None and ctx.applied is False


def test_the_overhead_is_far_inside_the_budget():
    tr = tracker_with(LOW)
    ms = []
    for _ in range(200):
        sink = lk.MemorySink()
        qs.pre_forward(BODY, headers={}, session="s", sink=sink, model=MODEL,
                       env={"CHEAPER_LAYER_QUOTA": "on"}, tracker=tr, now=NOW + 1)
        ms.append(sink.events[0].overhead_ms)
    assert lk.p95(ms) < lk.LATENCY_BUDGET_MS


ROW_KEYS = {"decision", "reason", "level", "delay_s", "applied", "mode", "request_class", "urgent", "known",
            "fraction", "limiting", "reset_s", "retry_after_s", "status", "waste", "needs_handler",
            "soft_stop_skip"}


class Rec:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def __call__(self, layer, **kw):
        if self.fail:
            raise RuntimeError("ledger down")
        self.calls.append((layer, kw))
        return True


def test_a_row_is_written_only_when_there_is_something_to_say():
    rec = Rec()
    _, quiet, _ = run(mode="shadow", tracker=qs.HeadroomTracker())
    assert qs.post_usage(quiet, {"request_id": "r0"}, record_event=rec) is False and rec.calls == []
    _, ctx, _ = run(mode="shadow")
    assert qs.post_usage(ctx, {"request_id": "r1"}, record_event=rec, model=MODEL) is True
    [(layer, kw)] = rec.calls
    assert layer == "quota" and kw["tokens_avoided"] == 0 and kw["tokens_spent"] == 0
    assert kw["basis"] == "shadow_decision" and kw["request_id"] == "r1" and kw["session"] == "s1"
    assert kw["detail"]["decision"] == "soft_stop" and kw["detail"]["reason"] and set(kw["detail"]) <= ROW_KEYS
    assert qs.post_usage(None, {}, record_event=rec) is False


def test_a_waste_verdict_alone_earns_a_row_and_a_skipped_one_does_not():
    rec = Rec()
    _, quiet, _ = run(mode="shadow", tracker=qs.HeadroomTracker())
    waste = qs.detect_waste(INTRO + SIGN + MID + LOOP).to_dict()
    assert qs.post_usage(quiet, {"request_id": "r2", "quota_waste": waste}, record_event=rec) is True
    assert rec.calls[0][1]["detail"]["waste"]["status"] == "abort" and set(rec.calls[0][1]["detail"]) <= ROW_KEYS
    skipped = {"status": "skipped", "reason": "tool_use"}
    assert qs.post_usage(quiet, {"request_id": "r3", "quota_waste": skipped}, record_event=rec) is False


def test_a_ledger_failure_is_swallowed():
    _, ctx, _ = run(mode="shadow")
    assert qs.post_usage(ctx, {"request_id": "r4"}, record_event=Rec(fail=True)) is False


def test_the_row_survives_a_round_trip_through_the_real_ledger(tmp_path):
    m = Metrics(str(tmp_path / "metrics.db"))
    _, ctx, _ = run(mode="shadow")
    usage = {"request_id": "req_round_trip", "quota_waste": {"status": "watch", "reason": "one_signal_only:repeat",
                                                              "repeat": True, "continue": False}}
    assert qs.post_usage(ctx, usage, record_event=m.record_layer_event, model=MODEL) is True
    qs.post_usage(ctx, usage, record_event=m.record_layer_event, model=MODEL)       # a replay
    c = sqlite3.connect(m.db_path)
    try:
        rows = c.execute("SELECT layer, request_id, tokens_avoided, tokens_spent, dollars_avoided, basis, detail "
                         "FROM layer_events").fetchall()
    finally:
        c.close()
    assert len(rows) == 1                                                            # idempotent on (request, layer)
    layer, rid, avoided, spent, dollars, basis, detail = rows[0]
    assert (layer, rid, avoided, spent, dollars, basis) == ("quota", "req_round_trip", 0, 0, None, "shadow_decision")
    d = json.loads(detail)
    assert d["decision"] == "soft_stop" and d["waste"]["status"] == "watch" and set(d) <= ROW_KEYS


# ------------------------------------------------------------------------- the handler feed


def test_the_handler_feed_is_a_no_op_while_off_and_copies_only_the_allow_list_when_on():
    up = {"retry-after": "5", "x-api-key": "sk-ant-SECRET", "content-type": "text/event-stream"}
    usage = {}
    qs.note_response(usage, up, {}, env={})
    assert usage == {}
    qs.note_response(usage, up, {}, env={"CHEAPER_LAYER_QUOTA": "shadow"})
    assert usage == {"rate_headers": {"retry-after": "5"}, "rate_header_names": ["retry-after"]}
    assert "SECRET" not in repr(usage)
    qs.note_response(None, up, {}, env={"CHEAPER_LAYER_QUOTA": "on"})            # a bad usage is not an error


def test_a_waste_watch_exists_only_while_on_and_leaves_a_text_free_verdict():
    assert qs.new_waste_watch({}, {}) is None
    assert qs.new_waste_watch({"x-cheaper-layers-off": "quota"}, {"CHEAPER_LAYER_QUOTA": "on"}) is None
    w = qs.new_waste_watch({}, {"CHEAPER_LAYER_QUOTA": "shadow"})
    assert isinstance(w, qs.WasteDetector)
    w.feed(INTRO + SIGN + MID + LOOP)
    usage = {}
    qs.finish_waste_watch(usage, w)
    assert usage["quota_waste"]["status"] == "abort" and "Hope this helps" not in json.dumps(usage)
    qs.finish_waste_watch(usage, None)
    qs.finish_waste_watch(None, w)


def test_the_tracker_is_fed_by_a_429_even_without_headers_and_ignores_a_response_with_none():
    tr = qs.HeadroomTracker()
    got = qs.observe_response({"status": 429, "rate_headers": {"retry-after": "7"}}, model=MODEL, tracker=tr, now=NOW)
    assert got.known and got.exhausted and tr.snapshot(MODEL, NOW + 1).retry_after_s == 7.0
    tr2 = qs.HeadroomTracker()
    assert qs.observe_response({"status": 429}, model=MODEL, tracker=tr2, now=NOW).fraction == 0.0
    tr3 = qs.HeadroomTracker()
    assert qs.observe_response({"status": 200}, model=MODEL, tracker=tr3, now=NOW) is qs.UNKNOWN
    assert tr3.counts["observed"] == 0 and qs.observe_response(None, tracker=tr3) is qs.UNKNOWN


def sse(text, tool=False, chunk=400):
    """The parsed events of one streamed answer: a text block (or a tool_use block first)."""
    ev = [{"type": "content_block_start", "index": 0,
           "content_block": {"type": "tool_use" if tool else "text", "text": ""}}]
    ev += [{"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text[i:i + chunk]}}
           for i in range(0, len(text), chunk)]
    return ev + [{"type": "message_stop"}]


def test_watch_event_turns_sse_events_into_a_verdict_and_skips_a_tool_use_block():
    w = qs.WasteDetector()
    for e in sse(INTRO + SIGN + MID + LOOP):
        qs.watch_event(w, e)
    assert w.result().status == "abort"
    t = qs.WasteDetector()
    for e in sse(INTRO + SIGN + MID + LOOP, tool=True):
        qs.watch_event(t, e)
    assert t.result().status == "skipped"


def test_watch_event_ignores_what_it_does_not_understand():
    other = qs.WasteDetector()
    for e in ({"type": "ping"}, {"type": "content_block_delta", "delta": {"type": "input_json_delta"}},
              None, "x", 3, {"type": "content_block_delta", "delta": None}):
        qs.watch_event(other, e)
    qs.watch_event(None, {"type": "message_stop"})
    assert other.result().status == "incomplete" and other.result().chars_total == 0


# ------------------------------------------------------------------------- the module's walls


def test_it_is_a_registered_layer_with_a_live_wired_switch():
    import features as F
    assert "quota" in lk.LAYERS
    assert lk.layer_mode("quota", env={}) == "off"
    assert lk.layer_mode("quota", env={"CHEAPER_LAYER_QUOTA": "shadow"}) == "shadow"
    f = F.BY_ID["quota"]
    assert (f.env, f.wired, f.live, f.default) == ("CHEAPER_LAYER_QUOTA", True, True, "off")


def test_it_imports_nothing_from_the_router_the_fingerprints_the_store_or_the_metrics():
    src = open(qs.__file__, encoding="utf-8").read()
    mods = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Import):
            mods.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module.split(".")[0])
    assert mods, "the import scan found nothing, so it proves nothing"
    assert "layer_kit" in mods and "output_budget" in mods
    banned = {"router", "store", "metrics", "app", "features", "layers", "more_layers"}
    assert not (mods & banned) and not any(m.startswith("fingerprints_") for m in mods), mods
