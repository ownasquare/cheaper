"""array_trunc: a JSON array tool result keeps its first and last elements, and only that."""

import copy
import json

import pytest

import array_trunc as at
import layer_kit as lk

CANARY = "CANARY-7f3a"


def elems(n, size=150):
    return [{"id": i, "name": "item-%d" % i, "note": "x" * size} for i in range(n)]


def arr(n, size=150, **kw):
    return json.dumps(elems(n, size), **kw)


def cut(text, cfg=None):
    at.clear_memo()
    return at.truncate_array_text(text, cfg)


# ------------------------------------------------------------------ the spec's own test


def test_a_long_array_is_truncated_and_a_short_one_is_left_intact():
    long_r, short_r = cut(arr(40)), cut(arr(5))
    assert long_r.changed and long_r.reason == "truncated"
    assert long_r.total == 40 and long_r.omitted == 34
    assert long_r.chars_after < long_r.chars_before // 4
    assert not short_r.changed and short_r.text == arr(5)


@pytest.mark.parametrize("kw", [{}, {"indent": 2}, {"separators": (",", ":")}])
def test_the_kept_elements_are_byte_identical_and_the_output_is_valid_json(kw):
    text = arr(40, **kw)
    r = cut(text)
    out = json.loads(r.text)
    assert len(out) == 7
    assert out[:3] == elems(40)[:3] and out[4:] == elems(40)[-3:]
    assert out[3] == "... 34 of 40 items omitted ..."
    spans = at.element_spans(text)
    assert r.text.startswith(text[:spans[2][1]])             # the head is the original bytes
    assert r.text.endswith(text[spans[-3][0]:])              # and so is the tail


def test_the_separators_around_the_marker_are_the_input_s_own():
    r = cut(arr(40, indent=2))
    assert ',\n  "... 34 of 40 items omitted ...",\n  ' in r.text


def test_the_gate_is_saved_characters_not_the_element_count():
    assert cut(arr(40, size=60)).reason == "skip:no_saving"        # 40 elements, 4,100 chars, saves about 3,500
    assert cut(json.dumps(list(range(300)))).reason == "skip:below_floor"   # 300 numbers, 1,500 characters
    assert cut(arr(40, size=120)).changed


def test_the_count_floor_is_twelve():
    assert cut(arr(11, size=900)).reason == "skip:too_few"
    assert cut(arr(12, size=900)).changed


def test_a_marker_cannot_eat_the_saving():
    floor_one = at.Config(min_saved_chars=1)
    r = cut(json.dumps(list(range(12))), floor_one)       # dropping 6 numbers costs more than the marker
    assert not r.changed and r.reason == "skip:no_saving"
    r = cut(json.dumps(["a" * 20] * 12), floor_one)       # saves about 110, under four markers (about 128)
    assert not r.changed and r.reason == "skip:no_saving"


# --------------------------------------------------------- what is and is not "one JSON array"


def test_element_spans_counts_exactly_through_brackets_commas_and_escapes_in_strings():
    nasty = ['"a,]\\"b["', "[1,[2,[3]]]", '{"k":"],[",\n "z":[]}', '"\\u00e9,"', "-1.5e3", "null", "true",
             '"[,]"', "[]", "{}"] * 3
    text = "[" + ",\n ".join(nasty) + "]"
    spans = at.element_spans(text)
    assert len(spans) == len(json.loads(text)) == 30
    assert [text[a:b] for a, b in spans] == nasty


@pytest.mark.parametrize("text, reason", [
    ('{"items": %s}' % arr(40), "skip:not_array"),          # an object is field_prune's ground
    (arr(40) + " tail", "skip:bad_json"),                    # trailing garbage
    (arr(40)[:-1] + ",]", "skip:bad_json"),                  # trailing comma
    (arr(40)[:-30], "skip:bad_json"),                        # cut off mid-array
    ("[" + "x" * 5000 + "]", "skip:bad_json"),               # not JSON
    ("  \n" + arr(40) + " \n", None),                         # surrounding whitespace is fine
])
def test_only_a_whole_text_array_is_read(text, reason):
    r = cut(text)
    if reason is None:
        assert r.changed and r.text.startswith("  \n[") and r.text.endswith("] \n")
    else:
        assert not r.changed and r.reason == reason and r.text == text


def test_too_big_odd_whitespace_and_non_text_are_left_alone():
    assert cut(arr(40), at.Config(max_text_chars=1000)).reason == "skip:too_big"
    odd = json.dumps(elems(40), separators=("," + " " * 80, ":"))
    assert cut(odd).reason == "skip:odd_whitespace"
    for v in (None, 5, ["a"], {"a": 1}):
        r = at.truncate_array_text(v)
        assert not r.changed and r.text is v and r.reason == "skip:not_text"


# ------------------------------------------------------ the memo, purity and the config digest


def test_the_memo_holds_a_hash_and_integers_never_text():
    at.clear_memo()
    canary_text = json.dumps([{"k": CANARY + str(i), "pad": "y" * 150} for i in range(40)])
    at.truncate_array_text(canary_text)
    at.truncate_array_text("[" + "z" * 5000 + "]")
    assert at.memo_size() == 2
    blob = repr(list(at._MEMO.items()))
    assert CANARY not in blob and "yyyy" not in blob and "zzzz" not in blob
    for (digest, cfg_digest), plan in at._MEMO.items():
        assert len(digest) == 64 and len(cfg_digest) == 16
        assert isinstance(plan, str) or (isinstance(plan[0], int) and len(plan[2]) <= at.MAX_SEP)


def test_a_repeat_is_a_memo_hit_and_the_memo_is_bounded():
    at.clear_memo()
    text = arr(40)
    assert at.truncate_array_text(text).memo_hit is False
    assert at.truncate_array_text(text).memo_hit is True
    for i in range(at.MEMO_MAX + 20):
        at.truncate_array_text(json.dumps([{"n": i, "pad": "p" * 100}] * 60))
    assert at.memo_size() == at.MEMO_MAX


def test_the_output_is_a_pure_function_of_the_text_and_the_config():
    text = arr(40, indent=1)
    first = cut(text).text
    assert cut(text).text == first                                  # cold memo, again
    assert at.truncate_array_text(text).text == first               # warm memo
    assert cut(text, at.Config(tools=("a", "b"))).text == first     # the allowlist does not change bytes
    assert cut(text, at.Config(min_elements=20)).text == first      # a floor that still admits it
    for k in range(5):                                              # whatever was seen before must not matter
        at.clear_memo()
        for i in range(k):
            at.truncate_array_text(arr(40 + i, size=200))
        assert at.truncate_array_text(text).text == first, k


def test_one_text_under_two_configs_gets_two_answers_from_a_warm_memo():
    at.clear_memo()
    text = arr(40, size=60)
    assert at.truncate_array_text(text).reason == "skip:no_saving"
    assert at.truncate_array_text(text, at.Config(min_saved_chars=1000)).changed       # not the cached "no"
    assert at.truncate_array_text(text).reason == "skip:no_saving"


def test_every_knob_that_changes_the_bytes_changes_the_digest():
    base = at.Config()
    assert base.digest() == at.Config().digest()
    for other in (at.Config(min_elements=13), at.Config(keep_head=4), at.Config(keep_tail=2),
                  at.Config(min_saved_chars=5000), at.Config(max_text_chars=10), at.Config(tools=("t",))):
        assert other.digest() != base.digest()
    assert at.Config(tools=("a", "b")).digest() == at.Config(tools=("b", "a")).digest()


def test_the_allowlist_comes_from_the_environment_and_a_bare_wildcard_is_dropped():
    cfg = at.config_from_env({at.ENV_TOOLS: " mcp__a__list_*, ,*,?,Glob, **"})
    assert cfg.tools == ("mcp__a__list_*", "Glob")
    assert at.config_from_env({}).tools == ()
    assert at.config_from_env({at.ENV_TOOLS: ",".join("t%d" % i for i in range(100))}).tools == \
        tuple("t%d" % i for i in range(at.MAX_TOOL_PATTERNS))


# ------------------------------------------------------------- the request body, default-deny


def use(i, name):
    return {"role": "assistant", "content": [{"type": "tool_use", "id": "t%d" % i, "name": name, "input": {}}]}


def res(i, text, **kw):
    return {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t%d" % i, "content": text, **kw}]}


def mk(*msgs):
    return {"model": "claude-sonnet-5-5", "messages": list(msgs)}


ALLOW = at.Config(tools=("mcp__*__list_*", "Grep"))


def run(body, mode="on", cfg=ALLOW, sink=None):
    at.clear_memo()
    return at.rewrite_body(body, mode=mode, cfg=cfg, sink=sink)


def test_nothing_is_admitted_by_default():
    body = mk(use(1, "mcp__s__list_things"), res(1, arr(40)))
    out, s = run(body, cfg=at.Config())
    assert out is body and s["applied"] == 0 and s["skips"] == {"denied_tool": 1}


def test_the_allowlist_takes_exact_names_and_globs_and_denies_the_rest():
    body = mk(use(1, "Grep"), res(1, arr(40)), use(2, "mcp__s__list_x"), res(2, arr(40)),
              use(3, "Bash"), res(3, arr(40)), use(4, "mcp__s__delete_x"), res(4, arr(40)))
    out, s = run(body)
    assert s["applied"] == 2 and s["skips"] == {"denied_tool": 2}
    texts = [m["content"][0].get("content") for m in out["messages"] if m["role"] == "user"]
    assert [t == arr(40) for t in texts] == [False, False, True, True]


def test_a_result_whose_tool_use_is_missing_or_only_in_a_later_turn_is_denied():
    orphan = mk(res(9, arr(40)))
    assert run(orphan)[1]["skips"] == {"unknown_tool": 1}
    later = mk(res(1, arr(40)), use(1, "Grep"))                   # the name appears AFTER the result
    out, s = run(later)
    assert out is later and s["skips"] == {"unknown_tool": 1}


def test_an_async_result_several_turns_after_its_tool_use_is_found():
    filler = {"role": "user", "content": "hello"}
    body = mk(use(1, "Grep"), filler, {"role": "assistant", "content": "ok"}, filler, res(1, arr(40)))
    assert run(body)[1]["applied"] == 1


def test_errors_and_results_with_a_non_text_block_are_left_alone():
    img = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}}
    body = mk(use(1, "Grep"), res(1, arr(40), is_error=True),
              use(2, "Grep"), res(2, [{"type": "text", "text": arr(40)}, img]),
              use(3, "Grep"), res(3, None))
    out, s = run(body)
    assert out is body and s["applied"] == 0
    assert s["skips"] == {"is_error": 1, "not_text": 2}


def test_each_text_block_is_cut_and_the_rest_of_the_block_is_kept():
    cc = {"type": "ephemeral"}
    blocks = [{"type": "text", "text": arr(40), "cache_control": cc}, {"type": "text", "text": "tail"}]
    body = mk(use(1, "Grep"), res(1, blocks, cache_control=cc))
    out, s = run(body)
    blk = out["messages"][1]["content"][0]
    assert blk["cache_control"] == cc and blk["tool_use_id"] == "t1" and s["applied"] == 1
    assert blk["content"][0]["cache_control"] == cc and blk["content"][1] == {"type": "text", "text": "tail"}
    assert len(json.loads(blk["content"][0]["text"])) == 7


def test_the_input_is_never_mutated_and_untouched_messages_are_the_same_objects():
    body = mk(use(1, "Grep"), res(1, arr(40)), use(2, "Bash"), res(2, "plain"))
    snap = copy.deepcopy(body)
    out, _ = run(body)
    assert body == snap and out is not body
    assert out["messages"][0] is body["messages"][0] and out["messages"][3] is body["messages"][3]
    assert out["messages"][1] is not body["messages"][1] and out["model"] == body["model"]


# -------------------------------------------------- prefix stability (the provider's prefix check)


def pairs(n):
    return [m for i in range(1, n + 1) for m in (use(i, "Grep" if i % 2 else "Bash"), res(i, arr(40 + i)))]


def test_a_growing_transcript_keeps_the_bytes_of_its_shared_prefix():
    full, outs = pairs(6), {}
    for k in (2, 4, 6):
        out, s = run(mk(*full[:2 * k]))          # a cold memo each time: purity, not caching, is proved
        assert s["applied"] == (k + 1) // 2
        outs[k] = out["messages"]
    for small, big in ((2, 4), (4, 6), (2, 6)):
        assert json.dumps(outs[big][:2 * small]) == json.dumps(outs[small])
    thinking = {"role": "assistant", "content": [{"type": "thinking", "thinking": "t", "signature": "s"},
                                                  {"type": "text", "text": "done"}]}
    out, s = run(mk(*full[:8], thinking, {"role": "user", "content": "more"}))
    assert json.dumps(out["messages"][:8]) == json.dumps(outs[4])
    assert s["thinking_in_history"] is True and s["applied"] == 2     # counted, never a stand-down


def test_a_thinking_block_before_a_result_does_not_make_the_layer_stand_down():
    think = {"type": "thinking", "thinking": "t", "signature": "s"}
    msgs = []
    for i in (1, 2, 3):
        turn = use(i, "Grep")
        turn["content"] = [think] + turn["content"]
        msgs += [turn, res(i, arr(40 + i))]
    out, s = run(mk(*msgs))
    assert s["thinking_in_history"] is True and s["applied"] == 3     # counted, never a stand-down


# -------------------------------------------------------------------- modes, events and privacy


def test_off_does_nothing_and_parses_nothing():
    at.clear_memo()
    body = mk(use(1, "Grep"), res(1, arr(40)))
    for mode in ("off", "nonsense", None):
        out, s = at.rewrite_body(body, mode=mode, cfg=ALLOW)
        assert out is body and s["seen"] == 0 and at.memo_size() == 0


def test_shadow_records_what_would_happen_and_changes_nothing():
    body, sink = mk(use(1, "Grep"), res(1, arr(40)), use(2, "Bash"), res(2, arr(40))), lk.MemorySink()
    out, s = run(body, mode="shadow", sink=sink)
    assert out is body and s["applied"] == 0 and s["would_apply"] == 1 and s["candidates"] == 2
    (ev,) = sink.events
    assert (ev.layer, ev.mode, ev.action, ev.applied) == ("array_trunc", "shadow", "shadow", False)
    assert ev.est_basis == at.BASIS and ev.est_tokens_avoided == (s["chars_before"] - s["chars_after"]) // 4 > 0
    assert [t["allowed"] for t in ev.detail["tools"]] == [True, False]
    assert ev.detail["config"] == ALLOW.digest()


def test_an_applied_event_says_so_and_a_denied_only_request_claims_no_saving():
    sink = lk.MemorySink()
    run(mk(use(1, "Grep"), res(1, arr(40))), sink=sink)
    assert sink.events[0].action == "apply" and sink.events[0].applied is True
    sink = lk.MemorySink()
    run(mk(use(1, "Bash"), res(1, arr(40))), mode="shadow", sink=sink)    # shadow measures a denied tool too
    assert sink.events[0].action == "shadow" and sink.events[0].est_tokens_avoided is None
    assert sink.events[0].est_basis is None and sink.events[0].detail["would_apply"] == 0
    sink = lk.MemorySink()
    run(mk(use(1, "Bash"), res(1, arr(40))), sink=sink)                   # `on` does not even parse it
    assert sink.events == []
    sink = lk.MemorySink()
    run(mk(use(1, "Grep"), res(1, "plain text")), sink=sink)
    assert sink.events == []


def test_an_event_carries_counts_and_sizes_and_never_content():
    sink = lk.MemorySink()
    body = mk(use(1, "Grep"), res(1, json.dumps([{"k": CANARY, "p": "y" * 150}] * 40)))
    run(body, sink=sink)
    blob = json.dumps(sink.events[0].to_dict())
    assert CANARY not in blob and "yyyy" not in blob and '"Grep"' in blob


def test_it_never_raises(monkeypatch):
    for bad in (None, [], "x", {"messages": "x"}, {"model": "m", "messages": [None, 5, {"content": [None]}]},
                {"model": "m", "messages": [{"role": "user", "content": [{"type": "tool_result",
                                                                          "tool_use_id": ["x"], "content": "[]"}]}]}):
        out, s = at.rewrite_body(bad, mode="on", cfg=ALLOW)
        assert out is bad and s["applied"] == 0
    body = mk(use(1, "Grep"), res(1, arr(40)))
    monkeypatch.setattr(at, "_walk", lambda *a, **k: 1 / 0)
    out, s = at.rewrite_body(body, mode="on", cfg=ALLOW)
    assert out is body and s["error"] is True


# --------------------------------------------------------------------------------- latency


def test_p95_is_far_inside_the_200_ms_budget_for_the_largest_admitted_result():
    big = [{"id": i, "pad": "z" * 280} for i in range(2000)]          # about 600,000 characters
    cold, warm = [], []
    for i in range(30):
        text = json.dumps(big + [i])                                   # a new hash every time
        assert len(text) < at.DEFAULT.max_text_chars
        body = mk(use(1, "Grep"), res(1, text))
        with lk.timed() as t:
            _, s = at.rewrite_body(body, mode="on", cfg=ALLOW)
        cold.append(t.ms)
        with lk.timed() as t:
            at.rewrite_body(body, mode="on", cfg=ALLOW)
        warm.append(t.ms)
        assert s["applied"] == 1
    assert lk.p95(cold) < lk.LATENCY_BUDGET_MS / 2
    assert lk.p95(warm) < lk.p95(cold)


def test_a_3_5_mb_result_is_scanned_in_bounded_memory_and_inside_the_budget():
    n, first, last = at.scan_array(json.dumps(list(range(100000))), 4, 3)
    assert (n, len(first), len(last)) == (100000, 4, 3)               # only the head and the tail are kept
    big = json.dumps([{"id": i, "pad": "z" * 270} for i in range(12000)])
    assert 3_000_000 < len(big) < at.DEFAULT.max_text_chars
    ms = []
    for i in range(15):
        with lk.timed() as t:
            r = at.truncate_array_text(big + " " * i)                 # a new hash each time
        ms.append(t.ms)
        assert r.changed and r.total == 12000
    assert lk.p95(ms) < lk.LATENCY_BUDGET_MS / 2


# ------------------------------------------------------- the kill switches and the registration

ENV_ON = {"CHEAPER_LAYER_ARRAY_TRUNC": "on"}


def test_the_layer_is_registered_and_off_by_default():
    assert "array_trunc" in lk.LAYERS and at.mode_for(env={}) == "off"


@pytest.mark.parametrize("raw, want", [("on", "on"), ("shadow", "shadow"), ("off", "off"), ("true", "off"),
                                       (" ON ", "on"), ("", "off")])
def test_the_environment_selects_the_mode_and_a_typo_is_off(raw, want):
    assert at.mode_for(env={"CHEAPER_LAYER_ARRAY_TRUNC": raw}) == want


def test_the_global_and_the_per_request_kill_switches_win():
    assert at.mode_for(env={**ENV_ON, "CHEAPER_LAYERS_DISABLE": "1"}) == "off"
    for off in ("all", "array_trunc", "hoist, array_trunc"):
        assert at.mode_for({"x-cheaper-layers-off": off}, ENV_ON) == "off"
    assert at.mode_for({"x-cheaper-layers-off": "hoist"}, ENV_ON) == "on"      # another layer's switch is not ours


@pytest.mark.parametrize("hdr", ["all", "1", "TRUE", "yes", "Grep, all"])
def test_a_literal_mark_for_everything_keeps_every_result_whole(hdr):
    body = mk(use(1, "Grep"), res(1, arr(40)))
    out, s = at.rewrite_body(body, mode="on", cfg=ALLOW, req_headers={"x-cheaper-literal": hdr})
    assert out is body and s["applied"] == 0 and s["skips"] == {"literal": 1}


def test_a_literal_mark_for_named_tools_keeps_only_those_whole():
    body = mk(use(1, "Grep"), res(1, arr(40)), use(2, "mcp__s__list_x"), res(2, arr(40)))
    out, s = at.rewrite_body(body, mode="on", cfg=ALLOW, req_headers={"X-Cheaper-Literal": "Grep, Read"})
    assert s["applied"] == 1 and s["skips"] == {"literal": 1}
    assert out["messages"][1] is body["messages"][1] and out["messages"][3] is not body["messages"][3]
    assert at.literal_marks({"x-cheaper-literal": "a,b"}) == (False, frozenset({"a", "b"}))
    assert at.literal_marks({}) == (False, frozenset()) and at.literal_marks(None) == (False, frozenset())


def test_a_killed_layer_does_nothing_to_the_request():
    body = mk(use(1, "Grep"), res(1, arr(40)))
    mode = at.mode_for({"x-cheaper-layers-off": "array_trunc"}, ENV_ON)
    out, s = at.rewrite_body(body, mode=mode, cfg=ALLOW)
    assert mode == "off" and out is body and s["seen"] == 0


def test_the_feature_row_is_a_default_off_layer_the_generic_stage_runs():
    import features as F
    row = next(f for f in F.FEATURES if f.id == "array_trunc")
    assert row.env == "CHEAPER_LAYER_ARRAY_TRUNC" and row.wired is True and row.default == "off"
    assert row.states == F.MODES and row.live is True      # the doc path is checked by test_features
    import layer_catalog as lc
    assert "array_trunc" in lc.ADOPTED        # wired by the adoption pass, not by a caller of its own
