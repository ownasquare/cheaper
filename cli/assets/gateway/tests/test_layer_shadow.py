"""Layer 3, the SHADOW sentinel: what it detects, and that it can only ever watch.

The sentinel notes the moment two independent signals both hold in a streamed answer: a closing
code fence, then a tail that restates what came before. It records that moment and nothing else.
It has no way to cancel a stream, so the worst a bug here can do is produce a wrong measurement,
never a truncated answer. Because it is a measurement, the properties pinned are the ones that
keep the measurement honest:

* BOTH signals are needed. A fence alone, or a stable tail alone, never fires.
* A tail that says something new never fires (the failure the spec warns about: cutting a valid
  long answer).
* The result does not depend on how the text was chunked, so the same answer measured over two
  different networks gives the same number.
* Anything unsafe to reason about (a tool_use block, a stream that did not finish, a very long
  text) is recorded as skipped or incomplete, never as a hypothetical saving.
* The hook that records it writes `tokens_avoided = 0`: a shadow row can never add to a saving.
"""

import copy
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import layers  # noqa: E402
from layers import ShadowSentinel, _novelty, shadow_config_from_env  # noqa: E402

FENCE = "```"
SENT = "The function adds the value to the total and returns the total to the caller. "
PRE = SENT * 2
BLOCK = f"{FENCE}python\ndef add(total, v):\n    return total + v\n{FENCE}\n"
STABLE_TAIL = SENT * 4            # 312 chars, every word trigram already said above
NOVEL_TAIL = ("Remember to run the schema migration before deploying, because last week's "
              "change dropped the old index and every write will now block until it is "
              "rebuilt by hand, so schedule it outside peak hours. ")   # 200+ chars, all new


def run(text, chunk=None, complete=True, output_tokens=1000, tail=200, novelty=0.25):
    s = ShadowSentinel(tail, novelty)
    if chunk is None:
        s.feed(text)
    else:
        for i in range(0, len(text), chunk):
            s.feed(text[i:i + chunk])
    if complete:
        s.mark_complete()
    return s.result(output_tokens)


# ---- both signals, and only both --------------------------------------------

def test_a_closing_fence_followed_by_a_restating_tail_would_fire():
    text = PRE + BLOCK + STABLE_TAIL
    r = run(text)
    cand_end = text.rfind(FENCE, 0, len(PRE + BLOCK)) + 3     # the index just after the closing fence
    assert r["status"] == "would_fire" and r["fences"] == 2
    assert r["fire_char"] == cand_end + 200, "it fires once the full tail window has been seen"
    assert r["chars_total"] == len(text)
    assert r["chars_after"] == len(text) - r["fire_char"]
    assert r["tokens_after_est"] == r["chars_after"] // 4


def test_a_tail_that_says_something_new_never_fires():
    r = run(PRE + BLOCK + NOVEL_TAIL)
    assert r["status"] == "no_fire" and r["fire_char"] is None


def test_a_stable_tail_with_no_closing_fence_never_fires():
    r = run(PRE + STABLE_TAIL)
    assert r["status"] == "no_fire" and r["fences"] == 0


def test_a_block_that_is_never_closed_never_fires():
    r = run(PRE + f"{FENCE}python\nx = 1\n" + STABLE_TAIL)
    assert r["status"] == "no_fire" and r["fences"] == 1


def test_a_tail_shorter_than_the_window_never_fires():
    r = run(PRE + BLOCK + SENT)          # 78 chars after the fence, window is 200
    assert r["status"] == "no_fire"


def test_a_new_block_opening_in_the_tail_voids_the_candidate_and_a_later_close_can_fire():
    first = PRE + BLOCK + SENT[:60]
    text = first + f"{FENCE}sh\nls\n{FENCE}\n" + STABLE_TAIL
    r = run(text)
    second_close = text.rfind(FENCE) + 3
    assert r["fences"] == 4 and r["status"] == "would_fire"
    assert r["fire_char"] == second_close + 200, \
        "the first candidate was voided; the second block's close is what fired"


def test_an_unclosed_block_in_the_tail_cancels_a_pending_candidate():
    # a block closes, 60 restating characters follow, then a NEW block opens and never closes.
    # The answer is mid-block, so a pending candidate from the earlier close must not fire even
    # though what is being written inside the open block repeats earlier words.
    text = PRE + BLOCK + SENT[:60] + f"{FENCE}text\n" + SENT * 3
    r = run(text)
    assert r["fences"] == 3 and r["status"] == "no_fire" and r["fire_char"] is None


def test_a_fence_in_the_same_chunk_as_a_complete_window_does_not_hide_it():
    # the window after the first close is complete and stable, and a LATER fence is in the very
    # same chunk. Judging the window only after scanning that fence would void it and lose the
    # signal, and the result would then depend on chunking.
    text = PRE + BLOCK + STABLE_TAIL + f"{FENCE}sh\nls\n{FENCE}\n"
    cand_end = text.rfind(FENCE, 0, len(PRE + BLOCK)) + 3
    whole = run(text)
    assert whole["status"] == "would_fire" and whole["fire_char"] == cand_end + 200
    assert run(text, chunk=1) == whole


def test_the_novelty_threshold_is_the_dial():
    half = SENT * 2 + NOVEL_TAIL[:100]       # a window that is roughly half repeated, half new
    text = PRE + BLOCK + half + NOVEL_TAIL
    assert run(text, novelty=0.0)["status"] == "no_fire"
    assert run(text, novelty=1.0)["status"] == "would_fire"


# ---- determinism: chunking must not change the answer -----------------------

SAMPLES = [
    PRE + BLOCK + STABLE_TAIL,
    PRE + BLOCK + NOVEL_TAIL,
    PRE + BLOCK + SENT[:60] + f"{FENCE}sh\nls\n{FENCE}\n" + STABLE_TAIL,
    f"{FENCE}a{FENCE}" + SENT * 5,                       # fences adjacent to text, tiny block
    PRE + "``" + "`" + BLOCK + STABLE_TAIL,              # three backticks glued on
]


@pytest.mark.parametrize("i", range(len(SAMPLES)))
@pytest.mark.parametrize("chunk", [1, 2, 3, 5, 7, 64])
def test_chunking_never_changes_the_result(i, chunk):
    assert run(SAMPLES[i], chunk=chunk) == run(SAMPLES[i])


def test_a_fence_split_across_two_chunks_is_still_counted_once():
    s = ShadowSentinel()
    for piece in ["x ``", "`py\n", "y\n``", "`\n"]:
        s.feed(piece)
    assert s.fences == 2


# ---- what is never analysed -------------------------------------------------

def test_a_tool_use_block_skips_the_stream_even_if_it_looks_stable():
    s = ShadowSentinel()
    s.feed(PRE + BLOCK + STABLE_TAIL)
    s.note_unsafe_block()
    s.mark_complete()
    r = s.result(500)
    assert r["status"] == "skipped" and r["reason"] == "tool_use" and r["fire_char"] is None


def test_text_fed_after_a_skip_is_ignored():
    s = ShadowSentinel()
    s.note_unsafe_block()
    s.feed(PRE + BLOCK + STABLE_TAIL)
    assert s.fences == 0 and s.result()["status"] == "skipped"


def test_a_stream_that_never_finished_is_incomplete_not_a_saving():
    r = run(PRE + BLOCK + STABLE_TAIL, complete=False)
    assert r["status"] == "incomplete" and r["tokens_after_est"] is None and r["fire_char"] is None


def test_an_over_long_answer_is_skipped_and_its_text_is_dropped():
    s = ShadowSentinel()
    s.feed("a" * (layers.MAX_TEXT_CHARS + 1))
    s.mark_complete()
    r = s.result(1)
    assert r["status"] == "skipped" and r["reason"] == "too_long" and r["chars_total"] is None
    assert s._text == "", "the text must be released, not held for the rest of the stream"


def test_an_empty_stream_is_no_fire():
    assert run("")["status"] == "no_fire"


# ---- the novelty measure ----------------------------------------------------

def test_novelty_is_zero_for_repeated_text_and_one_for_unseen_text():
    assert _novelty("alpha beta gamma delta", "alpha beta gamma delta") == 0.0
    assert _novelty("alpha beta gamma delta", "something else entirely here") == 1.0


def test_a_window_too_short_to_judge_counts_as_new_information():
    assert _novelty("one two", "one two three four") == 1.0, "cannot tell must not mean stable"
    assert _novelty("", "anything at all") == 1.0


# ---- configuration ----------------------------------------------------------

def test_the_layer_is_off_by_default_and_a_bad_value_falls_back():
    assert shadow_config_from_env({}).enabled is False
    cfg = shadow_config_from_env({"CHEAPER_LAYER_TERMINATE_SHADOW": "on",
                                  "CHEAPER_LAYER_TERMINATE_TAIL_CHARS": "5",
                                  "CHEAPER_LAYER_TERMINATE_NOVELTY": "1.5"})
    assert cfg.enabled and cfg.tail_chars == 200 and cfg.novelty_max == 0.25
    ok = shadow_config_from_env({"CHEAPER_LAYER_TERMINATE_SHADOW": "1",
                                 "CHEAPER_LAYER_TERMINATE_TAIL_CHARS": "300",
                                 "CHEAPER_LAYER_TERMINATE_NOVELTY": "0.1"})
    assert ok.tail_chars == 300 and ok.novelty_max == 0.1


def test_new_sentinel_exists_only_while_the_layer_is_on(monkeypatch):
    monkeypatch.setattr(layers, "SHADOW_CFG", layers.ShadowConfig(enabled=False))
    assert layers.new_sentinel() is None
    monkeypatch.setattr(layers, "SHADOW_CFG", layers.ShadowConfig(enabled=True, tail_chars=40,
                                                                  novelty_max=0.5))
    s = layers.new_sentinel()
    assert isinstance(s, ShadowSentinel) and s._tail == 40 and s._novelty_max == 0.5


def test_the_sentinel_has_no_way_to_cancel_anything():
    public = {n for n in dir(ShadowSentinel) if not n.startswith("_")}
    assert not {n for n in public if "cancel" in n or "abort" in n or "stop" in n or "close" in n}


# ---- the apply_request hook -------------------------------------------------

TOOLS_BODY = {"model": "claude-opus-4-8", "max_tokens": 8, "stream": True,
              "tools": [{"name": "Read", "input_schema": {"type": "object"}}],
              "messages": [{"role": "user", "content": "hi"}]}
RESULT = {"status": "would_fire", "reason": "fence_closed_and_tail_stable", "fences": 2,
          "chars_total": 1000, "fire_char": 700, "chars_after": 300, "tokens_after_est": 75,
          "output_tokens": 400}


@pytest.fixture()
def shadow_on(monkeypatch):
    monkeypatch.setattr(layers, "SHADOW_CFG", layers.ShadowConfig(enabled=True))
    layers.COUNTERS.reset()
    yield layers.COUNTERS
    layers.COUNTERS.reset()


def _call(body, events, trim=False, family="anthropic", headers=None):
    return layers.apply_request(
        body, headers if headers is not None else {"x-api-key": "k"},
        cfg=layers.TrimConfig(enabled=trim), family=family, session="s1",
        model="claude-opus-4-8", record_event=lambda *a, **kw: events.append((a, kw)))


def test_a_streaming_request_records_one_shadow_row_with_zero_tokens_avoided(shadow_on):
    events, headers = [], {"x-api-key": "k"}
    body, h, done = _call(TOOLS_BODY, events, headers=headers)
    assert body is TOOLS_BODY and h == headers, "the shadow layer never changes a request"
    done({"shadow_terminate": dict(RESULT), "request_id": "req_1"})
    (args, kw), = events
    assert args == ("terminate_shadow",)
    assert kw["tokens_avoided"] == 0, "nothing was avoided: the stream ran to its end"
    assert kw["basis"] == "shadow_estimate" and kw["detail"] == RESULT
    assert kw["request_id"] == "req_1" and kw["session"] == "s1" and kw["model"] == "claude-opus-4-8"
    assert shadow_on.snapshot() == {"trim.disabled": 1, "shadow.watching": 1, "shadow.would_fire": 1}


def test_shadow_and_trim_run_together_and_each_writes_its_own_row(shadow_on):
    events = []
    before = copy.deepcopy(TOOLS_BODY)
    body, h, done = _call(TOOLS_BODY, events, trim=True)
    assert "context_management" in body and TOOLS_BODY == before
    done({"shadow_terminate": dict(RESULT), "request_id": "r",
          "applied_edits": [{"type": layers.EDIT_CLEAR_TOOL_USES, "cleared_input_tokens": 9000,
                             "cleared_tool_uses": 3, "cleared_thinking_turns": 0}]})
    assert [a[0] for a, _ in events] == ["trim", "terminate_shadow"]
    assert events[0][1]["tokens_avoided"] == 9000 and events[1][1]["tokens_avoided"] == 0


def test_a_request_that_does_not_stream_is_not_watched(shadow_on):
    events = []
    nostream = {k: v for k, v in TOOLS_BODY.items() if k != "stream"}
    body, h, done = _call(nostream, events)
    assert done is layers._noop
    done({"shadow_terminate": dict(RESULT)})
    assert events == [] and shadow_on.snapshot() == {"trim.disabled": 1,
                                                     "shadow.not_applicable": 1}


def test_another_provider_family_is_not_watched(shadow_on):
    _, _, done = _call(TOOLS_BODY, [], family="openai")
    assert done is layers._noop
    assert shadow_on.snapshot()["shadow.not_applicable"] == 1


@pytest.mark.parametrize("usage", [None, {}, {"shadow_terminate": None},
                                   {"shadow_terminate": "text"}, {"shadow_terminate": [1]}])
def test_a_missing_or_malformed_result_records_nothing_and_is_counted(shadow_on, usage):
    events = []
    _, _, done = _call(TOOLS_BODY, events)
    done(usage)
    assert events == [] and shadow_on.snapshot()["shadow.no_result"] == 1


def test_a_failing_ledger_write_cannot_escape_the_callback(shadow_on):
    def boom(*a, **kw):
        raise RuntimeError("disk full")
    _, _, done = layers.apply_request(
        TOOLS_BODY, {}, cfg=layers.TrimConfig(enabled=False), family="anthropic", session="s",
        model="m", record_event=boom)
    done({"shadow_terminate": dict(RESULT)})           # must not raise
    assert shadow_on.snapshot()["shadow.record_error"] == 1


def test_while_the_layer_is_off_nothing_about_it_is_counted_or_returned_extra(monkeypatch):
    monkeypatch.setattr(layers, "SHADOW_CFG", layers.ShadowConfig(enabled=False))
    layers.COUNTERS.reset()
    events = []
    body, h, done = _call(TOOLS_BODY, events)
    assert done is layers._noop and body is TOOLS_BODY
    assert layers.COUNTERS.snapshot() == {"trim.disabled": 1}
    layers.COUNTERS.reset()
