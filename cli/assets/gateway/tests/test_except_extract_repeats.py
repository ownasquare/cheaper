"""Known-answer tests for ``scripts/except_extract_repeats.py``.

The script backs a boundary decision (leave ``except_extract`` off), and that decision rests on ZEROS in this
repository's own history. A zero only means something if the instruments can see a positive, so a throwaway
git repository holds one file with three identical handlers (the positive) and one with unique handlers (the
negative), and both instruments, the ``ast`` one and the lexical patch one, must agree with hand counts.
Expected values: each copy body is 145 / 151 / 151 characters, the pointer is 54, so 2 * (151 - 54) = 194.
"""

from __future__ import annotations

import os
import subprocess
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import except_extract_repeats as er  # noqa: E402


def _copy(name: str, call: str) -> str:
    return (f"    try:\n        a.{call}()\n    except ValueError as {name}:\n"
            f'        log.warning("step failed: %s", {name})\n'
            f'        metrics.bump("step_failed", reason=str({name}))\n'
            f'        return {{"ok": False, "error": str({name}), "retry": True}}\n')


REPEATED = "def f(a):\n" + _copy("e", "go") + _copy("err", "stop") + _copy("exc", "done")
UNIQUE = "def g(a):\n" + _copy("e", "go") + _copy("e", "stop").replace("True", "False")


def _git(repo, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
                    "-C", str(repo), *args], check=True, capture_output=True)


def _repo(tmp_path):
    _git(tmp_path, "init", "-q")
    (tmp_path / "a.py").write_text(REPEATED)
    (tmp_path / "b.py").write_text(UNIQUE)
    _git(tmp_path, "add", "a.py", "b.py")
    _git(tmp_path, "commit", "-q", "-m", "one")
    (tmp_path / "b.py").write_text(UNIQUE + "\nX = 1\n")
    _git(tmp_path, "commit", "-q", "-am", "two")
    return str(tmp_path)


def test_the_positive_is_found_by_both_instruments_and_the_negative_is_not(tmp_path):
    r = er.main(["--repo", _repo(tmp_path), "--ref", "HEAD"])
    f, t, p = r["files"], r["tip"], r["patches"]
    assert (r["unique_blobs"], f["parsed"], f["unparsed"]) == (3, 3, 0)
    assert f["blobs_with_3plus_identical_80plus"] == 1 and f["paths_with_3plus_identical_80plus"] == 1
    assert f["chars_saved_if_applied"] == 194 and f["largest_repeated_body_chars_in_one_blob"] == 145
    assert (t["py_files_at_tip"], t["identities_3plus_across_repo"], t["identities_3plus_in_one_file"]) == (2, 1, 1)
    assert (p["commits_touching_py"], p["commits_with_3plus_identical_80plus"]) == (2, 1)
    assert p["commits_with_3plus_in_one_hunk"] == 1


def test_a_body_threshold_above_the_largest_repeat_finds_nothing(tmp_path):
    r = er.main(["--repo", _repo(tmp_path), "--ref", "HEAD", "--min-body-chars", "200"])
    assert r["files"]["blobs_with_3plus_identical_80plus"] == 0 and r["files"]["chars_saved_if_applied"] == 0
    assert r["patches"]["commits_with_3plus_identical_80plus"] == 0
    assert r["files"]["blobs_with_3plus_identical_any_size"] == 1      # the any-size count ignores the threshold


def test_the_self_check_fails_loudly_when_an_instrument_goes_blind(tmp_path, monkeypatch):
    monkeypatch.setattr(er.ex, "plan", lambda *a, **k: er.ex.Plan(0, (), (), 0))
    try:
        er.main(["--repo", _repo(tmp_path), "--ref", "HEAD"])
    except AssertionError:
        return
    raise AssertionError("a blind instrument must not produce a report")
