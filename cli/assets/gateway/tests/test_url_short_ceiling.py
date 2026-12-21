"""Known-answer tests for ``scripts/url_short_ceiling.py``.

The script decides whether a ``url_short`` layer is worth building, so every expected number below is worked out BY HAND
from the formula, not copied from the script's output:

    tokens(chars)    = ceil(chars / chars_per_token)
    per-use saving   = tokens(item) - POINTER          (every use after the first)
    item net         = (uses - 1) * per-use saving - DEFINITION
    request net      = max(0, sum of the positive item nets - LEGEND)     (the legend is paid once, only if any pays)

    POINTER 4, DEFINITION 5, LEGEND 60 are ``substring_hoist``'s constants (PR #54, unmerged), so the two layers can be
    compared; if that library's constants change, these must follow.

A 100 character URL: tokens 23 at 4.5 chars/token (per-use 19) and 34 at 3.0 (per-use 30).
A  60 character URL: tokens 14 at 4.5 chars/token (per-use 10).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import url_short_ceiling as usc  # noqa: E402

PESS, OPT = 4.5, 3.0
HOST = "https://example.com/"                      # 20 characters
U40 = HOST + "a" * 20                              # 40: not longer than 40
U41 = HOST + "a" * 21                              # 41
U100 = HOST + "b" * 80
U100_B = HOST + "c" * 80
U60 = HOST + "d" * 40


def test_the_pricing_constants_match_the_sibling_library():
    assert (usc.POINTER_TOK, usc.DEF_TOK, usc.LEGEND_TOK) == (4, 5, 60)
    assert usc.MIN_URL == 40 and usc.MIN_PREFIX == 32


def test_a_url_of_exactly_40_characters_is_not_long_and_41_is():
    assert len(U40) == 40 and len(U41) == 41
    assert usc.urls_in(f"see {U40} and {U41} now") == [U41]


def test_trailing_punctuation_and_a_markdown_closing_paren_are_not_part_of_the_url():
    text = f"[a]({U41}) then {U41}. And {U41}, plus {U41};"
    assert usc.urls_in(text) == [U41, U41, U41, U41]


def test_directory_prefix_needs_32_characters_and_a_path_after_the_host():
    long_dir = "https://example.com/docs/guides/setup/page.html"     # prefix is 37 characters
    assert usc.prefixes_in(long_dir) == ["https://example.com/docs/guides/setup"]
    assert usc.prefixes_in("https://example.com/a/b") == []          # prefix is 21 characters
    assert usc.prefixes_in("https://example.com/leaf") == []          # prefix is the bare host
    assert usc.prefixes_in("https://example.com") == []               # no path at all


def test_token_estimate_is_a_ceiling():
    assert usc.tok(100, PESS) == 23 and usc.tok(100, OPT) == 34 and usc.tok(60, PESS) == 14


def test_one_url_six_times_nets_30_at_the_pessimistic_credit():
    # per-use 19, (6-1)*19 - 5 = 90, minus the legend 60
    assert usc.net_for_request([U100] * 6, PESS) == {"promoted": 1, "net": 30}


def test_one_url_six_times_nets_85_at_the_optimistic_credit():
    # per-use 30, (6-1)*30 - 5 = 145, minus the legend 60
    assert usc.net_for_request([U100] * 6, OPT) == {"promoted": 1, "net": 85}


def test_five_uses_barely_pay_and_four_do_not():
    assert usc.net_for_request([U100] * 5, PESS)["net"] == 11      # 4*19 - 5 - 60
    assert usc.net_for_request([U100] * 4, PESS)["net"] == 0       # 3*19 - 5 = 52 < 60: stays literal


def test_a_url_used_once_is_never_promoted():
    assert usc.net_for_request([U100], PESS) == {"promoted": 0, "net": 0}


def test_two_urls_share_one_legend():
    # each alone: 3*19 - 5 = 52, below the 60-token legend, so nothing. together: 104 - 60 = 44.
    assert usc.net_for_request([U100] * 4, PESS)["net"] == 0
    assert usc.net_for_request([U100_B] * 4, PESS)["net"] == 0
    assert usc.net_for_request([U100] * 4 + [U100_B] * 4, PESS) == {"promoted": 2, "net": 44}


def test_a_60_character_url_needs_eight_uses():
    assert usc.net_for_request([U60] * 7, PESS)["net"] == 0         # 6*10 - 5 = 55 < 60
    assert usc.net_for_request([U60] * 8, PESS)["net"] == 5         # 7*10 - 5 - 60
    assert usc.breakeven_uses(60, PESS) == 8


def test_an_item_whose_pointer_costs_as_much_as_it_saves_is_never_promoted():
    tiny = "x" * 12                                                  # 3 tokens at 4.5, pointer is 4
    assert usc.net_for_request([tiny] * 50, PESS) == {"promoted": 0, "net": 0}
    assert usc.breakeven_uses(12, PESS) is None


def test_breakeven_table_agrees_with_the_direct_computation():
    for length in (41, 60, 100, 150):
        for cpt in (PESS, OPT):
            n = usc.breakeven_uses(length, cpt)
            url = "https://h/" + "q" * (length - 10)
            assert len(url) == length
            assert usc.net_for_request([url] * n, cpt)["net"] > 0
            assert usc.net_for_request([url] * (n - 1), cpt)["net"] == 0
    assert usc.breakeven_uses(100, PESS) == 5 and usc.breakeven_uses(100, OPT) == 4


def test_summarize_reports_net_share_and_repeat_counts():
    # 3500 chars is 3500/3.5 + 1 = 1001 estimated tokens; the URL sits 6 times: 600 chars of 3500.
    row = usc.summarize("fixture", [(3500, [U100] * 6)])
    assert row["item_char_share_pct"] == 17.143
    assert row["max_uses_of_one_item"] == 6
    assert row["requests_with_a_repeat_pct"] == 100.0
    assert row["cpt4.5"] == {"pays_pct": 100.0, "mean_net_tok": 30.0, "max_net_tok": 30, "share_of_request_pct": 2.997}
    assert row["cpt3.0"]["max_net_tok"] == 85


def test_a_request_with_no_url_pays_nothing_and_is_counted_as_having_none():
    row = usc.summarize("fixture", [(1000, []), (1000, [U100])])
    assert row["requests_with_any_pct"] == 50.0
    assert row["requests_with_a_repeat_pct"] == 0.0
    assert row["cpt4.5"]["pays_pct"] == 0.0


def test_line_cover_counts_a_repeated_url_only_when_its_line_repeats():
    text = "\n".join([f"docs: see {U41} here", f"docs: see {U41} here", f"other {U41} line", f"unique {U100} once"])
    # four long-URL occurrences; U41 repeats (3 of them); two of those sit on the line that is itself written twice
    assert usc.line_cover(text) == {"url_occurrences": 4, "of_repeated_urls": 3, "on_a_repeated_line": 2}


def test_line_cover_strips_the_grep_prefix_and_the_diff_marker_only_in_its_mode():
    both = {"url_occurrences": 2, "of_repeated_urls": 2, "on_a_repeated_line": 2}
    none = {"url_occurrences": 2, "of_repeated_urls": 2, "on_a_repeated_line": 0}
    grep = f"a.md:3:see {U41}\nb.md:9:see {U41}"
    assert usc.line_cover(grep, "grep") == both
    assert usc.line_cover(grep) == none                 # without the strip the two lines differ
    diff = f"+see {U41}\n see {U41}"
    assert usc.line_cover(diff, "diff") == both
    assert usc.line_cover(diff) == none


def test_a_listing_of_30_urls_sharing_a_prefix_pays_on_the_prefix_and_not_on_the_whole_url():
    text = usc.listing_fixture(30)
    assert len(text) == 2270                    # 9 lines of 74 characters, 21 of 75, and 29 newlines
    assert len(usc.PR_PREFIX) == 42
    assert len(set(usc.urls_in(text))) == 30    # every URL is unique, so a whole-URL table finds nothing
    assert usc.net_for_request(usc.urls_in(text), PESS)["net"] == 0
    assert usc.prefixes_in(text) == [usc.PR_PREFIX] * 30
    assert usc.net_for_request(usc.prefixes_in(text), PESS) == {"promoted": 1, "net": 109}   # 29*6 - 5 - 60
    assert usc.net_for_request(usc.prefixes_in(text), OPT) == {"promoted": 1, "net": 225}    # 29*10 - 5 - 60


def test_the_listing_needs_12_items_at_the_pessimistic_credit_and_8_at_the_optimistic():
    assert usc.breakeven_uses(42, PESS) == 12 and usc.breakeven_uses(42, OPT) == 8
    text = usc.listing_fixture(30)
    row = usc.summarize("listing", [(len(text), usc.prefixes_in(text))])
    assert row["cpt4.5"]["max_net_tok"] == 109
    assert row["cpt4.5"]["share_of_request_pct"] == round(100 * 109 / (2270 / 3.5 + 1), 4)


def _in_a_repo() -> bool:
    return subprocess.run(["git", "-C", ROOT, "rev-parse", "--git-dir"], capture_output=True).returncode == 0


@pytest.mark.skipif(not _in_a_repo(), reason="the script reads `git ls-files` and `git log -p`")
def test_the_script_runs_on_this_repository_and_inspects_something():
    r = subprocess.run([sys.executable, "scripts/url_short_ceiling.py", "--json"], cwd=ROOT, capture_output=True,
                       text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-400:]
    out = json.loads(r.stdout)
    # a non-empty companion: a zero-saving result over an empty corpus would pass for the wrong reason
    assert out["rev"]
    assert out["corpus"]["tracked_text_files"] >= 50
    assert out["corpus"]["corpus_chars"] > 100_000
    assert len(out["whole_url"]) >= 6 and len(out["url_directory_prefix"]) >= 6
    assert out["breakeven_uses"]["100"] == {"cpt4.5": 5, "cpt3.0": 4}
    assert set(out["line_cover"]) == {"git_grep", "git_log_p"}
    assert out["line_cover"]["git_grep"]["url_occurrences"] > 0
    assert out["synthetic_listing"]["30"]["directory_prefix"]["cpt4.5"]["max_net_tok"] == 109
    assert out["synthetic_listing"]["30"]["whole_url"]["cpt4.5"]["max_net_tok"] == 0
    for row in out["whole_url"]:
        assert row["requests"] >= 1 and row["chars"] > 0


@pytest.mark.skipif(not _in_a_repo(), reason="the script reads the committed tree through `git archive`")
def test_a_run_at_a_named_revision_is_reproducible():
    cmd = [sys.executable, "scripts/url_short_ceiling.py", "--json", "--rev", "HEAD"]
    a = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=120)
    b = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, timeout=120)
    assert a.returncode == 0 and b.returncode == 0, a.stderr[-300:]
    assert a.stdout == b.stdout                       # same tree, same fixtures, same seed: the same bytes
    assert json.loads(a.stdout)["corpus"]["tracked_text_files"] >= 50
