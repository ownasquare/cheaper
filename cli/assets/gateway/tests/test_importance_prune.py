"""Importance-weighted history pruning (layer 3): the library in `importance_prune.py`.

Every expected value below is derived by hand from the fixture, not copied from the module's own
output. Each stand-down, each keep rule and each invariant has a test that fails without it; the
mutation check (scripts/mutate_importance_prune.py) breaks the scorer and the keep-set on purpose
and requires these tests to go red.
"""

import copy
import itertools
import json
import random

import importance_prune as ip
import layer_kit as lk
import pytest

T0 = 1_000_000.0
ON = {"CHEAPER_LAYER_PRUNE": "on"}
SHADOW = {"CHEAPER_LAYER_PRUNE": "shadow"}
LOOSE = ip.PruneConfig(threshold=0.15, keep_recent=2, keep_first=True, min_history_tokens=0,
                       min_saving_tokens=0, min_run_tokens=0, min_query_words=1)

# One vocabulary per topic, no word shared between two topics, so overlap is clean by construction.
VOCAB = {
    "billing": "invoice ledger refund charge webhook payout settlement",
    "parser": "tokenizer grammar lexer production parsetree backtrack",
    "weather": "rainfall humidity forecast barometer cyclone drizzle",
    "music": "chord melody tempo cadence harmony octave",
    "kitchen": "sourdough whisk simmer ladle brine saute",
    "garden": "trellis compost seedling mulch pruning trowel",
}


@pytest.fixture(autouse=True)
def prune_is_a_known_layer(monkeypatch):
    if "prune" not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", tuple(lk.LAYERS) + ("prune",))
    monkeypatch.setattr(ip, "_DEFAULT", None)


def text(t):
    return {"type": "text", "text": t}


def human(t):
    return {"role": "user", "content": [text(t)]}


def reply(t):
    return {"role": "assistant", "content": [text(t)]}


def asst_use(ids, say="working"):
    blocks = [text(say)] + [{"type": "tool_use", "id": i, "name": "Read",
                             "input": {"file_path": "src/%s.py" % i}} for i in ids]
    return {"role": "assistant", "content": blocks}


def tool_res(ids, body, err=False):
    return {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": i, "content": body, **({"is_error": True} if err else {})}
        for i in ids]}


def filler(topic, chars):
    w = VOCAB[topic].split()
    out, n = [], 0
    while n < chars:
        out.append(w[len(out) % len(w)])
        n += len(out[-1]) + 1
    return " ".join(out)


def exchange(ids, ask, topic, tools=1, chars=1200, parallel=False, err=False, close=None):
    """One human turn, `tools` tool round trips on `topic`, and a closing assistant message."""
    msgs = [human(ask)]
    for _ in range(tools):
        tid = ["toolu_%d" % next(ids)]
        if parallel:
            tid.append("toolu_%d" % next(ids))
        msgs += [asst_use(tid, "looking at " + topic), tool_res(tid, filler(topic, chars), err)]
    msgs.append(reply(close or "done with " + topic))
    return msgs


def body(msgs, **extra):
    return {"model": "claude-sonnet-5-5", "max_tokens": 100, "messages": msgs, **extra}


def flat(msgs):
    return json.dumps(msgs, sort_keys=True)


# --------------------------------------------------------------------------- validation


def test_a_valid_history_passes_validation():
    ids = itertools.count(1)
    msgs = exchange(ids, "a", "billing", 2, parallel=True) + exchange(ids, "b", "parser", 0) + [human("now")]
    assert ip.validate_messages(msgs) is None


@pytest.mark.parametrize("msgs,reason", [
    ([], "empty"),
    (["x"], "not_dict"),
    ([{"role": "system", "content": "x"}], "bad_role"),
    ([reply("x")], "first_not_user"),
    ([human("a"), human("b")], "alternation"),
    ([{"role": "user", "content": []}], "bad_content"),
    ([human("a"), asst_use(["t1"])], "dangling_tool_use"),
    ([human("a"), asst_use(["t1"]), human("b")], "orphan_tool_use"),
    ([human("a"), reply("b"), tool_res(["t9"], "x")], "orphan_tool_result"),
    ([human("a"), asst_use(["t1"]), tool_res(["t1"], "x"), asst_use(["t1"]), tool_res(["t1"], "x")],
     "bad_tool_id"),
    ([human("a"), {"role": "assistant", "content": [{"type": "tool_result", "tool_use_id": "t",
                                                      "content": "x"}]}], "result_in_assistant"),
])
def test_each_way_a_transcript_can_be_invalid_is_named(msgs, reason):
    assert ip.validate_messages(msgs) == reason


def test_exchanges_start_at_human_turns_and_keep_every_tool_pair_inside():
    ids = itertools.count(1)
    msgs = (exchange(ids, "a", "billing", 2) + exchange(ids, "b", "parser", 0)
            + exchange(ids, "c", "music", 1) + [human("now")])
    # a: 1 + 2*2 + 1 = 6 messages (0..5); b: 2 (6..7); c: 4 (8..11); the open human turn (12)
    assert ip.segment(msgs) == [(0, 5), (6, 7), (8, 11), (12, 12)]


def test_an_open_tool_loop_in_the_current_exchange_is_one_exchange():
    ids = itertools.count(1)
    msgs = exchange(ids, "a", "billing", 1) + [human("q"), asst_use(["tz"]), tool_res(["tz"], "r")]
    assert ip.segment(msgs) == [(0, 3), (4, 6)]


def test_an_invalid_history_is_not_split():
    assert ip.segment([human("a"), asst_use(["t1"]), human("b")]) is None


# --------------------------------------------------------------------------- scoring and the keep-set


def story(constraint, topic="garden", tail="refactor the billing ledger refund settlement", close=None):
    """The first turn, one exchange carrying `constraint` on `topic`, four unrelated weather
    exchanges, two recent exchanges, then the current request. keep_recent is 2 in LOOSE."""
    ids = itertools.count(1)
    msgs = exchange(ids, "Set up the repo layout for this project", "kitchen", 1)
    msgs += exchange(ids, constraint, topic, 1, close=close)
    for _ in range(4):
        msgs += exchange(ids, "tell me more about the weather", "weather", 2, chars=3000)
    msgs += exchange(ids, "recent one", "music", 1) + exchange(ids, "recent two", "music", 1)
    return msgs + [human(tail)]


def test_a_buried_directive_with_no_word_in_common_is_not_pruned():
    msgs = story("Never call the legacy payments API, always use the sandbox keys")
    new, plan = ip.prune_messages(msgs, LOOSE)
    assert plan.reason == "ok" and plan.counts["pruned"] == 4          # the four weather exchanges
    assert plan.counts["kept_directive"] == 1
    assert "mulch" in flat(new)                       # the constraint exchange's own tool result
    assert "legacy payments API" in flat(new)
    assert "barometer" not in flat(new)               # the unrelated filler is what went
    assert new[-1] is msgs[-1]


def test_the_same_constraint_without_a_standing_instruction_marker_is_pruned():
    msgs = story("The legacy payments API is off limits, sandbox keys only")
    new, plan = ip.prune_messages(msgs, LOOSE)
    assert plan.counts.get("kept_directive", 0) == 0 and plan.counts["pruned"] == 5
    assert "mulch" not in flat(new)                   # control: nothing but the keep rule protected it


def test_an_unmarked_exchange_that_shares_the_requests_words_is_kept_by_score():
    ids = itertools.count(1)
    msgs = exchange(ids, "Set up the repo layout", "kitchen", 1)
    msgs += exchange(ids, "look at the refund flow", "billing", 1)
    for _ in range(3):
        msgs += exchange(ids, "tell me more about the weather", "weather", 2, chars=3000)
    msgs += exchange(ids, "recent one", "music", 1) + exchange(ids, "recent two", "music", 1)
    msgs += [human("why does the refund ledger invoice settlement payout fail")]
    new, plan = ip.prune_messages(msgs, LOOSE)
    assert plan.counts["kept_score"] == 1 and plan.counts["pruned"] == 3
    assert "settlement" in flat(new) and "barometer" not in flat(new)


def test_a_file_path_in_the_human_turn_keeps_the_exchange_in_the_default_mode():
    msgs = story("Check src/legacy/export.py before you touch anything")
    new, plan = ip.prune_messages(msgs, LOOSE)
    assert plan.counts["kept_path"] == 1 and "mulch" in flat(new)
    off = ip.PruneConfig(**{**LOOSE.__dict__, "keep_paths": "off"})
    new2, plan2 = ip.prune_messages(msgs, off)
    assert plan2.counts.get("kept_path", 0) == 0 and "mulch" not in flat(new2)


def test_a_path_in_a_tool_result_alone_does_not_protect_an_exchange():
    ids = itertools.count(1)
    msgs = exchange(ids, "Set up the repo layout", "kitchen", 1)
    x = exchange(ids, "unrelated question about the garden", "garden", 1)
    x[2]["content"][0]["content"] += " see src/garden/trowel.py"
    msgs += x
    for _ in range(3):
        msgs += exchange(ids, "tell me more about the weather", "weather", 2, chars=3000)
    msgs += exchange(ids, "recent one", "music", 1) + exchange(ids, "recent two", "music", 1)
    msgs += [human("refactor the billing ledger refund")]
    new, plan = ip.prune_messages(msgs, LOOSE)
    assert plan.counts.get("kept_path", 0) == 0 and "mulch" not in flat(new)
    anyp = ip.PruneConfig(**{**LOOSE.__dict__, "keep_paths": "any"})
    literal = ip.prune_messages(msgs, anyp)[1]
    # the literal reading of the spec: every exchange here has a tool call on a src/ file, so nothing is left to prune
    assert literal.counts["kept_path"] == 4 and literal.counts["pruned"] == 0


def test_a_recorded_decision_is_kept():
    msgs = story("what should the export use", close="we decided to go with cursor pagination")
    new, plan = ip.prune_messages(msgs, LOOSE)
    assert plan.counts["kept_decision"] == 1 and "mulch" in flat(new)


def test_the_first_exchange_the_recent_ones_and_the_current_request_are_never_pruned():
    msgs = story("Never touch the vendored code")
    new, plan = ip.prune_messages(msgs, LOOSE)
    out = flat(new)
    assert "sourdough" in out                                  # the first exchange (unrelated, kept)
    assert out.count("harmony") > 0 and new[-1] is msgs[-1]    # recent music, current request
    assert plan.counts["kept_first"] == 1 and plan.counts["kept_recent"] == 2
    free = ip.PruneConfig(**{**LOOSE.__dict__, "keep_first": False})
    assert "sourdough" not in flat(ip.prune_messages(msgs, free)[0])


def test_an_error_result_raises_an_exchange_over_the_threshold():
    ids = itertools.count(1)
    msgs = exchange(ids, "Set up the repo layout", "kitchen", 1)
    msgs += exchange(ids, "run the build", "garden", 1, err=True)
    for _ in range(3):
        msgs += exchange(ids, "tell me more about the weather", "weather", 2, chars=3000)
    msgs += exchange(ids, "recent one", "music", 1) + exchange(ids, "recent two", "music", 1)
    msgs += [human("refactor the billing ledger refund")]
    kept, plan = ip.prune_messages(msgs, LOOSE)
    assert plan.counts["kept_score"] == 1 and "mulch" in flat(kept)          # 0 overlap + 0.2 error >= 0.15
    blind = ip.PruneConfig(**{**LOOSE.__dict__, "weights": ip.Weights(1.0, 0.0, 0.0)})
    assert "mulch" not in flat(ip.prune_messages(msgs, blind)[0])


def test_the_digest_is_a_deterministic_extract_with_the_paths_the_exchange_named():
    msgs = story("The legacy payments API is off limits, sandbox keys only")
    a, _ = ip.prune_messages(msgs, LOOSE)
    b, _ = ip.prune_messages(copy.deepcopy(msgs), LOOSE)
    assert flat(a) == flat(b)
    digest = [blk["text"] for m in a for blk in m["content"]
              if blk.get("text", "").startswith("[Cheaper omitted")]
    assert len(digest) == 1 and "5 earlier turns" in digest[0]
    assert "src/toolu_" in digest[0] and "legacy payments API" in digest[0]
    assert len(digest[0]) <= LOOSE.digest_total_chars + 120


@pytest.mark.parametrize("cfg_kw,reason", [
    ({"min_history_tokens": 10 ** 6}, "too_small"),
    ({"threshold": 0.0, "keep_first": True}, "nothing_to_prune"),
    ({"min_saving_tokens": 10 ** 6}, "nothing_to_prune"),
    ({"min_query_words": 10 ** 6}, "query_too_short"),
])
def test_each_reason_to_prune_nothing_is_named(cfg_kw, reason):
    msgs = story("The legacy payments API is off limits, sandbox keys only")
    cfg = ip.PruneConfig(**{**LOOSE.__dict__, **cfg_kw})
    new, plan = ip.prune_messages(msgs, cfg)
    assert plan.reason == reason and new is msgs


# --------------------------------------------------------------------------- properties over generated histories

DIRECTIVES = ["Never touch the vendored code", "Remember to keep the API stable", "Please explain this",
              "Check src/app/main.py", "we decided to use cursor pagination", "what is this"]


def gen_history(rng, n_exchanges):
    """A valid transcript: random exchanges (0 to 3 tool round trips, some parallel, some errors,
    string or block content, an image now and then) and an open human turn at the end."""
    ids = itertools.count(1)
    msgs = []
    for _ in range(n_exchanges):
        topic = rng.choice(sorted(VOCAB))
        ask = rng.choice(DIRECTIVES) + " " + filler(rng.choice(sorted(VOCAB)), rng.randint(0, 60))
        x = exchange(ids, ask, topic, rng.randint(0, 3), chars=rng.randint(100, 2500),
                     parallel=rng.random() < 0.3, err=rng.random() < 0.15)
        if rng.random() < 0.2:
            x[0] = {"role": "user", "content": ask}                      # a bare string turn
        if rng.random() < 0.15:
            x[0]["content"] = [{"type": "image", "source": {"type": "base64", "data": "AAAA"}}] + \
                (x[0]["content"] if isinstance(x[0]["content"], list) else [text(ask)])
        msgs += x
    return msgs + [human(filler(rng.choice(sorted(VOCAB)), rng.randint(20, 80)))]


def random_cfg(rng):
    return ip.PruneConfig(threshold=rng.choice([0.0, 0.05, 0.15, 0.4, 1.0]), keep_recent=rng.randint(0, 3),
                          keep_first=rng.random() < 0.5, keep_paths=rng.choice(["human", "any", "off"]),
                          min_history_tokens=0, min_saving_tokens=0, min_run_tokens=0, min_query_words=1)


def test_pruning_never_breaks_tool_pairing_or_alternation_over_generated_histories():
    pruned = untouched = pairs = 0
    for seed in range(400):
        rng = random.Random(seed)
        msgs = gen_history(rng, rng.randint(2, 14))
        assert ip.validate_messages(msgs) is None, "the generator itself must make valid histories"
        before = flat(msgs)
        new, plan = ip.prune_messages(msgs, random_cfg(rng))
        assert flat(msgs) == before, "the input is never mutated"
        assert plan.reason in ("ok", "nothing_to_prune", "query_too_short"), (seed, plan.reason)
        assert ip.validate_messages(new) is None, (seed, ip.validate_messages(new))
        assert new[0]["role"] == "user" and new[-1] is msgs[-1]
        pairs += sum(1 for m in new for b in m["content"] if isinstance(b, dict) and b.get("type") == "tool_use")
        if plan.reason == "ok":
            pruned += 1
            assert len(new) < len(msgs)
            originals = {id(m) for m in msgs}
            assert sum(1 for m in new if id(m) not in originals) == len(plan.runs)   # only the digest carriers are new
        else:
            untouched += 1
            assert new is msgs
    assert pruned >= 60 and untouched >= 60 and pairs >= 200, (pruned, untouched, pairs)


def test_the_same_history_gives_the_same_pruned_history_every_time():
    for seed in range(120):
        rng = random.Random(1000 + seed)
        msgs = gen_history(rng, rng.randint(4, 14))
        cfg = random_cfg(rng)
        first = flat(ip.prune_messages(msgs, cfg)[0])
        assert flat(ip.prune_messages(copy.deepcopy(msgs), cfg)[0]) == first


# --------------------------------------------------------------------------- the layer: the cache gate


def call(layer, msgs, t, env=ON, headers=None, session="s1", cfg=LOOSE, provider="anthropic", **extra):
    sink = lk.MemorySink()
    b = body(msgs, **extra)
    out, ctx = layer.pre_forward(b, provider=provider, headers=headers, session=session, sink=sink,
                                 env=env, now=t, cfg=cfg)
    return b, out, ctx, sink


def last_event(sink):
    return sink.by_layer("prune")[-1]


def cold_pair(layer, msgs, env=ON, **kw):
    """The first request a conversation sends (cache state unknown), then one two hours later."""
    call(layer, msgs, T0, env=env, **kw)
    return call(layer, msgs, T0 + 7200, env=env, **kw)


def test_off_is_a_true_noop_with_no_state_and_no_event():
    layer, sink = ip.PruneLayer(), lk.MemorySink()
    b = body(story("x"))
    out, ctx = layer.pre_forward(b, session="s1", sink=sink, env={}, now=T0, cfg=LOOSE)
    assert out is b and ctx is None and sink.events == [] and len(layer.tracker) == 0


def test_the_first_request_is_first_sight_and_the_second_is_inside_the_cache_lifetime():
    layer = ip.PruneLayer()
    msgs = story("The legacy payments API is off limits")
    b, out, ctx, _ = call(layer, msgs, T0)
    assert out is b and ctx.reason == "first_sight"
    b, out, ctx, sink = call(layer, msgs, T0 + 60)
    assert out is b and ctx.reason == "cache_warm" and last_event(sink).action == "skip:cache_warm"


def test_a_call_is_cold_only_past_the_lifetime_plus_the_margin():
    msgs = story("The legacy payments API is off limits")
    for gap, reason in ((330, "cache_warm"), (331, "pruned")):          # 300 s lifetime + 30 s margin
        layer = ip.PruneLayer()
        call(layer, msgs, T0)
        _, out, ctx, _ = call(layer, msgs, T0 + gap)
        assert ctx.reason == reason, (gap, ctx.reason)


def test_a_one_hour_cache_control_in_the_request_stretches_the_lifetime_and_is_remembered():
    msgs = story("The legacy payments API is off limits")
    one_hour = [{"type": "text", "text": "s", "cache_control": {"type": "ephemeral", "ttl": "1h"}}]
    layer = ip.PruneLayer()
    call(layer, msgs, T0, system=one_hour)
    assert call(layer, msgs, T0 + 1000, system=one_hour)[2].reason == "cache_warm"
    assert call(layer, msgs, T0 + 2000)[2].reason == "cache_warm"          # the marker is gone, the lifetime stays
    assert call(layer, msgs, T0 + 2000 + 3700)[2].reason == "pruned"
    assert ip.cache_ttl(body(msgs, system=one_hour)) == 3600 and ip.cache_ttl(body(msgs)) == 300


def test_a_cold_call_prunes_in_on_mode_and_records_counts_and_scores_only():
    layer = ip.PruneLayer()
    msgs = story("Never call the legacy payments API")
    b, out, ctx, sink = cold_pair(layer, msgs)
    assert out is not b and ctx.applied and ctx.reason == "pruned" and ctx.phase == "decide"
    assert ip.validate_messages(out["messages"]) is None and len(out["messages"]) < len(msgs)
    ev = last_event(sink)
    assert ev.action == "apply" and ev.applied and isinstance(ev.overhead_ms, float)
    assert ev.detail["counts"]["pruned"] == 4 and ev.detail["threshold"] == 0.15
    assert ev.detail["scorer"] == ip.SCORER_ID and sum(ev.detail["histogram"]) == 8
    assert ev.detail["gap_s"] == 7200.0 and ev.detail["ttl_s"] == 300


def test_shadow_decides_and_remembers_but_never_changes_a_request():
    layer = ip.PruneLayer()
    msgs = story("Never call the legacy payments API")
    b, out, ctx, sink = cold_pair(layer, msgs, env=SHADOW)
    assert out is b and not ctx.applied and ctx.reason == "pruned"
    assert last_event(sink).action == "shadow" and last_event(sink).detail["removed_tokens_est"] > 0
    b2, out2, ctx2, sink2 = call(layer, msgs, T0 + 7260, env=SHADOW)
    assert out2 is b2 and ctx2.reason == "replayed" and last_event(sink2).action == "shadow"


@pytest.mark.parametrize("extra,reason", [
    ({"thinking": {"type": "enabled", "budget_tokens": 1024}}, "thinking_requested"),
    ({"context_management": {"edits": []}}, "context_management"),
])
def test_a_request_that_asks_for_thinking_or_carries_a_clearing_edit_is_left_alone(extra, reason):
    layer = ip.PruneLayer()
    msgs = story("The legacy payments API is off limits")
    call(layer, msgs, T0)
    b, out, ctx, _ = call(layer, msgs, T0 + 7200, **extra)
    assert out is b and ctx.reason == reason


@pytest.mark.parametrize("block,reason", [
    ({"type": "thinking", "thinking": "hm", "signature": "sig"}, "thinking_blocks"),
    ({"type": "redacted_thinking", "data": "x"}, "thinking_blocks"),
    ({"type": "compaction", "content": "summary"}, "unsafe_block"),
])
def test_a_history_with_a_thinking_or_compaction_block_is_never_edited(block, reason):
    msgs = story("The legacy payments API is off limits")
    msgs[3]["content"].insert(0, block)                       # an assistant message of the second exchange
    layer = ip.PruneLayer()
    b, out, ctx, _ = cold_pair(layer, msgs)
    assert out is b and ctx.reason == reason


def test_a_literal_request_is_untouched_and_moves_the_clock_and_drops_the_memo():
    layer = ip.PruneLayer()
    msgs = story("Never call the legacy payments API")
    cold_pair(layer, msgs)                                              # memo now holds a prune
    b, out, ctx, _ = call(layer, msgs, T0 + 7230, headers={"x-cheaper-literal": "1"})
    assert out is b and ctx.reason == "literal"
    b, out, ctx, _ = call(layer, msgs, T0 + 7260)
    assert out is b and ctx.reason == "cache_warm"                      # not cold, and no memo to replay


@pytest.mark.parametrize("headers,env", [
    ({"x-cheaper-layers-off": "prune"}, ON), ({"x-cheaper-layers-off": "all"}, ON),
    ({}, {**ON, "CHEAPER_LAYERS_DISABLE": "1"}), ({}, {}), ({}, {"CHEAPER_LAYER_PRUNE": "typo"}),
])
def test_the_kill_switches_and_the_default_leave_the_layer_off(headers, env):
    layer = ip.PruneLayer()
    b, out, ctx, sink = cold_pair(layer, story("x constraint"), env=env, headers=headers)
    assert out is b and ctx is None and sink.events == []


def test_a_kill_header_for_another_layer_does_not_switch_this_one_off():
    b, out, ctx, _ = cold_pair(ip.PruneLayer(), story("Never call the legacy payments API"),
                               headers={"x-cheaper-layers-off": "delta"})
    assert ctx is not None and ctx.applied


def test_no_session_and_another_provider_stand_down():
    msgs = story("x constraint")
    assert call(ip.PruneLayer(), msgs, T0, session="")[2].reason == "no_session"
    assert call(ip.PruneLayer(), msgs, T0, provider="openai")[2].reason == "provider"


@pytest.mark.parametrize("bad", [
    None, "x", 5, [], {}, {"model": "m"}, {"model": "m", "messages": "no"}, {"model": "m", "messages": []},
    {"model": "m", "messages": [None]}, {"model": "m", "messages": [{"role": "user"}]},
    {"model": 1, "messages": [{"role": "user", "content": "a"}]},
    {"model": "m", "messages": [{"role": "user", "content": "a"}, {"role": "assistant", "content": 5}]},
])
def test_a_malformed_body_never_raises_and_comes_back_as_the_same_object(bad):
    layer = ip.PruneLayer()
    for t in (T0, T0 + 7200):
        out, ctx = layer.pre_forward(bad, session="s1", env=ON, now=t, cfg=LOOSE)
        assert out is bad


def test_a_fault_inside_the_layer_returns_the_callers_body_and_is_counted():
    layer = ip.PruneLayer()
    msgs = story("The legacy payments API is off limits")
    call(layer, msgs, T0)
    orig = ip.plan_prune
    ip.plan_prune = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    try:
        b, out, ctx, sink = call(layer, msgs, T0 + 7200)
    finally:
        ip.plan_prune = orig
    assert out is b and ctx.reason == "error:RuntimeError" and last_event(sink).action == "skip:error:RuntimeError"
    assert call(layer, msgs, T0 + 7230)[2].reason == "cache_warm"      # the clock still moved


def test_two_conversations_in_one_session_do_not_share_state():
    layer = ip.PruneLayer()
    a, b = story("The legacy payments API is off limits"), story("A different task entirely")
    b[0] = human("A completely different first message")
    assert call(layer, a, T0)[2].reason == "first_sight"
    assert call(layer, b, T0 + 7000)[2].reason == "first_sight"         # a session-keyed state would say cold
    assert call(layer, a, T0 + 7200)[2].reason == "pruned"
    assert call(layer, b, T0 + 7060)[2].reason == "cache_warm"          # b's own clock, not a's


def test_the_tracker_is_bounded_and_forgets_the_oldest_conversation():
    t = ip.PruneTracker(max_conversations=2)
    for k in "abc":
        t.put(k, ip.ConvState(1.0, 300))
    assert len(t) == 2 and t.get("a") is None and t.get("c") is not None


# --------------------------------------------------------------------------- the memo: replay, restore, stale


def extend(msgs, rng, k):
    """The history a client sends next: the old open turn answered, k new exchanges, a new open turn."""
    ids = itertools.count(5000)
    out = list(msgs) + [reply("ack")]
    for _ in range(k):
        out += exchange(ids, filler(rng.choice(sorted(VOCAB)), 40), rng.choice(sorted(VOCAB)), rng.randint(0, 2))
    return out + [human(filler(rng.choice(sorted(VOCAB)), 40))]


def mark(msgs, i):
    """The client moves its cache breakpoint onto message i's last block."""
    m = copy.deepcopy(msgs[i])
    m["content"][-1]["cache_control"] = {"type": "ephemeral"}
    return msgs[:i] + [m] + msgs[i + 1:]


NO_RESTORE = ip.PruneConfig(**{**LOOSE.__dict__, "restore_overlap": 2.0})


def test_a_replayed_prune_keeps_the_pruned_prefix_byte_for_byte_as_the_history_grows():
    decided = 0
    for seed in range(60):
        rng = random.Random(77 + seed)
        msgs = gen_history(rng, rng.randint(6, 14))
        cfg = ip.PruneConfig(**{**random_cfg(rng).__dict__, "restore_overlap": 2.0})
        layer = ip.PruneLayer()
        call(layer, msgs, T0, cfg=cfg)
        b1, out1, ctx1, _ = call(layer, msgs, T0 + 7200, cfg=cfg)
        if out1 is b1:
            continue
        decided += 1
        grown = mark(extend(msgs, rng, rng.randint(1, 3)), len(msgs) - 1)
        assert ip.validate_messages(grown) is None
        b2, out2, ctx2, _ = call(layer, grown, T0 + 7260, cfg=cfg)
        n1 = len(out1["messages"])
        assert ctx2.reason == "replayed" and ctx2.applied, (seed, ctx2.reason)
        assert ip.validate_messages(out2["messages"]) is None
        assert ip.msgs_hash(out2["messages"][:n1]) == ip.msgs_hash(out1["messages"]), seed
    assert decided >= 20, decided


def decided(layer=None, env=ON, cfg=LOOSE):
    """A conversation whose cold request pruned: (layer, history, the pruned first-decision body)."""
    layer = layer or ip.PruneLayer()
    msgs = story("Never call the legacy payments API")
    b, out, ctx, _ = cold_pair(layer, msgs, env=env, cfg=cfg)
    assert ctx.reason == "pruned"
    return layer, msgs, out


def test_a_warm_request_replays_the_same_prune_and_a_moved_cache_breakpoint_does_not_break_it():
    layer, msgs, first = decided()
    grown = mark(msgs + [reply("ack"), human("and what about the refund ledger")], len(msgs) - 1)
    b, out, ctx, sink = call(layer, grown, T0 + 7260, cfg=NO_RESTORE)
    assert ctx.reason == "replayed" and ctx.phase == "replay" and last_event(sink).action == "apply"
    assert ip.msgs_hash(out["messages"][:len(first["messages"])]) == ip.msgs_hash(first["messages"])


def test_a_request_that_is_about_what_was_dropped_gets_the_full_history_back():
    layer, msgs, _ = decided()
    ask = "now fix the rainfall forecast barometer humidity drizzle"          # words of the dropped weather turns
    grown = msgs + [reply("ack"), human(ask)]
    b, out, ctx, sink = call(layer, grown, T0 + 7260)
    assert out is b and ctx.reason == "restored" and last_event(sink).detail["resurrection"] >= 0.5
    assert call(layer, grown, T0 + 7300)[2].reason == "cache_warm"             # the memo is gone: no replay
    _, out3, ctx3, sink3 = call(layer, grown, T0 + 7300 + 7200)                # the next cold call decides afresh,
    assert ctx3.reason == "pruned" and last_event(sink3).detail["counts"]["kept_score"] == 4
    assert "barometer" in flat(out3["messages"])                               # and now the weather turns score high


def test_a_history_that_changed_under_the_memo_is_passed_through_and_the_memo_dropped():
    layer, msgs, _ = decided()
    edited = copy.deepcopy(msgs)
    edited[8]["content"][0]["text"] += " (edited by the harness)"              # first human turn of the dropped run
    b, out, ctx, _ = call(layer, edited + [reply("ack"), human("more about billing")], T0 + 7260, cfg=NO_RESTORE)
    assert out is b and ctx.reason == "memo_stale"
    assert call(layer, edited, T0 + 7290)[2].reason == "cache_warm"


def test_a_later_cold_call_decides_again_from_the_original_history():
    layer, msgs, first = decided()
    grown = msgs + [reply("ack"), human("and what about the refund ledger")]
    b, out, ctx, _ = call(layer, grown, T0 + 7200 + 9000, cfg=NO_RESTORE)
    assert ctx.reason == "pruned" and ctx.phase == "decide"
    assert ip.validate_messages(out["messages"]) is None


def test_the_callers_body_and_messages_are_never_mutated():
    layer, msgs, _ = decided()
    snapshot = flat(msgs)
    b = body(msgs)
    layer.pre_forward(b, session="s1", env=ON, now=T0 + 7260, cfg=NO_RESTORE)
    assert flat(msgs) == snapshot and b["messages"] is msgs


# --------------------------------------------------------------------------- the accounting and what is stored


def test_the_net_estimate_weights_removed_tokens_by_how_this_response_billed_them():
    ctx = ip.PruneCtx(ip.default(), "on", True, "s", "pruned", "decide", 10000, 400)
    net = 9600
    assert ip.net_estimate(ctx, {"cache_create_5m": 5, "cache_read": 1})[1] == round(net * 1.25)
    assert ip.net_estimate(ctx, {"cache_create_1h": 5, "cache_create_5m": 0})[1] == round(net * 2.0)
    assert ip.net_estimate(ctx, {"cache_read": 0, "cache_create_5m": 0, "cache_create_1h": 0})[1] == net
    replay = ip.PruneCtx(ip.default(), "on", True, "s", "replayed", "replay", 10000, 400)
    assert ip.net_estimate(replay, {"cache_read": 70000})[1] == round(net * 0.1)
    assert ip.net_estimate(replay, {"cache_read": 0, "cache_create_5m": 0})[1] == net


@pytest.mark.parametrize("usage", [{}, {"cache_read": None}, {"cache_read": True}, {"cache_read": -4}])
def test_an_unreported_or_malformed_usage_is_unknown_not_zero(usage):
    ctx = ip.PruneCtx(ip.default(), "on", True, "s", "pruned", "decide", 10000, 400)
    assert ip.net_estimate(ctx, usage)[1] is None


def test_post_usage_records_an_estimate_only_for_a_request_that_was_changed():
    layer, msgs, _ = decided()
    sink = lk.MemorySink()
    b, out, ctx, _ = call(layer, msgs + [reply("a"), human("more refund ledger")], T0 + 7260, cfg=NO_RESTORE)
    layer.post_usage(ctx, {"cache_read": 9000, "cache_create_5m": 100, "input_tokens": 3}, sink=sink)
    ev = last_event(sink)
    assert ev.action == "observe" and ev.applied and ev.est_tokens_avoided == round((ctx.removed_tokens_est - ctx.digest_tokens_est) * 0.1)
    assert "characters / 4" in ev.est_basis and ev.observed["cache_read"] == 9000
    shadow_layer = ip.PruneLayer()
    _, _, sctx, _ = cold_pair(shadow_layer, msgs, env=SHADOW)
    s2 = lk.MemorySink()
    shadow_layer.post_usage(sctx, {"cache_read": 0, "cache_create_5m": 9000}, sink=s2)
    sev = last_event(s2)
    assert sev.est_tokens_avoided is None and sev.est_basis is None and not sev.applied
    assert sev.detail["would_remove_tokens_est"] > 0
    layer.post_usage(None, {}, sink=s2)
    layer.post_usage(ctx, "not a mapping", sink=s2)


def test_no_event_or_ledger_detail_carries_any_prompt_text():
    secret = "SENTINEL-4f9c-do-not-log"
    layer = ip.PruneLayer()
    msgs = story("The legacy payments API is off limits " + secret)
    msgs[6]["content"][0]["content"] += " " + secret                  # a tool result of a pruned exchange
    sink = lk.MemorySink()
    for t in (T0, T0 + 7200, T0 + 7260):
        b = body(msgs)
        _, ctx = layer.pre_forward(b, session="s1", sink=sink, env=ON, now=t, cfg=NO_RESTORE)
        layer.post_usage(ctx, {"cache_read": 1, "cache_create_5m": 1}, sink=sink)
    events = [e.to_dict() for e in sink.events]
    assert len(events) >= 5
    assert secret not in json.dumps(events, default=str)


def test_config_from_env_reads_the_documented_names_and_falls_back_on_bad_values():
    cfg = ip.config_from_env({"CHEAPER_PRUNE_THRESHOLD": "0.3", "CHEAPER_PRUNE_KEEP_RECENT": "6",
                              "CHEAPER_PRUNE_KEEP_PATHS": "ANY", "CHEAPER_PRUNE_W_ERROR": "0.5",
                              "CHEAPER_PRUNE_KEEP_FIRST": "off"})
    assert (cfg.threshold, cfg.keep_recent, cfg.keep_paths, cfg.weights.error, cfg.keep_first) == (0.3, 6, "any", 0.5, False)
    d = ip.config_from_env({})
    assert (d.threshold, d.keep_recent, d.keep_paths, d.min_history_tokens) == (0.15, 4, "human", 30000)
    bad = ip.config_from_env({"CHEAPER_PRUNE_THRESHOLD": "nope", "CHEAPER_PRUNE_KEEP_RECENT": "-3",
                              "CHEAPER_PRUNE_KEEP_PATHS": "everything", "CHEAPER_PRUNE_COLD_MARGIN_S": "x"})
    assert (bad.threshold, bad.keep_recent, bad.keep_paths, bad.cold_margin_s) == (0.15, 4, "human", 30.0)
    assert ip.config_from_env({"CHEAPER_PRUNE_THRESHOLD": "7"}).threshold == 0.15


# --------------------------------------------------------------------------- the scorer, pinned


def test_the_threshold_is_inclusive():
    msgs = story("The legacy payments API is off limits, sandbox keys only")
    at = ip.PruneConfig(**{**LOOSE.__dict__, "scorer": lambda ex, ov, w: 0.15})
    new, plan = ip.prune_messages(msgs, at)
    assert plan.reason == "nothing_to_prune" and plan.counts["kept_score"] == 5     # every candidate scores the threshold
    below = ip.PruneConfig(**{**LOOSE.__dict__, "scorer": lambda ex, ov, w: 0.1499})
    assert ip.prune_messages(msgs, below)[1].counts["pruned"] == 5


def test_an_open_task_raises_an_exchange_over_the_threshold():
    ids = itertools.count(1)
    msgs = exchange(ids, "Set up the repo layout", "kitchen", 1)
    msgs += exchange(ids, "plan the garden work", "garden", 1, close="TODO: wire the compost exporter")
    for _ in range(3):
        msgs += exchange(ids, "tell me more about the weather", "weather", 2, chars=3000)
    msgs += exchange(ids, "recent one", "music", 1) + exchange(ids, "recent two", "music", 1)
    msgs += [human("refactor the billing ledger refund")]
    kept, plan = ip.prune_messages(msgs, LOOSE)
    assert plan.counts["kept_score"] == 1 and "mulch" in flat(kept)                 # 0 overlap + 0.2 open task >= 0.15
    blind = ip.PruneConfig(**{**LOOSE.__dict__, "weights": ip.Weights(1.0, 0.2, 0.0)})
    assert "mulch" not in flat(ip.prune_messages(msgs, blind)[0])


def test_a_rare_shared_word_outweighs_a_common_one():
    df, q = {"rare": 1, "common": 8}, {"rare", "common"}
    assert ip.overlap_of(frozenset({"rare"}), q, df, 8) > ip.overlap_of(frozenset({"common"}), q, df, 8)
    assert ip.overlap_of(frozenset(), q, df, 8) == 0.0 and ip.overlap_of(frozenset(q), q, df, 8) == 1.0
    assert ip.overlap_of(frozenset({"rare"}), set(), df, 8) == 0.0


def test_the_request_is_read_from_the_human_turn_and_the_assistants_work_not_from_tool_results():
    msgs = story("The legacy payments API is off limits, sandbox keys only")
    msgs += [asst_use(["tzz"], "checking the ledger"), tool_res(["tzz"], filler("weather", 6000))]   # an open tool loop
    assert ip.validate_messages(msgs) is None
    new, plan = ip.prune_messages(msgs, LOOSE)
    assert plan.counts["pruned"] == 5 and "barometer" not in flat(new[:-2])     # a loud tool result must not make the weather relevant


def test_a_pruned_list_that_fails_validation_is_never_returned(monkeypatch):
    msgs = story("The legacy payments API is off limits, sandbox keys only")
    monkeypatch.setattr(ip, "apply_runs", lambda m, r: list(m)[1:])                 # starts with an assistant message
    new, plan = ip.prune_messages(msgs, LOOSE)
    assert new is msgs and plan.reason == "invariant_violation"


def test_a_replay_that_would_break_the_transcript_passes_the_original_through(monkeypatch):
    layer, msgs, _ = decided()
    monkeypatch.setattr(ip, "apply_runs", lambda m, r: list(m)[1:])
    b, out, ctx, _ = call(layer, msgs, T0 + 7260, cfg=NO_RESTORE)
    assert out is b and ctx.reason == "invariant_violation"


def test_a_tool_result_is_read_at_its_two_ends_only():
    big = "head_marker " + "filler " * 20000 + "buried_middle_marker " + "filler " * 20000 + " tail_marker"
    got = ip._texts(tool_res(["t"], big))
    assert len(got) == 1 and len(got[0]) <= ip.RESULT_HEAD + ip.RESULT_TAIL + 1
    assert "head_marker" in got[0] and "tail_marker" in got[0] and "buried_middle_marker" not in got[0]
    assert ip._texts(tool_res(["t"], "short result")) == ["short result"]
    assert ip._texts({"role": "assistant", "content": [text(big)]}) == [big]       # prose is clipped far later


def test_the_exchange_right_before_the_current_request_is_always_kept():
    msgs = story("The legacy payments API is off limits, sandbox keys only")
    zero = ip.PruneConfig(**{**LOOSE.__dict__, "keep_recent": 0})
    new, plan = ip.prune_messages(msgs, zero)
    assert plan.reason == "ok" and new[-1] is msgs[-1]               # the digest never rides on the current request
    assert plan.counts["kept_recent"] == 1 and ip.validate_messages(new) is None


def test_a_prune_decided_in_shadow_is_not_replayed_live_when_the_layer_is_switched_on():
    layer = ip.PruneLayer()
    msgs = story("Never call the legacy payments API")
    cold_pair(layer, msgs, env=SHADOW)                                  # decided and remembered, never sent
    b, out, ctx, _ = call(layer, msgs, T0 + 7260, env=ON)               # the cache still holds the FULL history
    assert out is b and ctx.reason == "memo_not_applied"
    b, out, ctx, _ = call(layer, msgs, T0 + 7260 + 9000, env=ON)        # the next cold call decides for real
    assert ctx.reason == "pruned" and ctx.applied and out is not b
    b, out, ctx, _ = call(layer, msgs, T0 + 7260 + 9060, env=ON)        # and that one IS replayed
    assert ctx.reason == "replayed" and ctx.applied


# --------------------------------------------------------------------------- the seam: shadow only, and measuring


def counters_of(sink, nth=-1):
    return sink.by_layer("prune")[nth].detail["counters"]


def test_the_seam_layer_reads_on_as_shadow_and_says_so():
    layer = ip.default()                                           # what more_layers calls
    msgs = story("Never call the legacy payments API")
    b, out, ctx, sink = cold_pair(layer, msgs, env=ON)
    assert out is b and not ctx.applied and ctx.reason == "pruned"
    ev = last_event(sink)
    assert ev.mode == "shadow" and ev.action == "shadow" and ev.detail["on_ignored"] is True
    assert counters_of(sink)["on_ignored"] == 1
    b2, out2, ctx2, _ = call(layer, msgs, T0 + 7260, env=ON)       # and the replay is shadow too
    assert out2 is b2 and ctx2.reason == "replayed"


def test_a_history_over_the_size_cap_is_left_alone_and_counted():
    msgs = story("The legacy payments API is off limits, sandbox keys only")
    cfg = ip.PruneConfig(**{**LOOSE.__dict__, "max_history_tokens": 100})
    new, plan = ip.prune_messages(msgs, cfg)
    assert new is msgs and plan.reason == "too_large" and plan.history_tokens_est > 100
    assert ip.config_from_env({"CHEAPER_PRUNE_MAX_HISTORY_TOKENS": "1"}).max_history_tokens == 600000   # below its floor


def test_a_cold_decision_counts_the_history_it_saw_and_what_it_would_remove():
    layer = ip.PruneLayer()
    msgs = story("Never call the legacy payments API")
    b, out, ctx, sink = cold_pair(layer, msgs, env=SHADOW)
    c = counters_of(sink)
    assert c["cold_decisions"] == 1 and c["decisions_that_prune"] == 1 and c["requests"] == 1
    assert c["exchanges_sum"] == 9 and c["pruned_exchanges_sum"] == 4
    assert (c["kept_first_sum"], c["kept_recent_sum"], c["kept_directive_sum"]) == (1, 2, 1)
    assert c["history_tokens_est_sum"] > c["would_remove_tokens_est_sum"] > 0
    assert all(isinstance(v, int) and not isinstance(v, bool) for v in c.values())
    _, _, _, sink2 = call(layer, msgs, T0 + 7260, env=SHADOW)
    c2 = counters_of(sink2)
    assert c2["replays"] == 1 and c2["replay_would_remove_tokens_est_sum"] == c["would_remove_tokens_est_sum"]


def test_shadow_measures_what_a_thinking_request_would_have_pruned_and_changes_nothing():
    layer = ip.PruneLayer()
    msgs = story("The legacy payments API is off limits, sandbox keys only")
    call(layer, msgs, T0, env=SHADOW)
    think = {"thinking": {"type": "enabled", "budget_tokens": 1024}}
    b, out, ctx, sink = call(layer, msgs, T0 + 7200, env=SHADOW, **think)
    assert out is b and ctx.reason == "thinking_requested"
    c = counters_of(sink)
    assert c["blocked.thinking_requested.cold"] == 1
    assert c["blocked.thinking_requested.would_remove_tokens_est_sum"] > 0
    assert c["blocked.thinking_requested.history_tokens_est_sum"] > 0 and c["blocked.thinking_requested.pruned_exchanges_sum"] == 5
    warm = call(layer, msgs, T0 + 7230, env=SHADOW, **think)[3]                 # a warm blocked request is not measured
    assert not any(k.startswith("blocked.") for k in counters_of(warm))
    live = ip.PruneLayer()                                                       # a live layer does not measure either
    call(live, msgs, T0, env=ON)
    assert "blocked" not in last_event(call(live, msgs, T0 + 7200, env=ON, **think)[3]).detail


def test_the_clock_is_checked_against_what_the_provider_read_on_an_unchanged_request():
    layer = ip.PruneLayer()
    msgs = story("Never call the legacy payments API")
    for usage, verdict in (({"cache_read": 0, "cache_create_5m": 9000}, "cold"), ({"cache_read": 1}, "cold"),
                           ({"cache_read": 10 ** 7}, "alive")):
        sink = lk.MemorySink()
        _, _, ctx, _ = cold_pair(ip.PruneLayer(), msgs, env=SHADOW)
        ctx.layer.post_usage(ctx, usage, sink=sink)
        ev = last_event(sink)
        assert ev.detail["clock_check"] == verdict, (usage, ev.detail)
        assert ev.detail["counters"].get("clock.history_alive", 0) == (verdict == "alive")
        assert ev.detail["counters"]["clock.checked"] == 1
    sink = lk.MemorySink()
    layer.post_usage(None, {}, sink=sink)
    assert sink.events == []
