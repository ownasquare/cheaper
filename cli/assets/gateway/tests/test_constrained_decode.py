"""Known-answer tests for `constrained_decode` (layer 2, the SHADOW grammar-completion detector).

Every expected value is computed BY HAND from the fixture. The groups:

    mode / declared_grammar / make_grammar   the gate, what counts as a declared grammar, and the
                                             fallback to `Unconstrained` for anything unknown
    JsonScanner / LabelScanner               valid, invalid, truncated, unicode, and chunking: the same
                                             answer in one piece or a character at a time gives the
                                             same span
    ConstrainShadow                          the split around the value, statuses, faults, the bound
    plan / make_done                         counters, the row (`tokens_avoided` 0, never a saving) and
                                             that a REAL `Metrics` reads it back through
                                             `layer_shadow_summary("constrain")`
    privacy, latency, the parity with the measurement script, and "not in LAYERS yet"
"""

from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import pytest  # noqa: E402

import constrained_decode as cd  # noqa: E402
import layer_kit as lk  # noqa: E402
import layers  # noqa: E402
import pricing  # noqa: E402
from metrics import Metrics  # noqa: E402

SHADOW = {cd.ENV: "shadow"}


# --------------------------------------------------------------------------------------- mode

def test_the_layer_is_off_by_default_and_a_typo_is_off():
    assert cd.mode(None, {}) == "off"
    assert cd.mode(None, {cd.ENV: "shadwo"}) == "off"
    assert cd.mode(None, {cd.ENV: "off"}) == "off"
    assert cd.mode(None, SHADOW) == "shadow"


def test_on_is_not_built_and_reads_as_shadow():
    assert cd.mode(None, {cd.ENV: "on"}) == "shadow"


def test_the_kill_switches_win():
    assert cd.mode(None, {**SHADOW, lk.ENV_DISABLE_ALL: "1"}) == "off"
    assert cd.mode({lk.KILL_HEADER: "all"}, SHADOW) == "off"
    assert cd.mode({lk.KILL_HEADER: "constrain"}, SHADOW) == "off"
    assert cd.mode({lk.KILL_HEADER: "hoist, constrain"}, SHADOW) == "off"
    assert cd.mode({lk.KILL_HEADER: "hoist"}, SHADOW) == "shadow"     # another layer's switch


# ----------------------------------------------------------------------------- declared_grammar

def test_a_grammar_is_declared_by_header_or_by_a_json_schema_format_and_never_inferred():
    assert cd.declared_grammar({}, {cd.GRAMMAR_HEADER: "json"}) == ("json", "header")
    assert cd.declared_grammar({}, {cd.GRAMMAR_HEADER: "label:yes|no"}) == ("label:yes|no", "header")
    body = {"output_config": {"format": {"type": "json_schema", "schema": {}}}}
    assert cd.declared_grammar(body, {}) == ("json", "output_config")
    # the header wins over the body, and `off` is an explicit opt-out
    assert cd.declared_grammar(body, {cd.GRAMMAR_HEADER: "label:a|b"})[1] == "header"
    assert cd.declared_grammar(body, {cd.GRAMMAR_HEADER: "off"}) == (None, "none")
    # nothing else declares one: not the prompt, not another format type, not a malformed body
    prompt = {"messages": [{"role": "user", "content": "Reply with only JSON."}]}
    assert cd.declared_grammar(prompt, {}) == (None, "none")
    assert cd.declared_grammar({"output_config": {"format": {"type": "text"}}}, {}) == (None, "none")
    assert cd.declared_grammar({"output_config": "json"}, {}) == (None, "none")
    assert cd.declared_grammar(None, None) == (None, "none")


# ------------------------------------------------------------------------------- make_grammar

def test_known_names_build_their_scanners_and_anything_else_is_unconstrained():
    assert isinstance(cd.make_grammar("json"), cd.JsonScanner)
    assert isinstance(cd.make_grammar("JSON"), cd.JsonScanner)
    assert isinstance(cd.make_grammar("label:yes|no"), cd.LabelScanner)
    for bad in ("frobnicate", "", None, "label:", "label: | ", 42):
        assert isinstance(cd.make_grammar(bad), cd.Unconstrained), bad


def test_label_words_are_bounded():
    g = cd.make_grammar("label:" + "|".join("w%d" % i for i in range(40)) + "|" + "x" * 33)
    assert len(g.labels) == cd.MAX_LABELS                       # at most 16
    assert "x" * 33 not in g.labels                             # none over 32 characters


def test_a_registry_can_be_injected_and_a_factory_that_raises_falls_back():
    class Mine:
        name, span, via, buf = "mine", None, None, ""
        def feed(self, text): pass
        def finish(self): pass
    reg = {"mine": lambda arg: Mine(), "boom": lambda arg: 1 / 0}
    assert isinstance(cd.make_grammar("mine", reg), Mine)
    assert isinstance(cd.make_grammar("json", reg), cd.Unconstrained)    # not in THIS registry
    assert isinstance(cd.make_grammar("boom", reg), cd.Unconstrained)


# ------------------------------------------------------------------------------- JsonScanner

def scan(text, chunk=None):
    g = cd.JsonScanner()
    if chunk is None:
        g.feed(text)
    else:
        for i in range(0, len(text), chunk):
            g.feed(text[i:i + chunk])
    return g


def test_a_valid_object_in_prose_is_found_live_with_exact_offsets():
    text = 'Here is the result: {"a": 1, "b": [2, 3]} Hope that helps.'
    g = scan(text)
    # '{' is at 20; `{"a": 1, "b": [2, 3]}` is 21 characters, so the span is (20, 41).
    assert g.span == (20, 41) and g.via == "live"
    assert text[20:41] == '{"a": 1, "b": [2, 3]}'


def test_an_array_needs_two_items_and_scalars_and_empty_objects_are_not_values():
    assert scan("[1, 2]").span == (0, 6)
    for text in ("see [1] above", "{}", "[]", "plain text", "", '"just a string"', "42"):
        g = scan(text)
        g.finish()
        assert g.span is None, text


def test_a_truncated_value_never_closes_and_is_not_found_even_by_the_final_scan():
    for text in ('{"a": ', '{"a": [1, 2', '{"a": "unterminated', 'x {"k": {"n": 1}'):
        assert scan(text).span is None, text
    g = scan('{"a": ')
    g.finish()
    assert g.span is None


def test_a_candidate_that_does_not_parse_is_dropped_and_the_scan_goes_on():
    text = 'use {name} or {x: 1} then {"ok": true}'
    g = scan(text)
    assert g.via == "live" and text[g.span[0]:g.span[1]] == '{"ok": true}'


def test_a_failed_outer_candidate_does_not_hide_a_valid_inner_value():
    text = '{x {"b": 1}} tail'                   # the outer `{x ...}` does not parse; the inner one does
    g = scan(text)
    assert g.via == "live" and text[g.span[0]:g.span[1]] == '{"b": 1}'


def test_a_mismatched_closer_is_rejected():
    # `{"a": [1}` closes the wrong bracket; `[1}` fails the same way; `{"b": 2}` starts at 10.
    g = scan('{"a": [1} {"b": 2}')
    assert g.via == "live" and g.span == (10, 18)


def test_braces_and_escaped_quotes_inside_a_string_do_not_close_the_value():
    text = r'{"k": "a } \" ] b", "n": 1} tail'
    g = scan(text)
    assert g.span == (0, len(text) - len(" tail"))


def test_unicode_offsets_count_characters_not_bytes():
    text = 'é {"k": "ü€"} ✓'
    g = scan(text)
    assert g.span == (2, 13) and text[2:13] == '{"k": "ü€"}'


def test_the_answer_is_the_same_in_any_chunking_including_a_split_escape():
    corpus = [
        'Here: {"a": 1} Done.',
        r'{"k": "a \" b", "n": [1, 2]}',
        '[ {"a": 1}, {"b": 2} ] and more',
        'x {y} {"z": "é"} é',
        '{"a": {"b": {"c": [1, 2, 3]}}}',
        r'{"s": "back\\slash", "t": 1}',
    ]
    for text in corpus:
        whole = scan(text)
        assert whole.span is not None, text
        for size in (1, 2, 3, 7):
            g = scan(text, chunk=size)
            assert (g.span, g.via) == (whole.span, whole.via), (text, size)


def test_a_value_hidden_inside_an_unclosed_outer_brace_is_only_found_after_the_stream_ends():
    text = '{ oops {"b": 1}'
    g = scan(text)
    assert g.span is None                                  # live: the outer candidate never closes
    g.finish()
    assert g.via == "final_scan" and text[g.span[0]:g.span[1]] == '{"b": 1}'


def test_the_candidate_bound_stops_a_flood_of_openers():
    ok = '{"a": 1}'
    assert scan("{x} " * 7 + ok).via == "live"             # the 8th opener is still tried
    g = scan("{x} " * 8 + ok)                              # the 9th is past the bound
    g.finish()
    assert g.span is None and cd.find_span("{x} " * 8 + ok) is None


# ------------------------------------------------------------------------------ LabelScanner

def lab(spec, *chunks):
    g = cd.make_grammar(spec)
    for c in chunks:
        g.feed(c)
    return g


def test_a_label_is_confirmed_by_the_character_after_it():
    g = lab("label:yes|no", "yes", ", because")
    assert g.span == (0, 3) and g.via == "live"
    g = lab("label:yes|no", "  No\n")
    assert g.span == (2, 4) and g.via == "live"               # case-insensitive, leading blanks
    assert lab("label:yes|no", "YES. ").span == (0, 3)


def test_a_label_at_the_very_end_of_the_stream_is_only_found_by_the_final_scan():
    g = lab("label:yes|no", "yes")
    assert g.span is None                                     # "yes" could still become "yesterday"
    g.finish()
    assert g.span == (0, 3) and g.via == "final_scan"


def test_a_longer_word_a_preamble_or_a_regex_character_is_not_a_label():
    for chunks in (("yesterday",), ("Answer: yes",), ("maybe", " later")):
        g = lab("label:yes|no", *chunks)
        g.finish()
        assert g.span is None, chunks
    g = lab("label:a.b|c+d", "axb tail")                       # `.` is a dot, not "any character"
    g.finish()
    assert g.span is None
    assert lab("label:a.b|c+d", "a.b tail").span == (0, 3)


def test_a_reply_that_can_no_longer_begin_with_a_label_stops_buffering():
    g = lab("label:yes|no", "x" * (cd.MAX_LABEL_CHARS + 20))
    assert g._dead is True
    n = len(g.buf)
    g.feed("more text")
    assert len(g.buf) == n


# --------------------------------------------------------------------------- ConstrainShadow

def run(chunks, spec="json", complete=True, tokens=None):
    o = cd.ConstrainShadow(cd.make_grammar(spec))
    for c in chunks:
        o.feed(c)
    if complete:
        o.mark_complete()
    return o.result(tokens)


def test_text_after_a_live_value_is_counted_and_the_row_says_would_fire():
    r = run(['Here: {"a"', ': 1} Done.'], tokens=100)
    # 'Here: ' is 6 characters, the value 8, ' Done.' 6 (5 not blank): 20 in all, one est. token.
    assert (r["status"], r["reason"], r["via"]) == ("would_fire", "value_closed_then_text", "live")
    assert (r["pre_chars"], r["value_chars"], r["chars_after"]) == (6, 8, 5)
    assert (r["chars_total"], r["tokens_after_est"], r["output_tokens"]) == (20, 1, 100)
    assert (r["grammar"], r["source"], r["errors"], r["feeds"]) == ("json", "header", 0, 2)


def test_nothing_but_blanks_after_the_value_is_no_fire():
    r = run(['{"a": 1}\n  '])
    assert (r["status"], r["reason"], r["chars_after"]) == ("no_fire", "value_closed_then_end", 0)


def test_the_tail_is_counted_the_same_in_one_chunk_or_one_character_at_a_time():
    text = '{"a": 1} tail'
    assert run([text])["chars_after"] == 4
    assert run(list(text))["chars_after"] == 4


def test_the_tail_accumulates_over_the_chunks_that_follow_the_value():
    r = run(['{"a": 1}', " more", " text"])
    assert (r["chars_after"], r["tokens_after_est"]) == (8, 2)


def test_a_value_found_only_after_the_stream_ended_is_never_a_saving():
    r = run(['{ oops {"b": 1} tail'])
    # Live scanning found nothing; the final scan finds the inner value and 4 non-blank characters
    # after it, but no cut was possible in-stream, so the status is no_fire and the summary ignores it.
    assert (r["status"], r["reason"], r["via"]) == ("no_fire", "final_scan_only", "final_scan")
    assert r["chars_after"] == 4
    r = run(["yes"], "label:yes|no")
    assert (r["status"], r["reason"], r["chars_after"]) == ("no_fire", "final_scan_only", 0)


def test_a_label_followed_by_text_would_fire():
    r = run(["yes", ", because"], "label:yes|no")
    assert (r["status"], r["pre_chars"], r["value_chars"], r["chars_after"]) == ("would_fire", 0, 3, 8)
    assert r["tokens_after_est"] == 2


def test_no_value_is_no_fire_and_an_unfinished_stream_is_incomplete():
    assert run(["just prose"])["reason"] == "no_value"
    assert run(['{"a": '])["status"] == "no_fire"
    r = run(['{"a": 1} extra'], complete=False)
    assert (r["status"], r["reason"], r["chars_total"]) == ("incomplete", "stream_not_finished", None)


def test_a_tool_use_block_stands_the_observer_down():
    o = cd.ConstrainShadow(cd.make_grammar("json"))
    o.note_unsafe_block()
    o.feed('{"a": 1} tail')
    o.mark_complete()
    r = o.result(50)
    assert (r["status"], r["reason"], r["chars_total"]) == ("skipped", "tool_use", None)


def test_an_answer_over_the_cap_with_no_value_is_skipped_but_a_long_tail_is_not(monkeypatch):
    monkeypatch.setattr(cd, "MAX_TEXT_CHARS", 50)
    o = cd.ConstrainShadow(cd.make_grammar("json"))
    o.feed("a" * 60)
    assert o.skip == "too_long" and o.grammar.buf == ""
    r = run(['{"a": 1}', "b" * 100])                          # the value closed first: only a tail
    assert (r["status"], r["chars_after"], r["chars_total"]) == ("would_fire", 100, 108)


def test_a_fault_never_reaches_the_caller():
    class Boom:
        name, span, via, buf = "boom", None, None, ""
        def feed(self, text): raise RuntimeError("x")
        def finish(self): pass
    o = cd.ConstrainShadow(Boom())
    o.feed("hello")
    o.mark_complete()
    r = o.result()
    assert (r["status"], r["reason"], r["errors"]) == ("skipped", "error", 1)

    class BadFinish(cd.Unconstrained):
        def finish(self): raise RuntimeError("y")
    o = cd.ConstrainShadow(BadFinish())
    o.mark_complete()
    assert o.result()["reason"] == "error"


def test_the_fallback_grammar_observes_nothing_and_non_text_is_ignored():
    o = cd.ConstrainShadow(cd.make_grammar("frobnicate"))
    for junk in (None, 5, b"x", ""):
        o.feed(junk)
    o.feed("{'a': 1}")
    o.mark_complete()
    r = o.result()
    assert (r["status"], r["reason"], r["grammar"]) == ("no_fire", "no_value", "unconstrained")


def test_result_can_be_read_twice():
    o = cd.ConstrainShadow(cd.make_grammar("json"))
    o.feed('x {"a": 1} y')
    o.mark_complete()
    a, b = o.result(10), o.result(10)
    assert {k: v for k, v in a.items() if "ms" not in k} == {k: v for k, v in b.items() if "ms" not in k}


# ------------------------------------------------------------------------------------ plan

def counted(fn):
    before = cd.COUNTERS.snapshot()
    out = fn()
    after = cd.COUNTERS.snapshot()
    return out, {k: after.get(k, 0) - before.get(k, 0) for k in after
                 if after.get(k, 0) != before.get(k, 0)}


def test_off_is_free_nothing_is_read_and_nothing_is_counted():
    (obs, done), moved = counted(lambda: cd.plan({}, {cd.GRAMMAR_HEADER: "json"}, stream=True, env={}))
    assert obs is None and moved == {}
    assert done({"constrain_shadow": {"status": "would_fire"}}) is None


def test_every_way_a_request_is_not_observed_is_counted():
    cases = [
        (dict(stream=False), {cd.GRAMMAR_HEADER: "json"}, "constrain.not_streaming"),
        (dict(stream=True), {}, "constrain.no_grammar"),
        (dict(stream=True), {cd.GRAMMAR_HEADER: "frobnicate"}, "constrain.unknown_grammar"),
        (dict(stream=True), {cd.GRAMMAR_HEADER: "label:"}, "constrain.unknown_grammar"),
    ]
    for kw, headers, key in cases:
        (obs, _d), moved = counted(lambda: cd.plan({}, headers, env=SHADOW, **kw))
        assert obs is None and moved == {"constrain.seen": 1, key: 1}, (headers, key)


def test_a_declared_known_grammar_on_a_stream_is_observed():
    (obs, done), moved = counted(
        lambda: cd.plan({}, {cd.GRAMMAR_HEADER: "json"}, stream=True, env=SHADOW))
    assert isinstance(obs, cd.ConstrainShadow) and obs.source == "header"
    assert moved == {"constrain.seen": 1, "constrain.declared.header": 1}
    body = {"output_config": {"format": {"type": "json_schema", "schema": {}}}}
    (obs, _d), moved = counted(lambda: cd.plan(body, {}, stream=True, env=SHADOW))
    assert obs.source == "output_config" and moved["constrain.declared.output_config"] == 1


def test_a_configured_on_is_counted_and_behaves_as_shadow():
    (obs, _d), moved = counted(
        lambda: cd.plan({}, {cd.GRAMMAR_HEADER: "json"}, stream=True, env={cd.ENV: "on"}))
    assert obs is not None and moved["constrain.on_clamped_to_shadow"] == 1


def test_the_kill_header_turns_a_declared_request_off():
    (obs, _d), moved = counted(lambda: cd.plan(
        {}, {cd.GRAMMAR_HEADER: "json", lk.KILL_HEADER: "constrain"}, stream=True, env=SHADOW))
    assert obs is None and moved == {}


def test_plan_never_raises_on_garbage():
    out = cd.plan(object(), object(), stream=True, env=SHADOW)
    assert out[0] is None and callable(out[1])


# ---------------------------------------------------------------------------------- make_done

MODEL = "claude-opus-4-5"


def capture():
    rows = []
    def rec(layer, **kw):
        rows.append((layer, kw))
    return rows, rec


def test_one_row_with_nothing_avoided_and_the_would_be_figures_in_detail():
    rows, rec = capture()
    r = run(['x {"a": 1} ' + "z" * 40], tokens=500)            # 40 non-blank characters: 10 tokens
    cd.make_done(rec, model=MODEL, session="s1")({"constrain_shadow": r, "request_id": "rid-1"})
    assert len(rows) == 1
    layer, kw = rows[0]
    assert layer == "constrain" and kw["tokens_avoided"] == 0
    assert (kw["model"], kw["request_id"], kw["session"], kw["basis"]) == (MODEL, "rid-1", "s1", "shadow_estimate")
    d = kw["detail"]
    assert (d["status"], d["tokens_after_est"], d["output_tokens"]) == ("would_fire", 10, 500)
    out_rate = pricing.rates_for(pricing.resolve_model(MODEL, None), input_tokens=0)["out"]
    assert d["would_avoid_usd_est"] == pytest.approx(10 / 1e6 * out_rate, abs=1e-6)
    assert "output rate" in d["est_basis"] and "inferred" in d["est_basis"]


def test_an_unpriced_model_stores_unknown_dollars_not_zero():
    rows, rec = capture()
    r = run(['{"a": 1} ' + "z" * 40])
    cd.make_done(rec, model="no-such-model")({"constrain_shadow": r})
    assert rows[0][1]["detail"]["would_avoid_usd_est"] is None


def test_a_stream_with_nothing_after_the_value_has_no_would_be_dollars():
    rows, rec = capture()
    cd.make_done(rec, model=MODEL)({"constrain_shadow": run(['{"a": 1}'])})
    assert "would_avoid_usd_est" not in rows[0][1]["detail"]


def test_no_result_no_recorder_and_a_failing_recorder_are_all_safe_and_counted():
    rows, rec = capture()
    _r, moved = counted(lambda: cd.make_done(rec)({"status": 200}))
    assert rows == [] and moved == {"constrain.no_result": 1}
    cd.make_done(None)({"constrain_shadow": run(['{"a": 1} x'])})            # no recorder: no error

    def boom(layer, **kw):
        raise RuntimeError("db down")
    _r, moved = counted(lambda: cd.make_done(boom)({"constrain_shadow": run(['{"a": 1} x'])}))
    assert moved["constrain.record_error"] == 1


# ------------------------------------------------- a REAL Metrics reads these rows back

def test_layer_shadow_summary_reads_the_rows_with_no_change_to_metrics(tmp_path):
    m = Metrics(str(tmp_path / "metrics.db"))
    done = cd.make_done(m.record_layer_event, model=MODEL, session="s")

    def land(n, result):
        done({"constrain_shadow": result, "request_id": "rid-%d" % n})

    land(1, run(['{"a": 1} ' + "q" * 80], tokens=120))      # would fire: 80 characters, 20 tokens
    land(2, run(['{"a": 1}'], tokens=30))                   # value then end
    land(3, run(["prose only"], tokens=15))                 # no value
    skipped = cd.ConstrainShadow(cd.make_grammar("json"))
    skipped.note_unsafe_block()
    skipped.mark_complete()
    land(4, skipped.result(400))                            # a tool_use answer
    land(5, run(['{"a": 1} x'], complete=False, tokens=9))  # the stream never ended
    s = m.layer_shadow_summary("constrain")
    assert (s["streams"], s["analysed"], s["would_fire"], s["no_fire"]) == (5, 3, 1, 2)
    assert (s["incomplete"], s["skipped"], s["unreadable"]) == (1, {"tool_use": 1}, 0)
    assert (s["chars_total"], s["chars_after"], s["tokens_after_est"]) == (89 + 8 + 10, 80, 20)
    assert s["output_tokens"] == 120 + 30 + 15              # the skipped and unfinished are excluded
    assert s["share_of_analysed_output"] == pytest.approx(20 / 165)
    # nothing was avoided: the rows are in the ledger but add no token or dollar to any saving
    import sqlite3
    with sqlite3.connect(str(tmp_path / "metrics.db")) as c:
        n, avoided, dollars = c.execute(
            "SELECT COUNT(*), SUM(tokens_avoided), SUM(COALESCE(dollars_avoided, 0)) "
            "FROM layer_events WHERE layer = 'constrain'").fetchone()
    assert (n, avoided, dollars) == (5, 0, 0)


# -------------------------------------------------------------------------------------- privacy

def test_no_streamed_text_and_no_label_word_reaches_a_row_or_a_counter():
    rows, rec = capture()
    secret = "SECRET-PROMPT-TEXT"
    for spec, chunks in (("json", ["before " + secret + ' {"k": "' + secret + '"} after ' + secret]),
                         ("label:SECRETLABEL|no", ["SECRETLABEL", " because " + secret])):
        r = run(chunks, spec, tokens=90)
        cd.make_done(rec, model=MODEL)({"constrain_shadow": r})
    blob = json.dumps(rows) + json.dumps(cd.COUNTERS.snapshot())
    assert secret not in blob and "secretlabel" not in blob.lower()
    assert len(rows) == 2 and len(blob) > 300                # not vacuous


# -------------------------------------------------------------------------------------- latency

def feed_p95_ms(text, size):
    o = cd.ConstrainShadow(cd.make_grammar("json"))
    durations = []
    for i in range(0, len(text), size):
        t0 = time.perf_counter()
        o.feed(text[i:i + size])
        durations.append((time.perf_counter() - t0) * 1000.0)
    o.mark_complete()
    return lk.p95(durations), o.result()


def test_the_critical_path_cost_is_far_under_the_200_ms_budget_on_hostile_shapes():
    shapes = {
        "a value, then a long tail": ('{"a": 1}' + "tail " * 12000, 80),
        "eight junk candidates of 7k": (("{" + "a" * 7000 + "} ") * 8, 500),
        "deep unclosed nesting": ("[" * 30000, 1000),
        "no braces, one character at a time": ("word " * 1000, 1),
        "an unclosed string": ('{"k": "' + "x" * 60000, 4096),
    }
    for name, (text, size) in shapes.items():
        p95, r = feed_p95_ms(text, size)
        assert p95 < lk.LATENCY_BUDGET_MS, (name, p95)
        assert r["feed_ms_max"] < lk.LATENCY_BUDGET_MS, name
        assert r["feed_ms_total"] < lk.LATENCY_BUDGET_MS, name


# ------------------------------------------------------ parity, and "not in LAYERS yet"

def test_the_measurement_script_and_the_library_agree_on_what_a_value_is():
    import constrain_measure as cm
    corpus = ['x {"a": 1} y', "[1, 2]", "see [1] above", "{}", '{"a": ', "{x} " * 8 + '{"a": 1}',
              "{x} " * 7 + '{"a": 1}', 'é {"k": "ü"} ✓', 'use {name} then {"ok": true}', "", "plain"]
    for t in corpus:
        assert cm.find_json_span(t) == cd.find_span(t), t


def test_constrain_is_registered_only_once_a_seam_calls_it_and_its_mode_then_agrees_with_layer_kit():
    # True in BOTH states, so the seam patch (docs/infra-savings/2026-12-21-constrain-seam.patch, which
    # adds "constrain" to layer_kit.LAYERS) needs no edit to this file. Before it: not registered, so
    # layer_kit calls the layer off whatever the environment says. After it: the two agree, except
    # that `on` is `on` to layer_kit and `shadow` here, because this layer has nothing to switch on.
    registered = "constrain" in lk.LAYERS
    for value in ("off", "shadow", "typo", ""):
        env = {cd.ENV: value}
        expect = cd.mode(None, env) if registered else "off"
        assert lk.layer_mode("constrain", None, env) == expect, (registered, value)
    assert cd.mode(None, {cd.ENV: "on"}) == "shadow"
    assert lk.layer_mode("constrain", None, {cd.ENV: "on"}) == ("on" if registered else "off")
    killed = {cd.ENV: "shadow", lk.ENV_DISABLE_ALL: "1"}
    assert cd.mode(None, killed) == lk.layer_mode("constrain", None, killed) == "off"

