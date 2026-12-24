"""Tests for `context_pack`: the pure scorer and its shadow numbers (layer 6 of the import-prune set, phase two).

Design record: docs/infra-savings/2026-12-21-import-prune-set-context-pack.md. Every protective clause below has a
NEGATIVE CONTROL: the same array without the trait IS selected, so a protection that quietly protects everything fails.
"""

from __future__ import annotations

import copy
import json
import math
import os
import random
import re

import pytest

import context_pack as C
import layer_kit as lk

RATES = {"in": 4.0, "cacheRead": 0.2, "cacheWrite": 5.0}      # per million tokens; Opus 5.5 in the catalog
SECRET = "ZQX-private-prompt-text-77"


# ------------------------------------------------------------------------------------------------- builders


def rich(n, seed=0):
    """Random lowercase words: compressible only a little, so density is high, and no token is `specific`."""
    r = random.Random(seed)
    out, size = [], 0
    while size < n:
        w = "".join(r.choice("abcdefghijklmnopqrstuvwxyz") for _ in range(r.randrange(3, 9)))
        out.append(w)
        size += len(w) + 1
    return " ".join(out)[:n]


def bland(n):
    """Repeated filler: compresses to almost nothing, so density is near zero."""
    return ("ok " * n)[:n]


def human(text):
    return {"role": "user", "content": [{"type": "text", "text": text}]}


def call(i, name="Read", **inp):
    return {"role": "assistant", "content": [{"type": "tool_use", "id": f"toolu_{i}", "name": name, "input": inp}]}


def result(i, content, **extra):
    return {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"toolu_{i}", "content": content,
                                         **extra}]}


def exch(i, text, name="Read", extra=None, **inp):
    return [call(i, name, **inp), result(i, text, **(extra or {}))]


def req(*parts, model="claude-opus-5-5", **kw):
    msgs = []
    for p in parts:
        msgs.extend(p if isinstance(p, list) else [p])
    return {"model": model, "max_tokens": 1024, "messages": msgs, **kw}


def scenario(n=10, target=None, tail=None, **kw):
    """`n` old unreferenced exchanges of ~1,500 tokens each. `target` is `(order, dict)` overriding that exchange's
    `text`, `name`, `extra` or `inp`. `tail` is a final human message."""
    parts = [human("start the task")]
    for i in range(n):
        spec = {"text": rich(6000, i), "name": "Read", "extra": None, "inp": {"file_path": f"src/pkg{i}/mod_{i}.py"}}
        if target and target[0] == i:
            spec.update(target[1])
        parts.append(exch(i, spec["text"], spec["name"], spec["extra"], **spec["inp"]))
    if tail:
        parts.append(human(tail))
    return req(*parts, **kw)


def plan_of(body, **kw):
    kw.setdefault("mode", "shadow")
    return C.shadow_plan(body, **kw)


def selected(body, **kw):
    return set(plan_of(body, **kw).selected_orders)


def scored_of(body, **kw):
    return C.score_exchanges(C.segment(body), **kw)


def pairs_ok(body):
    """Every tool_use is answered by exactly its tool_results in the very next user message."""
    msgs = body["messages"]
    for i, m in enumerate(msgs):
        uses = [b["id"] for b in m["content"] if isinstance(m["content"], list) and b.get("type") == "tool_use"]
        if uses:
            nxt = msgs[i + 1]
            got = [b["tool_use_id"] for b in nxt["content"] if b.get("type") == "tool_result"]
            if sorted(got) != sorted(uses) or nxt["role"] != "user":
                return False
    return True


# ------------------------------------------------------------------------------------------ segmentation


def test_segment_pairs_each_result_with_its_use_and_orders_oldest_first():
    body = scenario(4)
    seg = C.segment(body)
    assert seg.blocked is None
    assert len(seg.exchanges) == 4                                   # non-empty companion
    assert [e.tool_use_id for e in seg.exchanges] == [f"toolu_{i}" for i in range(4)]
    assert [e.order for e in seg.exchanges] == [0, 1, 2, 3]
    assert all(e.tool_name == "Read" for e in seg.exchanges)
    assert all(e.result_msg == e.use_msg + 1 for e in seg.exchanges)
    assert seg.exchanges[0].chars == 6000


def test_parallel_tool_use_is_matched_by_id_not_by_position():
    a = {"role": "assistant", "content": [
        {"type": "tool_use", "id": "p1", "name": "Read", "input": {"file_path": "src/one/first_file.py"}},
        {"type": "tool_use", "id": "p2", "name": "Grep", "input": {"pattern": "second_symbol"}}]}
    u = {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "p2", "content": rich(5000, 2)},      # reversed on purpose
        {"type": "tool_result", "tool_use_id": "p1", "content": rich(5000, 1)}]}
    seg = C.segment(req(human("go"), a, u))
    assert seg.blocked is None
    assert {(e.tool_use_id, e.tool_name) for e in seg.exchanges} == {("p1", "Read"), ("p2", "Grep")}
    by = {e.tool_use_id: e for e in seg.exchanges}
    assert by["p2"].result_idx == 0 and by["p1"].result_idx == 1


@pytest.mark.parametrize("name, build", [
    ("use_without_result_at_end", lambda: req(human("go"), call(1))),
    ("use_followed_by_assistant", lambda: req(human("go"), call(1), {"role": "assistant", "content": "hm"})),
    ("result_with_other_id", lambda: req(human("go"), call(1), result(2, "x"))),
    ("orphan_result", lambda: req(human("go"), result(9, "x"))),
    ("duplicate_use_ids", lambda: req(human("go"), {"role": "assistant", "content": [
        {"type": "tool_use", "id": "d", "name": "A", "input": {}},
        {"type": "tool_use", "id": "d", "name": "B", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "d", "content": "x"}]})),
    ("missing_one_of_two_results", lambda: req(human("go"), {"role": "assistant", "content": [
        {"type": "tool_use", "id": "a", "name": "A", "input": {}},
        {"type": "tool_use", "id": "b", "name": "B", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "a", "content": "x"}]})),
])
def test_an_unmatched_pair_blocks_the_whole_request_and_nothing_is_selected(name, build):
    body = build()
    assert C.segment(body).blocked == "malformed_tool_pairs", name
    plan = plan_of(body, threshold=2.0)
    assert plan.blocked == "malformed_tool_pairs" and plan.selected == 0 and plan.marks == ()


def test_a_good_pair_next_to_a_bad_one_does_not_rescue_the_request():
    good = scenario(6)
    good["messages"].append(call(99))                                # a trailing use with no result
    plan = plan_of(good, threshold=2.0)
    assert plan.blocked == "malformed_tool_pairs" and plan.selected == 0


@pytest.mark.parametrize("body, reason", [
    ("junk", "not_a_dict"), ({"model": "m"}, "no_messages"), ({"messages": []}, "no_messages"),
    ({"messages": ["x"]}, "malformed_messages"), (req(human("only a question")), "no_exchanges"),
])
def test_unusable_bodies_are_blocked_with_a_reason_and_never_raise(body, reason):
    plan = plan_of(body)
    assert plan.blocked == reason and plan.selected == 0


# -------------------------------------------------------------------------- the spec's test: keep high, drop low


def test_high_priority_block_is_kept_and_low_priority_block_is_dropped_when_space_is_tight():
    parts = [human("start")]
    for i in range(10):
        if i == 2:        # the block the user will ask about: code with names, referenced later
            text = "def compute_invoice_total(items):\n    return sum(items)\n" + rich(5900, 22)
            parts.append(exch(i, text, file_path="src/billing/invoice_totals.py"))
        elif i == 3:      # the block nobody needs: repeated filler, same size, same age
            parts.append(exch(i, bland(6000), file_path="src/misc/noise_dump.log"))
        else:
            parts.append(exch(i, rich(6000, i), file_path=f"src/pkg{i}/mod_{i}.py"))
    parts.append(human("now change compute_invoice_total in src/billing/invoice_totals.py"))
    body = req(*parts)
    sc = scored_of(body)
    high, low = sc[2], sc[3]
    assert not high.protected and not low.protected
    assert high.ex.hits_user >= 2                                    # path and function name
    assert low.score < high.score
    # a tight window: ask for exactly one block's worth. The low block goes, the high block stays.
    chosen = selected(body, must_remove_tokens=low.removed_low)
    assert chosen == {3}
    # and by threshold: between the two scores
    cut = (high.score + low.score) / 2
    assert 3 in selected(body, threshold=cut) and 2 not in selected(body, threshold=cut)


def test_fit_mode_reports_what_it_could_not_cover_and_takes_candidates_lowest_first():
    body = scenario(10)
    sc = [s for s in scored_of(body) if not s.protected]
    assert len(sc) == 7                                              # 10 minus the 3 recent ones
    huge = plan_of(body, must_remove_tokens=10_000_000)
    assert huge.selected == 7 and huge.fit_shortfall_tokens > 0
    one = plan_of(body, must_remove_tokens=1)
    assert one.selected == 1 and one.fit_shortfall_tokens == 0
    lowest = min(sc, key=lambda s: (s.score, -s.tokens_low, s.ex.order))
    assert one.selected_orders == (lowest.ex.order,)
    need = sc[0].removed_low + 1                                     # a little more than one block
    two = plan_of(body, must_remove_tokens=need)
    assert two.selected == 2 and two.removed_tokens_low >= need


# ------------------------------------------------------------------------------------- the score inputs


def test_a_later_user_mention_keeps_an_old_block_that_an_unmentioned_twin_loses():
    body = scenario(10, tail="please look again at alpha_service.py",
                    target=(1, {"inp": {"file_path": "src/a/alpha_service.py"}}))
    sc = scored_of(body)
    mentioned, twin = sc[1], sc[2]
    assert mentioned.ex.hits_user == 1 and twin.ex.hits_user == 0
    assert mentioned.score > twin.score
    cut = (mentioned.score + twin.score) / 2
    assert 1 not in selected(body, threshold=cut) and 2 in selected(body, threshold=cut)


def test_the_latest_human_turn_counts_even_when_it_comes_before_the_exchange():
    body = req(human("fix src/billing/invoice_totals.py"),
               *[exch(i, rich(6000, i), file_path=("src/billing/invoice_totals.py" if i == 0
                                                    else f"src/pkg{i}/mod_{i}.py")) for i in range(8)])
    sc = scored_of(body)
    assert sc[0].ex.hits_user == 1 and sc[1].ex.hits_user == 0


def test_an_older_human_turn_does_not_count_once_a_newer_one_exists():
    first = human("read src/old/legacy_module.py")
    body = req(first, exch(0, rich(6000, 0), file_path="src/old/legacy_module.py"),
               human("a different question, no names in it"),
               *[exch(i, rich(6000, i), file_path=f"src/pkg{i}/mod_{i}.py") for i in range(1, 7)])
    assert scored_of(body)[0].ex.hits_user == 0


def test_a_later_edit_by_the_model_keeps_the_file_it_edits():
    body = req(human("go"),
               *[exch(i, rich(6000, i), file_path=f"src/pkg{i}/mod_{i}.py") for i in range(6)],
               call(60, "Edit", file_path="src/pkg0/mod_0.py", old_string="a", new_string="b"),
               result(60, "File updated."),
               *[exch(i, rich(6000, i), file_path=f"src/pkg{i}/mod_{i}.py") for i in range(7, 10)])
    sc = scored_of(body)
    assert sc[0].ex.hits_model == 1 and sc[1].ex.hits_model == 0


def test_the_models_immediate_comment_on_a_result_is_not_a_reference():
    commented = [exch(0, rich(6000, 0), file_path="src/pkg0/mod_0.py"),
                 {"role": "assistant", "content": [{"type": "text", "text": "I read src/pkg0/mod_0.py, fine."}]},
                 human("ok continue")]
    body = req(human("go"), *commented,
               *[exch(i, rich(6000, i), file_path=f"src/pkg{i}/mod_{i}.py") for i in range(1, 8)])
    assert scored_of(body)[0].ex.hits_model == 0


def test_a_key_in_most_exchanges_is_not_a_reference_to_any_of_them():
    def build(shared_everywhere):
        parts = [human("check shared_config.py")]
        for i in range(8):
            inp = {"file_path": f"src/pkg{i}/mod_{i}.py"}
            if shared_everywhere or i == 0:
                inp["also"] = "src/common/shared_config.py"
            parts.append(exch(i, rich(6000, i), **inp))
        return req(*parts)
    common = scored_of(build(True))
    rare = scored_of(build(False))
    assert all(s.ex.hits_user == 0 for s in common)                  # in 100% of exchanges: dropped as common
    assert rare[0].ex.hits_user == 1 and all(s.ex.hits_user == 0 for s in rare[1:])


def test_reference_hits_counts_each_key_once_and_matches_a_file_name_or_a_name_part():
    later = C._expand("see context_pack.py and also CONTEXT_PACK twice, context_pack.py again")
    assert C.reference_hits(["src/app/context_pack.py"], later) == 1
    assert C.reference_hits(["src/app/context_pack.py", "src/app/other_module.py"], later) == 1
    assert C.reference_hits(["src/app/context_pack.py"], set()) == 0
    assert C.reference_hits([], later) == 0
    assert C._keys("the function returns a message about nothing in particular", 10) == []   # plain prose is no key


def test_density_separates_filler_from_content_and_the_outcome_input_is_absent():
    body = scenario(6, target=(1, {"text": bland(6000)}))
    sc = scored_of(body)
    assert sc[1].inputs["density"] < 0.1 < 0.9 < sc[0].inputs["density"]
    assert all(s.inputs["outcome"] is None for s in sc)
    assert sc[1].score < sc[0].score


def test_recency_halves_every_half_life_of_exchanges():
    sc = scored_of(scenario(10), half_life=2)
    assert sc[9].inputs["recency"] == 1.0 and sc[7].inputs["recency"] == pytest.approx(0.5)
    assert sc[5].inputs["recency"] == pytest.approx(0.25)


def test_bad_weights_are_ignored_and_the_defaults_are_logged():
    for bad in ({"recency": -1}, {"recency": float("nan")}, {"recency": "x"}, {"nope": 5}, {"recency": True}):
        assert plan_of(scenario(5), weights=bad).weights == C.DEFAULT_WEIGHTS
    assert plan_of(scenario(5), weights={"recency": 1.0}).weights["recency"] == 1.0


# --------------------------------------------------------------------------- protection, each with a control

_ERR = "Traceback (most recent call last):\n  File x\nValueError: boom\n" + rich(5000, 5)
_TRAITS = {
    "error": {"extra": {"is_error": True}},
    "error ": {"text": _ERR},
    "open_item": {"text": "TODO: finish the migration\n" + rich(5900, 6)},
    "keep_tool": {"name": "Bash"},
    "client_breakpoint": {"extra": {"cache_control": {"type": "ephemeral"}}},
    "non_text": {"text": [{"type": "text", "text": rich(5000, 7)},
                          {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AAAA"}}]},
    "too_small": {"text": rich(120, 8)},
}


@pytest.mark.parametrize("reason", list(_TRAITS))
def test_each_protection_holds_and_its_absence_lets_the_block_go(reason):
    key = reason.strip()
    kw = {"keep_tools": ("Bash",)} if key == "keep_tool" else {}
    with_trait = scenario(9, target=(2, _TRAITS[reason]))
    without = scenario(9)
    p = plan_of(with_trait, threshold=2.0, **kw)               # threshold 2.0 selects every candidate
    c = plan_of(without, threshold=2.0, **kw)
    assert key in C.score_exchanges(C.segment(with_trait), **kw)[2].protected
    assert 2 not in p.selected_orders and p.protected.get(key) == 1
    assert 2 in c.selected_orders and key not in c.protected   # negative control: nothing else holds block 2


def test_the_most_recent_exchanges_are_never_candidates():
    body = scenario(10)
    p = plan_of(body, threshold=2.0)
    assert set(p.selected_orders) == set(range(7)) and p.protected == {"recent": 3}
    assert set(plan_of(body, threshold=2.0, keep_recent=0).selected_orders) == set(range(10))
    assert set(plan_of(body, threshold=2.0, keep_recent=5).selected_orders) == set(range(5))


def test_nothing_before_the_last_thinking_block_is_touched_and_what_follows_is_eligible():
    parts = [human("go")]
    for i in range(10):
        a = call(i, file_path=f"src/pkg{i}/mod_{i}.py")
        if i == 5:
            a["content"].insert(0, {"type": "thinking", "thinking": "hmm", "signature": "sig"})
        parts.extend([a, result(i, rich(6000, i))])
    body = req(*parts)
    p = plan_of(body, threshold=2.0, keep_recent=0)
    assert set(p.selected_orders) == {5, 6, 7, 8, 9}                 # results AFTER the thinking message
    assert p.protected == {"thinking_prefix": 5}
    no_thinking = copy.deepcopy(body)
    for m in no_thinking["messages"]:
        if isinstance(m["content"], list):
            m["content"] = [b for b in m["content"] if b.get("type") != "thinking"]
    assert set(plan_of(no_thinking, threshold=2.0, keep_recent=0).selected_orders) == set(range(10))
    redacted = copy.deepcopy(body)
    redacted["messages"][11]["content"][0] = {"type": "redacted_thinking", "data": "x"}
    assert set(plan_of(redacted, threshold=2.0, keep_recent=0).selected_orders) == {5, 6, 7, 8, 9}


def test_plan_counts_add_up_and_a_reason_can_stack():
    body = scenario(10, target=(1, {"extra": {"is_error": True}, "text": "TODO " + rich(5000, 1)}))
    p = plan_of(body, threshold=0.0)
    assert p.exchanges == 10 and p.candidates == 6
    assert p.protected["error"] == 1 and p.protected["open_item"] == 1 and p.protected["recent"] == 3
    assert sum(p.score_bins) == p.candidates


# ----------------------------------------------------------------------------- structure and non-mutation


def _rich_scenario():
    parts = [human("start the task"), {"role": "assistant", "content": [{"type": "text", "text": "plan"}]}, human("go")]
    parts[1]["content"].insert(0, {"type": "thinking", "thinking": "t", "signature": "s"})
    parallel = {"role": "assistant", "content": [
        {"type": "tool_use", "id": "pa", "name": "Read", "input": {"file_path": "src/par/alpha_one.py"}},
        {"type": "tool_use", "id": "pb", "name": "Read", "input": {"file_path": "src/par/beta_two.py"}}]}
    presult = {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "pa", "content": rich(6000, 91)},
        {"type": "tool_result", "tool_use_id": "pb", "content": rich(6000, 92)},
        {"type": "text", "text": "<reminder>" + SECRET + "</reminder>"}]}
    parts += [parallel, presult]
    for i in range(8):
        parts.append(exch(i, rich(6000, i), file_path=f"src/pkg{i}/mod_{i}.py"))
    return req(*parts, system=[{"type": "text", "text": "sys"}], tools=[{"name": "Read"}])


def test_shadow_never_changes_the_request_and_returns_no_body():
    body = _rich_scenario()
    snap = copy.deepcopy(body)
    plan = plan_of(body, threshold=2.0)
    assert body == snap and plan.selected > 0
    assert not hasattr(plan, "body") and isinstance(plan, C.Plan)


def test_a_preview_keeps_every_pair_role_and_untouched_message_and_only_replaces_selected_content():
    body = _rich_scenario()
    snap = copy.deepcopy(body)
    plan = plan_of(body, threshold=2.0)
    out = C.preview_body(body, plan)
    assert body == snap                                              # the input is not mutated
    assert len(out["messages"]) == len(body["messages"]) and pairs_ok(out)
    assert [m["role"] for m in out["messages"]] == [m["role"] for m in body["messages"]]
    assert out["system"] is body["system"] and out["tools"] is body["tools"]
    touched = {r for r, _, _ in plan.marks}
    for i, (a, b) in enumerate(zip(body["messages"], out["messages"])):
        if i not in touched:
            assert a is b                                            # the very same object
    # the thinking block and the text riding with the parallel results are untouched
    assert out["messages"][1]["content"][0]["type"] == "thinking"
    assert out["messages"][4]["content"][2]["text"].endswith("</reminder>")
    for r, idx, marker in plan.marks:
        blk = out["messages"][r]["content"][idx]
        assert blk["content"] == marker and blk["tool_use_id"] == body["messages"][r]["content"][idx]["tool_use_id"]
        assert re.fullmatch(r"\[cheaper context_pack: result omitted, ~\d+ tokens, sha [0-9a-f]{8}\]", marker)
    assert plan.selected == len(plan.marks) >= 5
    assert any(i for i in range(len(plan.marks)) if plan.marks[i][0] == 4)       # one of the parallel pair


def test_the_marker_is_a_pure_function_of_the_content():
    a = plan_of(scenario(8), threshold=2.0)
    b = plan_of(scenario(8, tail="a new human turn"), threshold=2.0)
    assert a.marks and a.marks == tuple(m for m in b.marks if m in a.marks)
    assert C.marker_text(10, "ab" * 4) == C.marker_text(10, "ab" * 4)
    other = scenario(8, target=(0, {"text": rich(6000, 999)}))
    assert plan_of(other, threshold=2.0).marks[0] != a.marks[0]


def test_text_thinking_and_system_are_never_candidates_so_a_directive_cannot_be_dropped():
    body = req(human("never touch the billing module, this is a rule " + rich(20000, 1)),
               *[exch(i, rich(6000, i), file_path=f"src/pkg{i}/mod_{i}.py") for i in range(8)],
               {"role": "assistant", "content": [{"type": "text", "text": "open decision: " + rich(20000, 2)}]},
               human("go on"))
    out = C.preview_body(body, plan_of(body, threshold=2.0))
    assert out["messages"][0] is body["messages"][0] and out["messages"][-2] is body["messages"][-2]


# ----------------------------------------------------------------------------------------------- accounting

R, T = 20_000, 40_000


def test_net_effect_warm_pays_the_rewrite_and_breaks_even_after_the_documented_number_of_later_calls():
    n = C.net_effect(R, T, "warm", RATES)
    assert n["this_call_usd"] == pytest.approx(R * 0.2e-6 - T * 4.8e-6)           # -0.188
    assert n["later_call_usd"] == pytest.approx(R * 0.2e-6)
    assert n["tail_penalty_usd"] == pytest.approx(T * 4.8e-6)
    k = (5.0 - 0.2) / 0.2                                                         # 24 for this model
    assert n["break_even_calls"] == math.ceil(k * T / R) - 1 == 47                # 48 calls in all
    assert n["net_input_equiv_tokens"] == round(n["this_call_usd"] / 4e-6)


def test_net_effect_unknown_is_priced_as_warm_and_labelled_unknown():
    u, w = C.net_effect(R, T, "unknown", RATES), C.net_effect(R, T, "warm", RATES)
    assert u["state"] == "unknown" and {k: v for k, v in u.items() if k != "state"} == \
        {k: v for k, v in w.items() if k != "state"}


def test_net_effect_cold_and_none_have_no_rewrite_penalty():
    cold = C.net_effect(R, T, "cold", RATES)
    assert cold["this_call_usd"] == pytest.approx(R * 5e-6) and cold["break_even_calls"] == 0
    assert cold["later_call_usd"] == pytest.approx(R * 0.2e-6)
    none = C.net_effect(R, T, "none", RATES)
    assert none["this_call_usd"] == none["later_call_usd"] == pytest.approx(R * 4e-6)
    assert none["tail_penalty_usd"] == 0 and none["break_even_calls"] == 0


def test_net_effect_edges_unknown_rates_stay_unknown_and_a_never_paying_drop_says_none():
    assert C.net_effect(R, T, "warm", None) is None
    assert C.net_effect(R, T, "warm", {"in": 4}) is None
    free_read = {"in": 4.0, "cacheRead": 0.0, "cacheWrite": 5.0}
    assert C.net_effect(R, T, "warm", free_read)["break_even_calls"] is None
    zero = C.net_effect(0, T, "warm", RATES)
    assert zero["this_call_usd"] == 0 == zero["tail_penalty_usd"] and zero["break_even_calls"] == 0
    assert C.net_effect(-5, -5, "warm", RATES)["this_call_usd"] == 0


def test_a_cheaper_read_makes_the_drop_slower_to_pay():
    sonnet_old = {"in": 3.0, "cacheRead": 0.3, "cacheWrite": 3.75}                # read 0.1x: multiplier 11.5
    fable = {"in": 8.0, "cacheRead": 0.2, "cacheWrite": 10.0}                     # read 0.025x: multiplier 49
    assert [C.net_effect(R, T, "warm", r)["break_even_calls"] for r in (sonnet_old, RATES, fable)] == [22, 47, 97]


def test_the_catalog_rates_have_the_shape_the_seam_sketch_passes_in():
    import pricing
    r = pricing.rates_for(pricing.resolve_model("claude-sonnet-5-5"))
    assert {"in", "cacheRead", "cacheWrite"} <= set(r)
    assert C.net_effect(1000, 1000, "warm", r) is not None


def test_cache_state_none_unknown_warm_cold_and_the_one_hour_lifetime():
    plain = scenario(4)
    assert C.cache_state(plain, 9999) == "none"
    cc = {"type": "ephemeral"}
    cached = scenario(4)
    cached["messages"][-1]["content"][0]["cache_control"] = cc
    assert C.cache_state(cached, None) == "unknown"
    assert C.cache_state(cached, 100) == "warm" and C.cache_state(cached, -5) == "warm"
    assert C.cache_state(cached, 300) == "warm" and C.cache_state(cached, 301) == "cold"
    hour = scenario(4)
    hour["messages"][-1]["content"][0]["cache_control"] = {"type": "ephemeral", "ttl": "1h"}
    assert C.cache_state(hour, 301) == "warm" and C.cache_state(hour, 3601) == "cold"
    tools_hour = scenario(4, tools=[{"name": "t", "cache_control": {"type": "ephemeral", "ttl": "1h"}}])
    assert C.cache_state(tools_hour, 301) == "warm"


def test_plan_net_ties_to_its_own_fields_for_each_cache_state():
    body = scenario(10)
    body["messages"][-1]["content"][0]["cache_control"] = {"type": "ephemeral"}
    for gap, state in ((None, "unknown"), (50, "warm"), (900, "cold")):
        p = plan_of(body, threshold=2.0, rates=RATES, gap_seconds=gap)
        assert p.cache_state == state and p.selected == 7
        assert p.net == C.net_effect(p.removed_tokens_low, p.tail_tokens_high, state, RATES)
        assert p.first_change_msg == min(m[0] for m in p.marks) == 2
    seg = C.segment(body)
    p = plan_of(body, threshold=2.0, rates=RATES, gap_seconds=50)
    assert p.tail_tokens_high == C._tok_high(sum(seg.msg_chars[p.first_change_msg:])) - p.removed_tokens_low > 0
    assert plan_of(scenario(10), threshold=2.0, rates=RATES).cache_state == "none"
    assert plan_of(body, threshold=2.0).net is None                              # no rates, no dollars


def test_nothing_selected_means_no_tail_and_a_zero_net():
    p = plan_of(scenario(10), threshold=0.0, rates=RATES)
    assert p.selected == 0 and p.first_change_msg is None and p.tail_tokens_high == 0
    assert p.net["this_call_usd"] == 0


def test_the_estimator_undercounts_the_saving_and_overcounts_the_tail():
    body = scenario(10)
    p = plan_of(body, threshold=2.0)
    removed_chars = sum(e.chars for e in C.segment(body).exchanges[:7])
    assert p.removed_tokens_low <= removed_chars / 3 and p.removed_tokens_low <= removed_chars / 4
    assert C._tok_high(3000) == 1000 and C._tok_low(3000) == 750


# ----------------------------------------------------------------------------------- switches and bounds


@pytest.mark.parametrize("mode", ["off", "", None, "OFF", "On", "enabled", 1])
def test_anything_but_shadow_or_on_does_nothing_and_reads_nothing(mode):
    class Boom(dict):
        def get(self, *a, **k):
            raise AssertionError("the body was read")
        __getitem__ = get
    assert C.shadow_plan(Boom(), mode=mode) is None
    assert C.shadow_plan(scenario(8), mode=mode) is None


def test_on_behaves_exactly_like_shadow_because_there_is_no_apply():
    body = scenario(8)
    snap = copy.deepcopy(body)
    a, b = plan_of(body, mode="shadow", threshold=2.0), plan_of(body, mode="on", threshold=2.0)
    assert body == snap and a.selected_orders == b.selected_orders and b.mode == "on"


def test_a_fault_inside_the_plan_is_swallowed_into_a_blocked_plan(monkeypatch):
    monkeypatch.setattr(C, "score_exchanges", lambda *a, **k: 1 / 0)
    p = C.shadow_plan(scenario(8), mode="shadow")
    assert p.blocked == "error" and p.selected == 0


def test_size_bounds_block_instead_of_working_harder(monkeypatch):
    monkeypatch.setattr(C, "MAX_EXCHANGES", 5)
    assert plan_of(scenario(6)).blocked == "too_many_exchanges"
    monkeypatch.setattr(C, "MAX_EXCHANGES", 2000)
    monkeypatch.setattr(C, "MAX_TOTAL_CHARS", 1000)
    assert plan_of(scenario(6)).blocked == "too_large"
    monkeypatch.setattr(C, "MAX_TOTAL_CHARS", 8_000_000)
    monkeypatch.setattr(C, "MAX_MESSAGES", 4)
    assert plan_of(scenario(6)).blocked == "too_large"


def test_nothing_in_the_gateway_calls_the_module_yet():
    """The lane's claim is 'wires nothing'. Update this when phase three lands a call site."""
    app = os.path.join(os.path.dirname(__file__), "..", "app")
    hits = [f for f in os.listdir(app) if f.endswith(".py") and f != "context_pack.py"
            and re.search(r"^\s*(import|from)\s+context_pack\b", open(os.path.join(app, f), encoding="utf-8").read(),
                          re.M)]
    assert os.path.exists(os.path.join(app, "app.py")) and hits == []


# ------------------------------------------------------------------------------------- event and privacy


def test_the_event_is_a_shadow_row_that_claims_no_saving_and_holds_no_text():
    parts = [human("go " + SECRET)]
    for i in range(10):
        parts.append(exch(i, f"{SECRET}-{i} " + rich(6000, i), file_path=f"src/{SECRET}/mod_{i}.py"))
    body = req(*parts)
    plan = plan_of(body, threshold=2.0, rates=RATES, gap_seconds=10)
    ev = C.plan_event(plan, session="s-1")
    d = ev.to_dict()
    assert d["layer"] == "context_pack" and d["applied"] is False and d["est_tokens_avoided"] is None
    assert d["mode"] == "shadow" and d["action"] == "shadow" and d["session"] == "s-1"
    assert d["detail"]["shadow"]["selected"] == plan.selected == 7
    assert d["detail"]["shadow"]["net"]["this_call_usd"] == plan.net["this_call_usd"]
    blob = json.dumps(d)
    assert SECRET not in blob and "mod_" not in blob and "sha " not in blob
    sink = lk.MemorySink()
    lk.emit(sink, ev)
    assert len(sink.by_layer("context_pack")) == 1


def test_a_blocked_plan_becomes_a_skip_event():
    ev = C.plan_event(plan_of(req(human("go"), call(1))))
    assert ev.action == "skip:malformed_tool_pairs" and ev.applied is False and ev.est_tokens_avoided is None


def test_the_plan_is_deterministic():
    body = scenario(12, tail="again alpha_service.py")
    a, b = plan_of(body, rates=RATES).to_dict(), plan_of(body, rates=RATES).to_dict()
    a.pop("overhead_ms"), b.pop("overhead_ms")
    assert a == b


# ---------------------------------------------------------------------------------------------- latency


def test_p95_overhead_on_a_400_exchange_array_is_far_inside_the_200_ms_budget():
    body = scenario(400, tail="check mod_17.py again")
    body["messages"][-1]["content"][0]["cache_control"] = {"type": "ephemeral"}
    runs = [plan_of(body, rates=RATES, gap_seconds=20) for _ in range(40)]   # 40 samples, so p95 is a percentile: under 20 it is the single slowest run
    assert all(p.exchanges == 400 and p.blocked is None for p in runs)           # it analysed something
    assert lk.p95(p.overhead_ms for p in runs) < lk.LATENCY_BUDGET_MS
