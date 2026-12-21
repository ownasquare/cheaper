"""field_prune: a shadow library for predictive tool-result field pruning (set-normalization set, 5).

These tests pin the behaviour the doc (docs/infra-savings/2026-12-21-setnorm-set-field-prune.md) claims:
what is eligible, what the proxy counts as a reference, that a decision is taken once and never moves,
that the required-field override wins, that late references are counted, and that no text is kept.
The library never rewrites a request, so every test also checks the body is untouched.
"""

from __future__ import annotations

import copy
import json

import pytest

import field_prune as fp
import layer_kit as lk

MODEL = "claude-opus-5-5"


def obj_n(i):
    return {"id": i, "title": f"title-{i}", "debug": "zzzzzz-" + "x" * 40, "meta": {"etag": "e" * 20}}


def mk_body(steps, tool="get_item"):
    """steps: [(result, reply)]. The last result is in the LAST user message; its reply is not sent yet."""
    msgs = [{"role": "user", "content": "go"}]
    for i, (res, reply) in enumerate(steps):
        msgs.append({"role": "assistant", "content": [
            {"type": "text", "text": "calling"},
            {"type": "tool_use", "id": f"t{i}", "name": tool, "input": {"q": i}}]})
        content = res if isinstance(res, (str, list)) else json.dumps(res)
        msgs.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": f"t{i}", "content": content}]})
        if i < len(steps) - 1:
            msgs.append({"role": "assistant", "content": reply if isinstance(reply, list)
                         else [{"type": "text", "text": reply or "ok"}]})
    return {"model": MODEL, "messages": msgs}


def warm(p, session, steps, **kw):
    """One request per prefix of `steps`, as a client would send them. Returns the last Report."""
    rep = None
    for k in range(1, len(steps) + 1):
        rep = p.observe(mk_body(steps[:k]), session=session, mode="shadow", **kw)
    return rep


REPLY = "item is called title"          # names the `title` key; carries no id and no debug text


@pytest.fixture()
def pruner():
    return fp.FieldPruner(counters=fp.layers.Counters())


# ------------------------------------------------------------------ parse and flatten


def test_parse_accepts_one_json_object_as_str_or_single_text_block():
    o = {"a": 1}
    assert fp.parse_result_object(json.dumps(o))[0] == o
    assert fp.parse_result_object([{"type": "text", "text": json.dumps(o)}])[0] == o
    assert fp.parse_result_object("  \n" + json.dumps(o, indent=2))[0] == o


@pytest.mark.parametrize("content", [
    "[1, 2]", "42", "{}", "not json", "", None, "{\"a\": ",
    [{"type": "text", "text": "{\"a\":1}"}, {"type": "text", "text": "{\"b\":2}"}],
    [{"type": "image", "source": {}}], [{"type": "text", "text": "{\"a\":1}"}, {"type": "image"}],
    [{"type": "document"}], {"a": 1}, 7,
])
def test_parse_refuses_everything_that_is_not_one_nonempty_object_in_text(content):
    assert fp.parse_result_object(content) is None


def test_parse_refuses_oversized_input_without_parsing_it():
    big = json.dumps({"k": "v" * (fp.MAX_RESULT_BYTES + 1)})
    assert fp.parse_result_object(big) is None


def test_flatten_collapses_arrays_and_sizes_add_up_to_the_compact_object():
    o = {"a": 1, "list": [{"x": 1}, {"x": 2, "y": "yy"}], "n": {"deep": [1, 2, 3]}}
    info = fp.flatten(o)
    assert ("list", "[]", "x") in info and ("list", "[]", "y") in info and ("n", "deep", "[]") in info
    assert info[("list", "[]", "x")].values == [1, 2]
    compact = len(json.dumps(o, separators=(",", ":")).encode())
    assert sum(v.nbytes for k, v in info.items() if len(k) == 1) + 2 == compact


def test_flatten_gives_up_on_a_too_deep_or_too_large_object():
    deep: dict = {}
    cur = deep
    for _ in range(fp.MAX_DEPTH + 2):
        cur["k"] = {}
        cur = cur["k"]
    assert fp.flatten(deep) is None
    assert fp.flatten({f"k{i}": i for i in range(fp.MAX_NODES + 1)}) is None


# --------------------------------------------------------------- the reference proxy


def test_a_key_name_matches_in_snake_camel_and_kebab_forms():
    r = fp.RefText("see mergeCommitSha and the merge-commit-sha header")
    assert r.has_name("merge_commit_sha") and r.has_name("mergeCommitSha")
    assert not fp.RefText("merge commit").has_name("merge_commit_sha")


def test_a_short_key_is_never_matched_by_name_so_it_must_be_quoted_by_value():
    assert not fp.RefText("the id is 7").has_name("id")
    assert fp.RefText("the url is x").has_name("url")


def test_values_match_for_strings_and_numbers_but_never_for_bool_or_null():
    r = fp.RefText("sha abc1234 and number 18, 3.5 done true false null")
    assert r.has_value("abc1234") and r.has_value(18) and r.has_value(3.5)
    assert not r.has_value("ab") and not r.has_value(True) and not r.has_value(False) and not r.has_value(None)
    assert not r.has_value("zzzzzz") and not r.has_value(19)


def test_a_long_string_matches_on_its_first_forty_characters():
    long = "L" * 40 + "tail-that-the-model-did-not-copy" * 3
    assert fp.RefText("quoted: " + "L" * 40).has_value(long)
    assert not fp.RefText("quoted: " + "L" * 39).has_value(long)


def test_a_referenced_leaf_marks_every_ancestor_referenced():
    info = fp.flatten({"head": {"repo": {"owner": {"login": "ownasquare"}}}, "other": {"x": "unmatched-value"}})
    hit = fp.referenced_paths(info, fp.RefText("owned by ownasquare"))
    assert ("head",) in hit and ("head", "repo") in hit and ("head", "repo", "owner", "login") in hit
    assert ("other",) not in hit and ("other", "x") not in hit


# ----------------------------------------------------------- prune and required fields


def test_prune_is_pure_deterministic_and_never_touches_array_elements_themselves():
    o = {"keep": 1, "drop": {"a": 1}, "rows": [{"id": 1, "junk": "j"}, {"id": 2, "junk": "k"}]}
    before = copy.deepcopy(o)
    out = fp.prune(o, {("drop",), ("rows", "[]", "junk")})
    assert o == before
    assert out == {"keep": 1, "rows": [{"id": 1}, {"id": 2}]}
    assert json.dumps(fp.prune(o, {("drop",)})) == json.dumps(fp.prune(o, {("drop",)}))


def test_required_spec_parses_and_matches_bare_names_paths_subtrees_and_the_star_tool():
    req = fp.parse_required("get_pr:head.sha,number;*:labels[];bad;:x")
    assert req == {"get_pr": {"head.sha", "number"}, "*": {"labels[]"}}
    assert fp.is_required("get_pr", ("head", "sha"), req)
    assert fp.is_required("get_pr", ("number",), req) and fp.is_required("get_pr", ("a", "number"), req)
    assert fp.is_required("other", ("labels", "[]", "name"), req)       # "*" and a subtree
    assert not fp.is_required("other", ("number",), req)                # tool-specific
    assert not fp.is_required("get_pr", ("head", "ref"), req)
    assert not fp.is_required("get_pr", ("head_sha",), req)


# ------------------------- the proxy's blind spot: a field that decides something is never quoted


def ready(pr):
    return pr["state"] == "open" and pr["draft"] is False and pr["mergeable_state"] == "clean"


def test_a_field_used_to_branch_is_never_quoted_so_the_proxy_prunes_it_and_the_answer_changes(pruner):
    def pr(i, **kw):
        return {"number": i, "title": f"change-{i}", "state": "open", "draft": False,
                "mergeable_state": "clean", **kw}

    steps = [(pr(i), f"PR {i} is called change-{i} and is ready to merge") for i in range(4)]
    d = warm(pruner, "s", steps).decisions[-1]
    cut = {("state",), ("draft",), ("mergeable_state",)}
    assert {h("state"), h("draft"), h("mergeable_state")} <= d.pruned          # all three decide `ready`
    assert h("number") not in d.pruned and h("title") not in d.pruned           # the two the answer did name
    assert ready(pr(3)) is True
    for k in ("state", "draft", "mergeable_state"):                              # each alone flips the answer
        assert ready(pr(3, **{k: {"state": "closed", "draft": True, "mergeable_state": "dirty"}[k]})) is False
    with pytest.raises(KeyError):
        ready(fp.prune(pr(3), cut))                  # and a pruned copy cannot even be asked: silent loss


# ------------------------------------------------------------- the spec's own test


def steps_n(n, last_reply=None, extra=None):
    out = [(obj_n(i), f"item {i} is called title") for i in range(n)]
    if extra is not None:
        out[-1] = ({**obj_n(n - 1), **extra}, last_reply)
    return out


def h(*path):
    return fp.phash(tuple(path))


def test_an_unused_field_is_omitted_and_a_used_field_is_kept(pruner):
    d = warm(pruner, "s", steps_n(4)).decisions[-1]
    assert h("debug") in d.pruned and h("meta") in d.pruned          # never referenced, a whole subtree
    assert h("title") not in d.pruned and h("id") not in d.pruned    # named / quoted by the model
    assert d.saving_bytes > 0 and d.pruned_bytes < d.reser_bytes <= d.orig_bytes


def test_nothing_is_pruned_before_min_obs_results_were_observed(pruner):
    d = warm(pruner, "s", steps_n(3)).decisions[-1]
    assert d.pruned == frozenset() and d.pruned_bytes == d.reser_bytes
    assert pruner.counters.snapshot()["decisions.learning"] == 3


def test_a_path_seen_in_fewer_than_min_obs_results_is_never_pruned(pruner):
    steps = steps_n(4)
    steps[0] = ({**obj_n(0), "rare": "r" * 20}, steps[0][1])          # only 1 of the 3 observed results carries it
    steps[3] = ({**obj_n(3), "rare": "r" * 20}, None)                 # the live one carries it too
    d = warm(pruner, "s", steps).decisions[-1]
    assert h("debug") in d.pruned and h("rare") not in d.pruned


def test_a_result_needs_a_following_assistant_turn_to_count_as_observed(pruner):
    warm(pruner, "s", steps_n(3))
    # three results exist, but the newest has no follow-up yet: only two are observed
    assert pruner._dead(pruner._session("s"), "get_item")[1] == 2
    warm(pruner, "s", steps_n(4))                                     # a fourth request: the third is observed too
    assert pruner._dead(pruner._session("s"), "get_item")[1] == 3


def test_a_key_never_seen_before_is_never_pruned_and_pins_its_parent(pruner):
    d = warm(pruner, "s", steps_n(4, extra={"brand_new": "n" * 30, "meta": {"etag": "e" * 20, "extra": "q"}})).decisions[-1]
    assert h("brand_new") not in d.pruned
    assert h("meta") not in d.pruned                    # `meta.extra` is unseen, so the subtree stays
    assert h("meta", "etag") in d.pruned and h("debug") in d.pruned


def test_the_required_override_wins_by_argument_and_by_environment(pruner):
    d = warm(pruner, "s", steps_n(4), required={"get_item": ["debug"]}).decisions[-1]
    assert h("debug") not in d.pruned and h("meta") in d.pruned
    p2 = fp.FieldPruner(counters=fp.layers.Counters())
    d2 = warm(p2, "s", steps_n(4), env={fp.REQUIRED_ENV: "get_item:meta"}).decisions[-1]
    assert h("meta") not in d2.pruned and h("meta", "etag") not in d2.pruned and h("debug") in d2.pruned


def test_a_tracker_is_per_tool_and_per_session(pruner):
    warm(pruner, "s1", steps_n(4))
    fresh = [({"id": 99, "title": "other-99", "debug": "x" * 20}, None)]       # not a memo hit of anything above
    other_tool = pruner.observe(mk_body(fresh, tool="get_other"), session="s1", mode="shadow").decisions[-1]
    other_session = pruner.observe(mk_body(steps_n(1)), session="s2", mode="shadow").decisions[-1]
    assert other_tool.pruned == frozenset() and other_session.pruned == frozenset()


# ------------------------------------- one decision, taken once, never moved (prefix stability)

DEBUG = "zzzzzz-" + "x" * 40


def test_a_decision_is_taken_once_and_a_resend_returns_the_same_object(pruner):
    steps = steps_n(4)
    d = warm(pruner, "s", steps).decisions[-1]
    again = pruner.observe(mk_body(steps), session="s", mode="shadow")          # a client retry
    assert again.decisions == [] and again.memo_hits >= 1
    assert pruner.lookup("s", "t3", d.digest) is d
    n = pruner.counters.snapshot()["decisions"]
    pruner.observe(mk_body(steps), session="s", mode="shadow")
    assert pruner.counters.snapshot()["decisions"] == n


def test_later_learning_never_changes_an_earlier_decision(pruner):
    steps = steps_n(4)
    d = warm(pruner, "s", steps).decisions[-1]
    before = (d.pruned, d.pruned_bytes, d.reser_bytes)
    steps[3] = (obj_n(3), "debug was " + DEBUG)                                  # the model now quotes it
    warm(pruner, "s", steps + [(obj_n(4), None)])
    assert pruner.lookup("s", "t3", d.digest) is d and (d.pruned, d.pruned_bytes, d.reser_bytes) == before


def test_a_result_first_seen_in_history_is_never_decided(pruner):
    body = mk_body(steps_n(2))
    body["messages"] += [{"role": "assistant", "content": [{"type": "text", "text": "done"}]},
                         {"role": "user", "content": "thanks"}]
    assert pruner.observe(body, session="s", mode="shadow").decisions == []
    assert "decisions" not in pruner.counters.snapshot()


def test_the_same_id_with_different_content_is_a_new_decision(pruner):
    a = pruner.observe(mk_body([({"id": 1, "title": "alpha-one"}, None)]), session="s", mode="shadow").decisions
    b = pruner.observe(mk_body([({"id": 2, "title": "alpha-two"}, None)]), session="s", mode="shadow").decisions
    assert len(a) == 1 and len(b) == 1 and a[0].digest != b[0].digest


def test_the_body_is_never_modified(pruner):
    steps = steps_n(5)
    for k in range(1, 6):
        body = mk_body(steps[:k])
        before = copy.deepcopy(body)
        pruner.observe(body, session="s", mode="shadow")
        assert body == before


# ------------------------------------------------- late references: the loss the proxy cannot see


def test_a_pruned_path_the_model_later_references_is_counted_once_as_a_late_reference(pruner):
    steps = steps_n(4)
    d = warm(pruner, "s", steps).decisions[-1]
    assert h("debug") in d.pruned
    steps[3] = (obj_n(3), "debug was " + DEBUG)
    rep = warm(pruner, "s", steps + [(obj_n(4), None)])
    snap = pruner.counters.snapshot()
    assert snap["late_ref.decisions"] == 1 and snap["late_ref.paths"] == 1 and rep.late_ref_paths == 1
    assert snap["late_ref.bytes"] == d.pruned_nbytes[h("debug")]
    warm(pruner, "s", steps + [(obj_n(4), "again"), (obj_n(5), None)])
    assert pruner.counters.snapshot()["late_ref.paths"] == 1                     # a resend is not a new loss


def test_the_same_call_made_again_after_a_would_prune_decision_is_counted_as_a_reissue(pruner):
    steps = steps_n(4)
    warm(pruner, "s", steps)                                          # t3 is decided: debug and meta would go
    body = mk_body(steps + [(obj_n(4), None)])
    body["messages"][-2]["content"][-1]["input"] = {"q": 3}           # the turn after t3 calls get_item({"q": 3}) again
    pruner.observe(body, session="s", mode="shadow")
    snap = pruner.counters.snapshot()
    assert snap["reissue.total"] == 1 and snap["reissue.after_prune"] == 1
    pruner.observe(body, session="s", mode="shadow")                  # a resend does not count it twice
    assert pruner.counters.snapshot()["reissue.after_prune"] == 1


def test_distinct_calls_are_never_counted_as_reissues(pruner):
    warm(pruner, "s", steps_n(7))
    assert "reissue.total" not in pruner.counters.snapshot()


def test_a_shorter_request_of_the_same_session_does_not_end_the_tracking_of_a_result(pruner):
    steps = steps_n(4)
    warm(pruner, "s", steps)
    pruner.observe(mk_body(steps[:1]), session="s", mode="shadow")    # a sub-agent of the session, shorter history
    assert pruner.counters.snapshot()["obs.result_absent"] >= 1
    steps[3] = (obj_n(3), "debug was " + DEBUG)
    pruner.observe(mk_body(steps + [(obj_n(4), None)]), session="s", mode="shadow")
    assert pruner.counters.snapshot()["late_ref.paths"] == 1          # t3 was still being tracked


def test_no_late_reference_is_counted_when_nothing_pruned_is_referenced(pruner):
    warm(pruner, "s", steps_n(7))
    snap = pruner.counters.snapshot()
    assert snap["decisions.would_prune"] >= 1 and "late_ref.paths" not in snap


def test_references_in_a_tool_use_input_and_in_thinking_text_count(pruner):
    for reply in ([{"type": "tool_use", "id": "u1", "name": "o", "input": {"ref": DEBUG}}],
                  [{"type": "thinking", "thinking": "the value was " + DEBUG}]):
        p = fp.FieldPruner(counters=fp.layers.Counters())
        steps = steps_n(4)
        steps[0] = (obj_n(0), reply)
        assert h("debug") not in warm(p, "s", steps).decisions[-1].pruned        # referenced in the window


def test_a_thinking_block_sent_back_empty_is_counted_as_a_blind_spot(pruner):
    steps = steps_n(3)
    steps[0] = (obj_n(0), [{"type": "thinking", "thinking": ""}, {"type": "text", "text": "ok"}])
    warm(pruner, "s", steps)
    assert pruner.counters.snapshot()["obs.thinking_empty"] == 1


# --------------------------------------------------------------------- what is refused


def _last_block(body):
    return body["messages"][-1]["content"][0]


@pytest.mark.parametrize("mutate", [
    lambda b: b.update(is_error=True),
    lambda b: b.update(status="pending"),
    lambda b: b.update(toolset_name="browser"),
    lambda b: b.update(content=[{"type": "image", "source": {}}]),
    lambda b: b.update(content=json.dumps([{"a": 1}])),
    lambda b: b.update(content="plain text, not json"),
])
def test_results_that_are_not_plain_successful_json_objects_are_left_alone(pruner, mutate):
    warm(pruner, "s", steps_n(3))
    body = mk_body(steps_n(4))
    mutate(_last_block(body))
    assert pruner.observe(body, session="s", mode="shadow").decisions == []
    assert any(k.startswith("skip.") for k in pruner.counters.snapshot())


def test_a_result_whose_tool_name_is_unknown_is_left_alone(pruner):
    body = mk_body(steps_n(1))
    body["messages"][1]["content"] = [{"type": "text", "text": "no tool_use here"}]
    assert pruner.observe(body, session="s", mode="shadow").decisions == []
    assert pruner.counters.snapshot()["skip.no_tool_name"] == 1


def test_an_empty_session_a_foreign_shape_and_off_do_nothing_and_keep_nothing(pruner):
    assert pruner.observe(mk_body(steps_n(1)), session="", mode="shadow").skipped == "no_session"
    assert pruner.observe({"input": "x"}, session="s", mode="shadow").skipped == "shape"
    assert pruner.observe(mk_body(steps_n(1)), session="s", mode="off").mode == "off"
    assert pruner.observe(mk_body(steps_n(1)), session="s", env={}).mode == "off"        # default is off
    assert pruner.memo_size() == 0 and not pruner._sessions


def test_on_is_clamped_to_shadow_and_counted(pruner):
    body = mk_body(steps_n(1))
    before = copy.deepcopy(body)
    rep = pruner.observe(body, session="s", mode="on")
    assert rep.mode == "shadow" and body == before and pruner.counters.snapshot()["on_clamped"] == 1


# ---------------------------------------------------------------------- kill switches


@pytest.mark.parametrize("registered", [False, True])
def test_the_env_switch_the_disable_all_switch_and_the_header_decide_the_mode(monkeypatch, registered):
    if registered:
        monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + (fp.LAYER,))
    on = {"CHEAPER_LAYER_FIELD_PRUNE": "shadow"}
    assert fp.mode_for(None, {}) == "off" and fp.mode_for(None, on) == "shadow"
    assert fp.mode_for(None, {"CHEAPER_LAYER_FIELD_PRUNE": "on"}) == "on"
    assert fp.mode_for(None, {"CHEAPER_LAYER_FIELD_PRUNE": "bogus"}) == "off"
    assert fp.mode_for(None, {**on, "CHEAPER_LAYERS_DISABLE": "1"}) == "off"
    assert fp.mode_for({"x-cheaper-layers-off": "field_prune"}, on) == "off"
    assert fp.mode_for({"X-Cheaper-Layers-Off": "all"}, on) == "off"
    assert fp.mode_for({"x-cheaper-layers-off": "hoist,delta"}, on) == "shadow"


def test_a_kill_header_on_a_request_keeps_that_request_out_of_the_state(pruner):
    on = {"CHEAPER_LAYER_FIELD_PRUNE": "shadow"}
    rep = pruner.observe(mk_body(steps_n(1)), session="s", headers={"x-cheaper-layers-off": "all"}, env=on)
    assert rep.mode == "off" and pruner.memo_size() == 0
    assert pruner.observe(mk_body(steps_n(1)), session="s", env=on).mode == "shadow"


# ------------------------------------------------------------------------ bounded memory


def test_sessions_decisions_and_tools_are_bounded_and_evictions_are_counted():
    p = fp.FieldPruner(max_sessions=2, max_decisions=3, counters=fp.layers.Counters())
    for s in "abc":
        p.observe(mk_body([({"id": 1, "title": "alpha-one"}, None)]), session=s, mode="shadow")
    assert len(p._sessions) == 2 and p.counters.snapshot()["session.evicted"] == 1
    p2 = fp.FieldPruner(max_decisions=3, counters=fp.layers.Counters())
    for i in range(6):
        p2.observe(mk_body([({"id": i, "title": f"alpha-{i}"}, None)]), session="s", mode="shadow")
    assert p2.memo_size() == 3 and p2.counters.snapshot()["memo.evicted"] == 3
    p3 = fp.FieldPruner(counters=fp.layers.Counters())
    for i in range(fp.MAX_TOOLS + 8):
        p3.observe(mk_body([({"id": i, "title": f"alpha-{i}"}, None)], tool=f"tool{i}"), session="s", mode="shadow")
    assert p3.counters.snapshot()["decisions"] == fp.MAX_TOOLS + 8       # every tool was a new decision
    assert len(p3._session("s")) == fp.MAX_TOOLS


# -------------------------------------------------------------------- never raises


class _Boom:
    def record(self, ev):
        raise RuntimeError("sink down")


@pytest.mark.parametrize("body", [
    None, 5, "x", [], {}, {"model": MODEL}, {"model": MODEL, "messages": "no"},
    {"model": MODEL, "messages": [None, 3, "s", {"role": "user", "content": None},
                                  {"role": "user", "content": [None, 5, {"type": "tool_result"}]},
                                  {"role": "assistant", "content": [{"type": "tool_use"}]},
                                  {"role": "user", "content": [{"type": "tool_result", "tool_use_id": 7}]}]},
])
def test_a_malformed_body_never_raises(pruner, body):
    assert isinstance(pruner.observe(body, session="s", mode="shadow"), fp.Report)


def test_a_failing_sink_and_a_non_string_session_never_break_the_call(pruner):
    rep = pruner.observe(mk_body(steps_n(1)), session="s", mode="shadow", sink=_Boom())
    assert len(rep.decisions) == 1
    assert isinstance(pruner.observe(mk_body(steps_n(1)), session=None, mode="shadow"), fp.Report)


# -------------------------------------------------------- no text kept, events, latency


def test_no_field_name_or_value_is_kept_in_state_counters_or_events(pruner):
    sink = lk.MemorySink()
    steps = [({"canary_key_qq": f"canary_value_{i}_abcdef", "title": f"t{i}"}, f"item {i} title") for i in range(6)]
    for k in range(1, 7):
        pruner.observe(mk_body(steps[:k]), session="s", mode="shadow", sink=sink)
    blob = repr(pruner._sessions) + repr(pruner._memo) + json.dumps(pruner.summary(), default=str) \
        + json.dumps([e.to_dict() for e in sink.events], default=str)
    assert sink.events and pruner.memo_size() == 6                       # the companion: it did run
    assert "canary" not in blob


def test_events_are_shadow_only_and_carry_an_estimate_only_with_its_basis(pruner):
    sink = lk.MemorySink()
    warm(pruner, "s", steps_n(5), sink=sink)
    evs = sink.by_layer(fp.LAYER)
    assert [e.action for e in evs] == ["learning"] * 3 + ["would_prune"] * 2
    assert all(e.mode == "shadow" and e.applied is False and e.session == "s" for e in evs)
    assert all(e.est_basis == fp.BASIS and e.est_tokens_avoided > 0 for e in evs if e.action == "would_prune")
    assert all(e.est_tokens_avoided is None and e.est_basis is None for e in evs if e.action == "learning")
    assert all(len(e.detail["tool_hash"]) == 12 and "tool" not in e.detail for e in evs)
    assert evs[-1].detail["pruned_bytes"] < evs[-1].detail["reser_bytes"]


def test_p95_overhead_on_a_20kb_result_is_far_under_the_200ms_budget(pruner):
    big = {f"repo_{i}": {"url": f"https://example.test/{i}", "id": i,
                         "owner": {"login": "o" * 8, "avatar_url": "https://example.test/a/" + str(i)}}
           for i in range(150)}
    assert len(json.dumps(big)) > 15_000
    warm(pruner, "s", [(dict(big, number=i), f"number {i}") for i in range(14)])
    p95 = pruner.p95_ms()
    assert pruner.counters.snapshot()["decisions.would_prune"] >= 1
    assert p95 is not None and p95 < lk.LATENCY_BUDGET_MS
