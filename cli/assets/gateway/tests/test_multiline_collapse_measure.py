"""Known-answer tests for ``scripts/multiline_collapse_measure.py``.

The script backs a boundary decision (no ``multiline_collapse`` layer is built), and that decision rests on small
numbers and on ZEROS. A zero only means something if the detector can see a positive, so each shape below has a literal
it MUST find and one it MUST NOT, with expected values worked out by hand from the fixture text. The proxy is a
pre-token count (a lower bound on a BPE count, not a Claude tokenizer): ``pre("a\\n    b")`` is 4 and ``pre("a b")`` is 2.
Fixtures only; the figures for this repo's own sources live in the doc and are machine- and revision-specific.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import multiline_collapse_measure as m  # noqa: E402

FILES = {
    "mod.py": (
        'def f():\n    """First line\n    second line\n    third line"""\n    return 1\n\n'
        'TEXT = """alpha beta\ngamma delta\nepsilon"""\n'
        'JOINED = ("a"\n          "b")\n'
        'ONE = """single line"""\n'
    ),
    "ws.py": 'W = """\n   \n"""\n',
    "tests/test_x.py": 'FIX = """one\ntwo"""\n',
    "t.js": "const t = `one\n  two ${x} three\n  four`;\nconst u = `no break`;\n",
}


def build_repo(tmp_path):
    repo = tmp_path / "r"
    for name, text in FILES.items():
        p = repo / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    for args in (["init", "-q"], ["add", "."],
                 ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "fixture"]):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)
    return repo


def test_the_scripts_own_selftest_passes():
    m.selftest()


def test_a_wrap_point_is_a_newline_between_two_content_characters_only():
    assert m.wrap_collapse("x\n    y") == "x y"
    assert m.wrap_collapse("\n    x\n    y\n") == "\n    x y\n"      # the edges stay
    assert m.wrap_collapse("x\n\ny") == "x\n\ny"                       # a paragraph break stays
    assert m.wrap_collapse("x\\\ny") == "x\\\ny"                       # an escaped newline is not data to rewrite
    assert (m.pre("a\n    b"), m.pre("a\nb"), m.pre("a b")) == (4, 3, 2)


def test_the_proxy_is_blind_to_blank_line_collapse_by_construction():
    assert m.pre("a  \n\n\n\nb") == m.pre("a\n\nb")
    assert len("a  \n\n\n\nb") > len(m.blank_collapse("a  \n\n\n\nb"))


def test_the_corpus_run_finds_every_shape_and_only_those(tmp_path, capsys):
    repo = build_repo(tmp_path)
    m.main("HEAD", str(repo))
    out = json.loads(capsys.readouterr().out)
    k = out["by_kind"]
    assert out["files_measured"] == 4 and out["files_skipped"] == []
    assert out["total"]["literals"] == 5            # docstring, TEXT, W, FIX and the JS template; ONE is single-line
    # the docstring: two indented wraps, each 2 pre-tokens
    assert (k["docstring"]["literals"], k["docstring"]["wrap_points"], k["docstring"]["B_saved"]) == (1, 2, 4)
    # TEXT: two unindented wraps, each 1 pre-token; the JS template is the same shape across `${}`
    assert (k["prose_like/py"]["wrap_points"], k["prose_like/py"]["B_saved"]) == (2, 2)
    assert (k["prose_like/js"]["literals"], k["prose_like/js"]["wrap_points"]) == (1, 2)
    assert k["test_fixture"]["literals"] == 1
    # the spec's own case: a literal holding only whitespace is found, and a blank rule would change it
    assert out["total"]["whitespace_only_literal"] == 1
    assert out["total"]["changed_by_blank_or_trailing_rule"] == 1
    assert out["py_other_forms"]["adjacent_literal_joins"] == 1


def test_an_unterminated_template_is_reported_not_counted(tmp_path, capsys):
    repo = build_repo(tmp_path)
    (repo / "bad.js").write_text("const a = `unterminated\n x")
    subprocess.run(["git", "-C", str(repo), "add", "bad.js"], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                    "commit", "-q", "-m", "bad"], check=True, capture_output=True)
    m.main("HEAD", str(repo))
    out = json.loads(capsys.readouterr().out)
    assert out["files_skipped"] == [["bad.js", "js_scan_desync"]]
    assert out["files_measured"] == 4
