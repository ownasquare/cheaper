"""block_merge: a measurement-only library. What these tests pin, and what they cannot.

They pin the plan (what would be shortened, and what would not), the stand-down rules, the accounting, the
prefix-stability property, the round trip of the proposed form, the kill switches, "never changes a request", never-raises
and the latency budget. They do NOT show that a model reads the shortened form correctly, and the fixtures are shaped
text, not traffic: nothing here says how often adjacent blocks share an opening in real use.
"""

import copy
import json
import random

import pytest

import block_merge as bm
import layer_kit as lk

HDR = "".join("Shared opening line %02d, written long enough to matter here\n" % i for i in range(12))
MARK = "Shared opening line"


def T(text, **kw):
    return {"type": "text", "text": text, **kw}


def user(*blocks):
    return {"role": "user", "content": list(blocks)}


def body(*msgs, **kw):
    return {"model": "claude-sonnet-5-5", "messages": list(msgs), **kw}


def pair(a="alpha\n", b="beta\n", head=HDR):
    return body(user(T(head + a), T(head + b)))


def user_runs(plan):
    return [r for r in plan.runs if r.zone == "user_text"]


# ------------------------------------------------------------------------------------------ the plan


def test_two_blocks_with_a_long_shared_opening_are_planned():
    plan = bm.plan_body(pair())
    (r,) = user_runs(plan)
    assert (r.msg, r.start, r.blocks, r.prefix_lines, r.prefix_chars) == (0, 0, 2, 12, len(HDR))
    assert r.gross_tokens == int(len(HDR) / 4.5) and r.label_tokens == bm.LABEL_TOK
    assert r.net_tokens == r.gross_tokens - r.label_tokens >= bm.MIN_NET_TOKENS
    assert plan.est_net_tokens == plan.would_net_tokens == r.net_tokens


def test_unrelated_blocks_are_left_separate_and_were_inspected():
    plan = bm.plan_body(body(user(T("The quick brown fox jumps over the lazy dog.\n" * 6),
                                  T("Pack my box with five dozen liquor jugs.\n" * 6))))
    assert plan.zones["user_text"].pairs == 1, "the pair must have been compared, or 0 runs proves nothing"
    assert plan.runs == () and plan.est_net_tokens == 0


def test_the_derived_constants_are_pinned():
    assert bm.LABEL_TOK == 24 and bm.MIN_PAIR_CHARS == 113 and bm.MIN_NET_TOKENS == 40


@pytest.mark.parametrize("line_chars, merged", [(287, True), (286, False)])
def test_the_forty_token_floor_is_inclusive_and_net_of_the_label(line_chars, merged):
    head = "a" * line_chars + "\n"                      # 288 chars -> 64 tokens credited, net 40; 287 -> 63, net 39
    plan = bm.plan_body(pair("tail one\n", "tail two\n", head))
    assert bool(user_runs(plan)) is merged
    z = plan.zones["user_text"]
    assert z.pairs == 1 and z.below_floor == (0 if merged else 1)


def test_the_label_is_charged_not_ignored():
    plan = bm.plan_body(pair())
    (r,) = user_runs(plan)
    assert r.net_tokens < r.gross_tokens and r.label_tokens == bm.LABEL_TOK


def test_the_opening_is_cut_at_a_line_break_and_a_single_long_line_is_out_of_scope():
    plan = bm.plan_body(pair("x\n", "y\n", "z" * 600))
    assert plan.runs == () and plan.zones["user_text"].no_line_boundary == 1
    plan = bm.plan_body(pair("half a line, then", "half a line, but"))      # the shared half line is not part of it
    (r,) = user_runs(plan)
    assert r.prefix_chars == len(HDR)


def test_a_run_grows_while_the_net_does_not_fall_and_stops_when_it_would():
    third = HDR[: len(HDR) // 2].rsplit("\n", 1)[0] + "\n"          # shares only half the opening
    plan = bm.plan_body(body(user(T(HDR + "a\n"), T(HDR + "b\n"), T(HDR + "c\n"))))
    (r,) = user_runs(plan)
    assert r.blocks == 3 and r.net_tokens == 2 * (int(len(HDR) / 4.5) - bm.LABEL_TOK)
    plan = bm.plan_body(body(user(T(HDR + "a\n"), T(HDR + "b\n"), T(third + "different\n" * 3))))
    (r,) = user_runs(plan)
    assert r.blocks == 2 and r.prefix_chars == len(HDR)


def test_pairs_counts_each_adjacent_pair_once_even_after_a_rescan():
    s = "p" * 149 + "\n"                                # 150 shared chars: over the pair floor, under the net floor
    plan = bm.plan_body(body(user(T(s + "a\n"), T(s + "b\n"), T(s + "c\n"))))
    z = plan.zones["user_text"]
    assert (z.pairs, z.below_floor, z.runs) == (2, 2, 0), "three blocks hold two adjacent pairs"


def test_identical_is_not_claimed_for_blocks_that_were_cut_for_comparison():
    big = bm.MAX_COMPARE_CHARS
    z = bm.plan_body(body(user(T("x" * big + "AAAA"), T("x" * big + "BBBB")))).zones["user_text"]
    assert z.pairs == 1 and z.identical == 0
    z = bm.plan_body(body(user(T(HDR), T(HDR)))).zones["user_text"]
    assert z.identical == 1


def test_shared_characters_after_the_last_shared_line_break_are_counted_as_unusable():
    tail = "T\n" + "q" * 5000                           # a short first line, then one long shared line
    z = bm.plan_body(body(user(T(tail + "1"), T(tail + "2")))).zones["user_text"]
    assert z.no_line_boundary == 1 and z.runs == 0
    assert bm.plan_body(pair()).zones["user_text"].no_line_boundary == 0


def test_a_non_text_block_between_two_texts_ends_the_run():
    img = {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}}
    plan = bm.plan_body(body(user(T(HDR + "a\n"), img, T(HDR + "b\n"))))
    assert plan.runs == () and plan.zones["user_text"].pairs == 0


@pytest.mark.parametrize("extra", [{"citations": [{"type": "char_location"}]}, {"x": 1}])
def test_a_block_with_citations_or_extra_keys_is_never_part_of_a_run(extra):
    assert bm.plan_body(body(user(T(HDR + "a\n", **extra), T(HDR + "b\n")))).runs == ()
    assert bm.plan_body(body(user(T(HDR + "a\n"), T(HDR + "b\n", **extra)))).runs == ()


def test_cache_control_is_ignored_by_the_decision_so_a_moving_marker_cannot_flip_it():
    cc = {"cache_control": {"type": "ephemeral"}}
    plans = [bm.plan_body(body(user(T(HDR + "a\n", **a), T(HDR + "b\n", **b))))
             for a, b in [({}, {}), (cc, {}), ({}, cc), (cc, cc)]]
    assert plans[0].runs and all(p.runs == plans[0].runs for p in plans)


def test_a_block_that_already_looks_like_the_label_is_not_planned():
    lab = bm.label(12) + "\n"
    assert user_runs(bm.plan_body(pair())), "control: the same two blocks without the label are planned"
    plan = bm.plan_body(body(user(T(lab + HDR + "a\n"), T(lab + HDR + "b\n"))))
    assert plan.runs == () and plan.zones["user_text"].pairs == 0, "a label lookalike ends the run before any compare"


# ----------------------------------------------------------------------- zones that are counted, never claimed


def _result(tid, text):
    return {"type": "tool_result", "tool_use_id": tid, "content": text}


def test_adjacent_tool_results_are_counted_apart_and_never_claimed():
    plan = bm.plan_body(body(user(_result("t1", HDR + "one\n"), _result("t2", HDR + "two\n"))))
    z = plan.zones["tool_result_pair"]
    assert z.pairs == 1 and z.runs == 1 and z.net > 0
    assert plan.would_net_tokens == 0 and user_runs(plan) == []


def test_text_inside_one_tool_result_is_counted_apart_and_never_claimed():
    inner = {"type": "tool_result", "tool_use_id": "t1", "content": [T(HDR + "a\n"), T(HDR + "b\n")]}
    plan = bm.plan_body(body(user(inner)))
    assert plan.zones["tool_result_inner"].runs == 1 and plan.would_net_tokens == 0


def test_assistant_and_system_text_are_counted_apart_and_never_claimed():
    b = body({"role": "assistant", "content": [T(HDR + "a\n"), T(HDR + "b\n")]}, system=[T(HDR + "s1\n"), T(HDR + "s2\n")])
    plan = bm.plan_body(b)
    assert plan.zones["assistant_text"].runs == 1 and plan.zones["system"].runs == 1
    assert plan.would_net_tokens == 0 and plan.est_net_tokens == 0


def test_tool_results_come_first_and_the_text_pair_after_them_is_still_one_run():
    b = body(user(_result("t1", "ok"), _result("t2", "ok"), T(HDR + "a\n"), T(HDR + "b\n")))
    plan = bm.plan_body(b)
    (r,) = user_runs(plan)
    assert r.start == 2 and r.blocks == 2


# ------------------------------------------------------------------------------------------ stand down


def test_a_thinking_block_in_history_blocks_the_claim_but_still_reports_the_ceiling():
    th = {"role": "assistant", "content": [{"type": "thinking", "thinking": "", "signature": "s"}, T("ok")]}
    plan = bm.plan_body(body(user(T("hi")), th, user(T(HDR + "a\n"), T(HDR + "b\n"))))
    assert plan.blocked_by == ("thinking_in_history",)
    assert plan.would_net_tokens > 0 and plan.est_net_tokens == 0


def test_thinking_requested_blocks_the_claim():
    b = pair()
    b["thinking"] = {"type": "enabled", "budget_tokens": 2048}
    assert bm.plan_body(b).blocked_by == ("thinking_requested",)
    b["thinking"] = {"type": "disabled"}
    assert bm.plan_body(b).blocked_by == ()


# ---------------------------------------------------------------------------- purity and prefix stability


def _hist():
    return [user(T(HDR + "a\n"), T(HDR + "b\n")), {"role": "assistant", "content": [T("fine")]},
            user(T("plain question")), {"role": "assistant", "content": [T("sure")]},
            user(T(HDR + "c\n"), T(HDR + "d\n"))]


def test_appending_messages_never_changes_the_decision_for_earlier_ones():
    h = _hist()
    full = bm.plan_body(body(*h))
    assert [r.msg for r in user_runs(full)] == [0, 4], "the property ran over real runs, not an empty plan"
    for k in range(1, len(h) + 1):
        part = bm.plan_body(body(*h[:k]))
        assert part.runs == tuple(r for r in full.runs if r.msg < k), k


def test_the_same_input_gives_the_same_plan_cold_or_warm():
    b = body(*_hist())
    bm._MEMO._d.clear()
    cold = bm.plan_body(b)
    assert len(user_runs(cold)) == 2
    hits = bm._MEMO.hits
    warm = bm.plan_body(b)
    assert bm._MEMO.hits > hits and warm.runs == cold.runs and warm.detail() == cold.detail()


def test_the_memo_is_bounded_and_holds_numbers_only():
    memo = bm._Memo(cap=3)
    for i in range(12):
        memo.runs([HDR + "variant %d\n" % i, HDR + "other %d\n" % i])
    assert len(memo) == 3
    blob = json.dumps([list(map(str, v)) for v in memo._d.values()])
    assert MARK not in blob and all(isinstance(k, bytes) for k in memo._d)


def test_the_memo_key_is_salted_so_it_is_not_a_dictionary_hash_of_the_text():
    import hashlib
    memo = bm._Memo(cap=3)
    texts = [HDR + "a\n", HDR + "b\n"]
    memo.runs(texts)
    plain = hashlib.blake2b(digest_size=12)
    for t in texts:
        plain.update(len(t).to_bytes(8, "big"))
        plain.update(t.encode("utf-8", "surrogatepass"))
    (key,) = memo._d
    assert key != plain.digest() and len(key) == 12


def test_a_sequence_with_very_many_runs_is_recomputed_and_never_kept():
    many = []
    for k in range(bm.MEMO_MAX_RUNS + 6):                      # each pair opens with its own 300-char line
        head = "%06d" % k + "z" * 300 + "\n"
        many += [head + "x\n", head + "y\n"]
    memo = bm._Memo(cap=8)
    found, *_ = memo.runs(many)
    assert len(found) == bm.MEMO_MAX_RUNS + 6 and len(memo) == 0
    memo.runs([HDR + "a\n", HDR + "b\n"])
    assert len(memo) == 1


# --------------------------------------------------------------------------- the proposed form, round trip


def test_the_rendered_form_keeps_the_first_block_and_names_the_shared_lines():
    r = bm.render_run([HDR + "a\n", HDR + "b\n"], len(HDR))
    assert r[0] == HDR + "a\n" and r[1] == bm.label(12) + "\nb\n"
    assert bm.label(1).startswith("[The first line is")


def _rand_text(rng, lines):
    alphabet = "abc é日本語😀 .-_/\t"
    return "".join("".join(rng.choice(alphabet) for _ in range(rng.randint(0, 70))) + rng.choice(["\n", "\r\n"])
                   for _ in range(lines))


def test_render_then_expand_loses_nothing_and_the_saving_is_exact():
    rng, checked = random.Random(7), 0
    for _ in range(200):
        head = _rand_text(rng, rng.randint(12, 30))
        blocks = [head + _rand_text(rng, rng.randint(0, 3)) + rng.choice(["", "tail", "x\n"]) for _ in range(rng.randint(2, 4))]
        runs, *_ = bm._form_runs(blocks)
        for s, n, p in runs:
            part = blocks[s:s + n]
            out = bm.render_run(part, p)
            assert bm.expand_run(out) == part
            lab = len(bm.label(part[0][:p].count("\n"))) + 1
            assert sum(map(len, part)) - sum(map(len, out)) == (n - 1) * (p - lab)
            checked += 1
    assert checked >= 20, "the property ran over real runs, not an empty set"


def test_the_single_line_label_round_trips_too():
    one = "o" * 300 + "\n"
    blocks = [one + "tail a\n", one + "tail b\n"]
    (s, n, p), = bm._form_runs(blocks)[0]
    out = bm.render_run(blocks, p)
    assert out[1].startswith("[The first line is the same as in the first similar text above.]\n")
    assert bm.expand_run(out) == blocks


def test_expand_refuses_a_block_that_was_not_rendered():
    with pytest.raises(ValueError):
        bm.expand_run(["first\n", "no label here\n"])


# ----------------------------------------------------- the entry point: shadow records, nothing changes a request


@pytest.mark.parametrize("mode", ["shadow", "on"])
def test_the_request_is_never_changed_in_shadow_and_on_is_clamped(mode):
    b = pair()
    before = copy.deepcopy(b)
    sink = lk.MemorySink()
    out, plan = bm.pre_forward(b, mode=mode, sink=sink, session="s1")
    assert out is b and b == before, "same object, same content"
    assert plan is not None and plan.est_net_tokens > 0
    (ev,) = sink.by_layer(bm.LAYER)
    assert (ev.action, ev.applied, ev.mode) == ("shadow", False, mode)
    assert ev.est_tokens_avoided == plan.est_net_tokens and ev.est_basis == bm.BASIS
    assert ("clamped" in ev.detail) is (mode == "on")


def test_off_does_nothing_and_records_nothing():
    sink = lk.MemorySink()
    out, plan = bm.pre_forward(pair(), mode="off", sink=sink)
    assert plan is None and sink.events == []


def test_the_event_holds_counts_and_names_never_the_text():
    sink = lk.MemorySink()
    bm.pre_forward(pair(), mode="shadow", sink=sink)
    blob = json.dumps(sink.events[0].to_dict())
    assert MARK not in blob and "alpha" not in blob and "zones" in blob


def test_an_unclaimable_request_logs_a_skip_and_no_saving():
    sink = lk.MemorySink()
    th = {"role": "assistant", "content": [{"type": "thinking", "thinking": "", "signature": "s"}]}
    bm.pre_forward(body(th, user(T(HDR + "a\n"), T(HDR + "b\n"))), mode="shadow", sink=sink)
    bm.pre_forward(body(user(T("one"), T("two"))), mode="shadow", sink=sink)
    a, b = sink.events
    assert (a.action, a.est_tokens_avoided, a.detail["would_net_tokens"] > 0) == ("skip:thinking_in_history", None, True)
    assert (b.action, b.est_tokens_avoided) == ("skip:no_run", None)


def test_the_activation_exposure_counts_every_message_from_the_first_run_on():
    h = [{"role": "user", "content": "x" * 3500}, {"role": "assistant", "content": [T("y" * 700)]},
         user(T(HDR + "a\n"), T(HDR + "b\n")), {"role": "assistant", "content": [T("z" * 70)]}]
    plan = bm.plan_body(body(*h))
    assert plan.exposure_tokens == lk.est_tokens(2 * len(HDR) + 4 + 70)


# ------------------------------------------------------------------------------------------ kill switches


def test_it_is_registered_with_an_unwired_switch_so_the_kill_tests_below_go_through_layer_mode():
    import features
    assert bm.LAYER in lk.LAYERS, "layer_mode answers off for a name that is not registered"
    f = features.BY_ID[bm.LAYER]
    assert (f.wired, f.live, f.env, f.default, f.states) == (False, True, "CHEAPER_LAYER_BLOCK_MERGE", "off", lk.MODES)
    assert lk.layer_mode(bm.LAYER, env={"CHEAPER_LAYER_BLOCK_MERGE": "shadow"}) == "shadow"


def test_default_is_off_and_the_env_selects_the_mode():
    sink = lk.MemorySink()
    assert bm.pre_forward(pair(), env={}, sink=sink)[1] is None and sink.events == []
    bm.pre_forward(pair(), env={"CHEAPER_LAYER_BLOCK_MERGE": "shadow"}, sink=sink)
    assert [e.action for e in sink.events] == ["shadow"]
    bm.pre_forward(pair(), env={"CHEAPER_LAYER_BLOCK_MERGE": "yes"}, sink=sink)       # a typo is off, never on
    assert len(sink.events) == 1


@pytest.mark.parametrize("flag", ["1", "true", "yes", "on"])
def test_the_global_kill_switch_wins(flag):
    env = {"CHEAPER_LAYER_BLOCK_MERGE": "on", "CHEAPER_LAYERS_DISABLE": flag}
    sink = lk.MemorySink()
    assert bm.pre_forward(pair(), env=env, sink=sink)[1] is None and sink.events == []


@pytest.mark.parametrize("off, killed", [("block_merge", True), ("all", True), ("budget, block_merge", True),
                                         ("budget", False)])
def test_the_per_request_header_kills_only_what_it_names(off, killed):
    sink = lk.MemorySink()
    bm.pre_forward(pair(), env={"CHEAPER_LAYER_BLOCK_MERGE": "shadow"}, headers={"X-Cheaper-Layers-Off": off}, sink=sink)
    assert (sink.events == []) is killed


# ------------------------------------------------------------------------- never raises, and the latency budget


@pytest.mark.parametrize("bad", [None, [], "x", 5, {}, {"model": "m"}, {"model": "m", "messages": "no"},
                                 {"model": "m", "messages": [None, 5, {"role": "user", "content": None},
                                                              {"role": "user", "content": [None, 3, {"type": "text"}]}]}])
def test_malformed_bodies_come_back_untouched_and_never_raise(bad):
    before = copy.deepcopy(bad)
    out, _ = bm.pre_forward(bad, mode="shadow", sink=lk.MemorySink())
    assert out is bad and bad == before


def test_another_provider_is_skipped_with_a_reason():
    sink = lk.MemorySink()
    bm.pre_forward(pair(), provider="openai", mode="shadow", sink=sink)
    assert sink.events[0].action == "skip:provider"


def test_a_fault_is_counted_and_never_reaches_the_request(monkeypatch):
    def boom(_):
        raise RuntimeError("x")
    monkeypatch.setattr(bm, "plan_body", boom)
    b, sink = pair(), lk.MemorySink()
    out, plan = bm.pre_forward(b, mode="shadow", sink=sink)
    assert out is b and plan is None and sink.events[0].reason == "error:RuntimeError"


def _big_body(rng, mb=1.0):
    junk = lambda n: "".join(rng.choice("abcdefgh \n") for _ in range(n))
    msgs, size = [], 0
    while size < mb * 1_000_000:
        a, b = junk(30_000), junk(30_000)
        msgs.append(user(_result("t1", a), _result("t2", b), T(HDR + junk(400)), T(HDR + junk(400))))
        msgs.append({"role": "assistant", "content": [T(junk(300))]})
        size += len(a) + len(b) + 2 * len(HDR) + 1000
    shared = "s" * 60_000                                 # adversarial: two results that share 60 KB, with no line break
    msgs.append(user(_result("t1", shared + "1"), _result("t2", shared + "2"), T(HDR + "end 1\n"), T(HDR + "end 2\n")))
    return body(*msgs)


def test_p95_on_a_one_megabyte_body_is_far_under_the_budget():
    b, samples = _big_body(random.Random(3)), []
    assert len(json.dumps(b)) >= 1_000_000
    for _ in range(15):
        bm._MEMO._d.clear()                                   # cold every time: the memo is not what is measured
        with lk.timed() as t:
            plan = bm.plan_body(b)
        samples.append(t.ms)
    assert len(user_runs(plan)) >= 10 and plan.zones["tool_result_pair"].pairs >= 10, "it planned real work"
    assert lk.p95(samples) < lk.LATENCY_BUDGET_MS


def test_the_census_script_finds_a_planted_run_so_a_zero_on_a_real_repo_is_not_a_broken_instrument(tmp_path):
    import pathlib
    import subprocess
    import sys
    script = pathlib.Path(__file__).resolve().parents[4] / "scripts" / "block_merge_ceiling.py"
    repo = tmp_path / "repo"
    (repo / "a").mkdir(parents=True)
    for i in range(3):
        (repo / "a" / ("f%d.txt" % i)).write_text(HDR + "file %d\n" % i)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                    "commit", "-q", "-m", "x"], check=True)
    out = subprocess.run([sys.executable, str(script), "census", str(repo), "HEAD"], capture_output=True, text=True,
                         check=True).stdout
    assert "adjacent pairs compared: 2 | runs over the floor: 1" in out
