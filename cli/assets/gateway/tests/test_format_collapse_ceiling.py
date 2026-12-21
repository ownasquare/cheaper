"""Known-answer tests for ``scripts/format_collapse_ceiling.py``.

The script backs a boundary decision (no ``format_collapse`` layer is built) and that decision rests on ZEROS: no chain
of three or more format links, and no run of three self-reassignments, in four Python corpora. A zero only means
something if the detector can see a positive, so every shape below has a site it MUST find and a site it MUST NOT.
Expected values are computed by hand from the fixture text, with ``est_tokens(n) = int(n / 3.5) + 1``.
Fixtures only: the corpus figures are machine-specific and are not asserted here.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import format_collapse_ceiling as fc  # noqa: E402
import layer_kit  # noqa: E402  (path added by conftest)

# "{{{{}}}}-{{}}-{}" is unescaped one level per link: "a" first, then "b", then "c" -> "c-b-a".
C3 = '"{{{{}}}}-{{}}-{}".format("a").format("b").format("c")'
C2 = '"{{}}{}".format(1).format(2)'
RUN = 'msg = "{{{{}}}}-{{}}-{}"\nmsg = msg.format("a")\nmsg = msg.format("b")\nmsg = msg.format("c")\n'


def sites(src, kind=None):
    out = fc.analyze_source(src)
    assert out is not None
    return [s for s in out if kind is None or s["kind"] == kind]


def test_the_size_gate_and_literal_test_are_the_existing_ones():
    assert fc.est_tokens is layer_kit.est_tokens
    assert fc.fs.const is not None and fc.fs.est_tokens is layer_kit.est_tokens


def test_a_three_link_call_chain_over_literals_folds_stage_by_stage_into_one_site():
    got = sites(C3)
    assert len(got) == 1, got  # one maximal chain, not three sites
    s = got[0]
    assert (s["kind"], s["length"], s["str_base"], s["literal"], s["new"]) == ("call_chain", 3, True, True, "'c-b-a'")
    assert len(s["old"]) == 54  # est 16 -> 'c-b-a' is 7 chars, est 3
    assert fc.gain(s) == 13


def test_a_two_link_chain_is_context_never_credited():
    s = sites(C2)[0]
    assert (s["length"], s["literal"], s["new"], fc.gain(s)) == (2, True, "'21'", 7)
    row = fc.measure([("x", C2)])["kinds"]["call_chain"]
    assert (row["len2"], row["len3p"], row["literal_2"], row["net_2"], row["saved_2"]) == (1, 0, 1, 1, 7)
    assert (row["literal_3p"], row["net_3p"], row["saved_3p"]) == (0, 0, 0)


def test_a_chain_of_names_is_counted_and_credited_zero():
    s = sites('"{}{}".format(a).format(b).format(c)')[0]
    assert (s["kind"], s["length"], s["str_base"], s["literal"], s["new"], fc.gain(s)) == ("call_chain", 3, True, False, None, None)
    row = fc.measure([("x", s["old"])])["kinds"]["call_chain"]
    assert (row["len3p"], row["str_base_3p"], row["literal_3p"], row["saved_3p"]) == (1, 1, 0, 0)


def test_a_fold_that_grows_is_spent_not_saved():
    src = '"{:>30}{{:>30}}{{{{:>30}}}}".format("a").format("b").format("c")'
    s = sites(src)[0]
    assert (s["literal"], len(s["old"]), len(s["new"]), fc.gain(s)) == (True, 64, 92, -8)
    row = fc.measure([("x", src)])["kinds"]["call_chain"]
    assert (row["literal_3p"], row["net_3p"], row["saved_3p"], row["spent_3p"]) == (1, 0, 0, 8)


def test_a_repeated_percent_chain_folds_link_by_link():
    s = sites('"%%%%s-%%s-%s" % "a" % "b" % "c"')[0]
    assert (s["kind"], s["length"], s["literal"], s["new"], fc.gain(s)) == ("percent_chain", 3, True, "'c-b-a'", 7)


def test_a_chain_that_mixes_format_and_percent_is_its_own_kind():
    s = sites('"{}-%s".format(1) % "a"')[0]
    assert (s["kind"], s["length"], s["literal"], s["new"], fc.gain(s)) == ("mixed_chain", 2, True, "'1-a'", 5)


def test_a_percent_chain_on_a_name_is_not_a_string_base():
    s = sites("x % 7 % 3 % 2")[0]
    assert (s["kind"], s["length"], s["str_base"], s["literal"]) == ("percent_chain", 3, False, False)


def test_three_consecutive_reassignments_after_a_literal_fold_into_one_assignment():
    runs = sites(RUN, "reassign_run")
    assert len(runs) == 1
    r = runs[0]
    assert (r["length"], r["str_base"], r["literal"], r["new"], len(r["old"]), fc.gain(r)) == (3, True, True, "msg = 'c-b-a'", 90, 22)
    assert len(sites(RUN, "reassign_run_gapped")) == 1  # a strict run is also inside the gapped upper bound


def test_a_percent_assign_run_is_a_run_too():
    src = 's = "%%%%s-%%s-%s"\ns %= "a"\ns %= "b"\ns %= "c"\n'
    r = sites(src, "reassign_run")[0]
    assert (r["length"], r["literal"], r["new"], fc.gain(r)) == (3, True, "s = 'c-b-a'", 9)


def test_a_run_without_a_literal_start_is_a_run_but_not_foldable():
    src = 'def f(msg):\n    msg = msg.format("a")\n    msg = msg.format("b")\n    msg = msg.format("c")\n'
    r = sites(src, "reassign_run")[0]
    assert (r["length"], r["str_base"], r["literal"], r["new"]) == (3, False, False, None)


def test_two_reassignments_and_a_self_referencing_argument_are_not_runs():
    two = 's = "{}"\ns = s.format(1)\ns = s.format(2)\n'
    two_then_more = two + "t = 1\n"  # the run closes on the next statement, not at the end of the list
    self_ref = 's = "{}"\ns = s.format(s)\ns = s.format(s)\ns = s.format(s)\n'
    assert sites(two, "reassign_run") == [] and sites(two_then_more, "reassign_run") == []
    assert sites(self_ref, "reassign_run") == []
    assert sites(self_ref, "reassign_run_gapped") == []


def test_a_gapped_run_is_only_an_upper_bound_and_a_gap_that_reads_the_name_breaks_it():
    gap = 's = s.format(1)\nother = 1\ns = s.format(2)\nt = 2\ns = s.format(3)\n'
    read = 's = s.format(1)\nprint(s)\ns = s.format(2)\nt = 2\ns = s.format(3)\n'
    assert len(sites(gap, "reassign_run_gapped")) == 1 and sites(gap, "reassign_run") == []
    assert sites(read, "reassign_run_gapped") == [] and sites(read, "reassign_run") == []
    assert fc.gain(sites(gap, "reassign_run_gapped")[0]) is None  # never credited


def test_a_run_inside_a_branch_body_is_found():
    src = 'if x:\n    s = "{}"\n    s = s.format(1)\n    s = s.format(2)\n    s = s.format(3)\n'
    assert len(sites(src, "reassign_run")) == 1


def test_chains_that_cannot_be_evaluated_safely_are_never_folded():
    for src in ('"{:>9999}{{:>9999}}{{{{:>9999}}}}".format(1).format(2).format(3)',  # result over the 10,000 cap
                '"{:99999999}".format(1).format(2).format(3)',  # a width that would allocate while evaluating
                '"{0.real}".format(1).format(2).format(3)',  # attribute fields are excluded, as in fmt_simplify
                '"{}".format(*a).format(1).format(2)',  # starred arguments
                '"{}".format(**k).format(1).format(2)'):
        s = sites(src)[0]
        assert (s["length"], s["literal"], s["new"], fc.gain(s)) == (3, False, None, None), src


def test_measure_counts_a_site_once_per_source_text_when_deduplicating():
    two_versions = [("v1", C3), ("v2", C3 + "\nx = 1\n")]
    assert fc.measure(two_versions)["kinds"]["call_chain"]["len3p"] == 2
    assert fc.measure(two_versions, dedupe=True)["kinds"]["call_chain"]["len3p"] == 1


def test_unparsable_and_undecodable_sources_are_counted_not_raised():
    assert fc.analyze_source("def (") is None
    m = fc.measure([("bad", "def ("), ("bytes", None), ("ok", C3)])
    assert (m["files"], m["unparsed"]) == (1, 2)


def test_the_build_threshold_is_ten_repo_sites_or_a_hundredth_of_a_percent_elsewhere():
    def corpus(net, saved, tokens):
        m = {"tokens": tokens, "kinds": {k: fc._row() for k in fc.KINDS}}
        m["kinds"]["call_chain"].update(net_3p=net, saved_3p=saved)
        return m
    assert fc.meets_threshold("repo", corpus(10, 0, 1000)) and not fc.meets_threshold("repo", corpus(9, 99999, 1000))
    assert fc.meets_threshold("stdlib", corpus(1, 2, 10000)) and not fc.meets_threshold("stdlib", corpus(1, 0, 10000))
    assert not fc.meets_threshold("history", corpus(0, 0, 0))


def test_render_states_the_threshold_verdict_and_a_zero_corpus_does_not_divide():
    text = fc.render("repo", fc.measure([("x", "")]))
    assert "build threshold not met" in text and "0.0000% of the corpus" in text
    ten = fc.measure([(str(i), C3.replace('("a")', '("' + "a" * (i + 1) + '")')) for i in range(10)])
    assert fc.totals(ten)["net_3p"] == 10 and "build threshold MET" in fc.render("repo", ten)


def test_history_sources_reads_every_distinct_blob_once(tmp_path):
    def git(*a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], cwd=tmp_path, check=True,
                       capture_output=True)
    git("init", "-q")
    (tmp_path / "a.py").write_text("x = 1\n")
    (tmp_path / "b.py").write_text("x = 1\n")  # the same blob under another name
    (tmp_path / "n.txt").write_text("not python\n")
    git("add", ".")
    git("commit", "-q", "-m", "one")
    (tmp_path / "a.py").write_text("x = 2\n")
    git("commit", "-q", "-a", "-m", "two")
    got = list(fc.history_sources("HEAD", cwd=str(tmp_path)))
    assert sorted(t for _l, t in got) == ["x = 1\n", "x = 2\n"]
    assert all(label.endswith((".py")) for label, _t in got)


def test_the_script_itself_never_calls_ast_unparse():
    tree = ast.parse(open(fc.__file__, encoding="utf-8").read())
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "unparse"]
    assert calls == []
    control = ast.parse("import ast\nast.unparse(x)\n")  # the detector above can see a positive
    assert [n for n in ast.walk(control) if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "unparse"]
