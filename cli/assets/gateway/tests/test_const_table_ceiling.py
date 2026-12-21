"""Known-answer tests for ``scripts/const_table_ceiling.py``.

The script prices a session constant table before anyone builds one, so a wrong number here
steers a build decision. Every expected value is computed BY HAND from a fixture, not copied
from the script's output. Fixture: a 60-character quoted literal costs ceil(60 / 4.5) = 14
tokens at the conservative ratio; seen 4 times it saves (4 - 1) * (14 - 4) - 5 = 25 tokens
(pointer 4, definition wrapper 5). Ten of them gross 250, and the one-off legend (60) leaves 190.
"""

from __future__ import annotations

import math
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import const_table_ceiling as ct  # noqa: E402


def lit(i: int, width: int = 60) -> str:
    """A quoted literal exactly `width` characters long, quotes included, with no slash in it."""
    return '"' + (f"k{i:02d}-" + "abcdefghij" * 8)[: width - 2] + '"'


def block(lines: list, path: str = "m.py"):
    text = "\n".join(lines) + "\n"
    return (len(text), ct.literals(path, text))


def calls(lits: list, tag: str = "a") -> list:
    return [f"v{i}_{tag} = call({x}, {i})" for i, x in enumerate(lits)]


def an(blocks, view, cpt=4.5, **kw):
    kw.setdefault("legend", 60)
    return ct.analyse(blocks, cpt, view, top=50, **kw)


def ten_by_four():
    ten = [lit(i) for i in range(10)]
    three, one = lit(20), lit(30)
    blocks = []
    for j in range(4):
        extra = ([three] if j < 3 else []) + ([one] if j == 0 else [])
        blocks.append(block(calls(ten + extra, str(j))))
    return blocks, ten, three, one


def test_a_literal_seen_four_times_nets_25_and_one_seen_three_times_is_left_alone():
    blocks, ten, three, one = ten_by_four()
    r = an(blocks, "total_str")
    assert (r["candidates"], r["net_positive"]) == (10, 10)
    assert r["gross"] == 10 * 25 and r["net"] == 250 - 60
    raws = {p[4] for p in r["top"]}
    assert raws == set(ten) and three not in raws and one not in raws        # the unique one stays full
    assert r["window_tokens"] == sum(math.ceil(n / 4.5) for n, _ in blocks)


def test_the_legend_is_charged_once_and_only_when_the_sum_covers_it():
    blocks, *_ = ten_by_four()
    assert an(blocks, "total_str", legend=249)["net"] == 1
    assert an(blocks, "total_str", legend=250)["net"] == 0                   # gross == legend: nothing left
    assert an(blocks, "total_str", legend=300)["net"] == 0


def test_with_one_copy_per_block_the_residual_equals_the_total():
    blocks, *_ = ten_by_four()
    assert an(blocks, "residual")["net"] == an(blocks, "total_str")["net"] == 190


def test_repeats_inside_one_block_are_the_interns_slice_not_the_residual():
    one_block = [block(calls([lit(0)] * 4))]
    assert an(one_block, "total_str", legend=0)["net"] == 25
    assert an(one_block, "residual", legend=0)["net"] == 0


def test_a_literal_that_fills_its_line_is_the_hoists_slice():
    whole = [block([lit(0)]) for _ in range(4)]
    assert an(whole, "total_str", legend=0)["net"] == 25                     # the total counts it
    assert an(whole, "residual", legend=0)["candidates"] == 0                # the residual does not
    embedded = [block([f"x = call({lit(0)}, 1)"]) for _ in range(4)]         # control: same literal, not a whole line
    assert an(embedded, "residual", legend=0)["net"] == 25


def test_a_path_is_counted_in_the_total_and_left_out_of_the_residual():
    path = "cli/assets/gateway/app/layer_kit.py"                             # 35 chars: ceil(35 / 4.5) = 8 tokens
    blocks = [block([f"// see {path} for the switch"], "n.js") for _ in range(4)]
    r = an(blocks, "total_all", legend=0)
    assert [p[3] for p in r["top"]] == ["path"] and r["net"] == 3 * (8 - 4) - 5
    assert an(blocks, "residual", legend=0)["net"] == 0


def test_a_quoted_url_is_credited_twice_in_the_upper_bound_and_once_elsewhere():
    url = "https://example.com/v1/messages/streaming"                        # 41 chars: 10 tokens, 3 * 6 - 5 = 13
    blocks = [block([f'u = call("{url}", 1)']) for _ in range(4)]
    assert an(blocks, "total_all", legend=0)["net"] == 26                    # str AND url: the documented overlap
    assert an(blocks, "total_str", legend=0)["net"] == 13
    assert an(blocks, "residual", legend=0)["net"] == 13                     # the url whose quoted form is a str is skipped


def test_break_even_and_the_shortest_literal_that_can_pay():
    assert ct.break_even_n(6) == 4 and ct.gain(4, 6) == 1 and ct.gain(3, 6) == -1
    assert ct.break_even_n(7) == 3 and ct.break_even_n(10) == 2
    assert ct.break_even_n(5) == 7 and ct.gain(6, 5) == 0                    # a 5-token literal needs 7 sightings
    assert ct.break_even_n(4) is None                                        # a pointer as long as the text never pays
    assert ct.min_chars(4, 4.5) == 23 and ct.min_chars(4, 3.5) == 18         # about 20 digits: numbers never pay


def test_a_half_read_python_file_falls_back_to_the_regexes():
    good = ct.literals("a.py", f"a = call({lit(0)}, 1)\n")
    bad = ct.literals("a.py", f'a = call({lit(0)}, 1)\nb = """never closed\n')
    assert lit(0) in [x.raw for x in good] and lit(0) in [x.raw for x in bad]


def _repo(tmp_path):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}
    def git(*a):
        return subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True, env=env,
                              text=True).stdout.strip()
    git("init", "-q")
    ten = [lit(i) for i in range(10)]
    for j in range(4):
        (tmp_path / f"f{j}.py").write_text("\n".join(calls(ten, str(j))) + "\n", encoding="utf-8")
    git("add", ".")
    git("commit", "-q", "-m", "fixture")
    return git("rev-parse", "HEAD"), ten


def test_the_cli_reads_a_pinned_ref_and_prints_the_hand_computed_figure(tmp_path, capsys):
    sha, _ = _repo(tmp_path)
    assert ct.main(["--repo", str(tmp_path), "--ref", sha, "--prefix", "", "--random", "2", "--samples", "5"]) == 0
    out = capsys.readouterr().out
    line = next(x for x in out.splitlines() if x.startswith("total_str cpt=4.5 all code files"))
    assert "files=  4" in line and re.search(r"net=\s+190 share=", line)
    assert sum(1 for x in out.splitlines() if "random  2 files" in x) == 6   # 3 views x 2 ratios


def test_no_literal_is_printed_unless_asked(tmp_path, capsys):
    sha, _ = _repo(tmp_path)
    args = ["--repo", str(tmp_path), "--ref", sha, "--prefix", "", "--random", "2", "--samples", "9"]
    ct.main(args)
    assert "k00-" not in capsys.readouterr().out                             # counts only by default
    ct.main(args + ["--show-top", "10"])                                     # all ten tie on gain; the sort is by text
    assert "k00-" in capsys.readouterr().out


def test_a_seed_reproduces_the_random_windows_and_a_new_seed_can_change_them(tmp_path, capsys):
    ten = [lit(i) for i in range(10)]
    for j in range(8):                                                       # eight files that differ in size and in literals
        part = [ten[(3 * j + k) % 10] for k in range(2 + j % 4)] + [lit(40 + j)]
        pad = [f"pad_{j}_{n} = {n} * {j}" + " " * (7 * j) + "# end" for n in range(3 * j)]
        (tmp_path / f"f{j}.py").write_text("\n".join(calls(part, str(j)) + pad) + "\n", encoding="utf-8")
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}
    for cmd in (("init", "-q"), ("add", "."), ("commit", "-q", "-m", "x")):
        subprocess.run(["git", "-C", str(tmp_path), *cmd], check=True, capture_output=True, env=env)
    sha = subprocess.run(["git", "-C", str(tmp_path), "rev-parse", "HEAD"], check=True, capture_output=True,
                         text=True, env=env).stdout.strip()
    base = ["--repo", str(tmp_path), "--ref", sha, "--prefix", "", "--random", "3", "--samples", "25",
            "--min-n", "2", "--legend", "0"]

    def run(seed):
        ct.main(base + ["--seed", str(seed)])
        return [x for x in capsys.readouterr().out.splitlines() if "random  3 files" in x]

    first = run(3)
    assert len(first) == 6 and run(3) == first                               # same seed, same windows
    assert any(run(s) != first for s in (4, 5, 6, 7))                        # control: the windows really do vary


def test_cpt_chooses_the_ratios_and_a_dense_ratio_credits_more_tokens(tmp_path, capsys):
    sha, _ = _repo(tmp_path)
    ct.main(["--repo", str(tmp_path), "--ref", sha, "--prefix", "", "--random", "", "--cpt", "2.5"])
    out = capsys.readouterr().out
    assert "cpt=2.5" in out and "cpt=4.5" not in out and "cpt=3.5" not in out
    line = next(x for x in out.splitlines() if x.startswith("total_str cpt=2.5 all code files"))
    assert re.search(r"net=\s+490 share=", line)            # 60 chars = 24 tokens: 10 x (3 x (24 - 4) - 5) - 60


def _git(path, *args):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}
    return subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True, env=env,
                          text=True).stdout.strip()


def _history(tmp_path):
    """One file edited four times, the fourth commit restoring the second version. Returns (sha, texts)."""
    ten = [lit(i) for i in range(10)]
    _git(tmp_path, "init", "-q")
    texts = []
    for n, tail in enumerate(("# one", "# two, a longer line", "# three, longer still, a longer line", "# two, a longer line")):
        text = "\n".join(calls(ten) + [tail]) + "\n"
        texts.append(text)
        (tmp_path / "a.py").write_text(text, encoding="utf-8")
        _git(tmp_path, "add", ".")
        _git(tmp_path, "commit", "-q", "-m", f"v{n}")
    return _git(tmp_path, "rev-parse", "HEAD"), texts


def test_a_commit_window_keeps_every_distinct_version_or_only_the_newest_blob_per_path(tmp_path):
    sha, texts = _history(tmp_path)
    (win,) = ct.load_commit_windows(str(tmp_path), sha, 4, 10)
    assert sorted(n for n, _ in win["versions"]) == sorted(len(t) for t in texts[:3])   # the restored blob is one block
    assert [n for n, _ in win["latest"]] == [len(texts[3])]                           # the newest blob, not the oldest


def test_the_gain_in_a_commit_window_is_re_reads_and_vanishes_when_distinct_files_are_kept(tmp_path, capsys):
    sha, texts = _history(tmp_path)
    ct.main(["--repo", str(tmp_path), "--ref", sha, "--prefix", "", "--random", "", "--commit-windows", "4",
             "--commits", "10", "--min-n", "3", "--legend", "0"])
    lines = capsys.readouterr().out.splitlines()
    ver = next(x for x in lines if x.startswith("residual  cpt=4.5 commits  4 [versions]"))
    new = next(x for x in lines if x.startswith("residual  cpt=4.5 commits  4 [latest  ]"))
    window = sum(math.ceil(len(t) / 4.5) for t in texts[:3])                         # three distinct blobs
    share = round(100.0 * 150 / window, 3)                                           # 10 x (2 x (14 - 4) - 5)
    assert f"windows=1 median={share:.3f}% p90={share:.3f}% max={share:.3f}%" in ver
    assert "max=0.000%" in new and "zero=1/1" in new                                 # one distinct file: no repeat
