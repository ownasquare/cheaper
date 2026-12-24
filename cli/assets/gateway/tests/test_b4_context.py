"""Tests for the Batch 4 CONTEXT advisory layers (34 layers; modules, rows and docs landed with this file).

NOT YET RUN: the owner ordered every layer implemented first and tested last. Every fixture is built from words
whose density, age and references are known by construction (DENSE, PROSE45, PROSE80, conv), so each expected
mark was derived by hand, not copied from a module output. For each layer: the block its own criterion selects
is marked, a recently or often used block is not, keep-set blocks are never marked, the request comes back
byte-identical, and off / shadow / on behave through pre_forward. No pytest fixtures: a plain runner can call
every test_ function.
"""

import copy
import json
import string

import context_advice as ca
import layer_kit as lk
import rows_b4_context as rc
import size_sum as m_size_sum
import last_access_evict as m_last_access_evict
import last_access_sum as m_last_access_sum
import last_access_compress as m_last_access_compress
import last_access_drop as m_last_access_drop
import cost_drop as m_cost_drop
import zero_ref_drop as m_zero_ref_drop
import freq_compress2 as m_freq_compress2
import unusedfield_drop as m_unusedfield_drop
import fieldentropy_truncate as m_fieldentropy_truncate
import toolerror_cache as m_toolerror_cache
import density_value_trunc as m_density_value_trunc
import sys_drop as m_sys_drop
import lowfreq_drop as m_lowfreq_drop
import lowdensity_drop as m_lowdensity_drop
import sys_reorder as m_sys_reorder
import recency_reorder2 as m_recency_reorder2
import freq_reorder2 as m_freq_reorder2
import recency_freq_reorder as m_recency_freq_reorder
import dependency_reorder as m_dependency_reorder
import density_reorder as m_density_reorder
import toolref_reorder as m_toolref_reorder
import density_recency_reorder as m_density_recency_reorder
import freq_tokencount_reorder as m_freq_tokencount_reorder
import freq_recency_reorder as m_freq_recency_reorder
import toolref_trunc as m_toolref_trunc
import toolref_compress as m_toolref_compress
import lowtoolref_drop as m_lowtoolref_drop
import density_recency_age_drop as m_density_recency_age_drop
import tool_density_age_drop as m_tool_density_age_drop
import freq_density_drop as m_freq_density_drop
import freq_age_drop as m_freq_age_drop
import freq_tokencount_drop as m_freq_tokencount_drop
import freq_tokencount_truncate as m_freq_tokencount_truncate

ALL = (m_size_sum, m_last_access_evict, m_last_access_sum, m_last_access_compress, m_last_access_drop, m_cost_drop, m_zero_ref_drop, m_freq_compress2, m_unusedfield_drop, m_fieldentropy_truncate, m_toolerror_cache, m_density_value_trunc, m_sys_drop, m_lowfreq_drop, m_lowdensity_drop, m_sys_reorder, m_recency_reorder2, m_freq_reorder2, m_recency_freq_reorder, m_dependency_reorder, m_density_reorder, m_toolref_reorder, m_density_recency_reorder, m_freq_tokencount_reorder, m_freq_recency_reorder, m_toolref_trunc, m_toolref_compress, m_lowtoolref_drop, m_density_recency_age_drop, m_tool_density_age_drop, m_freq_density_drop, m_freq_age_drop, m_freq_tokencount_drop, m_freq_tokencount_truncate)


MODEL = "claude-sonnet-5-5"
ALPHABET = string.ascii_letters + string.digits + "+/"
IDENT = "parse_tokens_fn"


def H(t):
    return {"role": "user", "content": t}


def A(t):
    return {"role": "assistant", "content": t}


def body(msgs, system=None):
    b = {"model": MODEL, "max_tokens": 64, "messages": msgs}
    if system is not None:
        b["system"] = system
    return b


def words(prefix, n):
    """n distinct words of 5 to 7 characters, each a rare word of its own."""
    return " ".join("%s%03d" % (prefix, i) for i in range(n))


DENSE = "queue stalled retry backoff refused worker " * 40      # 6 distinct words, ~490 tokens, 2.5 percent distinct
PROSE45 = words("pro", 45)                                       # ~89 tokens, every word distinct
PROSE80 = words("pro", 80)                                       # ~159 tokens, every word distinct


def conv(items, n=10, system=None):
    """One human turn, then one assistant message holding every item as a text block, then n-1 further turns.
    items: (text, ident, mention_turns[, tool_turns]). A mention puts the ident in that turn's user text; a tool
    turn adds a tool_use whose input holds the ident (and its tool_result). Filler is too short to be a candidate."""
    items = [tuple(i) + ((),) * (4 - len(i)) for i in items]
    msgs = [H("start the audit of the intake service"),
            {"role": "assistant", "content": [{"type": "text", "text": t} for t, _, _, _ in items]}]
    for turn in range(2, n + 1):
        q = "topic %d question about %s" % (turn, words("qq%d" % turn, 3))
        for _, ident, mentions, _ in items:
            if ident and turn in mentions:
                q += " see " + ident
        msgs.append(H(q))
        uses = [(j, ident) for j, (_, ident, _, tools) in enumerate(items) if ident and turn in tools]
        if uses:
            msgs.append({"role": "assistant", "content": [
                {"type": "tool_use", "id": "t%d_%d" % (turn, j), "name": "Read", "input": {"path": ident}}
                for j, ident in uses]})
            msgs.append({"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "t%d_%d" % (turn, j), "content": "ok"} for j, _ in uses]})
        if turn < n:
            msgs.append(A(words("a%d" % turn, 16)))
    return body(msgs, system)


def run(mod, b, mode="shadow", env=None, **kw):
    e = {"CHEAPER_LAYER_" + mod.LAYER.upper(): mode}
    e.update(env or {})
    sink = lk.MemorySink()
    out, ctx = mod.pre_forward(b, headers=None, session="s", sink=sink, env=e, **kw)
    return out, ctx, sink


def marks(ctx):
    return {i: a for i, a, _ in ctx.advice.marked}


def at(b, needle):
    blocks, why = ca.split_blocks(b, allow_system=True)
    assert blocks, why
    hit = [x.index for x in blocks if needle in x.text]
    assert hit, needle
    return hit[0]


def none_marked(mod, b):
    return marks(run(mod, b)[1]) == {}


def untouched(mod, b):
    """The request is byte-identical in every mode; off records nothing, shadow and on record one event."""
    before = json.dumps(b, sort_keys=True)
    for mode in ("off", "shadow", "on"):
        out, ctx, sink = run(mod, b, mode)
        assert out is b and json.dumps(b, sort_keys=True) == before, mode
        if mode == "off":
            assert ctx is None and sink.events == []
        else:
            assert ctx is not None and ctx.applied is False and len(sink.events) == 1
            assert sink.events[0].layer == mod.LAYER and sink.events[0].applied is False
    _, ctx, sink = run(mod, b, "on")
    if ctx.advice.marked:
        assert sink.events[0].action == "advise"
        # a basis is named only when tokens are estimated as saved; a reorder saves none (context_advice books `BASIS if est else None`)
        assert sink.events[0].est_basis == (ca.BASIS if sink.events[0].est_tokens_avoided else None)


def test_catalog_rows_and_switch():
    import layer_catalog as lc
    rows = {r["id"]: r for r in rc.ROWS}
    assert len(rows) == len(rc.ROWS) == len(ALL) and set(rows) == {m.LAYER for m in ALL}
    for m in ALL:
        r = rows[m.LAYER]
        assert r["kind"] == "advise" and r["group"] in ("Context", "Tools") and r["doc"].endswith(".md")
        assert m.LAYER in lc.NAMES and m.LAYER in lk.LAYERS
        assert lk.layer_mode(m.LAYER, None, {}) == "off"                       # default off
        assert lk.layer_mode(m.LAYER, {"x-cheaper-layers-off": m.LAYER},
                             {"CHEAPER_LAYER_" + m.LAYER.upper(): "on"}) == "off"
        assert m.pre_forward({"model": MODEL, "messages": []}, env={}) == ({"model": MODEL, "messages": []}, None)


def check_old(mod, action, small=False, prose=False, referenced_old=False, tooled=False, prose_aged=False):
    """An old, unreferenced, repetitive block is marked with `action`; the look-alikes and the keep-set are not."""
    b = conv([(DENSE, None, ())])
    _, ctx, sink = run(mod, b)
    assert marks(ctx) == {at(b, "queue stalled"): action}, (mod.LAYER, marks(ctx))
    assert sink.events[0].action == "shadow" and sink.events[0].est_tokens_avoided
    used = conv([(DENSE + " " + IDENT, IDENT, range(2, 11))])                  # referenced every turn
    assert none_marked(mod, used), "often used"
    assert none_marked(mod, conv([(DENSE + " " + IDENT, IDENT, (9,))])), "recently used"
    assert none_marked(mod, conv([(DENSE + " [keep] marker", None, ())])), "required"
    assert none_marked(mod, conv([(DENSE + " TODO later", None, ())])), "open item"
    fresh = body([H("start the audit of the intake service"), A("noted"), H("last question please"), A(DENSE)])
    assert none_marked(mod, fresh), "current turn is never marked"
    if small:
        assert none_marked(mod, conv([(PROSE45, None, ())])), "small"
    if prose or prose_aged:
        assert none_marked(mod, conv([(PROSE80, None, ())])), "varied prose"
    if referenced_old:
        assert none_marked(mod, conv([(DENSE + " " + IDENT, IDENT, (3,))])), "old but referenced"
    if tooled:
        assert none_marked(mod, conv([(DENSE + " " + IDENT, IDENT, (), range(2, 7))])), "referenced by tool calls"
    untouched(mod, b)


def check_reorder(mod, fresh=False):
    """A block that scores higher but sits later is advised to move up (both slots change); the right order is not."""
    if fresh:
        bad = (words("ee", 45) + " " + IDENT, IDENT, range(2, 11))               # established: used every turn
        good = (words("ff", 45) + " ff_new_ident", "ff_new_ident", (10,))         # fresh: first used in the last turn
        gn, bn = "ff000", "ee000"
    else:
        bad = (DENSE, None, ())
        good = (PROSE80 + " " + IDENT, IDENT, range(2, 11), range(3, 6))
        gn, bn = "pro000", "queue stalled"
    wrong, right = conv([bad, good]), conv([good, bad])
    _, ctx, sink = run(mod, wrong)
    assert marks(ctx) == {at(wrong, bn): "reorder", at(wrong, gn): "reorder"}, (mod.LAYER, marks(ctx))
    assert ctx.advice.detail["original_order_kept"] is True and ctx.advice.saved_estimate == 0
    assert none_marked(mod, right), "already in order"
    assert none_marked(mod, conv([(DENSE, None, ())])), "one block cannot be reordered"
    untouched(mod, wrong)


SEGA = words("sysa", 17) + " sys_alpha_ident"
SEGB = words("sysb", 17)
SEGLOW = ("alpha beta gamma delta " * 8).strip()


def sc(segs, system=None):
    """Eight turns, the user mentions SEGA's identifier in every turn from 2 on."""
    return conv([("noted the plan", "sys_alpha_ident", range(2, 9))], n=8, system=system or "\n\n".join(segs))


def check_sys(mod, mode):
    if mode == "reorder":
        wrong, right = sc([SEGB, SEGA]), sc([SEGA, SEGB])
        _, ctx, _ = run(mod, wrong)
        assert marks(ctx) == {at(wrong, "sysb000"): "reorder", at(wrong, "sysa000"): "reorder"}, marks(ctx)
        assert ctx.advice.detail["risk_gain"] >= 0.05
        assert none_marked(mod, right)
        untouched(mod, wrong)
        return
    victim = SEGLOW if mode == "lowdensity" else SEGB
    b = sc([SEGA, victim])
    _, ctx, sink = run(mod, b)
    assert marks(ctx) == {at(b, victim[:7]): "drop"}, (mod.LAYER, marks(ctx))
    assert sink.events[0].detail["directive_kept"] == 0
    assert none_marked(mod, sc([SEGA, victim + " you must obey the rule"])), "a directive segment is keep-set"
    assert none_marked(mod, sc([SEGA, victim + " [keep]"])), "required"
    cached = [{"type": "text", "text": SEGA}, {"type": "text", "text": victim, "cache_control": {"type": "ephemeral"}}]
    assert none_marked(mod, sc([], system=cached)), "cache_control"
    if mode != "lowdensity":
        short = conv([("noted the plan", None, ())], n=2, system="\n\n".join([SEGA, victim]))
        assert none_marked(mod, short), "too few turns to judge"
    untouched(mod, b)


BLOB = (ALPHABET * 4)[:200]          # 64 distinct characters spread evenly: about 6 bits per character
FLAT = "a" * 200                     # entropy 0


def tool_conv(payload, mention=None):
    """A Fetch tool call and its JSON result in turn 1, then three more turns. `mention` goes in the first reply."""
    res = json.dumps(payload)
    msgs = [H("start the audit of the intake service"),
            {"role": "assistant", "content": [{"type": "tool_use", "id": "u1", "name": "Fetch", "input": {"path": "report_main"}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "u1", "content": res}]},
            A("noted the result of the fetch" + (" " + mention if mention else "")),
            H("next topic question about " + words("qq2", 3)), A(words("a2", 16)),
            H("another question about " + words("qq3", 3)), A(words("a3", 16)),
            H("last question please " + words("qq4", 3))]
    return body(msgs)


def check_fields(mod, entropy):
    pay = {"status": "ok", "payload_blob": BLOB, "summary": "fine"}
    b = tool_conv(pay)
    idx = at(b, "payload_blob")
    _, ctx, sink = run(mod, b)
    assert marks(ctx) == {idx: "truncate"}, (mod.LAYER, marks(ctx))        # one block: no tool_use partner is pulled in
    assert sink.events[0].detail["unreferenced_fields"] == 1 and sink.events[0].est_tokens_avoided
    assert none_marked(mod, tool_conv(pay, mention="the payload_blob field matters")), "referenced field"
    assert none_marked(mod, tool_conv({"status": "ok"})), "small result"
    assert none_marked(mod, tool_conv({"status": "ok", "payload_blob": BLOB, "summary": "Error: boom"})), "error result"
    flat = tool_conv({"status": "ok", "payload_blob": FLAT, "summary": "fine"})
    assert (marks(run(mod, flat)[1]) == {}) == entropy, "low-entropy field: only the entropy layer ignores it"
    assert none_marked(mod, tool_conv("a plain string result " * 20)), "not a JSON object"
    untouched(mod, b)


def err_conv(types):
    msgs = [H("start the audit of the intake service")]
    for j, t in enumerate(types):
        pad = " raised while reading the intake queue shard " + words("ee%d" % j, 10)
        msgs.append({"role": "assistant", "content": [{"type": "tool_use", "id": "e%d" % j, "name": "Read", "input": {"path": "a%d" % j}}]})
        msgs.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": "e%d" % j, "content": t + ": boom" + pad, "is_error": True}]})
        msgs.append(A("noted the failure number %d" % j))
        msgs.append(H("retry %d please" % j))
    msgs.append(H("last question please"))
    return body(msgs)


def check_errors(mod):
    b = err_conv(["ValueError", "ValueError", "KeyError", "ValueError"])
    _, ctx, sink = run(mod, b)
    assert marks(ctx) == {}, "an error result is keep-set: nothing is ever marked"
    d = sink.events[0].detail
    assert d["measure_only"] is True and d["error_types"] == 2 and d["repeat_errors"] == 2 and d["repeat_tokens"] >= 60, d
    assert sink.events[0].action == "skip:none"
    d1 = run(mod, err_conv(["ValueError", "KeyError"]))[2].events[0].detail
    assert d1["repeat_errors"] == 0 and d1["error_types"] == 2
    untouched(mod, b)


def test_size_sum():
    check_old(m_size_sum, "summarize", small=True)


def test_last_access_evict():
    check_old(m_last_access_evict, "evict")


def test_last_access_sum():
    check_old(m_last_access_sum, "summarize")


def test_last_access_compress():
    check_old(m_last_access_compress, "compress")


def test_last_access_drop():
    check_old(m_last_access_drop, "drop", referenced_old=True)


def test_cost_drop():
    check_old(m_cost_drop, "drop", small=True)


def test_zero_ref_drop():
    check_old(m_zero_ref_drop, "drop", referenced_old=True)


def test_freq_compress2():
    check_old(m_freq_compress2, "compress")


def test_unusedfield_drop():
    check_fields(m_unusedfield_drop, entropy=False)


def test_fieldentropy_truncate():
    check_fields(m_fieldentropy_truncate, entropy=True)


def test_toolerror_cache():
    check_errors(m_toolerror_cache)


def test_density_value_trunc():
    check_old(m_density_value_trunc, "truncate", prose=True)


def test_sys_drop():
    check_sys(m_sys_drop, "window")


def test_lowfreq_drop():
    check_sys(m_lowfreq_drop, "lowfreq")


def test_lowdensity_drop():
    check_sys(m_lowdensity_drop, "lowdensity")


def test_sys_reorder():
    check_sys(m_sys_reorder, "reorder")


def test_recency_reorder2():
    check_reorder(m_recency_reorder2)


def test_freq_reorder2():
    check_reorder(m_freq_reorder2)


def test_recency_freq_reorder():
    check_reorder(m_recency_freq_reorder)


def test_dependency_reorder():
    check_reorder(m_dependency_reorder)


def test_density_reorder():
    check_reorder(m_density_reorder)


def test_toolref_reorder():
    check_reorder(m_toolref_reorder)


def test_density_recency_reorder():
    check_reorder(m_density_recency_reorder)


def test_freq_tokencount_reorder():
    check_reorder(m_freq_tokencount_reorder)


def test_freq_recency_reorder():
    check_reorder(m_freq_recency_reorder, fresh=True)


def test_toolref_trunc():
    check_old(m_toolref_trunc, "truncate", tooled=True)


def test_toolref_compress():
    check_old(m_toolref_compress, "compress", tooled=True)


def test_lowtoolref_drop():
    check_old(m_lowtoolref_drop, "drop", tooled=True)


def test_density_recency_age_drop():
    check_old(m_density_recency_age_drop, "drop", prose_aged=True)


def test_tool_density_age_drop():
    check_old(m_tool_density_age_drop, "drop", tooled=True)


def test_freq_density_drop():
    check_old(m_freq_density_drop, "drop", prose=True)


def test_freq_age_drop():
    check_old(m_freq_age_drop, "drop")


def test_freq_tokencount_drop():
    check_old(m_freq_tokencount_drop, "drop", small=True)


def test_freq_tokencount_truncate():
    check_old(m_freq_tokencount_truncate, "truncate")
