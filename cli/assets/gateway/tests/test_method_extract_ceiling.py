"""Known-answer tests for the cost arithmetic and the git corpus of ``scripts/method_extract_ceiling.py``.

Worked by hand (see ``test_method_extract_core.py`` for the formulas). A 450-character method is 100 hoist tokens
and 129 optimistic tokens. Three exact copies: hoist saves 96 on each of two, 192 less the tag 5 = 187, less the
legend 60 = 127. Optimistic saves 127 on each of two, 254 less the tag 2 = 252, less the legend 20 = 232.
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import method_extract_ceiling as ce  # noqa: E402
import method_extract_core as core  # noqa: E402

HOIST, OPT = core.HOIST, core.OPTIMISTIC
T450 = "x" * 450


def fake(text, slots=(), path="p.py", cls="C", name="m", bases=()):
    return core.Method(path, cls, bases, name, text, {t: ("k", slots) for t in core.TIERS}, 1, 1)


def test_three_exact_copies_known_answer_under_both_cost_sets():
    g = [fake(T450), fake(T450), fake(T450)]
    assert core.group_net(g, "exact", HOIST) == (187, 2, 192)
    assert core.window_net([g], "exact", HOIST) == 127
    assert core.group_net(g, "exact", OPT) == (252, 2, 254)
    assert core.window_net([g], "exact", OPT) == 232


def test_a_member_pays_the_pointer_plus_only_its_differing_names():
    first, second, third = fake(T450, ("alpha", "x")), fake(T450, ("beta", "x")), fake(T450, ("alpha", "x"))
    # second: pair (alpha, beta) = 5+4+2 = 11, +2 = 13 chars = ceil(13/4.5) = 3 tokens; call 4+3 = 7; saves 93.
    # third differs in nothing: call 4; saves 96.  gain 189, net 189 - 5 = 184
    assert core.group_net([first, second, third], "alpha", HOIST) == (184, 2, 189)


def test_a_member_that_saves_nothing_stays_literal_at_the_boundary():
    assert core.group_net([fake("x" * 40), fake("y" * 18)], "exact", HOIST) == (-5, 0, 0)     # 4 tokens == call 4
    assert core.group_net([fake("x" * 40), fake("y" * 19)], "exact", HOIST) == (-4, 1, 1)     # 5 tokens, saves 1


def test_window_net_pays_the_legend_once_and_ignores_losing_groups():
    big = [fake(T450)] * 3
    loser = [fake("x" * 40), fake("y" * 19), fake("y" * 19)]        # gain 1+1, net 2-5 = -3: must not subtract
    small = [fake("x" * 100), fake("x" * 100)]                      # 23 tokens, saves 19, net 14 < legend 60
    assert core.window_net([big, big], "exact", HOIST) == 187 + 187 - 60
    assert core.window_net([big, loser], "exact", HOIST) == 187 - 60
    assert core.window_net([small], "exact", HOIST) == 0
    assert core.window_net([], "exact", HOIST) == 0


def test_classify_file_copy_same_class_related_and_independent():
    a, b = fake("t", path="cli/app/metrics.py", cls="Metrics"), fake("t", path="old/app/metrics.py", cls="Metrics")
    assert core.classify([a, b], set()) == "file_copy"
    c, d = fake("t", path="tests/test_one.py", cls="Boom"), fake("t", path="tests/test_two.py", cls="Boom")
    assert core.classify([c, d], set()) == "independent"            # one class name in two differently named files
    assert core.classify([fake("t", cls="K"), fake("t", cls="K")], set()) == "same_class"
    child, base = fake("t", path="a.py", cls="Child", bases=("Base",)), fake("t", path="b.py", cls="Base")
    assert core.classify([child, base], set()) == "related"
    x, y = fake("t", path="a.py", cls="X", bases=("Decision",)), fake("t", path="b.py", cls="Y", bases=("Decision",))
    assert core.classify([x, y], {"Decision"}) == "related"          # a base defined in the corpus
    assert core.classify([x, y], set()) == "independent"             # a framework base shares nothing


def test_hoist_paragraph_floor_and_blank_line():
    assert not core.hoist_paragraph(fake("x" * 159))
    assert core.hoist_paragraph(fake("x" * 160))
    assert not core.hoist_paragraph(fake("x" * 80 + "\n\n" + "y" * 80))


def test_added_ranges_and_overlap():
    diff = "@@ -3,0 +4,2 @@ x\n+a\n+b\n@@ -10 +12 @@\n-o\n+n\n@@ -20,2 +22,0 @@\n-d1\n-d2\n"
    assert ce.added_ranges(diff) == [(4, 5), (12, 12)]               # a pure deletion adds nothing
    m = lambda s, e: core.Method("p", "C", (), "m", "t", {}, s, e)   # noqa: E731
    assert ce.overlapping([m(5, 8), m(6, 9), m(1, 3)], [(4, 5)]) == [m(5, 8)]


# ----------------------------------------------------------------------------- a real (temporary) git repository

def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                   check=True, capture_output=True)


def make_repo(root, files):
    git(root, "init", "-q")
    for name, src in files.items():
        os.makedirs(os.path.dirname(os.path.join(str(root), name)), exist_ok=True)
        with open(os.path.join(str(root), name), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(src)
    git(root, "add", ".")
    git(root, "commit", "-q", "-m", "c")


def copies(k=424, names="ABC"):
    method = '    def m(self):\n        return "' + "x" * k + '"\n'           # dedented: 26 + k = 450 characters
    return "".join("class %s:\n%s\n" % (n, method) for n in names)


def pick(rows, tier, nmin, cost):
    return next(r for r in rows if (r["tier"], r["nmin"], r["cost"]) == (tier, nmin, cost))


def test_known_positive_three_copies_in_one_file(tmp_path):
    src, bad = copies(), "def (\n"
    make_repo(tmp_path, {"a.py": src, "bad.py": bad})
    res = ce.run(str(tmp_path), "HEAD", 10)
    assert (res["files"], res["stats"]["methods"], res["stats"]["classes"], res["stats"]["parse_error"]) == (2, 3, 3, 1)
    for kind, windows in (("file", 2), ("repo", 1), ("commit", 1), ("added", 1)):
        h = pick(res["rows"][kind], "exact", 3, "hoist_constants")
        assert (h["windows"], h["with_group"], h["net_tokens"]) == (windows, 1, 127), kind
        assert pick(res["rows"][kind], "exact", 3, "optimistic")["net_tokens"] == 232, kind
    repo = pick(res["rows"]["repo"], "exact", 3, "hoist_constants")
    assert repo["window_tokens"] == math.ceil((len(src) + len(bad)) / 4.5)


def test_struct_tier_groups_unique_strings_but_their_names_cost_more_than_they_save(tmp_path):
    src = "".join('class %s:\n    def m(self):\n        return "%s"\n' % (n, n * 424) for n in "ABC")
    make_repo(tmp_path, {"a.py": src})
    res = ce.run(str(tmp_path), "HEAD", 10)
    for tier in ("exact", "alpha", "names"):
        assert pick(res["rows"]["file"], tier, 3, "hoist_constants")["with_group"] == 0, tier
    s = pick(res["rows"]["file"], "struct", 3, "hoist_constants")
    assert s["with_group"] == 1 and s["net_tokens"] == 0          # same shape, but 856 binding characters per copy
    assert res["windows"]["commit"] == 0                          # one file in the only commit: not a multi-file window


def test_file_copy_groups_are_reported_apart(tmp_path):
    make_repo(tmp_path, {"a/metrics.py": copies(names="M"), "b/metrics.py": copies(names="M")})
    res = ce.run(str(tmp_path), "HEAD", 10)
    # two copies of one 450-char method: saves 96, net 96 - 5 = 91, less the legend 60 = 31
    assert pick(res["rows"]["repo"], "exact", 2, "hoist_constants")["net_tokens"] == 31
    assert pick(res["rows_no_file_copy"]["repo"], "exact", 2, "hoist_constants")["net_tokens"] == 0
    assert res["repo_categories"]["2"]["exact"]["file_copy"]["groups"] == 1


def test_tree_mode_reads_a_directory_and_honours_skip_dir(tmp_path):
    for sub in ("keep", "skipme", "__pycache__"):
        os.makedirs(os.path.join(str(tmp_path), sub))
    for sub in ("keep", "skipme", "__pycache__"):
        with open(os.path.join(str(tmp_path), sub, "a.py"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(copies())
    both = ce.run_tree(str(tmp_path), ())
    assert both["files"] == 2 and both["windows"] == {"file": 2, "dir": 0, "repo": 1}      # `__pycache__` is never read
    # six copies of a 450-char method: 5 later copies save 96 each = 480, net 480 - 5 = 475, less the legend 60 = 415
    assert pick(both["rows"]["repo"], "exact", 3, "hoist_constants")["net_tokens"] == 415
    skipped = ce.run_tree(str(tmp_path), ("skipme",))
    assert skipped["files"] == 1 and pick(skipped["rows"]["repo"], "exact", 3, "hoist_constants")["net_tokens"] == 127


def test_main_needs_exactly_one_corpus(tmp_path):
    for argv in ([], ["--repo", str(tmp_path), "--tree", str(tmp_path)]):
        try:
            ce.main(argv)
        except SystemExit as exc:
            assert exc.code == 2
        else:
            raise AssertionError("main accepted " + repr(argv))


def test_main_prints_the_table_and_writes_json(tmp_path, capsys):
    make_repo(tmp_path, {"a.py": copies(), "c.py": copies(names="DEF")})
    out = os.path.join(str(tmp_path), "out.json")
    assert ce.main(["--repo", str(tmp_path), "--ref", "HEAD", "--max-commits", "5", "--json", out]) == 0
    printed = capsys.readouterr().out
    assert "repo categories" in printed and "no-copy" in printed
    assert {"rows", "rows_no_file_copy", "repo_categories", "stats"} <= set(json.load(open(out, encoding="utf-8")))
