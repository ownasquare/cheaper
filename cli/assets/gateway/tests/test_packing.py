"""packing: provider-specific prompt packing (layer 3, phase two).

What these tests pin, in order: the proof table that decides which dimensions a template may touch,
the kill switch, that every template changes cache metadata and nothing else (deep equality with all
`cache_control` keys removed, key order included), the TTL retag rules, the cache status, the
selector (fallback on thin metrics, follows the window, estimates never change a request, bounded
exploration), the counterfactual simulator, the decision log, and the 200 ms latency budget.
"""

import copy
import json

import pytest

import cache_prefix as cp
import layer_kit as lk
import packing as pk
from layer_fixtures import blk, system_blocks, tool, turns

CC = {"type": "ephemeral"}
ON = {"CHEAPER_LAYER_PACKING": "on"}
SHADOW = {"CHEAPER_LAYER_PACKING": "shadow"}
OPUS = "claude-opus-5"


def strip_cc(obj):
    """An INDEPENDENT stripper (generic, any depth): the neutrality tests must not share the
    structural walker that the transform uses, or they would agree with its mistakes."""
    if isinstance(obj, dict):
        return {k: strip_cc(v) for k, v in obj.items() if k != "cache_control"}
    if isinstance(obj, list):
        return [strip_cc(v) for v in obj]
    return obj


def marked(text, cc=CC):
    return {"type": "text", "text": text, "cache_control": dict(cc)}


def corpus():
    """Bodies that cover every place a client puts a breakpoint, plus shapes that must be left alone."""
    out = {}
    out["plain"] = turns(2, model=OPUS, system=system_blocks(300), tools=[tool()])
    b = turns(2, model=OPUS, system=[marked("sys " * 50)], tools=[{**tool(), "cache_control": dict(CC)}])
    b["messages"][-1]["content"] = [marked("last user turn")]
    out["system_tools_last"] = b
    b = turns(1, model=OPUS)
    b["cache_control"] = dict(CC)
    out["top_level"] = b
    b = turns(1, model=OPUS)
    b["messages"][-1]["content"] = [{"type": "tool_result", "tool_use_id": "t1",
                                     "content": [marked("nested result")]}]
    out["nested_tool_result"] = b
    b = turns(1, model=OPUS, system=[marked("sys", {"type": "ephemeral", "ttl": "1h"})])
    b["messages"][-1]["content"] = [marked("u")]
    out["mixed_1h_then_5m"] = b
    b = turns(1, model=OPUS)
    b["messages"][-1]["content"] = [marked("u", {"type": "ephemeral", "ttl": "1h"})]
    out["already_1h"] = b
    b = turns(1, model=OPUS)
    b["messages"].insert(1, {"role": "assistant", "content": [
        {"type": "thinking", "thinking": "hmm", "signature": "sig"},
        {"type": "tool_use", "id": "t1", "name": "x",
         "input": {"cache_control": {"type": "ephemeral"}, "z": 1, "a": 2}}]})
    b["messages"][-1]["content"] = [marked("u")]
    out["thinking_and_user_data_named_cache_control"] = b
    b = turns(1, model=OPUS)
    b["messages"][0]["content"] = "a plain string turn"
    b["messages"][-1]["content"] = [marked("u")]
    out["str_content"] = b
    # Three distinctly named tools, the last one marked: a reversed or shuffled `tools` list is visible here and
    # nowhere else, since every other body carries zero or one tool.
    b = turns(1, model=OPUS, system=[marked("sys")],
              tools=[tool("alpha"), tool("bravo"), {**tool("charlie"), "cache_control": dict(CC)}])
    b["messages"][-1]["content"] = [marked("u")]
    out["three_tools_last_marked"] = b
    return out


# ------------------------------------------------------------------------------ the proof table


def test_every_family_has_a_proof_row_and_templates():
    fams = {d.family for d in pk.DIMS}
    assert set(pk.TEMPLATES) == set(pk._KNOWN)
    assert fams == set(pk._KNOWN)
    for f, ts in pk.TEMPLATES.items():
        assert ts[0].id == pk.FALLBACK and ts[0].dims == (), f
        assert len({t.id for t in ts}) == len(ts)


def test_a_template_only_touches_dimensions_proven_free_or_conditional():
    for f, ts in pk.TEMPLATES.items():
        for t in ts:
            for d in t.dims:
                assert pk.dim_state(f, d) in (pk.FREE, pk.CONDITIONAL), (f, t.id, d)
            assert pk.template_is_verified(t)


def test_order_and_whitespace_are_not_free_and_no_template_touches_them():
    for f in ("anthropic",):
        for d in ("segment_order", "tool_order", "history_order", "whitespace"):
            assert pk.dim_state(f, d) == pk.NOT_FREE
    touched = {d for ts in pk.TEMPLATES.values() for t in ts for d in t.dims}
    assert touched == {"ttl"}


def test_only_anthropic_has_a_challenger_and_the_unread_families_are_identity_only():
    for f, ts in pk.TEMPLATES.items():
        if f != "anthropic":
            assert [t.id for t in ts] == [pk.FALLBACK], f
    for f in ("xai", "deepseek", "qwen", "moonshot", "meta", "mistral", "microsoft"):
        assert pk.dim_state(f, "all") == pk.UNVERIFIED
    assert pk.dim_state("openai", "prompt_cache_key") == pk.UNVERIFIED
    assert pk.dim_state("google", "explicit_cached_content") == pk.NOT_FREE


def test_a_template_over_an_unproven_dimension_is_refused():
    bad = pk.Template("order_tools", "anthropic", ("tool_order",), "", "reorder")
    assert not pk.template_is_verified(bad)
    body = corpus()["plain"]
    out, info = pk.apply_template(body, bad)
    assert out is body and info["reason"] == "unverified_dimension"


# ------------------------------------------------------------------------------ the kill switch


@pytest.mark.parametrize("env,expect", [
    ({}, "off"), ({"CHEAPER_LAYER_PACKING": "on"}, "on"), ({"CHEAPER_LAYER_PACKING": "shadow"}, "shadow"),
    ({"CHEAPER_LAYER_PACKING": "ON "}, "on"), ({"CHEAPER_LAYER_PACKING": "yes"}, "off"),
    ({"CHEAPER_LAYER_PACKING": "on", "CHEAPER_LAYERS_DISABLE": "1"}, "off"),
])
def test_mode_is_fail_closed(env, expect):
    assert pk.mode(env=env) == expect


def test_a_per_request_header_kills_it_and_wins_over_the_env():
    for hdr in ("packing", "all", "hoist, packing", "ALL"):
        assert pk.mode({"x-cheaper-layers-off": hdr}, ON) == "off"
    assert pk.mode({"x-cheaper-layers-off": "hoist"}, ON) == "on"


def test_mode_matches_layer_kit_once_the_name_is_registered(monkeypatch):
    envs = [{}, ON, SHADOW, {"CHEAPER_LAYER_PACKING": "bogus"},
            {"CHEAPER_LAYER_PACKING": "on", "CHEAPER_LAYERS_DISABLE": "true"}]
    heads = [None, {"x-cheaper-layers-off": "packing"}, {"x-cheaper-layers-off": "all"},
             {"x-cheaper-layers-off": "delta"}]
    local = [pk.mode(h, e) for e in envs for h in heads]
    monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + ("packing",))
    registered = [lk.layer_mode("packing", h, e) for e in envs for h in heads]
    assert local == registered


def test_off_returns_the_callers_own_body_and_records_nothing():
    sink = lk.MemorySink()
    body = corpus()["system_tools_last"]
    out, ctx = pk.PackingLayer().pre_forward(body, session="s", sink=sink, env={}, now=1.0)
    assert out is body and ctx is None and sink.events == []


# ------------------------------------------------------------------------------ neutrality


@pytest.mark.parametrize("name", sorted(corpus()))
@pytest.mark.parametrize("tid", ["ttl_1h", "ttl_1h_slow"])
def test_every_template_changes_cache_metadata_and_nothing_else(name, tid):
    body = corpus()[name]
    before = copy.deepcopy(body)
    t = pk.template_by_id("anthropic", tid)
    out, info = pk.apply_template(body, t, gap_s=1000.0)
    assert body == before, "the input must not be mutated"
    # Exact, order-sensitive equality of everything that is not cache_control.
    assert json.dumps(strip_cc(out)) == json.dumps(strip_cc(before))
    # Same number of breakpoints: none added, none removed.
    assert cp.count_breakpoints(out) == cp.count_breakpoints(before)
    if info["reason"] == "ok":
        assert out is not body
    else:
        assert out is body, info


def test_a_cache_control_key_inside_user_data_is_never_touched():
    body = corpus()["thinking_and_user_data_named_cache_control"]
    out, info = pk.apply_template(body, pk.template_by_id("anthropic", "ttl_1h"))
    assert info["reason"] == "ok"
    tu = out["messages"][1]["content"][1]
    assert tu["input"] == {"cache_control": {"type": "ephemeral"}, "z": 1, "a": 2}
    assert list(tu["input"]) == ["cache_control", "z", "a"]


def test_every_breakpoint_ends_up_with_one_ttl_and_the_walker_agrees_with_the_landed_counter():
    for name, body in corpus().items():
        out, info = pk.retag_ttl(body, "1h")
        assert info["markers"] == cp.count_breakpoints(body), name
        if out is None:
            continue
        ttls = []

        def walk(o):
            if isinstance(o, dict):
                if "cache_control" in o and isinstance(o["cache_control"], dict):
                    ttls.append(o["cache_control"].get("ttl"))
                for k, v in o.items():
                    if k != "input":
                        walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(out)
        assert ttls and set(ttls) == {"1h"}, (name, ttls)
        assert len(ttls) == info["markers"]


def test_top_level_and_last_block_get_the_same_ttl_so_the_provider_cannot_answer_400():
    body = turns(1, model=OPUS)
    body["cache_control"] = dict(CC)
    body["messages"][-1]["content"] = [marked("u")]
    out, info = pk.retag_ttl(body, "1h")
    assert out["cache_control"]["ttl"] == "1h"
    assert out["messages"][-1]["content"][0]["cache_control"]["ttl"] == "1h"
    assert info["markers"] == 2 and info["retagged"] == 2


def test_a_marker_nested_in_a_tool_result_is_retagged():
    body = turns(1, model=OPUS)
    body["messages"][-1]["content"] = [{"type": "tool_result", "tool_use_id": "t", "content": [
        {"type": "text", "text": "x", "cache_control": dict(CC)}]}]
    out, info = pk.retag_ttl(body, "1h")
    assert info["retagged"] == 1
    assert out["messages"][-1]["content"][0]["content"][0]["cache_control"] == {
        "type": "ephemeral", "ttl": "1h"}


def test_only_the_path_to_a_changed_block_is_copied():
    body = corpus()["system_tools_last"]
    out, _ = pk.retag_ttl(body, "1h")
    assert out["tools"] is not body["tools"] and out["messages"] is not body["messages"]
    assert out["messages"][0] is body["messages"][0]            # an unmarked turn is shared
    assert out["max_tokens"] == body["max_tokens"]


@pytest.mark.parametrize("tid", ["ttl_1h", "ttl_1h_slow"])
def test_the_order_of_the_tools_is_never_changed(tid):
    """Tools lead the cached prefix (docs/infra-savings/2026-12-21-layer-packing.md, section 3): a different
    order is a different prefix and a different prompt, so the client's own order must come back, marker included."""
    body = corpus()["three_tools_last_marked"]
    names = [t["name"] for t in body["tools"]]
    out, info = pk.apply_template(body, pk.template_by_id("anthropic", tid), gap_s=1000.0)
    assert info["reason"] == "ok" and names == ["alpha", "bravo", "charlie"]
    assert [t["name"] for t in out["tools"]] == names
    assert out["tools"][-1]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert not any("cache_control" in t for t in out["tools"][:-1])


@pytest.mark.parametrize("name,reason", [
    ("plain", "no_breakpoints"), ("already_1h", "already_1h")])
def test_nothing_to_do_returns_the_same_object(name, reason):
    body = corpus()[name]
    out, info = pk.apply_template(body, pk.template_by_id("anthropic", "ttl_1h"))
    assert out is body and info["reason"] == reason


@pytest.mark.parametrize("cc", [{"type": "persistent"}, {"type": "ephemeral", "scope": "x"},
                                {"type": "ephemeral", "ttl": "2h"}, "ephemeral", None])
def test_an_unknown_cache_control_shape_is_left_alone(cc):
    body = turns(1, model=OPUS)
    body["messages"][-1]["content"] = [{"type": "text", "text": "u", "cache_control": cc}]
    out, info = pk.apply_template(body, pk.template_by_id("anthropic", "ttl_1h"))
    assert out is body and info["reason"] == "unknown_cache_control"


def test_a_chat_completions_body_and_garbage_are_left_alone():
    t = pk.template_by_id("anthropic", "ttl_1h")
    oai = {"model": "gpt-6-astra", "messages": [{"role": "user", "content": "x"}]}
    out, info = pk.apply_template(oai, t)             # right shape, wrong family
    assert out is oai and info["reason"] == "family_mismatch"
    for body in (None, [], "x", {"model": 5}, {"messages": "no"}):
        out, info = pk.apply_template(body, t)
        assert out is body and info["reason"] == "shape"


def test_a_model_without_a_published_1h_rate_is_not_retagged():
    body = turns(1, model="claude-not-in-the-catalog-9")
    body["messages"][-1]["content"] = [marked("u")]
    out, info = pk.apply_template(body, pk.template_by_id("anthropic", "ttl_1h"))
    assert out is body and info["reason"] == "no_1h_rate"


def test_the_slow_gap_gate():
    body = corpus()["system_tools_last"]
    t = pk.template_by_id("anthropic", "ttl_1h_slow")
    assert pk.apply_template(body, t, gap_s=None)[1]["gate"] == "no_gap"
    assert pk.apply_template(body, t, gap_s=pk.SLOW_GAP_S - 1)[1]["gate"] == "fast"
    out, info = pk.apply_template(body, t, gap_s=pk.SLOW_GAP_S)
    assert info["reason"] == "ok" and info["gate"] == "open" and out is not body


# ------------------------------------------------------------------------------ cache status


@pytest.mark.parametrize("u,expect", [
    ({"cache_read": 100, "cache_create_5m": 0, "cache_create_1h": 0}, "hit"),
    ({"cache_read": 100, "cache_create_5m": 5, "cache_create_1h": 0}, "partial"),
    ({"cache_read": 100, "cache_create_5m": 0, "cache_create_1h": 5}, "partial"),
    ({"cache_read": 0, "cache_create_5m": 0, "cache_create_1h": 7}, "write"),
    ({"cache_read": 0, "cache_create_5m": 0, "cache_create_1h": 0}, "none"),
    ({"cache_read": None, "cache_create_5m": 0, "cache_create_1h": 0}, "unknown"),
    ({"cache_read": True, "cache_create_5m": 0, "cache_create_1h": 0}, "unknown"),
    ({}, "unknown"), (None, "unknown"), ("x", "unknown"),
])
def test_cache_status_comes_from_provider_counts_only(u, expect):
    assert pk.cache_status(u) == expect


# ------------------------------------------------------------------------------ window and selector

T0 = 1_000_000.0
POL = pk.Policy(min_calls=300, min_sessions=20)
NOW = T0 + 500.0


def fill(win, template, n=25, calls=20, *, inn=100, cr=900, w5=0, w1=0, basis="observed",
         family="anthropic", model=OPUS, t0=T0):
    """n sessions of `calls` calls each; `cr` varies a little per session so the variance is real."""
    for s in range(n):
        for c in range(calls):
            win.add(pk.Outcome(family, template, "%s-%s-%d" % (template, basis, s), t0 + c, model,
                               inn, cr + (s % 5) * 10, w5, w1, basis))


def better(win, template="ttl_1h", **kw):
    fill(win, template, inn=20, cr=980, **kw)


def worse(win, template="ttl_1h", **kw):
    fill(win, template, inn=100, cr=500, w1=400, **kw)


def test_thin_metrics_fall_back_for_every_kind_of_thin():
    for build in (lambda w: None,
                  lambda w: fill(w, pk.FALLBACK, n=5, calls=10),            # too few sessions
                  lambda w: fill(w, pk.FALLBACK),                           # control only: the real store
                  lambda w: (fill(w, pk.FALLBACK), better(w, n=25, calls=5))):   # too few calls
        w = pk.Window()
        build(w)
        s = pk.select(w, "anthropic", POL, NOW, "sess")
        assert (s.template, s.policy, s.reason) == (pk.FALLBACK, "fallback", "thin_metrics")


def test_selection_follows_the_window():
    w = pk.Window()
    fill(w, pk.FALLBACK)
    better(w, "ttl_1h")
    s = pk.select(w, "anthropic", POL, NOW, "sess")
    assert (s.template, s.policy, s.reason) == ("ttl_1h", "exploit", "observed_better")
    assert s.detail["verdict"]["diff"] > POL.margin
    worse(w, "ttl_1h_slow")
    assert pk.select(w, "anthropic", POL, NOW, "sess").template == "ttl_1h"       # the better one wins
    w2 = pk.Window()
    fill(w2, pk.FALLBACK)
    worse(w2, "ttl_1h")
    worse(w2, "ttl_1h_slow")
    s2 = pk.select(w2, "anthropic", POL, NOW, "sess")
    assert (s2.template, s2.reason) == (pk.FALLBACK, "challengers_worse")


def test_a_challenger_that_is_not_clearly_better_does_not_win():
    w = pk.Window()
    fill(w, pk.FALLBACK)
    fill(w, "ttl_1h", cr=905)            # within the margin of control
    fill(w, "ttl_1h_slow", cr=905)
    s = pk.select(w, "anthropic", POL, NOW, "sess")
    assert (s.template, s.reason) == (pk.FALLBACK, "no_better_template")


def _arm(mean, se, sessions=25, calls=500):
    return pk.ArmStats(calls, sessions, mean, se, 0.9, calls * 1000)


def test_a_difference_over_the_margin_that_the_noise_could_explain_is_neither_better_nor_worse():
    # The verdict rests on the LOWER bound of the interval, not on the point estimate. diff = 0.02 clears the 0.01
    # margin, but with se 0.03 per arm the interval is wide enough that control could be as good as the challenger.
    ctrl, chal = _arm(0.30, 0.03), _arm(0.28, 0.03)
    r = pk.compare(ctrl, chal, POL)
    lo, hi = r["ci"]
    assert r["diff"] > POL.margin >= lo and hi > -POL.margin, r      # the fixture sits in the case under test
    assert r["kind"] == "no_difference"
    r2 = pk.compare(chal, ctrl, POL)                                  # the mirror: looks worse, is not shown worse
    assert r2["diff"] < -POL.margin <= r2["ci"][1] and r2["kind"] == "no_difference", r2
    # The same differences with a tight interval are decided, so the rule is not simply "never decide".
    assert pk.compare(_arm(0.30, 0.002), _arm(0.28, 0.002), POL)["kind"] == "better"
    assert pk.compare(_arm(0.28, 0.002), _arm(0.30, 0.002), POL)["kind"] == "worse"


def test_rows_older_than_the_window_are_ignored():
    w = pk.Window()
    fill(w, pk.FALLBACK)
    better(w)
    far = T0 + POL.window_s + 10_000
    assert pk.select(w, "anthropic", POL, far, "s").reason == "thin_metrics"


def test_an_estimate_can_never_change_a_request_but_can_be_reported():
    w = pk.Window()
    fill(w, pk.FALLBACK)                       # observed control, as the real store gives
    fill(w, pk.FALLBACK, basis="estimated")
    better(w, "ttl_1h", basis="estimated")
    s = pk.select(w, "anthropic", POL, NOW, "sess")
    assert s.template == pk.FALLBACK and s.reason == "thin_metrics"
    r = pk.recommend(w, "anthropic", POL, NOW)
    assert (r.template, r.basis, r.reason) == ("ttl_1h", "estimated", "estimated_better")
    layer = pk.PackingLayer(window=w, policy=POL)
    body = corpus()["system_tools_last"]
    out, ctx = layer.pre_forward(body, session="x", env=ON, now=NOW)
    assert out is body and ctx.template == pk.FALLBACK


def test_a_family_with_one_template_gets_the_fallback_whatever_the_window_holds():
    w = pk.Window()
    for fam in ("openai", "google", "xai", "unknown", None):
        fill(w, pk.FALLBACK, family=fam or "unknown")
        s = pk.select(w, fam, POL, NOW, "sess")
        assert (s.template, s.policy, s.reason) == (pk.FALLBACK, "fallback", "single_template")


def test_the_unit_is_the_session_not_the_call():
    w = pk.Window()
    for i in range(3000):
        w.add(pk.Outcome("anthropic", pk.FALLBACK, "one-huge-session", T0 + i, OPUS, 100, 900, 0, 0))
    a = w.arm("anthropic", pk.FALLBACK, NOW, POL.window_s)
    assert a.sessions == 1 and a.calls == 3000
    assert pk.compare(a, a, POL)["kind"] == "thin"


def test_the_window_is_bounded_and_unpriced_models_are_counted_not_averaged():
    w = pk.Window(max_sessions=50)
    for s in range(500):
        w.add(pk.Outcome("anthropic", pk.FALLBACK, "s%d" % s, T0, OPUS, 100, 900, 0, 0))
    assert w.arm("anthropic", pk.FALLBACK, NOW, POL.window_s).sessions == 50
    assert w.add(pk.Outcome("anthropic", pk.FALLBACK, "x", T0, "mystery-model-1", 1, 1, 0, 0)) is False
    assert w.unpriced == 1


# ------------------------------------------------------------------------------ exploration


def test_exploration_is_off_unless_the_owner_sets_it_and_never_above_the_cap():
    assert pk.Policy.from_env({}).explore_fraction == 0.0
    assert pk.Policy.from_env({"CHEAPER_PACKING_EXPLORE": "0.05"}).explore_fraction == 0.05
    assert pk.Policy.from_env({"CHEAPER_PACKING_EXPLORE": "0.9"}).explore_fraction == pk.MAX_EXPLORE
    for bad in ("nan", "-1", "x", "", "inf", "1.5"):
        assert pk.Policy.from_env({"CHEAPER_PACKING_EXPLORE": bad}).explore_fraction == 0.0, bad
    assert pk.Policy.from_env({"CHEAPER_PACKING_EXPLORE": "nan"}).explore_fraction == 0.0
    assert pk.Policy.from_env({"CHEAPER_PACKING_EXPLORE": "-1"}).explore_fraction == 0.0


def test_exploration_is_a_sticky_bounded_share_of_sessions():
    w = pk.Window()
    fill(w, pk.FALLBACK)                                    # control is ready, challengers are thin
    pol = pk.Policy(min_calls=300, min_sessions=20, explore_fraction=0.10)
    picks = [pk.select(w, "anthropic", pol, NOW, "sess-%d" % i) for i in range(4000)]
    share = sum(1 for p in picks if p.policy == "explore") / len(picks)
    assert 0.08 <= share <= 0.12, share
    assert {p.template for p in picks if p.policy == "explore"} <= {"ttl_1h", "ttl_1h_slow"}
    again = [pk.select(w, "anthropic", pol, NOW, "sess-%d" % i) for i in range(4000)]
    assert [p.template for p in picks] == [p.template for p in again]
    off = [pk.select(w, "anthropic", pk.Policy(min_calls=300, min_sessions=20), NOW, "s%d" % i)
           for i in range(500)]
    assert all(p.policy != "explore" for p in off)


def test_a_challenger_the_window_shows_to_be_worse_is_no_longer_explored():
    w = pk.Window()
    fill(w, pk.FALLBACK)
    worse(w, "ttl_1h")
    worse(w, "ttl_1h_slow")
    pol = pk.Policy(min_calls=300, min_sessions=20, explore_fraction=0.10)
    assert all(pk.select(w, "anthropic", pol, NOW, "s%d" % i).policy != "explore" for i in range(2000))


# ------------------------------------------------------------------------------ the simulator


def test_a_5m_entry_expires_a_1h_entry_survives_and_a_read_restarts_the_lifetime():
    s = pk.EntrySim()
    assert s.step(0, 1000, "5m") == (0, 1000)
    assert s.step(250, 1000, "5m") == (1000, 0)          # inside 5m
    assert s.step(520, 1000, "5m") == (1000, 0)          # 270 s after the read at 250: restarted
    assert s.step(900, 1000, "5m") == (0, 1000)          # 380 s after the last touch: gone
    h = pk.EntrySim()
    h.step(0, 1000, "1h")
    assert h.step(2500, 1000, "5m") == (1000, 0)         # alive at 1h, and the read restarts it
    assert h.step(2500 + 3500, 1000, "5m") == (1000, 0)
    assert h.step(2500 + 3500 + 3700, 1000, "5m") == (0, 1000)


def test_a_longer_entry_that_expired_leaves_the_shorter_one_to_read():
    s = pk.EntrySim()
    s.step(0, 1000, "1h")
    s.step(10, 1500, "5m")                                # 1000 at 1h, 1500 at 5m
    assert s.step(400, 1600, "5m") == (1000, 600)         # the 5m entry died, the 1h one reads
    assert pk.EntrySim().step(0, 50, "5m") == (0, 50)


def stream(gap2):
    """Observed as a 5m client: a first call, a warm second call, a third after `gap2` seconds."""
    return [pk.Obs(0.0, OPUS, 10, 0, 1000, 0),
            pk.Obs(10.0, OPUS, 10, 1000, 200, 0),
            pk.Obs(10.0 + gap2, OPUS, 10, 0 if gap2 > 300 else 1200, 1300 if gap2 > 300 else 100, 0)]


def test_the_simulator_reproduces_what_a_5m_client_was_billed():
    for gap in (60.0, 700.0):
        calls = stream(gap)
        got = pk.simulate(calls, "as_sent")
        assert got == [(c.cache_read, c.write_5m, c.write_1h) for c in calls], gap


def test_1h_pays_after_a_long_gap_and_costs_a_premium_when_there_is_no_gap():
    def total(calls, tid):
        return sum(pk.price_call(c, *sp) for c, sp in zip(calls, pk.simulate(calls, tid)))

    slow = stream(700.0)
    assert pk.simulate(slow, "ttl_1h")[2][0] == 1200            # read instead of a rewrite
    assert pk.simulate(slow, "ttl_1h")[0] == (0, 0, 1000)       # the premium starts with the first write
    assert pk.simulate(slow, "as_sent")[0] == (0, 1000, 0)
    assert total(slow, "ttl_1h") < total(slow, "as_sent")
    fast = stream(60.0)
    assert total(fast, "ttl_1h") > total(fast, "as_sent")       # same reads, dearer writes
    assert total(fast, "ttl_1h_slow") == total(fast, "as_sent")     # the gate never opened
    # The gate looks at the gap BEFORE a call, so it protects the next gap, not this one: on the
    # first slow gap it has not yet written at 1h, so it pays the premium and reads nothing.
    assert total(slow, "ttl_1h_slow") > total(slow, "as_sent")


# ------------------------------------------------------------------------------ the layer


def exploit_layer(now=NOW):
    w = pk.Window()
    fill(w, pk.FALLBACK)
    better(w, "ttl_1h")
    return pk.PackingLayer(window=w, policy=POL)


def test_on_applies_the_chosen_template_and_shadow_only_says_so():
    body = corpus()["system_tools_last"]
    sink = lk.MemorySink()
    out, ctx = exploit_layer().pre_forward(body, session="a", sink=sink, env=ON, now=NOW)
    assert out is not body and ctx.template == "ttl_1h" and ctx.applied
    ev = sink.events[0]
    assert (ev.layer, ev.mode, ev.action, ev.applied) == ("packing", "on", "apply", True)
    sink2 = lk.MemorySink()
    out2, ctx2 = exploit_layer().pre_forward(body, session="a", sink=sink2, env=SHADOW, now=NOW)
    assert out2 is body and not ctx2.applied and ctx2.would == "ttl_1h"
    assert sink2.events[0].action == "shadow" and sink2.events[0].applied is False


def test_the_decision_log_has_every_field_and_no_prompt_text():
    secret = "SENTINEL-PROMPT-TEXT-9d3f"
    body = turns(1, model=OPUS)
    body["messages"][-1]["content"] = [marked(secret)]
    sink = lk.MemorySink()
    layer = exploit_layer()
    out, ctx = layer.pre_forward(body, session="s", sink=sink, env=ON, now=NOW)
    layer.post_usage(ctx, {"input_tokens": 10, "cache_read": 100, "cache_create_5m": 0,
                           "cache_create_1h": 0}, sink=sink, now=NOW + 1)
    pre, obs = sink.events
    assert set(pk.DECISION_FIELDS) <= set(pre.detail)
    assert pre.detail["family"] == "anthropic" and pre.detail["template"] == "ttl_1h"
    assert pre.detail["policy"] == "exploit" and pre.detail["verdict"] == "better"
    assert obs.action == "observe" and obs.detail["cache_status"] == "hit"
    assert obs.observed == {"cache_read": 100, "cache_create_5m": 0, "cache_create_1h": 0,
                            "input_tokens": 10}
    blob = json.dumps([e.to_dict() for e in sink.events])
    assert secret not in blob and "messages" not in blob


def test_the_outcome_belongs_to_the_assigned_template_in_on_and_to_control_in_shadow():
    u = {"input_tokens": 10, "cache_read": 100, "cache_create_5m": 0, "cache_create_1h": 0}
    for env, arm in ((ON, "ttl_1h"), (SHADOW, pk.FALLBACK)):
        layer = pk.PackingLayer(window=pk.Window(), policy=POL)
        fill(layer.window, pk.FALLBACK)
        better(layer.window, "ttl_1h")
        before = layer.window.arm("anthropic", arm, NOW, POL.window_s).calls
        out, ctx = layer.pre_forward(corpus()["system_tools_last"], session="zz", env=env, now=NOW)
        layer.post_usage(ctx, u, now=NOW + 1)
        assert layer.window.arm("anthropic", arm, NOW + 2, POL.window_s).calls == before + 1, env


def test_unknown_usage_stays_unknown_and_adds_nothing():
    layer = exploit_layer()
    sink = lk.MemorySink()
    out, ctx = layer.pre_forward(corpus()["system_tools_last"], session="u", env=ON, now=NOW)
    before = layer.window.arm("anthropic", "ttl_1h", NOW, POL.window_s).calls
    layer.post_usage(ctx, {"input_tokens": 10, "cache_read": None, "cache_create_5m": 0,
                           "cache_create_1h": 0}, sink=sink, now=NOW)
    assert layer.window.arm("anthropic", "ttl_1h", NOW, POL.window_s).calls == before
    ev = sink.events[0]
    assert ev.detail["cache_status"] == "unknown" and ev.est_tokens_avoided is None


CALLS = [(0.0, {"cache_read": 0, "cache_create_5m": 5000, "cache_create_1h": 0}),
         (10.0, {"cache_read": 5000, "cache_create_5m": 200, "cache_create_1h": 0}),
         (710.0, {"cache_read": 0, "cache_create_5m": 5200, "cache_create_1h": 0})]


def run_calls(layer, sink, env, session="e"):
    body = corpus()["system_tools_last"]
    for dt, u in CALLS:
        _, ctx = layer.pre_forward(body, session=session, sink=sink, env=env, now=NOW + dt)
        layer.post_usage(ctx, {"input_tokens": 10, **u}, sink=sink, now=NOW + dt)
    return [e for e in sink.events if e.action != "observe"], [e for e in sink.events if e.action == "observe"]


def test_the_shadow_estimate_is_a_premium_while_warm_and_a_saving_after_a_gap():
    sink = lk.MemorySink()
    _pre, (first, second, third) = run_calls(exploit_layer(), sink, SHADOW)
    assert first.est_tokens_avoided < 0 and second.est_tokens_avoided < 0     # the 1h premium on writes
    assert third.est_tokens_avoided > 0                                       # the rewrite it avoided
    assert third.est_basis == pk.EST_BASIS and third.detail["est_dollars_avoided"] > 0
    est = third.detail["shadow_estimates"]
    assert set(est) == {"ttl_1h", "ttl_1h_slow"} and est["ttl_1h_slow"]["usd"] < 0


def test_shadow_collects_an_estimate_for_every_challenger_even_when_the_selector_says_fallback():
    layer = pk.PackingLayer(window=pk.Window(), policy=POL)          # an empty window: thin metrics
    sink = lk.MemorySink()
    pre, obs = run_calls(layer, sink, SHADOW)
    assert all(e.action == "skip:identity" and e.detail["selector_reason"] == "thin_metrics" for e in pre)
    assert obs[-1].est_tokens_avoided is None                       # nothing was selected to credit
    assert set(obs[-1].detail["shadow_estimates"]) == {"ttl_1h", "ttl_1h_slow"}
    at = NOW + 800
    for tid in ("as_sent", "ttl_1h", "ttl_1h_slow"):
        assert layer.window.arm("anthropic", tid, at, POL.window_s, "estimated").calls == 3
    assert layer.window.arm("anthropic", "ttl_1h", at, POL.window_s, "observed").calls == 0
    assert layer.recommendation("anthropic", at).basis == "estimated"


def test_it_never_raises_and_leaves_every_other_family_alone():
    layer = exploit_layer()
    for body in (None, [], "x", 5, {"model": None}, {"model": "claude-opus-5", "messages": 3},
                 {"model": "claude-opus-5", "messages": [None, 1], "system": 5, "tools": "t"}):
        out, ctx = layer.pre_forward(body, session="g", env=ON, now=NOW)
        assert out is body
    layer.post_usage(None, {}, now=NOW)
    layer.post_usage(object(), "bad", now=NOW)
    sink = lk.MemorySink()
    oai = {"model": "gpt-6-astra", "messages": [{"role": "user", "content": "x"}]}
    out, ctx = layer.pre_forward(oai, session="o", sink=sink, env=ON, now=NOW)
    assert out is oai and ctx.family == "openai" and ctx.template == pk.FALLBACK
    assert sink.events[0].detail["selector_reason"] == "single_template"


def test_the_module_level_wrappers_use_one_shared_layer():
    assert pk.default() is pk.default()
    body = corpus()["plain"]
    assert pk.pre_forward(body, env={}) == (body, None)


# ------------------------------------------------------------------------------ latency


def test_overhead_stays_far_inside_the_200ms_budget_on_a_large_body():
    body = turns(1000, chunk=2000, model=OPUS, system=[marked("s" * 3000)], tools=[tool()])
    assert len(json.dumps(body)) > 4_000_000
    layer = exploit_layer()
    walls = []
    for i in range(60):
        with lk.timed() as t:
            out, ctx = layer.pre_forward(body, session="lat", env=ON, now=NOW + i)
        walls.append(t.ms)
        layer.post_usage(ctx, {"input_tokens": 10, "cache_read": 100, "cache_create_5m": 0,
                               "cache_create_1h": 0}, now=NOW + i)
    assert lk.p95(walls) < lk.LATENCY_BUDGET_MS / 4, lk.p95(walls)


def test_selection_over_a_full_window_stays_inside_the_budget():
    w = pk.Window()
    for s in range(pk.MAX_SESSIONS):
        for tid in (pk.FALLBACK, "ttl_1h", "ttl_1h_slow"):
            w.add(pk.Outcome("anthropic", tid, "%s%d" % (tid, s), T0, OPUS, 100, 900, 0, 0))
    times = []
    for i in range(40):
        with lk.timed() as t:
            pk.select(w, "anthropic", POL, NOW, "s%d" % i)
        times.append(t.ms)
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS / 4, lk.p95(times)
