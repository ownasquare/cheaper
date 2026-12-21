"""prompt_drop: the segmenter, the relevance tracker, the net-cost maths and the shadow plan.

Fixtures are synthetic: four sections with made-up vocabularies and a shared stock of generic words, so a test knows
exactly which segment a turn should (not) be relevant to. Nothing here says anything about real system prompts.
"""

from __future__ import annotations

import builtins
import copy
import dataclasses
import hashlib
import json

import pytest

import cache_prefix as cp
import layer_kit as lk
import prompt_drop as pd
import task_class as tc
import template_select as ts

KEY = "CHEAPER_LAYER_PROMPT_DROP"
SHADOW = {KEY: "shadow"}
THEMES = {
    "billing": "invoice ledger reconcile remittance receivable payable",
    "gitflow": "rebase upstream cherrypick bisect changelog",
    "safety": "irreversible destructive confirm backup snapshot",
    "format": "markdown bullets heading tables emphasis",
}
COMMON = "always should before after never whenever things"      # generic words: in every section


def section(title: str, theme: str, copies: int = 14) -> str:
    return f"# {title}\n" + ((COMMON + " " + THEMES[theme] + ". ") * copies) + "\n"


SYSTEM_TEXT = "".join(section(t.title(), t) for t in THEMES)
SYSTEM = [{"type": "text", "text": SYSTEM_TEXT}]
EXPLAIN = "Explain the quarterly overview"


def seg_of(theme: str, system=SYSTEM):
    word = THEMES[theme].split()[0]
    hit = [s for s in pd.segment_system(system) if word in s.terms]
    assert len(hit) == 1, (theme, len(hit))
    return hit[0]


def user(text):
    return {"role": "user", "content": text}


def asst(text="Here is a summary.", tool=None, args=None):
    blocks = [{"type": "text", "text": text}]
    if tool:
        blocks.append({"type": "tool_use", "id": "t1", "name": tool, "input": args or {}})
    return {"role": "assistant", "content": blocks}


def tool_result():
    return {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]}


def conv(n: int, text: str = EXPLAIN) -> list:
    """n messages (odd), user first, alternating, ending on a user turn."""
    return [user(text) if i % 2 == 0 else asst() for i in range(n)]


def mk(system=SYSTEM, messages=None, model="claude-sonnet-5-5") -> dict:
    return {"model": model, "max_tokens": 1024, "system": system, "messages": messages or conv(1)}


def drive(tr, session, k, *, text=EXPLAIN, system=SYSTEM, **kw):
    """k requests of one session, the conversation growing by a round trip each time; returns the last Plan."""
    plan = None
    for i in range(k):
        plan = pd.shadow(mk(system, conv(2 * i + 1, text)), None, SHADOW, session=session, tracker=tr, **kw)
    return plan


@pytest.fixture(autouse=True)
def _fresh():
    pd.COUNTERS.reset()
    pd.TRACKER.__init__()
    yield


# ----------------------------------------------------------------------------- segmentation


def test_the_pieces_of_a_block_concatenate_back_to_it_exactly():
    texts = [SYSTEM_TEXT, "a\r\n# b\r\n" + "x" * 900 + "\r\n# c\r\n" + "y" * 900, "# only a heading", "plain",
             "<a>\n" + "z" * 900 + "\n</a>\n<b>\n" + "w" * 900 + "\n</b>\ntail"]
    for t in texts:
        for min_chars in (0, 50, 800, 5000):
            spans = pd._bounds(t, min_chars)
            assert "".join(t[a:b] for a, b in spans) == t
            assert spans[0][0] == 0 and spans[-1][1] == len(t)
            assert all(spans[i][1] == spans[i + 1][0] for i in range(len(spans) - 1))


def test_a_block_with_four_sections_splits_into_four_segments():
    segs = pd.segment_system(SYSTEM)
    assert len(segs) == 4 and [s.kind for s in segs] == ["section"] * 4
    assert sum(s.chars for s in segs) == len(SYSTEM_TEXT)
    assert all(s.block == 0 and not s.cached for s in segs)


def test_a_heading_inside_a_fenced_code_block_is_not_a_split():
    text = "# one\n" + "a " * 500 + "\n```sh\n# a shell comment\n" + "b " * 500 + "\n```\n" + "c " * 300
    assert len(pd._bounds(text, 0)) == 1
    unfenced = text.replace("```sh\n", "").replace("```\n", "")
    assert len(pd._bounds(unfenced, 0)) == 2


def test_a_tilde_fence_closes_only_on_a_tilde_fence():
    text = "# one\n~~~\n```\n# not a heading\n~~~\n# two\n"
    assert [a for a, _ in pd._bounds(text, 0)] == [0, text.index("# two")]


def test_top_level_xml_sections_split_and_nested_ones_do_not():
    text = ("<rules>\n" + "r " * 450 + "\n<inner>\n" + "i " * 450 + "\n</inner>\n</rules>\n<style>\n"
            + "s " * 450 + "\n</style>\n")
    spans = pd._bounds(text, 0)
    assert [text[a:b].lstrip().split("\n")[0] for a, b in spans] == ["<rules>", "<style>"]


def test_a_short_section_runs_on_into_the_one_after_it():
    text = "# a\n" + "x" * 900 + "\n# tiny\nshort\n# b\n" + "y" * 900 + "\n"
    spans = pd._bounds(text, 800)
    assert len(spans) == 2 and text[spans[0][0]:spans[0][1]].startswith("# a")
    second = text[spans[1][0]:spans[1][1]]
    assert second.startswith("# tiny") and "# b" in second
    assert len(pd._bounds("# a\nshort\n# b\nshort\n", 800)) == 1
    assert all(b - a >= 800 for a, b in spans)


def test_a_section_of_exactly_min_chars_closes_its_piece_and_one_char_less_does_not():
    tail = "# b\n" + "y" * 900
    exact = "# a\n" + "x" * 795 + "\n" + tail            # the first section is 800 chars
    short = "# a\n" + "x" * 794 + "\n" + tail            # 799
    assert len(exact.split("# b")[0]) == 800 and len(short.split("# b")[0]) == 799
    assert len(pd._bounds(exact, 800)) == 2 and len(pd._bounds(short, 800)) == 1


def test_a_short_tail_is_merged_too():
    assert len(pd._bounds("# a\n" + "x" * 900 + "\n# tail\nshort", 800)) == 1


def test_a_string_system_is_one_block_and_a_list_keeps_its_block_indexes():
    s = pd.segment_system("plain system text")
    assert len(s) == 1 and s[0].block == 0 and s[0].kind == "block"
    blocks = [{"type": "text", "text": "first"}, {"type": "image"}, {"type": "text", "text": ""},
              {"type": "text", "text": "fourth", "cache_control": {"type": "ephemeral"}}]
    assert [(g.block, g.cached) for g in pd.segment_system(blocks)] == [(0, False), (3, True)]


def test_split_false_gives_one_segment_per_block():
    segs = pd.segment_system(SYSTEM, split=False)
    assert len(segs) == 1 and segs[0].kind == "block" and segs[0].digest == pd.sha256_text(SYSTEM_TEXT)


def test_the_digest_is_the_sha256_the_template_select_registry_keys_on():
    seg = pd.segment_system(SYSTEM, split=False)[0]
    assert seg.digest == ts.sha256_text(SYSTEM_TEXT) == hashlib.sha256(SYSTEM_TEXT.encode()).hexdigest()
    assert seg.d12 == seg.digest[:12] and seg.block_sha == seg.digest


def test_segmenting_is_deterministic_and_memoised_on_the_blocks():
    a = pd.segment_system(SYSTEM)
    assert pd.segment_system(copy.deepcopy(SYSTEM)) is a
    assert pd.segment_system(SYSTEM, min_chars=10) is not a
    assert [s.digest for s in pd.segment_system(SYSTEM)] == [s.digest for s in a]


def test_generic_words_are_not_distinctive_and_each_theme_is():
    segs = pd.segment_system(SYSTEM)
    for w in COMMON.split():
        assert all(w not in s.terms for s in segs)
    for theme in THEMES:
        s = seg_of(theme)
        assert set(THEMES[theme].split()) <= s.terms
        assert all(not (set(THEMES[o].split()) & s.terms) for o in THEMES if o != theme)


def test_terms_are_lowercase_bounded_and_letters_only():
    words = " ".join("Word%s%sabc%s" % (chr(97 + i % 26), chr(97 + i // 26), "z" * (i % 7)) for i in range(200))
    s = pd.segment_system("# t\n" + words)[0]
    assert s.terms and len(s.terms) <= pd.MAX_TERMS
    assert all(t == t.lower() and t.isalpha() and len(t) >= pd.TERM_MIN_LEN for t in s.terms)


def test_a_bad_system_is_an_empty_tuple_and_never_raises():
    for bad in (None, 7, [], [None], [{"type": "text"}], {"type": "text", "text": "x"}, "   "):
        assert pd.segment_system(bad) == ()


# ----------------------------------------------------------------------------- what a turn says


def test_turn_text_is_the_last_user_text_and_the_last_assistant_text_and_tool_call():
    msgs = [user("first question about invoice"), asst("old answer rebase"),
            user("second about markdown"), asst("calling", tool="bisect", args={"path": "changelog"}),
            tool_result()]
    text = pd.turn_text(mk(messages=msgs))
    assert "bisect" in text and "changelog" in text and "calling" in text
    assert "invoice" not in text and "rebase" not in text and "markdown" not in text   # earlier turns


def test_thinking_images_and_tool_results_are_never_read():
    msgs = [user("hello"), {"role": "assistant", "content": [
        {"type": "thinking", "thinking": "snapshot backup", "signature": "x"},
        {"type": "text", "text": "plain"}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "destructive"},
                                     {"type": "image", "source": {}}]}]
    assert not ({"snapshot", "backup", "destructive"} & pd.turn_terms(mk(messages=msgs)))


def test_relevance_counts_shared_distinctive_words_and_only_those():
    s = seg_of("gitflow")
    assert pd.relevance(s, frozenset({"rebase", "bisect", "whenever"})) == 2
    assert pd.relevance(s, frozenset({"invoice"})) == 0
    assert pd.relevance(s, frozenset()) == 0


def test_a_tool_call_in_the_last_assistant_turn_makes_its_segment_relevant():
    msgs = [user(EXPLAIN), asst("on it", tool="run", args={"cmd": "git rebase upstream"}), tool_result()]
    terms = pd.turn_terms(mk(messages=msgs))
    assert pd.relevance(seg_of("gitflow"), terms) >= 2 and pd.relevance(seg_of("billing"), terms) == 0


def test_a_tool_result_turn_classifies_as_default_and_a_human_turn_does_not():
    assert pd.classify(mk(messages=[user(EXPLAIN), asst(), tool_result()])) == tc.DEFAULT
    assert pd.classify(mk(messages=conv(1))) == tc.EXPLAIN
    assert pd.classify("not a body") == tc.DEFAULT


# ----------------------------------------------------------------------------- net cost
# Known answers, worked by hand from the multipliers: read 0.1, write 1.25 (write - read = 1.15).


def test_session_gain_is_the_write_not_made_plus_a_read_not_made_per_later_call():
    assert pd.session_gain(1000, 203) == pytest.approx(21_450.0)       # 1000 * (1.25 + 202 * 0.1)
    assert pd.session_gain(1000, 1) == pytest.approx(1_250.0)
    assert pd.session_gain(0, 203) == 0 and pd.session_gain(1000, 0) == 0 and pd.session_gain(-5, 9) == 0


def test_switch_penalty_is_the_prefix_written_instead_of_read():
    assert pd.switch_penalty(256_116) == pytest.approx(294_533.4)       # 256116 * 1.15
    assert pd.switch_penalty(-5) == 0


def test_switch_breakeven_calls_known_answers():
    assert pd.switch_breakeven_calls(256_116, 1_000) == 2934            # 255116 * 1.15 / 100 = 2933.83
    assert pd.switch_breakeven_calls(256_116, 10_000) == 284            # 246116 * 1.15 / 1000 = 283.03
    assert pd.switch_breakeven_calls(256_116, 1_000, read=0.05) == 6123  # 255116 * 1.2 / 50 = 6122.78
    assert pd.switch_breakeven_calls(256_116, 0) is None and pd.switch_breakeven_calls(5, 10, read=0) is None


def test_a_cheaper_read_makes_a_mid_session_drop_pay_back_later():
    base = pd.switch_breakeven_calls(256_116, 5_000)
    assert pd.switch_breakeven_calls(256_116, 5_000, read=0.05) > base
    assert pd.switch_breakeven_calls(256_116, 5_000, read=0.025) > pd.switch_breakeven_calls(
        256_116, 5_000, read=0.05)


def test_flip_net_is_the_saving_until_the_restore_minus_the_rewrite():
    assert pd.flip_net(1000, 256_116, 2) == pytest.approx(1_250.0 - 294_533.4)
    assert pd.flip_net(1000, 256_116, 1) == pd.flip_net(1000, 256_116, 2)        # a restore is at call 2 at the earliest
    assert pd.flip_net(1000, 256_116, 2935) == pytest.approx(16.6)               # 294550 - 294533.4


def test_the_flip_breakeven_call_is_the_first_restore_that_stops_losing():
    k = pd.flip_breakeven_call(1000, 256_116)
    assert k == 2935
    assert pd.flip_net(1000, 256_116, k) >= 0 > pd.flip_net(1000, 256_116, k - 1)
    assert pd.flip_breakeven_call(0, 256_116) is None
    assert pd.flip_breakeven_call(1000, 10) == 2          # a tiny prefix is repaid at once


def test_max_flip_probability_known_answer_and_edges():
    g = pd.session_gain(1000, 203)
    f = pd.flip_net(1000, 256_116, 100)
    assert pd.max_flip_probability(1000, 256_116, 203, 100) == pytest.approx(g / (g - f))
    assert pd.max_flip_probability(1000, 256_116, 203, 100) == pytest.approx(0.0703, abs=1e-4)
    assert pd.max_flip_probability(1_000_000, 256_116, 203, 100) == 1.0        # a flip that still nets >= 0
    assert pd.max_flip_probability(0, 256_116, 203, 100) == 0.0
    assert pd.max_flip_probability(1000, 256_116, 0, 100) == 0.0


def test_a_bigger_drop_survives_a_likelier_flip():
    ps = [pd.max_flip_probability(d, 256_116, 203, 100) for d in (250, 1000, 5000, 20000)]
    assert ps == sorted(ps) and len(set(ps)) == 4


def test_wilson_upper_is_one_without_sessions_and_shrinks_with_evidence():
    assert pd.wilson_upper(0, 0) == 1.0
    assert pd.wilson_upper(0, 10) > pd.wilson_upper(0, 100) > pd.wilson_upper(0, 1000)
    assert pd.wilson_upper(5, 100) > pd.wilson_upper(0, 100)
    assert pd.wilson_upper(100, 100) <= 1.0


def test_two_percent_needs_133_silent_sessions_and_not_one_fewer():
    assert pd.min_sessions_for() == 133
    assert pd.wilson_upper(0, 133) <= 0.02 < pd.wilson_upper(0, 132)
    assert pd.wilson_upper(0, 133) == pytest.approx(2.706025 / (133 + 2.706025), rel=1e-9)
    for bad in (0, 1, -0.5, 2):
        with pytest.raises(ValueError):
            pd.min_sessions_for(bad)


def test_the_constants_the_doc_quotes_are_the_ones_in_the_module():
    assert (pd.READ_MULT, pd.WRITE_MULT, pd.WINDOW, pd.MAX_REL_RATE) == (0.1, 1.25, 6, 0.02)
    assert (pd.MEDIAN_SESSION_CALLS, pd.MEDIAN_PROMPT_TOKENS) == (203, 256_116)
    assert pd.ELIGIBLE == (tc.SUMMARIZE, tc.EXPLAIN, tc.REVIEW) and not set(pd.ELIGIBLE) & set(tc.CRITICAL)


# ----------------------------------------------------------------------------- the tracker

SEGS = pd.segment_system(SYSTEM)
SILENT = pd.turn_terms(mk(messages=conv(1)))
LOUD = frozenset({"invoice"})


def test_zero_relevance_is_unknown_until_a_full_window_and_then_true_for_a_silent_segment():
    tr = pd.Tracker()
    d = seg_of("safety").d12
    for _ in range(pd.WINDOW):
        assert tr.zero_relevance("s", tc.EXPLAIN, d) is None
        tr.observe("s", tc.EXPLAIN, SEGS, SILENT)
    assert tr.zero_relevance("s", tc.EXPLAIN, d) is True


def test_a_relevant_turn_inside_the_window_blocks_and_ages_out_of_it():
    tr = pd.Tracker()
    d = seg_of("billing").d12
    for _ in range(pd.WINDOW):
        tr.observe("s", tc.EXPLAIN, SEGS, SILENT)
    tr.observe("s", tc.EXPLAIN, SEGS, LOUD)
    assert tr.zero_relevance("s", tc.EXPLAIN, d) is False
    for _ in range(pd.WINDOW - 1):
        tr.observe("s", tc.EXPLAIN, SEGS, SILENT)
        assert tr.zero_relevance("s", tc.EXPLAIN, d) is False
    tr.observe("s", tc.EXPLAIN, SEGS, SILENT)
    assert tr.zero_relevance("s", tc.EXPLAIN, d) is True


def test_windows_are_per_class_and_per_session():
    tr = pd.Tracker()
    d = seg_of("safety").d12
    for _ in range(pd.WINDOW):
        tr.observe("s", tc.EXPLAIN, SEGS, SILENT)
    assert tr.zero_relevance("s", tc.REVIEW, d) is None and tr.zero_relevance("other", tc.EXPLAIN, d) is None
    assert tr.zero_relevance("s", tc.EXPLAIN, "0" * 12) is None


def test_only_mature_sessions_seen_from_their_start_feed_the_cross_session_counts():
    tr = pd.Tracker(mature_turns=3)
    d = seg_of("billing").d12
    for _ in range(3):
        tr.observe("a", tc.EXPLAIN, SEGS, SILENT, early=True)
    assert tr.evidence(tc.EXPLAIN, d) == (1, 0)
    for terms in (LOUD, SILENT, SILENT):                    # relevant before maturity: counted at maturity
        tr.observe("b", tc.EXPLAIN, SEGS, terms, early=True)
    assert tr.evidence(tc.EXPLAIN, d) == (2, 1)
    for _ in range(5):                                       # first seen mid-conversation: never counted
        tr.observe("c", tc.EXPLAIN, SEGS, LOUD, early=False)
    assert tr.evidence(tc.EXPLAIN, d) == (2, 1)
    for _ in range(3):
        tr.observe("d", tc.EXPLAIN, SEGS, SILENT, early=True)
    assert tr.evidence(tc.EXPLAIN, d) == (3, 1)
    tr.observe("d", tc.EXPLAIN, SEGS, LOUD)                  # relevant after maturity: counted, once
    tr.observe("d", tc.EXPLAIN, SEGS, LOUD)
    assert tr.evidence(tc.EXPLAIN, d) == (3, 2)
    assert tr.evidence(tc.REVIEW, d) == (0, 0)


def test_a_critical_turn_after_a_shortenable_start_is_one_flip_counted_when_mature():
    tr = pd.Tracker(mature_turns=3)
    plan = {"a": [tc.EXPLAIN, tc.CODE_FIX, tc.CODE_FIX], "b": [tc.EXPLAIN] * 3, "c": [tc.CODE_FIX] * 3}
    for sid, classes in plan.items():
        for c in classes:
            tr.observe(sid, c, SEGS, SILENT, early=True)
    assert tr.flip_stats(tc.EXPLAIN) == (2, 1) and tr.flip_stats(tc.CODE_FIX) == (1, 0)
    tr.observe("b", tc.CODE_FIX, SEGS, SILENT)               # a flip AFTER maturity
    tr.observe("b", tc.CODE_FIX, SEGS, SILENT)
    assert tr.flip_stats(tc.EXPLAIN) == (2, 2)
    assert tr.flip_stats(tc.SUMMARIZE) == (0, 0)


def test_a_tool_result_turn_keeps_the_class_of_the_last_human_turn_and_a_default_human_turn_stays_default():
    tr = pd.Tracker()
    tr.observe("s", tc.EXPLAIN, SEGS, SILENT)
    assert tr.effective_class("s", tc.DEFAULT, has_text=False) == tc.EXPLAIN
    assert tr.effective_class("s", tc.DEFAULT, has_text=True) == tc.DEFAULT
    assert tr.effective_class("new", tc.DEFAULT, has_text=False) == tc.DEFAULT
    assert tr.effective_class("", tc.DEFAULT, has_text=False) == tc.DEFAULT
    tr.observe("s", tc.DEFAULT, SEGS, SILENT)               # a default turn does not overwrite the class
    assert tr.effective_class("s", tc.DEFAULT, has_text=False) == tc.EXPLAIN


def test_sessions_are_bounded_and_the_oldest_is_forgotten():
    tr = pd.Tracker(max_sessions=3)
    for i in range(10):
        tr.observe("s%d" % i, tc.EXPLAIN, SEGS, SILENT)
    assert len(tr) == 3 and tr.first_class("s0") is None and tr.first_class("s9") == tc.EXPLAIN
    tr.forget("s9")
    assert tr.first_class("s9") is None and tr.turns("s9") == 0


def test_a_system_with_more_segments_than_the_cap_tracks_only_the_cap():
    names = ["".join(chr(97 + int(c)) for c in str(i)) + "zzzzzz" for i in range(pd.MAX_KEYS + 6)]
    system = "".join("# h%d\n%s\n" % (i, n) for i, n in enumerate(names))
    segs = pd.segment_system(system, min_chars=0)
    assert len(segs) == pd.MAX_KEYS + 6
    tr = pd.Tracker()
    for _ in range(pd.WINDOW):
        tr.observe("s", tc.EXPLAIN, segs, SILENT)
    assert len(tr._s["s"].keys) == pd.MAX_KEYS and len(tr._s["s"].win) == pd.MAX_KEYS
    assert tr.zero_relevance("s", tc.EXPLAIN, segs[0].d12) is True
    assert tr.zero_relevance("s", tc.EXPLAIN, segs[-1].d12) is None          # beyond the cap: unknown, never dropped


def test_the_cross_session_table_is_bounded(monkeypatch):
    monkeypatch.setattr(pd, "MAX_AGG", 3)
    tr = pd.Tracker(mature_turns=1)
    for i in range(6):
        tr.observe("s%d" % i, tc.EXPLAIN, SEGS, SILENT, early=True)
    assert len(tr._agg) == 3


def test_an_empty_tracker_passed_in_is_used_and_not_replaced_by_the_shared_one():
    tr = pd.Tracker()
    assert len(tr) == 0 and not tr                      # an empty tracker is falsy: `tracker or TRACKER` would drop it
    pd.shadow(mk(), None, SHADOW, session="s", tracker=tr)
    assert len(tr) == 1 and len(pd.TRACKER) == 0


def test_nothing_is_written_to_disk_and_no_prompt_text_reaches_the_tracker_counters_or_plan(monkeypatch):
    def deny(*a, **k):
        raise AssertionError("open() called")
    sentinel = "zanzibarquokka"
    system = [{"type": "text", "text": SYSTEM_TEXT + "# Sentinel\n" + (sentinel + " ") * 300}]
    monkeypatch.setattr(builtins, "open", deny)
    tr = pd.Tracker()
    plans = [drive(tr, "s", 3, system=system, droppable=[seg_of("safety", system).d12])]
    monkeypatch.undo()
    dump = repr(plans) + repr(tr.report()) + repr(pd.COUNTERS.snapshot()) + repr(
        [{a: getattr(st, a) for a in st.__slots__} for st in tr._s.values()]) + repr(tr._agg) + repr(tr._cls)
    assert sentinel not in dump and len(dump) > 200


def test_the_segment_memo_is_bounded():
    for i in range(pd._MEMO_MAX * 2):
        pd.segment_system([{"type": "text", "text": "# t%d\n%s" % (i, "word" * 300)}])
    assert len(pd._MEMO) <= pd._MEMO_MAX


# ----------------------------------------------------------------------------- the shadow plan

GIT_TEXT = "Explain how a rebase against upstream works"


def test_nothing_is_droppable_unless_declared_so_a_silent_prohibition_is_still_kept():
    tr = pd.Tracker()
    plan = drive(tr, "s", pd.WINDOW + 2)
    assert plan.verdict == "none" and plan.declared == 0 and plan.ceiling_tokens == 0 and plan.segments == 4
    # the proxy sees no use of the safety section for a whole window: it WOULD be the first to go
    assert tr.zero_relevance("s", tc.EXPLAIN, seg_of("safety").d12) is True


def test_a_declared_silent_segment_would_be_dropped_and_a_declared_relevant_one_kept():
    tr = pd.Tracker()
    quiet, loud = seg_of("safety"), seg_of("gitflow")
    plan = drive(tr, "s", pd.WINDOW + 1, text=GIT_TEXT, droppable=[quiet.d12, loud.d12], prefix_tokens=2000)
    assert plan.verdict.startswith("switch_") and plan.cls == tc.EXPLAIN and not plan.first_call
    assert {c.d12: c.zero_window for c in plan.candidates} == {quiet.d12: True, loud.d12: False}
    assert plan.ceiling_tokens == quiet.saving_tokens


def test_the_switch_verdict_follows_the_break_even_against_the_calls_left():
    quiet = seg_of("safety")
    be = pd.switch_breakeven_calls(2000, quiet.saving_tokens)
    pays = drive(pd.Tracker(), "a", pd.WINDOW + 1, droppable=[quiet.d12], prefix_tokens=2000, horizon=pd.WINDOW + be)
    late = drive(pd.Tracker(), "b", pd.WINDOW + 1, droppable=[quiet.d12], prefix_tokens=2000, horizon=pd.WINDOW + be - 1)
    assert pays.breakeven_calls == late.breakeven_calls == be
    assert pays.verdict == "switch_pays_within_horizon" and late.verdict == "switch_over_horizon"
    assert pays.penalty_tokens == pytest.approx(pd.switch_penalty(2000 - quiet.saving_tokens))
    assert pays.gain_tokens == pytest.approx(quiet.saving_tokens * pd.READ_MULT * be)


def test_an_undersized_window_holds():
    quiet = seg_of("safety")
    plan = drive(pd.Tracker(), "s", pd.WINDOW, droppable=[quiet.d12], prefix_tokens=2000)
    assert plan.verdict == "held" and plan.candidates[0].zero_window is None and plan.ceiling_tokens == 0


def test_a_pin_on_the_first_call_needs_133_silent_sessions_and_not_one_fewer():
    tr = pd.Tracker(mature_turns=2)
    quiet = seg_of("safety")
    for i in range(132):
        drive(tr, "h%d" % i, 2, droppable=[quiet.d12])
    held = pd.shadow(mk(), None, SHADOW, session="n1", tracker=tr, droppable=[quiet.d12])
    assert held.first_call and held.verdict == "held" and held.candidates[0].sessions == 132
    drive(tr, "h132", 2, droppable=[quiet.d12])
    pin = pd.shadow(mk(), None, SHADOW, session="n2", tracker=tr, droppable=[quiet.d12])
    assert pin.verdict == "pin_candidate" and pin.ceiling_tokens == quiet.saving_tokens
    assert pin.gain_tokens == pytest.approx(pd.session_gain(quiet.saving_tokens, pd.MEDIAN_SESSION_CALLS))
    assert pin.candidates[0].sessions == 133 and pin.candidates[0].upper <= pd.MAX_REL_RATE


def test_one_session_that_used_the_segment_costs_the_pin_its_evidence():
    tr = pd.Tracker(mature_turns=2)
    quiet = seg_of("safety")
    for i in range(200):
        drive(tr, "h%d" % i, 2, droppable=[quiet.d12], text=EXPLAIN if i else "Explain how a backup snapshot works")
    plan = pd.shadow(mk(), None, SHADOW, session="n", tracker=tr, droppable=[quiet.d12])
    assert plan.candidates[0].sessions == 200 and plan.candidates[0].relevant == 1
    assert plan.candidates[0].upper > pd.MAX_REL_RATE and plan.verdict == "held"


def test_a_segment_in_a_block_the_client_anchored_is_never_a_candidate():
    cached = [{"type": "text", "text": SYSTEM_TEXT, "cache_control": {"type": "ephemeral"}}]
    s = seg_of("safety", cached)
    assert s.cached
    plan = drive(pd.Tracker(), "s", pd.WINDOW + 1, system=cached, droppable=[s.d12])
    assert plan.verdict == "skip:cached" and plan.ceiling_tokens == 0 and plan.declared == 1


def test_critical_and_default_classes_are_never_shortened():
    quiet = seg_of("safety")
    for text, cls in (("Fix the crash in the parser", tc.CODE_FIX),
                      ("Write a function that parses dates", tc.CODE_GEN), ("ok thanks", tc.DEFAULT)):
        plan = drive(pd.Tracker(), "s", pd.WINDOW + 1, text=text, droppable=[quiet.d12])
        assert (plan.cls, plan.verdict, plan.ceiling_tokens) == (cls, "skip:class", 0)


def test_a_tool_result_request_is_judged_in_the_class_of_the_human_turn_before_it():
    tr = pd.Tracker()
    pd.shadow(mk(messages=conv(1)), None, SHADOW, session="s", tracker=tr)
    msgs = [user(EXPLAIN), asst("on it", tool="run", args={"cmd": "ls"}), tool_result()]
    plan = pd.shadow(mk(messages=msgs), None, SHADOW, session="s", tracker=tr, droppable=[seg_of("safety").d12])
    assert plan.cls == tc.EXPLAIN


def test_after_a_thinking_block_a_change_is_blocked_by_the_provider_prefix_check():
    quiet, tr = seg_of("safety"), pd.Tracker()
    drive(tr, "s", pd.WINDOW, droppable=[quiet.d12])
    msgs = conv(2 * pd.WINDOW + 1)
    msgs[1] = {"role": "assistant", "content": [{"type": "thinking", "thinking": "x", "signature": "s"},
                                                 {"type": "text", "text": "hi"}]}
    plan = pd.shadow(mk(messages=msgs), None, SHADOW, session="s", tracker=tr, droppable=[quiet.d12])
    assert cp.has_thinking_blocks(mk(messages=msgs)) and plan.verdict == "blocked_prefix_check"
    assert plan.ceiling_tokens == 0 and plan.candidates[0].zero_window is True


def test_a_plan_names_why_it_skipped():
    tr, d = pd.Tracker(), seg_of("safety").d12
    run = lambda body, headers=None, **kw: pd.shadow(body, headers, SHADOW, tracker=tr, droppable=[d], **kw)
    assert run(mk(), session="s").verdict == "held"
    assert run(mk(), {pd.LITERAL_HEADER: "1"}, session="s").verdict == "skip:literal"
    assert run(mk(), {pd.LITERAL_HEADER: "0"}, session="s").verdict != "skip:literal"
    assert run(mk()).verdict == "skip:no_session"
    assert run(mk(system="   "), session="s").verdict == "skip:no_system"
    assert run({"messages": conv(1)}, session="s").verdict == "skip:not_messages"
    assert run("not a body", session="s").verdict == "skip:not_messages"
    assert run({"system": "x", "messages": "no"}, session="s").verdict == "skip:not_messages"


def test_off_is_the_default_and_touches_nothing():
    tr = pd.Tracker()
    for env in ({}, {KEY: "off"}, {KEY: "bogus"}, {KEY: "on", lk.ENV_DISABLE_ALL: "1"}):
        plan = pd.shadow(mk(), None, env, session="s", tracker=tr, droppable=[seg_of("safety").d12])
        assert (plan.mode, plan.verdict) == ("off", "off")
    assert len(tr) == 0 and pd.COUNTERS.snapshot() == {}


def test_the_request_is_never_changed_in_any_mode_across_a_whole_session():
    quiet = seg_of("safety").d12
    for env in (SHADOW, {KEY: "on"}):
        tr = pd.Tracker()
        for i in range(pd.WINDOW + 3):
            body = mk(messages=conv(2 * i + 1))
            before = copy.deepcopy(body)
            pd.shadow(body, None, env, session="s", tracker=tr, droppable=[quiet], prefix_tokens=2000)
            assert body == before and json.dumps(body, sort_keys=True) == json.dumps(before, sort_keys=True)


def _run_on(mode_env):
    quiet = seg_of("safety").d12
    tr, plan = pd.Tracker(), None
    for i in range(pd.WINDOW + 1):
        plan = pd.shadow(mk(messages=conv(2 * i + 1)), None, mode_env, session="s", tracker=tr,
                         droppable=[quiet], prefix_tokens=2000)
    return plan


def test_on_behaves_exactly_as_shadow():
    a, b = _run_on(SHADOW), _run_on({KEY: "on"})
    assert (a.mode, b.mode) == ("shadow", "on") and dataclasses.replace(b, mode="shadow") == a
    assert a.verdict.startswith("switch_")


def test_a_fault_is_counted_and_never_reaches_the_caller():
    class Boom(pd.Tracker):
        def observe(self, *a, **k):
            raise RuntimeError("boom")
    body = mk()
    before = copy.deepcopy(body)
    plan = pd.shadow(body, None, SHADOW, session="s", tracker=Boom())
    assert plan.verdict == "error" and body == before
    assert pd.COUNTERS.snapshot()["prompt_drop.error"] == 1


def test_a_fault_while_segmenting_is_counted_and_gives_no_segments(monkeypatch):
    monkeypatch.setattr(pd, "_text_blocks", lambda system: 1 / 0)
    assert pd.segment_system(SYSTEM) == ()
    assert pd.COUNTERS.snapshot()["prompt_drop.segment_error"] == 1


def test_declared_digests_come_from_the_argument_and_the_header_and_ignore_junk():
    safety, fmt = seg_of("safety"), seg_of("format")
    got = pd.declared_digests({pd.DROPPABLE_HEADER: "%s, ZZZ, 123, %s" % (safety.d12, fmt.d12.upper())},
                              [fmt.digest, "nothex", 5])
    assert got == frozenset({safety.d12, fmt.d12})
    assert pd.declared_digests(None, None) == frozenset() and pd.declared_digests({}, []) == frozenset()


def test_a_digest_in_the_header_makes_the_segment_a_candidate():
    quiet = seg_of("safety")
    tr = pd.Tracker()
    plan = None
    for i in range(pd.WINDOW + 1):
        plan = pd.shadow(mk(messages=conv(2 * i + 1)), {pd.DROPPABLE_HEADER: quiet.d12}, SHADOW,
                         session="s", tracker=tr, prefix_tokens=2000)
    assert plan.declared == 1 and plan.ceiling_tokens == quiet.saving_tokens


def test_counters_name_every_verdict():
    drive(pd.Tracker(), "s", 2)
    snap = pd.COUNTERS.snapshot()
    assert snap["prompt_drop.seen"] == 2 and snap["prompt_drop.verdict.none"] == 2


def test_a_session_first_seen_mid_conversation_never_feeds_the_evidence():
    tr = pd.Tracker(mature_turns=2)
    quiet = seg_of("safety")
    for i in range(3):
        pd.shadow(mk(messages=conv(9 + 2 * i)), None, SHADOW, session="late", tracker=tr, droppable=[quiet.d12])
    assert tr.turns("late") == 3 and tr.first_class("late") == tc.EXPLAIN
    assert tr.evidence(tc.EXPLAIN, quiet.d12) == (0, 0) and tr.flip_stats(tc.EXPLAIN) == (0, 0)


# ----------------------------------------------------------------------------- switches

CASES = [({}, None), ({KEY: "shadow"}, None), ({KEY: "on"}, None), ({KEY: "bogus"}, None),
         ({KEY: " ON "}, None), ({KEY: "on", lk.ENV_DISABLE_ALL: "1"}, None),
         ({KEY: "on", lk.ENV_DISABLE_ALL: "no"}, None), ({KEY: "on"}, {lk.KILL_HEADER: "all"}),
         ({KEY: "on"}, {lk.KILL_HEADER: "prompt_drop"}), ({KEY: "on"}, {lk.KILL_HEADER: "hoist"}),
         ({KEY: "on"}, {lk.KILL_HEADER: "hoist, PROMPT_DROP"}), ({KEY: "shadow"}, {lk.KILL_HEADER: "1"})]


def test_the_mode_is_the_layer_kit_mode_before_and_after_the_layer_is_registered(monkeypatch):
    before = [pd.mode(h, e) for e, h in CASES]
    monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + ("prompt_drop",))
    via_kit = [lk.layer_mode("prompt_drop", h, e) for e, h in CASES]
    assert before == via_kit == [pd.mode(h, e) for e, h in CASES]
    assert before == ["off", "shadow", "on", "off", "on", "off", "on", "off", "off", "on", "off", "off"]


# ----------------------------------------------------------------------------- drafts for a person to approve


def test_a_proposal_removes_the_named_sections_and_nothing_else():
    drop = seg_of("safety")
    out = pd.proposal_text(SYSTEM_TEXT, [drop.d12])
    assert out == SYSTEM_TEXT[:drop.start] + SYSTEM_TEXT[drop.end:] and len(out) == len(SYSTEM_TEXT) - drop.chars
    assert pd.proposal_text(SYSTEM_TEXT, ["0" * 12]) is None
    assert pd.proposal_text(SYSTEM_TEXT, []) is None
    assert pd.proposal_text(SYSTEM_TEXT, [s.d12 for s in pd.segment_system(SYSTEM)]) is None   # a whole block


def test_a_draft_is_not_served_and_an_approved_copy_is_accepted_by_the_real_registry():
    drop = seg_of("safety")
    text = pd.proposal_text(SYSTEM_TEXT, [drop.d12])
    entry = pd.registry_entry(SYSTEM_TEXT, text)
    assert entry["full_sha256"] == pd.sha256_text(SYSTEM_TEXT) and entry["variants"]["short"]["approved_by"] == ""
    draft = ts.Registry.from_document({"version": 1, "system": [entry]})
    assert draft.system == {} and any("no approved variant" in r for r in draft.rejected)
    approved = copy.deepcopy(entry)
    approved["variants"]["short"]["approved_by"] = "a person"
    reg = ts.Registry.from_document({"version": 1, "system": [approved]})
    assert reg.rejected == [] and reg.system[ts.sha256_text(SYSTEM_TEXT)].ladder() == ("short",)


def test_the_real_registry_refuses_an_approved_empty_variant_so_a_whole_block_cannot_be_dropped():
    entry = pd.registry_entry(SYSTEM_TEXT, "")
    entry["variants"]["short"]["approved_by"] = "a person"
    reg = ts.Registry.from_document({"version": 1, "system": [entry]})
    assert reg.system == {} and any("no approved variant" in r for r in reg.rejected)


# ----------------------------------------------------------------------------- latency


def test_the_whole_path_stays_far_inside_the_latency_budget():
    names = list(THEMES)
    big = [{"type": "text", "text": "".join(section("S%d" % i, names[i % 4]) for i in range(40))}]
    declared = [s.d12 for s in pd.segment_system(big)][:5]
    tr, times = pd.Tracker(), []
    for i in range(120):
        body = mk(big, conv(2 * (i % 30) + 1))
        with lk.timed() as t:
            pd.shadow(body, None, SHADOW, session="s%d" % (i % 4), tracker=tr, droppable=declared)
        times.append(t.ms)
    assert len(pd.segment_system(big)) >= 40 and len(times) == 120
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS
