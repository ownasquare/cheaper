"""Known-answer tests for ``scripts/boilerplate_repeat_ceiling.py``, the measurement behind the `boilerplate_extract` boundary.

There is no ``boilerplate_extract.py``. Step zero (docs/infra-savings/2026-12-21-fragment-set-boilerplate-extract.md)
found the mechanism, a model-readable label defined inline at the first rewritten copy, is the one `substring_hoist`
(PR #54) already implements, so this file tests only the script that produces the ceiling the decision rests on.

Arithmetic is done BY HAND at 1 char per token (est = chars + 1), so a block of ``tok - 1`` characters is ``tok`` tokens.
Label costs are substring_hoist's: pointer 4, definition 5, legend 60 once per request.

    one block, T tokens, c copies:   net = (c - 1) * (T - 4) - 5 - 60
    T=100, c=3:  2 * 96 - 65 = 127        T=80, c=3:  2 * 76 - 65 = 87
    A(100) x3 and B(90) x4 together:  (2 * 96 - 5) + (3 * 86 - 5) - 60 = 187 + 253 - 60 = 380
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout

_HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(_HERE, "..", "..", "..", "..", "scripts"))
sys.path.insert(0, os.path.join(_HERE, "..", "app"))

import boilerplate_repeat_ceiling as bc  # noqa: E402
import layer_kit  # noqa: E402


def blk(tag: str, tok: int) -> str:
    """A one-paragraph block of exactly `tok` estimated tokens at 1 char per token."""
    return tag + "x" * (tok - 1 - len(tag))


def req(*pieces: str) -> list[str]:
    return list(pieces)


def test_the_estimate_is_the_gateways_own_at_3_5_chars_per_token():
    for n in (0, 1, 3, 276, 277, 10_000):
        assert bc.est(n, 3.5) == layer_kit.est_tokens(n)


def test_the_floor_is_80_estimated_tokens_and_79_does_not_count():
    assert bc.est(277, 3.5) == 80 and bc.est(276, 3.5) == 79
    at = bc.analyze(["a" * 277, "a" * 277, "a" * 277], 3.5)
    assert (at["repeated_blocks"], at["gross"], at["net"], at["hit"]) == (1, 160, 87, True)
    under = bc.analyze(["a" * 276] * 3, 3.5)
    assert under["repeated_blocks"] == 0 and under["net"] == 0 and not under["hit"]


def test_three_copies_known_answer():
    b = blk("A", 100)
    r = bc.analyze(req(b, "u1 " + blk("U", 120), b, blk("V", 130) + "\n\n" + b), 1.0)
    assert (r["repeated_blocks"], r["gross"], r["net"], r["hit"]) == (1, 200, 127, True)
    assert r["sizes"] == [(100, 3)]


def test_two_copies_are_not_enough_and_are_counted_apart():
    b = blk("A", 100)
    r = bc.analyze(req(b, blk("U", 100), b), 1.0)
    assert (r["repeated_blocks"], r["twice_only_blocks"], r["net"], r["hit"]) == (0, 1, 0, False)


def test_the_legend_is_charged_once_per_request_not_per_block():
    a, b = blk("A", 100), blk("B", 90)
    r = bc.analyze(req(a, b, a, b, a, b, b), 1.0)
    assert (r["repeated_blocks"], r["gross"], r["net"]) == (2, 470, 380)


def test_a_net_under_the_floor_is_reported_as_zero_but_still_seen():
    b = blk("A", 80)
    assert bc.analyze(req(b, b, b), 1.0)["net"] == 87
    gated = bc.analyze(req(b, b, b), 1.0, min_net=100)
    assert (gated["repeated_blocks"], gated["net"], gated["hit"]) == (1, 0, False)


def test_a_block_under_80_tokens_never_counts_whatever_its_copies():
    r = bc.analyze([blk("S", 79)] * 6, 1.0)
    assert r["repeated_blocks"] == 0 and r["net"] == 0


def test_unique_blocks_are_left_alone():
    r = bc.analyze(req(*[blk(f"U{i}", 100) for i in range(5)]), 1.0)
    assert (r["repeated_blocks"], r["twice_only_blocks"], r["net"], r["hit"]) == (0, 0, 0, False)


def test_a_block_is_a_paragraph_a_blank_line_or_a_blank_looking_line_ends_it():
    assert bc.blocks("a\n\nb") == ["a", "b"]
    assert bc.blocks("a\n \t\nb") == ["a", "b"]
    assert bc.blocks("a\nb") == ["a\nb"]
    assert bc.blocks("\n\n  \n") == []


def _repo(files: dict[str, str], later: dict[str, str] | None = None) -> str:
    d = tempfile.mkdtemp(prefix="bc-test-")
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@x", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@x"}

    def git(*a):
        subprocess.run(["git", "-C", d, *a], check=True, capture_output=True, env=env)

    git("init", "-q")
    for step in (files, later or {}):
        for p, t in step.items():
            os.makedirs(os.path.dirname(os.path.join(d, p)), exist_ok=True)
            with open(os.path.join(d, p), "w") as f:
                f.write(t)
        git("add", "-A")
        git("commit", "-q", "-m", "c", "--allow-empty")
    return d


def test_the_script_reads_the_commit_not_the_working_tree_and_prints_no_text():
    marker = "ZZ-MARKER-" + "y" * 300
    d = _repo({f"docs/infra-savings/{n}.md": f"# {n}\n\n{marker}\n\ntail {n}\n" for n in "abc"})
    for n in "abc":  # the working tree no longer holds the block; the commit still does
        with open(os.path.join(d, f"docs/infra-savings/{n}.md"), "w") as f:
            f.write("gone\n")
    out = io.StringIO()
    with redirect_stdout(out):
        assert bc.main(["--repo", d, "--ref", "HEAD", "--json", "--patches", "5"]) == 0
    text = out.getvalue()
    assert "ZZ-MARKER" not in text and "yyyy" not in text
    rows = json.loads(text)
    best = [r for r in rows if r["basis"] == "est35" and r["population"] == "docs/infra-savings x3"]
    assert len(best) == 1 and best[0]["hits"] == 1 and best[0]["net"] > 0 and best[0]["items"] == 3


def test_patches_are_read_on_the_new_side_only():
    d = _repo({"f.txt": "OLDLINE\n" + "added-one\n"}, later={"f.txt": "added-one\nNEWLINE\n"})
    patches = bc.read_patches(d, "HEAD", 5)
    joined = "\n".join(patches)
    assert len(patches) == 2 and "NEWLINE" in joined and "added-one" in joined
    assert joined.count("OLDLINE") == 1  # present once, as an ADDED line of the first patch, never as a removed line
