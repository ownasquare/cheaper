"""Rewrite-behaviour, nesting, corpus-aggregation and history tests for the finally_simplify measurement scripts.

Companion to ``test_finally_simplify_ceiling.py`` (tiers and per-site numbers). Everything here runs on
fixtures or a throwaway git repository; the repository's own figures are measurements recorded in
``docs/infra-savings/2026-12-21-format-set-finally-simplify.md``, not invariants asserted by a test.
"""

from __future__ import annotations

import ast
import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import finally_simplify_ceiling as fc  # noqa: E402
import finally_simplify_core as core  # noqa: E402


def src(*lines):
    return "\n".join(lines) + "\n"


A = src("def f():", "    try:", "        work()", "    except OSError:", "        log()", "    finally:", "        pass")
B = src("def f():", "    try:", "        a()", "        b()", "    finally:", "        pass")
BIG = src("def f():", "    try:", *[f"        call_a{i}()" for i in range(1, 10)], "    finally:", "        pass")
OTHER = src("def f():", "    try:", "        a()", "    finally:", "        close()")
FLOW = src("def f():", "    try:", "        a()", "    finally:", "        return 0")
CONST = src("class C:", "    def close(self):", "        try:", "            self._fp.close()", "        finally:",
            "            self._fp = None")
INLINE = "try: a()\nfinally: pass\n"
IRREGULAR = src("def f():", "    try:", "        call(", "  1)", "    finally:", "        pass")
MULTILINE = src("def f():", "    try:", '        x = """a', '        b"""', "    finally:", "        pass")
WITH_HANDLER = src("def f(log, boom):", "    try:", "        log.append('body')", "        if boom:",
                   "            raise OSError('x')", "    except OSError:", "        log.append('handled')",
                   "    finally:", "        ...")
NO_HANDLER = src("def f(log, boom):", "    try:", "        log.append('body')", "        if boom:",
                 "            raise ValueError('x')", "        log.append('after')", "    finally:",
                 '        "cleanup done"')
NESTED = src("def f():", "    try:", "        try:", "            a()", "        except E:", "            b()",
             "        finally:", "            pass", "    finally:", "        pass")


def behaviour(code, boom):
    ns = {}
    exec(compile(code, "<fixture>", "exec"), ns)
    log = []
    try:
        ns["f"](log, boom)
        return log, None
    except Exception as e:  # the exception path is the point
        return log, type(e).__name__


@pytest.mark.parametrize("code", [WITH_HANDLER, NO_HANDLER])
@pytest.mark.parametrize("boom", [False, True])
def test_a_rewritten_program_behaves_the_same_on_the_normal_and_the_exception_path(code, boom):
    assert behaviour(code, True) != behaviour(code, False)  # the harness can tell the two paths apart
    new = core.rewrite_text(code, core.find_sites(code)[1])
    assert new != code and "finally" not in new
    ast.parse(new)
    assert behaviour(new, boom) == behaviour(code, boom)


def test_nested_sites_rewrite_outermost_first_and_converge_in_two_passes():
    tries, sites = core.find_sites(NESTED)
    assert tries == 2 and [(s.line, s.form) for s in sites] == [(2, "unwrap"), (3, "drop_clause")]
    assert [s.line for s in core.chosen(sites)] == [2]
    once = core.rewrite_text(NESTED, sites)
    assert once == src("def f():", "    try:", "        a()", "    except E:", "        b()", "    finally:", "        pass")
    twice = core.rewrite_text(once, core.find_sites(once)[1])
    assert twice == src("def f():", "    try:", "        a()", "    except E:", "        b()")
    assert core.find_sites(twice) == (1, [])


@pytest.mark.skipif(not hasattr(ast, "TryStar"), reason="except* needs Python 3.11")
def test_an_except_star_try_is_seen_too():
    text = src("def f():", "    try:", "        a()", "    except* OSError:", "        b()", "    finally:", "        pass")
    tries, (s,) = core.find_sites(text)
    assert (tries, s.tier, s.form, s.handlers) == (1, "noop", "drop_clause", True)


def test_find_sites_never_raises_and_answers_none_for_what_it_cannot_parse():
    assert core.find_sites("def (:\n") is None
    assert core.find_sites("a = 1\rb = 2\n") is None  # a lone CR: ast and a line split would disagree
    assert core.find_sites("x = 1\n" * 10, max_chars=5) is None
    assert core.find_sites(None) is None and core.find_sites(b"try: pass") is None
    assert core.find_sites("x = 1\n") == (0, [])


def test_the_ceiling_adds_up_by_hand():
    items = [("a.py", A), ("b.py", B), ("big.py", BIG), ("c.py", CONST), ("d.py", FLOW), ("e.py", OTHER),
             ("bad.py", "def (:\n")]
    m = fc.measure_texts(items)
    assert (m["files"], m["unparsed"], m["tries"], m["finally"]) == (6, 1, 6, 6)
    assert m["tiers"] == {"noop": 3, "flow": 1, "const_assign": 1, "other": 1}
    assert (m["noop_with_handler"], m["noop_no_handler"], m["eligible"]) == (1, 2, 3)
    assert (m["ge50_stmt"], m["ge50_clause"]) == (1, 0)
    assert (m["saved_all"], m["saved_floor_stmt"], m["saved_floor_clause"]) == (7 + 12 + 21, 21, 0)
    assert m["skipped"] == {k: 0 for k in fc.SKIPS} and m["skipped_stmt_tokens"] == 0


def test_skipped_sites_are_counted_by_reason_and_by_the_tokens_they_hold():
    m = fc.measure_texts([("i.py", INLINE), ("r.py", IRREGULAR), ("m.py", MULTILINE)])
    assert m["skipped"] == {"inline_body": 1, "odd_indent": 0, "irregular_indent": 1, "multiline_string": 1,
                            "unlocated": 0}
    assert (m["eligible"], m["saved_all"]) == (0, 0)
    assert m["skipped_stmt_tokens"] == 7 + 16 + 19  # the multiline fixture is 64 chars -> 19 tokens


def test_dedupe_counts_one_statement_once_across_versions():
    twice = [("x.py", A), ("y.py", A)]
    assert fc.measure_texts(twice)["finally"] == 2
    d = fc.measure_texts(twice, dedupe=True)
    assert (d["finally"], d["eligible"], d["files"]) == (1, 1, 2)


def test_render_names_the_numbers_a_reader_needs():
    m = fc.measure_texts([("a.py", A), ("b.py", B), ("big.py", BIG), ("c.py", CONST), ("d.py", FLOW), ("e.py", OTHER)])
    out = fc.render("fixture", m)
    for want in ("fixture: 6 files (0 unparsed)", "noop 3  flow 1  const_assign 1 (not eligible)  other 1",
                 "rewritable 3", "whole try 1, finally clause alone 0", "no floor 40", "floor on the try 21"):
        assert want in out, (want, out)


def test_the_raw_log_line_pattern_reads_the_new_blob_and_the_path():
    line = ":100644 100644 " + "a" * 40 + " " + "b" * 40 + " M\tscripts/x.py"
    m = fc._RAW.match(line)
    assert (m.group(1), m.group(2)) == ("b" * 40, "scripts/x.py")
    assert fc._RAW.match(":100644 000000 " + "a" * 40 + " " + "0" * 40 + " D\tscripts/x.py") is None


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@example.invalid", "-c", "user.name=t",
                    "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed")
def test_history_counts_each_distinct_blob_and_each_distinct_statement_once(tmp_path):
    _git(tmp_path, "init", "-q")
    (tmp_path / "a.py").write_text(A)
    _git(tmp_path, "add", "a.py")
    _git(tmp_path, "commit", "-q", "-m", "one")
    (tmp_path / "a.py").write_text(A + "x = 1\n")
    _git(tmp_path, "commit", "-q", "-a", "-m", "two")
    (tmp_path / "b.py").write_text(A)  # the same bytes as the first version of a.py
    _git(tmp_path, "add", "b.py")
    _git(tmp_path, "commit", "-q", "-m", "three")
    _git(tmp_path, "rm", "-q", "a.py")
    _git(tmp_path, "commit", "-q", "-m", "four")  # a deletion adds no blob
    top = str(tmp_path)
    blobs = fc.history_blobs(top, "HEAD", 100)
    assert sorted(p for _, p in blobs) == ["a.py", "b.py"] and len({s for s, _ in blobs}) == 2
    m = fc.measure_texts(fc.history_texts(top, "HEAD", 100), dedupe=True)
    assert (m["files"], m["finally"], m["eligible"]) == (2, 1, 1)
    assert fc.measure_texts(fc.history_texts(top, "HEAD", 100))["finally"] == 2  # no dedupe: the statement twice


def test_the_repo_corpus_is_not_empty():
    top = (fc.mx.git(fc.HERE, "rev-parse", "--show-toplevel") or "").strip()
    if not top:
        pytest.skip("not inside a git checkout")
    m = fc.measure_texts(fc.repo_texts(top, "HEAD"))
    # The repository's own figure is a measurement in the doc, not an invariant. This only proves the
    # instrument inspected real code, so a zero cannot come from an empty corpus.
    assert m["files"] >= 100 and m["tries"] >= 100 and m["finally"] >= 10


def test_the_tree_reader_skips_tests_and_site_packages_unless_told_not_to(tmp_path):
    for rel, text in (("pkg/a.py", A), ("pkg/test/t.py", B), ("pkg/tests/u.py", B), ("site-packages/x.py", B)):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text)
    default = fc.measure_texts(fc.tree_texts(str(tmp_path)))
    everything = fc.measure_texts(fc.tree_texts(str(tmp_path), skip=("__pycache__",)))
    assert (default["files"], default["finally"], default["eligible"]) == (1, 1, 1)
    assert (everything["files"], everything["finally"], everything["eligible"]) == (4, 4, 4)
