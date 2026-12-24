"""partial_eval: the fold core, then the request entry.

Every assertion here is one a mutant of `partial_eval.py` has to turn red (see the mutation table in
docs/infra-savings/2026-12-21-layers-c-partial-eval.md). The padding below is real code long enough to
clear the 500-token gate, so no test passes by sitting under the size floor.
"""

from __future__ import annotations

import copy
import json
import sys
import time

import pytest

import layer_kit as lk
import partial_eval as pe
import task_class as tc
from ci_budget import latency_budget_ms

PAD = "".join(f"def helper_{i}(x):\n    return x + {i}  # padding so the block clears the size gate\n"
              for i in range(40))
assert len(PAD) >= pe.MIN_BLOCK_CHARS


@pytest.fixture(autouse=True)
def _fresh():
    pe.COUNTERS.reset()
    pe.memo_clear()
    yield


def src(tail: str) -> str:
    return PAD + tail + "\n"


def run_of(text: str) -> dict:
    """Execute a module and return its namespace (the equivalence oracle for folded programs)."""
    ns: dict = {}
    exec(compile(text, "<block>", "exec"), ns)
    return ns


# ------------------------------------------------------------------------------ fold core

def test_a_constant_expression_is_folded():
    out, st = pe.fold(src("SECONDS = 60 * 60 * 24\nMB = 1024 * 1024"))
    assert "SECONDS = 86400" in out and "MB = 1048576" in out
    assert "60 * 60" not in out
    assert st["reason"] == "ok" and st["folded"] == 2 and st["chars_saved"] > 0
    assert st["chars_saved"] == len(src("SECONDS = 60 * 60 * 24\nMB = 1024 * 1024")) - len(out)


def test_a_non_constant_expression_is_preserved():
    text = src("t = count * 60 * 60\nu = obj.size + 1\nv = g(x) * 2\nw = a - b")
    out, st = pe.fold(text)
    assert out is text and st["reason"] == "nothing" and st["folded"] == 0


def test_only_the_constant_part_of_a_mixed_expression_folds():
    out, st = pe.fold(src("z = n + 4 * 5\ny = (count + 2 ** 10) // 8"))
    assert "z = n + 20" in out and "y = (count + 1024) // 8" in out
    assert st["folded"] == 2


def test_a_short_block_is_skipped_at_exactly_the_gate():
    base = "S = 60 * 60 * 24\n"
    just_under = "#" * (pe.MIN_BLOCK_CHARS - len(base) - 2) + "\n" + base
    at_gate = "#" * (pe.MIN_BLOCK_CHARS - len(base) - 1) + "\n" + base
    assert len(just_under) == pe.MIN_BLOCK_CHARS - 1 and len(at_gate) == pe.MIN_BLOCK_CHARS
    out, st = pe.fold(just_under)
    assert out is just_under and st["reason"] == "short"
    out, st = pe.fold(at_gate)
    assert st["reason"] == "ok" and "S = 86400" in out
    out, st = pe.fold("S = 60 * 60 * 24\n")
    assert out == "S = 60 * 60 * 24\n" and st["reason"] == "short"


@pytest.mark.parametrize("mark", ["# x-cheaper-literal", "# X-Cheaper-Literal please", "x = 'x-cheaper-literal'"])
def test_the_full_fidelity_marker_in_a_block_is_honoured(mark):
    text = src(mark + "\nS = 60 * 60 * 24")
    out, st = pe.fold(text)
    assert out is text and st["reason"] == "literal_marker"


def test_it_is_deterministic_and_the_memo_returns_the_same_bytes():
    text = src("S = 60 * 60 * 24\nT = 7 * 24 * 60 * 60")
    a, sa = pe.fold(text)
    b, sb = pe.fold(text)
    c, sc = pe.fold_cached(text)
    d, sd = pe.fold_cached(text)            # a memo hit
    assert a == b == c == d and sa == sb == sc == sd
    assert pe.memo_size()[0] == 1


def test_the_memo_is_bounded_and_an_eviction_cannot_change_an_output(monkeypatch):
    monkeypatch.setattr(pe, "MEMO_MAX_ENTRIES", 8)
    texts = [src(f"S{i} = 60 * 60 * {i + 2}") for i in range(30)]
    first = [pe.fold_cached(t)[0] for t in texts]
    assert pe.memo_size()[0] <= 8
    again = [pe.fold_cached(t)[0] for t in texts]         # most were evicted and are recomputed
    assert first == again == [pe.fold(t)[0] for t in texts]


def test_the_memo_is_bounded_by_characters_too(monkeypatch):
    monkeypatch.setattr(pe, "MEMO_MAX_CHARS", 3 * len(PAD))
    for i in range(20):
        pe.fold_cached(src(f"S{i} = 60 * 60 * {i + 2}"))
    entries, chars = pe.memo_size()
    assert 0 < entries < 20 and chars <= 3 * len(PAD)


def test_a_hit_does_not_run_the_fold_again(monkeypatch):
    text = src("S = 60 * 60 * 24")
    pe.fold_cached(text)
    monkeypatch.setattr(pe, "fold", lambda *a, **k: pytest.fail("the memo was not used"))
    out, st = pe.fold_cached(text)
    assert "S = 86400" in out and st["reason"] == "ok"


def test_comments_and_line_numbers_survive_a_fold():
    text = src("S = 60 * 60 * 24  # seconds per day\n\n# keep me\nK = 2 ** 10  # kilo")
    out, _ = pe.fold(text)
    assert "# seconds per day" in out and "# keep me" in out and "# kilo" in out
    assert out.count("\n") == text.count("\n")
    a, b = text.split("\n"), out.split("\n")
    changed = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
    assert len(changed) == 2 and all(a[i].startswith(("S =", "K =")) for i in changed)


def test_a_span_that_crosses_lines_is_left_alone_so_no_comment_can_be_lost():
    text = src("S = (60 *  # minutes\n     60)\nT = (3 +\n     4)")
    out, st = pe.fold(text)
    assert out is text and st["reason"] == "nothing" and "# minutes" in out


def test_line_ends_are_the_tokenizers_not_str_splitlines():
    for nl in ("\n", "\r\n", "\r"):
        text = src("# note\u2028still the same line\x0c\nS = 60 * 60 * 24").replace("\n", nl)
        out, st = pe.fold(text)
        assert st["reason"] == "ok" and "S = 86400" in out, repr(nl)
        assert "# note\u2028still the same line\x0c" in out


def test_non_ascii_source_keeps_its_offsets():
    out, st = pe.fold(src('label = "caf\u00e9 \u2603" + str(60 * 60)\nS = 2 ** 10'))
    assert st["reason"] == "ok"
    assert 'label = "caf\u00e9 \u2603" + str(3600)' in out and "S = 1024" in out


# ---------------------------------------------------------------- behaviour is preserved

EXPRS = [
    "60 * 60 * 24", "1024 * 1024", "2 ** 10", "2 ** 3 ** 2", "-2 ** 2", "(-2) ** 2", "- - 5", "~7", "+ 12",
    "10 // 3", "-10 // 3", "10 % 3", "-10 % 3", "10 % -3", "7 // -2", "1 << 20", "255 >> 3", "6 | 9", "6 & 3",
    "6 ^ 3", "3 - 8", "10 - 3 - 2", "10 - (3 - 2)", "2 * 3 + 4 * 5", "(2 + 3) * 4", "100 - 5 ** 2", "8 // 2 // 2",
    "2 ** (3 - 1)", "(1 - 6) * (2 + 3)", "0 * 12345", "1_000 * 1_000", "0x10 + 0o7 + 0b11", "3 * -2", "9 - -2",
    "1 + 2 * 3 - 4 // 2", "(7 - 9) ** 3", "-(4 + 5)", "5 % 3 * 7", "2 ** 0", "~(1 << 4)",
]


@pytest.mark.parametrize("expr", EXPRS)
def test_a_folded_program_computes_the_same_value(expr):
    text = src(f"v = {expr}\nw = [1, {expr}, 3][1]")
    out, st = pe.fold(text)
    assert run_of(out)["v"] == run_of(text)["v"] == eval(expr)
    assert run_of(out)["w"] == run_of(text)["w"]
    assert out == text or len(out) < len(text)


def test_precedence_and_negative_results_survive_the_edit():
    out, st = pe.fold(src("a = 5\nx = a * (1 - 6)\ny = (2 - 5) ** a\nz = -2 ** 2\nq = a - 10 // 4\nw = (2 - 5) ** 2"))
    assert "x = a * (-5)" in out and "y = (-3) ** a" in out and "z = -4" in out and "q = a - 2" in out
    assert "w = 9" in out                              # the whole expression is constant, so it folds whole
    ns = run_of(out)
    assert (ns["x"], ns["y"], ns["z"], ns["q"], ns["w"]) == (-25, -243, -4, 3, 9)
    assert st["reason"] == "ok"


@pytest.mark.parametrize("expr", [
    '"a" + "b"', '"ab" * 3', "1.5 * 2", "7 / 2", "True + 1", "1 < 2", "not True", "1 == 1", "None",
    "b'a' + b'b'", "1 if True else 2", "len('abc') * 2", "[1] * 3", "(1, 2) + (3,)", "7 / 0", "1 // 0", "3 % 0",
    "2 ** -1", "1 << -1", "1 >> -1",
])
def test_nothing_but_pure_integer_arithmetic_is_ever_folded(expr):
    text = src(f"v = {expr}")
    out, st = pe.fold(text)
    assert out is text and st["reason"] == "nothing", expr


def test_a_fold_must_actually_shrink_the_text():
    text = src("S = 60 * 60 * 24\na = 2 ** 64\nb = 10 ** 18\nc = 1 << 40\ne = -5\nf = +5")
    out, st = pe.fold(text)
    assert st["folded"] == 1 and "S = 86400" in out       # each other result is as long as, or longer than, its source
    for kept in ("a = 2 ** 64", "b = 10 ** 18", "c = 1 << 40", "e = -5", "f = +5"):
        assert kept in out, kept


def test_the_token_estimate_is_chars_over_four_and_never_negative():
    assert [pe.est_tokens_saved(n) for n in (0, 3, 4, 11, 400, -5)] == [0, 0, 1, 2, 100, 0]


def test_bounds_are_checked_before_anything_is_computed():
    t0 = time.perf_counter()
    for expr in ("3 ** 10 ** 9", "2 ** 10 ** 9", "1 << 10 ** 9", "10 ** 30 * 10 ** 30"):
        text = src(f"v = {expr}")
        out, st = pe.fold(text)
        assert out is text, expr
    assert time.perf_counter() - t0 < 0.5


def test_a_long_chain_is_handled_without_raising():
    text = src("v = " + " + ".join(["1"] * 3000))
    out, st = pe.fold(text)                                # parse or recursion may refuse it; it must not raise
    assert out is text or run_of(out)["v"] == 3000
    assert st["reason"] in {"ok", "recursion", "parse", "nothing", "error", "too_large"}


def test_a_block_that_does_not_parse_or_is_too_large_is_left_alone():
    broken = src("def broken(:\n    pass")
    out, st = pe.fold(broken)
    assert out is broken and st["reason"] == "parse"
    huge = "x = 1\n" * (pe.MAX_BLOCK_CHARS // 6 + 10)
    out, st = pe.fold(huge)
    assert out is huge and st["reason"] == "too_large"
    nul = src("v = 1\x00")
    out, st = pe.fold(nul)
    assert out is nul and st["reason"] in {"parse", "error"}


def test_f_strings_and_annotations_are_never_entered():
    text = src('s = f"{60 * 60} and {2 ** 10}"\ndef f(x: 2 ** 3, *, y: "60 * 60" = 1) -> 3 * 4:\n    pass\n'
               "v: 5 * 5 = 25\nk = 2 ** 5\n")
    out, st = pe.fold(text)
    assert 'f"{60 * 60} and {2 ** 10}"' in out and "x: 2 ** 3" in out and "-> 3 * 4" in out
    assert "v: 5 * 5 = 25" in out and "k = 32" in out and st["folded"] == 1


@pytest.mark.skipif(sys.version_info < (3, 10), reason="match statements need Python 3.10")
def test_a_match_pattern_is_never_entered():
    text = src("match n:\n    case 1 | 2:\n        pass\n    case -3:\n        pass\nk = 2 ** 5\n")
    out, st = pe.fold(text)
    assert "case 1 | 2:" in out and "case -3:" in out and "k = 32" in out and st["folded"] == 1


def test_docstrings_strings_and_names_are_not_touched():
    text = src('"""Doc with 60 * 60 inside."""\nname = "60 * 60"\nnote = \'2 ** 10\'\nS = 60 * 60')
    out, st = pe.fold(text)
    assert '"""Doc with 60 * 60 inside."""' in out and 'name = "60 * 60"' in out and "'2 ** 10'" in out
    assert "S = 3600" in out and st["folded"] == 1


def test_the_verification_gate_refuses_an_edit_that_does_not_match_the_tree(monkeypatch):
    real = pe._collect

    def lying(node, cache, starts, out):
        real(node, cache, starts, out)
        for i, (s, e, rep, n, v) in enumerate(out):
            out[i] = (s, e, b"999", n, v)                 # parses fine, but is not the node's value

    monkeypatch.setattr(pe, "_collect", lying)
    text = src("S = 60 * 60 * 24")
    out, st = pe.fold(text)
    assert out is text and st["reason"] == "verify_fail"


def test_a_fault_inside_the_fold_leaves_the_block_unchanged(monkeypatch):
    monkeypatch.setattr(pe, "_collect", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    text = src("S = 60 * 60 * 24")
    out, st = pe.fold(text)
    assert out is text and st["reason"] == "error"
    out2, st2 = pe.fold_cached(text)
    assert out2 is text and st2["reason"] == "error"


# ------------------------------------------------------------------------- the request entry

CODE = src("SECONDS = 60 * 60 * 24\nMB = 1024 * 1024")
EXPLAIN = "Please explain what this code does.\n\n"


def fence(code: str, tag: str = "python") -> str:
    return f"```{tag}\n{code}```\n"


def user(content):
    return {"role": "user", "content": content}


def body_of(*msgs, tools=None):
    b = {"model": "claude-sonnet-4-5", "max_tokens": 1024, "system": "sys", "messages": list(msgs)}
    if tools:
        b["tools"] = tools
    return b


def text_of(msg) -> str:
    c = msg["content"]
    return c if isinstance(c, str) else "".join(x.get("text", "") for x in c)


def test_off_returns_the_callers_own_body_and_does_no_work():
    b = body_of(user(EXPLAIN + fence(CODE)))
    out, ctx = pe.run(b, mode="off")
    assert out is b and ctx is None and pe.COUNTERS.snapshot() == {}
    out, ctx = pe.run(b, mode="bogus")
    assert out is b and ctx is None


def test_on_folds_a_user_fence_and_never_mutates_the_callers_objects():
    e0 = user("an earlier question")
    b = body_of(e0, {"role": "assistant", "content": "an answer"}, user(EXPLAIN + fence(CODE)),
                tools=[{"name": "t"}])
    before = copy.deepcopy(b)
    out, ctx = pe.run(b, mode="on", session="s")
    assert out is not b and b == before                       # the caller's dicts were not touched
    assert "SECONDS = 86400" in text_of(out["messages"][2]) and "MB = 1048576" in text_of(out["messages"][2])
    assert out["system"] is b["system"] and out["tools"] is b["tools"]
    assert out["messages"][0] is e0 and out["messages"][1] is b["messages"][1]   # the prefix keeps its objects
    assert ctx.applied and ctx.folded == 2 and ctx.chars_saved > 0 and ctx.tail_chars == ctx.chars_saved


def test_shadow_records_what_it_would_do_and_leaves_the_body_byte_identical():
    b = body_of(user(EXPLAIN + fence(CODE)))
    wire = json.dumps(b, sort_keys=True)
    sink = lk.MemorySink()
    out, ctx = pe.run(b, mode="shadow", session="s", sink=sink)
    assert out is b and json.dumps(out, sort_keys=True) == wire
    assert ctx is not None and not ctx.applied and ctx.chars_saved > 0
    snap = pe.COUNTERS.snapshot()
    assert snap["would_save_chars.shadow"] == ctx.chars_saved and not any(k.startswith("saved_chars") for k in snap)
    assert [(e.mode, e.action, e.applied) for e in sink.events] == [("shadow", "shadow", False)]


def test_on_with_nothing_to_fold_returns_the_callers_body():
    for b, why in ((body_of(user("just a question with no code")), "no_python_fence"),
                   (body_of(user(EXPLAIN + fence(src("x = n * 60")))), "nothing_to_fold")):
        sink = lk.MemorySink()
        out, ctx = pe.run(b, mode="on", sink=sink)
        assert out is b and not ctx.applied
        assert [e.action for e in sink.events] == ["skip:" + why]


def test_a_fault_leaves_the_body_unchanged_and_is_counted(monkeypatch):
    monkeypatch.setattr(pe, "_plan", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    b = body_of(user(EXPLAIN + fence(CODE)))
    sink = lk.MemorySink()
    out, ctx = pe.run(b, mode="on", sink=sink)
    assert out is b and ctx is None and pe.COUNTERS.snapshot()["error"] == 1
    assert sink.events[0].action == "skip:error" and sink.events[0].reason.startswith("error:")
    out2, ctx2 = pe.run({"messages": "not a list"}, mode="on")
    assert ctx2 is None


def numbered(code: str) -> str:
    return "".join(f"{i + 1:6d}\t{line}\n" for i, line in enumerate(code.splitlines()))


@pytest.mark.parametrize("mode", ["on", "shadow"])
def test_a_tool_result_is_counted_and_never_folded(mode):
    b = body_of(user("explain this file"),
                {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "Read",
                                                   "input": {"file_path": "/x/app.py"}}]},
                user([{"type": "tool_result", "tool_use_id": "t1", "content": numbered(CODE)}]))
    wire = json.dumps(b, sort_keys=True)
    out, ctx = pe.run(b, mode=mode)
    assert out is b and json.dumps(out, sort_keys=True) == wire
    assert pe.COUNTERS.snapshot()["reach.tool_result.py"] == len(numbered(CODE))


def test_assistant_turns_are_never_folded():
    b = body_of(user("explain this"), {"role": "assistant", "content": EXPLAIN + fence(CODE)}, user("thanks"))
    out, ctx = pe.run(b, mode="on")
    assert out is b


@pytest.mark.parametrize("tag", ["js", "", "javascript", "c", "pythonic", "python-repl", "text"])
def test_only_fences_tagged_python_are_folded(tag):
    b = body_of(user(EXPLAIN + fence(CODE, tag)))
    out, ctx = pe.run(b, mode="on")
    assert out is b, tag
    assert not any(k.startswith("saved_chars") for k in pe.COUNTERS.snapshot())


@pytest.mark.parametrize("tag", ["python", "py", "python3", "py3", "Python", "PY"])
def test_every_python_tag_is_folded(tag):
    out, ctx = pe.run(body_of(user(EXPLAIN + fence(CODE, tag))), mode="on")
    assert ctx.applied and "SECONDS = 86400" in text_of(out["messages"][0])


def test_an_unclosed_or_indented_fence_is_left_alone():
    for text in (EXPLAIN + "```python\n" + CODE, EXPLAIN + "  ```python\n" + CODE + "  ```\n"):
        b = body_of(user(text))
        out, ctx = pe.run(b, mode="on")
        assert out is b


# ------------------------------------------------------------------------------- the gates

def test_the_class_gate_reads_the_messages_own_prose_with_its_fences_removed():
    code = src('def f():\n    raise ValueError("error")  # the failure case\nSECONDS = 60 * 60')
    whole = EXPLAIN + fence(code)
    assert tc.classify_text(whole).name == "code_fix"          # read whole, this message would be blocked
    assert tc.classify_text(EXPLAIN).name == "explain"         # read as prose, it passes
    out, ctx = pe.run(body_of(user(whole)), mode="on")
    assert ctx.applied and "SECONDS = 3600" in text_of(out["messages"][0])
    assert 'raise ValueError("error")' in text_of(out["messages"][0])


@pytest.mark.parametrize("prose,folds", [
    ("Please explain this code.", True), ("Summarize what this module does.", True),
    ("Review this code and tell me what you think.", True), ("Fix the bug in this.", False),
    ("It crashes with an exception, why?", False), ("Write a function that does the same.", False),
    ("", False), ("hello", False),
])
def test_only_explain_summarize_and_review_messages_are_folded(prose, folds):
    b = body_of(user((prose + "\n\n" if prose else "") + fence(CODE)))
    out, ctx = pe.run(b, mode="on")
    assert (out is not b) == folds, prose
    if not folds:
        assert any(k.startswith("class_gate.") for k in pe.COUNTERS.snapshot())


def test_the_same_history_folds_to_the_same_bytes_on_every_later_turn():
    m0 = user(EXPLAIN + fence(CODE))
    out1, _ = pe.run(body_of(m0), mode="on")
    later = user("Now fix the bug in main() and write a new function.")
    t2 = body_of(m0, {"role": "assistant", "content": "It converts durations."}, later)
    pe.memo_clear()                                            # a cold recompute must give the same bytes
    out2, ctx2 = pe.run(t2, mode="on")
    assert text_of(out2["messages"][0]) == text_of(out1["messages"][0]) != text_of(m0)
    assert out2["messages"][2] is later                        # the later, un-fenced turn is untouched
    t3 = body_of(m0, t2["messages"][1], later, {"role": "assistant", "content": "ok"}, user("and then?"))
    out3, _ = pe.run(t3, mode="on")
    assert text_of(out3["messages"][0]) == text_of(out1["messages"][0])


@pytest.mark.parametrize("val", ["1", "true", "yes", "please"])
def test_the_literal_header_leaves_the_whole_request_alone(val):
    b = body_of(user(EXPLAIN + fence(CODE)))
    sink = lk.MemorySink()
    out, ctx = pe.run(b, mode="on", headers={"x-cheaper-literal": val}, sink=sink)
    assert out is b and ctx is None and sink.events[0].action == "skip:literal_header"


@pytest.mark.parametrize("val", ["0", "false", "off", "no", " OFF "])
def test_a_literal_header_set_to_a_false_word_does_not_block(val):
    out, ctx = pe.run(body_of(user(EXPLAIN + fence(CODE))), mode="on", headers={"x-cheaper-literal": val})
    assert ctx.applied


def test_block_content_keeps_its_other_keys_and_untouched_blocks_keep_their_identity():
    blk = {"type": "text", "text": EXPLAIN + fence(CODE), "cache_control": {"type": "ephemeral"}}
    more = {"type": "text", "text": "and another thing"}
    b = body_of(user([blk, more]))
    out, ctx = pe.run(b, mode="on")
    nb = out["messages"][0]["content"]
    assert nb[0]["cache_control"] == {"type": "ephemeral"} and "SECONDS = 86400" in nb[0]["text"]
    assert nb[1] is more and blk["text"] == EXPLAIN + fence(CODE)


def test_a_fence_in_a_later_block_is_gated_by_the_prose_of_the_whole_message():
    prose = {"type": "text", "text": "Please explain this."}
    code = {"type": "text", "text": fence(CODE)}
    out, ctx = pe.run(body_of(user([prose, code])), mode="on")
    assert ctx.applied and out["messages"][0]["content"][0] is prose
    out, ctx = pe.run(body_of(user([{"type": "text", "text": "Fix this bug."}, code])), mode="on")
    assert not ctx.applied


# ----------------------------------------------------------------------------- the ledger row

class Rec:
    def __init__(self):
        self.rows = []

    def __call__(self, layer, **kw):
        self.rows.append((layer, kw))


USAGE = {"usage_source": "body", "status": 200, "request_id": "req_1", "input_tokens": 10,
         "cache_read": 1000, "cache_create_5m": 5, "cache_create_1h": 0}


def test_one_row_per_request_with_an_estimate_a_basis_a_class_and_no_dollars():
    out, ctx = pe.run(body_of(user(EXPLAIN + fence(CODE))), mode="on", session="sess")
    rec = Rec()
    pe.post_usage(ctx, USAGE, record_event=rec, model="claude-sonnet-4-5")
    [(layer, kw)] = rec.rows
    n = pe.est_tokens_saved(ctx.chars_saved)
    assert layer == "partial_eval" and n >= 1 and kw["tokens_avoided"] == n and kw["tokens_spent"] == 0
    assert kw["token_class"] == "cache_read" and kw["basis"] == "chars_div_4_est"
    assert kw["model"] == "claude-sonnet-4-5" and kw["request_id"] == "req_1" and kw["session"] == "sess"
    assert not any("dollar" in k for k in kw)                  # the writer values it; this layer stores none
    assert kw["detail"] == {"tail_tokens": n, "history_tokens": 0, "folded": 2, "blocks": 1}
    snap = pe.COUNTERS.snapshot()
    assert snap["reach.input_tokens"] == 1015 and snap["reach.requests_with_usage"] == 1 and snap["row.recorded"] == 1


def test_the_tail_and_the_history_are_split_in_the_row_detail():
    older = user(EXPLAIN + fence(src("A = 60 * 60 * 24 * 7\nB = 2 ** 20\nC = 3 * 7 * 11")))
    b = body_of(older, {"role": "assistant", "content": "ok"}, user(EXPLAIN + fence(CODE)))
    out, ctx = pe.run(b, mode="on")
    rec = Rec()
    pe.post_usage(ctx, USAGE, record_event=rec, model="m")
    d = rec.rows[0][1]["detail"]
    assert d["history_tokens"] >= 1 and d["tail_tokens"] >= 1 and ctx.hist_chars > 0 and ctx.tail_chars > 0
    assert rec.rows[0][1]["tokens_avoided"] == pe.est_tokens_saved(ctx.chars_saved)


def test_shadow_unreported_usage_and_missing_ids_write_no_row_and_nothing_raises():
    b = body_of(user(EXPLAIN + fence(CODE)))
    rec = Rec()
    _o, shadow_ctx = pe.run(b, mode="shadow")
    pe.post_usage(shadow_ctx, USAGE, record_event=rec, model="m")
    _o, ctx = pe.run(b, mode="on")
    pe.post_usage(ctx, dict(USAGE, usage_source="estimate"), record_event=rec, model="m")
    pe.post_usage(ctx, dict(USAGE, status=529), record_event=rec, model="m")
    pe.post_usage(ctx, {k: v for k, v in USAGE.items() if k != "request_id"}, record_event=rec, model="m")
    pe.post_usage(ctx, USAGE, record_event=None, model="m")
    pe.post_usage(None, USAGE, record_event=rec, model="m")
    pe.post_usage(ctx, USAGE, record_event=lambda *a, **k: (_ for _ in ()).throw(OSError("disk")), model="m")
    pe.post_usage(ctx, "not a mapping", record_event=rec, model="m")
    assert rec.rows == []
    snap = pe.COUNTERS.snapshot()
    assert snap["usage_unreported"] >= 3 and snap["record_error"] == 1 and snap["row.skipped_no_writer_or_id"] == 2


# ------------------------------------------------------------------- seam shape and switches

@pytest.fixture()
def registered(monkeypatch):
    if pe.LAYER not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", tuple(lk.LAYERS) + (pe.LAYER,))


def test_pre_forward_follows_the_mode_and_every_kill_switch(registered):
    b = body_of(user(EXPLAIN + fence(CODE)))
    on = {"CHEAPER_LAYER_PARTIAL_EVAL": "on"}
    out, ctx = pe.pre_forward(b, env=on)
    assert ctx.applied and out is not b
    out, ctx = pe.pre_forward(b, env={"CHEAPER_LAYER_PARTIAL_EVAL": "shadow"})
    assert out is b and ctx is not None and not ctx.applied
    for env, headers in (({}, None), (dict(on, CHEAPER_LAYERS_DISABLE="1"), None),
                         (on, {"x-cheaper-layers-off": "partial_eval"}), (on, {"x-cheaper-layers-off": "all"})):
        out, ctx = pe.pre_forward(b, env=env, headers=headers)
        assert out is b and ctx is None, (env, headers)
    out, ctx = pe.pre_forward(b, provider="openai", env=on)
    assert out is b and ctx is None


def test_a_body_that_is_not_an_anthropic_messages_body_is_returned_as_is():
    for bad in (None, "x", [], {"messages": []}, {"model": "m", "messages": "no"}):
        out, ctx = pe.run(bad, mode="on")
        assert out is bad and ctx is None


# --------------------------------------------------------------------- latency and privacy

def test_p95_overhead_is_far_under_the_critical_path_budget():
    msgs = []
    for i in range(12):
        msgs += [user(EXPLAIN + fence(src(f"S{i} = 60 * 60 * {i + 2}"))), {"role": "assistant", "content": "ok"}]
    b = body_of(*msgs, user("thanks"))
    cold = []
    for _ in range(15):
        pe.memo_clear()
        with lk.timed() as t:
            out, ctx = pe.run(b, mode="on")
        cold.append(t.ms)
    assert ctx.applied and ctx.folded == 12
    assert lk.p95(cold) < lk.LATENCY_BUDGET_MS
    big = (PAD * 28) + "S = 60 * 60\n"
    assert len(big) < pe.MAX_BLOCK_CHARS
    t0 = time.perf_counter()
    out, st = pe.fold(big)
    ms = (time.perf_counter() - t0) * 1000.0
    # One cold pass over the largest block allowed. It took 240 and 269 ms on the shared CI runner (runs 51319363086 and
    # 51320718882), which is the case ci_budget exists for. Anywhere else the limit is still the product's 200 ms.
    assert st["reason"] == "ok" and ms < latency_budget_ms(), (st["reason"], ms)


def test_no_prompt_text_reaches_an_event_a_counter_or_a_row():
    sink, rec = lk.MemorySink(), Rec()
    out, ctx = pe.run(body_of(user(EXPLAIN + fence(CODE))), mode="on", sink=sink, session="s")
    pe.post_usage(ctx, USAGE, record_event=rec, model="m")
    blob = json.dumps([e.to_dict() for e in sink.events]) + json.dumps(pe.COUNTERS.snapshot()) + json.dumps(rec.rows)
    for needle in ("SECONDS", "86400", "helper_", "padding", "explain what"):
        assert needle not in blob, needle


def test_the_layer_is_registered_with_a_switch_and_is_off_by_default():
    import features
    assert pe.LAYER in lk.LAYERS
    assert lk.layer_mode(pe.LAYER, env={}) == "off"
    assert lk.layer_mode(pe.LAYER, env={"CHEAPER_LAYER_PARTIAL_EVAL": "on"}) == "on"
    assert lk.layer_mode(pe.LAYER, {"x-cheaper-layers-off": "partial_eval"},
                         {"CHEAPER_LAYER_PARTIAL_EVAL": "on"}) == "off"
    row = features.BY_ID[pe.LAYER]
    assert (row.env, row.wired, row.live, row.states) == ("CHEAPER_LAYER_PARTIAL_EVAL", True, True, features.MODES)
    assert row.default == "off" and row.tier is None and row.proof
