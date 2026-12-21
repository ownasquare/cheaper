"""Known-answer tests for ``scripts/template_repeat_newest.py``, the measurement behind the `template_specialize` boundary.

There is no ``template_specialize.py``. Step zero (docs/infra-savings/2026-12-21-intern-set-template-specialize.md) found
that spec 4.3 (shorten a filled template after it has appeared twice, send a new filling in full) is the rule
`substring_hoist` (PR #54) already applies, so this file tests only the script that produces the ceiling the decision
rests on.

Arithmetic is by hand at 1 char per token (cpt=1.0, est = chars + 1): a block of ``tok - 1`` characters is ``tok`` tokens.
Label costs are substring_hoist's pointer, 4, and this thread's wrapper estimate, 6.

    A(100) with two earlier copies:  saving = 100 - 4 = 96            with one earlier copy: nothing is possible
    300 tokens, one character changed:  net_near = 300 - (4 + 6 + est(1)) = 300 - 12 = 288
    twelve identical 300-token turns: turn 1 sees one prior copy, turns 2..11 see two or more: 10 * (300 - 4) = 2960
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

import boilerplate_repeat_ceiling as bc  # noqa: E402
import template_repeat_newest as tn  # noqa: E402

C = 1.0


def blk(tag: str, tok: int) -> str:
    """One paragraph of exactly `tok` estimated tokens at 1 char per token."""
    return tag + "x" * (tok - 1 - len(tag))


def slotted(tok: int, slot: str) -> str:
    """`tok` tokens, identical except for the slot in the middle."""
    head = "H" * 70
    return head + slot + "x" * (tok - 1 - len(head) - len(slot))


def test_the_label_costs_and_the_floor_are_the_siblings_not_a_second_copy():
    assert tn.POINTER == bc.POINTER == 4
    assert tn.MIN_BLOCK_TOK == bc.MIN_BLOCK_TOK == 80
    assert tn.bc is bc


def test_an_exact_repeat_with_one_prior_copy_saves_nothing():
    a = blk("A", 100)
    r = tn.analyze([a], a, C)
    assert (r["blocks"], r["exact1"], r["exact2"], r["net_exact2"]) == (1, 1, 0, 0)


def test_an_exact_repeat_with_two_prior_copies_saves_the_block_minus_a_pointer():
    a = blk("A", 100)
    r = tn.analyze([a, a], a, C)
    assert (r["exact1"], r["exact2"], r["tok_exact2"], r["net_exact2"]) == (0, 1, 100, 96)


def test_two_copies_inside_one_earlier_item_count_as_two():
    a = blk("A", 100)
    assert tn.analyze([a + "\n\n" + a], a, C)["exact2"] == 1


def test_a_different_block_is_unique_and_still_counted_as_inspected():
    # not blk("B", 100): that differs from blk("A", 100) by one character, which is a near duplicate by definition
    r = tn.analyze([blk("A", 100)], "q" * 99, C)
    assert (r["blocks"], r["unique"], r["exact1"], r["exact2"], r["near"]) == (1, 1, 0, 0, 0)


def test_the_80_token_floor_is_inclusive_and_a_79_token_block_is_not_inspected():
    for tok, inspected in ((79, 0), (80, 1)):
        a = blk("F", tok)
        assert tn.analyze([a, a], a, C)["blocks"] == inspected


def test_a_changed_filling_is_near_not_exact_and_is_costed_as_a_delta():
    r = tn.analyze([slotted(300, "A")], slotted(300, "B"), C)
    assert (r["near"], r["exact1"], r["exact2"], r["net_exact2"]) == (1, 0, 0, 0)
    assert r["net_near"] == 300 - (4 + 6 + 2)


def test_a_shared_head_alone_is_not_a_near_duplicate():
    a, b = "H" * 64 + "a" * 236, "H" * 64 + "b" * 236
    r = tn.analyze([a], b, C)
    assert (r["near"], r["unique"]) == (0, 1)


def test_every_figure_the_analysis_returns_is_a_number_never_text():
    r = tn.analyze([slotted(300, "A")], slotted(300, "B"), C)
    assert r and all(isinstance(v, int) for v in r.values())


def test_the_history_window_decides_how_many_prior_copies_a_turn_sees():
    a = blk("A", 100)
    whole = tn.positions([a, a, a, a], 0, C)
    assert [(r["exact1"], r["exact2"]) for r in whole] == [(1, 0), (0, 1), (0, 1)]
    two = tn.positions([a, a, a, a], 2, C)         # the newest plus one earlier item
    assert [(r["exact1"], r["exact2"]) for r in two] == [(1, 0), (1, 0), (1, 0)]


def test_the_positive_control_identical_reminder_every_turn():
    s = tn.summarize("same", tn.positions(tn.synthetic_session(12, 300, "same"), 0, C))
    assert (s["positions"], s["inspected"], s["exact1"], s["exact2"], s["near"]) == (11, 11, 1, 10, 0)
    assert s["net_exact2"] == 10 * (300 - 4) == 2960 and s["share_exact2"] > 0


def test_the_slot_control_is_near_every_turn_and_never_exact():
    s = tn.summarize("slot", tn.positions(tn.synthetic_session(12, 300, "slot"), 0, C))
    assert (s["inspected"], s["exact1"], s["exact2"], s["near"]) == (11, 0, 0, 11)
    assert 11 * 281 <= s["net_near"] <= 11 * 288      # one to eight changed characters per turn: 289 - c each


def test_the_negative_control_distinct_blocks_find_nothing_over_a_live_instrument():
    s = tn.summarize("distinct", tn.positions(tn.synthetic_session(12, 300, "distinct"), 0, C))
    assert s["inspected"] == 11 and s["blocks"] == 11               # it looked at eleven blocks ...
    assert (s["unique"], s["exact1"], s["exact2"], s["near"]) == (11, 0, 0, 0)    # ... and none repeated


def test_the_ceiling_bound_is_the_repeat_share_times_the_read_share_of_spend():
    assert abs(tn.ceiling(1500, 300_000) - 0.005 * 0.6884) < 1e-9


def git(repo: str, *args: str, env: dict | None = None) -> None:
    e = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
         "GIT_COMMITTER_EMAIL": "t@t", **(env or {})}
    subprocess.run(["git", "-C", repo, *args], check=True, capture_output=True, text=True, env=e)


def make_repo(commits: list[tuple[str, dict[str, str]]]) -> str:
    d = tempfile.mkdtemp(prefix="tn-test-")
    git(d, "init", "-q")
    for date, files in commits:
        for path, text in files.items():
            os.makedirs(os.path.dirname(os.path.join(d, path)), exist_ok=True)
            with open(os.path.join(d, path), "w") as f:
                f.write(text)
        git(d, "add", "-A")
        git(d, "-c", "commit.gpgsign=false", "commit", "-q", "-m", "c",
            env={"GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date})
    return d


def test_spec_docs_are_read_in_the_order_they_were_added_not_by_name():
    d = make_repo([("2020-01-01T00:00:00 +0000", {"docs/infra-savings/b-spec.md": "BBB"}),
                   ("2020-01-02T00:00:00 +0000", {"docs/infra-savings/a-spec.md": "AAA", "docs/infra-savings/c.md": "CCC"})])
    assert tn.read_added_order(d, "HEAD", "docs/infra-savings", "-spec.md") == ["BBB", "AAA"]


def test_main_prints_counts_only_and_finds_the_repeats_in_a_real_git_repo():
    para = " ".join(["SENTINEL"] * 40)               # 359 chars: 103 tokens at 3.5 chars per token
    files = {f"docs/{n}.md": f"# {n}\n\n{para}\n\nunique line {n}\n" for n in ("a", "b", "c")}
    d = make_repo([("2020-01-01T00:00:00 +0000", files)])
    buf = io.StringIO()
    with redirect_stdout(buf):
        assert tn.main(["--repo", d, "--ref", "HEAD", "--patches", "3", "--json"]) == 0
    assert "SENTINEL" not in buf.getvalue()
    row = next(r for r in json.loads(buf.getvalue()) if r["population"] == "all docs k=all" and r["basis"] == "est35")
    assert (row["inspected"], row["exact1"], row["exact2"]) == (2, 1, 1)
    assert row["net_exact2"] == 103 - 4              # the third copy only: two earlier copies, one pointer
