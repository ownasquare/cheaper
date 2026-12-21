"""tokenizer_norm: a whitespace-only normalizer of the user's own prose.

What is worth pinning is mostly negative: it must never change meaning (whitespace-collapsed text is identical
before and after), never touch code, fences, quotes, diffs or tool results, never change a request unless the owner
approved a rule for the tokenizer in use, and never move the cached prefix between turns.
"""

import copy
import json
import random

import pytest

import layer_kit as lk
import tokenizer_norm as tn

_REGISTERED = tn.LAYER in lk.LAYERS        # read BEFORE the fixture below makes the library testable on its own


@pytest.fixture(autouse=True)
def _layer_is_known(monkeypatch):
    """layer_mode() answers 'off' for a name not in LAYERS, and registering the name is a separate, last commit
    that other layers also touch. These tests must not depend on that edit."""
    if tn.LAYER not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + (tn.LAYER,))


ON = {"CHEAPER_LAYER_TOKENIZER_NORM": "on"}
SHADOW = {"CHEAPER_LAYER_TOKENIZER_NORM": "shadow"}
APPROVE = {"anthropic:4.7+": ("crlf", "nbsp", "inline_ws", "trailing_ws", "blank_lines", "edge_blank")}
MODEL = "claude-opus-5-5"
MESSY = "Please   fix\tthe bug  here.  \n\n\n\nThen   run it.\u00a0 Thanks.   \n"


def collapsed(s):                                   # I1: the spec's "whitespace-collapsed text"
    return " ".join(s.split())


def body(*msgs, **kw):
    b = {"model": MODEL, "max_tokens": 1024, "messages": list(msgs)}
    b.update(kw)
    return b


def user(content):
    return {"role": "user", "content": content}


def run(b, env=ON, approved=APPROVE, **kw):
    sink = lk.MemorySink()
    out, ctx = tn.pre_forward(b, env=env, sink=sink, model=MODEL, approved=approved, memo=tn.Memo(), **kw)
    return out, ctx, sink


# ------------------------------------------------------------------------- meaning


def test_whitespace_collapsed_text_is_identical_and_the_text_got_shorter():
    r = tn.normalize(MESSY)
    assert r.changed and len(r.out) < len(MESSY)
    assert collapsed(r.out) == collapsed(MESSY)
    assert r.out == "Please fix the bug here.\n\nThen run it. Thanks."


@pytest.fixture(scope="module")
def corpus():
    rng = random.Random(20261221)
    parts = ["word", "foo", "bar", "x=1", " ", "  ", "   ", "\t", "\n", "\n\n", "\n\n\n", "\r\n", "\u00a0", "\u2003",
             "\u3000", ",", ".", " ,", " .", "!", " ?", "`", "```", '"', "    ", "-", "|", ">", "$ ", "12|", "\u00e9",
             "\u200b", "def f():", "{", "}", "Error: x", "@@ -1 +1 @@"]
    return ["".join(rng.choice(parts) for _ in range(rng.randint(1, 40))) for _ in range(2500)]


def test_meaning_idempotence_and_fast_path_hold_on_a_fuzz_corpus(corpus):
    changed = 0
    for t in corpus:
        a = tn.normalize(t)
        full = tn.normalize(t, _fast=False)
        assert a.out == full.out, repr(t)                        # the cheap pre-check never hides a change
        assert collapsed(a.out) == collapsed(t), repr(t)         # I1
        assert tn.normalize(a.out).out == a.out, repr(t)          # idempotent
        assert a.out.strip() or not t.strip(), repr(t)           # a block with words in it is never emptied
        b = tn.normalize(t, tn.RULE_NAMES)
        assert "".join(b.out.split()) == "".join(t.split()), repr(t)    # I2 for the observe-only rule
        changed += a.changed
    assert changed >= 200, "the corpus must actually exercise the rules"


def test_a_rule_that_breaks_the_invariant_is_refused(monkeypatch):
    monkeypatch.setattr(tn, "_run", lambda text, rules, st: text.replace("Thanks", "Thank"))
    r = tn.normalize(MESSY)
    assert not r.changed and r.out == MESSY and r.skipped == "invariant_violation"


# ------------------------------------------------------------------------ each rule


@pytest.mark.parametrize("rule,text,want", [
    ("crlf", "a\r\nb", "a\nb"),
    ("nbsp", "a\u00a0b\u2009c\u202fd", "a b c d"),
    ("inline_ws", "a   b\t\tc\td", "a b c d"),
    ("trailing_ws", "a  \nb\t\nc", "a\nb\nc"),
    ("blank_lines", "a\n\n\n\nb\n\nc", "a\n\nb\n\nc"),
    ("edge_blank", "\n\na\n\n", "a"),
])
def test_each_rule_alone(rule, text, want):
    r = tn.normalize(text, (rule,))
    assert r.out == want and r.changed and rule in r.stats


def test_inline_ws_keeps_indentation_and_a_single_blank_line():
    assert tn.normalize("  two   spaces\n\nnext", ("inline_ws", "blank_lines")).out == "  two spaces\n\nnext"


def test_space_before_punct_is_observe_only():
    t = "Well , yes ; no ."
    shadow = tn.normalize(t, tn.RULE_NAMES)
    assert shadow.out == "Well, yes; no." and shadow.stats["space_before_punct"]["changes"] == 3
    assert "".join(shadow.out.split()) == "".join(t.split())
    out, ctx, _ = run(body(user(t)), approved={"anthropic:4.7+": ("space_before_punct", "inline_ws")})
    assert out["messages"][0]["content"] == t                    # not applied, even when an owner lists it
    assert "space_before_punct" not in ctx.plan.rules


# ------------------------------------------------------------------ what is left alone


@pytest.mark.parametrize("text", [
    "intro\n```py\nx  =  1   \n\n\n\ty\n```\nafter",
    "intro\n~~~\nkeep   this   \n~~~\nafter",
    "intro\n```\nunclosed   fence   \n\n\nlast   line",
    "run `a   b` now",
    'he said "keep   this" ok',
    "    indented   code   ",
    "\tmake   target",
    "| a   | b |\n| 1   | 2 |",
    "> quoted   text   ",
    "- item   one\n+ item   two",
    "$ ls   -la",
    '{"a":   1}',
    "Traceback (most recent call last):\n  File \"x.py\", line 3, in f",
    "12|   numbered   listing",
    "name      value      other",
    "diff --git a/f b/f\n@@ -1,2 +1,2 @@\n context\n \n-old   line\n+new   line",
])
def test_protected_text_is_returned_byte_for_byte(text):
    padded = text + "\n"                                        # a trailing newline alone must not be the only change
    for rules in (tn.APPLICABLE, tn.RULE_NAMES):
        r = tn.normalize(padded, rules)
        assert r.out.rstrip("\n") == text, repr(r.out)


def test_the_prose_around_protected_spans_is_still_normalized():
    r = tn.normalize("use   `a   b`  and   \"c   d\"   now   ")
    assert r.out == 'use `a   b` and "c   d" now'


def test_a_diff_blank_context_line_survives():
    t = "fix this:\ndiff --git a/f b/f\n@@ -1,3 +1,3 @@\n a\n \n-b\n+c\n"
    assert " \n-b" in tn.normalize(t).out


def test_a_block_that_looks_like_code_is_skipped_whole():
    code = "x = 1\ny = 2\nif x:   \n  return y;\n\n\n\nz = {a: 1};\n"
    r = tn.normalize(code)
    assert not r.changed and r.skipped == "code_like"


@pytest.mark.parametrize("text,why", [("   \n \t ", "blank"), ("a\x00b  c", "nul"), ("x " * 150_000, "too_long")])
def test_unusual_blocks_are_left_alone(text, why):
    r = tn.normalize(text)
    assert not r.changed and r.out is text and r.skipped == why


# -------------------------------------------------------------- which blocks are touched


def test_only_user_prose_blocks_change_and_nothing_else_moves():
    tool = {"type": "tool_result", "tool_use_id": "t1", "content": "a   b  \n\n\n\nc"}
    text = {"type": "text", "text": MESSY, "cache_control": {"type": "ephemeral"}}
    harness = {"type": "text", "text": "<system-reminder>\nx   y  \n\n\n</system-reminder>"}
    b = body(user("first   message  "), {"role": "assistant", "content": [{"type": "text", "text": "a   b  \n\n\n"}]},
             user([tool, text, harness]), system=[{"type": "text", "text": "sys   tem  "}],
             tools=[{"name": "t", "description": "d   e", "input_schema": {}}])
    before = copy.deepcopy(b)
    out, ctx, sink = run(b)
    assert b == before                                           # the caller's body was not mutated
    assert out is not b and ctx.applied and sink.events[0].action == "apply"
    m = out["messages"]
    assert m[0]["content"] == "first message"
    assert m[1] is b["messages"][1]                              # assistant turn: the same object
    assert m[2]["content"][0] is tool and m[2]["content"][2] is harness
    assert m[2]["content"][1] == {"type": "text", "text": tn.normalize(MESSY).out, "cache_control": {"type": "ephemeral"}}
    assert out["system"] is b["system"] and out["tools"] is b["tools"] and out["max_tokens"] == 1024
    assert len(m[2]["content"]) == 3


@pytest.mark.parametrize("text", [
    "<system-reminder>a   b</system-reminder>", "<command-name>/x</command-name>  y",
    "This session is being continued from a previous conversation   that", "[Request interrupted by user]  ",
    "<local-command-stdout>a   b</local-command-stdout>", "<task-notification>x   y</task-notification>"])
def test_harness_written_text_is_not_the_users(text):
    assert tn.is_harness_text(text)
    out, _, _ = run(body(user(text + "  \n\n\n")))
    assert out["messages"][0]["content"] == text + "  \n\n\n"


# ------------------------------------------------------------------------------ modes


def test_off_by_default_returns_the_same_object_and_records_nothing():
    b = body(user(MESSY))
    out, ctx, sink = run(b, env={})
    assert out is b and ctx is None and sink.events == []


def test_per_request_header_turns_it_off():
    out, ctx, _ = run(body(user(MESSY)), headers={"x-cheaper-layers-off": "tokenizer_norm"})
    assert ctx is None and out["messages"][0]["content"] == MESSY


def test_shadow_changes_nothing_and_counts_what_every_candidate_rule_would_do():
    b = body(user(MESSY + "Well , yes ."))
    out, ctx, sink = run(b, env=SHADOW, approved={})
    assert out is b and not ctx.applied
    ev = sink.events[0]
    assert ev.action == "shadow" and ev.applied is False and ev.est_tokens_avoided is None
    d = ev.detail
    assert d["blocks"] == 1 and d["blocks_changed"] == 1 and d["chars_removed"] > 0 and d["bytes_removed"] > 0
    assert {"inline_ws", "trailing_ws", "blank_lines", "space_before_punct"} <= set(d["per_rule"])
    assert d["est_basis"] == "est_chars_3.5" and d["est_is_not_a_token_count"] is True
    assert d["est_tokens_after"] < d["est_tokens_before"]
    assert d["tokenizer"] == "anthropic:4.7+"


def test_on_without_an_approval_does_nothing_and_says_why():
    b = body(user(MESSY))
    out, ctx, sink = run(b, approved={})
    assert out is b and sink.events[0].action == "skip:no_approved_rules"
    out, _, sink = run(b, approved={"anthropic:pre-4.7": ("inline_ws",)})      # an approval for another tokenizer
    assert out is b and sink.events[0].reason == "no_approved_rules"


def test_on_applies_exactly_the_approved_rules():
    out, ctx, _ = run(body(user("a   b  \n\n\n\nc")), approved={"anthropic:4.7+": ("blank_lines",)})
    assert out["messages"][0]["content"] == "a   b  \n\nc" and ctx.plan.rules == ("blank_lines",)


def test_on_is_anthropic_only_but_shadow_counts_other_families():
    b = body(user(MESSY))
    out, _, sink = run(b, provider="openai", approved={"openai": ("inline_ws",)})
    assert out is b and sink.events[0].reason == "family"
    out, _, sink = run(b, env=SHADOW, provider="openai")
    assert out is b and sink.events[0].action == "shadow"
    assert set(sink.events[0].detail["rules"]) == {"nbsp", "inline_ws", "space_before_punct"}   # tiktoken-style families


@pytest.mark.parametrize("extra", [
    {"thinking": {"type": "enabled", "budget_tokens": 1024}},
    {"thinking": {"type": "adaptive"}}])
def test_it_stands_down_when_thinking_is_requested(extra):
    b = body(user(MESSY), **extra)
    for env in (ON, SHADOW):
        out, _, sink = run(b, env=env)
        assert out is b and sink.events[0].reason == "thinking"


def test_it_stands_down_when_the_history_holds_a_thinking_block():
    hist = {"role": "assistant", "content": [{"type": "thinking", "thinking": "t", "signature": "s"},
                                             {"type": "text", "text": "ok"}]}
    b = body(user("hello"), hist, user(MESSY))
    out, _, sink = run(b)
    assert out is b and sink.events[0].reason == "thinking"


@pytest.mark.parametrize("b", [None, [], {"model": "m"}, {"model": 3, "messages": []}, body(user("   ")),
                               body({"role": "assistant", "content": "a   b  "})])
def test_odd_bodies_pass_through(b):
    out, ctx, sink = run(b)
    assert out is b


def test_a_fault_in_the_layer_never_reaches_the_request(monkeypatch):
    monkeypatch.setattr(tn, "plan_norm", lambda *a, **k: 1 / 0)
    b = body(user(MESSY))
    out, ctx, sink = run(b)
    assert out is b and sink.events[0].reason == "error:ZeroDivisionError"


# ----------------------------------------------------------------- prefix stability


def test_the_same_history_normalizes_to_the_same_bytes_on_every_turn():
    t1, t2, t3 = MESSY, "second   turn  \n\n\n", "third   turn"
    sys_ = [{"type": "text", "text": "system"}]
    a = [user(t1), {"role": "assistant", "content": "ok"}, user(t2)]
    b1 = body(*a, system=sys_)
    b2 = body(*(a + [{"role": "assistant", "content": "ok2"}, user(t3)]), system=sys_)
    memo = tn.Memo()
    o1, _ = tn.pre_forward(b1, env=ON, model=MODEL, approved=APPROVE, memo=memo)
    o2, _ = tn.pre_forward(b2, env=ON, model=MODEL, approved=APPROVE, memo=tn.Memo())    # a cold memo: same bytes
    assert json.dumps(o2["messages"][:3], sort_keys=True) == json.dumps(o1["messages"], sort_keys=True)
    assert o1["system"] is sys_ and o2["system"] is sys_


# -------------------------------------------------------------------------------- memo


def test_a_memo_hit_equals_a_recompute_and_an_unchanged_block_stores_no_text():
    memo = tn.Memo()
    first = tn.normalize_cached(MESSY, tn.APPLICABLE, memo)
    again = tn.normalize_cached(MESSY, tn.APPLICABLE, memo)
    assert again.out == first.out == tn.normalize(MESSY).out and memo.hits == 1
    clean = "nothing to change here"
    tn.normalize_cached(clean, tn.APPLICABLE, memo)
    r = tn.normalize_cached(clean, tn.APPLICABLE, memo)
    assert r.out is clean and not r.changed and memo.hits == 2
    assert memo._chars == len(first.out)                          # only the changed block's output is held


def test_the_memo_key_includes_the_rules_and_the_memo_is_bounded():
    memo = tn.Memo(max_entries=3)
    a = tn.normalize_cached("a   b\n\n\n\nc", ("inline_ws",), memo)
    b = tn.normalize_cached("a   b\n\n\n\nc", ("blank_lines",), memo)
    assert a.out != b.out
    for i in range(10):
        tn.normalize_cached(f"x{i}   y", tn.APPLICABLE, memo)
    assert len(memo) <= 3
    small = tn.Memo(max_chars=20)
    tn.normalize_cached("p   q " * 10, tn.APPLICABLE, small)
    assert small._chars <= 20


# ------------------------------------------------------------------------ tokenizer ids


@pytest.mark.parametrize("model,want", [
    ("claude-opus-4-7", "anthropic:4.7+"), ("claude-opus-4-8", "anthropic:4.7+"),
    ("claude-sonnet-5", "anthropic:4.7+"), ("claude-opus-5-5", "anthropic:4.7+"),
    ("claude-fable-5-2", "anthropic:4.7+"), ("claude-mythos-preview", "anthropic:4.7+"),
    ("anthropic.claude-opus-4-8-v1:0", "anthropic:4.7+"),
    ("claude-opus-4-6", "anthropic:pre-4.7"), ("claude-sonnet-4-6", "anthropic:pre-4.7"),
    ("claude-haiku-4-5-20251001", "anthropic:pre-4.7"), ("claude-opus-4-20250514", "anthropic:pre-4.7"),
    ("claude-3-5-sonnet-20241022", "anthropic:pre-4.7"),
    ("gpt-5", "anthropic:unknown"), ("", "anthropic:unknown"), (None, "anthropic:unknown")])
def test_tokenizer_id_follows_the_docs_cut_at_4_7(model, want):
    assert tn.tokenizer_id("anthropic", model) == want


def test_other_families_are_their_own_tokenizer_id():
    assert tn.tokenizer_id("openai", "gpt-5") == "openai"


# ----------------------------------------------------------------------- the allowlist


def test_the_shipped_allowlist_is_empty_so_on_does_nothing_by_default():
    assert tn.load_approved() == {}
    b = body(user(MESSY))
    out, ctx = tn.pre_forward(b, env=ON, model=MODEL, memo=tn.Memo())
    assert out is b and ctx.plan.reason == "no_approved_rules"


def test_the_allowlist_is_filtered_and_never_raises(tmp_path):
    p = tmp_path / "a.json"
    p.write_text(json.dumps({"version": 1, "approved": {
        "anthropic:4.7+": ["inline_ws", "space_before_punct", "nope", 7, "inline_ws"],
        "anthropic:unknown": ["inline_ws"], "Bad Id!": ["inline_ws"], "openai": "inline_ws", "x": []}}))
    assert tn.load_approved(str(p)) == {"anthropic:4.7+": ("inline_ws",)}
    p.write_text("{not json")
    assert tn.load_approved(str(p)) == {}
    p.write_text(json.dumps({"version": 2, "approved": {"anthropic:4.7+": ["inline_ws"]}}))
    assert tn.load_approved(str(p)) == {}
    assert tn.load_approved(str(tmp_path / "missing.json")) == {}
    p.write_text(json.dumps({"version": 1, "approved": {"anthropic:4.7+": ["blank_lines"]}}))
    assert tn.load_approved(env={tn.APPROVED_ENV: str(p)}) == {"anthropic:4.7+": ("blank_lines",)}


# ------------------------------------------------------------------------------- events


def test_summarize_totals_counts_only():
    sink = lk.MemorySink()
    for t in (MESSY, "clean", "x   y"):
        tn.pre_forward(body(user(t)), env=SHADOW, sink=sink, model=MODEL, memo=tn.Memo())
    tn.pre_forward(body(user(MESSY)), env=ON, sink=sink, model=MODEL, approved={}, memo=tn.Memo())
    s = tn.summarize(sink.events)
    assert s["shadow"] == 3 and s["skips"] == {"no_approved_rules": 1} and s["blocks"] == 3
    assert s["blocks_changed"] == 2 and s["per_rule"]["inline_ws"]["changes"] >= 2


# ------------------------------------------------------------------------------ latency


def test_overhead_is_far_inside_the_critical_path_budget():
    rng = random.Random(7)
    msgs = []
    for i in range(400):
        msgs.append(user(" ".join(rng.choice(["word", "  ", "\u00a0", "text", "\t"]) for _ in range(110)) + "  \n\n\n"))
        msgs.append({"role": "assistant", "content": "ok"})
    msgs.append(user([{"type": "tool_result", "tool_use_id": "t", "content": "z   " * 40_000}]))
    b = body(*msgs)
    total = sum(len(m["content"]) for m in msgs if isinstance(m["content"], str))
    assert total > 150_000
    cold, warm = [], []
    for _ in range(15):
        with lk.timed() as t:
            tn.pre_forward(b, env=SHADOW, model=MODEL, memo=tn.Memo())
        cold.append(t.ms)
    memo = tn.Memo()
    tn.pre_forward(b, env=SHADOW, model=MODEL, memo=memo)
    for _ in range(15):
        with lk.timed() as t:
            tn.pre_forward(b, env=SHADOW, model=MODEL, memo=memo)
        warm.append(t.ms)
    assert lk.p95(cold) < lk.LATENCY_BUDGET_MS / 2, lk.p95(cold)
    assert lk.p95(warm) < lk.LATENCY_BUDGET_MS / 4, lk.p95(warm)



def test_the_layer_is_a_known_name_and_has_a_features_row():
    """The registration commit: layer_kit.LAYERS names it and features.py lists it, unwired."""
    import features
    assert _REGISTERED, "tokenizer_norm is missing from layer_kit.LAYERS"
    row = features.BY_ID["tokenizer_norm"]
    assert row.wired is False and row.env == "CHEAPER_LAYER_TOKENIZER_NORM" and row.states == features.MODES
    listed = {f["id"]: f for f in features.describe({})["features"]}
    assert listed["tokenizer_norm"]["wired"] is False and listed["tokenizer_norm"]["editable"] is False
