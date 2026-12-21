"""Known-answer tests for ``scripts/env_collapse_ceiling.py``. Every expected number is worked out BY HAND.

Break-even, for `os.environ.get("API_URL")` (25 characters) bound to `api_url` (7):
  one new line costs 4 (indent) + 7 + 3 (" = ") + 25 + 1 (newline) = 40 characters and each use saves 25 - 7 = 18, so
  N lookups net 18N - 40: N=2 gives -4, N=3 gives +14, hence N = 3. Over the 3.5 characters per token the gateway uses that is
  5.14 a use and an 11.43 line, N = 3, +4.0 at three. With the high-side piece count (11 pieces against 2, a line of
  1 + 2 + 1 + 11 = 15) each use saves 9, so N = 2 and three lookups net 27 - 15 = +12.
A 55-character lookup bound to a 33-character name saves 22 a use against a 96-character line: N = 5, and three lose 30.
"""
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import env_collapse_ceiling as cc  # noqa: E402

SCRIPT = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts", "env_collapse_ceiling.py")
T1 = "import os\n\ndef f():\n    a = os.getenv('KEY')\n    b = os.getenv('KEY')\n    c = os.getenv('KEY')\n"
T2 = "import os\nX = os.environ['A']\n\ndef g():\n    a = os.environ['A']\n    return a, os.environ['A']\n"


def test_break_even_known_answers():
    b = cc.breakeven('os.environ.get("API_URL")', "api_url")
    assert (b["chars"]["L"], b["chars"]["n"], b["chars"]["line_cost"]) == (25, 7, 40)
    assert (b["chars"]["new_line"], b["chars"]["net_at_3"]) == (3, 14)
    assert (b["c35"]["new_line"], b["c35"]["per_use"], b["c35"]["line_cost"], b["c35"]["net_at_3"]) == (3, 5.14, 11.43, 4.0)
    assert (b["pieces"]["L"], b["pieces"]["n"], b["pieces"]["line_cost"]) == (11, 2, 15)
    assert (b["pieces"]["new_line"], b["pieces"]["net_at_3"], b["chars"]["bound"]) == (2, 12, 2)
    long = cc.breakeven('os.environ.get("CHEAPER_GATEWAY_UPSTREAM_BASE_URL", "")', "cheaper_gateway_upstream_base_url")
    assert (long["chars"]["per_use"], long["chars"]["line_cost"], long["chars"]["new_line"]) == (22, 96, 5)
    assert long["chars"]["net_at_3"] == -30
    assert cc.breakeven("ab", "abc")["chars"]["new_line"] is None     # a name longer than the lookup never pays


def test_lex_tokens_is_a_high_side_piece_count():
    assert cc.lex_tokens("api_url") == 2 and cc.lex_tokens("a = 1") == 3
    assert cc.lex_tokens('os.environ.get("API_URL")') == 11


def test_scan_counts_distinct_texts_functions_groups_and_cross_scope_repeats():
    r = cc.scan([T1, T1, T2, "def (:\n"])
    assert (r["blobs"], r["dupes"], r["parse_failed"]) == (3, 1, 1)
    assert len(r["functions"]) == 2 and r["module_lookups"] == 1
    assert len(r["cross"]) == 1                                    # X at module level plus two in g: three, two scopes
    assert sorted(v[0] for v in r["groups"].values()) == [2, 3]
    out = "\n".join(cc.report(r, "fixture"))
    assert "by size 1/2/3/4/5+: 0/1/1/0/0" in out
    assert "collapsible at 3+: 1 groups; net 30 chars" in out      # two 16-character lookups become `a`: 2 * 15
    assert "groups of 3+ by verdict: ok_bound=1" in out and "groups of 2+ by verdict: ok_bound=2" in out


def test_scan_of_nothing_reports_zero_without_dividing_by_zero():
    out = "\n".join(cc.report(cc.scan(["x = 1\n"]), "empty"))
    assert "collapsible at 3+: 0 groups" in out and "ceiling = 0.00000%" in out


def test_hunks_count_identical_lookups_inside_one_hunk_and_ignore_removed_lines():
    # hunk one keeps two identical lookups (a context line and an added one) and removes a third: repeat2, not repeat3
    log = ('@@ -1,3 +1,4 @@\n a = os.environ.get("K")\n+b = os.environ.get("K")\n-c = os.environ.get("K")\n'
           '@@ -9 +9 @@\n e = os.environ["TZ"]\n')
    h = cc.scan_hunks(log)
    assert (h["hunks"], h["with_lookup"], h["repeat2"], h["repeat3"]) == (2, 2, 1, 0)


def test_javascript_regex_count_is_per_file_and_counts_both_spellings():
    j = cc.scan_js(["process.env.A; process.env.A; process.env['A']; process.env.B", "x", "x"])
    assert (j["files"], j["with_env"], j["name_x2"], j["name_x3"]) == (2, 1, 1, 1)


def test_javascript_by_acorn_separates_reads_from_writes():
    js = ("function f(){ return process.env.A + process.env.A + process.env.A; }\n"
          "function g(){ process.env.B = 1; return process.env.B + process.env.B + process.env.B; }\n"
          "function h(){ return process.env.C; }\n")
    a = cc.scan_js_ast([js])
    if a is None:
        pytest.skip("node or its bundled acorn is not available")
    assert (a["files"], a["failed"], a["functions"]) == (1, 0, 3)
    assert a["readsHist"] == {"1": 1, "3": 2} and a["eligibleHist"] == {"clean": 1, "writes": 1}


def _repo(tmp_path):
    def run(*a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *a],
                       cwd=tmp_path, check=True, capture_output=True)
    run("init", "-q")
    (tmp_path / "a.py").write_text(T1)
    (tmp_path / "b.py").write_text(T2)
    run("add", ".")
    run("commit", "-q", "-m", "fixture")


def test_blobs_reads_every_distinct_blob_and_an_empty_answer_is_loud(tmp_path, monkeypatch):
    _repo(tmp_path)
    monkeypatch.chdir(tmp_path)
    assert sorted(cc.blobs((".py",))) == sorted([T1, T2])
    with pytest.raises(SystemExit):
        cc.blobs((".rb",))                                         # a wrong repository must not read as a measured zero
    assert cc.blobs((".rb",), required=False) == []


def test_a_failed_git_call_is_loud_not_an_empty_corpus(tmp_path, monkeypatch):
    _repo(tmp_path)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit):
        cc.git("show", "no-such-ref:a.py")


def test_the_command_line_runs_end_to_end_on_a_small_repo(tmp_path):
    _repo(tmp_path)
    out = subprocess.run([sys.executable, SCRIPT, "--no-hunks"], cwd=tmp_path, capture_output=True, text=True,
                         check=True).stdout
    assert out.splitlines()[0].startswith("head ") and "min_uses=3" in out
    assert "history (every distinct .py blob, all refs): 2 distinct blobs" in out
    assert "collapsible at 3+: 1 groups; net 30 chars" in out
    assert "break-even for os.environ.get(\"API_URL\") -> api_url" in out
    assert "javascript by acorn" in out and "not measured (no JavaScript blob" in out


def test_tree_files_reads_py_files_and_an_empty_tree_is_loud(tmp_path):
    (tmp_path / "x.py").write_text(T1)
    (tmp_path / "y.txt").write_text("no")
    assert cc.tree_files(str(tmp_path)) == [T1]
    (tmp_path / "x.py").unlink()
    with pytest.raises(SystemExit):
        cc.tree_files(str(tmp_path))
