"""The per-call packed layer record (codec v1). Known answers are derived by hand from the grammar in
attribution_codec.py, never produced by running the encoder and pasting its output."""
import ast
import collections
import glob
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import attribution_codec as codec  # noqa: E402

APP = os.path.join(os.path.dirname(__file__), "..", "app")


def ev(a, applied=False, est=None, ov=None):
    return {"action": a, "applied": applied, "est": est, "ov": ov}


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
    assert entries[3][4] is None, "no +est means an observation that claims nothing"
    assert codec.decode(text, 5)[1] is True, "fewer entries than the true count means the row is truncated"
    assert codec.decode("", 0) == ([], False)


def test_a_zero_estimate_means_would_apply_without_a_number_and_survives_the_round_trip():
    text, _ = codec.encode([("x", "s", "O", None, 0, None, None), ("y", "s", "O", None, None, None, None)])
    assert text == "x=sO+0;y=sO"
    entries, _ = codec.decode(text, 2)
    assert entries[0][4] == 0 and entries[1][4] is None


def test_collapse_precedence_applied_beats_error_beats_observed_beats_nothing_beats_stood_down():
    assert codec.collapse([ev("skip:none"), ev("apply", True, 455, 0.4)]) == ("A", None, 455, 0.4)
    assert codec.collapse([ev("skip:has_tools"), ev("skip:error")])[0] == "E"
    assert codec.collapse([ev("skip:error"), ev("shadow", False, 90)])[0] == "E"
    assert codec.collapse([ev("shadow", False, 90), ev("skip:none")]) == ("O", None, 90, None)
    assert codec.collapse([ev("skip:none"), ev("skip:has_tools")])[0] == "N"
    assert codec.collapse([ev("skip:has_tools")]) == ("S", "has_tools", None, None)
    assert codec.collapse([]) == ("M", None, None, None), "on but emitted nothing is SILENT, not quiet"


def test_the_blocker_an_observer_is_an_observer_and_never_nothing_to_change():
    """midstream_cap really emits `watch`, then `observe:<status>`, then `recorded`. Coded N (as the first design
    did) it became silent_inert and a confirmed sunset candidate; it must be O."""
    out = codec.collapse([ev("watch"), ev("observe:ok"), ev("recorded")])
    assert out[0] == "O" and out[1] is None
    for a in ("slice", "quote_scan", "miss", "hit", "advise", "would_prune", "recommend:downshift", "observe:whatever"):
        assert codec.collapse([ev(a)])[0] == "O", a
    assert codec.collapse([ev("record_error")])[0] == "E", "a real fault is an error, not nothing to change"
    assert codec.collapse([ev("skip:error:ValueError")]) == ("E", "error", None, None)


def test_a_shadow_type_action_without_an_estimate_still_counts_as_would_apply():
    for a in ("shadow", "would_prune", "would_throttle", "shadow_hit", "recorded_shadow"):
        assert codec.collapse([ev(a)]) == ("O", None, 0, None), a
    assert codec.collapse([ev("observe")]) == ("O", None, None, None), "a plain observation claims nothing"


def test_an_unmapped_action_blocks_like_silence_and_is_counted():
    seen = []
    out = codec.collapse([ev("weird_new_thing", est=7)], seen.append)
    assert out == ("M", "unmapped_action", None, None), "never N, and its estimate is not trusted"
    assert seen == ["weird_new_thing"]
    assert codec.collapse([ev("skip:none"), ev("weird_new_thing")], seen.append)[:2] == ("M", "unmapped_action"), \
        "an unknown event cannot hide behind a known nothing-to-change"
    assert codec.collapse([ev("watch"), ev("weird_new_thing")])[0] == "O", "a real observation outranks it"
    assert codec.is_mapped("watch") and codec.is_mapped("skip:anything") and not codec.is_mapped("weird_new_thing")


def test_stand_down_actions_that_are_not_skip_prefixed_are_stand_downs():
    assert codec.collapse([ev("usage_unreported")]) == ("S", "usage_unreported", None, None)
    assert codec.collapse([ev("disable")]) == ("S", "self_disabled", None, None)
    assert codec.collapse([ev("noop")])[0] == "N" and codec.collapse([ev("no_prune")])[0] == "N"


def test_estimates_and_overhead_sum_and_negatives_are_ignored():
    out = codec.collapse([{"action": "apply", "applied": True, "est": 100, "ov": 0.25},
                          {"action": "observe", "est": 50, "ov": 0.5}, {"action": "observe", "est": -9999}])
    assert out[0] == "A" and out[2] == 150 and out[3] == 0.8   # 0.25 + 0.5 = 0.75, one decimal


def test_hostile_text_can_only_become_a_closed_token():
    out = codec.collapse([ev("skip:" + "Has Tools!;=$" + "x" * 5000)])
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


# ---- the vocabulary is read from the code, so a new layer's new action string fails here, not silently in production --
def _resolve(node, assigns, depth=0):
    """-> ({literal or 'prefix*'}, unresolved?) for an `action` argument, through same-module assignments."""
    if node is None or depth > 4:
        return set(), True
    if isinstance(node, ast.Constant):
        return ({node.value} if isinstance(node.value, str) else set()), False
    if isinstance(node, ast.JoinedStr):
        pre = ""
        for v in node.values:
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                pre += v.value
            else:
                return {pre + "*"}, False
        return {pre}, False
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left, unres = _resolve(node.left, assigns, depth + 1)
        return {x if x.endswith("*") else x + "*" for x in left}, unres
    if isinstance(node, ast.IfExp):
        a, ua = _resolve(node.body, assigns, depth + 1)
        b, ub = _resolve(node.orelse, assigns, depth + 1)
        return a | b, ua or ub
    if isinstance(node, ast.Name):
        found, unres = set(), not assigns.get(node.id)
        for g in assigns.get(node.id, ()):
            s, u = _resolve(g, assigns, depth + 1)
            found |= s
            unres = unres or u
        return found, unres
    return set(), True


def emitted_actions():
    lits, unresolved = collections.defaultdict(set), set()
    for path in sorted(glob.glob(os.path.join(APP, "*.py"))):
        tree = ast.parse(open(path, encoding="utf-8").read())
        mod = os.path.basename(path)[:-3]
        assigns = collections.defaultdict(list)
        for n in ast.walk(tree):
            if isinstance(n, ast.Assign):
                for t in n.targets:
                    if isinstance(t, ast.Name):
                        assigns[t.id].append(n.value)
        for n in ast.walk(tree):
            if not isinstance(n, ast.Call):
                continue
            f = n.func
            if (f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")) != "LayerEvent":
                continue
            arg = next((kw.value for kw in n.keywords if kw.arg == "action"), None)
            if arg is None and len(n.args) >= 3:
                arg = n.args[2]
            s, u = _resolve(arg, assigns)
            for x in s:
                lits[x].add(mod)
            if u:
                unresolved.add(mod)
    return lits, unresolved


# Modules whose `action` reaches LayerEvent through a function parameter or an attribute: not statically readable.
# Their runtime values fail SAFE (an unmapped action is outcome M, which blocks a verdict). A NEW module appearing
# here fails the test so someone reads it and adds its vocabulary.
UNRESOLVABLE = {"cascade", "cluster_reuse", "decompose", "depth_limit", "early_exit", "effort_downgrade",
                "model_switch", "pre_inject", "prefetch", "prefetch_elide", "tool_result_cache"}


def test_every_emitted_action_is_mapped():
    lits, unresolved = emitted_actions()
    assert len(lits) >= 30, "the scan must find the vocabulary, or this test proves nothing: %r" % sorted(lits)
    bad = sorted(x for x in lits if not codec.is_mapped(x[:-1] + "zz" if x.endswith("*") else x))
    assert not bad, "actions emitted by %s are not in the codec vocabulary: %s" % (
        sorted({m for x in bad for m in lits[x]}), bad)
    assert unresolved <= UNRESOLVABLE, "a new module builds its action dynamically: %s" % sorted(unresolved - UNRESOLVABLE)


def test_the_scan_can_fail():
    """Red control: the scanner reports an action nobody mapped when one is planted."""
    tree = ast.parse("def f():\n    return LayerEvent('x', 'on', 'brand_new_verb', False)\n")
    call = next(n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "LayerEvent")
    s, u = _resolve(call.args[2], {})
    assert s == {"brand_new_verb"} and not u and not codec.is_mapped("brand_new_verb")
