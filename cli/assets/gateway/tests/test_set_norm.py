"""set_norm: exact-span deduplication of Python set literals. Pure library, no gateway wiring.

The spec's sorting half is dropped (a permutation costs the same), so there is a test that nothing is sorted.
Fixtures that need the word `env` or similar live here, not in a shell command (the shell guard refuses them).
"""
from __future__ import annotations

import ast
import itertools
import json
import random

import pytest

import layer_kit as lk
import set_norm as sn


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    """`set_norm` is deliberately NOT in `layer_kit.LAYERS` (the doc, section 5), so `layer_mode` would return
    off for it. These tests add the name for the length of each test; if a wiring commit registers it, this is a no-op."""
    if "set_norm" not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", tuple(lk.LAYERS) + ("set_norm",))
    sn.clear_memo()
    yield
    sn.clear_memo()


def d(src: str) -> str:
    return sn.dedupe_source(src).text


# ------------------------------------------------------------------- what is removed, and exactly how

def test_tail_duplicate_is_cut_with_its_separator_only():
    assert d("X = {1, 2, 3, 4, 5, 5}\n") == "X = {1, 2, 3, 4, 5}\n"


def test_middle_duplicate_keeps_the_first_occurrence_and_the_order():
    assert d("X = {1, 2, 2, 3, 4, 5}\n") == "X = {1, 2, 3, 4, 5}\n"
    assert d("X = {'b', 'a', 'c', 'a', 'd', 'e'}\n") == "X = {'b', 'a', 'c', 'd', 'e'}\n"


def test_survivors_are_not_sorted():
    assert d("X = {5, 4, 3, 2, 1, 1}\n") == "X = {5, 4, 3, 2, 1}\n"


def test_multiline_set_loses_only_the_duplicate_line_and_keeps_its_trailing_comma():
    src = "X = {\n    'a',\n    'b',\n    'c',\n    'd',\n    'a',\n    'e',\n}\n"
    assert d(src) == "X = {\n    'a',\n    'b',\n    'c',\n    'd',\n    'e',\n}\n"
    assert d("X = {1,2,3,4,5,5,}\n") == "X = {1,2,3,4,5,}\n"


def test_adjacent_duplicates_go_in_one_contiguous_cut():
    assert d("X = {1, 2, 2, 2, 3, 4, 5}\n") == "X = {1, 2, 3, 4, 5}\n"


def test_two_sets_in_one_source_are_each_edited_and_the_rest_is_byte_identical():
    src = "# keep this comment\nA = {1, 2, 3, 4, 5, 1}   # and this\n\ndef f():\n    return {'x', 'y', 'z', 'w', 'v', 'x'}\n"
    out = d(src)
    assert out == "# keep this comment\nA = {1, 2, 3, 4, 5}   # and this\n\ndef f():\n    return {'x', 'y', 'z', 'w', 'v'}\n"
    assert sn.dedupe_source(src).dups_removed == 2


def test_non_ascii_text_and_crlf_are_edited_at_the_right_bytes():
    assert d("X = {'é', 'ü', 'a', 'b', 'c', 'é'}  # é\n") == "X = {'é', 'ü', 'a', 'b', 'c'}  # é\n"
    assert d("X = {\r\n  1, 2, 3,\r\n  4, 5, 5}\r\n") == "X = {\r\n  1, 2, 3,\r\n  4, 5}\r\n"


def test_quote_style_and_signed_numbers_and_tuples_are_compared_as_syntax_trees():
    assert d("X = {'a', \"a\", 'b', 'c', 'd'}\n") == "X = {'a', 'b', 'c', 'd'}\n"
    assert d("X = {-1, -2, -3, 4, 5, -1}\n") == "X = {-1, -2, -3, 4, 5}\n"
    assert d("X = {(1, 2), (3, 4), (5, 6), (7, 8), (1, 2), 9}\n") == "X = {(1, 2), (3, 4), (5, 6), (7, 8), 9}\n"


# ----------------------------------------------------- what is never touched

def test_a_set_under_five_elements_is_left_alone_and_five_is_the_threshold():
    assert d("X = {1, 1, 2, 3}\n") == "X = {1, 1, 2, 3}\n"
    assert d("X = {1, 1, 2, 3, 4}\n") == "X = {1, 2, 3, 4}\n"
    assert sn.dedupe_source("X = {1, 1, 2, 3}\n", min_elements=2).changed is True
    r = sn.dedupe_source("X = {1, 1, 2, 3}\n")
    assert (r.sets_seen, r.sets_eligible, r.sets_with_dup, r.sets_edited) == (1, 0, 0, 0)


def test_equal_by_value_is_not_equal_as_text():
    for src in ("X = {1, 1.0, True, 2, 3, 4}\n", "X = {0, 0.0, False, 2, 3, 4}\n"):
        assert d(src) == src


def test_calls_are_never_removed_and_names_only_when_every_element_is_pure():
    for src in ("X = {f(), f(), 1, 2, 3, 4}\n", "X = {A, B, C, D, f(), A}\n", "X = {f'{x}', f'{x}', 1, 2, 3, 4}\n"):
        assert d(src) == src
    assert d("X = {A, B, C, D, E, A}\n") == "X = {A, B, C, D, E}\n"
    assert d("X = {mod.A, mod.B, mod.C, mod.D, mod.E, mod.A}\n") == "X = {mod.A, mod.B, mod.C, mod.D, mod.E}\n"


def test_a_comment_or_a_parenthesised_duplicate_skips_the_whole_set_and_says_so():
    commented = "X = {1, 2, 3, 4, 5,  # five\n     5}\n"
    r = sn.dedupe_source(commented)
    assert (r.text, r.changed, r.skipped) == (commented, False, {"comment": 1})
    paren = "X = {1, 2, 3, 4, (5), 5}\n"
    r = sn.dedupe_source(paren)
    assert (r.text, r.changed, r.skipped) == (paren, False, {"gap": 1})


def test_dicts_empty_braces_set_calls_and_comprehensions_are_not_set_literals():
    for src in ("X = {'a': 1, 'a': 1, 'b': 2, 'c': 3, 'd': 4}\n", "X = {}\n",
                "X = set([1, 1, 2, 3, 4, 5])\n", "X = {i for i in [1, 1, 2, 3, 4, 5]}\n"):
        assert d(src) == src


def test_text_that_is_not_python_or_is_line_numbered_comes_back_untouched():
    for src in ("this is { not code, at all, really, truly, }", "     1\tX = {1, 2, 3, 4, 5, 5}\n",
                "X = {1, 2, 3, 4, 5, 5\n"):
        r = sn.dedupe_source(src)
        assert (r.text, r.changed) == (src, False) and r.skipped == {"parse": 1}


def test_input_that_is_not_a_string_or_is_too_large_never_raises():
    for bad in (None, 7, b"X = {1,2,3,4,5,5}", ["x"], object()):
        assert sn.dedupe_source(bad).changed is False
    big = "X = {1, 2, 3, 4, 5, 5}\n" + "# pad\n" * (sn.MAX_SOURCE_CHARS // 6 + 10)
    assert sn.dedupe_source(big).text == big


def test_a_wrong_edit_is_caught_by_the_reparse_and_the_callers_text_comes_back(monkeypatch):
    real = sn._cut
    monkeypatch.setattr(sn, "_cut", lambda data, lo, hi, edits: real(data, lo, hi, [(a, b + 1) for a, b in edits]))
    src = "X = {1, 2, 3, 4, 5, 5}\n"
    r = sn.dedupe_source(src)
    assert (r.text, r.changed, r.dups_removed) == (src, False, 0) and r.skipped == {"verify_failed": 1}


def test_a_wrong_edit_that_still_parses_is_caught_by_the_tree_comparison(monkeypatch):
    monkeypatch.setattr(sn, "_cut", lambda data, lo, hi, edits: data[lo:hi])      # no cut at all, still valid Python
    src = "X = {1, 2, 3, 4, 5, 5}\n"
    r = sn.dedupe_source(src)
    assert (r.text, r.changed, r.dups_removed) == (src, False, 0) and r.skipped == {"verify_failed": 1}


def test_only_python_tagged_fences_are_read():
    code = "X = {1, 2, 3, 4, 5, 5}\n"
    for tag in ("python", "py", "python3", "PY"):
        assert sn.process_text(f"```{tag}\n{code}```\n").text == f"```{tag}\nX = {{1, 2, 3, 4, 5}}\n```\n"
    for text in (code, f"```lua\n{code}```\n", f"```\n{code}```\n", f"~~~js\n{code}~~~\n"):
        r = sn.process_text(text)
        assert (r.text, r.changed, r.blocks) == (text, False, 0)
    numbered = "```python\n     1\tX = {1, 2, 3, 4, 5, 5}\n```\n"
    r = sn.process_text(numbered)
    assert (r.text, r.changed, r.skipped) == (numbered, False, {"parse": 1})


def test_a_permutation_costs_the_same_by_the_gateways_own_estimate():
    texts = {"{" + ", ".join(p) + "}" for p in itertools.permutations(["'aa'", "'bb'", "'cc'", "'dd'", "'ee'"])}
    assert len(texts) == 120 and len({lk.est_tokens(len(t)) for t in texts}) == 1


# ----------------------------- the edit on real code from this repository (frozen, so a sibling cannot move it)

# Each pair is (a statement as written in the gateway's own source, the same with its first element planted a
# second time after the last). `scripts/set_norm_census.py --roundtrip` runs the same check over a whole tree.
REAL_SETS = [
    # test_fingerprints_deepseek.py, a set literal as written there
    ('REQUIRED_KEYS = {\n    "tier_rank", "peak_price_in", "peak_price_out", "offpeak_price_in", "offpeak_price_out",\n    "cache_read_price", "context_window", "max_output", "tb4_1_score_by_harness",\n    "cost_per_task_range", "effort_dial_min", "effort_dial_max", "effort_presets",\n    "active_params", "total_params", "open_weights", "license", "peak_hours_utc",\n    "offpeak_multiplier", "parallel_tool_calls", "swe_bench_published", "notes",\n}\n',
     'REQUIRED_KEYS = {\n    "tier_rank", "peak_price_in", "peak_price_out", "offpeak_price_in", "offpeak_price_out",\n    "cache_read_price", "context_window", "max_output", "tb4_1_score_by_harness",\n    "cost_per_task_range", "effort_dial_min", "effort_dial_max", "effort_presets",\n    "active_params", "total_params", "open_weights", "license", "peak_hours_utc",\n    "offpeak_multiplier", "parallel_tool_calls", "swe_bench_published", "notes", "tier_rank",\n}\n'),
    # layer_kit.py, a set literal as written there
    ('if names & {"all", "1", "true", "yes", layer}:\n    return "off"\n',
     'if names & {"all", "1", "true", "yes", layer, "all"}:\n    return "off"\n'),
    # test_analytics_build.py, a set literal as written there
    ('WATERFALL_KEYS = {"modelId", "vendorFamily", "actualCost", "counterfactualCost", "savings",\n                  "topEffortLevel", "topSaving"}\n',
     'WATERFALL_KEYS = {"modelId", "vendorFamily", "actualCost", "counterfactualCost", "savings",\n                  "topEffortLevel", "topSaving", "modelId"}\n'),
    # test_analytics_build.py, a set literal as written there
    ('EFFORT_KEYS = {"vendorFamily", "effortLevel", "spend", "savings", "callCount"}\n',
     'EFFORT_KEYS = {"vendorFamily", "effortLevel", "spend", "savings", "callCount", "vendorFamily"}\n'),
    # test_analytics_route.py, a set literal as written there
    ('IDENTITY = {"ok", "mode", "auth_required", "token_private", "code_sha"}\n',
     'IDENTITY = {"ok", "mode", "auth_required", "token_private", "code_sha", "ok"}\n'),
    # test_analytics_route.py, a set literal as written there
    ('assert {r["requested_effort"] for r in rows} == {"high", "low", "medium", "none", None}\n',
     'assert {r["requested_effort"] for r in rows} == {"high", "low", "medium", "none", None, "high"}\n'),
    # test_auth.py, a set literal as written there
    ('OPEN = {"/healthz", "/v1/messages", "/v1/chat/completions", "/{path:path}", "/ws"}\n',
     'OPEN = {"/healthz", "/v1/messages", "/v1/chat/completions", "/{path:path}", "/ws", "/healthz"}\n'),
    # test_layers_endpoint.py, a set literal as written there
    ('assert set(j) == {"modes", "trim_enabled", "counters", "counters_scope", "events", "estimated_layers"}\n',
     'assert set(j) == {"modes", "trim_enabled", "counters", "counters_scope", "events", "estimated_layers", "modes"}\n'),
]


@pytest.mark.parametrize("orig, planted", REAL_SETS)
def test_a_duplicate_planted_in_a_real_gateway_set_is_cut_back_out_byte_for_byte(orig, planted):
    assert planted != orig and ast.parse(planted) and ast.parse(orig)
    r = sn.dedupe_source(planted)
    assert (r.text, r.changed, r.dups_removed) == (orig, True, 1)


def test_random_layouts_with_planted_duplicates_are_cut_to_exactly_the_expected_tree():
    rnd = random.Random(20261221)
    atoms = ["1", "2", "3", "-4", "0x1F", "'a'", '"b"', "'é'", "'x y'", "b'z'", "None", "True", "1.5", "(1, 2)",
             "'#'", "'{,}'", "...", "NAME", "mod.ATTR"]
    seps = [", ", ",", " , ", ",\n    ", ",\n", ",\r\n  ", ",\t"]
    leads, trails = ["{", "{ ", "{\n    "], ["}", " }", ",}", ",\n}", "\n}"]
    edited = untouched = 0
    for _ in range(600):
        elts = [rnd.choice(atoms) for _ in range(rnd.randint(5, 12))]
        for _ in range(rnd.choice([0, 1, 1, 2, 3])):
            elts.insert(rnd.randint(1, len(elts)), rnd.choice(elts))
        src = "X = " + rnd.choice(leads) + rnd.choice(seps).join(elts) + rnd.choice(trails) + "\n"
        node = ast.parse(src).body[0].value
        kept, seen = [], set()
        for e in node.elts:
            if ast.dump(e) not in seen:
                seen.add(ast.dump(e))
                kept.append(e)
        r = sn.dedupe_source(src)
        assert ast.dump(ast.parse(r.text).body[0].value) == ast.dump(ast.Set(elts=kept)), src
        if len(kept) == len(node.elts):
            assert r.text == src and not r.changed
            untouched += 1
        else:
            assert r.changed and r.dups_removed == len(node.elts) - len(kept)
            edited += 1
    assert edited >= 300 and untouched >= 20, "the generator stopped producing both kinds of case"


# ------------------------------------------------------------- the request body, modes and kill switches

CODE = "Here is my code:\n\n```python\nX = {1, 2, 3, 4, 5, 5}\ndef f():\n    return 1\n```\n\nAnd {a, b, c, d, e, e} in prose.\n"
CLEAN = CODE.replace("5, 5}", "5}")
ON, SHADOW = {"CHEAPER_LAYER_SET_NORM": "on"}, {"CHEAPER_LAYER_SET_NORM": "shadow"}


def body(**kw):
    b = {"model": "claude-sonnet-5-5", "max_tokens": 64, "tools": [{"name": "t"}],
         "system": [{"type": "text", "text": CODE}],
         "messages": [{"role": "user", "content": CODE},
                      {"role": "assistant", "content": [{"type": "text", "text": CODE}]},
                      {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "u", "content": CODE},
                                                    {"type": "text", "text": CODE}]}]}
    b.update(kw)
    return b


def test_off_is_the_default_and_costs_nothing():
    b, sink = body(), lk.MemorySink()
    out, ctx = sn.pre_forward(b, env={}, sink=sink)
    assert out is b and ctx is None and sink.events == []


def test_shadow_reports_what_on_would_remove_and_never_changes_the_body():
    b, sink = body(), lk.MemorySink()
    out, ctx = sn.pre_forward(b, env=SHADOW, sink=sink, session="s1")
    assert out is b and ctx.applied is False and ctx.result.dups_removed == 3
    (ev,) = sink.events
    assert (ev.layer, ev.mode, ev.action, ev.applied, ev.session) == ("set_norm", "shadow", "shadow", False, "s1")
    assert ev.est_tokens_avoided == sn.est_tokens_saved(ev.detail["chars_removed"]) and ev.est_basis == sn.BASIS
    assert ev.observed is None and ev.overhead_ms is not None


def test_on_edits_only_user_and_system_text_blocks_and_shares_everything_else():
    b = body()
    out, ctx = sn.pre_forward(b, env=ON)
    assert ctx.applied is True and out is not b
    assert out["system"][0]["text"] == CLEAN and out["messages"][0]["content"] == CLEAN
    assert out["messages"][2]["content"][1]["text"] == CLEAN
    assert out["messages"][1] is b["messages"][1], "an assistant turn is never read"
    assert out["messages"][2]["content"][0] is b["messages"][2]["content"][0], "a tool_result is never read"
    assert out["tools"] is b["tools"] and b["messages"][0]["content"] == CODE, "the caller's body is not mutated"


def test_kill_switches_env_header_and_per_layer_name():
    for env, hdr in (({**ON, "CHEAPER_LAYERS_DISABLE": "1"}, None), (ON, {"x-cheaper-layers-off": "all"}),
                     (ON, {"x-cheaper-layers-off": "set_norm"}), (ON, {"X-Cheaper-Layers-Off": "budget, set_norm"})):
        b = body()
        out, ctx = sn.pre_forward(b, headers=hdr, env=env)
        assert out is b and ctx is None
    out, ctx = sn.pre_forward(body(), headers={"x-cheaper-layers-off": "budget"}, env=ON)
    assert ctx is not None and ctx.applied, "another layer's switch does not turn this one off"
    assert sn.pre_forward(body(), env={"CHEAPER_LAYER_SET_NORM": "bogus"})[1] is None


def test_the_literal_marker_and_a_foreign_family_or_shape_are_left_alone():
    for kw in ({"headers": {"x-cheaper-literal": "1"}}, {"provider": "openai"}):
        b = body()
        out, ctx = sn.pre_forward(b, env=ON, **kw)
        assert out is b and ctx.applied is False
    assert sn.pre_forward({"messages": "nope"}, env=ON)[0] == {"messages": "nope"}


def test_an_event_holds_counts_sizes_and_an_estimate_but_never_prompt_text():
    marker = "QZXMARKER9"
    text = f"```python\n{marker} = {{'{marker}a', '{marker}b', '{marker}c', '{marker}d', '{marker}e', '{marker}a'}}\n```"
    sink = lk.MemorySink()
    sn.pre_forward({"model": "m", "messages": [{"role": "user", "content": text}]}, env=ON, sink=sink)
    dumped = json.dumps(sink.events[0].to_dict())
    assert marker not in dumped and sink.events[0].detail["dups_removed"] == 1


def test_a_hostile_body_never_raises():
    for bad in (None, {}, {"model": "m", "messages": [None, 3, {"role": "user", "content": 7},
                                                      {"role": "user", "content": [None, {"type": "text", "text": 5}]}],
                           "system": [3, None, {"type": "text"}]}):
        sn.pre_forward(bad, env=ON, sink=lk.MemorySink())
        sn.process_body(bad)


def test_the_output_is_a_pure_function_of_the_block_so_the_prefix_never_moves():
    turn1 = [{"role": "user", "content": CODE}]
    turn5 = turn1 + [{"role": "assistant", "content": "ok"}, {"role": "user", "content": "more"}] * 2
    a, _ = sn.process_body({"messages": turn1})
    b, _ = sn.process_body({"messages": turn5})
    assert a["messages"][0] == b["messages"][0]
    sn.clear_memo()
    c, _ = sn.process_body({"messages": turn5})
    assert c["messages"][0] == a["messages"][0], "a cold memo gives the same bytes as a warm one"
    assert sn.process_text(CODE).text == sn.process_text(CODE).text == CLEAN


def test_the_memo_is_bounded_by_entries_and_by_characters(monkeypatch):
    monkeypatch.setattr(sn, "MEMO_MAX", 8)
    for i in range(30):
        sn.process_text(f"```python\nX{i} = {{1, 2, 3, 4, 5, 5}}\n```")
    assert len(sn._memo) <= 8
    monkeypatch.setattr(sn, "MEMO_CHARS", 200)
    sn.clear_memo()
    for i in range(30):
        sn.process_text(f"```python\nX{i} = {{1, 2, 3, 4, 5, 5}}\n```" + " " * 40)
    assert 0 < sn._memo_chars <= 200 and len(sn._memo) >= 1


def test_p95_added_latency_is_far_inside_the_budget_cold_and_warm():
    block = "```python\n" + "".join(f"S{i} = {{{', '.join(str(i * 7 + j) for j in range(12))}, {i * 7}}}\n" for i in range(40)) + "```"
    b = {"model": "m", "messages": [{"role": "user", "content": f"turn {k}\n{block}"} for k in range(12)]}
    cold, warm = [], []
    for _ in range(12):
        sn.clear_memo()
        with lk.timed() as t:
            out, agg = sn.process_body(b)
        cold.append(t.ms)
        with lk.timed() as t:
            sn.process_body(b)
        warm.append(t.ms)
    assert agg.dups_removed == 12 * 40 and out is not b
    assert lk.p95(cold) < lk.LATENCY_BUDGET_MS and lk.p95(warm) < lk.p95(cold) + 1
