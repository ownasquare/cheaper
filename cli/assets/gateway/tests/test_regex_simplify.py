"""regex_simplify: known-answer, differential and mutant-facing tests.

THE CLAIM UNDER TEST
--------------------
A shorter pattern is kept only when Python's own `re` parser returns the same tree for it as for the
original under the call's flags. These tests check that claim from both sides:

* the SPEC FLOOR (section 4.3): a redundant group is removed and a necessary one is kept; a pattern
  under 20 characters is skipped; one marked as needing its exact form is skipped; and what the layer
  would log, the tokens saved, is the exact character difference over 3.5 rounded down;
* a DIFFERENTIAL run per rewrite: compile the old and the new pattern, run `search`, `match`,
  `fullmatch`, `findall`, `split`, `sub` and `finditer` over a generated corpus (the hand-written
  samples, every one-character deletion, substitution and insertion of them over their own alphabet
  plus Unicode digits and newlines, and seeded random strings) and require identical results;
* UNSAFE REWRITES the spec or a first guess would make (`[0-9]` to `\\d`, dropping `(?:...)` before a
  quantifier, unescaping `\\{`, `\\.`, a middle `\\-`): the same differential run must find the
  divergence, which proves the harness can fail, and the gate must refuse each one;
* a GATE MUTANT: with the gate forced to say "same", the lexer's own wrong proposals get through, so the
  tests that guard against that go red; the gate, not the lexer, is what protects.

Every expected value below is written by hand from the pattern, not copied from the code's output.
"""

from __future__ import annotations

import ast
import json
import os
import random
import re
import subprocess
import sys
from collections import Counter

import pytest
from ci_budget import latency_budget_ms  # shared CI runners are slower than a developer Mac

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import layer_kit as lk  # noqa: E402  (path added by conftest)
import regex_simplify as rs  # noqa: E402
import regex_simplify_measure as meas  # noqa: E402

I = re.I

# ------------------------------------------------------------------ the differential harness

_OPS = ("search", "match", "fullmatch", "findall", "split", "sub", "spans")


def _outcome(rx, s):
    out = []
    for op in _OPS:
        if op == "findall":
            out.append(rx.findall(s))
        elif op == "split":
            out.append(rx.split(s))
        elif op == "sub":
            out.append(rx.sub("<>", s))
        elif op == "spans":
            out.append([m.span() for m in rx.finditer(s)])
        else:
            m = getattr(rx, op)(s)
            out.append(None if m is None else (m.span(), m.groups(), m.groupdict()))
    return out


def _corpus(samples, seed=7, extra=300):
    alpha = sorted(set("".join(samples)) | set("\u0663\u00e9_-./ \n"))
    rnd = random.Random(seed)
    out = set(samples)
    for s in list(samples):
        for i in range(len(s)):
            out.add(s[:i] + s[i + 1:])
            for c in alpha:
                out.add(s[:i] + c + s[i + 1:])
                out.add(s[:i] + c + s[i:])
        out.update((s + "\n", "\n" + s, s + s))
    for _ in range(extra):
        out.add("".join(rnd.choice(alpha) for _ in range(rnd.randint(0, 12))))
    return sorted(out)


def differ(old, new, flags, samples):
    """(strings on which the two patterns behave differently, samples the old pattern matches)."""
    a, b = re.compile(old, flags), re.compile(new, flags)
    diffs = [s for s in _corpus(samples) if _outcome(a, s) != _outcome(b, s)]
    matched = sum(1 for s in samples if a.search(s))
    return diffs, matched


def block(literal, call="re.compile({})", head="import re\n\n"):
    return head + "PAT = " + call.format(literal) + "\n"


def reasons(res):
    return dict(res.skipped)


# --------------------------------------------------------------- cases the rewrite must make
# (old pattern, the shorter pattern written by hand, flags, samples the old pattern should match)
SAFE = [
    pytest.param(
        r"^https?:\/\/[a-z0-9\.\-]+\/[a-z]+\.html$", r"^https?://[a-z0-9.-]+/[a-z]+\.html$", 0,
        ["https://example.com/page.html", "http://a-b.org/x.html", "http://a.b/c.htm"],
        id="escaped_slash_and_class_punctuation"),
    pytest.param(
        r"^[\.\*\+\?\(\)]{3}[\{\}\$]+x\/y$", r"^[.*+?()]{3}[{}$]+x/y$", 0,
        [".*?{x/y", "(((}}$x/y", "..+{$x/y"], id="every_metacharacter_in_a_class"),
    pytest.param(
        r"^value\{2}=[a-z0-9]+\/end$", r"^value\{2}=[a-z0-9]+/end$", 0,
        ["value{2}=abc1/end", "value{22}=a/end", "value2=ab/end"], id="brace_escape_is_kept"),
    pytest.param(
        r"^(\d+)\s\w+\b\/\n\t\1$", r"^(\d+)\s\w+\b/\n\t\1$", 0,
        ["12 ab/\n\t12", "7 x/\n\t7"], id="letter_and_digit_escapes_are_kept"),
    pytest.param(
        "\n^ \\d+ \\/ [a-z]+   # id slash name\n(?:\\.txt)? $\n",
        "\n^ \\d+ / [a-z]+   # id slash name\n(?:\\.txt)? $\n", re.X,
        ["12/ab", "9/x.txt", "12/ab.txt\n"], id="verbose_flag_goes_to_the_gate"),
    pytest.param(
        r"^(?:hello)\/(?:world)\/[a-z]+$", r"^hello/world/[a-z]+$", I,
        ["Hello/World/abc", "HELLO/world/XYZ"], id="short_flag_alias_re_I"),
    pytest.param(
        r"^(?:https?)://(?:[a-z0-9.-]+)/(?:\d+)$", r"^https?://[a-z0-9.-]+/\d+$", 0,
        ["http://a.b/12", "https://x-y.z/\u0663", "https://a/x"], id="redundant_groups"),
    pytest.param(
        r"^(?:ab)+(?:x)(?:y|z)$", r"^(?:ab)+x(?:y|z)$", 0,
        ["ababxy", "abxz", "xy"], id="one_redundant_among_necessary"),
    pytest.param(
        r"(?:foo|bar|baz|qux|quux)", r"foo|bar|baz|qux|quux", 0,
        ["foo", "a baz b", "quux"], id="whole_pattern_alternation"),
    pytest.param(
        r"^(?:(?:ab)c)d(?:e)[0-9]$", r"^abcde[0-9]$", 0,
        ["abcde5", "abcde\u0663"], id="nested_groups"),
    pytest.param(
        r"^(ab)(?:cd)(?P<name>ef)\1(?:gh)$", r"^(ab)cd(?P<name>ef)\1gh$", 0,
        ["abcdefabgh"], id="capture_groups_keep_their_numbers_and_names"),
    pytest.param(
        r"^(?=(?:ab))ab(?i:cd)(?<!x)(?:ef)[0-9]$", r"^(?=ab)ab(?i:cd)(?<!x)ef[0-9]$", 0,
        ["abCDef5", "abcdef5"], id="lookaround_and_scoped_flag_groups_are_left_alone"),
]


@pytest.mark.parametrize("old,new,flags,samples", SAFE)
def test_the_shorter_pattern_is_the_hand_written_one(old, new, flags, samples):
    res = rs.simplify_pattern(old, flags)
    assert res.pattern == new
    assert res.saved == len(old) - len(new) > 0
    assert set(res.rules) <= set(rs.RULES)


@pytest.mark.parametrize("old,new,flags,samples", SAFE)
def test_differential_the_two_patterns_agree_on_the_corpus(old, new, flags, samples):
    diffs, matched = differ(old, new, flags, samples)
    assert matched >= 1, "a corpus no sample matches proves nothing"
    assert diffs == []


@pytest.mark.parametrize("old,new,flags,samples", SAFE)
def test_the_gate_signature_of_both_patterns_is_identical(old, new, flags, samples):
    assert rs._sig(old, flags, False) == rs._sig(new, flags, False)


# ------------------------------------------------------------------------- the spec floor


def test_spec_redundant_group_is_removed():
    res = rs.simplify_source(block('r"^(?:https?)://(?:[a-z0-9.-]+)/(?:\\d+)$"'))
    assert res.text == block('r"^https?://[a-z0-9.-]+/\\d+$"')
    assert res.changed and len(res.edits) == 1


def test_spec_necessary_group_is_kept():
    src = block(r'r"^(?:ab)+(?:cd|ef)(?:gh){2,3}(?:ij)?$"')
    stats = Counter()
    res = rs.simplify_source(src, stats=stats)
    assert res.text == src and not res.changed
    # All four groups were proposed, and the gate refused all four (not the lexer's modesty).
    assert stats["proposed.group"] == 4 and stats["refused.group"] == 4 and stats["accepted.group"] == 0


def test_spec_pattern_under_20_chars_is_skipped():
    short = block('r"(?:a)(?:b)(?:c)"')                          # 15 characters
    res = rs.simplify_source(short)
    assert res.text == short and reasons(res) == {"short": 1}
    nineteen = r"(?:abcdefghijklmno)"
    twenty = r"(?:abcdefghijklmnop)"
    assert (len(nineteen), len(twenty)) == (19, 20)
    assert rs.simplify_pattern(nineteen).pattern == nineteen
    assert rs.simplify_pattern(nineteen).reason == "short"
    assert rs.simplify_pattern(twenty).pattern == "abcdefghijklmnop"


@pytest.mark.parametrize("marker", ["# cheaper:exact", "# CHEAPER:EXACT", "# regex-exact: do not touch"])
def test_spec_pattern_marked_exact_is_skipped(marker):
    lit = r'r"^(?:https?)://(?:[a-z0-9.-]+)/(?:\d+)$"'
    same_line = "import re\n\nPAT = re.compile(" + lit + ")  " + marker + "\n"
    line_above = "import re\n\n" + marker + "\nPAT = re.compile(" + lit + ")\n"
    for src in (same_line, line_above):
        res = rs.simplify_source(src)
        assert res.text == src and reasons(res) == {"marked_exact": 1}
    far = "import re\n\n" + marker + "\n\n\nPAT = re.compile(" + lit + ")\n"
    assert rs.simplify_source(far).changed          # two lines away is not "its own line or the one above"


def test_spec_tokens_saved_is_the_character_difference_over_three_and_a_half_rounded_down():
    old = block('r"^(?:https?)://(?:[a-z0-9.-]+)/(?:\\d+)$"')
    res = rs.simplify_source(old)
    assert res.saved_chars == len(old) - len(res.text) == 12            # three groups, four characters each
    assert res.est_tokens_saved == 3                                     # int(12 / 3.5)
    assert res.edits[0].saved == 12 and res.edits[0].rules == ("group", "group", "group")
    two = rs.simplify_source(block(r'r"^value/path\/to\/[a-z0-9]+$"'))   # two characters saved
    assert two.saved_chars == 2 and two.est_tokens_saved == 0           # 2 / 3.5 floors to 0, never 1
    assert rs.SourceResult("x").est_tokens_saved == 0


# ---------------------------------------------------------- unsafe rewrites: the harness must see them

UNSAFE = [
    pytest.param(r"^[0-9]{3}$", r"^\d{3}$", ["123", "\u0663\u0663\u0663"], id="digit_class_to_backslash_d"),
    pytest.param(r"^(?:ab)+$", r"^ab+$", ["abab"], id="group_dropped_before_a_quantifier"),
    pytest.param(r"^[a\-z]+$", r"^[a-z]+$", ["a-z", "abc"], id="middle_hyphen_unescaped"),
    pytest.param(r"^a\{2}$", r"^a{2}$", ["a{2}", "aa"], id="brace_unescaped"),
    pytest.param(r"^[\b]$", r"^\b$", ["\x08", ""], id="backspace_class_to_word_boundary"),
    pytest.param(r"^a\.b$", r"^a.b$", ["a.b", "axb"], id="dot_unescaped"),
    pytest.param(r"^(?:foo|bar)baz$", r"^foo|barbaz$", ["foobaz", "barbaz", "foo"],
                 id="alternation_group_dropped_inside_a_sequence"),
]


@pytest.mark.parametrize("old,new,samples", UNSAFE)
def test_unsafe_rewrite_diverges_on_the_corpus_and_the_gate_would_refuse_it(old, new, samples):
    diffs, matched = differ(old, new, 0, samples)
    assert matched >= 1
    assert diffs != [], "the differential harness failed to see a known-wrong rewrite"
    assert rs._sig(old, 0, False) != rs._sig(new, 0, False)


def test_ascii_digit_class_is_not_backslash_d_for_a_str_pattern():
    """The spec's own example. `\\d` is every Unicode decimal digit unless re.ASCII."""
    assert re.fullmatch(r"\d", "\u0663") and not re.fullmatch(r"[0-9]", "\u0663")
    # With re.ASCII the two agree on this string, but the parse trees still differ, so the gate refuses
    # the rewrite in every case rather than reasoning about which flags make it safe.
    assert re.fullmatch(r"\d", "\u0663", re.A) is None and re.fullmatch(r"[0-9]", "\u0663", re.A) is None
    assert rs._sig(r"[0-9]", re.A, False) != rs._sig(r"\d", re.A, False)


@pytest.mark.parametrize("pattern", [
    r"^[0-9]{3}-[0-9]{3}-[0-9]{4}$",
    r"^(?:ab)+(?:cd|ef)(?:gh){2,3}(?:ij)?$",
    r"^[a\-z]+@[a\-z]+\.[a-z]{2,4}$",
    r"^value\{2}=[a-z0-9]+end$",
    r"^(?:foo|bar)baz[a-z0-9]+$",
])
def test_a_pattern_with_nothing_safe_to_do_comes_back_unchanged(pattern):
    assert len(pattern) >= 20
    res = rs.simplify_pattern(pattern)
    assert res.pattern == pattern and res.saved == 0 and res.rules == ()


def test_lexer_never_proposes_a_middle_hyphen():
    assert rs._candidates(r"[a\-z]", '"') == []
    assert [p[1] for p in rs._candidates(r"[\-a]", '"')] == [((1, 3, "-"),)]       # first: fine
    assert [p[1] for p in rs._candidates(r"[a\-]", '"')] == [((2, 4, "-"),)]       # last: fine


def test_mutant_gate_that_always_says_same_lets_the_lexers_wrong_proposals_through(monkeypatch):
    """The gate, not the lexer, is the protection. With the gate disabled the necessary groups are
    dropped and the result is NOT the same matcher; with it enabled (every other test) they stay."""
    old = r"^(?:ab)+(?:cd|ef)(?:gh){2,3}(?:ij)?$"
    assert rs.simplify_pattern(old).pattern == old
    monkeypatch.setattr(rs, "_sig", lambda p, f, b: ("same",))
    broken = rs.simplify_pattern(old).pattern
    assert broken != old
    diffs, matched = differ(old, broken, 0, ["ababcdghgh", "abefgghghij"])
    assert matched >= 1 and diffs != []


# ------------------------------------------------------------------- source level: where it reads


def test_text_outside_the_literal_is_byte_for_byte_identical():
    old = ('import re  # keep this comment\n\n\n'
           'def f(x):\n'
           '    """doc  with   odd spacing"""\n'
           '    return {  "k" :1 }  # trailing\n\n'
           'NAME = "\u00e9\u00e8"; PAT = re.compile( r"^(?:https?)://(?:[a-z0-9.-]+)/x"  ,re.I )   # after\n'
           'tail = 1\n')
    res = rs.simplify_source(old)
    assert res.changed and len(res.edits) == 1
    e = res.edits[0]
    assert res.text[:e.start] == old[:e.start]
    assert res.text[e.start + len(e.repl):] == old[e.end:]
    assert old[e.start:e.end] == 'r"^(?:https?)://(?:[a-z0-9.-]+)/x"'      # non-ASCII before it on the line
    assert e.repl == 'r"^https?://[a-z0-9.-]+/x"'
    assert len(old) - len(res.text) == res.saved_chars == 8


def test_crlf_line_endings_and_a_multi_line_triple_quoted_literal():
    old = ('import re\r\n'
           'PAT = re.compile(\r\n'
           '    r"""\r\n'
           '    ^ \\d+ \\/ [a-z]+  # note\r\n'
           '    """, re.X)\r\n')
    # A literal whose body holds a carriage return is left alone: Python normalises it in the value.
    res = rs.simplify_source(old)
    assert res.text == old and reasons(res) == {"escaped_literal": 1}
    lf = old.replace("\r\n", "\n")
    res = rs.simplify_source(lf)
    assert res.changed and res.edits[0].repl.count("/") == 1 and "\\/" not in res.text


def test_bytes_literals_and_the_pattern_keyword():
    b = rs.simplify_source('import re\nPAT = re.compile(rb"^(?:abc)\\/(?:def)\\/[0-9]+$")\n')
    assert b.changed and b.edits[0].repl == 'rb"^abc/def/[0-9]+$"'
    kw = rs.simplify_source('import re\nPAT = re.compile(pattern=r"^(?:abc)\\/(?:def)\\/[0-9]+$")\n')
    assert kw.changed and kw.edits[0].repl == 'r"^abc/def/[0-9]+$"'


def test_non_raw_literals_are_read_only_when_they_have_no_backslash():
    plain = rs.simplify_source('import re\nPAT = re.compile("^(?:abc)(?:def)[0-9]+$")\n')
    assert plain.changed and plain.edits[0].repl == '"^abcdef[0-9]+$"'
    escaped = 'import re\nPAT = re.compile("^(?:abc)\\\\/(?:def)[0-9]+$")\n'
    res = rs.simplify_source(escaped)
    assert res.text == escaped and reasons(res) == {"escaped_literal": 1}


def test_implicit_concatenation_f_strings_and_names_are_not_literals():
    concat = 'import re\nPAT = re.compile(r"^(?:abcdef)" r"(?:ghijkl)$")\n'
    assert rs.simplify_source(concat).text == concat
    assert reasons(rs.simplify_source(concat)) == {"unreadable_literal": 1}
    fstr = 'import re\nX = 1\nPAT = re.compile(rf"^(?:abcdef){X}(?:ghijkl)$")\n'
    assert rs.simplify_source(fstr).text == fstr
    named = 'import re\nP = r"^(?:abcdef)(?:ghijkl)$"\nPAT = re.compile(P)\n'
    res = rs.simplify_source(named)
    assert res.text == named and reasons(res) == {"not_a_literal": 1}


def test_the_delimiter_character_is_never_unescaped():
    src = 'import re\nPAT = re.compile(r"^say \\"hello\\"\\/(?:now)$")\n'
    res = rs.simplify_source(src)
    assert res.changed
    assert res.edits[0].repl == 'r"^say \\"hello\\"/now$"'       # `\"` kept, `\/` and the group dropped
    single = rs.simplify_source("import re\nPAT = re.compile(r'^it\\'s(?:abcdefghijkl)$')\n")
    assert single.changed and "\\'" in single.edits[0].repl


# --------------------------------------------------------------------------- flags and the import


@pytest.mark.parametrize("call", [
    "re.compile({lit}, re.I)",
    "re.compile({lit}, flags=re.IGNORECASE)",
    "re.search({lit}, text, re.I | re.M)",
    "re.sub({lit}, '', text, 0, re.I)",
    "re.split({lit}, text, 0, re.M)",
    "re.findall({lit}, text, flags=re.I | re.S)",
    "re.subn({lit}, '', text)",
])
def test_known_flags_are_read_in_every_position_the_functions_take_them(call):
    lit = r'r"^(?:abc)\/(?:def)\/[0-9]+$"'
    src = "import re\ntext = ''\nX = " + call.format(lit=lit) + "\n"
    res = rs.simplify_source(src)
    assert res.changed and res.edits[0].repl == 'r"^abc/def/[0-9]+$"'


@pytest.mark.parametrize("call", [
    "re.compile({lit}, FLAGS)",
    "re.compile({lit}, *ARGS)",
    "re.compile({lit}, **KW)",
    "re.search({lit}, text, flags=get())",
    "re.compile({lit}, re.I | OTHER)",
])
def test_flags_it_cannot_read_leave_the_literal_alone(call):
    lit = r'r"^(?:abc)\/(?:def)\/[0-9]+$"'
    src = "import re\ntext = ''\nX = " + call.format(lit=lit) + "\n"
    res = rs.simplify_source(src)
    assert res.text == src and reasons(res) == {"unknown_flags": 1}


def test_verbose_through_a_call_still_reaches_the_gate_under_that_flag():
    src = ('import re\nPAT = re.compile(r"""\n^ \\d+ \\/ [a-z]+  # id / name\n(?:\\.txt)? $\n""", re.VERBOSE)\n')
    res = rs.simplify_source(src)
    assert res.changed and res.saved_chars == 1


def test_import_alias_is_followed_and_a_missing_import_is_not_assumed():
    lit = r'r"^(?:abc)\/(?:def)\/[0-9]+$"'
    aliased = "import re as rx\nPAT = rx.compile(" + lit + ")\n"
    assert rs.simplify_source(aliased).changed
    missing = "PAT = re.compile(" + lit + ")\n"
    assert reasons(rs.simplify_source(missing)) == {"no_import_re": 1}
    other = "import regex as re\nPAT = re.compile(" + lit + ")\n"
    assert reasons(rs.simplify_source(other)) == {"no_import_re": 1}
    wrong_module = "import re\nPAT = other.compile(" + lit + ")\n"
    assert rs.simplify_source(wrong_module).text == wrong_module


REBINDINGS = [
    "import regex as re",
    "from vendor import re",
    "re = make_re()",
    "def helper(re):\n    return re",
    "def re():\n    pass",
    "class re:\n    pass",
    "for re in modules:\n    pass",
    "with opener() as re:\n    pass",
    "try:\n    pass\nexcept OSError as re:\n    pass",
    "def g():\n    global re\n    re = None",
    "import re.vendored",
]


@pytest.mark.parametrize("rebind", REBINDINGS)
def test_a_name_rebound_anywhere_in_the_block_is_not_the_re_module(rebind):
    src = "import re\n" + rebind + "\nPAT = re.compile(r\"^(?:abc)\\/(?:def)\\/[0-9]+$\")\n"
    res = rs.simplify_source(src)
    assert res.text == src and reasons(res) == {"no_import_re": 1}


@pytest.mark.skipif(sys.version_info < (3, 10), reason="match statements need 3.10")
def test_a_match_capture_named_re_is_a_rebinding():
    src = ("import re\nmatch value:\n    case [re, *rest]:\n        pass\n"
           "PAT = re.compile(r\"^(?:abc)\\/(?:def)\\/[0-9]+$\")\n")
    assert rs.simplify_source(src).text == src


def test_a_literal_inside_a_function_body_is_found():
    src = ("import re\n\n"
           "A = re.compile(r\"^(?:https?)://(?:[a-z0-9.-]+)/\")\n"
           "def f(s):\n"
           "    return re.sub(r\"(?:\\d+)\\/(?:\\d+)\\/(?:\\d+)\", '', s, flags=re.I)\n"
           "B = re.compile(r\"^(?:ab)+$\")\n")
    res = rs.simplify_source(src)
    assert len(res.edits) == 2 and reasons(res).get("short") == 1
    assert len(list(ast.walk(ast.parse(res.text)))) == len(list(ast.walk(ast.parse(src))))


# ---------------------------------------------------------------------------- bounds, never raising


def test_literal_cap_is_a_count_not_a_clock():
    lines = ["import re"] + ["P%d = re.compile(r\"^(?:abcdefghijklmnop)$\")" % i
                             for i in range(rs.MAX_LITERALS + 1)]
    src = "\n".join(lines) + "\n"
    res = rs.simplify_source(src)
    assert len(res.edits) == rs.MAX_LITERALS and reasons(res)["too_many_literals"] == 1
    assert rs.simplify_source(src).text == res.text                # the same bytes on every turn


def test_oversized_source_is_not_scanned():
    big = "import re\n" + "x = 1\n" * (rs.MAX_SOURCE_CHARS // 6 + 10)
    assert len(big) > rs.MAX_SOURCE_CHARS
    res = rs.simplify_source(big)
    assert res.text == big and reasons(res) == {"too_large": 1}


@pytest.mark.parametrize("bad", [None, 5, b"import re", "", "\x00", "def (:", "import re\nre.compile(",
                                 "import re\n" + "(" * 3000, "import re\nre.compile(r'" + "(" * 30 + "')\n",
                                 "import re\nre.compile(r'(?:" + "a" * 5000 + ")')\n"])
def test_it_never_raises_and_returns_the_input(bad):
    res = rs.simplify_source(bad)
    assert res.text == bad and not res.changed


def test_fails_closed_when_the_parser_module_is_missing(monkeypatch):
    src = block(r'r"^(?:abc)\/(?:def)\/[0-9]+$"')
    assert rs.simplify_source(src).changed
    monkeypatch.setattr(rs, "_sre", None)
    assert rs.simplify_source(src).text == src
    assert rs.simplify_pattern(r"^(?:abc)\/(?:def)\/[0-9]+$").reason == "no_parser"


def test_a_pattern_re_rejects_is_left_alone():
    res = rs.simplify_pattern(r"^(?:abc)((((((((((((((((((")
    assert res.reason == "unparseable" and res.saved == 0


# ------------------------------------------------------------------------------------- latency


def test_worst_case_block_is_far_inside_the_latency_budget():
    """The largest block the module will read, with the most literals it will read, every one of them
    carrying candidates. The bound is a size, never a clock; this measures what that size costs."""
    body = "\n".join("P%d = re.compile(r\"^(?:https?)://(?:[a-z0-9.-]+)/(?:\\d+)\\/(?:x%d)$\")" % (i, i)
                     for i in range(rs.MAX_LITERALS))
    pad = "# padding line to reach the size cap xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx\n"
    src = "import re\n" + body + "\n" + pad * ((rs.MAX_SOURCE_CHARS - len(body) - 40) // len(pad))
    assert len(src) <= rs.MAX_SOURCE_CHARS and len(src) > rs.MAX_SOURCE_CHARS * 0.9
    times = []
    for _ in range(5):
        with lk.timed() as t:
            res = rs.simplify_source(src)
        times.append(t.ms)
    assert len(res.edits) == rs.MAX_LITERALS
    assert lk.p95(times) < latency_budget_ms()
    assert max(times) < latency_budget_ms()


# ----------------------------------------------------------------- the measurement script


def test_measure_counts_are_the_hand_computed_ones_and_carry_no_pattern_text():
    a = ('import re\n'
         'A = re.compile(r"^(?:https?)://(?:[a-z0-9.-]+)/")\n'                # 30 characters, two groups: saves 8
         'B = re.compile(r"^(?:ab)+(?:cd|ef)(?:gh){2,3}(?:ij)?$")\n'           # 36 characters, 4 proposals, 0 kept
         'C = re.compile(r"short")\n'                                          # 5 characters
         'D = re.compile(r"^abc\\/def\\/ghi\\/jkl$", FLAGS)\n')                  # flags it cannot read
    b = "x = 1\n"
    out = meas.measure([("a.py", a), ("b.py", b), ("c.txt", None)])
    assert out["files"] == 2 and out["chars"] == len(a) + len(b)
    assert out["literals_seen"] == 4 and out["literals_read"] == 3        # D has unknown flags
    assert out["literals_ge20"] == 2 and out["literal_chars"] == 30 + 36 + 5
    assert out["edits"] == 1 and out["saved_chars"] == 8 and out["est_tokens_saved"] == 2
    assert out["gate"] == {"accepted.group": 2, "proposed.group": 6, "refused.group": 4}
    assert out["rules_accepted"] == {"group": 2}
    # b.py never mentions `re`, so it is counted as one skipped file; B had nothing the gate would keep.
    assert out["skipped"] == {"no_re": 1, "nothing_to_do:no_candidate": 1, "short": 1, "unknown_flags": 1}
    blob = json.dumps(out)
    for fragment in ("https", "abc", "ghi", "a.py", "b.py"):
        assert fragment not in blob


def test_measure_main_reads_a_directory_and_prints_json(tmp_path, capsys):
    (tmp_path / "m.py").write_text('import re\nA = re.compile(r"^(?:https?)://(?:[a-z0-9.-]+)/")\n')
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    (tests_dir / "t.py").write_text('import re\nA = re.compile(r"^(?:https?)://(?:[a-z0-9.-]+)/")\n')
    assert meas.main(["--dir", str(tmp_path)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["files"] == 1 and out["saved_chars"] == 8              # `tests/` is skipped, as in a corpus


def test_measure_reads_tracked_files_and_distinct_history_blobs(tmp_path, capsys):
    def git(*a):
        return subprocess.run(["git", "-C", str(tmp_path), "-c", "commit.gpgsign=false", *a],
                              capture_output=True, text=True, check=True)
    try:
        git("init", "-q")
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("git not available")
    git("config", "user.email", "t@example.com")
    git("config", "user.name", "t")
    (tmp_path / "m.py").write_text('import re\nA = re.compile(r"^(?:https?)://(?:[a-z0-9.-]+)/")\n')
    git("add", "m.py")
    git("commit", "-q", "-m", "one")
    (tmp_path / "m.py").write_text('import re\nA = re.compile(r"^https?://[a-z0-9.-]+/")\n')
    git("commit", "-q", "-am", "two")
    assert meas.main(["--root", str(tmp_path)]) == 0
    tracked = json.loads(capsys.readouterr().out)
    assert tracked["files"] == 1 and tracked["saved_chars"] == 0          # the working tree is already short
    assert meas.main(["--root", str(tmp_path), "--history", "HEAD"]) == 0
    hist = json.loads(capsys.readouterr().out)
    assert hist["files"] == 2 and hist["edits"] == 1 and hist["saved_chars"] == 8   # both blobs, once each
