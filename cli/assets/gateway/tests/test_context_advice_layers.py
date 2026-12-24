"""Tests for the eleven advisory context-block scorers and their shared engine (context_advice.py).

Every fixture is built from words whose density and references are known by construction (see `words`,
`DENSE`, `MID`), so each expected mark is derived by hand, not copied from the module's output. For each layer:
the block its own criterion selects is marked, the look-alike that fails exactly one criterion is not, the
keep-set is never marked, the body comes back untouched, and shadow, on and off behave through `pre_forward`.
No pytest fixtures are used, so a plain stub runner can call every test_ function.
"""

import copy
import json

import age_compress as m_age_compress
import age_density_drop as m_add
import context_advice as ca
import density_sum as m_density_sum
import eviction_predict as m_evict
import freq_compress as m_freq_compress
import freq_reorder as m_freq_reorder
import layer_kit as lk
import msg_reorder as m_msg_reorder
import preflight_budget as m_preflight
import recency_reorder as m_recency
import sim_merge as m_sim
import window_slide as m_window

ALL = (m_add, m_recency, m_density_sum, m_age_compress, m_window, m_freq_reorder, m_msg_reorder,
       m_freq_compress, m_sim, m_evict, m_preflight)
MODEL = "claude-sonnet-5-5"


def H(t):
    return {"role": "user", "content": t}


def A(t):
    return {"role": "assistant", "content": t}


def body(msgs, system=None, tools=None, model=MODEL):
    b = {"model": model, "max_tokens": 64, "messages": msgs}
    if system is not None:
        b["system"] = system
    if tools:
        b["tools"] = tools
    return b


def words(prefix, n):
    """n distinct words of 6 characters: 2.0 estimated tokens per distinct word (density 2.0)."""
    return " ".join("%s%03d" % (prefix, i) for i in range(n))


DENSE = "queue stalled retry backoff refused worker " * 40      # 6 distinct words, ~490 tokens: density ~80
MID = (words("mod", 10) + " ") * 3                               # 10 distinct, 30 words: density 6.0, 60 tokens
PROSE = words("pro", 45)                                         # 45 distinct words, ~90 tokens, density 2.0


def convo(old, n_turns=6, recent=None, mention=None, tail=None):
    """Human turn 1, `old` as the assistant reply of turn 1, then n_turns-1 further turns of unrelated prose.
    `recent` replaces the last assistant reply, `mention` is appended to the turn-3 reply."""
    msgs = [H("start the audit of the intake service"), A(old)]
    for k in range(2, n_turns + 1):
        msgs.append(H("topic %d question about %s" % (k, words("qq%d" % k, 3))))
        if k < n_turns:
            ans = words("ans%d" % k, 30)
            if recent and k == n_turns - 1:
                ans = recent
            if mention and k == 3:
                ans += " " + mention
            msgs.append(A(ans))
    if tail:
        msgs.extend(tail)
    return body(msgs)


def run(mod, b, mode="shadow", env=None, **kw):
    e = {"CHEAPER_LAYER_" + mod.LAYER.upper(): mode}
    e.update(env or {})
    sink = lk.MemorySink()
    out, ctx = mod.pre_forward(b, headers=None, session="s", sink=sink, env=e, **kw)
    return out, ctx, sink


def marks(ctx):
    return {i: (a, r) for i, a, r in ctx.advice.marked}


def at(b, needle):
    blocks, why = ca.split_blocks(b, allow_system=True)
    assert blocks, why
    hit = [x.index for x in blocks if needle in x.text]
    assert hit, needle
    return hit[0]


# ------------------------------------------------------------------------------ engine
def test_reference_detector_identifier_and_rare_word_overlap():
    msgs = [H("begin work now"), A("edit parse_tokens_fn carefully"), H("zebrafish quokkas migrate"), A("fine"),
            H("again parse_tokens_fn plus zebrafish quokkas")]
    blocks, _ = ca.split_blocks(body(msgs))
    x, y = blocks[at(body(msgs), "edit parse_tokens_fn")], blocks[at(body(msgs), "zebrafish quokkas migrate")]
    assert x.ref_count == 1 and x.last_ref_turn == 3 and x.age == 0      # an identifier is enough
    assert y.ref_count == 1 and y.last_ref_turn == 3                      # two rare words are enough
    msgs[-1] = H("again plus zebrafish only")
    blocks, _ = ca.split_blocks(body(msgs))
    assert blocks[at(body(msgs), "zebrafish quokkas migrate")].ref_count == 0   # one shared word is not


def test_reference_detector_is_deterministic():
    b = convo(DENSE, mention="see parse_tokens_fn")
    one, _ = ca.split_blocks(b)
    two, _ = ca.split_blocks(copy.deepcopy(b))
    assert [(x.age, x.ref_count, x.last_ref_turn, x.protected) for x in one] == \
           [(x.age, x.ref_count, x.last_ref_turn, x.protected) for x in two]
    assert len(one) >= 10


def test_age_is_turns_since_last_reference_not_since_written():
    b = convo(DENSE + " parse_tokens_fn", mention="see parse_tokens_fn")
    blocks, _ = ca.split_blocks(b)
    old = blocks[at(b, "queue stalled")]
    assert old.turn == 1 and old.last_ref_turn == 3 and old.age == 3       # referenced at turn 3, now turn 6
    plain, _ = ca.split_blocks(convo(DENSE))
    assert plain[at(convo(DENSE), "queue stalled")].age == 5


def test_keep_set_reasons():
    blk = lambda t, **kw: dict({"type": "text", "text": DENSE + t}, **kw)
    msgs = [H("start the audit"),
            {"role": "assistant", "content": [blk(" ctl"), blk(" cache", cache_control={"type": "ephemeral"}),
                                              blk(" [keep] marker"), blk(" TODO later"),
                                              blk(" Traceback (most recent call last)"),
                                              {"type": "tool_use", "id": "u9", "name": "Read", "input": {"p": "a"}}]},
            H(DENSE + " always do this"), A("fine"), H("last question please")]
    b = body(msgs, system="You are a careful assistant of the intake team.")
    blocks, _ = ca.split_blocks(b)
    key = lambda x: x.text[len(DENSE):].split()[0]
    why = {key(x): x.protected for x in blocks if x.text.startswith(DENSE)}
    assert why["ctl"] == ""
    assert why["cache"] == "cache_control" and why["[keep]"] == "required"
    assert why["TODO"] == "open_item" and why["Traceback"] == "error" and why["always"] == "directive"
    assert blocks[0].protected == "system" and blocks[-1].protected == "current_turn"
    assert [x.protected for x in blocks if x.kind == "tool_use"] == ["unresolved_tool"]
    out, ctx, _ = run(m_add, b, env={"CHEAPER_AGE_DENSITY_DROP_MIN_AGE": "1"})
    got = {key(blocks[i]) for i in marks(ctx)}
    assert "ctl" in got and len(got) == 1                                  # the control is marked, no keep-set block is


def test_tool_pair_is_protected_together_and_marked_together():
    res = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "u1", "content": DENSE + " Error: boom"}]}
    use = {"role": "assistant", "content": [{"type": "tool_use", "id": "u1", "name": "Read", "input": {"p": "a"}}]}
    blocks, _ = ca.split_blocks(body([H("start the audit"), use, res, A("ok"), H("next please")]))
    assert [x.protected for x in blocks if x.kind in ("tool_use", "tool_result")] == ["tool_pair", "error"]
    ok = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "u1", "content": DENSE}]}
    b = body([H("start the audit"), use, ok, A("ok")] + convo("x").get("messages")[2:])
    _, ctx, _ = run(m_add, b, env={"CHEAPER_AGE_DENSITY_DROP_MIN_AGE": "1"})
    kinds = {i: a for i, (a, _) in marks(ctx).items()}
    use_i, res_i = at(b, "Read"), at(b, "queue stalled")
    assert res_i in kinds and use_i in kinds                                # both halves, or neither


# ------------------------------------------------------------------------------ age_density_drop
def test_add_marks_old_dense_unreferenced_block_only():
    b = convo(DENSE)
    _, ctx, _ = run(m_add, b)
    old = at(b, "queue stalled")
    assert marks(ctx)[old][0] == "drop"                                     # age 5, density ~80, unreferenced
    assert [a for _, (a, _) in marks(ctx).items()] == ["drop"]              # nothing else is marked
    _, ctx, _ = run(m_add, convo(PROSE))
    assert marks(ctx) == {}                                                 # old but low-density: not marked
    _, ctx, _ = run(m_add, convo(PROSE, recent=DENSE))
    assert marks(ctx) == {}                                                 # dense but recent (age 1): not marked


def test_add_leaves_referenced_block_alone():
    env = {"CHEAPER_AGE_DENSITY_DROP_MIN_AGE": "1"}
    text = DENSE + " parse_tokens_fn"
    _, ctx, _ = run(m_add, convo(text), env=env)
    assert at(convo(text), "queue stalled") in marks(ctx)                   # control: marked when unreferenced
    b = convo(text, mention="see parse_tokens_fn")
    _, ctx, _ = run(m_add, b, env=env)
    assert at(b, "queue stalled") not in marks(ctx)                         # a later turn refers to it


def test_add_summarizes_moderate_density():
    b = convo(MID + " " + words("zz", 20))
    blocks, _ = ca.split_blocks(b)
    x = blocks[at(b, "mod000")]
    assert 3.0 <= x.density < 6.0 and x.tokens >= 40, (x.density, x.tokens)
    _, ctx, _ = run(m_add, b)
    assert marks(ctx)[x.index][0] == "summarize"


# ------------------------------------------------------------------------------ age_compress
def test_age_compress_marks_block_unreferenced_for_six_turns():
    b = convo(PROSE, n_turns=8)
    _, ctx, _ = run(m_age_compress, b)
    i = at(b, "pro000")
    assert marks(ctx)[i][0] == "compress"
    assert ctx.advice.saved_estimate == int(ca.est_tokens(len(PROSE)) * 0.5) or ctx.advice.saved_estimate > 0
    other = [j for j in marks(ctx) if j != i]
    assert all(ca.split_blocks(b)[0][j].age >= 6 for j in other)           # only blocks of age 6 or more


def test_age_compress_leaves_recent_and_short_blocks():
    _, ctx, _ = run(m_age_compress, convo(PROSE, n_turns=6))
    assert at(convo(PROSE, 6), "pro000") not in marks(ctx)                  # age 5: under the threshold
    _, ctx, _ = run(m_age_compress, convo("short note here", n_turns=8))
    assert at(convo("short note here", 8), "short note") not in marks(ctx)  # old but 4 tokens: under 80
    _, ctx, _ = run(m_age_compress, convo(PROSE, n_turns=8), env={"CHEAPER_AGE_COMPRESS_MIN_AGE": "30"})
    assert marks(ctx) == {}                                                 # the placeholder is configurable


# ------------------------------------------------------------------------------ density_sum
def test_density_sum_marks_dense_block_nobody_refers_to():
    b = convo(MID)
    blocks, _ = ca.split_blocks(b)
    x = blocks[at(b, "mod000")]
    assert abs(x.density - 6.0) < 0.5 and x.ref_count == 0, (x.density, x.ref_count)
    _, ctx, _ = run(m_density_sum, b)
    assert marks(ctx)[x.index][0] == "summarize"                            # 6.0 / 0.25 = 24 >= 12
    _, ctx, _ = run(m_density_sum, convo(PROSE))
    assert marks(ctx) == {}                                                 # density 2.0 / 0.25 = 8 < 12


def test_density_sum_spares_a_dense_block_that_keeps_being_referenced():
    msgs = [H("start the audit"), A(MID + " parse_tokens_fn")]
    for k in range(2, 6):
        msgs += [H("topic %d about %s" % (k, words("qq%d" % k, 3))), A("see parse_tokens_fn " + words("a%d" % k, 5))]
    msgs.append(H("last question about " + words("zz", 3)))
    b = body(msgs)
    blocks, _ = ca.split_blocks(b)
    x = blocks[at(b, "mod000")]
    assert x.ref_count >= 3 and x.age <= 1, (x.ref_count, x.age)
    _, ctx, _ = run(m_density_sum, b)
    assert x.index not in marks(ctx)                                        # density 6 / rate >= 0.75 < 12
    plain = convo(MID + " parse_tokens_fn")
    _, ctx, _ = run(m_density_sum, plain)
    assert at(plain, "mod000") in marks(ctx)                                # control: same block, unreferenced


# ------------------------------------------------------------------------------ recency_reorder
def pool_body(ask, b_first=""):
    t = lambda x: {"type": "text", "text": x}
    docs = [t(words("aaa", 30)), t(b_first + words("bbb", 30)), t(words("ccc", 30))]
    return body([H("begin work now"), A("ok"), {"role": "user", "content": docs}, A("noted"), H(ask)])


def test_recency_reorder_puts_the_most_recently_referenced_block_first():
    b = pool_body("review bbb000 bbb001 bbb002")
    _, ctx, _ = run(m_recency, b)
    a_, b_, c_ = at(b, "aaa000"), at(b, "bbb000"), at(b, "ccc000")
    assert set(marks(ctx)) == {a_, b_} and marks(ctx)[b_][0] == "reorder"   # B moves up, A moves down, C stays
    assert ctx.advice.detail["order"] == [b_, a_, c_] and ctx.advice.detail["original_order_kept"] is True
    _, ctx, _ = run(m_recency, pool_body("review nothing in particular"))
    assert marks(ctx) == {}                                                 # no reference signal: no reorder


def test_recency_reorder_never_moves_a_position_sensitive_block():
    b = pool_body("review bbb000 bbb001 bbb002", b_first="1) ")
    _, ctx, _ = run(m_recency, b)
    assert at(b, "bbb000") not in marks(ctx) and marks(ctx) == {}           # an ordered step stays where it is


# ------------------------------------------------------------------------------ sim_merge
def sim_body(x, y, filler=None):
    t = lambda v: {"type": "text", "text": v}
    docs = [t(x)] + ([t(filler)] if filler else []) + [t(y)]
    return body([H("begin work now"), A("ok"), {"role": "user", "content": docs}, A("noted"), H("last question")])


def test_sim_merge_merges_adjacent_similar_blocks_when_it_saves_enough():
    x = words("sim", 60)
    y = x[:-6] + "other0"
    b = sim_body(x, y)
    _, ctx, _ = run(m_sim, b)
    assert marks(ctx) == {at(b, "other0"): ("merge", "into=%d sim=0.97" % at(b, "sim000"))}
    assert ctx.advice.saved_estimate >= 50
    _, ctx, _ = run(m_sim, sim_body(x, words("oth", 60)))
    assert marks(ctx) == {}                                                 # not similar
    _, ctx, _ = run(m_sim, sim_body(x, y, filler=words("fil", 12)))
    assert marks(ctx) == {}                                                 # not adjacent


def test_sim_merge_skips_a_merge_that_would_save_under_fifty_tokens():
    x = words("sim", 25)
    _, ctx, _ = run(m_sim, sim_body(x, x[:-6] + "other0"))
    assert marks(ctx) == {} and ctx.advice.detail["skipped_under_min_save"] == 1


# ------------------------------------------------------------------------------ window_slide
def slide_body(model=MODEL):
    msgs = [H("start the audit"), A(words("rel", 100)), H("topic two about " + words("qq2", 3)),
            A(words("irr", 200)), H("topic three about " + words("qq3", 3)), A(words("fil", 100)),
            H("explain rel000 rel001 rel002")]
    return body(msgs, model=model)


def test_window_slide_drops_the_old_irrelevant_block_near_capacity():
    b = slide_body()
    _, ctx, _ = run(m_window, b, prices={MODEL: 1000})
    irr = at(b, "irr000")
    assert marks(ctx) == {irr: ("drop", marks(ctx)[irr][1])}                # only the irrelevant block, not "rel"
    assert ctx.advice.detail["fill"] >= 0.8 and ctx.advice.saved_estimate >= ctx.advice.detail["need"]


def test_window_slide_stands_down_under_capacity_and_for_an_unknown_model():
    _, ctx, sink = run(m_window, slide_body(), prices={MODEL: 100000})
    assert marks(ctx) == {} and sink.events[0].action == "skip:under_capacity"
    _, ctx, sink = run(m_window, slide_body("mystery-model-9"))
    assert sink.events[0].action == "skip:unknown_model"
    _, ctx, _ = run(m_window, slide_body("mystery-model-9"), env={"CHEAPER_WINDOW_SLIDE_SOFT_TOKENS": "1000"})
    assert at(slide_body(), "irr000") in marks(ctx)                         # the owner can name the threshold


# ------------------------------------------------------------------------------ history layers
def provider(want, rates, n=100):
    """A history provider answering only `want`; `rates` maps a block sha to its rate."""
    def fn(kind, key):
        r = rates.get(key.rsplit(":", 1)[-1]) if kind == want else None
        return None if r is None else {"n": n, "rate": r}
    return fn


def seg_body(first=""):
    segs = [{"type": "text", "text": first + words("sa", 30)}, {"type": "text", "text": words("sb", 30)},
            {"type": "text", "text": words("sc", 30)}]
    return body([H("begin work now"), A("ok"), H("last question")], system=segs), [s["text"] for s in segs]


def test_freq_reorder_orders_system_segments_by_logged_reference_rate():
    b, texts = seg_body()
    rates = {ca.sha12(texts[0]): 0.1, ca.sha12(texts[1]): 0.9, ca.sha12(texts[2]): 0.5}
    _, ctx, _ = run(m_freq_reorder, b, history_provider=provider("ref_rate", rates))
    assert set(marks(ctx)) == {0, 1, 2} and ctx.advice.detail["order"] == [1, 2, 0]
    assert ctx.advice.detail["original_order_kept"] is True
    _, ctx, sink = run(m_freq_reorder, b)
    assert sink.events[0].action == "skip:no_history" and marks(ctx) == {}  # no provider: no invented number
    _, ctx, sink = run(m_freq_reorder, b, history_provider=provider("ref_rate", rates, n=5))
    assert sink.events[0].action == "skip:history_too_small"


def test_freq_reorder_reads_a_system_string_as_segments_and_spares_ordered_steps():
    para = [words("pa", 30), words("pb", 30), words("pc", 30)]
    b = body([H("begin work now"), A("ok"), H("last question")], system="\n\n".join(para))
    rates = {ca.sha12(para[0]): 0.1, ca.sha12(para[1]): 0.7, ca.sha12(para[2]): 0.9}
    _, ctx, _ = run(m_freq_reorder, b, history_provider=provider("ref_rate", rates))
    assert ctx.advice.detail["order"] == [2, 1, 0] and set(marks(ctx)) == {0, 2}
    b, texts = seg_body("1. ")
    rates = {ca.sha12(t): r for t, r in zip(texts, (0.9, 0.1, 0.5))}
    _, ctx, _ = run(m_freq_reorder, b, history_provider=provider("ref_rate", rates))
    assert 0 not in marks(ctx) and ctx.advice.detail["order"] == [2, 1]     # the "1." segment never moves


def test_msg_reorder_uses_relevance_not_reference_rate():
    b, texts = seg_body()
    rates = {ca.sha12(texts[0]): 0.2, ca.sha12(texts[1]): 0.3, ca.sha12(texts[2]): 0.8}
    _, ctx, sink = run(m_msg_reorder, b, history_provider=provider("ref_rate", rates))
    assert sink.events[0].action == "skip:no_history"                       # wrong kind of history is no history
    _, ctx, _ = run(m_msg_reorder, b, history_provider=provider("relevance", rates))
    assert ctx.advice.detail["order"] == [2, 1, 0] and set(marks(ctx)) == {0, 2}


def test_freq_compress_marks_only_blocks_with_a_low_logged_rate():
    b = convo(PROSE)
    i, sha = at(b, "pro000"), ca.sha12(PROSE)
    _, ctx, _ = run(m_freq_compress, b, history_provider=provider("ref_rate", {sha: 0.01}))
    assert marks(ctx) == {i: ("compress", "rate=0.01")}
    _, ctx, _ = run(m_freq_compress, b, history_provider=provider("ref_rate", {sha: 0.9}))
    assert marks(ctx) == {}                                                 # often referenced: left alone
    _, ctx, sink = run(m_freq_compress, b)
    assert sink.events[0].action == "skip:no_history"


def test_eviction_predict_evicts_low_rate_blocks_unreferenced_for_three_turns():
    b = convo(PROSE)
    i, sha = at(b, "pro000"), ca.sha12(PROSE)
    for rate, want in ((0.01, "evict"), (0.04, "summarize")):
        _, ctx, _ = run(m_evict, b, history_provider=provider("ref_rate", {sha: rate}))
        assert marks(ctx)[i][0] == want
    _, ctx, _ = run(m_evict, b, history_provider=provider("ref_rate", {sha: 0.5}))
    assert marks(ctx) == {}                                                 # a likely-to-be-referenced block stays
    young = convo(PROSE, n_turns=3)
    _, ctx, sink = run(m_evict, young, history_provider=provider("ref_rate", {sha: 0.01}))
    assert marks(ctx) == {} and sink.events[0].action.startswith("skip:")   # age 2 is under 3 turns
    _, ctx, sink = run(m_evict, b)
    assert sink.events[0].action == "skip:no_history"


# ------------------------------------------------------------------------------ preflight_budget
def test_preflight_budget_drops_lowest_priority_blocks_to_get_under_the_threshold():
    b = slide_body()
    _, ctx, _ = run(m_preflight, b, prices={MODEL: 500})
    d = ctx.advice.detail
    assert d["estimated_tokens"] > 500 and d["still_over"] is False
    assert set(marks(ctx)) == {at(b, "irr000")}                            # unreferenced and oldest goes first
    assert ctx.advice.saved_estimate >= d["over_by"]


def test_preflight_budget_never_marks_a_required_block_even_when_still_over():
    b = slide_body()
    b["messages"][3]["content"] += " [keep] contract"
    _, ctx, _ = run(m_preflight, b, prices={MODEL: 500})
    assert at(b, "irr000") not in marks(ctx) and ctx.advice.detail["still_over"] is False
    _, ctx, _ = run(m_preflight, b, prices={MODEL: 100})
    d = ctx.advice.detail
    assert d["still_over"] is True and d["shortfall"] > 0 and d["protected_tokens"] > 0
    assert at(b, "irr000") not in marks(ctx) and at(b, "explain rel000") not in marks(ctx)


def test_preflight_budget_counts_the_tool_schema_and_stands_down_when_it_cannot_decide():
    tools = [{"name": "t%d" % i, "description": words("td%d" % i, 40), "input_schema": {"type": "object"}}
             for i in range(5)]
    plain = run(m_preflight, slide_body(), prices={MODEL: 500})[1].advice.detail["estimated_tokens"]
    with_tools = slide_body()
    with_tools["tools"] = tools
    assert run(m_preflight, with_tools, prices={MODEL: 500})[1].advice.detail["estimated_tokens"] > plain + 200
    _, ctx, sink = run(m_preflight, slide_body(), prices={MODEL: 100000})
    assert sink.events[0].action == "skip:under_threshold" and marks(ctx) == {}
    _, ctx, sink = run(m_preflight, slide_body("mystery-model-9"))
    assert sink.events[0].action == "skip:unknown_model"


def test_soft_limit_reads_model_prices_json():
    assert ca.soft_limit("claude-haiku-5-5") == 100000
    assert ca.soft_limit("claude-haiku-5-5-20260101") == 100000             # a dated id maps to its model
    assert ca.soft_limit("mystery-model-9") is None and ca.soft_limit("") is None
    assert ca.soft_limit("mystery-model-9", {"mystery-model-9": 7}) == 7


# ------------------------------------------------------------------------------ every layer
RICH = slide_body()
ANY = provider("ref_rate", {})


def every(mode):
    everything = lambda kind, key: {"n": 100, "rate": 0.01}
    for mod in ALL:
        snap = copy.deepcopy(RICH)
        out, ctx, sink = run(mod, RICH, mode=mode, history_provider=everything, prices={MODEL: 500})
        yield mod, snap, out, ctx, sink


def test_every_layer_returns_the_callers_own_body_untouched():
    for mode in ("shadow", "on"):
        for mod, snap, out, ctx, sink in every(mode):
            assert out is RICH and RICH == snap, mod.LAYER
            assert ctx.applied is False and sink.events and sink.events[0].applied is False, mod.LAYER


def test_every_layer_is_free_when_off_and_records_nothing():
    for mod in ALL:
        out, ctx, sink = run(mod, RICH, mode="off")
        assert out is RICH and ctx is None and sink.events == [], mod.LAYER


def test_shadow_and_on_record_the_same_advice_with_distinct_actions():
    b = convo(DENSE)
    _, c1, s1 = run(m_add, b, mode="shadow")
    _, c2, s2 = run(m_add, b, mode="on")
    e1, e2 = s1.events[0], s2.events[0]
    assert (e1.action, e2.action) == ("shadow", "advise") and marks(c1) == marks(c2)
    assert e1.est_tokens_avoided and e1.est_tokens_avoided == e2.est_tokens_avoided
    assert e1.est_basis == ca.BASIS and e1.detail["marked"] == 1 and e1.detail["thresholds"] == "placeholder"
    assert e1.detail["by_action"] == {"drop": 1} and e1.overhead_ms is not None
    assert "queue stalled" not in json.dumps(e1.to_dict())                  # sizes and counts only, never text


def test_kill_switches_literal_header_and_foreign_shapes():
    b = convo(DENSE)
    e = {"CHEAPER_LAYER_AGE_DENSITY_DROP": "on"}
    assert m_add.pre_forward(b, headers={"x-cheaper-layers-off": "age_density_drop"}, env=e)[1] is None
    assert m_add.pre_forward(b, env=dict(e, CHEAPER_LAYERS_DISABLE="1"))[1] is None
    sink = lk.MemorySink()
    m_add.pre_forward(b, headers={"x-cheaper-literal": "1"}, sink=sink, env=e)
    m_add.pre_forward(b, provider="openai", sink=sink, env=e)
    m_add.pre_forward({"model": MODEL, "messages": "bad"}, sink=sink, env=e)
    assert [x.action for x in sink.events] == ["skip:literal", "skip:provider_or_shape", "skip:provider_or_shape"]


def test_engine_refuses_marks_on_keep_set_blocks_bad_indexes_and_bad_actions():
    b = convo(DENSE)
    blocks, _ = ca.split_blocks(b)
    cur = [x.index for x in blocks if x.protected == "current_turn"][0]
    old = at(b, "queue stalled")
    bad = lambda blocks, cfg: ca.Advice([(cur, "drop", "x"), (999, "drop", "x"), (old, "explode", "x"),
                                         (old, "drop", "ok"), (old, "drop", "dup")], 50)
    layer = ca.AdviceLayer("age_compress", bad)
    adv, detail = layer.advise(b, env={})
    assert [m[0] for m in adv.marked] == [old] and detail["refused"] == {"protected": 1, "invalid": 3}


def test_a_request_with_too_many_blocks_is_skipped_whole():
    msgs = [H("start now")] + [A("note %d" % i) if i % 2 == 0 else H("ask %d" % i) for i in range(450)]
    sink = lk.MemorySink()
    out, ctx = m_add.pre_forward(body(msgs), sink=sink, env={"CHEAPER_LAYER_AGE_DENSITY_DROP": "shadow"})
    assert sink.events[0].action == "skip:too_many_blocks" and marks(ctx) == {}


def test_history_provider_default_is_no_data_and_can_be_installed():
    assert ca._HISTORY is None
    ca.set_history_provider(lambda kind, key: {"n": 100, "rate": 0.01})
    try:
        _, ctx, _ = run(m_freq_compress, convo(PROSE))
        assert marks(ctx)
    finally:
        ca.set_history_provider(None)
    _, ctx, sink = run(m_freq_compress, convo(PROSE))
    assert sink.events[0].action == "skip:no_history"


def test_the_eleven_layers_are_registered_once_in_the_catalog_with_docs():
    import os
    import layer_catalog as lc
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
    for mod in ALL:
        row = lc.BY_ID[mod.LAYER]
        assert lk.LAYERS.count(mod.LAYER) == 1 and lc.NAMES.count(mod.LAYER) == 1
        assert row["kind"] == "advise" and row["group"] == "Context"
        assert os.path.exists(os.path.join(root, row["doc"])), row["doc"]
