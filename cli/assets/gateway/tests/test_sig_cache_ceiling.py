"""Known-answer tests for `scripts/sig_cache_ceiling.py` (array-truncation set, `sig_cache` step zero).

The script is the instrument behind a boundary doc (`docs/infra-savings/2026-12-21-array-trunc-set-sig-cache.md`):
it says how often one Python function head repeats inside a single request and what that is worth. A
measurement that nobody can falsify is a claim, so every expected number below is COUNTED BY HAND from a literal
string (the lengths are asserted first, so a mistyped fixture fails loudly instead of shifting the answer).

Only the pure functions are tested. `corpus()` and `build_scenarios()` read the repository and `git`, so their
output moves with the tree; the doc records the commit they were run at.
"""

import os
import sys

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "scripts"))

import sig_cache_ceiling as C  # noqa: E402

# 70 characters: "def build(" (10) + "a, b, ..., t" (20 letters, 19 separators of 2) = 58 + "):" (2)
LONG_HEAD = "def build(a, b, c, d, e, f, g, h, i, j, k, l, m, n, o, p, q, r, s, t):"
POINTER = C.pointer_for("build")          # "def build(...)  # signature as above"


def test_hand_counts_of_the_fixture_are_right():
    assert len(LONG_HEAD) == 70
    assert POINTER == "def build(...)  # signature as above"
    assert len(POINTER) == 36
    # tok_hi = int(chars / 3.5) + 1, tok_lo = int(chars / 4.5) + 1
    assert (C.tok_hi(LONG_HEAD), C.tok_lo(LONG_HEAD)) == (21, 16)
    assert (C.tok_hi(POINTER), C.tok_lo(POINTER)) == (11, 9)


# --- the head scanner --------------------------------------------------------------------------------


def test_scan_finds_single_line_async_and_multi_line_heads():
    src = "\n".join([
        "def one(a, b):",
        "    return a",
        "",
        "async def two(x: int) -> int:",
        "    return x",
        "",
        "def three(",
        "    first: int,",
        "    second: str = 'x',",
        ") -> None:",
        "    pass",
    ])
    heads = C.scan_heads(src)
    assert [h["name"] for h in heads] == ["one", "two", "three"]
    assert [h["lines"] for h in heads] == [1, 1, 4]


def test_scan_rejects_a_truncated_head_and_a_non_def_that_looks_like_one():
    # git cuts a hunk-header function context at 80 bytes: the head is unfinished and must not count.
    assert C.scan_heads("def partial(a, b,") == []
    # a call and a name that merely starts with "def" are not heads
    assert C.scan_heads("define(a)\nx = default(1)\ndefault_value = 3") == []


def test_scan_agrees_with_ast_on_a_real_module_positive_control():
    import ast
    path = os.path.join(HERE, "..", "app", "more_layers.py")
    with open(path, encoding="utf-8") as fh:
        src = fh.read()
    expected = sum(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in ast.walk(ast.parse(src)))
    assert expected >= 3, "the control file must hold functions or this proves nothing"
    assert len(C.scan_heads(src)) == expected


def test_prefix_strippers_known_answers():
    assert C.strip_read("     3\u2192    def g(x):") == "    def g(x):"
    assert C.strip_read("    12\tdef g(x):") == "def g(x):"
    assert C.strip_grep("cli/a/b.py:12:def g(x):") == "def g(x):"
    assert C.strip_diff(" def g(x):\n+def h(y):\n-def old(z):\n@@ -1,3 +1,3 @@ def ctx(") == "def g(x):\ndef h(y):\ndef old(z):"


# --- the measurement ---------------------------------------------------------------------------------


def test_first_occurrence_stays_full_and_each_later_one_nets_the_hand_counted_saving():
    blocks = [("read", LONG_HEAD + "\n    pass"), ("grep", LONG_HEAD), ("grep", LONG_HEAD)]
    m = C.measure(blocks)
    assert m["heads"] == 3 and m["repeat_heads_text"] == 2       # the first is full, two are pointers
    assert m["gross_hi"] == 2 * 21 and m["pointer_hi"] == 2 * 11
    assert m["net_hi"] == 2 * (21 - 11) == 20                   # 10 per hit, hand counted above
    assert m["net_lo"] == 2 * (16 - 9) == 14
    assert m["net_after_legend_hi"] == 20 - C.tok_hi(C.LEGEND)  # the one-time legend is charged once


def test_a_pointer_that_is_not_shorter_than_its_head_saves_nothing_not_a_negative():
    short = "def f(a):"                       # 9 chars: 3 tokens (hi); the pointer is longer
    m = C.measure([("read", short), ("grep", short)])
    assert m["repeat_heads_text"] == 1
    assert m["net_hi"] == 0 and m["net_lo"] == 0 and m["net_after_legend_hi"] == 0


def test_a_changed_signature_is_not_a_repeat_negative_control():
    # After an edit the same function shows a new head. A pointer "as above" would then be false.
    old, new = "def f(a, b, c, d):", "def f(a, b, c, d, e):"
    m = C.measure([("read", old), ("grep", new)])
    assert m["heads"] == 2 and m["repeat_heads_text"] == 0 and m["net_hi"] == 0


def test_only_the_ast_key_sees_a_reformatted_signature():
    a, b = "def f(a,b):", "def f(a, b):  # same signature, spaced and commented"
    m = C.measure([("read", a), ("grep", b)])
    assert m["repeat_heads_text"] == 0                           # the text differs
    assert m["repeat_heads_ast_only"] == 1                       # the semantic key matches
    assert m["ast_only_lift_tokens_hi"] > 0


def test_no_repeats_means_zero_and_a_stated_zero_is_not_an_empty_scan():
    m = C.measure([("read", "def a(x):\n    pass\ndef b(y):\n    pass"), ("grep", "def c(z):")])
    assert m["heads"] == 3, "the scan must have inspected the heads for a zero to mean anything"
    assert m["repeat_heads_text"] == 0 and m["net_hi"] == 0 and m["net_share_hi_pct"] == 0.0


def test_the_result_is_a_function_of_the_blocks_only_and_in_order():
    blocks = [("read", LONG_HEAD), ("grep", LONG_HEAD)]
    a, b = C.measure(blocks), C.measure(list(blocks))
    a.pop("measure_ms"), b.pop("measure_ms")
    assert a == b
    # prefix-causal: adding a later block cannot change what the earlier blocks contributed
    first = C.measure(blocks[:1])
    assert first["repeat_heads_text"] == 0
    assert C.measure(blocks)["repeat_heads_text"] == 1
