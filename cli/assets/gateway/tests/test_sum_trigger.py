"""sum_trigger: an advisory scorer, shadow only, nothing consumes it.

The properties worth pinning: a big, barely-referenced, old block is marked and a small one is not; cost per
reference is exactly tokens / (1 + references); a reference is a LATER user text, assistant text or tool_use
input inside the window, never a tool_result; a young block, a required block and a block the tracker cannot see
are never eligible; a foreign tracker can replace the built-in one; the module edits nothing and writes no
ledger row; the three kill switches agree with `layer_kit.layer_mode`; and no text reaches an event or the memo.
"""

import copy
import re
from pathlib import Path

import pytest

import layer_kit as lk
import sum_trigger as st

APP = Path(__file__).resolve().parent.parent / "app"
BIG = "# src/gateway/app.py\ndef build_request_plan(self):\n" + "filler words here\n" * 700       # ~3,600 tokens
MED = "# src/other/mid.py\n" + "filler words here\n" * 290                                    # ~1,500 tokens
TINY = "# src/other/tiny.py\nx = 1\n"
MENTION = "I read src/gateway/app.py and it defines build_request_plan"
NEUTRAL = "continuing with the plan"


def user(text):
    return {"role": "user", "content": text}


def asst(text):
    return {"role": "assistant", "content": text}


def use(i, **inp):
    return {"role": "assistant", "content": [{"type": "tool_use", "id": "t%d" % i, "name": "Read", "input": inp}]}


def res(i, text, **kw):
    return {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t%d" % i, "content": text, **kw}]}


def mk(msgs):
    return {"model": "claude-x", "messages": msgs}


def convo(*results):
    """A task, then one tool round per result. The first result's key is "2.0", the next "4.0", ..."""
    msgs = [user("please start the task")]
    for i, text in enumerate(results):
        msgs += [use(i, note="reading it"), res(i, text)]
    return msgs


def neutral(n):
    out = []
    for _ in range(n):
        out += [asst(NEUTRAL), user("go on")]
    return out


def by_key(plan):
    return {s.key: s for s in plan.blocks}


@pytest.fixture(autouse=True)
def clean():
    st.COUNTERS.reset()
    yield
    st.COUNTERS.reset()



# --- the spec's unit test, and the arithmetic ----------------------------------------------------

def test_a_big_barely_referenced_block_is_marked_and_a_small_one_is_not():
    plan = st.plan_triggers(mk(convo(BIG, MED, TINY) + neutral(10)))
    s = by_key(plan)
    assert plan.aborted == ""
    assert s["2.0"].eligible and s["2.0"].reason == "eligible" and s["2.0"].refs == 0
    assert plan.ranked == ("2.0",)
    assert not s["4.0"].eligible and s["4.0"].reason == "below_threshold"       # cost per ref 1,497 < 2,000
    assert not s["6.0"].eligible and s["6.0"].reason == "too_small"
    assert plan.eligible_tokens == s["2.0"].tokens
    assert plan.ceiling_tokens == s["2.0"].tokens - 200               # a summary is assumed to cost 200 tokens
    assert plan.total_tokens == sum(b.tokens for b in plan.blocks)


def test_cost_per_reference_is_tokens_over_one_plus_references():
    plan = st.plan_triggers(mk(convo(BIG) + neutral(3) + [asst(MENTION)] + neutral(5)))
    s = by_key(plan)["2.0"]
    assert s.refs == 1
    assert s.cost_per_ref == round(s.tokens / 2, 2)
    assert s.tokens == lk.est_tokens(len(BIG))
    assert not s.eligible and s.reason == "below_threshold"             # one mention halves 3.6k to 1.8k


@pytest.mark.parametrize("name,later,refs", [
    ("assistant_text", asst(MENTION), 1),
    ("user_text", user(MENTION), 1),
    ("tool_use_input", use(9, file_path="src/gateway/app.py"), 1),
    ("tool_result", res(9, "found it in src/gateway/app.py again"), 0),    # a tool returns what was asked for
])
def test_what_counts_as_a_reference(name, later, refs):
    plan = st.plan_triggers(mk(convo(BIG) + neutral(3) + [later] + neutral(5)))
    assert by_key(plan)["2.0"].refs == refs, name


def test_one_message_counts_once_however_many_names_it_repeats_and_two_messages_count_twice():
    one = st.plan_triggers(mk(convo(BIG) + neutral(3) + [asst(MENTION)] + neutral(5)))
    two = st.plan_triggers(mk(convo(BIG) + neutral(3) + [asst(MENTION)] + neutral(1) + [asst(MENTION)] + neutral(3)))
    assert by_key(one)["2.0"].refs == 1
    assert by_key(two)["2.0"].refs == 2


def test_only_references_inside_the_window_count_and_never_one_from_before_the_block():
    old = st.plan_triggers(mk(convo(BIG) + [asst(MENTION)] + neutral(10)))          # 10 rounds ago, window 8
    fresh = st.plan_triggers(mk(convo(BIG) + neutral(9) + [asst(MENTION)] + neutral(1)))
    before = st.plan_triggers(mk([user("task"), asst(MENTION), use(0, note="x"), res(0, BIG)] + neutral(10)))
    assert by_key(old)["2.0"].refs == 0 and by_key(old)["2.0"].eligible
    assert by_key(fresh)["2.0"].refs == 1
    assert by_key(before)["3.0"].refs == 0 and by_key(before)["3.0"].eligible



# --- the guards: young, required, blind ------------------------------------------------------------

def test_a_block_needs_a_full_window_before_it_can_be_eligible():
    seven = st.plan_triggers(mk(convo(BIG) + neutral(7)))          # age 7: a fresh block always has 0 refs
    eight = st.plan_triggers(mk(convo(BIG) + neutral(8)))          # age 8 = the window
    assert by_key(seven)["2.0"].age == 7 and by_key(seven)["2.0"].reason == "young"
    assert by_key(eight)["2.0"].age == 8 and by_key(eight)["2.0"].reason == "eligible"
    wide = st.plan_triggers(mk(convo(BIG) + neutral(8)), st.SumConfig(window=9))
    assert by_key(wide)["2.0"].reason == "young"                   # the window is the configured one


def _cache_marked():
    r = res(0, BIG)
    r["content"][0]["cache_control"] = {"type": "ephemeral"}
    return [user("task"), use(0, note="x"), r] + neutral(10)


@pytest.mark.parametrize("msgs,key,reason", [
    ([user(BIG)] + neutral(10), "0.0", "first_user"),
    ([user("task")] + neutral(1) + [user(BIG)] + neutral(10), "3.0", "user_text"),
    ([user("task"), use(0, note="x"), res(0, BIG, is_error=True)] + neutral(10), "2.0", "error_result"),
    (_cache_marked(), "2.0", "client_breakpoint"),
    ([user("task"), use(0, big=BIG), res(0, "ok")] + neutral(10), "1.0", "tool_use"),
    ([user("task"), {"role": "assistant", "content": [{"type": "thinking", "thinking": BIG}]}] + neutral(10), "1.0", "thinking"),
    ([user("task"), use(0, note="x"), {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t0",
        "content": [{"type": "text", "text": BIG}, {"type": "image", "source": {}}]}]}] + neutral(10), "2.0", "binary"),
])
def test_a_required_or_exempt_block_is_never_eligible_and_says_why(msgs, key, reason):
    plan = st.plan_triggers(mk(msgs))
    assert by_key(plan)[key].reason == reason
    assert not by_key(plan)[key].eligible and by_key(plan)[key].cost_per_ref is None
    assert plan.ranked == ()


def test_the_literal_header_marks_the_whole_request_required():
    msgs = convo(BIG, MED) + neutral(10)
    assert st.plan_triggers(mk(msgs)).ranked == ("2.0",)
    plan = st.plan_triggers(mk(msgs), literal=True)
    assert plan.ranked == () and {s.reason for s in plan.blocks} == {"literal"}


def test_a_block_with_no_name_in_it_is_blind_not_unreferenced():
    plain = "filler words here\n" * 700                                   # no path, file name or code-like name
    plan = st.plan_triggers(mk(convo(plain) + neutral(10)))
    s = by_key(plan)["2.0"]
    assert s.reason == "unanchored" and s.refs is None and not s.eligible
    assert plan.counts["unanchored"] == 1 and plan.tokens_by_reason["unanchored"] == s.tokens


def test_an_anchor_in_most_blocks_does_not_make_every_block_referenced():
    blocks = ["# repo/common.py unique_name_%d\n" % i + "filler words here\n" * 700 for i in range(7)]
    mention = [asst("see repo/common.py")]
    on = st.plan_triggers(mk(convo(*blocks) + neutral(3) + mention + neutral(6)))
    off = st.plan_triggers(mk(convo(*blocks) + neutral(3) + mention + neutral(6)), st.SumConfig(df_max_share=1.0))
    assert all(s.refs == 0 for s in on.blocks if s.kind == "tool_result")       # the shared prefix is dropped
    assert all(s.refs == 1 for s in off.blocks if s.kind == "tool_result")      # without the filter all 7 look used


def test_ranking_is_cost_per_reference_then_tokens_then_position():
    bigger = "# src/a/one.py\n" + "filler words here\n" * 1400                 # ~7,200 tokens
    plan = st.plan_triggers(mk(convo(BIG, bigger, BIG.replace("app.py", "app2.py")) + neutral(12)))
    keys = [k for k in plan.ranked]
    assert keys == ["4.0", "2.0", "6.0"]            # largest first; equal sizes keep their order in the body
    costs = [by_key(plan)[k].cost_per_ref for k in keys]
    assert costs == sorted(costs, reverse=True)



def test_the_threshold_is_inclusive():
    tok = lk.est_tokens(len(BIG))
    at = st.plan_triggers(mk(convo(BIG) + neutral(10)), st.SumConfig(threshold=float(tok)))
    over = st.plan_triggers(mk(convo(BIG) + neutral(10)), st.SumConfig(threshold=tok + 0.01))
    assert at.ranked == ("2.0",) and over.ranked == () and by_key(over)["2.0"].reason == "below_threshold"


@pytest.mark.parametrize("later,refs", [(7, 1), (8, 0)])          # a mention N rounds ago is outside an N-round window
def test_the_window_edge(later, refs):
    plan = st.plan_triggers(mk(convo(BIG) + neutral(1) + [asst(MENTION)] + neutral(later)))
    assert by_key(plan)["2.0"].refs == refs


WEAK = "# fooBar42 barBaz77\n" + "filler words here\n" * 700            # two short code-like names, no path


def test_one_weak_shared_name_is_not_a_reference_and_two_are():
    one = st.plan_triggers(mk(convo(WEAK) + neutral(3) + [asst("try fooBar42 again")] + neutral(6)))
    two = st.plan_triggers(mk(convo(WEAK) + neutral(3) + [asst("try fooBar42 and barBaz77")] + neutral(6)))
    assert by_key(one)["2.0"].refs == 0 and by_key(two)["2.0"].refs == 1


# --- purity, the memo, and the seam for a foreign tracker ---------------------------------------------

def test_the_plan_is_deterministic_edits_nothing_and_the_memo_never_changes_the_answer():
    body = mk(convo(BIG, MED) + neutral(3) + [asst(MENTION)] + neutral(6))
    before = copy.deepcopy(body)
    m = st.Memo()
    cold = st.plan_triggers(body, memo=m)
    warm = st.plan_triggers(body, memo=m)
    fresh = st.plan_triggers(body, memo=st.Memo())
    assert body == before                                            # not one byte of the request moved
    assert cold == warm == fresh and cold.plan_hash == warm.plan_hash == fresh.plan_hash != ""
    assert m.hits > 0 and len(m) > 0


def test_an_empty_memo_that_is_passed_in_is_the_one_used():
    m = st.Memo()                                                    # len 0, so falsy: `memo or MEMO` would skip it
    st.plan_triggers(mk(convo(BIG) + neutral(10)), memo=m)
    assert len(m) > 0


def test_the_memo_is_bounded_and_holds_integers_not_text():
    m = st.Memo(max_entries=4)
    for i in range(10):
        text = "# zzzqqq/marker_%d.py\n" % i + "filler words here\n" * 700
        st.plan_triggers(mk(convo(text) + neutral(10)), memo=m)
    assert 0 < len(m) <= 4
    for v in m._d.values():
        assert all(isinstance(d, int) and isinstance(w, float) for d, w in v)
    assert "zzzqqq" not in repr(m._d)


def test_a_foreign_tracker_replaces_the_built_in_one():
    seen = {}

    def tracker(body, keys, cfg):
        seen["keys"] = keys
        return {"2.0": 5, "4.0": 0}

    s = by_key(st.plan_triggers(mk(convo(BIG, MED) + neutral(10)), refs_fn=tracker))
    assert seen["keys"] == ("2.0", "4.0")
    assert s["2.0"].refs == 5 and s["2.0"].cost_per_ref == round(s["2.0"].tokens / 6, 2) and not s["2.0"].eligible
    assert s["4.0"].refs == 0 and s["4.0"].reason == "below_threshold"
    zero = st.plan_triggers(mk(convo(BIG) + neutral(10)), refs_fn=lambda b, k, c: {"2.0": 0})
    assert zero.ranked == ("2.0",)                    # it can also make a block eligible: the seam is the verdict


@pytest.mark.parametrize("bad", [None, [], {}, {"2.0": -1}, {"2.0": True}, {"2.0": "3"}, {"2.0": 1.5}])
def test_a_foreign_tracker_that_answers_badly_gives_no_verdict(bad):
    plan = st.plan_triggers(mk(convo(BIG) + neutral(10)), refs_fn=lambda b, k, c: bad)
    assert by_key(plan)["2.0"].reason == "no_refs_info" and plan.ranked == ()


def test_a_foreign_tracker_that_raises_aborts_the_plan_without_raising_and_is_skipped_when_idle():
    def boom(*a):
        raise RuntimeError("tracker down")

    plan = st.plan_triggers(mk(convo(BIG) + neutral(10)), refs_fn=boom)
    assert plan.aborted == "error:RuntimeError" and plan.ranked == () and plan.blocks == ()
    called = []
    st.plan_triggers(mk(convo(TINY) + neutral(10)), refs_fn=lambda *a: called.append(1) or {})
    assert called == []                               # nothing was a candidate, so nothing was asked



# --- bounds, garbage, and the anchor extractor ------------------------------------------------------

def test_bounds_turn_into_an_empty_plan_with_the_reason_named():
    body = mk(convo(BIG) + neutral(10))
    assert st.plan_triggers(body, st.SumConfig(max_messages=5)).aborted == "too_many_messages"
    assert st.plan_triggers(body, st.SumConfig(max_chars=1000)).aborted == "too_large"
    many = mk(convo(*["# src/x/f%d.py\n" % i + "filler words here\n" * 60 for i in range(40)]) + neutral(10))
    late = st.plan_triggers(many, st.SumConfig(budget_ms=-1.0))              # over budget at the first check
    assert late.aborted == "timeout" and late.ranked == () and late.blocks == ()


@pytest.mark.parametrize("junk", [
    None, 0, "x", [], {}, {"messages": "x"}, {"model": "m", "messages": None}, {"model": 5, "messages": []},
    {"model": "m", "messages": [None, 1, "x", {"role": "user"},
                                {"role": "assistant", "content": [None, 5, {"type": "text", "text": 7}]}]},
    {"model": "m", "messages": [{"role": "user", "content": [{"type": "tool_result", "content": {"a": 1}}]}]},
])
def test_garbage_in_gives_a_plan_never_an_exception(junk):
    plan = st.plan_triggers(junk)
    valid = isinstance(junk, dict) and isinstance(junk.get("messages"), list) and isinstance(junk.get("model"), str)
    assert isinstance(plan, st.TriggerPlan) and plan.ranked == ()
    assert plan.aborted == ("" if valid else "shape")             # a wrong shape is named, a odd-but-valid one scored


def test_anchors_are_paths_file_names_and_code_like_names_and_never_plain_words():
    a = st.extract_anchors("Edit src/gateway/app.py and call build_request_plan, also fooBar42, getUserName and "
                           "HEADERS_MAX; the quick brown foxes jumped over Config files notes.md")
    assert {"src/gateway/app.py", "app.py", "build_request_plan", "fooBar42", "getUserName", "HEADERS_MAX",
            "notes.md"} <= set(a)
    assert a["fooBar42"] == 0.5 and a["getUserName"] == 1.0           # a short name is weak, a long one is not
    assert not {"quick", "brown", "foxes", "jumped", "Config", "files", "Edit", "call"} & set(a)
    assert a["src/gateway/app.py"] == 1.0 and a["build_request_plan"] == 1.0
    assert st.extract_anchors("a_b x1 abc four") == {}                      # too short to be distinctive


def test_the_extractor_caps_its_output_and_its_input_and_is_linear_on_hostile_text():
    many = " ".join("name_%03d_value" % i for i in range(200))
    assert len(st.extract_anchors(many, cap=24)) == 24
    assert st.extract_anchors("x " * 100 + "late_name_here", scan=50) == {}     # past the scan limit: not read
    import time
    t0 = time.perf_counter()
    for hostile in ("a" * 300_000, "/" * 100_000, "a/" * 100_000, "a.b-" * 80_000, "_" * 200_000):
        st.extract_anchors(hostile)
    assert time.perf_counter() - t0 < 5.0


def test_config_from_env_keeps_the_default_on_any_bad_value():
    d = st.SumConfig()
    bad = {"CHEAPER_SUM_TRIGGER_WINDOW": "nine", "CHEAPER_SUM_TRIGGER_MIN_TOKENS": "-5",
           "CHEAPER_SUM_TRIGGER_THRESHOLD": "nan"}
    assert st.SumConfig.from_env(bad) == d
    ok = st.SumConfig.from_env({"CHEAPER_SUM_TRIGGER_WINDOW": "4", "CHEAPER_SUM_TRIGGER_THRESHOLD": "500"})
    assert ok.window == 4 and ok.threshold == 500.0 and ok.min_tokens == d.min_tokens



# --- the three kill switches ------------------------------------------------------------------------

class H:
    """Starlette-style headers: case-insensitive get and items, no dict semantics."""

    def __init__(self, d):
        self._d = {k.lower(): v for k, v in d.items()}

    def get(self, k, default=None):
        return self._d.get(k.lower(), default)

    def items(self):
        return self._d.items()


SHADOW = {st.ENV_NAME: "shadow"}
ON = {st.ENV_NAME: "on"}


def test_default_is_off_and_the_environment_selects_the_mode():
    assert st.layer_mode(env={}) == "off"
    for m in ("off", "shadow", "on"):
        assert st.layer_mode(env={st.ENV_NAME: m}) == m
    assert st.layer_mode(env={st.ENV_NAME: " Shadow "}) == "shadow"


@pytest.mark.parametrize("raw", ["", "yes", "enabled", "2", "onn", "true"])
def test_a_typo_is_off_never_on(raw):
    assert st.layer_mode(env={st.ENV_NAME: raw}) == "off"


def test_the_global_switch_and_the_header_win_over_the_environment():
    assert st.layer_mode(env={**ON, lk.ENV_DISABLE_ALL: "1"}) == "off"
    for v in ("all", "sum_trigger", "budget,SUM_TRIGGER", " all "):
        assert st.layer_mode(H({lk.KILL_HEADER: v}), ON) == "off"
    assert st.layer_mode(H({lk.KILL_HEADER: "budget"}), ON) == "on"          # another layer's name is not ours
    assert st.layer_mode({lk.KILL_HEADER: "all"}, ON) == "off"               # plain-dict headers work too


@pytest.mark.parametrize("env_val", [None, "off", "shadow", "on", "bogus"])
@pytest.mark.parametrize("disable", [None, "1", "0", "true"])
@pytest.mark.parametrize("kill", [None, "all", "NAME", "other", "NAME,other"])
def test_layer_mode_agrees_with_layer_kit_for_an_existing_layer(env_val, disable, kill):
    # `sum_trigger` is not in layer_kit.LAYERS (that edit is the wiring PR's), so compare with `budget`.
    env_a, env_b = {}, {}
    if env_val:
        env_a[st.ENV_NAME], env_b["CHEAPER_LAYER_BUDGET"] = env_val, env_val
    if disable:
        env_a[lk.ENV_DISABLE_ALL] = env_b[lk.ENV_DISABLE_ALL] = disable
    ha = None if kill is None else H({lk.KILL_HEADER: kill.replace("NAME", "sum_trigger")})
    hb = None if kill is None else H({lk.KILL_HEADER: kill.replace("NAME", "budget")})
    assert st.layer_mode(ha, env_a) == lk.layer_mode("budget", hb, env_b)


def test_the_process_environment_is_read_when_no_env_is_given(monkeypatch, tmp_path):
    monkeypatch.setenv("CHEAPER_FEATURES_FILE", str(tmp_path / "features.json"))
    monkeypatch.delenv(lk.ENV_DISABLE_ALL, raising=False)
    monkeypatch.setenv(st.ENV_NAME, "shadow")
    assert st.layer_mode() == "shadow"
    monkeypatch.setenv(lk.ENV_DISABLE_ALL, "1")
    assert st.layer_mode() == "off"



# --- observe: the shadow entry point -----------------------------------------------------------------

def test_off_returns_before_any_analysis(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("analysis ran while the layer was off")

    monkeypatch.setattr(st, "plan_triggers", boom)
    sink = lk.MemorySink()
    assert st.observe(mk(convo(BIG) + neutral(10)), env={}, sink=sink) is None
    assert st.observe(mk(convo(BIG) + neutral(10)), headers=H({lk.KILL_HEADER: "all"}), env=ON, sink=sink) is None
    assert sink.events == [] and st.COUNTERS.snapshot() == {}


@pytest.mark.parametrize("env,mode", [(SHADOW, "shadow"), (ON, "on")])
def test_shadow_and_on_record_one_event_and_never_touch_the_body(env, mode):
    body = mk(convo(BIG, MED) + neutral(10))
    before = copy.deepcopy(body)
    sink = lk.MemorySink()
    plan = st.observe(body, session="s1", env=env, sink=sink)
    assert body == before and plan.ranked == ("2.0",)
    (ev,) = sink.events
    assert (ev.layer, ev.mode, ev.action, ev.applied, ev.session) == ("sum_trigger", mode, "shadow", False, "s1")
    assert ev.est_tokens_avoided is None and ev.observed is None and ev.overhead_ms is not None
    d = ev.detail
    assert d["eligible"] == 1 and d["on_is_shadow"] == (mode == "on") and d["top"][0]["key"] == "2.0"
    assert d["eligible_tokens"] == plan.eligible_tokens and d["est_basis"] == st.EST_BASIS
    assert st.observe(body, env=SHADOW) == st.observe(body, env=ON)          # `on` is `shadow`: nothing to apply


def test_no_block_text_reaches_an_event_or_a_counter():
    text = "# src/zz/ZZSECRETMARKERZZ.py\n" + "filler words here\n" * 700
    sink = lk.MemorySink()
    plan = st.observe(mk(convo(text) + neutral(10)), env=SHADOW, sink=sink)
    assert plan.ranked == ("2.0",)
    blob = repr([e.to_dict() for e in sink.events]) + repr(st.COUNTERS.snapshot())
    assert "ZZSECRET" not in blob and "filler" not in blob and "src/zz" not in blob


def test_a_fault_is_counted_and_never_reaches_the_request(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("x")

    monkeypatch.setattr(st, "plan_triggers", boom)
    sink = lk.MemorySink()
    assert st.observe(mk(convo(BIG) + neutral(10)), env=SHADOW, sink=sink) is None
    ev = sink.events[0]
    assert ev.action == "skip:error" and ev.reason == "error:RuntimeError" and not ev.applied
    assert st.COUNTERS.snapshot()["error"] == 1


def test_a_broken_sink_cannot_break_observe():
    class Bad:
        def record(self, ev):
            raise OSError("disk full")

    assert st.observe(mk(convo(BIG) + neutral(10)), env=SHADOW, sink=Bad()).ranked == ("2.0",)


def test_the_literal_header_makes_every_block_required_through_observe():
    plan = st.observe(mk(convo(BIG) + neutral(10)), headers=H({"X-Cheaper-Literal": "true"}), env=SHADOW)
    assert plan.ranked == () and {s.reason for s in plan.blocks} == {"literal"}


def test_the_report_gives_shares_of_estimated_tokens_and_claims_no_saving():
    plain = "filler words here\n" * 700
    for _ in range(2):
        st.observe(mk(convo(BIG, plain) + neutral(10)), env=SHADOW)
    r = st.report()
    assert r["plans"] == {"ok": 2} and r["eligible_blocks"] == 2 and r["blocks"] > 2
    assert 0 < r["unanchored_share_of_tokens"] < 1 and r["eligible_share_of_tokens"] > 0
    assert not any("avoid" in k or "saving" in k for k in r)
    assert st.report({})["eligible_share_of_tokens"] is None



# --- nothing consumes it, no ledger row, and the latency ----------------------------------------------

def test_nothing_in_the_gateway_calls_it_and_it_writes_no_ledger_row():
    # A tripwire, on purpose: the wiring PR flips the first half of this test. Until then v1 is a library.
    for name in ("app.py", "more_layers.py", "layers.py", "features.py", "layer_kit.py", "metrics.py", "router.py"):
        assert "sum_trigger" not in (APP / name).read_text(encoding="utf-8"), name
    src = (APP / "sum_trigger.py").read_text(encoding="utf-8")
    for forbidden in ("record_layer_event", "import metrics", "import router", "import features", "open(", "socket"):
        assert forbidden not in src, forbidden


def test_p95_overhead_is_far_under_the_200ms_budget_on_a_long_session():
    msgs = [user("please start the task")]
    for i in range(200):
        path = "src/mod%d/file%d.py" % (i, i)
        msgs += [use(i, file_path=path), res(i, "# %s\n" % path + "filler words here\n" * 230),      # ~1,200 tokens
                 asst("working on src/mod%d/file%d.py" % (max(i - 3, 0), max(i - 3, 0)))]
    body = mk(msgs)
    cfg = st.SumConfig(budget_ms=10_000.0, threshold=100.0)   # the budget is tested above; here measure the work
    times = []
    for _ in range(30):
        with lk.timed() as t:
            plan = st.plan_triggers(body, cfg, memo=st.Memo())       # a cold memo: the conservative number
        times.append(t.ms)
    assert plan.aborted == "" and len(plan.blocks) >= 600 and plan.counts.get("eligible", 0) > 0
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS
    off = []
    for _ in range(200):
        with lk.timed() as t:
            assert st.observe(body, env={}) is None
        off.append(t.ms)
    assert lk.p95(off) < 5.0                             # off costs one environment read
