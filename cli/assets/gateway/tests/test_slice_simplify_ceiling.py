"""Known-answer tests for ``scripts/slice_simplify_ceiling.py``.

The script backs a boundary decision (no ``slice_simplify`` layer is built), and that decision rests on a
SMALL COUNT. A count only means something if the detector can see a positive, so every form has a site it
MUST rewrite and every guard has a site it MUST leave alone; the rewrites are also checked by evaluating the
old and the new text on real sequences, and by re-parsing. Fixtures only: corpus figures (this repo, the
standard library, a local vocabulary file) are machine-specific and are not asserted here.
"""

from __future__ import annotations

import itertools
import os
import re
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import slice_simplify_ceiling as sc  # noqa: E402
import layer_kit  # noqa: E402  (path added by conftest)


def rewrite(src):
    a = sc.analyze_source(src, verify=True)
    assert a is not None, src
    return sc.apply_spans(src, [sp for s in a["sites"] for sp in s["spans"]]), a


def test_the_size_gate_is_the_layers_own():
    assert sc.est_tokens is layer_kit.est_tokens


# --- every form is rewritten, exactly ---------------------------------------------------------------

KNOWN = [
    ("y = x[0:n]", "y = x[:n]"),
    ("x[0:]", "x[:]"),
    ("x[a:None]", "x[a:]"),
    ("x[None:n]", "x[:n]"),
    ("x[None:None]", "x[:]"),
    ("x[a:b:1]", "x[a:b]"),
    ("x[::1]", "x[:]"),
    ("x[a:b:None]", "x[a:b]"),
    ("x[0:n:2]", "x[:n:2]"),
    ("x[0::2]", "x[::2]"),
    ("x[a:b:]", "x[a:b]"),
    ("x[::]", "x[:]"),
    ("x[0:n:1]", "x[:n]"),
    ("x[0:None:None]", "x[:]"),
    ("x[ 0 : n : 1 ]", "x[ : n  ]"),
    ("x[0:y[0:n]]", "x[:y[:n]]"),
    ("[a[0:2], b[0:3:1]]", "[a[:2], b[:3]]"),
    ("x[0x0:n]", "x[:n]"),
]


@pytest.mark.parametrize("old,new", KNOWN)
def test_a_default_is_dropped_and_nothing_else_moves(old, new):
    out, a = rewrite(old)
    assert out == new
    assert a["verified"] is True            # the new text parses to the old tree with only the defaults gone
    assert a["sites"], old                  # non-empty companion: the detector saw the site


def test_forms_are_named_per_default():
    _, a = rewrite("x[0:n:1]; y[None:None]; z[::]")
    assert [s["forms"] for s in a["sites"]] == [["lower_zero", "step_one"], ["lower_none", "upper_none"],
                                                ["step_empty"]]


def test_offsets_survive_non_ascii_text_crlf_and_a_form_feed():
    assert rewrite('s = "éé😀"; t = s[0:2]')[0] == 's = "éé😀"; t = s[:2]'
    assert rewrite("a = x[0:n]\r\nb = y[0:m]\r\n")[0] == "a = x[:n]\r\nb = y[:m]\r\n"
    assert rewrite("# a\x0cb\nz = x[0:n]\n")[0] == "# a\x0cb\nz = x[:n]\n"
    assert rewrite("if t:\n\tz = x[0:n]\n")[0] == "if t:\n\tz = x[:n]\n"


# --- what must be left alone --------------------------------------------------------------------------

LEFT_ALONE = [
    "x[:len(x)]", "x[1:n]", "x[True:n]", "x[False:n]", "x[0.0:n]", "x[(0):n]", "x[0+0:n]", "x[-0:n]",
    "x[0:n:+1]", "x[::2]", "x[:n]", "x[a:b]", "x[:]", "x[a:None if c else 1]", "x[0b1:n]", "x[1_0:n]",
    "x[a:b:(1)]", "x[a:b:1.0]", "x[a:b:True]", "x[a:b:s]", "x[(None):n]",
]


@pytest.mark.parametrize("src", LEFT_ALONE)
def test_a_value_that_is_not_always_the_default_is_never_touched(src):
    a = sc.analyze_source(src)
    assert a is not None and a["slices"] >= 1, src      # it parsed and the slice was seen
    assert a["sites"] == [] and not a["skipped"], src


@pytest.mark.parametrize("src,kind", [
    ("x[0:n:-1]", "semantic"), ("x[0:n:k]", "semantic"), ("x[0:n:-2]", "semantic"),
    ("x[None:n:-1]", "conservative"), ("x[a:None:k]", "conservative")])
def test_a_negative_or_unknown_step_blocks_every_default_in_the_slice(src, kind):
    a = sc.analyze_source(src)
    assert a["sites"] == [] and a["blocked"][kind] == 1, a["blocked"]


@pytest.mark.parametrize("src,reason", [
    ("x[0:n, 1:2]", "tuple_index"),            # lists take no tuple; numpy and pandas do
    ("df.loc[0:n]", "indexer"),                 # label-based: a different selection on a non-zero index
    ("np.r_[0:n]", "indexer"),
    ("from numpy import s_\nidx = s_[0:n]", "indexer"),
    ('f"{x[0:n]}"', "fstring"),
    ("import numpy as np\ny = x[0:n]", "array_lib"),
    ("import torch\ny = x[0:n]", "array_lib")])
def test_a_container_that_may_not_be_a_list_is_excluded_and_counted(src, reason):
    a = sc.analyze_source(src)
    assert a["sites"] == [] and a["skipped"][reason] == 1, a["skipped"]


def test_a_multi_line_slice_a_lambda_and_a_syntax_error_are_not_rewritten():
    a = sc.analyze_source("x[0:\n    n]")
    assert a["sites"] == [] and a["multiline"] == 1
    assert sc.analyze_source("x[(lambda: 0):n]")["sites"] == []
    assert sc.analyze_source("print 'x'\ny = x[0:n]") is None      # not Python 3: counted as unparsed, never guessed


def test_a_bare_lambda_in_a_slice_is_not_read_and_a_wrong_rewrite_does_not_verify(monkeypatch):
    assert sc.plan("lambda: 0:1") == ([], [], [], "lambda")       # its colon is not a slice colon
    monkeypatch.setattr(sc, "plan", lambda text: ([(0, 1), (2, 3)], ["lower_zero"], [], ""))
    a = sc.analyze_source("x[0:n]", verify=True)                  # deletes `0` and `n`: not the default
    assert a["verified"] is False


def test_a_tuple_index_still_counts_only_the_slice_that_qualifies():
    a = sc.analyze_source("x[0:n, 1:2]")
    assert a["slices"] == 2 and a["skipped"] == {"tuple_index": 1}


def test_a_slice_in_an_assignment_or_a_del_is_a_site_like_any_other():
    assert rewrite("x[0:n] = y")[0] == "x[:n] = y"
    assert rewrite("del x[0:n]")[0] == "del x[:n]"


def test_a_bare_name_is_loose_and_only_a_provable_builtin_is_strict():
    base = lambda src: sc.analyze_source(src)["sites"][0]["base"]      # noqa: E731
    assert [base(s) for s in ("x[0:2]", "self.items[0:2]", "f()[0:2]", "x[1][0:2]")] == ["loose"] * 4
    assert [base(s) for s in ("[1, 2][0:2]", '"abc"[0:2]', "b'ab'[0:2]", "list(x)[0:2]", "sorted(x)[0:2]",
                              "(1, 2)[0:2]", "[a for a in b][0:2]")] == ["strict"] * 7


# --- equivalence: the old and the new text select the same items ----------------------------------------

DATA = (list(range(10)), "abcdefghij", tuple(range(10)), b"abcdefghij", range(10))
BOUNDS = ("", "0", "None", "1", "-1", "n")
UPPERS = ("", "None", "n", "-1", "7")
STEPS = (None, "", "1", "None", "2", "-1", "k")


def _each_slice():
    for lo, up, st in itertools.product(BOUNDS, UPPERS, STEPS):
        yield lo + ":" + up + ("" if st is None else ":" + st)


def test_every_rewrite_selects_the_same_items_on_list_str_tuple_bytes_and_range():
    changed = 0
    for sl in _each_slice():
        src = "d[" + sl + "]"
        new, a = rewrite(src)
        changed += new != src
        for d, n, k in itertools.product(DATA, (0, 3, 10, 15), (1, 2, 3)):
            ns = {"d": d, "n": n, "k": k}
            assert eval(new, ns) == eval(src, ns), (src, new, d, n, k)
    assert changed >= 100            # non-empty companion: most of the grammar really is rewritten


def test_a_slice_with_a_negative_or_unknown_step_is_never_rewritten_at_all():
    seen = 0
    for sl in _each_slice():
        if sl.count(":") == 2 and sl.rsplit(":", 1)[-1] in ("-1", "k"):
            seen += 1
            assert rewrite("d[" + sl + "]")[0] == "d[" + sl + "]", sl
    assert seen >= 20


def test_a_zero_lower_bound_is_not_the_default_when_the_step_is_negative():
    # the reason for the guard above: dropping it changes the selection (at n = 10 both happen to be empty)
    for n in (0, 3):
        ns = {"d": list(range(10)), "n": n}
        assert eval("d[0:n:-1]", ns) != eval("d[:n:-1]", ns)


class Recorder:
    def __getitem__(self, key):
        return key


def test_a_class_that_reads_the_slice_object_sees_a_different_one():
    # why a bare name is only ever `loose`: for a user class `x[0:3]` and `x[:3]` are different arguments,
    # and no static reading of a snippet can tell a list from such a class.
    r = Recorder()
    assert r[0:3] == slice(0, 3, None) and r[:3] == slice(None, 3, None)
    assert r[0:3] != r[:3]


# --- the corpus counts, and the spec's 30-token floor under both readings -----------------------------

TWO = "y = x[0:n]\nz = w[None:m:1]\n"


def test_measure_counts_sites_forms_characters_and_the_layers_own_gate():
    m = sc.measure([("a.py", TWO)])
    assert (m["files"], m["unparsed"], m["chars"], m["est_tokens"]) == (1, 0, 27, 8)
    assert (m["slices"], m["sites"], m["strict"], m["files_with_site"]) == (2, 2, 0, 1)
    assert dict(m["forms"]) == {"lower_zero": 1, "lower_none": 1, "step_one": 1}
    # `0:n` -> `:n` removes 1 character and `None:m:1` -> `:m` removes 6
    assert m["chars_removed"] == 7
    # est_tokens(3) = est_tokens(2) = 1 so the first site gates to 0; est_tokens(8) = 3 and est_tokens(2) = 1
    assert m["gate_tokens"] == 2
    assert (m["verified"], m["verify_failed"]) == (1, 0)


def test_a_file_that_does_not_parse_or_decode_is_counted_not_guessed():
    m = sc.measure([("bad.py", b"\xff\xfe"), ("py2.py", "print 'x'\n")])
    assert (m["files"], m["unparsed"], m["sites"]) == (0, 2, 0)


def test_the_30_token_floor_read_literally_keeps_nothing_and_read_as_a_block_keeps_nearly_all():
    one = sc.measure([("a.py", TWO)])
    assert (one["slice_30"], one["block_30"]) == (0, 0)             # a 27-character file is below 30 tokens
    five = sc.measure([("a.py", TWO * 5)])                          # 135 characters = est 39 tokens
    assert (five["sites"], five["slice_30"], five["block_30"]) == (10, 0, 10)
    wide = "x[0:" + "a + " * 40 + "b]\n"                            # a slice expression of 40 est tokens
    assert sc.measure([("w.py", wide)])["slice_30"] == 1


# --- the BPE counter ----------------------------------------------------------------------------------

def test_a_merge_takes_the_lowest_rank_first():
    # "abcd" has three mergeable pairs: ab (4), cd (5) and bc (6). Lowest first gives [ab][cd] = 2 tokens;
    # highest first gives [a][bc][d] = 3, so the count tells the two orders apart.
    ranks = {b"a": 0, b"b": 1, b"c": 2, b"d": 3, b"ab": 4, b"cd": 5, b"bc": 6}
    bpe = sc.Bpe(ranks, re.compile(r"[a-z]+"))
    assert [bpe.count(t) for t in ("ab", "abcd", "abcd abcd", "")] == [1, 2, 4, 0]


def test_both_vocabulary_layouts_load_to_the_same_ranks(tmp_path):
    packed, text = tmp_path / "p.tiktoken", tmp_path / "t.tiktoken"
    packed.write_bytes(b"\x01a\x01b\x02ab")
    text.write_bytes(b"YQ== 0\nYg== 1\nYWI= 2\n")
    want = {b"a": 0, b"b": 1, b"ab": 2}
    assert sc.Bpe.load(str(packed), sc.CL100K).ranks == want == sc.Bpe.load(str(text), sc.CL100K).ranks


@pytest.mark.skipif(not os.path.isfile(os.path.join(sc.DEFAULT_VOCAB_DIR, "o200k_base.tiktoken")),
                    reason="needs a local cl100k and o200k vocabulary (VS Code's Copilot extension ships one)")
def test_the_local_vocabularies_reproduce_published_counts():
    bpes = sc.load_bpes(sc.DEFAULT_VOCAB_DIR)
    assert sorted(bpes) == ["cl100k", "o200k"]
    for b in bpes.values():
        assert (b.count("hello world"), b.count("tiktoken is great!")) == (2, 6)
    assert (bpes["cl100k"].ranks[b"hello"], bpes["cl100k"].ranks[b" world"]) == (15339, 1917)
    assert (bpes["o200k"].ranks[b"hello"], bpes["o200k"].ranks[b" world"]) == (24912, 2375)
    assert bpes["cl100k"].count("x[0:n]") - bpes["cl100k"].count("x[:n]") == 1     # the saving is real, and small


# --- history: a persistent site is one site ------------------------------------------------------------

def _git(d, *args):
    subprocess.run(["git", "-C", str(d), "-c", "user.name=t", "-c", "user.email=t@example.com",
                    "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)


def test_history_reads_every_py_version_and_counts_a_persistent_site_once(tmp_path):
    _git(tmp_path, "init", "-q")
    (tmp_path / "a.py").write_text("y = x[0:n]\n")
    _git(tmp_path, "add", "a.py")
    _git(tmp_path, "commit", "-q", "-m", "one")
    (tmp_path / "a.py").write_text("y = x[0:n]\nz = 1\n")
    _git(tmp_path, "commit", "-q", "-am", "two")
    (tmp_path / "b.py").write_text("w = v[None:m]\n")
    (tmp_path / "notes.txt").write_text("x[0:n]\n")
    _git(tmp_path, "add", "b.py", "notes.txt")
    _git(tmp_path, "commit", "-q", "-m", "three")
    tip = sc.py_blobs(str(tmp_path), "HEAD")
    hist = sc.py_blobs(str(tmp_path), "HEAD", history=True)
    assert (len(tip), len(hist)) == (2, 3)                       # the .txt file is never read
    seen = sc.distinct_sites(hist)
    assert len(seen) == 2 and sorted(seen.values()) == [1, 2]    # the persistent site sits in 2 versions
    assert sc.measure(hist)["sites"] == 3                        # per version, it counts 3


# --- the shadow measurement over one request body ------------------------------------------------------

CODE = ("def f(items, n, m):\n    # keep the head and the tail of the list\n"
        "    head = items[0:n]\n    tail = items[m:None]\n    return head + tail\n")


def _body(user_text, tool_input=None, result_text=None):
    msgs = [{"role": "user", "content": [{"type": "text", "text": user_text}]}]
    if tool_input is not None:
        msgs.append({"role": "assistant", "content": [
            {"type": "tool_use", "id": "t1", "name": "Edit", "input": tool_input}]})
    if result_text is not None:
        msgs.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "t1", "content": [{"type": "text", "text": result_text}]}]})
    return {"model": "m", "system": "You are helpful.", "messages": msgs}


def test_shadow_measure_counts_scope_sites_exposure_and_the_numbered_view():
    numbered = "\n".join("%6d\t%s" % (i + 1, ln) for i, ln in enumerate(CODE.splitlines()))
    r = sc.shadow_measure(_body("Fix this:\n```python\n" + CODE + "```\n",
                                {"old_string": "    head = items[0:n]", "new_string": "x"}, numbered))
    # in scope: 2 sites, 1 + 4 characters; 1 changed line is repeated verbatim by the tool_use input
    assert r == {"blocks": 1, "below_floor": 0, "sites": 2, "chars_removed": 5, "exposed_lines": 1,
                 "numbered_blocks": 1, "numbered_sites": 2}


def test_a_block_under_the_floor_is_counted_apart_and_never_as_a_site():
    r = sc.shadow_measure(_body("```python\ny = x[0:n]\n```"))
    assert (r["blocks"], r["sites"], r["below_floor"]) == (0, 0, 1)


def test_shadow_measure_never_raises_and_holds_only_integers():
    for bad in (None, {"messages": "x"}, {"messages": [None]}, {"system": 3}):
        r = sc.shadow_measure(bad)
        assert all(isinstance(v, int) for v in r.values())
    assert sc.shadow_measure(None).get("error") == 1
    assert sc.shadow_measure({"messages": []}) == {"blocks": 0, "below_floor": 0, "sites": 0, "chars_removed": 0,
                                                    "exposed_lines": 0, "numbered_blocks": 0, "numbered_sites": 0}


def test_a_read_result_that_is_not_line_numbered_is_not_taken_for_one():
    assert sc._unnumber(CODE) is None
    assert sc._unnumber("     1\tx = 1\n     2\ty = 2") == "x = 1\ny = 2"
