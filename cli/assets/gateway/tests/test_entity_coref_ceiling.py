"""Known-answer tests for ``scripts/entity_coref_ceiling.py``.

Every expected number is worked out BY HAND. A path of 37 characters costs 37/3.5+1 = 11.5714 tokens, so with
an alias of 2 each later mention saves w = 9.5714, and defining the alias costs d = 4. For a path seen k times:
  ideal (needs the future)  max((k-1)*w - d, 0)
  mN (tag at mention N)     (k-N)*w - d when k >= N, else 0 (it pays d even if no later mention comes)
The fixture has P three times and Q once: ideal 15.1429, m1 11.1429, m2 5.5714, m3 -4, m4 0.
"""
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import entity_coref_ceiling as sic  # noqa: E402

P = "cli/assets/gateway/app/more_layers.py"      # 37 characters
Q = "docs/a.md"
T = f"{P} then {P} and {P}; also {Q}"
W = 37 / 3.5 + 1 - 2


def test_the_path_pattern_keeps_paths_and_drops_urls_and_extensionless_pairs():
    text = f"{P} {P}, see https://github.com/x/y.git and /Users/a/b/c.md and v1/ok and input/output"
    assert sic.PATH.findall(text) == [P, P, "/Users/a/b/c.md"]


def test_policies_known_answers_without_a_legend():
    s = sic.stats(T)
    assert s["mentions"] == 4 and s["distinct"] == 2
    assert (s["k1"], s["k2"], s["k3"], s["k4"]) == (1, 0, 1, 0)      # Q once, P three times
    assert s["ideal"] == pytest.approx(2 * W - 4)
    assert s["m1"] == pytest.approx(2 * W - 4 - 4)       # Q is tagged and never repeats
    assert s["m2"] == pytest.approx(W - 4)
    assert s["m3"] == pytest.approx(-4)                  # tagged at the third mention, nothing after it
    assert s["m4"] == 0.0


def test_the_legend_is_paid_once_when_the_first_tag_is_emitted_and_not_before():
    s = sic.stats(T, legend=10)
    assert s["ideal"] == pytest.approx(2 * W - 4 - 10)
    assert s["m1"] == pytest.approx(2 * W - 8 - 10)
    assert s["m2"] == pytest.approx(W - 4 - 10)
    assert s["m3"] == pytest.approx(-4 - 10)
    assert s["m4"] == 0.0                                # nothing reaches a fourth mention: no tag, no legend
    assert sic.stats(Q, legend=10)["ideal"] == 0.0       # a unit that cannot pay for the legend is skipped


def test_the_directory_variant_aliases_the_directory_part():
    s = sic.stats("a/b/c.py a/b/d.py a/b/e.py", dirs=True)
    assert s["distinct"] == 1 and s["mentions"] == 3
    w = len("a/b") / 3.5 + 1 - 2
    assert s["ideal"] == pytest.approx(max(2 * w - 4, 0))


def test_break_even_for_a_ten_token_path():
    b = sic.breakeven(10)
    assert (b["ideal"], b["m1"], b["m2"], b["m3"]) == (2, 2, 3, 4)
    assert b["tail_tokens"] == 3        # a legend in the uncached tail, counted in tokens: 8*(k-1) > 14
    assert b["tail_dollars"] == 19      # the same, where the shortened mentions bill at 0.1: 0.8*(k-1) > 14


def _repo(tmp_path):
    def run(*a):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", *a],
                       cwd=tmp_path, check=True, capture_output=True)
    run("init", "-q")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a.md").write_text(f"see {P} and {P}\n")
    (tmp_path / "docs" / "b.md").write_text("no paths here\n")
    (tmp_path / "docs" / "c.txt").write_text("not markdown\n")
    run("add", ".")
    run("commit", "-q", "-m", "fixture")
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True,
                          check=True).stdout.strip()


def test_a_failed_git_call_is_loud_not_an_empty_document(tmp_path, monkeypatch):
    _repo(tmp_path)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit):
        sic.git("show", "no-such-ref:docs/a.md")


def test_docs_reads_every_markdown_blob_and_the_corpus_is_deterministic(tmp_path, monkeypatch):
    sha = _repo(tmp_path)
    monkeypatch.chdir(tmp_path)
    got = sic.docs(sha)
    assert sorted(got) == sorted([f"see {P} and {P}\n", "no paths here\n"])
    assert sic.corpora(sha) == sic.corpora(sha)


def test_the_command_line_pins_the_sha_and_prints_every_corpus(tmp_path):
    sha = _repo(tmp_path)
    script = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts", "entity_coref_ceiling.py")
    out = subprocess.run([sys.executable, script, "--ref", "HEAD"], cwd=tmp_path, capture_output=True, text=True,
                         check=True).stdout
    assert out.splitlines()[0].startswith(f"sha {sha}")
    assert "docs  each units=   2" in out and "mentions=     2" in out
    assert "break-even mentions by path cost" in out
