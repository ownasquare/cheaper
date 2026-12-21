"""Known-answer tests for ``scripts/alias_ceiling.py``.

The script decides whether an ``alias_control`` layer is worth building (see
``docs/infra-savings/2026-12-21-dict-norm-set-alias-control.md``), so a wrong count here steers a build decision.
Every expected value below is worked out BY HAND from the fixture text, never copied from the script's output.

Token proxies, worked by hand (no tokenizer exists in the tree):

    chars   len / 3.5
    pieces  a run of letters is ceil(len / 5) tokens, a digit run likewise, each punctuation mark 1, each newline 1
    words   a run of letters or digits is 1 token, each punctuation mark 1, each newline 1

    ``os.path``                  chars 2.0      pieces 3 (os . path)                 words 3
    ``fingerprints_gemini``      chars 19/3.5   pieces 6 (12 letters = 3, ``_``, 6 letters = 2)   words 3
    ``import os.path as c\\n``    chars 20/3.5   pieces 8 (import = 2, os . path as c = 5, newline)  words 7
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import alias_ceiling as ac  # noqa: E402
import layer_kit  # noqa: E402  (path added by conftest)

# The script tells a stdlib module from any other name with ``sys.stdlib_module_names`` (Python 3.10+). CI runs 3.11.
pytestmark = pytest.mark.skipif(not hasattr(sys, "stdlib_module_names"),
                                reason="alias_ceiling classifies stdlib modules and needs Python 3.10+")

# Six uses of ``os.path`` through the plain ``import os.path``. The fresh alias is ``c`` (``a`` and ``b`` are taken).
#   saving per use (chars) = len("os.path") - len("c") = 6, times 6 uses = 36; the new line costs 20: net 16.
POS = "import os.path\n" + "".join(f"x{i} = os.path.join(a, b)\n" for i in range(6))
NEG = "import os.path\nx = os.path.join(a, b)\n"  # one use: 6 - 20 < 0
# Four uses of ``json``. Fresh alias ``a`` (a1..a4 are different names). chars: 4 * (4 - 1) = 12, minus " as a" = 5, net 7.
JSON4 = "import json\n" + "".join(f"a{i} = json.loads(x)\n" for i in range(1, 5))
# ``mod.sub`` is not a stdlib module path, so it is Q_any (unsound); ``from`` imports are never module-like.
ANY = "from pkg import mod\n" + "".join(f"y{i} = mod.sub.run(x)\n" for i in range(6))
EXP = "from m import name as longer_alias\nx1 = longer_alias(1)\nx2 = longer_alias(2)\nx3 = longer_alias(3)\n"
COLL = ("import foo as x\ntry:\n    import bar as x\nexcept ImportError:\n    pass\n"
        "import baz as y\nimport qux as y\ny.z\n")
IMPORTS = "import os, sys\nfrom a import (b, c as d)\nimport p.q.r\nimport s.t as u\nfrom e import *\n"
WIN = "import os\nx = 1\ndef f():\n    return 2\ndef g():\n    return 3\n"
LONG_DOC = ('"""Parse the json payload from the upstream response and keep the raw text of it for later checks, '
            'fine."""\n')  # 101 characters: longer than a reference-like string can be (80)


def plan(src, how="chars", mode="sound", **kw):
    r = ac.analyse(src, **kw)
    assert r is not None
    return r["plans"][(how, mode)]["by_class"]


# ------------------------------------------------------------------------------------------ the estimators

def test_token_proxies_by_hand():
    assert ac.tokens("os.path", "pieces") == 3 and ac.tokens("os.path", "words") == 3
    assert ac.tokens("os.path", "chars") == pytest.approx(2.0)
    assert ac.tokens("fingerprints_gemini", "pieces") == 6
    assert ac.tokens("fingerprints_gemini", "words") == 3
    assert ac.tokens("fingerprints_gemini", "chars") == pytest.approx(19 / 3.5)
    assert ac.tokens("import os.path as c\n", "pieces") == 8
    assert ac.tokens("import os.path as c\n", "words") == 7
    assert ac.tokens("import os.path as c\n", "chars") == pytest.approx(20 / 3.5)
    with pytest.raises(ValueError):
        ac.tokens("x", "bogus")


def test_the_chars_proxy_is_the_gateways_own_ratio():
    # layer_kit.est_tokens(350) = int(350 / 3.5) + 1 = 101; the proxy has no "+ 1", so 100.
    assert ac.tokens("a" * 350, "chars") == pytest.approx(layer_kit.est_tokens(350) - 1)


# ------------------------------------------------------------------------- readings A and B of the spec

def test_reading_a_keeping_a_unique_alias_changes_nothing():
    d = ac.spec_decision("np", "numpy", 5, colliding=False)
    assert d == {"action": "keep", "added_characters": 0, "added_chars": 0.0, "added_pieces": 0.0,
                 "added_words": 0.0}


def test_reading_b_expanding_a_colliding_alias_adds_tokens():
    d = ac.spec_decision("G", "fingerprints_gemini", 3, colliding=True)
    assert d["action"] == "expand"
    assert d["added_characters"] == 3 * (19 - 1) == 54
    assert d["added_chars"] == pytest.approx(54 / 3.5)
    assert d["added_pieces"] == 3 * (6 - 1) == 15
    assert d["added_words"] == 3 * (3 - 1) == 6


def test_reading_b_saves_only_when_the_alias_is_longer_than_the_name():
    d = ac.spec_decision("longer_alias", "name", 1, colliding=True)
    assert d["added_characters"] == 4 - 12 == -8
    assert all(d[f"added_{h}"] < 0 for h in ac.ESTIMATORS)


def test_collisions_are_counted_inside_one_file_and_guarded_ones_apart():
    r = ac.analyse(COLL)
    assert r["collisions"] == 2          # x (foo, bar) and y (baz, qux)
    assert r["collisions_unguarded"] == 1  # x has an import under try; y does not
    assert r["skipped"] == {"multi_target": 1}  # only y has a use site; a two-target name is never renamed


def test_alias_names_bound_to_different_targets_across_files():
    defs = [("G", "a"), ("G", "b"), ("R", "c"), ("R", "c")]
    assert ac.alias_name_conflicts(defs) == (2, 1)
    assert ac.alias_name_conflicts(d for d in defs) == (2, 1)


def test_the_one_expansion_that_saves_is_an_alias_longer_than_its_name():
    r = ac.analyse(EXP)
    assert r["expand_n"] == 1
    assert r["expand_chars"] == 3 * (12 - 4) + len(" as ") + 12 == 40


# --------------------------------------------------------------------------- reading C: what a rewrite saves

def test_a_stdlib_module_prefix_saves_a_little_under_every_proxy():
    r = ac.analyse(POS)
    assert r["chains"] == 6 and r["chain_chars"] == 6 * len("os.path.join") == 72
    assert (r["stmts"], r["names"], r["dotted"]) == (1, 1, 1)
    assert plan(POS, "chars")["Q_module"] == [1, 6, pytest.approx(16 / 3.5)]
    assert plan(POS, "pieces")["Q_module"] == [1, 6, 6 * (3 - 1) - 8]   # 12 - 8 = 4
    assert plan(POS, "words")["Q_module"] == [1, 6, 6 * (3 - 1) - 7]    # 12 - 7 = 5


def test_one_use_never_pays_for_the_new_import_line():
    assert plan(NEG, "chars") == {}  # (7 - 1) * 1 - 20 = -14


def test_renaming_a_short_common_name_saves_chars_but_no_token():
    assert plan(JSON4, "chars") == {"R_plain": [1, 4, pytest.approx(7 / 3.5)]}
    # json and a are one token each: 4 * 0 - tokens(" as a") = -2, so the best plan under these proxies is empty
    assert plan(JSON4, "pieces") == {}
    assert plan(JSON4, "words") == {}


def test_a_longer_alias_is_shortened_with_a_bonus_for_the_import_line():
    # 3 uses * (12 - 1) = 33, and the import line loses 11 characters: 44
    assert plan(EXP, "chars") == {"R_realias": [1, 3, pytest.approx(44 / 3.5)]}


def test_q_any_is_only_ever_in_the_upper_plan():
    for how in ac.ESTIMATORS:
        assert "Q_any" not in plan(ANY, how, "sound")
    # chars upper: Q_any (7 - 1) * 6 - 12 = 24 beats R_from (3 - 1) * 6 - 5 = 7 and consumes every use
    assert plan(ANY, "chars", "upper") == {"Q_any": [1, 6, pytest.approx(24 / 3.5)]}
    # pieces upper: 6 * (3 - 1) - (a = mod . sub, newline = 6) = 6; R_from is 6 * 0 - 2 < 0
    assert plan(ANY, "pieces", "upper") == {"Q_any": [1, 6, 6.0]}
    assert plan(ANY, "pieces", "sound") == {}


def test_a_bare_root_is_never_a_qualified_prefix():
    # ``import os.path`` binds ``os``; an ``os -> a`` rewrite would net 20 * (2 - 1) - len("import os as a\n") = 5
    # characters if a one-part prefix counted. Prefixes start at two parts; a bare root is the R_* classes' business,
    # and a dotted import is not one of them (``import os.path as a`` would bind the submodule, not ``os``).
    src = "import os.path\n" + "".join(f"v{i} = os.getcwd()\n" for i in range(20))
    assert plan(src, "chars") == {}
    assert plan(src, "chars", "upper") == {}


# ---------------------------------------------------------------------- when a rename is unsafe, and why

def test_a_shadowing_parameter_blocks_the_rename():
    r = ac.analyse(JSON4 + "def f(json):\n    return json\n")
    assert r["skipped"] == {"shadowed": 1}
    assert r["plans"][("chars", "sound")]["by_class"] == {}


def test_a_name_in_a_reference_like_string_blocks_the_rename():
    assert ac.analyse(JSON4 + 'KEYS = ["json"]\n')["skipped"] == {"string_ref": 1}
    # conservative on purpose: any short string of identifier characters, dots, commas and spaces counts
    assert ac.analyse(JSON4 + 'MSG = "bad json"\n')["skipped"] == {"string_ref": 1}


def test_a_long_docstring_is_not_a_reference():
    assert len(LONG_DOC.strip()[3:-3]) > 80
    r = ac.analyse(LONG_DOC + JSON4)
    assert r["skipped"] == {}
    assert r["plans"][("chars", "sound")]["by_class"] == {"R_plain": [1, 4, pytest.approx(7 / 3.5)]}


def test_an_import_under_try_is_never_renamed():
    src = "try:\n    import json\nexcept ImportError:\n    json = None\n" + JSON4.split("\n", 1)[1]
    assert ac.analyse(src)["skipped"] == {"guarded": 1}


def test_an_init_file_is_never_renamed():
    assert ac.analyse(JSON4, is_init=True)["skipped"] == {"init_file": 1}
    assert ac.analyse(JSON4)["skipped"] == {}  # the same source outside an __init__.py is renamed


# --------------------------------------------------------------------------------------------- the counts

def test_statements_names_and_dotted_imports_are_counted_apart():
    r = ac.analyse(IMPORTS)
    assert (r["stmts"], r["names"], r["dotted"]) == (5, 7, 2)
    assert r["kinds"] == {"import_plain": 2, "from_plain": 1, "from_as": 1, "import_dotted": 1,
                          "import_dotted_as": 1, "from_star": 1}
    assert ac.analyse("def (:") is None


def test_lines_that_would_differ_from_the_file_on_disk():
    r = ac.analyse(JSON4)  # the import line plus the four use lines: all 5 non-blank lines
    assert r["plans"][("chars", "sound")]["touched"] == {1, 2, 3, 4, 5} and r["nonblank"] == 5
    r = ac.analyse(POS)  # the new import line is ADDED, so only the six use lines change; 7 non-blank lines
    assert r["plans"][("chars", "sound")]["touched"] == {2, 3, 4, 5, 6, 7} and r["nonblank"] == 7


def test_chance_a_multi_line_edit_string_hits_a_rewritten_line():
    assert ac.p_edit_touched(0.0, 5) == 0.0
    assert ac.p_edit_touched(1.0, 1) == 1.0
    assert ac.p_edit_touched(0.1, 3) == pytest.approx(1 - 0.9 ** 3)  # 0.271


def test_prefix_window_keeps_whole_top_level_statements():
    lines = WIN.splitlines(keepends=True)
    assert ac.prefix_window(WIN, 4) == "".join(lines[:4])
    assert ac.prefix_window(WIN, 5) == "".join(lines[:4])  # g ends on line 6
    assert ac.prefix_window(WIN, 6) == WIN and ac.prefix_window(WIN, 0) == WIN
    assert ac.prefix_window(WIN, 1) == "import os\n"
    assert ac.prefix_window("def f():\n    return 1\n", 1) == ""
    assert ac.prefix_window("def (:", 5) == ""


# ------------------------------------------------------------------- a real git ref, counts out, nothing else

GIT = shutil.which("git")
ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True,
                          env=ENV).stdout


@pytest.fixture()
def repo(tmp_path):
    if not GIT:
        pytest.skip("git is not installed")
    _git(tmp_path, "init", "-q")
    (tmp_path / "private_module.py").write_text(POS + "zzprivatename = 1\n")
    _git(tmp_path, "add", "private_module.py")
    _git(tmp_path, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "first")
    return tmp_path


def test_measure_reads_a_git_ref_and_prints_counts_only(repo):
    res = ac.measure(str(repo), "HEAD", windows=(0,))
    assert res["ref"] == _git(repo, "rev-parse", "HEAD").strip()[:12] and res["sources"] == 1
    a = res["windows"]["0"]
    assert (a["files"], a["parsed"], a["chains"]) == (1, 1, 6)
    p = a["plans"]["chars"]["sound"]
    assert p["classes"] == {"Q_module": [1, 6, pytest.approx(16 / 3.5)]}
    assert p["net_tokens"] == pytest.approx(16 / 3.5)
    assert p["share"] == pytest.approx(16 / len(POS + "zzprivatename = 1\n"))
    for text in (ac.format_text(res), json.dumps(res)):
        assert "zzprivatename" not in text and "private_module" not in text and "os.path.join" not in text


def test_history_counts_every_distinct_blob_and_the_tree_counts_one(repo):
    (repo / "private_module.py").write_text(POS + "zzprivatename = 2\n")
    _git(repo, "add", "private_module.py")
    _git(repo, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "second")
    assert ac.measure(str(repo), "HEAD", windows=(0,))["sources"] == 1
    assert ac.measure(str(repo), "HEAD", history=True, windows=(0,))["sources"] == 2


def test_main_prints_json_that_round_trips(repo, capsys):
    assert ac.main(["--repo", str(repo), "--ref", "HEAD", "--windows", "0", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert list(out["windows"]) == ["0"] and out["sources"] == 1
    assert ac.main(["--repo", str(repo), "--ref", "HEAD", "--windows", "0"]) == 0
    assert "[whole file]" in capsys.readouterr().out
